"""No device, APK, Java toolchain or historical checkout required."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_upgrade import upgrade

a = upgrade.adaptation


class AdaptationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.build = self.root / "build"
        self.file = "smali_classes6/sample/Test.smali"
        self.source = (".class public Lsample/Test;\n.super Ljava/lang/Object;\n"
                       ".method public fix(Landroid/location/Location;)V\n"
                       "    .locals 0\n    return-void\n.end method\n")
        self.path = self.root / self.file
        self.path.parent.mkdir(parents=True)
        self.path.write_text(self.source, encoding="utf8")
        self.edit = dict(start=4, end=4, replacement=[
            "    invoke-static {p1}, LMoto2Waze;->onLocation(Landroid/location/Location;)V\n"])
        self.point = dict(file=self.file, index=4, end=4, static=False,
                          method="Lsample/Test;->fix(Landroid/location/Location;)V",
                          source_sha256=a.digest(self.source))
        self.site = dict(file=self.file, dependency="location.fix", index=4, ids=["GPS-01"],
                         original={"method": self.point["method"]}, status="review", anchor="before",
                         suggestions=[self.point], edit_sha256=a.migration.edit_digest(self.edit),
                         static=False, patch_registers=["p1"])
        (self.root / "edits.json").write_text(json.dumps({self.file: {"edits": [self.edit]}}))
        patches = patch.object(a.c, "PATCHES", self.root)
        patches.start()
        self.addCleanup(patches.stop)

    def request(self):
        upgrade.export_review(dict(mode="compare", sites=[self.site], checks=[], changes=[],
                                   reference="old", candidate="new", review_ids=[], packages=False), self.root)
        packet = json.loads((self.root / "site-001.json").read_bytes())
        response = self.root / "answer.json"
        response.write_text(json.dumps(dict(format=a.proposals.FORMAT, task_id=packet["response"]["task_id"],
                                           decision="propose", choice="site-1", reason="Synthetic control")))
        return SimpleNamespace(decoded=self.root, historical=False, index=self.root / "index.json",
                               responses=[response], approve=None, apktool="test.jar")

    def test_preview_approval_and_isolation(self):
        args = self.request()
        with patch.object(a.subprocess, "run") as java:
            preview = a.run(args, self.build)
            folder = Path(preview["directory"])
            self.assertFalse((folder / "overlay").exists())
            self.assertIn("+    invoke-static", (folder / "changes.diff").read_text())
            args.approve = "invalid"
            with self.assertRaisesRegex(ValueError, "approval"):
                a.run(args, self.build)
            java.assert_not_called()
            args.approve = preview["approval"]
            staged = Path(a.run(args, self.build)["directory"])
            java.assert_called_once()
            self.assertNotEqual(folder, staged)
            self.assertEqual(self.source, self.path.read_text())
            self.assertEqual(self.source.replace("    return", self.edit["replacement"][0]+"    return"),
                             (staged / "overlay" / self.file).read_text())
            self.path.write_text(self.source + "# drift\n")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                a.run(args, self.build)
            java.assert_called_once()

    def scalar_change(self):
        old = a.migration.Method("sample/Old", "a(II)V", set(), "Old.smali", 1, 8,
                                 ".locals 1\ninvoke-interface {v0, p1, p2}, LSink;->a(II)V\nreturn-void")
        self.source = (".class public Lsample/Test;\n.super Ljava/lang/Object;\n"
                       ".method public renamed(LUpdate;)V\n    .locals 3\n"
                       "    invoke-virtual {p1}, LUpdate;->getDistance()I\n    move-result v0\n"
                       "    invoke-virtual {p1}, LUpdate;->getMinutes()I\n    move-result v1\n"
                       "    invoke-interface {v2, v0, v1}, LSink;->b(II)V\n    return-void\n.end method\n")
        self.path.write_text(self.source, encoding="utf8")
        self.edit["replacement"] = ["    invoke-static {p2}, LMoto2Waze;->onRemainingMinutes(I)V\n"]
        (self.root / "edits.json").write_text(json.dumps({self.file: {"edits": [self.edit]}}))
        self.point.update(index=8, end=8, method="Lsample/Test;->renamed(LUpdate;)V",
                          source_sha256=a.digest(self.source))
        self.site.update(original=old.location(), anchor="entry", patch_registers=["p2"],
                         edit_sha256=a.migration.edit_digest(self.edit),
                         forwarded=a.migration.forwarded_parameters(old))
        return old

    def test_renamed_method_and_scalar_getter_rebind_in_review_plan(self):
        self.scalar_change()
        result = a.run(self.request(), self.build)
        folder = Path(result["directory"])
        edit, = json.loads((folder / "plan.json").read_bytes())["patches"][self.file]["edits"]
        self.assertEqual("getMinutes()I", edit["binding"]["getter"])
        self.assertEqual("p2", edit["binding"]["parameter"])
        self.assertEqual("v1", edit["binding"]["register"])
        self.assertIn("+    invoke-static {v1}, LMoto2Waze;->onRemainingMinutes(I)V",
                      (folder / "changes.diff").read_text())

    def test_reject_ambiguous_overwritten_or_misplaced_scalar(self):
        old = self.scalar_change()
        old.body = "const/4 p2, 0x0\n" + old.body
        self.assertEqual([], a.migration.forwarded_parameters(old))
        for change in ("const/4 v1, 0x0", "invoke-interface {v2, v1, v0}, LSink;->other(II)V",
                       "invoke-virtual {p1}, LUpdate;->getMinutes()I"):
            source = self.source.replace("    invoke-interface", "    " + change + "\n    invoke-interface")
            method, = a.migration.methods(self.file, source)
            with self.assertRaises(ValueError):
                a.rebind(self.edit, self.site, method, 8)
        method, = a.migration.methods(self.file, self.source)
        with self.assertRaises(ValueError):
            a.rebind(self.edit, self.site, method, 9)
        with self.assertRaises(ValueError):
            a.rebind(dict(self.edit, replacement=["invoke-static {p2}, LMoto2Waze;->flag(Z)V\n"]),
                     self.site, method, 8)

    def test_failed_assembly_never_marks_success(self):
        args = self.request()
        args.approve = a.run(args, self.build)["approval"]
        with patch.object(a.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "java")):
            with self.assertRaises(subprocess.CalledProcessError):
                a.run(args, self.build)
        self.assertFalse(list(self.build.rglob("assembled.sha256")))
        self.assertEqual(self.source, self.path.read_text())

    def test_ambiguous_site_requires_manual_placement(self):
        self.site["status"] = "ambiguous"
        with self.assertRaisesRegex(ValueError, "Manual placement"):
            a.run(self.request(), self.build)
        self.assertFalse(self.build.exists())

    def test_reject_changed_local_register_context(self):
        self.site.update(patch_registers=["v1"], context={"before": ["move-result-object v1"]})
        self.point.update(context={"before": ["move-result-object v2"]})
        with self.assertRaisesRegex(ValueError, "register"):
            a.run(self.request(), self.build)

    def test_reject_escape_overlap_and_unsafe_boundaries(self):
        row = ("a", self.edit, self.point)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            a.prepare(self.root, [row, ("b", self.edit, self.point)])
        for change in (dict(file="smali/../Test.smali"), dict(index=3, end=3),
                       dict(index=-1, end=-1), dict(method="Lsample/Test;->other()V")):
            with self.assertRaises(ValueError):
                a.prepare(self.root, [("a", self.edit, dict(self.point, **change))])
        for replacement in ([3], ["return-void\n"], self.edit["replacement"] * 2):
            self.assertIsNone(a.hook(dict(self.edit, replacement=replacement)))
