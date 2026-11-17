import codecs
import unittest
from unittest import mock

from pynotepad import encoding
from pynotepad.encoding import BinaryFileError, detect_and_decode, display_name, encode


class DetectAndDecodeTests(unittest.TestCase):
    def test_plain_utf8(self):
        result = detect_and_decode("héllo wörld".encode())
        self.assertEqual((result.text, result.encoding, result.bom), ("héllo wörld", "utf-8", False))

    def test_empty_file_is_utf8(self):
        result = detect_and_decode(b"")
        self.assertEqual((result.text, result.encoding), ("", "utf-8"))

    def test_utf8_bom(self):
        result = detect_and_decode(codecs.BOM_UTF8 + "hi".encode())
        self.assertEqual((result.text, result.encoding, result.bom), ("hi", "utf-8", True))

    def test_utf16_le_bom(self):
        raw = codecs.BOM_UTF16_LE + "hi ☃".encode("utf-16-le")
        result = detect_and_decode(raw)
        self.assertEqual((result.text, result.encoding, result.bom), ("hi ☃", "utf-16-le", True))

    def test_utf16_be_bom(self):
        raw = codecs.BOM_UTF16_BE + "hi".encode("utf-16-be")
        self.assertEqual(detect_and_decode(raw).encoding, "utf-16-be")

    def test_utf32_le_bom_is_not_mistaken_for_utf16(self):
        raw = codecs.BOM_UTF32_LE + "hi".encode("utf-32-le")
        result = detect_and_decode(raw)
        self.assertEqual((result.text, result.encoding), ("hi", "utf-32-le"))

    def test_binary_data_is_rejected(self):
        with self.assertRaises(BinaryFileError):
            detect_and_decode(bytes(range(256)))

    def test_legacy_encoding_falls_back_to_cp1252_without_chardet(self):
        with mock.patch.object(encoding, "_guess_with_chardet", return_value=None):
            result = detect_and_decode("café".encode("cp1252"))
        self.assertEqual((result.text, result.encoding), ("café", "cp1252"))

    def test_chardet_guess_is_used_when_available(self):
        raw = "日本語のテキスト".encode("shift_jis")
        with mock.patch.object(encoding, "_guess_with_chardet", return_value="shift_jis"):
            result = detect_and_decode(raw)
        self.assertEqual((result.text, result.encoding), ("日本語のテキスト", "shift_jis"))

    def test_wrong_chardet_guess_does_not_crash(self):
        with mock.patch.object(encoding, "_guess_with_chardet", return_value="ascii"):
            result = detect_and_decode(b"caf\xe9")
        self.assertEqual(result.encoding, "cp1252")

    def test_undefined_cp1252_byte_falls_back_to_latin1(self):
        with mock.patch.object(encoding, "_guess_with_chardet", return_value=None):
            result = detect_and_decode(b"a\x81b")  # 0x81 is undefined in cp1252
        self.assertEqual((result.text, result.encoding), ("a\x81b", "latin-1"))


class EncodeTests(unittest.TestCase):
    def test_roundtrip_with_bom(self):
        data, enc, bom = encode("hi", "utf-8", True)
        self.assertEqual((data, enc, bom), (codecs.BOM_UTF8 + b"hi", "utf-8", True))

    def test_roundtrip_utf16(self):
        data, _, _ = encode("hi", "utf-16-le", True)
        self.assertEqual(detect_and_decode(data).text, "hi")

    def test_unencodable_text_falls_back_to_utf8(self):
        data, enc, bom = encode("日本", "cp1252", True)
        self.assertEqual((data, enc, bom), ("日本".encode(), "utf-8", False))

    def test_unknown_codec_falls_back_to_utf8(self):
        _, enc, _ = encode("x", "not-a-codec", False)
        self.assertEqual(enc, "utf-8")


class DisplayNameTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(display_name("utf-8"), "UTF-8")
        self.assertEqual(display_name("utf-8", True), "UTF-8 with BOM")
        self.assertEqual(display_name("cp1252"), "Windows-1252")
        self.assertEqual(display_name("shift_jis"), "SHIFT_JIS")


if __name__ == "__main__":
    unittest.main()
