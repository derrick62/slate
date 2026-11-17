"""Crash recovery: periodic snapshots of unsaved work.

Every modified tab is snapshotted to its own JSON file while you type. A snapshot
is deleted as soon as its tab is saved or deliberately discarded. So any snapshot
still on disk at the next start means the app died (crash, power loss, kill -9)
with unsaved work, and that work is offered back.
"""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import paths
from .storage import read_json, write_json

log = logging.getLogger(__name__)

_VALID_EOLS = ("\n", "\r\n", "\r")
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def is_safe_id(value: object) -> bool:
    """Snapshot ids become file names, so only allow a boring character set."""
    return isinstance(value, str) and _SAFE_ID.match(value) is not None


@dataclass
class Snapshot:
    id: str
    text: str
    path: str | None = None
    encoding: str = "utf-8"
    bom: bool = False
    eol: str = "\n"
    saved_at: float = field(default_factory=time.time)


class RecoveryStore:
    def __init__(self, directory: str | os.PathLike[str] | None = None) -> None:
        self.directory = Path(directory) if directory else paths.recovery_dir()

    def _file(self, snapshot_id: str) -> Path:
        if not is_safe_id(snapshot_id):
            raise ValueError(f"unsafe snapshot id: {snapshot_id!r}")
        return self.directory / f"{snapshot_id}.json"

    def write(self, snapshot: Snapshot) -> None:
        write_json(self._file(snapshot.id), asdict(snapshot))

    def remove(self, snapshot_id: str) -> None:
        if not is_safe_id(snapshot_id):
            return
        try:
            self._file(snapshot_id).unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            log.warning("Could not remove snapshot %s: %s", snapshot_id, exc)

    def load_all(self) -> list[Snapshot]:
        """All readable snapshots, oldest first. Corrupt files are skipped."""
        if not self.directory.is_dir():
            return []
        snapshots: list[Snapshot] = []
        for file in self.directory.glob("*.json"):
            if not is_safe_id(file.stem):
                log.warning("Ignoring recovery file with unexpected name %s", file)
                continue
            data = read_json(file)
            snapshot = self._parse(file.stem, data) if data is not None else None
            if snapshot is None:
                log.warning("Ignoring unreadable recovery file %s", file)
                continue
            snapshots.append(snapshot)
        return sorted(snapshots, key=lambda s: s.saved_at)

    @staticmethod
    def _parse(snapshot_id: str, data: dict[str, Any]) -> Snapshot | None:
        text = data.get("text")
        if not isinstance(text, str):
            return None
        path = data.get("path")
        eol = data.get("eol")
        saved_at = data.get("saved_at")
        encoding = data.get("encoding")
        return Snapshot(
            id=snapshot_id,  # trust the file name, not the file content
            text=text,
            path=path if isinstance(path, str) and path else None,
            encoding=encoding if isinstance(encoding, str) and encoding else "utf-8",
            bom=data.get("bom") is True,
            eol=eol if eol in _VALID_EOLS else "\n",
            saved_at=float(saved_at) if isinstance(saved_at, (int, float)) else 0.0,
        )

    def clear(self) -> None:
        for snapshot in self.load_all():
            self.remove(snapshot.id)
