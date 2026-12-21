"""Grouped geometry checks without APKs or historical decodes."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import route_edits as r
import staging


class RouteEditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = "smali_classes6/sample/New.smali"
        self.source = (".class public Lsample/New;\n.super Ljava/lang/Object;\n"
                       f".method public a({r.ROUTE})V\n    .locals 2\n    return-void\n.end method\n"
                       f".method public b({r.LINE})V\n    .locals 1\n    return-void\n.end method\n")
        path = self.root / self.file
        path.parent.mkdir(parents=True)
        path.write_text(self.source)
        data = json.loads((r.c.PATCHES / "edits.json").read_bytes())
        self.edits = {r.patch_sites.route_role(e): (file, e)
                      for file, patch_data in data.items() for e in patch_data["edits"]
                      if r.patch_sites.route_role(e)}

    def test_two_successive_ports_reuse_all_three_route_sites(self):
        # The candidate contains ordinary instructions that the patch can copy by index.
        source = self.source + ".method private scratch()V\n" + "".join(
            "    " + op + "\n" for ops in r.COPIES.values() for op in ops if op != ".end method"
        ) + ".end method\n"
        previous = None
        for owner in ("Next", "Later"):
            file = f"smali_classes6/sample/{owner}.smali"
            target = source.replace("sample/New", "sample/" + owner)
            translated = []
            for role, (name, edit) in self.edits.items():
                if previous is None:
                    copies = [str(x) for x in edit["replacement"] if type(x) is int]
                    site = dict(file=name, route_role=role, static=False,
                                copied=dict(zip(copies, r.COPIES[role])))
                    if role == "helpers":
                        site.update(anchor="append")
                        end = len(target.splitlines())
                        point = dict(file=file, index=end, end=end, route_site=site,
                                     callers=sorted(r.callback(file, target, k).location()["method"]
                                                    for k in ("route", "geometry")))
                    else:
                        method = r.callback(file, target, role)
                        site.update(anchor="locals" if role == "route" else "entry", original=method.location())
                        point = dict(**method.location(), index=method.line + int(role == "geometry"),
                                     end=method.line+1, route_site=site)
                else:
                    point = r.replay(name, previous, edit, file, target)
                translated.append(r.translate(self.root, target, edit, point))
            translated.sort(key=lambda row: row["start"])
            portable = staging.portable_edits(target, dict(edits=translated))
            self.assertEqual(r.c.PATCH["patched_text"](target, dict(edits=translated)),
                             r.c.PATCH["patched_text"](target, dict(edits=portable)))
            self.edits = {r.patch_sites.route_role(e): (file, e) for e in portable}
            self.assertEqual(set(r.COPIES), set(self.edits))
            previous = target
        with self.assertRaisesRegex(ValueError, "Missing route instruction"):
            staging.portable_edits("", dict(edits=translated))

    def test_append_requires_two_unique_callers_in_same_file(self):
        sites = [dict(file="old", route_role="helpers", anchor="append")]
        for role in ("route", "geometry"):
            point = r.callback(self.file, self.source, role).location()
            sites.append(dict(file="old", route_role=role, status="review", suggestions=[point]))
        r.patch_sites.locate_route_helpers(self.root, sites)
        self.assertEqual(len(self.source.splitlines()), sites[0]["suggestions"][0]["index"])
        sites[1]["status"] = "ambiguous"
        r.patch_sites.locate_route_helpers(self.root, sites)
        self.assertFalse(sites[0]["suggestions"])
        sites[1]["status"] = "review"
        sites[2]["suggestions"][0]["file"] = "other"
        r.patch_sites.locate_route_helpers(self.root, sites)
        self.assertFalse(sites[0]["suggestions"])

    def test_geometry_rejects_same_shape_candidates_with_wrong_parameter(self):
        target = r.callback(self.file, self.source, "geometry")
        tree = Mock(root=self.root)
        tree.lookup.side_effect = lambda owner, sig: target if owner == target.owner else None
        original = {"method": f"LOld;->x({r.LINE})V"}
        site = dict(file="old", original=original, route_role="geometry", anchor="entry")
        candidates = [dict(method="LOther;->b(LUnrelated;)V", score=97),
                      dict(**target.location(), score=96)]
        change = dict(original=original, candidates=candidates)
        r.m.locate_sites(None, tree, [site], [change])
        self.assertEqual("review", site["status"])
        self.assertEqual(target.location()["method"], site["suggestions"][0]["method"])
        candidates.pop()
        r.m.locate_sites(None, tree, [site], [change])
        self.assertEqual("unresolved", site["status"])

    def test_register_layout_and_copied_instructions(self):
        name, edit = self.edits["route"]
        method = r.callback(self.file, self.source, "route")
        copies = [str(x) for x in edit["replacement"] if type(x) is int]
        site = dict(file=name, route_role="route", anchor="locals", static=False,
                    original=method.location(), copied=dict(zip(copies, r.COPIES["route"])))
        point = dict(**method.location(), index=method.line, end=method.line+1, route_site=site)
        with patch.object(r.sequences, "helper", return_value={}):
            row = r.translate(self.root, self.source, edit, point)
            self.assertIn("Lsample/New;->moto2RoutePoints(", "".join(row["replacement"]))
            for changed in (".locals 3", ".locals 2\n    move-object v0, v2",
                            ".locals 2\n    invoke-static/range {p0 .. p1}, LTest;->a(II)V"):
                with self.assertRaisesRegex(ValueError, "register"):
                    r.translate(self.root, self.source.replace(".locals 2", changed), edit, point)
            site["copied"][copies[0]] = ".locals 4"
            with self.assertRaisesRegex(ValueError, "copied"):
                r.translate(self.root, self.source, edit, point)

    def test_partial_or_mixed_groups_rejected_before_assembly(self):
        group = [dict(sequence=dict(role=role, original="old")) for role in r.COPIES]
        for i in range(3):
            with self.assertRaisesRegex(ValueError, "both route callbacks"):
                r.validate(self.root, self.file, dict(edits=group[:i]+group[i+1:]), self.source)
        group[-1]["sequence"]["original"] = "other"
        with self.assertRaisesRegex(ValueError, "both route callbacks"):
            r.validate(self.root, self.file, dict(edits=group), self.source)

    def test_route_length_must_reach_the_long_argument_intact(self):
        name, edit = self.edits["route"]
        copies = [str(x) for x in edit["replacement"] if type(x) is int]
        site = dict(file=name, copied=dict(zip(copies, r.COPIES["route"])))
        for old, new in (("v3, v4}", "v4, v3}"), ("move-result-wide v3", "move-result-wide v2"),
                         ("getTotalLengthMeters()J", "getDurationSeconds()J"),
                         ("getTotalLengthMeters()J", "getTotalLengthMeters()I"),
                         ("move-result-wide v3", "move-result-wide v3\n    const/4 v4, 0x0")):
            parts = [s.replace(old, new) if isinstance(s, str) else s for s in edit["replacement"]]
            self.assertNotEqual(parts, edit["replacement"])
            with self.subTest(change=new), self.assertRaisesRegex(ValueError, "length"):
                r.expand(dict(edit, replacement=parts), site, "sample/New")

    def test_duplicate_callback_or_existing_helper_requires_manual_review(self):
        with self.assertRaisesRegex(ValueError, "one instance"):
            r.callback(self.file, self.source + self.source.replace(" a(", " c("), "route")
        _, edit = self.edits["geometry"]
        point = dict(file=self.file, index=8, end=8, route_site={"route_role": "geometry"})
        with self.assertRaisesRegex(ValueError, "existing helpers"):
            r.translate(self.root, self.source + ".method private static moto2RouteGeometry()V", edit, point)
