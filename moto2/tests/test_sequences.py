"""Coupled insertion checks against synthetic methods and local helper classes."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import migration
import sequences as seq


class SequenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.site = dict(static=False, original=dict(method="LOld;->a(LUpdate;)V"), anchor="entry",
                         copied={"80": "invoke-virtual {p1}, LUpdate;->meters()I", "90": "move-result v0"})
        self.edit = dict(start=5, end=5, replacement=[
            80, 90, "    invoke-static {v0}, LMoto2Waze;->distance(I)V\n"])

    def translate(self, body, start=2, signature="b(LUpdate;)V", owner="New"):
        method = migration.Method(owner, signature, set(), "New.smali", 1, 20, body)
        return seq.translate(self.root, self.edit, self.site, method, start)

    def test_getter_needs_matching_type_local_and_receiver(self):
        body = ".locals 1\ninvoke-virtual {p1}, LUpdate;->meters()I\nmove-result v0\nreturn-void"
        lines, _ = self.translate(body)
        self.assertEqual("    move-result v0\n", lines[1])
        for invalid in (body.replace(".locals 1", ".locals 0"), body.replace("meters", "seconds"),
                        body.replace("p1", "p0")):
            with self.assertRaises(ValueError):
                self.translate(invalid)
        self.site["copied"]["80"] = self.site["copied"]["80"].replace("()I", "()Z")
        with self.assertRaises(ValueError):
            self.translate(body.replace("()I", "()Z"))

    def test_renamed_list_factory_reuses_the_return_register(self):
        before = ["aput-object v0, v1, v2", "invoke-static {v1}, La/b;->a([Ljava/lang/Object;)Ljava/util/List;",
                  "move-result-object v5"]
        self.site.update(context=dict(before=before), copied={"10": before[-1]}, anchor="after")
        self.edit["replacement"] = ["    " + seq.invoke("v5", seq.PAGE) + "\n", 10]
        body = "\n".join(before).replace("La/b;->a", "Lc/d;->z").replace("v5", "v7")
        lines, evidence = self.translate(body, 4)
        self.assertEqual("v7", evidence["register"])
        self.assertIn("{v7}", lines[0])
        self.assertEqual("    move-result-object v7\n", lines[1])
        for invalid in (body.replace("v7", "v16"), body.replace("{v1}", "{v2}"),
                        body.replace("List;", "Set;"), body.replace("move-result-object", "move-result")):
            with self.assertRaises(ValueError):
                self.translate(invalid, 4)

    def test_resume_requires_super_call_and_absent_helper(self):
        self.edit["replacement"] = [seq.ATTACH + "\n", seq.invoke("p0", seq.RADAR) + "\n"]
        self.site["original"]["method"] = "Lcom/waze/MainActivity;->onResume()V"
        args = (2, "onResume()V", "com/waze/MainActivity")
        body = "invoke-super {p0}, Lx/y;->onResume()V"
        self.translate(body, *args)
        with self.assertRaises(ValueError):
            self.translate(body.replace("onResume", "onPause"), *args)
        path = self.root / "smali/com/waze/rtalerts/Moto2RadarQuery.smali"
        path.parent.mkdir(parents=True)
        path.write_text(".class public Lcom/waze/rtalerts/Moto2RadarQuery;\n")
        with self.assertRaisesRegex(ValueError, "already present"):
            self.translate(body, *args)

    def test_helper_closure_handles_cycles_and_rejects_unresolved_calls(self):
        folder = self.root / "added/smali_classes7"
        folder.mkdir(parents=True)
        for owner, other in (("One", "Two"), ("Two", "One"), ("Unused", "One")):
            (folder / (owner + ".smali")).write_text(
                f".class public L{owner};\n.field public ref:L{other};\n")
        patches = {"file": {"edits": [{"sequence": {"helper": "One->run()V"}}]}}
        with patch.object(seq.c, "PATCHES", self.root):
            result = seq.dependencies(self.root, patches)
            self.assertEqual({"smali_classes7/One.smali", "smali_classes7/Two.smali"}, set(result))
            (folder / "Two.smali").write_text(".class public LTwo;\ninvoke-static {}, LMissing;->call()V\n")
            with self.assertRaisesRegex(ValueError, "Incompatible helper"):
                seq.dependencies(self.root, patches)
