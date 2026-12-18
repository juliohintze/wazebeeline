"""Compare semantic checks with real DEX assembly on generated candidate classes."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import adaptation as a

JAR = Path(os.getenv("APKTOOL_JAR", a.c.ROOT / "build/local-tools/apktool_3.0.3.jar"))
EDIT = dict(start=1, end=1, replacement=[
    "    invoke-static {p2}, LMoto2Waze;->onRemainingMinutes(I)V\n"])
SITE = dict(anchor="entry", static=False, original={"method": "Lold/Source;->send(ZI)V"},
            forwarded=["Z", "I"])


def candidate(name, getter="getMinutes", reg="v1", layout=".locals 4", before="", after=""):
    return f""".class public Lfuture/{name};
.super Ljava/lang/Object;
.field private sink:Lfuture/Sink;

.method public z(Lfuture/Update;)V
    {layout}
    iget-object v2, p0, Lfuture/{name};->sink:Lfuture/Sink;
    invoke-virtual {{p1}}, Lfuture/Update;->hasRoute()Z
    move-result v0
    .line 76

    invoke-virtual {{p1}}, Lfuture/Update;->{getter}()I
    move-result {reg}
    {before}
    invoke-interface {{v2, v0, {reg}}}, Lfuture/Sink;->send(ZI)V
    {after}
    return-void
.end method
"""


def prepare(root, name, **changes):
    source = candidate(name, **changes)
    file = f"smali_classes8/future/{name}.smali"
    path = root / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source.encode())
    method, = a.migration.methods(file, source)
    start = source.splitlines().index("    move-result " + changes.get("reg", "v1")) + 1
    point = dict(**method.location(), index=start, end=start, rebind_site=SITE,
                 source_sha256=a.digest(source))
    plan, outputs, _ = a.prepare(root, [(name, EDIT, point)])
    return plan[file]["edits"][0]["binding"], outputs[file]


class CombinedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_changed_units_with_only_one_integer(self):
        for getter in ("getSeconds", "getMeters", "a"):
            with self.subTest(getter=getter), self.assertRaisesRegex(ValueError, "semantic"):
                prepare(self.root, "WrongUnit", getter=getter, layout=".registers 6", reg="v3")

    def test_loop_carried_write_after_callback(self):
        for write in ("const/4 v3, 0x0", "int-to-long v2, v3"):
            with self.subTest(write=write), self.assertRaises(ValueError):
                prepare(self.root, "BackEdge", reg="v3", before=":repeat",
                        after=write + "\n    if-nez v0, :repeat")

    def test_unchanged_loop_arguments(self):
        binding, _ = prepare(self.root, "Stable", reg="v3", before=":repeat",
                             after="if-nez v0, :repeat")
        self.assertEqual("v3", binding["register"])

    def test_write_only_on_exit_path(self):
        binding, _ = prepare(self.root, "Exit", before=":again",
                             after="if-nez v0, :again\n    const/4 v1, 0x0")
        self.assertEqual("v1", binding["register"])

    def test_conditional_path_back_to_call(self):
        with self.assertRaises(ValueError):
            prepare(self.root, "Conditional", before=":again",
                    after="if-eqz v0, :exit\n    const/4 v1, 0x1\n    goto :again\n    :exit")

    def test_forwarder_loop_aliases(self):
        for reg in ("p2", "v3"):
            body = (".registers 4\n:again\ninvoke-interface {v0, p1, p2}, Lfuture/Sink;->send(ZI)V\n"
                    f"const/4 {reg}, 0x0\nif-nez p1, :again\nreturn-void")
            old = a.migration.Method("old/Source", "send(ZI)V", set(), "", 1, 9, body)
            with self.subTest(reg=reg):
                self.assertEqual([], a.migration.forwarded_parameters(old))

    def test_different_register_layouts(self):
        for name, layout, reg in (("A", ".locals 4", "v1"), ("B", ".registers 6", "v3")):
            with self.subTest(name=name):
                binding, output = prepare(self.root, name, reg=reg, layout=layout)
                self.assertEqual(("p2", reg, "getMinutes()I"),
                                 (binding["parameter"], binding["register"], binding["getter"]))
                hook = EDIT["replacement"][0].replace("p2", reg)
                source = candidate(name, reg=reg, layout=layout)
                marker = f"    move-result {reg}\n"
                self.assertEqual(source.replace(marker, marker + hook), output)

    @unittest.skipUnless(JAR.is_file(), "requires the local Apktool jar")
    def test_assembler_also_accepts_wrong_units(self):
        folder = self.root / "overlay"
        folder.mkdir()
        for name, reg in (("First", "v1"), ("Second", "v3")):
            _, output = prepare(self.root, name, reg=reg, layout=".registers 6")
            (folder / f"{name}.smali").write_bytes(output.encode())
        # Deliberately bypass review for this isolated negative control only.
        wrong = output.replace("Second", "Bad").replace("getMinutes", "getSeconds")
        self.assertIn("->getSeconds()I\n    move-result v3\n    invoke-static {v3}, "
                      "LMoto2Waze;->onRemainingMinutes(I)V", wrong)
        (folder / "Bad.smali").write_bytes(wrong.encode())
        dex = self.root / "synthetic.dex"
        java = Path(os.environ["JAVA_HOME"]) / "bin/java" if os.getenv("JAVA_HOME") else "java"
        subprocess.run([java, "-cp", JAR, a.c.ROOT / "tools/AssembleSmali.java", folder, dex],
                       check=True, stdout=subprocess.DEVNULL)
        data = dex.read_bytes()
        self.assertTrue(data.startswith(b"dex\n"))
        for token in (b"Lfuture/First;", b"Lfuture/Second;", b"Lfuture/Bad;", b"getSeconds"):
            self.assertIn(token, data)
