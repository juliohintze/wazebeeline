"""Round-trip local review packets without invoking a model."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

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
        spec = json.loads((self.root / entry["file"]).read_bytes())["response"]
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
