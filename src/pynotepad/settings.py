"""User settings stored in ``~/.config/pynotepad/settings.json``."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, fields
from typing import Any

from . import paths
from .storage import read_json, write_json

DEFAULT_FONT_SIZE = 12
DEFAULT_FONT_FAMILY = "Monospace"
DEFAULT_FONT_WEIGHT = "normal"

# Allowed ranges for integer settings (anything outside is clamped).
_LIMITS = {
    "font_size": (6, 60),
    "autosave_interval": (0, 3600),
    "window_width": (300, 10_000),
    "window_height": (200, 10_000),
}


@dataclass
class Settings:
    font_size: int = DEFAULT_FONT_SIZE
    font_family: str = DEFAULT_FONT_FAMILY
    font_weight: str = DEFAULT_FONT_WEIGHT
    word_wrap: bool = False
    dark_mode: bool = False
    show_status_bar: bool = True
    keep_unsaved_on_quit: bool = True  # quit without prompting; unsaved tabs return next launch
    autosave_interval: int = 30  # seconds between crash-recovery snapshots; 0 = off
    window_width: int = 900
    window_height: int = 650
    window_maximized: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Settings:
        """Build settings from untrusted JSON: wrong types fall back to defaults."""
        defaults = cls()
        values: dict[str, Any] = {}
        for field in fields(cls):
            default = getattr(defaults, field.name)
            raw = data.get(field.name, default)
            if isinstance(default, bool):
                value = raw if isinstance(raw, bool) else default
            elif isinstance(default, str):
                value = raw.strip() if isinstance(raw, str) and raw.strip() else default
            else:
                value = raw if isinstance(raw, int) and not isinstance(raw, bool) else default
                low, high = _LIMITS[field.name]
                value = max(low, min(high, value))
            values[field.name] = value
        return cls(**values)

    @classmethod
    def load(cls, path: str | os.PathLike[str] | None = None) -> Settings:
        return cls.from_dict(read_json(path or paths.settings_file()) or {})

    def save(self, path: str | os.PathLike[str] | None = None) -> None:
        write_json(path or paths.settings_file(), asdict(self))
