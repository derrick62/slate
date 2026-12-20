"""Detect, decode and encode text files."""
from __future__ import annotations

import codecs
from dataclasses import dataclass

_SAMPLE_SIZE = 200_000
_BINARY_SNIFF = 8192
_MIN_CONFIDENCE = 0.5

# Longest BOMs first: the UTF-32 LE BOM starts with the UTF-16 LE BOM.
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
BOM_FOR = {encoding: bom for bom, encoding in _BOMS}

_DISPLAY = {
    "utf-8": "UTF-8",
    "utf-16-le": "UTF-16 LE",
    "utf-16-be": "UTF-16 BE",
    "utf-32-le": "UTF-32 LE",
    "utf-32-be": "UTF-32 BE",
    "cp1252": "Windows-1252",
    "latin-1": "ISO-8859-1",
}


class BinaryFileError(ValueError):
    """Raised when a file looks like binary data rather than text."""


@dataclass(frozen=True)
class Decoded:
    text: str
    encoding: str  # canonical Python codec name, e.g. "utf-8", "cp1252"
    bom: bool      # True if the file started with a byte order mark


def display_name(encoding: str, bom: bool = False) -> str:
    """Human readable encoding name for the status bar."""
    name = _DISPLAY.get(encoding, encoding.upper())
    return f"{name} with BOM" if bom else name


def _guess_with_chardet(raw: bytes) -> str | None:
    """Ask chardet (if installed) for a best guess; None if unsure or missing."""
    try:
        import chardet
    except ImportError:
        return None
    result = chardet.detect(raw[:_SAMPLE_SIZE])
    name = result.get("encoding")
    if not name or (result.get("confidence") or 0.0) < _MIN_CONFIDENCE:
        return None
    try:
        return codecs.lookup(name).name
    except LookupError:
        return None


def detect_and_decode(raw: bytes) -> Decoded:
    """Decode ``raw`` using the best available guess.

    Order: BOM, strict UTF-8, chardet (optional), Windows-1252, ISO-8859-1.
    The last one can decode any byte sequence, so this never fails on text.
    Raises BinaryFileError if the data looks binary.
    """
    for bom, encoding in _BOMS:
        if raw.startswith(bom):
            try:
                return Decoded(raw[len(bom):].decode(encoding), encoding, True)
            except UnicodeDecodeError:
                break  # bogus BOM, keep trying

    if b"\x00" in raw[:_BINARY_SNIFF]:
        raise BinaryFileError("File appears to be binary, not text.")

    try:
        return Decoded(raw.decode("utf-8"), "utf-8", False)
    except UnicodeDecodeError:
        pass

    guess = _guess_with_chardet(raw)
    if guess:
        try:
            return Decoded(raw.decode(guess), guess, False)
        except (UnicodeDecodeError, LookupError):
            pass

    try:
        return Decoded(raw.decode("cp1252"), "cp1252", False)
    except UnicodeDecodeError:
        return Decoded(raw.decode("latin-1"), "latin-1", False)


def encode(text: str, encoding: str, bom: bool) -> tuple[bytes, str, bool]:
    """Encode ``text``; fall back to UTF-8 if the original encoding can't hold it.

    Returns ``(data, encoding_used, bom_used)``.
    """
    try:
        data = text.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        encoding, bom = "utf-8", False
        data = text.encode("utf-8")
    prefix = BOM_FOR.get(encoding, b"") if bom else b""
    return prefix + data, encoding, bom
