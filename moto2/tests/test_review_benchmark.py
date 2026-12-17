"""Synthetic fixtures for the offline reviewer benchmark."""
import json
import unittest
from unittest.mock import Mock

import migration as m
import review_benchmark as benchmark


class ReviewBenchmarkTests(unittest.TestCase):
    def test_blind_order_hides_ranking_and_includes_alternatives(self):
        def method(name):
            return m.Method("sample/" + name, "a()V", {"public"}, "test.smali", 1, 4,
                            "const/4 v0, 0x0\nreturn-void")

        original, suggested, other = map(method, ("Old", "Next", "Alternative"))
        old = Mock()
        old.lookup.return_value = original
        new = Mock()
        new.lookup.return_value = suggested
        new.candidates.return_value = [suggested, other]
        row = dict(original=original.location(), change="ausente", ids=["NAV-01"],
                   candidates=[dict(**suggested.location(), score=99, evidence=["secret"])])
        orders = set()
        for seed in range(12):
            result, = benchmark.blind(old, new, [row], seed)
            self.assertEqual(result, benchmark.blind(old, new, [row], seed)[0])
            self.assertNotIn("score", json.dumps(result))
            self.assertNotIn("secret", json.dumps(result))
            self.assertEqual(2, len(result["candidates"]))
            orders.add(result["candidates"][0]["method"])
        self.assertEqual(2, len(orders))

    def test_manual_is_not_a_correct_mapping(self):
        fixture = dict(mappings={"a": {"target": "X"}, "b": {"target": "Y"}, "c": {"target": "Z"}},
                       removed=["removed"], redesigned=["changed"])
        tasks = {name: (dict(label=name, file=name), {"candidate-1": {"method": target}})
                 for name, target in zip(("a", "b", "c", "removed", "changed"), "XYWWX")}
        manual = dict(decision="manual", choice=None)
        proposal = dict(decision="propose", choice="candidate-1", target={"method": "X"})
        decisions = {"a": proposal, "b": manual, "c": manual, "removed": manual, "changed": proposal}
        summary = benchmark.evaluate(tasks, decisions, fixture)["summary"]
        self.assertEqual(1, summary["correct"])
        self.assertEqual(1, summary["abstained"])
        self.assertEqual(2, summary["manual_required"])
        self.assertEqual(1, summary["wrong"])
        self.assertEqual(2, summary["available"])
        self.assertFalse(benchmark.evaluate(tasks, {key: manual for key in tasks}, fixture)["passed"])
        decisions["b"] = dict(proposal, target={"method": "Y"})
        decisions["changed"] = manual
        self.assertTrue(benchmark.evaluate(tasks, decisions, fixture)["passed"])
        self.assertEqual(5, benchmark.evaluate(tasks, {}, fixture)["summary"]["unanswered"])
        tasks.pop("removed")
        with self.assertRaises(ValueError):
            benchmark.evaluate(tasks, decisions, fixture)
