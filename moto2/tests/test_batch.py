"""Exercise several reviewed site responses through the offline overlay workflow."""
import json
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_upgrade import upgrade

a = upgrade.adaptation
JAR = Path(os.getenv("APKTOOL_JAR", a.c.ROOT / "build/local-tools/apktool_3.0.3.jar"))


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.build = self.root / "build"
        patches = patch.object(a.c, "PATCHES", self.root)
        patches.start()
        self.addCleanup(patches.stop)

    def batch(self, duplicate=False, merged=False, existing=False, renamed=False):
        sites, edits = [], {}
        for i, owner in enumerate(("One", "Two")):
            file = f"smali_classes{i+4}/old/{owner}.smali"
            target = "One" if merged else owner
            if renamed:
                target = "Moved" + target
            path = f"smali_classes{4 if merged else i+4}/new/{target}.smali"
            method = "push(Landroid/location/Location;Z)V"
            source = (f".class public Lnew/{target};\n.super Ljava/lang/Object;\n"
                      f".method public {method}\n    .locals 0\n    nop\n    return-void\n.end method\n")
            if i and existing:
                source = source.replace("    nop", "    invoke-static/range {p1 .. p1}, "
                                        "LMoto2Waze;->onLocation(Landroid/location/Location;)V")
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(source.encode())
            index = 4+i
            reg, callback = ("p1", "onLocation(Landroid/location/Location;)V") if not i or duplicate else (
                "p2", "onNavigationStateChanged(Z)V")
            edit = dict(start=index, end=index, replacement=[
                f"    invoke-static {{{reg}}}, LMoto2Waze;->{callback}\n"])
            edits[file] = dict(edits=[edit])
            point = dict(file=path, index=index, end=index, static=False, method=f"Lnew/{target};->{method}",
                         source_sha256=a.digest(source))
            dependency, feature = ("location.fix", "GPS-01") if reg == "p1" else ("navigation.state", "NAV-01")
            sites.append(dict(file=file, dependency=dependency, index=index, ids=[feature],
                              original={"method": f"Lold/{owner};->{method}"}, status="review",
                              anchor="before", suggestions=[point], edit_sha256=a.migration.edit_digest(edit),
                              static=False, patch_registers=[reg]))
        (self.root / "edits.json").write_text(json.dumps(edits))
        review = Path(tempfile.mkdtemp(dir=self.root))
        upgrade.export_review(dict(mode="compare", sites=sites, changes=[], checks=[], reference="old",
                                   candidate="new", review_ids=[], packages=False), review)
        responses = []
        for i in (1, 2):
            packet = json.loads((review / f"site-{i:03}.json").read_bytes())
            path = review / f"answer-{i}.json"
            path.write_text(json.dumps(dict(format=a.proposals.FORMAT, task_id=packet["response"]["task_id"],
                                            decision="propose", choice="site-1", reason="Check the input")))
            responses.append(path)
        return SimpleNamespace(decoded=self.root, historical=False, index=review / "index.json",
                               responses=responses, approve=None, apktool="mock.jar")

    def test_independent_sites_have_order_independent_approval(self):
        args = self.batch()
        preview = a.run(args, self.build)
        self.assertEqual(2, preview["insertions"])
        args.responses.reverse()
        args.approve = preview["approval"]
        with patch.object(a.subprocess, "run") as java:
            result = a.run(args, self.build)
            self.assertEqual(2, java.call_count)
        self.assertEqual(2, len(list((Path(result["directory"]) / "overlay").rglob("*.smali"))))

    def test_duplicate_callback_in_different_classes(self):
        args = self.batch(duplicate=True)
        for response in args.responses:
            self.assertEqual(1, a.run(SimpleNamespace(**{**vars(args), "responses": [response]}),
                                      self.build)["insertions"])
        with self.assertRaisesRegex(ValueError, "Duplicate callback"):
            a.run(args, self.build)

    def test_callback_already_present_in_other_selected_class(self):
        with self.assertRaisesRegex(ValueError, "Duplicate callback"):
            a.run(self.batch(existing=True), self.build)

    @unittest.skipUnless(JAR.is_file(), "requires the local Apktool jar")
    def test_real_two_dex_assembly(self):
        args = self.batch()
        args.apktool = JAR
        preview = a.run(args, self.build)
        plan = json.loads((Path(preview["directory"]) / "plan.json").read_bytes())
        self.assertEqual(2, len(plan["review"]))
        args.approve = preview["approval"]
        output = Path(a.run(args, self.build)["directory"])
        self.assertEqual(args.approve, (output / "assembled.sha256").read_text())
        for dex, name, hook in ((4, "One", "onLocation"), (5, "Two", "onNavigationStateChanged")):
            data = (output / f"smali_classes{dex}.dex").read_bytes()
            self.assertTrue(data.startswith(b"dex\n"))
            self.assertIn(f"Lnew/{name};".encode(), data)
            self.assertIn(hook.encode(), data)
            self.assertNotIn(hook, (self.root / f"smali_classes{dex}/new/{name}.smali").read_text())

    def test_distinct_edits_converging_on_one_method(self):
        with self.assertRaisesRegex(ValueError, "same method"):
            a.run(self.batch(merged=True), self.build)
        self.assertFalse(self.build.exists())

    def test_old_approval_cannot_cross_analysis_runs(self):
        approval = a.run(self.batch(), self.build)["approval"]
        args = self.batch()
        args.approve = approval
        with patch.object(a.subprocess, "run") as java, self.assertRaisesRegex(ValueError, "approval"):
            a.run(args, self.build)
        java.assert_not_called()

    def test_changed_review_reason_requires_new_approval(self):
        args = self.batch()
        args.approve = a.run(args, self.build)["approval"]
        path = args.responses[0]
        response = json.loads(path.read_bytes())
        path.write_text(json.dumps(dict(response, reason="Different evidence")))
        with patch.object(a.subprocess, "run") as java, self.assertRaisesRegex(ValueError, "approval"):
            a.run(args, self.build)
        java.assert_not_called()

    def test_mixed_candidate_metadata(self):
        args = self.batch()
        index = json.loads(args.index.read_bytes())
        args.index.write_text(json.dumps(dict(index, candidate="other")))
        with self.assertRaisesRegex(ValueError, "analysis"):
            a.run(args, self.build)

    def test_changed_feature_ids(self):
        args = self.batch()
        index = json.loads(args.index.read_bytes())
        index["tasks"][1]["ids"] = ["NAV-02"]
        args.index.write_text(json.dumps(index))
        with self.assertRaisesRegex(ValueError, "analysis"):
            a.run(args, self.build)

    def test_two_task_labels_cannot_reuse_one_source_edit(self):
        args = self.batch(duplicate=True)
        index = json.loads(args.index.read_bytes())
        entry = index["tasks"][1]
        path = args.index.parent / entry["file"]
        packet = json.loads(path.read_bytes())
        first = json.loads((path.parent / "site-001.json").read_bytes())["site"]
        packet["site"].update(file=first["file"], index=first["index"], dependency="navigation.state",
                              edit_sha256=first["edit_sha256"])
        path.write_text(json.dumps(packet))
        entry.update(label="navigation.state:4", sha256=sha256(path.read_bytes()).hexdigest())
        args.index.write_text(json.dumps(index))
        with self.assertRaisesRegex(ValueError, "Duplicate source edit"):
            a.run(args, self.build)
