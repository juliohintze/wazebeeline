"""Exercise historical scoring without local APKs, decoded trees or Git history."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import history_check as history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).with_name("history-5.28-5.29.json")
        self.fixture = json.loads(path.read_text(encoding="utf8"))
        self.rows = {}
        for group, entries in self.fixture.items():
            status = {"changed": "alterado", "moved": "movido"}.get(group, "ausente")
            for source in entries:
                self.rows[source] = dict(original={"method": source}, change=status, candidates=[])
        self.targets = set()
        for source, case in self.fixture["mappings"].items():
            self.targets.add(case["target"])
            self.rows[source]["candidates"] = [dict(method=case["target"], score=90)]

    def score(self):
        with patch.object(history, "resolve", side_effect=lambda tree, name: name in self.targets):
            return history.evaluate(124, list(self.rows.values()), self.fixture, None)

    def test_improvements_are_allowed_and_ties_are_not_clear_hits(self):
        self.assertEqual([], self.score()["errors"])
        self.rows["Lcom/waze/favorites/j;->a(Lg/h/a/l;)V"]["candidates"].append(
            dict(method="Lcom/waze/favorites/k;->d(Lg/h/a/l;)V", score=90))
        report = self.score()
        self.assertEqual([], report["errors"])
        self.assertEqual(47, report["summary"]["first"])
        self.assertEqual(46, report["summary"]["clear_first"])

    def test_lost_rank_and_missing_change_fail(self):
        source = next(s for s, case in self.fixture["mappings"].items() if case.get("clear"))
        self.rows[source]["candidates"] = []
        del self.rows[self.fixture["removed"][0]]
        errors = self.score()["errors"]
        self.assertTrue(any("Lost rank" in error for error in errors))
        self.assertTrue(any("Expected ausente" in error for error in errors))

    def test_wrong_venue_getter_cannot_be_a_clear_suggestion(self):
        source = "Lcom/waze/az/d/n;->C()Ljava/lang/String;"
        self.rows[source]["candidates"] = [
            dict(method="Lcom/waze/ba/d/n;->C()Ljava/lang/String;", score=100)]
        self.assertTrue(any("Wrong unambiguous" in e for e in self.score()["errors"]))
