"""Safe file writing helpers."""
from __future__ import annotations

import os
import shutil
import tempfile


def _current_umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


def _write_in_place(target: str, data: bytes) -> None:
    with open(target, "wb") as fh:
        fh.write(data)


def atomic_write_bytes(path: str | os.PathLike[str], data: bytes) -> None:
    """Write ``data`` to ``path`` so a crash can never leave a half-written file.

    The data goes to a temporary file in the same directory, is flushed to disk,
    and then atomically renamed over the target. Symlinks are followed and the
    permissions of an existing file are preserved. If the directory is not
    writable (but the file is), we fall back to writing in place.
    """
    target = os.path.realpath(path)
    directory = os.path.dirname(target) or "."
    try:
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".pynotepad-", suffix=".tmp")
    except OSError:
        _write_in_place(target, data)
        return
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if os.path.exists(target):
            shutil.copymode(target, tmp)
        else:
            os.chmod(tmp, 0o666 & ~_current_umask())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
