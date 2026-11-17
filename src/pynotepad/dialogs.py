# ruff: noqa: E402
"""Small dialogs: errors, "save changes?" and "go to line"."""
from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk


def show_error(parent: Gtk.Window, message: str, detail: str | None = None) -> None:
    dialog = Gtk.AlertDialog(message=message)
    if detail:
        dialog.set_detail(detail)
    dialog.show(parent)


def ask_save_changes(parent: Gtk.Window, name: str, callback: Callable[[str], None]) -> None:
    """Ask what to do with unsaved changes; callback gets "save", "discard" or "cancel"."""
    dialog = Gtk.AlertDialog(
        message=f"Do you want to save changes to {name}?",
        detail="Your changes will be lost if you don't save them.",
        buttons=["Cancel", "Don't Save", "Save"],
        cancel_button=0,
        default_button=2,
    )

    def done(source: Gtk.AlertDialog, result) -> None:
        try:
            choice = source.choose_finish(result)
        except GLib.Error:
            callback("cancel")
            return
        callback(("cancel", "discard", "save")[choice])

    dialog.choose(parent, None, done)


def ask_file_changed(parent: Gtk.Window, name: str, callback: Callable[[str], None]) -> None:
    """A file with unsaved edits changed on disk; callback gets "reload" or "keep"."""
    dialog = Gtk.AlertDialog(
        message=f"{name} was changed on disk",
        detail="Another program modified this file, and you also have unsaved changes here. "
        "Reloading discards your changes.",
        buttons=["Keep My Version", "Reload from Disk"],
        cancel_button=0,
        default_button=0,  # the safe choice
    )

    def done(source: Gtk.AlertDialog, result) -> None:
        try:
            choice = source.choose_finish(result)
        except GLib.Error:
            callback("keep")
            return
        callback("reload" if choice == 1 else "keep")

    dialog.choose(parent, None, done)


def goto_line_dialog(
    parent: Gtk.Window, line_count: int, current_line: int, on_go: Callable[[int], None]
) -> None:
    """Ask for a 1-based line number and call ``on_go`` with it."""
    window = Gtk.Window(title="Go To Line", transient_for=parent, modal=True, resizable=False)
    box = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL, spacing=8,
        margin_top=12, margin_bottom=12, margin_start=12, margin_end=12,
    )
    spin = Gtk.SpinButton.new_with_range(1, max(1, line_count), 1)
    spin.set_value(current_line)
    button = Gtk.Button(label="Go")
    box.append(Gtk.Label(label=f"Line number (1 \u2013 {max(1, line_count)}):", xalign=0.0))
    box.append(spin)
    box.append(button)
    window.set_child(box)
    window.set_default_widget(button)

    def go(*_args: object) -> None:
        number = spin.get_value_as_int()
        window.destroy()
        on_go(number)

    def on_key(_controller, keyval, _keycode, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            window.destroy()
            return True
        return False

    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", on_key)
    window.add_controller(keys)
    button.connect("clicked", go)
    spin.connect("activate", go)
    window.present()
    spin.grab_focus()
