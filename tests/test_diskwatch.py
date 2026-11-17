import os
import tempfile
import unittest
from pathlib import Path

from pynotepad.diskwatch import DiskState, FileSignature, compare, signature


class SignatureTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "f.txt"

    def test_missing_file_has_no_signature(self):
        self.assertIsNone(signature(self.path))

    def test_signature_reflects_size_and_mtime(self):
        self.path.write_text("abc")
        sig = signature(self.path)
        self.assertEqual(sig.size, 3)
        self.assertEqual(sig.mtime_ns, os.stat(self.path).st_mtime_ns)

    def test_rewrite_changes_signature(self):
        self.path.write_text("abc")
        before = signature(self.path)
        self.path.write_text("abcd")
        self.assertNotEqual(before, signature(self.path))

    def test_touch_changes_signature(self):
        self.path.write_text("abc")
        before = signature(self.path)
        info = os.stat(self.path)
        os.utime(self.path, ns=(info.st_atime_ns, info.st_mtime_ns + 5_000_000_000))
        self.assertNotEqual(before, signature(self.path))

    def test_symlink_is_followed(self):
        self.path.write_text("abc")
        link = Path(self._tmp.name) / "link"
        link.symlink_to(self.path)
        self.assertEqual(signature(link), signature(self.path))


class CompareTests(unittest.TestCase):
    A = FileSignature(1, 10)
    B = FileSignature(2, 10)

    def test_unchanged(self):
        self.assertIs(compare(self.A, self.A), DiskState.UNCHANGED)

    def test_changed(self):
        self.assertIs(compare(self.A, self.B), DiskState.CHANGED)

    def test_deleted(self):
        self.assertIs(compare(self.A, None), DiskState.DELETED)

    def test_never_existed_and_still_missing(self):
        self.assertIs(compare(None, None), DiskState.UNCHANGED)

    def test_appeared_since_opening(self):
        self.assertIs(compare(None, self.A), DiskState.CHANGED)


if __name__ == "__main__":
    unittest.main()
