"""Small, original smali fixtures for the migration report. No APK required."""
import json
from argparse import Namespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compatibility as c
import migration as m


def source(name="cg", method="a", value="0x1", line=5):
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
        self.target = {("example/cg", "a(I)V"): {"NAV-02"}}
        self.write(self.old, "cg", source())

    def test_NAV11_missing_or_private_tint_methods_require_review(self):
        owner = self.new / "smali/com/waze/sharedui/views/OvalButton.smali"
        owner.parent.mkdir(parents=True)
        for methods, expected in [("public q", True), ("private t", True), ("public t", False)]:
            owner.write_text(".class public Lcom/waze/sharedui/views/OvalButton;\n"
                             ".method public q(I)V\n.end method\n"
                             f".method {methods}(I)V\n.end method\n")
            data = m.run(Namespace(post_patch=self.new))
            row = next(r for r in data["checks"] if r["check"] == "navigation.pause_colors")
            self.assertIn("NAV-11", row["ids"])
            self.assertEqual(expected, bool(row["errors"]), row)

    def test_DST04_parking_category_change_requires_review(self):
        owner = self.new / "smali/com/waze/search/v2/fl.smali"
        owner.parent.mkdir(parents=True)
        args = Namespace(post_patch=self.new)
        for category in ("PARKING_LOT", "parking"):
            owner.write_text(f'.class public Lcom/waze/search/v2/fl;\nconst-string v9, "{category}"\n')
            data = m.run(args)
            row = next(r for r in data["checks"] if r["check"] == "search.nearby")
            self.assertIn("DST-04", row["ids"])
            self.assertEqual(category == "parking",
                             'Missing string "PARKING_LOT" in com/waze/search/v2/fl' in row["errors"])

    def test_DST05_DST06_rank_the_flow_read_by_the_caller(self):
        for root, owner, method in [(self.old, "Old", "a"), (self.new, "New", "P")]:
            base = root / "smali/com/waze"
            for folder in ("navigate", "modules/navigation"):
                (base / folder).mkdir(parents=True)
            cls = f"Lcom/waze/navigate/{owner};"
            (base / f"navigate/{owner}.smali").write_text(
                f".class public interface abstract {cls}\n" +
                "".join(f".method public abstract {key}()Lflow/State;\n.end method\n" for key in ["D", method]))
            caller = base / "modules/navigation/Check.smali"
            caller.write_text(".class public Lcom/waze/modules/navigation/Check;\n.method public check()V\n"
                              f"invoke-interface {{v0}}, {cls}->{method}()Lflow/State;\nmove-result-object v0\n"
                              "invoke-interface {v0}, Lflow/State;->value()Ljava/lang/Object;\n"
                              "move-result-object v1\nif-eqz v1, :end\n:end\nreturn-void\n.end method\n")
        key = ("com/waze/navigate/Old", "a()Lflow/State;")

        def compare():
            return m.compare(m.Tree(self.old), m.Tree(self.new), {key: ["DST-05", "DST-06"]},
                             {key: ["navigation.waypoint_state"]})[1][0]

        self.assertIn("->P()", compare()["candidates"][0]["method"])
        caller.write_text(caller.read_text().replace("if-eqz v1", "if-eqz v0"))
        self.assertEqual({}, compare()["caller_evidence"])

    def write(self, root, name, body, dex="smali_classes7"):
        path = root / dex / "example" / (name + ".smali")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode())
        return path

    def changes(self):
        count, rows = m.compare(m.Tree(self.old), m.Tree(self.new), self.target)
        self.assertEqual(1, count)
        return rows

    def test_MAP07_compose_needs_both_named_resources_and_marker(self):
        ids = {"string/MAP_POPUP_MENU_PREVIEW": ["0x7f120001"],
               "string/MAP_POPUP_MENU_SET_PARKED": ["0x7f120002"]}
        for name, second in [("A", "0x7f120003"), ("Z", "0x7f120002")]:
            body = source(name=name).replace("    return-void",
                '    const-string v0, "DetailsOverflowSheet"\n    const v0, 0x7f120001\n'
                f'    const v0, {second}\n    return-void')
            self.write(self.new, name, body)
        origins = {next(iter(self.target)): ["map.coordinates_compose"]}

        def candidates():
            return m.compare(m.Tree(self.old), m.Tree(self.new), self.target, origins, ids)[1][0]["candidates"]

        self.assertIn("example/Z;", candidates()[0]["method"])
        ids["string/MAP_POPUP_MENU_PREVIEW"].append("0x7f120004")
        self.assertFalse(any("DetailsOverflowSheet" in hit["evidence"] for hit in candidates()))

    def test_line_numbers_are_not_behavior(self):
        self.write(self.new, "cg", source(line=900))
        self.assertEqual([], self.changes())

    def test_changed_body_with_same_signature(self):
        self.write(self.new, "cg", source(value="0x2"))
        row, = self.changes()
        self.assertEqual("alterado", row["change"])
        self.assertEqual(row["original"]["method"], row["current"]["method"])
        self.assertEqual(["NAV-02"], row["ids"])

    def test_changed_dex(self):
        self.write(self.new, "cg", source(), "smali_classes5")
        row, = self.changes()
        self.assertEqual("movido", row["change"])
        self.assertEqual("smali_classes5/example/cg.smali", row["current"]["file"])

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

        self.target = {("example/cg", "a()Ljava/lang/String;"): {"DST-04"}}
        self.write(self.old, "cg", model("cg", [("a", "title", "v0")]))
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

    def test_wrapper_arguments_reach_callback_in_order_without_overwrite(self):
        old = m.Method("old", "send(ILjava/lang/String;)V", set(), "", 0, 0,
                       "invoke-interface {v0, p1, p2}, LSink;->a(ILjava/lang/String;)V")
        body = """invoke-virtual {p1}, LInfo;->minutes()I
move-result v2
invoke-virtual {p1}, LInfo;->label()Ljava/lang/String;
move-result-object v1
invoke-interface {v0, v2, v1}, LObserver;->b(ILjava/lang/String;)V"""
        new = m.Method("new", "read(LInfo;)V", set(), "", 0, 0, body)
        _, evidence = m.structural_match(old, new)
        self.assertIn("v2 ← minutes()I", evidence)
        for invalid in (body.replace("v2, v1", "v1, v2"),
                        body.replace("invoke-interface", "const/4 v2, 0x0\ninvoke-interface"),
                        body.replace("move-result v2", "move-result v3")):
            new.body = invalid
            self.assertIsNone(m.structural_match(old, new))

    def test_split_and_merge_ignore_ambiguous_owner_links(self):
        def link(source, *targets):
            return dict(change="ausente", original=dict(method=f"L{source};->a()V"),
                        candidates=[dict(method=f"L{target};->b()V", score=90) for target in targets])

        rows = [link("A", "X"), link("A", "Y"), link("B", "X"), link("C", "X", "Y")]
        m.trace_classes(rows)
        self.assertEqual(["X", "Y"], rows[0]["possible_split"])
        self.assertEqual(["A", "B"], rows[0]["possible_merge"])
        self.assertNotIn("possible_merge", rows[1])
        self.assertNotIn("possible_split", rows[2])
        self.assertNotIn("possible_merge", rows[3])
        self.assertEqual({"B": "X"}, m.type_links(rows))

    def test_callback_match_uses_ordered_calls_on_parameter_type(self):
        calls = ["invoke-virtual {p1}, LData;->first()I", "invoke-virtual {p1}, LData;->second()I"]
        old = m.Method("a", "read(LData;)V", set(), "", 0, 0, "\n".join(calls))
        new = m.Method("b", "accept(LData;)V", set(), "", 0, 0, old.body)
        self.assertIsNotNone(m.structural_match(old, new))
        new.body = "\n".join(reversed(calls))
        self.assertIsNone(m.structural_match(old, new))

    def test_static_receiver_becomes_instance_callback(self):
        body = "invoke-interface {v0, p1}, LSink;->send(LData;)V"
        old = m.Method("A", "wrap(LA;LData;)V", {"static"}, "", 0, 0, body)
        new = m.Method("B", "send(LData;)V", set(), "", 0, 0, body)
        self.assertIsNotNone(m.structural_match(old, new))
        new.body = "return-void"
        self.assertIsNone(m.structural_match(old, new))

    def test_abstract_contract_uses_sibling_signatures_and_platform_types(self):
        def interface(owner, result):
            signatures = [f"read()L{result};", "one(I)V", "two(J)V", "three()Z"]
            return f".class public interface abstract Lexample/{owner};\n" + "".join(
                f".method public abstract {sig}\n.end method\n" for sig in signatures)

        self.target = {("example/cg", "read()Ljava/lang/String;"): {"UI-01"}}
        self.write(self.old, "cg", interface("cg", "java/lang/String"))
        self.write(self.new, "next", interface("next", "java/lang/String").replace("read", "fetch"))
        self.write(self.new, "noise", interface("noise", "java/lang/Integer"))
        row, = self.changes()
        hit, = row["candidates"]
        self.assertEqual("Lexample/next;->fetch()Ljava/lang/String;", hit["method"])

    def test_dispatch_requires_matching_call_registers_and_constant(self):
        body = """const/4 v0, 0x1
invoke-direct {v1, v0}, LAction;-><init>(I)V
invoke-direct {v2, p1}, LListener;-><init>(LTask;)V
invoke-static {v1, v2}, LQueue;->run(LAction;LListener;)V"""
        old = m.Method("A", "run(LJob;)V", set(), "", 0, 0, body)
        new = m.Method("B", "go(LJob;)V", set(), "", 0, 0, body)
        self.assertIsNotNone(m.structural_match(old, new))
        new.body = body.replace("v1, v2", "v2, v1")
        self.assertIsNone(m.structural_match(old, new))
        new.body = body.replace("0x1", "0x0")
        self.assertIsNone(m.structural_match(old, new))

    def test_no_guess_from_method_name_alone(self):
        self.write(self.new, "cq", source("cq").replace("a(I)V", "a(II)V"))
        row, = self.changes()
        self.assertFalse(row["candidates"])

    def test_missing_reference_is_not_a_pass(self):
        with self.assertRaisesRegex(ValueError, "referência"):
            m.compare(m.Tree(self.old), m.Tree(self.new), {("example/cg", "b(I)V"): {"DST-01"}})

    def test_inherited_method_changes(self):
        child = ".class public Lexample/Child;\n.super Lexample/cg;\n"
        for root in (self.old, self.new):
            self.write(root, "Child", child)
        self.write(self.new, "cg", source(value="0x2"))
        self.target = {("example/Child", "a(I)V"): {"DST-01"}}
        row, = self.changes()
        self.assertEqual("Lexample/cg;->a(I)V", row["original"]["method"])

    def test_collect_sites_and_reject_wrong_base(self):
        edits = {"smali_classes7/example/cg.smali": dict(
            inputSha256=c.PATCH["digest"](source()), edits=[dict(start=6, replacement=[
                "    invoke-static {}, Lexample/Helper;->save()V\n"])])}
        origins = m.defaultdict(set)
        targets = m.collect(m.Tree(self.old), edits, [], {"search": ("DST-01", "example/cg a(I)V")},
                            origins=origins)
        self.assertEqual({"navigation.instructions", "search"}, origins["example/cg", "a(I)V"])
        self.assertEqual({"NAV-02", "NAV-03", "ALT-01", "DST-01"}, targets["example/cg", "a(I)V"])
        self.assertIn(("example/Helper", "save()V"), targets)
        self.write(self.old, "cg", source(value="0x2"))
        with self.assertRaisesRegex(ValueError, "Referência incompatível"):
            m.collect(m.Tree(self.old), edits, [], {})

    def test_post_patch_checks_actual_files_and_never_repairs_them(self):
        patches = self.folder / "patches"
        self.write(patches / "added", "TpmsPage", source("TpmsPage"))
        expected = source(value="0x2")
        edits = {"smali_classes7/example/cg.smali": dict(outputSha256=c.PATCH["digest"](expected), edits=[])}
        (patches / "edits.json").write_text(json.dumps(edits), encoding="utf8")
        target = self.write(self.new, "cg", expected)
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
        edits = {"smali_classes7/example/cg.smali": dict(
            inputSha256=c.PATCH["digest"](source()),
            outputSha256=c.PATCH["digest"](source().replace("    const/4", "\n    const/4")),
            edits=[dict(start=6, end=6, replacement=["\n"])])}
        (patches / "edits.json").write_text(json.dumps(edits), encoding="utf8")
        self.write(self.new, "cg", "\n\n" + source())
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
