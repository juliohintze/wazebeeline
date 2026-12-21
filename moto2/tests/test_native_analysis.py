"""ARM64 comparison regressions using synthetic words and the supported split."""
from types import SimpleNamespace
import unittest
import struct
from unittest.mock import patch

import compatibility as c
import native_analysis as native
import migration


def text(*blocks):
    data = b"".join(native.WINDOW.pack(*block) for block in blocks)
    return SimpleNamespace(start=0, end=len(data), data=data)


class NativeTests(unittest.TestCase):
    def test_NAV09_changed_arrival_target_or_condition(self):
        data = struct.pack("<I", 0x540002eb)
        self.assertTrue(native.arrival_matches(data, 0, 4, 92))
        self.assertFalse(native.arrival_matches(data, 0, 4, 96))
        self.assertFalse(native.arrival_matches(data, 0, 8, 92))
        self.assertFalse(native.arrival_matches(struct.pack("<I", 0x540002ea), 0, 4, 92))

    def setUp(self):
        self.words = [0x90000008, 0x91000108, 0x94000001] + [0x52800000 + 32*i for i in range(13)]
        self.ref = text(self.words)

    def test_interior_anchor_is_not_a_verified_entry(self):
        moved = [0, 0, *self.words[2:]]
        candidate = text([0]*16, moved)
        self.assertEqual("missing", native.locate(self.ref, candidate, 0)["status"])
        hint = native.interior_matches(self.ref, candidate, 0)
        self.assertEqual("0x48", hint["candidate_anchor"])
        self.assertEqual("0x4c", hint["candidate_calls"][0]["target"])
        self.assertIsNone(native.interior_matches(self.ref, text(moved, moved), 0))

    def test_NAV09_branch_edges_and_adr_callback(self):
        for word, condition in [(0x540002ea, "GE"), (0x540002eb, "LT")]:
            image = text([word, 0x10ffffe0] + [0]*14)
            self.assertEqual(dict(pc="0x0", condition=condition, taken="0x5c", fallthrough="0x4"),
                             native.branch(image, 0))
            self.assertIsNone(native.branch(image, 4))
            self.assertEqual([dict(pc="0x4", address="0x0")], native.related_calls(image, 4, 1))

    def test_displacements_can_move_but_registers_must_match(self):
        moved = self.words.copy()
        moved[:3] = [0xb0000008, 0x91004108, 0x94000007]
        report = native.locate(self.ref, text([0]*16, moved), 0)
        self.assertEqual("unique", report["status"])
        self.assertEqual([dict(offset="0x40", exact_words=13)], report["candidates"])
        moved[1] += 1
        self.assertEqual("missing", native.locate(self.ref, text(moved), 0)["status"])

    def test_multiple_windows_are_ambiguous(self):
        report = native.locate(self.ref, text(self.words, self.words), 0)
        self.assertEqual("ambiguous", report["status"])
        self.assertEqual(2, len(report["candidates"]))

    def test_short_return_and_weak_windows(self):
        self.words[6] = 0xd65f03c0
        changed = self.words.copy()
        changed[-1] ^= 1
        report = native.locate(text(self.words), text(changed), 0)
        self.assertEqual(7, report["window_words"])
        weak = text([0x94000000]*16)
        self.assertEqual("insufficient", native.locate(weak, weak, 0)["status"])

    def test_invalid_elf_and_range(self):
        header = b"\x7fELF\x02\x01\x01\0" + bytes(8) + b"\x03\0\xb7\0" + bytes(44)
        for data in (b"", bytes(64), header):
            with self.assertRaises(ValueError):
                native.Elf(data)
        for offset in (-4, 1, 4):
            with self.assertRaises(ValueError):
                native.locate(self.ref, self.ref, offset)

    def test_non_executable_load_must_fit_file_and_memory(self):
        data = bytearray(320)
        data[:7] = b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HHIQQQ", data, 16, 3, 183, 1, 0, 64, 176)
        struct.pack_into("<6H", data, 52, 64, 56, 2, 64, 2, 1)
        struct.pack_into("<II6Q", data, 64, 1, 5, 0, 0, 0, 64, 64, 4)
        for offset, size, memory in [(319, 2, 2), (304, 8, 4)]:
            struct.pack_into("<II6Q", data, 120, 1, 4, offset, 512, 0, size, memory, 1)
            with self.assertRaisesRegex(ValueError, "load segment"):
                native.Elf(data)

    def test_native_only_requires_review_for_a_changed_digest(self):
        args = SimpleNamespace(native_only=True, candidate=c.APKS, reference=c.APKS, post_patch=None)
        with patch.object(native, "analyze", return_value={"errors": ["ARM64 SHA-256 changed"]}), \
                patch.object(c, "decode") as decode:
            report = migration.run(args)
        self.assertEqual("native", report["mode"])
        self.assertIn("MAP-06", report["review_ids"])
        self.assertIn("DST-07", report["review_ids"])
        self.assertIn("NAV-09", report["review_ids"])
        decode.assert_not_called()

    def test_invalid_library_cannot_pass_native_only(self):
        args = SimpleNamespace(native_only=True, candidate=c.APKS, reference=c.APKS, post_patch=None)
        with patch.object(native, "library", return_value=b"not ELF"):
            with self.assertRaisesRegex(ValueError, "Incomplete ARM64"):
                migration.run(args)

    @unittest.skipUnless((c.APKS / c.NATIVE["split"]).is_file(), "requires original ARM64 split")
    def test_APK01_MAP05_DST07_supported_native_contracts(self):
        report = native.analyze(c.APKS)
        self.assertEqual([], report["errors"])
        self.assertEqual({"nearestLine", "reroute"}, set(report["exports"]))
        self.assertEqual(13, len(report["routines"]))
        for row in report["routines"].values():
            self.assertEqual([dict(offset=row["reference"], exact_words=16)], row["candidates"])
