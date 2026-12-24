"""Regression checks for the supported Waze integration."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

import compatibility as checks

ROOT = Path(__file__).resolve().parents[1]
DECODED = Path(os.getenv("MOTO2_DECODED", ROOT / ("build/original-" + checks.VERSION)))
ARM = checks.APKS / "split_config.arm64_v8a.apk"


class WazeTests(unittest.TestCase):
    def test_UI04_coordinator_lifecycle(self):
        edits = json.loads((checks.PATCHES / "edits.json").read_bytes())
        edit, = edits["smali_classes5/com/waze/app_nav/a/s.smali"]["edits"]
        # Execute the actual guard. v0 first holds a manager, then isDestroyed().
        def branch(manager):
            value = manager
            for line in map(str.strip, edit["replacement"]):
                if not line:
                    continue
                if line.startswith("if-eqz v0, "):
                    if not value:
                        return line.split()[-1]
                elif line == "invoke-virtual {v0}, Landroid/support/v4/app/bv;->aL()Z":
                    self.assertIsNotNone(value)
                    result = value["destroyed"]
                elif line == "move-result v0":
                    value = result
                elif line.startswith(":"):
                    return line
                else:
                    self.fail(line)

        self.assertEqual(":init_coordinator", branch(None))
        self.assertEqual(":init_coordinator", branch({"destroyed": True}))
        self.assertEqual(":cond_0", branch({"destroyed": False}))

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_UI04_manager_migration(self):
        from migration import Tree, collect, compare
        edits = json.loads((checks.PATCHES / "edits.json").read_bytes())
        reference = Tree(DECODED)
        targets = collect(reference, edits, [], {})
        key = ("android/support/v4/app/bv", "aL()Z")
        self.assertIn("UI-04", targets[key])
        call = f"invoke-virtual {{v0}}, L{key[0]};->{key[1]}"
        self.assertFalse(checks.Smali(DECODED).references(call))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "smali_classes2" / (key[0] + ".smali")
            source.parent.mkdir(parents=True)
            source.write_text(f".class public L{key[0]};\n.method public aL()I\n.end method\n")
            self.assertTrue(checks.Smali(root).references(call))
            _, changes = compare(reference, Tree(root), {key: targets[key]})
            self.assertIn("UI-04", changes[0]["ids"])

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_UI02_NAV11_MAP07_language_getter_migration(self):
        import migration
        ids, contract = checks.REFLECTION["settings.language"]
        owner, member = contract.strip().split()
        affected = {"UI-02", "NAV-11", "MAP-07"}
        self.assertTrue(affected.issubset(ids.split()))
        source = next(DECODED.glob("smali*/" + owner + ".smali"))
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp)
            target = candidate / source.relative_to(DECODED)
            target.parent.mkdir(parents=True)
            target.write_text(source.read_text(encoding="utf8").replace(
                member, "renamed" + member), encoding="utf8")
            self.assertTrue(checks.Smali(candidate).validate(owner, member, False, True))
            _, changes = migration.compare(migration.Tree(DECODED), migration.Tree(candidate),
                                           {(owner, member): affected})
            self.assertEqual("ausente", changes[0]["change"])

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_DST05_DST06_waypoint_flow_cannot_be_replaced_by_another_flow(self):
        import migration
        owner = "com/waze/navigate/du"
        member = "P()Lkotlinx/coroutines/b/ce;"
        contract = checks.REFLECTION["navigation.waypoint_state"]
        self.assertIn(owner + " " + member, contract[1].splitlines())
        caller = next(DECODED.glob("smali*/com/waze/modules/navigation/y.smali"))
        self.assertIn(f"L{owner};->{member}", caller.read_text(encoding="utf8"))
        original = next(DECODED.glob("smali*/" + owner + ".smali"))
        self.assertIsNone(checks.Smali(DECODED).validate(owner, member, False, True))
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp)
            target = candidate / original.relative_to(DECODED)
            target.parent.mkdir(parents=True)
            target.write_text(original.read_text(encoding="utf8").replace(
                member, "renamed" + member), encoding="utf8")
            index = checks.Smali(candidate)
            self.assertIsNone(index.validate(owner, "D" + member[1:], False, True))
            self.assertTrue(index.validate(owner, member, False, True))
            _, changes = migration.compare(migration.Tree(DECODED), migration.Tree(candidate),
                                           {(owner, member): {"DST-05", "DST-06"}})
            self.assertEqual("ausente", changes[0]["change"])

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_MAP07_coordinate_contracts_and_migration(self):
        import migration
        edits = json.loads((checks.PATCHES / "edits.json").read_bytes())
        views, compose = [next(p for p in edits if p.endswith(suffix))
                          for suffix in ("/view/popups/a/h.smali", "/map/main/bt.smali")]
        for path, register in ((views, "v10"), (compose, "v8")):
            source = (DECODED / path).read_text(encoding="utf8")
            patched = checks.PATCH["patched_text"](source, edits[path])
            self.assertLess(patched.index("0x7f120816"), patched.index("0x7f120817"))
            self.assertLess(patched.index("0x7f120817"), patched.index("COPY_COORDINATES"))
            self.assertEqual(1, patched.count("COPY_COORDINATES"))
            self.assertIn(f'const-string {register}, "COPY_COORDINATES"\n'
                          f"    invoke-static {{{register}}}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;\n"
                          f"    move-result-object {register}", patched)
            self.assertIn("0x7f0805ab", patched)
        callback = next((checks.PATCHES / "added").rglob("Moto2CopyCoordinates.smali"))
        for source in (callback.read_text(encoding="utf8"),
                       "".join(edits[views]["edits"][0]["replacement"])):
            self.assertLess(source.index("getLatitudeInt()I"), source.index("getLongitudeInt()I"))
            self.assertIn("LMoto2Waze;->copyCoordinates(II)V", source)

        owner = "com/waze/place/data/AddressItem"
        path = next(DECODED.glob("smali*/" + owner + ".smali"))
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp)
            target = candidate / path.relative_to(DECODED)
            target.parent.mkdir(parents=True)
            target.write_text(path.read_text(encoding="utf8").replace(
                "getLatitudeInt()I", "renamedLatitude()I"), encoding="utf8")
            errors = checks.Smali(candidate).references(callback.read_text(encoding="utf8"))
            self.assertTrue(any("getLatitudeInt" in error for error in errors))
            _, changes = migration.compare(migration.Tree(DECODED), migration.Tree(candidate),
                                           {(owner, "getLatitudeInt()I"): {"MAP-07"}})
            self.assertEqual("ausente", changes[0]["change"])

    def test_APK01_supported_release_is_self_contained(self):
        self.assertEqual(ROOT.parent / "waze-apks" / checks.VERSION, checks.APKS)
        self.assertEqual({"base.apk", "split_config.arm64_v8a.apk", "split_config.pt.apk",
                          "split_config.en.apk", "split_config.xxhdpi.apk"}, set(checks.HASHES))
        for digest in checks.HASHES.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertTrue((ROOT / "Moto2WaypointRequest.java").is_file())
        self.assertTrue((ROOT / "tests/unit/WaypointRequestTest.java").is_file())

    @unittest.skipUnless(ARM.is_file(), "requires local ARM64 split")
    def test_NAV09_DST07_CON06_native_waypoint_and_background_contracts(self):
        with ZipFile(ARM) as apk:
            source = apk.read("lib/arm64-v8a/libwaze.so")
        self.assertIn(b"SELECT data,timestamp FROM tiles_table WHERE id=?;", source)
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / "libwaze.so"
            lib.write_bytes(source)
            command = ["node", ROOT / "tools/patch-waypoint-native.js", lib]
            subprocess.run(command, check=True)
            result = lib.read_bytes()
            self.assertNotEqual(0, subprocess.run(command, capture_output=True).returncode)
            self.assertEqual(hashlib.sha256(result).digest(), hashlib.sha256(lib.read_bytes()).digest())
        self.assertEqual(checks.NATIVE["outputSha256"], hashlib.sha256(result).hexdigest())
        self.assertEqual(len(source), len(result))
        self.assertIn(b"isMoto2ConnectedJNI\0consumeMoto2WaypointJNI\0()Z\0", result)

        def word(address):
            return struct.unpack_from("<I", result, address)[0]

        def target(address, link=False):
            self.assertEqual(37 if link else 5, word(address) >> 26)
            offset = word(address) & 0x3ffffff
            return address + 4 * (offset if offset < 1 << 25 else offset - (1 << 26))

        # Execute the emitted arrival control flow with a stubbed JNI result.
        # The original B.LT continues guidance and falls through on arrival.
        original = struct.unpack_from("<I", source, 0x2d7dfb4)[0]
        self.assertEqual(0x5400000b, original & 0xff00001f)
        self.assertEqual(0x2d7e00c, 0x2d7dfb4 + ((original >> 5) & 0x7ffff) * 4)
        guard = target(0x2d7dfb4)
        ready = target(guard + 8, True)
        self.assertEqual(0x2b8cdb4, target(ready + 4, True))
        self.assertEqual(0x3e10d60, target(ready + 28))
        self.assertEqual(0xb40000c0, word(ready + 8))  # CBZ x0, restore and return false
        adr = word(ready + 16)
        self.assertEqual(0x10000002, adr & 0x9f00001f)
        name = ready + 16 + ((adr >> 5 & 0x7ffff) << 2) + (adr >> 29 & 3)
        self.assertTrue(result.startswith(b"isMoto2ReadyJNI\0", name))

        def follow(arrived, connected):
            pc = guard
            calls = 0
            for _ in range(6):
                if not guard <= pc < guard + 24:
                    return pc, calls
                op = word(pc)
                if op & 0xff00001f == 0x5400000a:  # B.GE
                    pc += 4 * ((op >> 5 & 0x7ffff) if arrived else 1)
                elif op >> 26 == 37:
                    self.assertEqual(ready, target(pc, True))
                    calls += 1
                    pc += 4
                elif op & 0xfff8001f == 0x37000000:  # TBNZ w0, #0
                    self.assertEqual(1, calls)
                    pc += 4 * ((op >> 5 & 0x3fff) if connected else 1)
                else:
                    pc = target(pc)
            self.fail("Arrival guard loop")

        for connected in (False, True):
            self.assertEqual((0x2d7e00c, 0), follow(False, connected))
        self.assertEqual((0x2d7dfb8, 1), follow(True, False))
        self.assertEqual((0x2d7e00c, 1), follow(True, True))
        self.assertEqual(source[0x2d7dfb8:0x2d7e024], result[0x2d7dfb8:0x2d7e024])

        dispatch = target(0x2b96880)
        self.assertEqual(0x2d9a92c, target(dispatch + 8, True))
        # Both "no waypoint" and "no Moto II request" jump to the restore block.
        for pos in (12, 20):
            instruction = word(dispatch + pos)
            self.assertEqual(0x36000000, instruction & 0xfff8001f)
            self.assertEqual(32, pos + ((instruction >> 5) & 0x3fff) * 4)
        self.assertEqual(0x2d9a94c, target(dispatch + 24, True))
        self.assertEqual(0x2d9a96c, target(dispatch + 28, True))
        self.assertEqual(source[0x2b96880:0x2b96884], result[dispatch+40:dispatch+44])
        self.assertEqual(0x2b96884, target(dispatch + 44))
        timer = target(0x2dadac8)
        self.assertEqual(0x2dadcac, target(timer + 12, True))
        self.assertEqual(0x2dadf60, target(timer + 28, True))
        self.assertEqual(0x2be8d3c, target(timer + 36, True))
        self.assertEqual(0x2dadacc, target(timer + 56))

    def test_APK01_catalog_groups_are_unique_and_documented(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            json.loads('{"version": 1, "version": 2}', object_pairs_hook=checks.unique_keys)
        seen = set()
        for group in ("packages", "reflection", "smali"):
            for key, row in checks.CATALOG[group].items():
                self.assertNotIn(key, seen)
                seen.add(key)
                self.assertRegex(key, r"^[a-z_]+\.[a-z_][a-z_0-9]*$")
                self.assertTrue(row["review"].strip(), key)
        self.assertNotIn(checks.CATALOG["integrationDex"], checks.DEX)
        self.assertIn(checks.NATIVE["split"], checks.HASHES)
        for path in (checks.PATCHES / "added").rglob("*.smali"):
            self.assertIn(path.relative_to(checks.PATCHES / "added").parts[0],
                          {f"smali_classes{i}" for i in checks.DEX})

    def test_MAP05_MAP06_cache_sections_match_decoder(self):
        decoder = (ROOT / "Moto2RoadTypes.java").read_text(encoding="utf8")
        names = ("LINE_GEOMETRY", "BASE_TYPE", "EXTENDED_TYPE")
        sections = checks.CATALOG["cache"]["sections"]
        self.assertEqual(len(names), len(sections))
        for name, value in zip(names, sections):
            self.assertIn(f"int {name}_SECTION = {value};", decoder)

    def test_CON06_DST07_jni_predicates_match_patched_manager(self):
        edits = json.loads((checks.PATCHES / "edits.json").read_text(encoding="utf8"))
        stem = checks.CATALOG["smali"]["native.predicates"]["stem"]
        patch, = [patch for path, patch in edits.items() if Path(path).stem == stem]
        inserted = "".join(line for edit in patch["edits"] for line in edit["replacement"]
                           if isinstance(line, str))
        for key in ("keepAlive", "skipWaypoint", "holdArrival"):
            signature = checks.NATIVE[key] + checks.NATIVE["signature"]
            self.assertEqual(1, inserted.count(".method protected final " + signature + "\n"))

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_NAV10_NAV04_changed_display_getters(self):
        from migration import Tree, collect, compare
        reference = Tree(DECODED)
        edits = json.loads((checks.PATCHES / "edits.json").read_bytes())
        targets = collect(reference, edits, [], {})
        for name, getter in (("location/ProviderPosition", "getMatcherInfo"),
                             ("location/MatchedPositionProto", "getStreetName"),
                             ("navigate/EtaUpdate", "getCurrentArrivalTimeString")):
            owner = "com/waze/jni/protos/" + name
            key, = [k for k in targets if k[0] == owner and k[1].startswith(getter + "(")]
            self.assertIn("NAV-10", targets[key])
            method = reference.lookup(*key)
            with tempfile.TemporaryDirectory() as tmp:
                candidate = Path(tmp)
                path = candidate / method.path
                path.parent.mkdir(parents=True)
                source = (DECODED / method.path).read_text(encoding="utf8")
                path.write_text(source.replace(getter + "(", "renamed("), encoding="utf8")
                call = f"invoke-virtual {{v0}}, L{owner};->{key[1]}"
                self.assertFalse(checks.Smali(DECODED).references(call))
                self.assertTrue(checks.Smali(candidate).references(call))
                _, changes = compare(reference, Tree(candidate), {key: targets[key]})
                self.assertIn("NAV-10", changes[0]["ids"])

    def test_catalog_covers_each_rebuilt_dex(self):
        edits = json.loads((checks.PATCHES / "edits.json").read_text(encoding="utf8"))
        self.assertEqual(23, sum(len(patch["edits"]) for patch in edits.values()))
        self.assertEqual({f"smali_classes{i}" for i in checks.DEX},
                         {Path(path).parts[0] for path in edits})

    def test_search_uses_correct_venue_name_and_favorite_fields(self):
        source = (ROOT / "Moto2StopSearch.java").read_text(encoding="utf8")
        for fragment in ('venue.getMethod("D")', 'favorite.getMethod("g")', 'favorite.getMethod("h")',
                         'waze("favorites.j")', 'waze("bb.c.e")', 'waze("search.bc").getMethod("a")',
                         'waze("bb.d.x").getMethod("j"', 'navigation.getMethod("P")',
                         'Class.forName("kotlinx.coroutines.b.ce").getMethod("d")'):
            self.assertIn(fragment, source)
        self.assertNotIn("isNavigatingToWaypoint", source)

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_supported_edit_boundaries_are_recovered_exactly(self):
        from migration import analyze
        sites = []
        _, changes = analyze(DECODED, DECODED, sites)
        self.assertFalse(changes)
        self.assertEqual(23, len(sites))
        for site in sites:
            with self.subTest(file=site["file"], index=site["index"]):
                self.assertEqual("review", site["status"])
                hit, = site["suggestions"]
                for key in ("file", "index", "end"):
                    self.assertEqual(site[key], hit[key])

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_real_hooks_are_inside_expected_methods(self):
        from migration import methods
        expected = {row["stem"]: row["hooks"] for row in checks.CATALOG["smali"].values()
                    if "hooks" in row}
        patches = checks.PATCHES
        edits = json.loads((patches / "edits.json").read_text(encoding="utf8"))
        self.assertEqual(set(expected), {Path(rel).stem for rel in edits})
        for rel, patch in edits.items():
            original = (DECODED / rel).read_text(encoding="utf8")
            result = checks.PATCH["patched_text"](original, patch)
            parsed = list(methods(rel, result))
            for name, hook in expected[Path(rel).stem].items():
                token = hook if hook.startswith(":") else "->" + hook + "("
                matches = [method for method in parsed if method.signature.startswith(name + "(")
                           and token in method.body]
                self.assertEqual(1, len(matches), (rel, name, hook))
                if hook == "onRemainingMinutes":
                    self.assertRegex(matches[0].body, r"move-result v2\s+invoke-virtual \{p1\}, [^\n]+->getCurrentArrivalTimeString\(\)Ljava/lang/String;\s+move-result-object v3\s+invoke-static \{v2, v3\}, LMoto2Waze;->onRemainingMinutes\(ILjava/lang/String;\)V")
                if hook == "onCurrentStreet":
                    self.assertRegex(matches[0].body, r"ProviderPosition;->getMatcherInfo\(\)[^\n]+\s+move-result-object v0\s+invoke-virtual \{v0\}, [^\n]+MatchedPositionProto;->getStreetName\(\)Ljava/lang/String;\s+move-result-object v0\s+invoke-static \{v0\}, LMoto2Waze;->onCurrentStreet\(Ljava/lang/String;\)V")
