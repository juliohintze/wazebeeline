"""Small, original smali fixtures for the migration report. No APK required."""
import json
from argparse import Namespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compatibility as c
import migration as m


def source(name="ch", method="a", value="0x1", line=5):
    return f""".class public Lexample/{name};
.super Ljava/lang/Object;

.method public {method}(I)V
    .locals 1
    .line {line}
    const/4 v0, {value}
    invoke-static {{p1, v0}}, Ljava/lang/Math;->max(II)I
    return-void
.end method
"""


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.old = self.folder / "old"
        self.new = self.folder / "new"
        self.target = {("example/ch", "a(I)V"): {"NAV-02"}}
        self.write(self.old, "ch", source())

    def write(self, root, name, body, dex="smali_classes7"):
        path = root / dex / "example" / (name + ".smali")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode())
        return path

    def changes(self):
        count, rows = m.compare(m.Tree(self.old), m.Tree(self.new), self.target)
        self.assertEqual(1, count)
        return rows

    def test_line_numbers_are_not_behavior(self):
        self.write(self.new, "ch", source(line=900))
        self.assertEqual([], self.changes())

    def test_changed_body_with_same_signature(self):
        self.write(self.new, "ch", source(value="0x2"))
        row, = self.changes()
        self.assertEqual("alterado", row["change"])
        self.assertEqual(row["original"]["method"], row["current"]["method"])
        self.assertEqual(["NAV-02"], row["ids"])

    def test_changed_dex(self):
        self.write(self.new, "ch", source(), "smali_classes5")
        row, = self.changes()
        self.assertEqual("movido", row["change"])
        self.assertEqual("smali_classes5/example/ch.smali", row["current"]["file"])

    def test_class_and_method_renamed_across_dex(self):
        self.write(self.new, "cq", source("cq", "z"), "smali_classes8")
        self.write(self.new, "noise", source("noise").replace("a(I)V", "a(J)V"))
        row, = self.changes()
        self.assertEqual("ausente", row["change"])
        hit, = row["candidates"]
        self.assertEqual("Lexample/cq;->z(I)V", hit["method"])
        self.assertEqual("smali_classes8/example/cq.smali", hit["file"])
        self.assertEqual(4, hit["line"])
        self.assertEqual(100, hit["score"])
        self.assertEqual(3, len(hit["evidence"]))

    def test_ambiguous_matches_are_ranked_and_capped(self):
        for name in ("cc", "ca", "cd", "cb"):
            self.write(self.new, name, source(name))
        row, = self.changes()
        self.assertIn("Ambíguo", row["review"])
        self.assertEqual(["Lexample/ca;->a(I)V", "Lexample/cb;->a(I)V", "Lexample/cc;->a(I)V"],
                         [hit["method"] for hit in row["candidates"]])

    def test_cross_package_uses_rare_call_and_reports_ties(self):
        for name in ("one/aa", "two/bb"):
            self.write(self.new, name, source(name, "z"), "smali_classes8")
        row, = self.changes()
        self.assertIn("Ambíguo", row["review"])
        self.assertEqual(2, len(row["candidates"]))
        for hit in row["candidates"]:
            self.assertIn("outro pacote", hit["evidence"])
            self.assertIn("Math;->max", " ".join(hit["evidence"]))

    def test_common_reference_does_not_link_unrelated_packages(self):
        for i in range(13):
            name = f"other/c{i}"
            self.write(self.new, name, source(name))
        row, = self.changes()
        self.assertEqual([], row["candidates"])

    def test_moved_getter_requires_matching_field_and_return_register(self):
        def model(owner, getters):
            body = f""".class public Lexample/{owner};
.method public labels()V
    const-string v0, "place label"
    const-string v1, "street label"
    return-void
.end method
"""
            for name, field, register in getters:
                body += f""".method public {name}()Ljava/lang/String;
    .locals 2
    iget-object v0, p0, Lexample/{owner};->{field}:Ljava/lang/String;
    return-object {register}
.end method
"""
            return body

        self.target = {("example/ch", "a()Ljava/lang/String;"): {"DST-04"}}
        self.write(self.old, "ch", model("ch", [("a", "title", "v0")]))
        self.write(self.new, "other/card", model("other/card", [
            ("a", "street", "v0"), ("b", "title", "v1"), ("c", "title", "v0")]))
        unrelated = model("ads/card", [("a", "title", "v0")]).replace(
            "    return-void", '    const-string v0, "campaign"\n    const-string v1, "sponsor"\n'
            '    const-string v0, "advertiser"\n    return-void')
        self.write(self.new, "ads/card", unrelated)
        row, = self.changes()
        hit, other = row["candidates"]
        self.assertEqual("Lexample/other/card;->c()Ljava/lang/String;", hit["method"])
        self.assertIn("title:", " ".join(hit["evidence"]))
        self.assertGreater(hit["score"] - other["score"], 10)

    def test_local_match_avoids_global_scan(self):
        self.write(self.new, "cq", source("cq"))
        with patch.object(m, "rare_files") as scan:
            self.assertEqual(1, len(self.changes()[0]["candidates"]))
            scan.assert_not_called()

    def test_no_guess_from_method_name_alone(self):
        self.write(self.new, "cq", source("cq").replace("a(I)V", "a(II)V"))
        row, = self.changes()
        self.assertFalse(row["candidates"])

    def test_missing_reference_is_not_a_pass(self):
        with self.assertRaisesRegex(ValueError, "referência"):
            m.compare(m.Tree(self.old), m.Tree(self.new), {("example/ch", "b(I)V"): {"DST-01"}})

    def test_inherited_method_changes(self):
        child = ".class public Lexample/Child;\n.super Lexample/ch;\n"
        for root in (self.old, self.new):
            self.write(root, "Child", child)
        self.write(self.new, "ch", source(value="0x2"))
        self.target = {("example/Child", "a(I)V"): {"DST-01"}}
        row, = self.changes()
        self.assertEqual("Lexample/ch;->a(I)V", row["original"]["method"])

    def test_collect_sites_and_reject_wrong_base(self):
        edits = {"smali_classes7/example/ch.smali": dict(
            inputSha256=c.PATCH["digest"](source()), edits=[dict(start=6, replacement=[
                "    invoke-static {}, Lexample/Helper;->save()V\n"])])}
        origins = m.defaultdict(set)
        targets = m.collect(m.Tree(self.old), edits, [], {"search": ("DST-01", "example/ch a(I)V")},
                            origins=origins)
        self.assertEqual({"navigation.instructions", "search"}, origins["example/ch", "a(I)V"])
        self.assertEqual({"NAV-02", "NAV-03", "ALT-01", "DST-01"}, targets["example/ch", "a(I)V"])
        self.assertIn(("example/Helper", "save()V"), targets)
        self.write(self.old, "ch", source(value="0x2"))
        with self.assertRaisesRegex(ValueError, "Referência incompatível"):
            m.collect(m.Tree(self.old), edits, [], {})

    def test_post_patch_checks_actual_files_and_never_repairs_them(self):
        patches = self.folder / "patches"
        self.write(patches / "added", "TpmsPage", source("TpmsPage"))
        expected = source(value="0x2")
        edits = {"smali_classes7/example/ch.smali": dict(outputSha256=c.PATCH["digest"](expected), edits=[])}
        (patches / "edits.json").write_text(json.dumps(edits), encoding="utf8")
        target = self.write(self.new, "ch", expected)
        addition = self.write(self.new, "TpmsPage", source("TpmsPage"))

        def errors():
            problems = []
            c.check_smali(self.new, lambda label, ids, issues: problems.extend(issues), patched=True)
            return problems

        with patch.object(c, "PATCHES", patches), patch.object(c, "REFLECTION", {}):
            self.assertEqual([], errors())
            target.write_bytes(source().encode())
            addition.write_bytes(source("TpmsPage", "changed").encode())
            self.assertEqual(2, len(errors()))
            self.assertEqual(source(), target.read_text(encoding="utf8"))
            addition.unlink()
            self.assertEqual(2, len(errors()))
            self.assertFalse(addition.exists())

    def test_file_change_outside_method_reports_new_start_without_claiming_body_change(self):
        patches = self.folder / "patches"
        patches.mkdir()
        edits = {"smali_classes7/example/ch.smali": dict(
            inputSha256=c.PATCH["digest"](source()),
            outputSha256=c.PATCH["digest"](source().replace("    const/4", "\n    const/4")),
            edits=[dict(start=6, end=6, replacement=["\n"])])}
        (patches / "edits.json").write_text(json.dumps(edits), encoding="utf8")
        self.write(self.new, "ch", "\n\n" + source())
        args = Namespace(reference=self.old, candidate=self.new, post_patch=None)
        with patch.object(c, "PATCHES", patches), patch.object(c, "REFLECTION", {}):
            data = m.run(args)
        self.assertEqual(1, data["methods"])
        self.assertEqual([], data["changes"])
        self.assertIn("NAV-02", data["review_ids"])
        site, = data["sites"]
        self.assertEqual("navigation.instructions", site["dependency"])
        self.assertEqual(6, site["index"])
        self.assertEqual(4, site["original"]["line"])
        self.assertEqual(6, site["current"]["line"])


if __name__ == "__main__":
    unittest.main()
