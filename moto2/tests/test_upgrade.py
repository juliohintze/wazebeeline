"""Orchestration tests without a phone, signing key or changes to Git."""
from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SPEC = importlib.util.spec_from_file_location("upgrade", Path(__file__).resolve().parents[1] / "tools/upgrade.py")
upgrade = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(upgrade)


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_dirty_checkpoint_and_conflicting_tag_are_rejected(self):
        with patch.object(upgrade, "git", return_value=" M file") as git:
            with self.assertRaises(ValueError):
                upgrade.checkpoint()
            git.assert_called_once_with("status", "--porcelain")
        with patch.object(upgrade, "git", side_effect=["", "a"*40, "existing", "b"*40]) as git:
            with self.assertRaises(ValueError):
                upgrade.checkpoint()
            self.assertEqual(4, git.call_count)

    def test_checkpoint_is_idempotent(self):
        head = "a"*40
        with patch.object(upgrade, "git", side_effect=["", head, "", ""]) as git, redirect_stdout(StringIO()):
            upgrade.checkpoint()
            git.assert_called_with("tag", f"pre-upgrade-{upgrade.c.VERSION}-{head[:12]}", head)
        with patch.object(upgrade, "git", side_effect=["", head, "existing", head]) as git, redirect_stdout(StringIO()):
            upgrade.checkpoint()
            self.assertEqual("rev-parse", git.call_args.args[0])

    def test_build_verifies_exact_stage_and_propagates_failure(self):
        module = SimpleNamespace(build=Mock(return_value=self.root))
        with patch.dict(sys.modules, build=module), patch.object(upgrade, "verify", return_value=1) as verify:
            self.assertEqual(1, upgrade.main(["build"]))
            module.build.assert_called_once_with(upgrade.c.APKS)
            verify.assert_called_once_with(self.root / "decoded", self.root / "signed")

    def test_bad_split_stops_before_running_tests(self):
        (self.root / "base.apk").write_bytes(b"changed")
        with patch.object(upgrade.c, "APKS", self.root), patch.object(upgrade.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                upgrade.verify()
            run.assert_not_called()

    def test_review_export_and_exit_code(self):
        (self.root / "smali").mkdir()
        change = dict(original={"method": "LExample;->run()V"}, dependencies=["navigation.progress"],
                      ids=["NAV-04"])
        site = dict(dependency="navigation.progress", index=1, file="a", original=change["original"],
                    ids=change["ids"])
        data = dict(mode="compare", reference="old", candidate="new", packages=False,
                    sites=[site], changes=[change], review_ids=change["ids"],
                    checks=[dict(check="a", ids=change["ids"], errors=["changed"])])
        folders = set()
        with patch.object(upgrade, "BUILD", self.root), patch.object(upgrade.migration, "run", return_value=data):
            for _ in range(2):
                with redirect_stdout(StringIO()) as out:
                    status = upgrade.main(["analyze", str(self.root), "--reference", str(self.root), "--json"])
                self.assertEqual(1, status)
                index = Path(json.loads(out.getvalue())["index"])
                folders.add(index.parent)
                tasks = json.loads(index.read_text(encoding="utf8"))["tasks"]
                self.assertEqual(["site", "method", "check"], [task["kind"] for task in tasks])
                for task in tasks:
                    packet = json.loads((index.parent / task["file"]).read_text(encoding="utf8"))
                    self.assertTrue(packet["review_only"])
        self.assertEqual(2, len(folders))

    def test_missing_candidate_fails_without_creating_a_report(self):
        with patch.object(upgrade, "BUILD", self.root), redirect_stdout(StringIO()) as out:
            self.assertEqual(2, upgrade.main(["analyze", str(self.root / "missing"), "--json"]))
        self.assertIn("error", json.loads(out.getvalue()))
        self.assertFalse(list(self.root.iterdir()))
