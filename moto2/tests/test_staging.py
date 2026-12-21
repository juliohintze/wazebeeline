"""Offline whole-patch staging against independent synthetic inputs."""
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_batch as batch

s = batch.upgrade.staging
DECODED = Path(os.getenv("MOTO2_DECODED", s.c.ROOT / ("build/original-" + s.c.VERSION)))


class StageTests(unittest.TestCase):
    def setUp(self):
        fixture = batch.BatchTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root, self.build = fixture.root, fixture.build
        self.args = fixture.batch(renamed=True)
        self.args.control = False
        self.catalog = dict(version=s.c.VERSION, patches="smali-patches", dex=[6], integrationDex=11,
                            packages={"package.dex": dict(ids="APK-01")}, reflection={},
                            smali={"location.fix": dict(stem="One", ids="GPS-01", hooks={"old": "onLocation"}),
                                   "navigation.state": dict(stem="Two", ids="NAV-01",
                                                            hooks={"old": "onNavigationStateChanged"})})
        catalog = patch.object(s.c, "CATALOG", self.catalog)
        catalog.start()
        self.addCleanup(catalog.stop)
        self.origin = self.root / "edits.json"
        original = json.loads(self.origin.read_bytes())
        for row in original.values():
            row.update(inputSha256="1"*64, outputSha256="2"*64)
        self.origin.write_text(json.dumps(original))

    def stage(self):
        result = s.run(self.args, self.build)
        folder = Path(result["directory"])
        return result, folder, json.loads((folder / "plan.json").read_bytes())

    def test_all_changed_classes_block_one_plan(self):
        for file in self.root.glob("smali*/new/*.smali"):
            file.write_text(file.read_text() + "# stale source")
        result, folder, plan = self.stage()
        self.assertIsNone(result["approval"])
        self.assertFalse((folder / "draft").exists())
        self.assertEqual({"MovedOne", "MovedTwo"}, {Path(row["file"]).stem for row in plan["issues"]})
        for row in plan["issues"]:
            self.assertIn(row["file"], row["error"])
            self.assertIn("push(", row["method"])

    def test_moved_classes_and_updated_methods(self):
        before = self.origin.read_bytes()
        result, folder, plan = self.stage()
        self.assertEqual([], plan["issues"])
        self.assertEqual(2, result["sites"])
        self.assertEqual(["package.dex"], plan["pending_by_id"]["APK-01"])
        draft = folder / "draft"
        updated = json.loads((draft / "dependencies.json").read_bytes())
        self.assertEqual([4, 5], updated["dex"])
        self.assertEqual("MovedOne", updated["smali"]["location.fix"]["stem"])
        self.assertEqual({"push": "onLocation"}, updated["smali"]["location.fix"]["hooks"])
        self.assertEqual({"old": "onLocation"}, self.catalog["smali"]["location.fix"]["hooks"])
        self.assertEqual(before, self.origin.read_bytes())
        self.assertFalse((folder / "subset").exists())
        edits = json.loads((draft / "smali-patches/edits.json").read_bytes())
        for file, row in edits.items():
            self.assertIn("/new/", file)
            source = (self.root / file).read_text()
            self.assertEqual(s.a.digest(source), row["inputSha256"])
            self.assertEqual(s.a.digest(s.c.PATCH["patched_text"](source, row)), row["outputSha256"])
            self.assertEqual({"start", "end", "replacement"}, set(row["edits"][0]))

    def test_missing_proposal_blocks_assembly_and_lists_feature(self):
        self.args.responses.pop()
        result, folder, plan = self.stage()
        self.assertIsNone(result["approval"])
        self.assertIn("navigation.state", plan["pending_by_id"]["NAV-01"])
        self.assertFalse((folder / "draft").exists())
        self.args.approve = "invalid"
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.stage()
        self.assertFalse(list(self.build.rglob("assembled.sha256")))

    def test_missing_reflection_contract_blocks_approval(self):
        self.catalog["reflection"]["lost.service"] = dict(ids="NAV-01", contracts=["missing/Owner run()V"])
        result, _, plan = self.stage()
        self.assertIsNone(result["approval"])
        self.assertIn("lost.service", plan["pending_by_id"]["NAV-01"])

    def test_wrong_callback_cannot_refresh_catalog(self):
        self.catalog["smali"]["location.fix"]["hooks"]["old"] = "wrong"
        result, _, plan = self.stage()
        self.assertIsNone(result["approval"])
        self.assertIn("hook", plan["issues"][0]["error"])

    def test_reserved_dex(self):
        self.catalog["integrationDex"] = 5
        result, _, plan = self.stage()
        self.assertIsNone(result["approval"])
        self.assertIn("integration DEX", plan["issues"][0]["error"])

    def test_catalog_requires_every_source_class(self):
        original = json.loads(self.origin.read_bytes())
        original.popitem()
        self.origin.write_text(json.dumps(original))
        self.args.responses.pop()
        with self.assertRaisesRegex(ValueError, "patch set disagree"):
            self.stage()

    def test_stale_feature_mapping_requires_reanalysis(self):
        self.catalog["smali"]["location.fix"]["ids"] = "GPS-02"
        with self.assertRaisesRegex(ValueError, "source catalog"):
            self.stage()

    def test_missing_sibling_edit_blocks_the_whole_class(self):
        original = json.loads(self.origin.read_bytes())
        first = next(iter(original.values()))
        first["edits"].append(dict(first["edits"][0], start=12, end=12))
        self.origin.write_text(json.dumps(original))
        result, _, plan = self.stage()
        self.assertIsNone(result["approval"])
        self.assertIn("location.fix:12", plan["issues"][0]["error"])

    def test_reject_changed_catalog_after_preview(self):
        self.args.approve = self.stage()[0]["approval"]
        self.assertIsNotNone(self.args.approve)
        self.catalog["smali"]["location.fix"]["review"] = "Inspect provider"
        with self.assertRaisesRegex(ValueError, "approval changed"):
            self.stage()
        self.assertFalse(list(self.build.rglob("assembled.sha256")))

    @unittest.skipUnless(batch.JAR.is_file(), "requires local Apktool")
    def test_generated_patches_replay_in_isolation(self):
        self.args.apktool = batch.JAR
        self.args.approve = self.stage()[0]["approval"]
        result, folder, _ = self.stage()
        self.assertTrue(result["assembled"])
        self.assertEqual(2, len(list(folder.glob("*.dex"))))
        file = "smali_classes4/new/MovedOne.smali"
        self.assertIn("->onLocation(", (folder / "subset" / file).read_text())
        self.assertNotIn("->onLocation(", (self.root / file).read_text())


@unittest.skipUnless(DECODED.is_dir(), "requires the supported clean decode")
class RehearsalTests(unittest.TestCase):
    def test_relocate_location_class_and_replay_all_other_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(decoded=DECODED, control=True, index=None, responses=[], approve=None)
            control = s.run(args, root)
            folder = Path(control["directory"])
            self.assertEqual(0, control["blocked"])
            self.assertEqual("", (folder / "changes.diff").read_text())
            plan = json.loads((folder / "plan.json").read_bytes())
            original = json.loads((s.c.PATCHES / "edits.json").read_bytes())
            old = plan["mapping"]["location.fix"]["source"]
            owner = old.split("/", 1)[1][:-6]
            moved = owner.rpartition("/")[0] + "/zzx"
            new = f"smali_classes8/{moved}.smali"
            candidate = root / "candidate"
            for file in sorted(set(plan["inputs"]) | set(original)):
                dest = candidate / (new if file == old else file)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if file != old:
                    shutil.copyfile(DECODED / file, dest)
                    continue
                text = (DECODED / file).read_text(encoding="utf8")
                insertion = original[old]["edits"][0]["start"]
                method, = [m for m in s.m.methods(old, text) if m.line <= insertion < m.end]
                renamed = "stageFix" + s.m.descriptor(method.signature)
                text = text.replace(" " + method.signature + "\n", " " + renamed + "\n")
                text = text.replace(f"L{owner};", f"L{moved};")
                dest.write_bytes(("\n" + text).encode())

            sites = []
            _, changes = s.m.analyze(DECODED, candidate, sites)
            site, = [row for row in sites if row["file"] == old]
            self.assertEqual("review", site["status"])
            batch.upgrade.export_review(dict(mode="compare", reference=str(DECODED), candidate=str(candidate),
                                             sites=[site], changes=changes, checks=[], review_ids=site["ids"],
                                             packages=False), root)
            packet = json.loads((root / "site-001.json").read_bytes())
            answer = root / "answer.json"
            batch.upgrade.save(answer, dict(format=s.proposals.FORMAT, task_id=packet["response"]["task_id"],
                                            decision="propose", choice="site-1", reason="Controlled DEX move"))
            args = SimpleNamespace(decoded=candidate, control=False, index=root / "index.json",
                                   responses=[answer], approve=None)
            result = s.run(args, root)
            self.assertEqual((0, control["sites"]), (result["blocked"], result["sites"]))
            draft = Path(result["directory"]) / "draft"
            catalog = json.loads((draft / "dependencies.json").read_bytes())
            self.assertEqual({"stageFix": "onLocation"}, catalog["smali"]["location.fix"]["hooks"])
            self.assertIn(8, catalog["dex"])
            projected = json.loads((draft / "smali-patches/edits.json").read_bytes())
            self.assertEqual(original.pop(old)["edits"][0]["start"] + 1, projected.pop(new)["edits"][0]["start"])
            self.assertEqual(original, projected)
