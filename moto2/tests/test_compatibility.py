"""Synthetic regressions. No Waze binaries or connected Android device required."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch as replace
from zipfile import ZipFile

import compatibility as c


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.dex = self.folder / "smali_classes7"
        self.dex.mkdir()

    def write_class(self, name, source):
        path = self.dex / (name + ".smali")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f".class public L{name};\n" + source, encoding="utf8")

    def test_ALT06_personal_safety_enum_drift(self):
        contract = c.CATALOG["smali"]["alerts.query"]
        for value, valid in [("0x18", True), ("0x19", False), ("", False)]:
            field = ".field public static final PERSONAL_SAFETY_VALUE:I = " + value if value else ""
            self.write_class(contract["alertEnum"], field)
            self.assertEqual(valid, not c.check_alert_values(c.Smali(self.folder), contract))

    def test_inventory_links_and_patch_coverage(self):
        edits = json.loads((c.PATCHES / "edits.json").read_text(encoding="utf8"))
        stems = [Path(k).stem for k in edits]
        stems.extend(p.stem for p in (c.PATCHES / "added").rglob("*.smali"))
        self.assertCountEqual(stems, c.IMPACT.keys())
        doc = (c.ROOT.parent / "docs/features.md").read_text(encoding="utf8")
        ids = re.findall(r"^\| ([A-Z]+-\d+) \|", doc, re.M)
        self.assertEqual(len(ids), len(set(ids)))
        rows = []
        c.check_packages(self.folder, lambda label, keys, errors: rows.append(keys))
        for keys in [*rows, *c.IMPACT.values(), *(item[0] for item in c.REFLECTION.values())]:
            self.assertTrue(keys.split())
            self.assertFalse(set(keys.split()) - set(ids))

    def test_reflective_bridge_requires_public_class_and_static_signature(self):
        bridges = [row["publicStaticBridge"] for row in c.CATALOG["smali"].values()
                   if "publicStaticBridge" in row]
        callers = "\n".join((c.ROOT / name).read_text(encoding="utf8")
                            for name in ("Moto2Branches.java", "Moto2Waze.java"))
        names = re.findall(r'Class.forName\("(com\.waze\.[\w.]+\.Moto2\w+)"\)\s*.getMethod\("(\w+)"', callers)
        self.assertTrue(names)
        self.assertCountEqual([owner.replace(".", "/") + "->" + method for owner, method in names],
                              [bridge.split("(")[0] for bridge in bridges])
        for bridge in bridges:
            owner, method = bridge.split("->")
            source = f".class public final L{owner};\n.method public static {method}\n"
            self.assertEqual([], c.check_bridge(source, bridge))
            for change in ("public final", "public static", "static", owner, method):
                self.assertTrue(c.check_bridge(source.replace(change, "other"), bridge))

    def test_inherited_public_method_and_signature_changes(self):
        self.write_class("Child", ".super LParent;\n")
        self.write_class("Parent", ".method public read(I)Z\n.method protected hidden()V\n"
                         ".method public constructor <init>()V\n.field public static token:I\n")
        index = c.Smali(self.folder)
        self.assertIsNone(index.validate("Child", "read(I)Z", public=True))
        self.assertIsNone(index.validate("Child", "token:I", static=True))
        for signature in ("read(J)Z", "read(I)V", "hidden()V", "token:I", "<init>()V"):
            self.assertIn(signature, index.validate("Child", signature, public=True))

    def test_local_java_interface_and_external_contracts(self):
        index = c.Smali(self.folder)
        self.assertEqual([], index.references(".implements LMoto2Tpms$Rows;"))
        errors = index.references("const-class v1, Lcom/waze/map/r;\n"
                                  "invoke-static {}, Lcom/waze/Test;->go()V")
        self.assertEqual(2, len(errors))

    def test_DST04_nearby_category_is_case_sensitive_during_upgrade(self):
        self.write_class("com/waze/bb/c/e", 'const-string v1, "categoryId"')
        for category in ("GAS_STATION", "gas_station"):
            self.write_class("com/waze/search/b/e", f'const-string/jumbo v0, "{category}"\n'
                             'const-string v1, "categoryId"')
            parking = "PARKING_LOT" if category.isupper() else "parking"
            self.write_class("com/waze/search/v2/fl", f'const-string v9, "{parking}"')
            rows = {}
            c.check_smali(self.folder, lambda label, ids, errors: rows.update({label: (ids, errors)}))
            ids, errors = rows["search.nearby"]
            self.assertIn("DST-04", ids)
            self.assertEqual(parking != "PARKING_LOT",
                             'Missing string "PARKING_LOT" in com/waze/search/v2/fl' in errors)
            self.assertEqual(category != "GAS_STATION",
                             'Missing string "GAS_STATION" in com/waze/search/b/e' in errors)

    def test_changed_favorites_and_collision_are_reported_together(self):
        self.write_class("com/waze/favorites/j", ".method public a(I)V")
        self.write_class("com/waze/settings/TpmsPage", ".super Ljava/lang/Object;")
        rows = {}
        c.check_smali(self.folder, lambda label, ids, errors: rows.update({label: (ids, errors)}))
        ids, errors = rows["favorites.load"]
        self.assertIn("DST-01", ids)
        self.assertTrue(any("favorites/j;->a(Lg/h/a/l;)V" in e for e in errors))
        collision = next(row for label, row in rows.items() if label.endswith("TpmsPage.smali"))
        self.assertTrue(any("já existente" in e for e in collision[1]))
        self.assertEqual(1, len(list(self.dex.rglob("TpmsPage.smali"))))

    def test_patch_simulation_preserves_input_and_checks_both_hashes(self):
        source = ".class public LTest;\n.line 1\n"
        target = source + ".line 1\n"
        relative = "smali_classes7/cg.smali"
        path = self.folder / relative
        path.write_text(source, encoding="utf8")
        patch = dict(inputSha256=c.PATCH["digest"](source), outputSha256=c.PATCH["digest"](target),
                     edits=[dict(start=2, end=2, replacement=[1])])
        patches = self.folder / "patches"
        patches.mkdir()
        with replace.object(c, "PATCHES", patches):
            for key in (None, "inputSha256", "outputSha256"):
                item = patch.copy()
                if key:
                    item[key] = "0" * 64
                (patches / "edits.json").write_text(json.dumps({relative: item}), encoding="utf8")
                rows = {}
                c.check_smali(self.folder, lambda label, ids, errors: rows.update({label: errors}))
                self.assertEqual(bool(key), bool(rows[relative]))
                self.assertEqual(source, path.read_text(encoding="utf8"))

    def test_bad_apks_do_not_hide_independent_errors(self):
        with ZipFile(self.folder / "base.apk", "w") as apk:
            for i in (4, 5, 6, 7, 11):
                apk.writestr(f"classes{i}.dex", b"")
            apk.writestr("AndroidManifest.xml", b"invalid")
        with ZipFile(self.folder / "split_config.arm64_v8a.apk", "w") as apk:
            apk.writestr("lib/arm64-v8a/libwaze.so", b"changed")
        rows = []
        c.check_packages(self.folder, lambda label, ids, errors: rows.append(errors))
        self.assertEqual(6, len(rows))
        self.assertTrue(all(rows))
        self.assertIn("classes11.dex", rows[2][0])
        self.assertIn("SHA-256", rows[3][0])

    def test_NAV11_pause_panel_requires_native_buttons_in_both_layouts(self):
        dump = """resource 0x01 layout/eta_control_panel_layout
          () (file) res/a.xml
          (land) (file) res/b.xml
        resource 0x02 id/btnStopNav
        resource 0x03 id/lblStopNav
        resource 0x04 id/btnGo"""
        xml = """E: LinearLayout
          E: com.waze.sharedui.views.OvalButton
            A: android:id(0x0)=@0x02
            E: com.waze.sharedui.views.WazeTextView
              A: android:id(0x0)=@0x03
          E: com.waze.sharedui.views.OvalButton
            A: android:id(0x0)=@0x04"""
        c.check_pause_panel(dump, lambda path: xml)
        for change in ("LinearLayout", "OvalButton", "WazeTextView", "@0x04"):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "res/b.xml"):
                c.check_pause_panel(dump, lambda p: xml if p == "res/a.xml" else xml.replace(change, "other"))
        with self.assertRaisesRegex(ValueError, "btnGo"):
            c.check_pause_panel(dump.replace("btnGo", "next"), lambda p: xml)

    def test_MAP07_changed_popup_resource_is_detected(self):
        dump = "\n".join(f"resource {key} {name}" for key, name in
                         c.PACKAGES["map.popup_resources"]["resources"].items())
        c.check_popup_resources(dump)
        with self.assertRaisesRegex(ValueError, "list_copy_link"):
            c.check_popup_resources(dump.replace("list_copy_link", "other"))


if __name__ == "__main__":
    unittest.main()
