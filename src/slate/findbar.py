# ruff: noqa: E402
"""Find / replace bar shown above the editor."""
from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GtkSource", "5")
from gi.repository import Gtk, GtkSource

from .tab import EditorTab


class FindBar(Gtk.SearchBar):
    """Find, replace, replace-all and live "N matches" counting.

    Navigation uses plain ``Gtk.TextIter`` searches (stable across GtkSourceView
    versions). The ``SearchContext`` of each tab is only used for highlighting
    every match and for the match counter.
    """

    def __init__(
        self,
        get_tab: Callable[[], EditorTab | None],
        search_settings: GtkSource.SearchSettings,
    ) -> None:
        super().__init__()
        self._get_tab = get_tab
        self._settings = search_settings

        self.search_entry = Gtk.SearchEntry(placeholder_text="Find", hexpand=True)
        self.replace_entry = Gtk.Entry(placeholder_text="Replace with", hexpand=True)
        self.case_check = Gtk.CheckButton(label="Match case")
        self.info = Gtk.Label(xalign=0.0, width_chars=12)

        prev_button = Gtk.Button(label="Previous")
        next_button = Gtk.Button(label="Next")
        replace_button = Gtk.Button(label="Replace")
        replace_all_button = Gtk.Button(label="Replace All")

        box = Gtk.Box(spacing=6, margin_top=4, margin_bottom=4, margin_start=6, margin_end=6)
        for widget in (
            self.search_entry, self.replace_entry, self.case_check, self.info,
            prev_button, next_button, replace_button, replace_all_button,
        ):
            box.append(widget)
        self.set_child(box)
        self.connect_entry(self.search_entry)

        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_entry.connect("activate", lambda *_: self.find(True))
        self.case_check.connect("toggled", self._on_case_toggled)
        prev_button.connect("clicked", lambda *_: self.find(False))
        next_button.connect("clicked", lambda *_: self.find(True))
        replace_button.connect("clicked", lambda *_: self.replace_one())
        replace_all_button.connect("clicked", lambda *_: self.replace_all())
        self.connect("notify::search-mode-enabled", self._on_mode_changed)

    # ---------------------------------------------------------------- showing
    def open(self) -> None:
        """Show the bar, pre-filling the search box from a one-line selection."""
        tab = self._get_tab()
        if tab is not None:
            selected = tab.selected_text()
            if selected and "\n" not in selected:
                self.search_entry.set_text(selected)
        self.set_search_mode(True)
        self.search_entry.grab_focus()
        self.search_entry.select_region(0, -1)

    def _on_mode_changed(self, *_args: object) -> None:
        if not self.get_search_mode():
            tab = self._get_tab()
            if tab is not None:
                tab.view.grab_focus()

    # ------------------------------------------------------------- searching
    def _flags(self) -> Gtk.TextSearchFlags:
        flags = Gtk.TextSearchFlags.TEXT_ONLY
        if not self.case_check.get_active():
            flags |= Gtk.TextSearchFlags.CASE_INSENSITIVE
        return flags

    def _search(self, origin: Gtk.TextIter, term: str, forward: bool):
        search = origin.forward_search if forward else origin.backward_search
        result = search(term, self._flags(), None)
        if not result:
            return None
        if len(result) == 3:  # some PyGObject versions return (found, start, end)
            return (result[1], result[2]) if result[0] else None
        return result

    def find(self, forward: bool = True, incremental: bool = False) -> bool:
        """Select the next/previous match, wrapping around the document."""
        tab = self._get_tab()
        term = self.search_entry.get_text()
        if tab is None or not term:
            return False
        start, end = tab.selection()
        if forward:
            origin = start if incremental else end
        else:
            origin = start
        match = self._search(origin, term, forward)
        if match is None:  # wrap around
            wrap_from = tab.buffer.get_start_iter() if forward else tab.buffer.get_end_iter()
            match = self._search(wrap_from, term, forward)
        if match is None:
            self.info.set_text("Not found")
            return False
        tab.select(match[0], match[1])
        return True

    def replace_one(self) -> None:
        tab = self._get_tab()
        term = self.search_entry.get_text()
        if tab is None or not term:
            return
        start, end = tab.selection()
        selected = start.get_text(end)
        same = selected == term if self.case_check.get_active() else selected.lower() == term.lower()
        if selected and same:
            tab.buffer.begin_user_action()
            tab.buffer.delete(start, end)
            tab.buffer.insert_at_cursor(self.replace_entry.get_text(), -1)
            tab.buffer.end_user_action()
        self.find(True)

    def replace_all(self) -> int:
        tab = self._get_tab()
        term = self.search_entry.get_text()
        if tab is None or not term:
            return 0
        replacement = self.replace_entry.get_text()
        count = 0
        tab.buffer.begin_user_action()  # one undo step for the whole operation
        it = tab.buffer.get_start_iter()
        while True:
            match = self._search(it, term, True)
            if match is None:
                break
            start, end = match
            tab.buffer.delete(start, end)
            tab.buffer.insert(start, replacement, -1)  # `start` now sits after the new text
            it = start
            count += 1
        tab.buffer.end_user_action()
        self.info.set_text(f"Replaced {count}")
        return count

    # --------------------------------------------------------------- feedback
    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        text = entry.get_text()
        self._settings.set_search_text(text or None)
        self.update_count()
        self.find(True, incremental=True)

    def _on_case_toggled(self, button: Gtk.CheckButton) -> None:
        self._settings.set_case_sensitive(button.get_active())
        self.update_count()

    def update_count(self, tab: EditorTab | None = None) -> None:
        tab = tab or self._get_tab()
        if tab is None or not self.search_entry.get_text():
            self.info.set_text("")
            return
        count = tab.search_context.get_occurrences_count()
        if count < 0:
            self.info.set_text("\u2026")  # still counting
        elif count == 0:
            self.info.set_text("No matches")
        else:
            self.info.set_text(f"{count} match" + ("" if count == 1 else "es"))
