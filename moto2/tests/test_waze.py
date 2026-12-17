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
    def test_APK01_supported_release_is_self_contained(self):
        self.assertEqual(ROOT.parent / "waze-apks" / checks.VERSION, checks.APKS)
        self.assertEqual({"base.apk", "split_config.arm64_v8a.apk", "split_config.pt.apk",
                          "split_config.en.apk", "split_config.xxhdpi.apk"}, set(checks.HASHES))
        for digest in checks.HASHES.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertTrue((ROOT / "Moto2WaypointRequest.java").is_file())
        self.assertTrue((ROOT / "tests/unit/WaypointRequestTest.java").is_file())

    @unittest.skipUnless(ARM.is_file(), "requires local 5.29.5.0 split")
    def test_native_waypoint_and_background_contracts(self):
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
        self.assertEqual(len(source), len(result))
        self.assertIn(b"isMoto2ConnectedJNI\0consumeMoto2WaypointJNI\0()Z\0", result)

        def word(address):
            return struct.unpack_from("<I", result, address)[0]

        def target(address, link=False):
            self.assertEqual(37 if link else 5, word(address) >> 26)
            offset = word(address) & 0x3ffffff
            return address + 4 * (offset if offset < 1 << 25 else offset - (1 << 26))

        dispatch = target(0x2ca9f4c)
        self.assertEqual(0x2ed713c, target(dispatch + 8, True))
        # Both "no waypoint" and "no Moto II request" jump to the restore block.
        for pos in (12, 20):
            instruction = word(dispatch + pos)
            self.assertEqual(0x36000000, instruction & 0xfff8001f)
            self.assertEqual(32, pos + ((instruction >> 5) & 0x3fff) * 4)
        self.assertEqual(0x2ed7150, target(dispatch + 24, True))
        self.assertEqual(0x2ed7170, target(dispatch + 28, True))
        self.assertEqual(source[0x2ca9f4c:0x2ca9f50], result[dispatch+40:dispatch+44])
        self.assertEqual(0x2ca9f50, target(dispatch + 44))
        timer = target(0x2eeca4c)
        self.assertEqual(0x2eecbe8, target(timer + 12, True))
        self.assertEqual(0x2eecf0c, target(timer + 28, True))
        self.assertEqual(0x2d041f0, target(timer + 36, True))
        self.assertEqual(0x2eeca50, target(timer + 56))

    def test_catalog_covers_each_rebuilt_dex(self):
        edits = json.loads((checks.PATCHES / "edits.json").read_text(encoding="utf8"))
        self.assertEqual(18, sum(len(patch["edits"]) for patch in edits.values()))
        self.assertEqual({f"smali_classes{i}" for i in checks.DEX},
                         {Path(path).parts[0] for path in edits})

    def test_search_uses_correct_venue_name_and_favorite_fields(self):
        source = (ROOT / "Moto2StopSearch.java").read_text(encoding="utf8")
        for fragment in ('venue.getMethod("D")', 'favorite.getMethod("d")', 'favorite.getMethod("e")',
                         'waze("favorites.k")', 'waze("ba.c.e")', 'waze("search.bc").getMethod("n")',
                         'waze("ba.d.x").getMethod("p"', 'navigation.getMethod("P")',
                         'Class.forName("kotlinx.coroutines.b.cd").getMethod("d")'):
            self.assertIn(fragment, source)
        self.assertNotIn("isNavigatingToWaypoint", source)

    @unittest.skipUnless(DECODED.is_dir(), "requires a clean local decode")
    def test_real_hooks_are_inside_expected_methods(self):
        from migration import methods
        expected = {
            "bp": {"q": "onLocation"},
            "LocationSensorNativeManagerBase": {"updateSpeedometerJNI": "onSpeedLimit"},
            "MainActivity": {"onDestroy": "detach", "onResume": "attach"},
            "ch": {"<init>": "onInstruction"},
            "NavigationSessionEtaNativeManager": {"c": "onRemainingMinutes", "d": "onRouteDistanceRemaining",
                                                   "g": "onWaypointPositionChanged"},
            "NavigationSessionEtaNativeManagerBase": {"onNavigationStateChangedJNI": "onNavigationStateChanged"},
            "ActiveNavigationRouteNativeManager": {"h": "onRoute", "l": "moto2RouteGeometry"},
            "RtAlertsPopupNativeManager": {"a": "onAlertPopup"},
            "ct": {"x": ":tpms_header_spacing"},
            "gf": {"G": "insertPage"},
            "NativeManagerBase": {"isMoto2ConnectedJNI": "shouldKeepWazeAlive",
                                  "consumeMoto2WaypointJNI": "consume"},
            "WazeAppService": {"onDestroy": "shouldKeepWazeAlive"},
        }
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
                    self.assertRegex(matches[0].body, r"move-result v2\s+invoke-static \{v2\}, LMoto2Waze;->onRemainingMinutes")
