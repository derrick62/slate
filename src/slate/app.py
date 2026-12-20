# ruff: noqa: E402
"""The Gtk.Application: single instance, keyboard shortcuts, startup restore."""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from . import APP_ID, APP_NAME
from .recovery import RecoveryStore
from .session import Session
from .settings import Settings
from .window import NotepadWindow

ACCELERATORS = {
    "win.new_tab": ["<Ctrl>t", "<Ctrl>n"],
    "win.new_window": ["<Ctrl><Shift>n"],
    "win.open": ["<Ctrl>o"],
    "win.save": ["<Ctrl>s"],
    "win.save_as": ["<Ctrl><Shift>s"],
    "win.save_all": ["<Ctrl><Alt>s"],
    "win.print": ["<Ctrl>p"],
    "win.close_tab": ["<Ctrl>w"],
    "win.quit": ["<Ctrl>q"],
    "win.redo": ["<Ctrl>y"],  # Ctrl+Z / Ctrl+Shift+Z are handled by GtkSourceView itself
    "win.find": ["<Ctrl>f", "<Ctrl>h"],
    "win.find_next": ["F3"],
    "win.find_prev": ["<Shift>F3"],
    "win.bold": ["<Ctrl>b"],
    "win.italic": ["<Ctrl>i"],
    "win.underline": ["<Ctrl>u"],
    "win.goto": ["<Ctrl>g"],
    "win.time_date": ["F5"],
    "win.zoom_in": ["<Ctrl>plus", "<Ctrl>equal", "<Ctrl>KP_Add"],
    "win.zoom_out": ["<Ctrl>minus", "<Ctrl>KP_Subtract"],
    "win.zoom_reset": ["<Ctrl>0"],
    "win.next_tab": ["<Ctrl>Page_Down", "<Ctrl>Tab"],
    "win.prev_tab": ["<Ctrl>Page_Up", "<Ctrl><Shift>ISO_Left_Tab"],
}


class NotepadApp(Gtk.Application):
    def __init__(self) -> None:
        GLib.set_prgname(APP_ID)
        GLib.set_application_name(APP_NAME)
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.window: NotepadWindow | None = None

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        for action, keys in ACCELERATORS.items():
            self.set_accels_for_action(action, keys)

    def _ensure_window(self) -> NotepadWindow:
        if self.window is None:
            self.window = NotepadWindow(self, Settings.load(), RecoveryStore())
            self.window.restore_previous_state(Session.load())
        return self.window

    def do_activate(self) -> None:
        window = self._ensure_window()
        window.present()
        window.focus_editor()

    def do_open(self, files, _n_files, _hint) -> None:
        """Files passed on the command line (or by the file manager) open as tabs.

        Because the application is single-instance, launching ``slate file``
        while it is already running opens a new tab in the existing window.
        """
        window = self._ensure_window()
        for gfile in files:
            path = gfile.get_path()
            if path:
                window.open_path(path)
        window.present()
        window.focus_editor()
