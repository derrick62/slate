"""Detect files that changed (or vanished) on disk behind the editor's back."""
from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class FileSignature:
    """Cheap fingerprint of a file: modification time (ns) and size."""

    mtime_ns: int
    size: int


class DiskState(Enum):
    UNCHANGED = "unchanged"
    CHANGED = "changed"
    DELETED = "deleted"


def signature(path: str | os.PathLike[str]) -> FileSignature | None:
    """Fingerprint of ``path`` (following symlinks), or None if it can't be read."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return FileSignature(info.st_mtime_ns, info.st_size)


def compare(known: FileSignature | None, current: FileSignature | None) -> DiskState:
    """Compare what we last saw with what is on disk now.

    ``known`` is None for a file that did not exist when the tab was opened
    (``pynotepad newfile.txt``); if it has appeared since, that counts as a change.
    """
    if current is None:
        return DiskState.DELETED if known is not None else DiskState.UNCHANGED
    if known is None or known != current:
        return DiskState.CHANGED
    return DiskState.UNCHANGED
