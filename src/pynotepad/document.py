"""Loading and saving documents: encoding + line-ending handling (no GTK).

Inside the editor all text uses ``\\n``. The original line ending of the file
is remembered separately and restored on save, so opening and saving a
Windows file never silently converts it.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from .encoding import BinaryFileError, Decoded, detect_and_decode, encode
from .fileio import atomic_write_bytes

__all__ = [
    "BinaryFileError", "EOL_NAMES", "LoadedDocument", "apply_eol",
    "detect_eol", "load", "normalize_newlines", "save",
]

EOL_NAMES = {"\n": "LF", "\r\n": "CRLF", "\r": "CR"}


@dataclass(frozen=True)
class LoadedDocument:
    text: str       # newlines normalised to "\n"
    encoding: str
    bom: bool
    eol: str        # the file's dominant line ending


def detect_eol(text: str) -> str:
    """Return the dominant line ending of ``text`` (``\\n`` if there is none)."""
    crlf = text.count("\r\n")
    counts = (
        ("\n", text.count("\n") - crlf),
        ("\r\n", crlf),
        ("\r", text.count("\r") - crlf),
    )
    return max(counts, key=lambda item: item[1])[0]  # ties favour "\n"


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def apply_eol(text: str, eol: str) -> str:
    return text if eol == "\n" else text.replace("\n", eol)


def load(path: str | os.PathLike[str]) -> LoadedDocument:
    with open(path, "rb") as fh:
        raw = fh.read()
    decoded: Decoded = detect_and_decode(raw)
    return LoadedDocument(
        text=normalize_newlines(decoded.text),
        encoding=decoded.encoding,
        bom=decoded.bom,
        eol=detect_eol(decoded.text),
    )


def save(
    path: str | os.PathLike[str], text: str, encoding: str, bom: bool, eol: str
) -> tuple[str, bool]:
    """Write ``text`` atomically. Returns the (encoding, bom) actually used."""
    data, used_encoding, used_bom = encode(apply_eol(text, eol), encoding, bom)
    atomic_write_bytes(path, data)
    return used_encoding, used_bom
