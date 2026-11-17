"""Tiny JSON persistence layer used by settings, session and crash recovery."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .fileio import atomic_write_bytes


def read_json(path: str | os.PathLike[str]) -> dict[str, Any] | None:
    """Return the JSON object stored at ``path`` or None if missing/corrupt."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_json(path: str | os.PathLike[str], data: dict[str, Any]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
    atomic_write_bytes(path, payload)
