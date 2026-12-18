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

    def test_renamed_owner_keeps_instructions_and_operands(self):
        def context(owner, reg="v0"):
            return dict(before=[f"iget-object {reg}, p0, L{owner};->log:LLogger;",
                                "invoke-virtual {p1}, LFix;->get()Landroid/location/Location;",
                                "move-result-object v1"], after=["return-void"])
        site = dict(static=False, original=dict(method="LOld;->x()V"), patch_registers=["v1"],
                    context=context("Old"))
        point = dict(method="LNew;->y()V", context=context("New"))
        self.assertTrue(a.same_local_context(site, point))
        for old, new in (("v0", "v2"), ("p0", "p1"), ("log", "other"), ("Logger", "Other"),
                         ("get()", "last()"), ("v1", "v2")):
            changed = json.loads(json.dumps(point).replace(old, new))
            self.assertFalse(a.same_local_context(site, changed))
        self.assertFalse(a.same_local_context(dict(site, static=True), point))
        self.assertFalse(a.same_local_context(dict(site, patch_registers=["v0"]), point))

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

    def test_catalog_drift_invalidates_approval(self):
        args = self.request()
        args.approve = a.run(args, self.build)["approval"]
        with patch.dict(a.c.CATALOG, integrationDex=999), patch.object(a.subprocess, "run") as java:
            with self.assertRaisesRegex(ValueError, "approval"):
                a.run(args, self.build)
            java.assert_not_called()

    def test_swapped_scalar_requires_semantic_review(self):
        self.scalar_change()
        for source in (self.source.replace("v2, v0, v1", "v2, v1, v0"),
                       self.source.replace("getMinutes", "getSeconds")):
            method, = a.migration.methods(self.file, source)
            with self.assertRaisesRegex(ValueError, "semantic"):
                a.rebind(self.edit, self.site, method, 6 if "v2, v1, v0" in source else 8)

    def test_duplicate_target_across_dex(self):
        duplicate = self.root / "smali/sample/Test.smali"
        duplicate.parent.mkdir(parents=True)
        duplicate.write_text(self.source)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            a.run(self.request(), self.build)

    def test_helper_dependency_body_changes_approval(self):
        args = self.request()
        folder = self.root / "added/smali_classes7"
        folder.mkdir(parents=True)
        (folder / "Hook.smali").write_text(".class public LHook;\ninvoke-static {}, Lsample/API;->x()V\n")
        api = self.path.with_name("API.smali")
        api.write_text(".class public Lsample/API;\n.method public static x()V\nreturn-void\n.end method\n")
        patches = {self.file: {"edits": [{"sequence": {"helper": "Hook->run()V"}}]}}
        with patch.object(a, "prepare", return_value=(patches, {}, "")), patch.object(a.subprocess, "run") as java:
            args.approve = a.run(args, self.build)["approval"]
            api.write_text(api.read_text().replace("return-void", "nop\nreturn-void"))
            with self.assertRaisesRegex(ValueError, "approval"):
                a.run(args, self.build)
            java.assert_not_called()

    def test_reject_insertion_before_result_across_debug_lines(self):
        source = self.source.replace("    return-void", "    invoke-static {}, LX;->read()I\n"
                                     "    .line 22\n\n    move-result p1\n    return-void")
        self.path.write_text(source)
        point = dict(self.point, index=5, end=5, source_sha256=a.digest(source))
        with self.assertRaisesRegex(ValueError, "boundary"):
            a.prepare(self.root, [("result", self.edit, point)])
