import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
runner = runpy.run_path(str(ROOT / "run_tests.py"))


class CoverageTests(unittest.TestCase):
    def test_APK01_reject_wrong_signed_payload(self):
        c = runner["checks"]
        with tempfile.TemporaryDirectory() as tmp, patch.object(c, "APKS", Path(tmp)), \
                patch.object(c, "MANIFEST", return_value=b"patched"):
            out = Path(tmp) / "signed"
            out.mkdir()
            with ZipFile(c.APKS / "base.apk", "w") as base:
                base.writestr("AndroidManifest.xml", b"original")
                for i in c.DEX:
                    base.writestr(f"classes{i}.dex", b"old")
            with ZipFile(out / c.NATIVE["split"], "w") as arm:
                arm.writestr(c.NATIVE["library"], b"unpatched")
            for fault in ("manifest", "dex", "integration", "native"):
                with ZipFile(out / "base.apk", "w") as base:
                    base.writestr("AndroidManifest.xml", b"original" if fault == "manifest" else b"patched")
                    for i in c.DEX:
                        base.writestr(f"classes{i}.dex", b"old" if fault == "dex" else b"new")
                    if fault != "integration":
                        base.writestr(c.INTEGRATION_DEX, b"added")
                with self.assertRaisesRegex(ValueError, {"manifest": "manifest", "dex": "Unmodified",
                                                        "integration": "Missing", "native": "SHA-256"}[fault]):
                    runner["check_payload"](out)

    def test_multiple_ids_and_uncovered_inventory(self):
        self.assertEqual(["NAV-01", "NAV-02"], runner["labels"]("Test.NAV01_NAV02_frame"))
        rows = [dict(suite="jvm", name="test", ids=["NAV-01"], status="skipped"),
                dict(suite="structure", name="check", ids=["NAV-02"], status="passed")]
        result = runner["coverage"](["NAV-01", "NAV-02", "NEW-01"], rows)
        self.assertEqual("none", result["NAV-01"]["level"])
        self.assertEqual("structural", result["NAV-02"]["level"])
        self.assertEqual("none", result["NEW-01"]["level"])

    def test_failed_test_is_not_coverage(self):
        rows = [dict(suite="jvm", name="test", ids=["UI-01"], status="failed")]
        item = runner["coverage"](["UI-01"], rows)["UI-01"]
        self.assertTrue(item["failed"])
        self.assertEqual("none", item["level"])

    def test_APK02_reject_unsigned_mixed_and_wrong_signers(self):
        verify = runner["checks"].check_signers
        good = "Signer #1 certificate SHA-256 digest: " + runner["checks"].CERT
        verify(good)
        for output in ("", good[:-1]+"0", good+"\nSigner #2 certificate SHA-256 digest: 123"):
            with self.assertRaises(ValueError):
                verify(output)

    def test_APK02_split_identity(self):
        check = runner["package_code"]
        line = "package: name='com.waze' versionCode='123' versionName='' split='config.pt'"
        self.assertEqual("123", check(line, "split_config.pt.apk", runner["VERSION"], "123"))
        for name, code in [("split_config.en.apk","123"), ("split_config.pt.apk","124")]:
            with self.assertRaises(ValueError):
                check(line, name, runner["VERSION"], code)

    def test_APK01_replace_dex_preserve_resources(self):
        rewrite = runpy.run_path(str(ROOT / "tools/package-apks.py"))["rewrite_apk"]
        with tempfile.TemporaryDirectory() as tmp:
            src, dst, dex = [Path(tmp) / name for name in ("original", "output", "dex")]
            dex.write_bytes(b"new")
            with ZipFile(src, "w") as apk:
                apk.writestr("classes.dex", b"old")
                apk.writestr("resources.arsc", b"original")
            rewrite(src, dst, {"classes.dex": dex})
            with ZipFile(dst) as apk:
                self.assertEqual(1, apk.namelist().count("classes.dex"))
                self.assertEqual(b"new", apk.read("classes.dex"))
                self.assertEqual(b"original", apk.read("resources.arsc"))
            with ZipFile(src) as apk:
                self.assertEqual(b"old", apk.read("classes.dex"))

    def test_UI02_reject_missing_invalid_and_long_translations(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "locales"
            shutil.copytree(ROOT / "locales", folder)
            pt = folder / "pt.json"
            data = json.loads(pt.read_text(encoding="utf8"))
            cmd = ["node", ROOT / "tools/compile-locales.js", folder, Path(tmp) / "Moto2Strings.java"]
            for value in (None, "á", "X"*16):
                if value is None:
                    del data["FUEL"]
                else:
                    data["FUEL"] = value
                pt.write_text(json.dumps(data), encoding="utf8")
                result = subprocess.run(cmd, capture_output=True)
                self.assertNotEqual(0, result.returncode)
                self.assertIn(b"FUEL", result.stderr)
            data.update(FUEL="X"*15, EXTRA="Extra")
            pt.write_text(json.dumps(data), encoding="utf8")
            result = subprocess.run(cmd, capture_output=True, check=True)
            self.assertIn(b"EXTRA", result.stderr)
