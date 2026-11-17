"""Remembers which tabs were open so the next launch can restore them."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from . import paths
from .recovery import is_safe_id
from .storage import read_json, write_json


def _non_negative_int(value: Any, default: int = 0) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return default


@dataclass
class SessionTab:
    """One tab. ``path`` is None for a never-saved (untitled) tab.

    ``snapshot_id`` names the crash-recovery snapshot holding this tab's unsaved
    text; it is what lets untitled tabs (and unsaved edits) survive a restart.
    """

    path: str | None = None
    line: int = 0
    column: int = 0
    snapshot_id: str | None = None


@dataclass
class Session:
    tabs: list[SessionTab] = field(default_factory=list)
    active: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Session:
        tabs: list[SessionTab] = []
        raw_tabs = data.get("tabs")
        for item in raw_tabs if isinstance(raw_tabs, list) else []:
            if not isinstance(item, dict):
                continue
            path = item.get("path")
            path = path if isinstance(path, str) and path else None
            snapshot_id = item.get("snapshot_id")
            snapshot_id = snapshot_id if is_safe_id(snapshot_id) else None
            if path is None and snapshot_id is None:
                continue  # nothing to restore
            tabs.append(SessionTab(
                path=path,
                line=_non_negative_int(item.get("line")),
                column=_non_negative_int(item.get("column")),
                snapshot_id=snapshot_id,
            ))
        active = _non_negative_int(data.get("active"))
        return cls(tabs=tabs, active=min(active, max(len(tabs) - 1, 0)))

    def to_dict(self) -> dict[str, Any]:
        tabs = []
        for tab in self.tabs:
            entry: dict[str, Any] = {"line": tab.line, "column": tab.column}
            if tab.path is not None:
                entry["path"] = tab.path
            if tab.snapshot_id is not None:
                entry["snapshot_id"] = tab.snapshot_id
            tabs.append(entry)
        return {"version": 2, "active": self.active, "tabs": tabs}

    @classmethod
    def load(cls, path: str | os.PathLike[str] | None = None) -> Session:
        return cls.from_dict(read_json(path or paths.session_file()) or {})

    def save(self, path: str | os.PathLike[str] | None = None) -> None:
        write_json(path or paths.session_file(), self.to_dict())
