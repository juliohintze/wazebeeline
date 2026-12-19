"""Managed JNI checks against synthetic inheritance trees."""
import json
from pathlib import Path
import tempfile
import unittest

import predicates as p


class PredicateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dex = self.root / "smali_classes5"
        self.mid = "com/waze/Intermediate"
        self.write(p.ROOT, self.mid)
        self.write(self.mid, p.BASE)
        self.source = self.write(p.BASE, "java/lang/Object")
        end = len(self.source.splitlines())
        self.point = dict(file="smali_classes5/" + p.BASE + ".smali", index=end, end=end)
        patches = json.loads((p.c.PATCHES / "edits.json").read_bytes())
        self.edit, = patches[self.point["file"]]["edits"]

    def write(self, owner, parent, name="run()V"):
        path = self.dex / (owner + ".smali")
        path.parent.mkdir(parents=True, exist_ok=True)
        text = f".class public L{owner};\n.super L{parent};\n.method public {name}\n.end method\n"
        path.write_text(text)
        return text

    def test_legacy_append_reports_missing_waypoint(self):
        row = p.validate(self.root, self.source, self.edit, self.point)
        self.assertEqual([], row["predicates"]["missing"])
        self.assertTrue(row["predicates"]["native_review_required"])
        legacy = p.check_methods(self.edit).split(".end method")[0] + ".end method\n"
        old = dict(self.edit, replacement=[legacy])
        with self.assertRaises(ValueError):
            p.validate(self.root, self.source, old, self.point)
        row = p.validate(self.root, self.source, old, dict(self.point, legacy=True))
        self.assertEqual(["consumeMoto2WaypointJNI()Z", "isMoto2ReadyJNI()Z"], row["predicates"]["missing"])
        self.assertNotIn("consumeMoto2WaypointJNI", "".join(row["replacement"]))

    def test_collision_cycle_and_wrong_boundary(self):
        with self.assertRaises(ValueError):
            p.validate(self.root, self.source, self.edit, dict(self.point, index=1, end=1))
        self.write(self.mid, p.BASE, "isMoto2ConnectedJNI()Z")
        with self.assertRaisesRegex(ValueError, "Existing JNI"):
            p.validate(self.root, self.source, self.edit, self.point)
        self.write(self.mid, p.ROOT)
        with self.assertRaisesRegex(ValueError, "cyclic"):
            p.validate(self.root, self.source, self.edit, self.point)

    def test_reject_wrong_signature_and_inverted_guard(self):
        text = p.check_methods(self.edit)
        for bad in (text.replace("()Z", "()I"), text.replace("if-eqz", "if-nez"),
                    text.replace("isBeelineConnected", "shouldKeepWazeAlive"), text + ".field public unrelated:I\n"):
            with self.assertRaises(ValueError):
                p.check_methods(dict(self.edit, replacement=[bad]))
