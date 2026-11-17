import os
import stat
import tempfile
import unittest
from pathlib import Path

from pynotepad import document
from pynotepad.document import apply_eol, detect_eol, normalize_newlines


class LineEndingTests(unittest.TestCase):
    def test_detect(self):
        self.assertEqual(detect_eol("a\nb\n"), "\n")
        self.assertEqual(detect_eol("a\r\nb\r\n"), "\r\n")
        self.assertEqual(detect_eol("a\rb\r"), "\r")
        self.assertEqual(detect_eol("no newline"), "\n")
        self.assertEqual(detect_eol(""), "\n")

    def test_mixed_uses_majority_and_ties_prefer_lf(self):
        self.assertEqual(detect_eol("a\r\nb\r\nc\n"), "\r\n")
        self.assertEqual(detect_eol("a\r\nb\n"), "\n")

    def test_normalize_and_apply(self):
        self.assertEqual(normalize_newlines("a\r\nb\rc\n"), "a\nb\nc\n")
        self.assertEqual(apply_eol("a\nb", "\r\n"), "a\r\nb")
        self.assertEqual(apply_eol("a\nb", "\n"), "a\nb")


class FileRoundTripTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_crlf_file_stays_crlf(self):
        path = self.dir / "win.txt"
        path.write_bytes(b"one\r\ntwo\r\n")
        doc = document.load(path)
        self.assertEqual((doc.text, doc.eol), ("one\ntwo\n", "\r\n"))
        document.save(path, doc.text + "three\n", doc.encoding, doc.bom, doc.eol)
        self.assertEqual(path.read_bytes(), b"one\r\ntwo\r\nthree\r\n")

    def test_bom_and_encoding_preserved(self):
        path = self.dir / "bom.txt"
        path.write_bytes(b"\xef\xbb\xbfhello\n")
        doc = document.load(path)
        self.assertTrue(doc.bom)
        document.save(path, "bye\n", doc.encoding, doc.bom, doc.eol)
        self.assertEqual(path.read_bytes(), b"\xef\xbb\xbfbye\n")

    def test_save_reports_fallback_encoding(self):
        path = self.dir / "x.txt"
        used = document.save(path, "日本", "cp1252", False, "\n")
        self.assertEqual(used, ("utf-8", False))

    def test_new_file_gets_normal_permissions(self):
        path = self.dir / "new.txt"
        document.save(path, "x", "utf-8", False, "\n")
        mode = stat.S_IMODE(path.stat().st_mode)
        self.assertEqual(mode & 0o600, 0o600)

    def test_existing_permissions_are_preserved(self):
        path = self.dir / "script.sh"
        path.write_text("old")
        path.chmod(0o755)
        document.save(path, "new", "utf-8", False, "\n")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755)
        self.assertEqual(path.read_text(), "new")

    def test_symlink_target_is_updated_not_replaced(self):
        target = self.dir / "real.txt"
        target.write_text("old")
        link = self.dir / "link.txt"
        link.symlink_to(target)
        document.save(link, "new", "utf-8", False, "\n")
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.read_text(), "new")

    def test_no_temp_files_left_behind(self):
        path = self.dir / "a.txt"
        document.save(path, "x", "utf-8", False, "\n")
        self.assertEqual(os.listdir(self.dir), ["a.txt"])

    def test_binary_file_raises(self):
        path = self.dir / "blob.bin"
        path.write_bytes(bytes(range(256)))
        with self.assertRaises(document.BinaryFileError):
            document.load(path)


if __name__ == "__main__":
    unittest.main()
