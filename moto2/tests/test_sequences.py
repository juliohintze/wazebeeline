"""Coupled insertion checks against synthetic methods and local helper classes."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import migration
import sequences as seq


class SequenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.site = dict(static=False, original=dict(method="LOld;->a(LUpdate;)V"), anchor="entry",
                         copied={"80": "invoke-virtual {p1}, LUpdate;->meters()I", "90": "move-result v0"})
        self.edit = dict(start=5, end=5, replacement=[
            80, 90, "    invoke-static {v0}, LMoto2Waze;->distance(I)V\n"])

    def translate(self, body, start=2, signature="b(LUpdate;)V", owner="New"):
        method = migration.Method(owner, signature, set(), "New.smali", 1, 20, body)
        return seq.translate(self.root, self.edit, self.site, method, start)

    def test_minutes_require_explicit_units_and_unused_scratch(self):
        signature = f"b({seq.ETA})V"
        self.site["original"]["method"] = "LOld;->" + signature
        self.edit["replacement"] = seq.MINUTES
        body = (f".locals 5\ninvoke-virtual {{p1}}, {seq.ETA}->getCurrentDurationMinutes()I\n"
                "move-result v2\niget-object v3, p0, LNew;->h:Ljava/lang/String;\nreturn-void")
        self.assertEqual("minutes", self.translate(body, 4, signature)[1]["unit"])
        for bad in (body.replace("Minutes", "Seconds"), body.replace("v3", "v4")):
            with self.assertRaisesRegex(ValueError, "duration"):
                self.translate(bad, 4, signature)

    def test_main_page_constructor_must_consume_the_original_list(self):
        ops = [(1, 'const-string v1, "settings_main"'),
               (2, "invoke-direct/range {v0 .. v6}, Lcom/waze/settings/tree/d/o;-><init>("
                   "Ljava/lang/String;Ljava/lang/String;LA;LB;Ljava/util/List;I)V")]
        self.assertTrue(seq.main_list(ops, "v5"))
        self.assertFalse(seq.main_list(ops, "v4"))
        ops.insert(1, (1, "const/4 v5, 0x0"))
        self.assertFalse(seq.main_list(ops, "v5"))

    def test_getter_needs_matching_type_local_and_receiver(self):
        body = ".locals 1\ninvoke-virtual {p1}, LUpdate;->meters()I\nmove-result v0\nreturn-void"
        lines, _ = self.translate(body)
        self.assertEqual("    move-result v0\n", lines[1])
        for invalid in (body.replace(".locals 1", ".locals 0"), body.replace("meters", "seconds"),
                        body.replace("p1", "p0")):
            with self.assertRaises(ValueError):
                self.translate(invalid)
        self.site["copied"]["80"] = self.site["copied"]["80"].replace("()I", "()Z")
        with self.assertRaises(ValueError):
            self.translate(body.replace("()I", "()Z"))

    def test_renamed_list_factory_reuses_the_return_register(self):
        before = ["aput-object v0, v1, v2", "invoke-static {v1}, La/b;->a([Ljava/lang/Object;)Ljava/util/List;",
                  "move-result-object v5"]
        self.site.update(context=dict(before=before), copied={"10": before[-1]}, anchor="after")
        self.edit["replacement"] = ["    " + seq.invoke("v5", seq.PAGE) + "\n", 10]
        body = "\n".join(before).replace("La/b;->a", "Lc/d;->z").replace("v5", "v7")
        lines, evidence = self.translate(body, 4)
        self.assertEqual("v7", evidence["register"])
        self.assertIn("{v7}", lines[0])
        self.assertEqual("    move-result-object v7\n", lines[1])
        for invalid in (body.replace("v7", "v16"), body.replace("{v1}", "{v2}"),
                        body.replace("List;", "Set;"), body.replace("move-result-object", "move-result")):
            with self.assertRaises(ValueError):
                self.translate(invalid, 4)

    def test_resume_requires_super_call_and_absent_helper(self):
        self.edit["replacement"] = [seq.ATTACH + "\n", seq.invoke("p0", seq.RADAR) + "\n"]
        self.site["original"]["method"] = "Lcom/waze/MainActivity;->onResume()V"
        args = (2, "onResume()V", "com/waze/MainActivity")
        body = "invoke-super {p0}, Lx/y;->onResume()V"
        self.translate(body, *args)
        with self.assertRaises(ValueError):
            self.translate(body.replace("onResume", "onPause"), *args)
        path = self.root / "smali/com/waze/rtalerts/Moto2RadarQuery.smali"
        path.parent.mkdir(parents=True)
        path.write_text(".class public Lcom/waze/rtalerts/Moto2RadarQuery;\n")
        with self.assertRaisesRegex(ValueError, "already present"):
            self.translate(body, *args)

    def test_spacing_pair_requires_same_method_join_and_order(self):
        def part(kind, target="new", join=":cond_0"):
            return dict(sequence=dict(kind=kind, original="old", target=target, join=join))
        branch, label = part("spacing_branch"), part("spacing_target")
        seq.validate_pairs([branch, label])
        for group in ([branch], [label], [label, branch], [branch, label, label],
                      [branch, part("spacing_target", target="other")],
                      [branch, part("spacing_target", join=":cond_1")]):
            with self.assertRaisesRegex(ValueError, "both TPMS"):
                seq.validate_pairs(group)

    def test_spacing_rewrites_owner_but_preserves_registers_and_control_flow(self):
        field = "iget-object v1, p0, Lcom/waze/settings/ab;->f:Lcom/waze/settings/tree/g;"
        body = ["if-nez v1, :cond_0", field, "const/4 v4, 0x0", "if-eq v1, v4, :cond_0",
                "new-instance v1, Lcom/waze/settings/tree/d/r;", ":cond_0", field]
        self.site.update(original={"method": "Lcom/waze/settings/ab;->x()V"},
                         spacing_region=migration.patch_sites.spacing_region(list(enumerate(body)), 1))
        self.edit["replacement"] = [field, "instance-of v1, v1, Lcom/waze/settings/TpmsPage;",
                                    "if-nez v1, :tpms_header_spacing"]
        changed = "\n".join(body).replace("/ab;", "/cd;")
        args = (2, "x()V", "com/waze/settings/cd")
        lines, _ = self.translate(changed, *args)
        self.assertIn("Lcom/waze/settings/cd;->f", lines[0])
        for invalid in (changed.replace("v4", "v5"), changed.replace("if-eq ", "if-ne "),
                        changed + "\n:tpms_header_spacing", changed.replace("->f:", "->g:")):
            with self.assertRaises(ValueError):
                self.translate(invalid, *args)

    def test_service_uses_actual_join_and_requires_p0_overwrite(self):
        self.site["original"]["method"] = "Lcom/waze/WazeAppService;->onDestroy()V"
        self.edit["replacement"] = [seq.KEEP, "move-result p0", "if-nez p0, :cond_1"]
        body = ("invoke-static {v0, p0}, Lx;->equals(II)Z\nmove-result p0\nif-eqz p0, :cond_9\n"
                "invoke-static {}, Lcom/waze/NativeManager;->g()Lcom/waze/NativeManager;\n"
                "move-result-object p0\ninvoke-virtual {p0}, Lcom/waze/NativeManager;->bd()V\n"
                ':cond_9\nconst-string p0, "Service destroyed"')
        args = (4, "onDestroy()V", "com/waze/WazeAppService")
        lines, _ = self.translate(body, *args)
        self.assertEqual("    if-nez p0, :cond_9\n", lines[-1])
        for invalid in (body.replace("const-string p0", "const-string v0"),
                        body.replace("if-eqz", "if-nez"), body.replace("bd()V", "bd()I"),
                        body.replace(":cond_9", ":cond_2", 1), body + "\n:cond_9"):
            with self.assertRaises(ValueError):
                self.translate(invalid, *args)

    def test_helper_closure_handles_cycles_and_rejects_unresolved_calls(self):
        folder = self.root / "added/smali_classes7"
        folder.mkdir(parents=True)
        for owner, other in (("One", "Two"), ("Two", "One"), ("Unused", "One")):
            (folder / (owner + ".smali")).write_text(
                f".class public L{owner};\n.field public ref:L{other};\n")
        patches = {"file": {"edits": [{"sequence": {"helper": "One->run()V"}}]}}
        with patch.object(seq.c, "PATCHES", self.root):
            result = seq.dependencies(self.root, patches)
            self.assertEqual({"smali_classes7/One.smali", "smali_classes7/Two.smali"}, set(result))
            (folder / "Two.smali").write_text(".class public LTwo;\ninvoke-static {}, LMissing;->call()V\n")
            with self.assertRaisesRegex(ValueError, "Incompatible helper"):
                seq.dependencies(self.root, patches)
