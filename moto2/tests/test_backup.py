"""Synthetic backups and a simulated ADB boundary. Never contact the phone."""
from contextlib import redirect_stdout
from hashlib import sha256
import importlib.util
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SPEC = importlib.util.spec_from_file_location("backup", Path(__file__).resolve().parents[1] / "tools/backup.py")
backup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backup)
SAMPLE = "M2_MQkxCTAJNDY2ODAxMjc2MjE2Nzc3MTEzNgpBQkMxMjMJVUc1bGRTQjBjc09oY3cJMQkwCTEwMC4wLDE1MC4wLDI1MC4w"
EMPTY = "M2_MQkwCTAJMA"


class BackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.enter = patch.object(backup, "BACKUPS", self.folder)
        self.enter.start()
        self.addCleanup(self.enter.stop)
        with redirect_stdout(StringIO()):
            self.path = backup.save(SAMPLE, "sample")

    def test_APK03_TPM09_battery(self):
        raw = backup.decode(SAMPLE[3:]) + "\t"
        for value in ("1", "250", "999"):
            token = "M2_" + backup.encode((raw + value).encode())
            self.assertEqual(backup.summary(SAMPLE), backup.summary(token))
        for value in ("", "0", "-1", "025", "2.5", "1000", "250\t250"):
            with self.assertRaises(ValueError):
                backup.summary("M2_" + backup.encode((raw + value).encode()))

    def test_APK03_NAV10_display_preferences(self):
        self.assertIn("clock=1, street=1, pressure=1", backup.summary(EMPTY))
        token = "M2_" + backup.encode(b"2\t0\t0\t0\t0\t1\t0")
        self.assertIn("clock=0, street=1, pressure=0", backup.summary(token))
        with redirect_stdout(StringIO()):
            self.assertEqual(token, backup.load(backup.save(token, "display")))
        for flags in (b"0", b"2\t0\t0", b"1\t1\t1", b"0\t0\t1\t1"):
            with self.assertRaises(ValueError):
                backup.summary("M2_" + backup.encode(b"2\t0\t0\t0\t" + flags))

    def test_APK03_legacy_zip(self):
        files = {
            "moto2_settings.xml": '<map><boolean name="auto_connect" value="true"/></map>',
            "moto2_mileage.xml": '<map><long name="total_distance_meters_bits" value="4668012762167771136"/></map>',
            "moto2_tpms.xml": '<map><set name="codes"><string>ABC123</string></set>'
                              '<boolean name="ABC123.bar" value="true"/><string name="ABC123.name">Pneu trás</string>'
                              '<string name="ABC123.limits">100.0,150.0,250.0</string></map>',
        }
        sums = "".join(f"{sha256(data.encode()).hexdigest()}  {name}\r\n" for name, data in files.items())
        for corrupt in (False, True):
            path = self.folder / f"{corrupt}.zip"
            with ZipFile(path, "w") as archive:
                for name, text in files.items():
                    archive.writestr(name, text)
                archive.writestr("SHA256SUMS.txt", "" if corrupt else sums)
            if corrupt:
                with self.assertRaisesRegex(ValueError, "Checksum"):
                    backup.load(path)
            else:
                self.assertEqual(SAMPLE, backup.load(path))

    def test_APK03_wrong_preference_types_and_duplicate_fields_never_reach_adb(self):
        archive = self.folder / "invalid.zip"
        with ZipFile(archive, "w") as z:
            sums = []
            for group in ("settings", "tpms", "mileage"):
                name = f"moto2_{group}.xml"
                raw = (b'<map><boolean name="total_distance_meters_bits" value="false"/></map>'
                       if group == "mileage" else b"<map/>")
                z.writestr(name, raw)
                sums.append(f"{sha256(raw).hexdigest()}  {name}")
            z.writestr("SHA256SUMS.txt", "\n".join(sums))
        self.path.write_bytes(b'{"snapshot":"ignored",' + self.path.read_bytes()[1:])
        with patch.object(backup, "broadcast") as adb:
            for path in (archive, self.path):
                with self.assertRaises(ValueError):
                    backup.main(["restore", str(path), "--apply"])
            adb.assert_not_called()

    def test_APK03_preview_and_restore_order(self):
        with patch.object(backup, "broadcast", return_value=EMPTY) as adb, redirect_stdout(StringIO()):
            backup.main(["inspect", str(self.path)])
            adb.assert_not_called()
            backup.main(["restore", str(self.path)])
            adb.assert_called_once_with(None, "BACKUP")
        def device(serial, action, **extras):
            self.assertEqual("test-device", serial)
            if action == "RESTORE":
                before, = self.folder.glob("Before-restore-*.json")
                self.assertEqual(EMPTY, backup.load(before))
                self.assertEqual(dict(snapshot=SAMPLE, expected=backup.checksum(EMPTY),
                                      checksum=backup.checksum(SAMPLE)), extras)
                return "restored"
            return SAMPLE if extras == {} and list(self.folder.glob("Before-restore-*.json")) else EMPTY
        with patch.object(backup, "broadcast", side_effect=device) as adb, redirect_stdout(StringIO()):
            backup.main(["--serial", "test-device", "restore", str(self.path), "--apply"])
            self.assertEqual(["BACKUP", "RESTORE", "BACKUP"], [call.args[1] for call in adb.call_args_list])

    def test_APK03_invalid_input_and_failed_safety_copy_stop_restore(self):
        with patch.object(backup, "broadcast", return_value=EMPTY) as adb, redirect_stdout(StringIO()):
            with patch.object(backup, "save", side_effect=OSError("disk full")), self.assertRaises(OSError):
                backup.main(["restore", str(self.path), "--apply"])
            adb.assert_called_once_with(None, "BACKUP")
            data = json.loads(self.path.read_bytes())
            data["snapshot"] = EMPTY
            self.path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "Checksum"):
                backup.main(["restore", str(self.path), "--apply"])
            self.assertEqual(1, adb.call_count)

    def test_APK03_readback_mismatch_keeps_copy(self):
        with patch.object(backup, "broadcast", side_effect=[EMPTY, "restored", EMPTY]), redirect_stdout(StringIO()):
            with self.assertRaisesRegex(ValueError, "could not be verified"):
                backup.main(["restore", str(self.path), "--apply"])
        before, = self.folder.glob("Before-restore-*.json")
        self.assertEqual(EMPTY, backup.load(before))

    def test_APK03_adb_requires_receiver_success(self):
        with patch.object(backup.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b'Broadcast completed: result=-1, data="M2_MQkwCTAJMA"\r\n'
            self.assertEqual(EMPTY, backup.broadcast("serial", "BACKUP"))
            self.assertIn("com.waze", run.call_args.args[0])
            for output in (b"Broadcast completed: result=0", b'Broadcast completed: result=0, data="busy"'):
                run.return_value.stdout = output
                with self.assertRaises(ValueError):
                    backup.broadcast(None, "BACKUP")
