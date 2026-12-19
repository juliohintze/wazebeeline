"""The label, field read and getter must agree even when names change."""
import unittest

import compatibility
import instruction_edit as instruction
import migration


class InstructionTests(unittest.TestCase):
    description = """const-string v1, ", meters="
invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;
iget p0, p0, LDistance;->z:I
invoke-virtual {v0, p0}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;"""

    def method(self, signature, body):
        return migration.Method("Distance", signature, {"public"}, "Distance.smali", 1, 8, body)

    def resolve(self, text, *getters):
        return instruction.getter([self.method("toString()Ljava/lang/String;", text), *getters], ", meters")

    def test_NAV03_missing_arrival_instruction(self):
        contract = compatibility.CATALOG["smali"]["navigation.instructions"]
        enum = " ".join(f'"{name}"' for name in contract["roundaboutNames"] + contract["guidanceNames"])
        self.assertEqual([], compatibility.missing_guidance(enum, contract))
        changed = enum.replace("APPROACHING_DESTINATION", "APPROACHING_STOP_POINT")
        self.assertEqual(["APPROACHING_DESTINATION"], compatibility.missing_guidance(changed, contract))

    def test_NAV02_missing_directional_maneuver(self):
        contract = compatibility.CATALOG["smali"]["navigation.instructions"]
        enum = " ".join(f'"{name}"' for name in contract["roundaboutNames"])
        self.assertEqual([], compatibility.missing_roundabouts(enum, contract))
        for name in ("ROUNDABOUT_U", "ROUNDABOUT_EXIT_RIGHT"):
            changed = enum.replace(f'"{name}"', '"RENAMED"')
            self.assertEqual([name], compatibility.missing_roundabouts(changed, contract))

    def test_renamed_getter_ignores_unrelated_integer_field(self):
        other = self.method("b()I", "iget v0, p0, LDistance;->a:I\nreturn v0")
        actual = self.method("q()I", "iget v0, p0, LDistance;->z:I\nreturn v0")
        self.assertEqual(("LDistance;->q()I", "I"), self.resolve(self.description, other, actual))
        with self.assertRaises(ValueError):
            self.resolve(self.description, other)
        with self.assertRaises(ValueError):
            self.resolve(self.description, actual, self.method("r()I", actual.body))

    def test_missing_duplicate_and_misleading_labels(self):
        actual = self.method("q()I", "iget v0, p0, LDistance;->z:I\nreturn v0")
        for bad in (self.description.replace("meters", "distance"),
                    self.description + "\n" + self.description,
                    self.description.replace("v0, p0", "v0, v1"),
                    self.description.replace("append(I)", "append(Z)")):
            with self.assertRaises(ValueError):
                self.resolve(bad, actual)

    def test_reject_wrong_constructor_or_live_register_after_site(self):
        signature = "<init>(Lcom/waze/navigate/a;Lcom/waze/navigate/a;Z)V"
        body = ".locals 1\nnop\nnop\nnop\nmove-object p1, p2\nreturn-void"
        with self.assertRaisesRegex(ValueError, "constructor boundary"):
            instruction.translate(None, self.method(signature, body), 5, [], {})
