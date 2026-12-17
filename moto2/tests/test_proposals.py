"""Round-trip local review packets without invoking a model."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_upgrade import upgrade


class ProposalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index = self.root / "index.json"
        change = dict(original={"method": "LA;->a()V"}, dependencies=["navigation.progress"],
                      ids=["NAV-04"], candidates=[{"method": "LB;->b()V"}])
        site = dict(dependency="navigation.progress", index=1, file="a", original=change["original"],
                    ids=change["ids"], suggestions=[dict(index=7, end=7)])
        self.data = dict(mode="compare", reference="old", candidate="new", packages=True,
                         sites=[site], changes=[change], review_ids=change["ids"],
                         native=dict(routines=dict(first=dict(candidates=[dict(offset="0x20")]),
                                                   other=dict(candidates=[]))),
                         checks=[dict(check="a", ids=change["ids"], errors=["changed"])])
        upgrade.export_review(self.data, self.root)
        self.tasks = json.loads(self.index.read_bytes())["tasks"]

    def answer(self, number, **overrides):
        entry = self.tasks[number]
        spec = json.loads((self.index.parent / entry["file"]).read_bytes())["response"]
        answer = dict(format=spec["format"], task_id=spec["task_id"], decision="manual",
                      choice=None, reason="Need caller evidence.")
        answer.update(overrides)
        path = self.root / f"answer-{number}.json"
        path.write_text(json.dumps(answer), encoding="utf8")
        return path

    def run_cli(self, code, *paths):
        with redirect_stdout(StringIO()) as out:
            status = upgrade.main(["validate", str(self.index), *map(str, paths)])
        self.assertEqual(code, status, out.getvalue())
        return json.loads(out.getvalue())

    def test_index_cannot_relabel_method_for_scoring(self):
        index = json.loads(self.index.read_bytes())
        index["tasks"][1]["label"] = "LOther;->a()V"
        self.index.write_text(json.dumps(index), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "label"):
            upgrade.proposals.load_tasks(self.index)

    def test_all_kinds_resolve_only_local_targets(self):
        report = self.run_cli(0, self.answer(0, decision="propose", choice="site-1"),
                              self.answer(1, decision="propose", choice="candidate-1"), self.answer(2),
                              self.answer(3, decision="propose", choice="first-1"), self.answer(4), "--complete")
        self.assertTrue(report["complete"] and report["review_only"])
        targets = [row["target"] for row in report["decisions"]]
        self.assertEqual(7, targets[0]["index"])
        self.assertEqual("LB;->b()V", targets[1]["method"])
        self.assertEqual("0x20", targets[3]["offset"])
        self.assertIsNone(targets[2])

    def test_invalid_choices_fields_and_decision_types(self):
        for fields in [dict(decision="propose", choice="site-2"), dict(choice="site-1"),
                       dict(reason=" "), dict(reason="x"*2001), dict(decision="apply"),
                       dict(command="unused"), dict(task_id=[]), dict(format="unknown")]:
            self.assertFalse(self.run_cli(1, self.answer(0, **fields))["valid"])
        self.run_cli(1, self.answer(2, decision="propose", choice="site-1"))
        self.run_cli(1, self.answer(4, decision="propose", choice="first-1"))

    def test_partial_duplicate_and_malformed_answers(self):
        path = self.answer(0)
        self.assertFalse(self.run_cli(0, path)["complete"])
        self.run_cli(1, path, "--complete")
        self.assertEqual([], self.run_cli(1, path, path)["decisions"])
        for raw in ('{"choice":null,"choice":null}', '[]', '{"reason": NaN}', 'x'*65537):
            path.write_text(raw, encoding="utf8")
            self.run_cli(1, path)

    def test_changed_packet_and_stale_answer(self):
        path = self.answer(0)
        other = self.root / "other"
        other.mkdir()
        upgrade.export_review(self.data, other)
        self.index = other / "index.json"
        self.run_cli(1, path)
        (other / self.tasks[0]["file"]).write_text("{}", encoding="utf8")
        self.assertIn("Task changed", self.run_cli(2, path)["error"])

    def batch(self, name, answers):
        folder = self.root / name
        folder.mkdir()
        for number, fields in answers.items():
            target = folder / self.tasks[number]["file"]
            target.write_bytes(self.answer(number, **fields).read_bytes())
        return folder

    def retry(self, status, *args):
        with patch.object(upgrade, "BUILD", self.root), redirect_stdout(StringIO()) as out:
            result = upgrade.main(["retry", str(self.index), *map(str, args)])
        self.assertEqual(status, result, out.getvalue())
        return json.loads(out.getvalue())

    def test_retry_keeps_valid_decisions_and_only_exports_pending_tasks(self):
        original = self.index.read_bytes()
        first = self.batch("a", {0: dict(decision="propose", choice="site-1"),
                                 1: dict(decision="propose", choice="invented"), 2: {}})
        summary = self.retry(1, first)
        self.assertEqual((2, 1, 3), (summary["decisions"], summary["manual"], summary["pending"]))
        queue = Path(summary["queue"])
        self.assertEqual({self.tasks[i]["file"] for i in (1, 3, 4)}, {p.name for p in queue.iterdir()})
        packet = json.loads((queue / self.tasks[1]["file"]).read_bytes())
        self.assertEqual(2, packet["feedback"]["attempt"])
        self.assertIn("candidate-1", packet["feedback"]["error"])
        self.assertEqual(self.tasks[1]["task_id"], packet["response"]["task_id"])
        second = self.batch("b", {1: dict(decision="propose", choice="candidate-1"),
                                  3: dict(decision="propose", choice="first-1"), 4: {}})
        final = self.retry(1, first, second)
        self.assertTrue(final["complete"])
        self.assertEqual((5, 2, 0), (final["decisions"], final["manual"], final["pending"]))
        self.assertTrue(queue.is_dir())
        self.assertNotEqual(summary["queue"], final["queue"])
        self.assertEqual(original, self.index.read_bytes())

    def test_retry_exhaustion_does_not_count_missing_answers(self):
        first = self.batch("a", {0: {}})
        (first / self.tasks[0]["file"]).write_bytes(b"{")
        second = self.batch("b", {0: dict(task_id="stale")})
        summary = self.retry(1, first, second, "--max-attempts", 2)
        self.assertEqual(1, summary["exhausted"])
        self.assertEqual(4, summary["pending"])
        report = json.loads(Path(summary["report"]).read_bytes())
        self.assertEqual(2, len(report["attempts"][self.tasks[0]["file"]]))
        self.assertEqual([], report["attempts"][self.tasks[1]["file"]])
        self.assertFalse(report["complete"])

    def test_retry_rejects_duplicate_rounds_closed_tasks_and_unexpected_files(self):
        first = self.batch("a", {0: {}})
        again = self.batch("b", {0: dict(decision="propose", choice="site-1")})
        self.retry(2, first, first)
        self.retry(2, first, again)
        self.retry(2, first, "--max-attempts", 0)
        (again / "unknown.json").write_text("{}")
        self.retry(2, again)

    def test_retry_success_after_correction(self):
        self.data.update(checks=[], sites=[], native=dict(routines={}))
        folder = self.root / "only"
        folder.mkdir()
        upgrade.export_review(self.data, folder)
        self.index = folder / "index.json"
        self.tasks = json.loads(self.index.read_bytes())["tasks"]
        first = self.batch("a", {0: dict(reason="")})
        second = self.batch("b", {0: dict(decision="propose", choice="candidate-1")})
        self.assertEqual(1, self.retry(0, first, second)["decisions"])
