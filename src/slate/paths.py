"""Where PyNotepad keeps its files, following the XDG base directory spec.

This module (like the other non-GTK modules) must never import ``gi`` so that the
core logic stays importable and unit-testable without a display.
"""
from __future__ import annotations

import os
from pathlib import Path

_DIR_NAME = "slate"


def _xdg(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable)
    if value and os.path.isabs(value):
        return Path(value)
    return Path.home() / fallback


def config_dir() -> Path:
    """``~/.config/slate`` (honours ``XDG_CONFIG_HOME``)."""
    return _xdg("XDG_CONFIG_HOME", ".config") / _DIR_NAME


def data_dir() -> Path:
    """``~/.local/share/slate`` (honours ``XDG_DATA_HOME``)."""
    return _xdg("XDG_DATA_HOME", ".local/share") / _DIR_NAME


def settings_file() -> Path:
    return config_dir() / "settings.json"


def session_file() -> Path:
    return config_dir() / "session.json"


def recovery_dir() -> Path:
    return data_dir() / "recovery"
