# ruff: noqa: E402
"""The main window: tabs, menus, status bar, session restore and crash recovery."""
from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GtkSource", "5")
from gi.repository import Gdk, Gio, GLib, Gtk, GtkSource, Pango

from . import dialogs, diskwatch, document
from .encoding import BinaryFileError
from .encoding import display_name as encoding_display_name
from .findbar import FindBar
from .recovery import RecoveryStore, Snapshot
from .session import Session, SessionTab
from .settings import DEFAULT_FONT_SIZE, Settings
from .tab import EditorTab, TabLabel

log = logging.getLogger(__name__)


class NotepadWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, settings: Settings, recovery: RecoveryStore) -> None:
        super().__init__(application=app)
        self.settings = settings
        self.recovery = recovery
        self._restoring = False   # don't write the session while it is being rebuilt
        self._closing = False     # ...or while the window is going away
        self._force_close = False
        self._close_pending = False  # a close request is queued; avoids scheduling it twice
        self._notice_source = 0
        self._autosave_source = 0

        self.set_default_size(settings.window_width, settings.window_height)
        self.set_icon_name("slate")
        if settings.window_maximized:
            self.maximize()

        # One SearchSettings shared by every tab, so the highlighted text follows the find box.
        self.search_settings = GtkSource.SearchSettings()

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self._apply_font()
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", settings.dark_mode)

        # HeaderBar with tabs on the same line as the window close button.
        header = Gtk.HeaderBar(show_title_buttons=True)
        self.tab_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        tab_scroller = Gtk.ScrolledWindow(
            vscrollbar_policy=Gtk.PolicyType.NEVER,
            hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
            propagate_natural_width=True,
            hexpand=True,
        )
        tab_scroller.set_child(self.tab_strip)
        new_button = Gtk.Button.new_from_icon_name("list-add-symbolic")
        new_button.set_has_frame(False)
        new_button.set_tooltip_text("New tab (Ctrl+T)")
        new_button.connect("clicked", lambda *_: self.new_tab())

        tab_bar_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4, hexpand=True)
        tab_bar_box.append(tab_scroller)
        tab_bar_box.append(new_button)
        header.set_title_widget(tab_bar_box)
        self.set_titlebar(header)

        # Hidden-tab Notebook holds the editor pages.
        self.notebook = Gtk.Notebook(show_tabs=False, show_border=False, hexpand=True, vexpand=True)
        self.notebook.connect("switch-page", self._on_switch_page)
        self.notebook.connect("page-reordered", lambda *_: self.save_session())

        self.findbar = FindBar(self.current_tab, self.search_settings)

        self.notice = Gtk.Label(
            xalign=0.0, hexpand=True, margin_start=10, ellipsize=Pango.EllipsizeMode.END
        )
        self.status = Gtk.Label(xalign=1.0, margin_end=10)
        self.status_bar = Gtk.Box(margin_top=3, margin_bottom=3)
        self.status_bar.append(self.notice)
        self.status_bar.append(self.status)
        self.status_bar.set_visible(settings.show_status_bar)

        self._setup_actions()
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        layout.append(Gtk.PopoverMenuBar.new_from_model(self._build_menu()))
        layout.append(self.findbar)
        layout.append(self.notebook)
        layout.append(self.status_bar)
        self.set_child(layout)

        # Drag files from the file manager onto the window to open them.
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)

        self.connect("close-request", self._on_close_request)
        self.connect("notify::is-active", self._on_active_changed)
        self._start_autosave()

    # ================================================================== tabs
    def tabs(self) -> list[EditorTab]:
        return [self.notebook.get_nth_page(i) for i in range(self.notebook.get_n_pages())]

    def current_tab(self) -> EditorTab | None:
        index = self.notebook.get_current_page()
        return self.notebook.get_nth_page(index) if index >= 0 else None

    def show_tab(self, tab: EditorTab) -> None:
        self.notebook.set_current_page(self.notebook.page_num(tab))
        tab.view.grab_focus()

    def focus_editor(self) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.view.grab_focus()

    def find_tab(self, path: str) -> EditorTab | None:
        real = os.path.realpath(path)
        for tab in self.tabs():
            if tab.path and os.path.realpath(tab.path) == real:
                return tab
        return None

    def _next_untitled_number(self) -> int:
        used = {t.untitled_number for t in self.tabs() if t.path is None}
        number = 1
        while number in used:
            number += 1
        return number

    def _make_tab(self) -> EditorTab:
        tab = EditorTab(self.search_settings)
        tab.untitled_number = self._next_untitled_number()
        tab.view.set_wrap_mode(self._wrap_mode())
        tab.apply_scheme(self._scheme())
        tab.tab_label = TabLabel(
            tab,
            self.close_tab,
            on_select=self.show_tab,
            on_reorder=self._reorder_tab,
        )
        self.tab_strip.append(tab.tab_label)

        wheel = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._on_wheel)
        tab.view.add_controller(wheel)

        tab.buffer.connect("modified-changed", self._on_modified_changed, tab)
        tab.buffer.connect("notify::cursor-position", self._on_cursor_moved, tab)
        tab.buffer.connect("changed", self._on_cursor_moved_or_changed, tab)
        tab.search_context.connect("notify::occurrences-count", self._on_occurrences, tab)

        self.notebook.append_page(tab, None)
        return tab

    def new_tab(self) -> EditorTab:
        tab = self._make_tab()
        self.show_tab(tab)
        self.save_session()
        return tab

    def close_tab(self, tab: EditorTab) -> None:
        self.confirm_discard(tab, lambda: self._remove_tab(tab))

    def _remove_tab(self, tab: EditorTab) -> None:
        self.recovery.remove(tab.tab_id)
        if tab.tab_label is not None:
            self.tab_strip.remove(tab.tab_label)
        self.notebook.remove_page(self.notebook.page_num(tab))
        if self.notebook.get_n_pages() == 0:
            self.new_tab()  # the window always keeps at least one tab
        self.save_session()

    def _reorder_tab(self, source_tab: EditorTab, target_tab: EditorTab) -> None:
        target_idx = self.notebook.page_num(target_tab)
        if target_idx < 0:
            return
        self.notebook.reorder_child(source_tab, target_idx)
        if source_tab.tab_label is not None and target_tab.tab_label is not None:
            self.tab_strip.remove(source_tab.tab_label)
            tabs = self.tabs()
            new_idx = tabs.index(source_tab)
            if new_idx == 0:
                self.tab_strip.prepend(source_tab.tab_label)
            else:
                prev_label = tabs[new_idx - 1].tab_label
                self.tab_strip.insert_child_after(source_tab.tab_label, prev_label)
        self.save_session()

    def _cycle_tab(self, step: int) -> None:
        count = self.notebook.get_n_pages()
        if count > 1:
            self.notebook.set_current_page((self.notebook.get_current_page() + step) % count)

    # ========================================================== signal handlers
    def _on_switch_page(self, _notebook: Gtk.Notebook, page: EditorTab, _number: int) -> None:
        # Emitted *before* the switch completes, so use `page`, not current_tab().
        for tab in self.tabs():
            if tab.tab_label is not None:
                tab.tab_label.set_active(tab is page)
        self.update_title(page)
        self.update_status(page)
        self.findbar.update_count(page)
        self._check_tab(page, prompt=True)
        GLib.idle_add(self._deferred_save_session)

    def _deferred_save_session(self) -> bool:
        self.save_session()
        return GLib.SOURCE_REMOVE

    def _on_modified_changed(self, _buffer: GtkSource.Buffer, tab: EditorTab) -> None:
        if tab.tab_label is not None:
            tab.tab_label.refresh(tab)
        if not tab.is_modified():
            # Saved, or undone back to the saved state: nothing left to recover.
            self.recovery.remove(tab.tab_id)
            tab.snapshot_stale = False
        if tab is self.current_tab():
            self.update_title(tab)

    def _on_cursor_moved(self, _buffer: GtkSource.Buffer, _pspec: object, tab: EditorTab) -> None:
        if tab is self.current_tab():
            self.update_status(tab)

    def _on_cursor_moved_or_changed(self, _buffer: GtkSource.Buffer, tab: EditorTab) -> None:
        if tab is self.current_tab():
            self.update_status(tab)

    def _on_occurrences(self, _context: GtkSource.SearchContext, _pspec: object, tab: EditorTab) -> None:
        if tab is self.current_tab():
            self.findbar.update_count(tab)

    def _on_wheel(self, controller: Gtk.EventControllerScroll, _dx: float, dy: float) -> bool:
        if controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            self._zoom(-1 if dy > 0 else 1)
            return True
        return False

    def _on_drop(self, _target: Gtk.DropTarget, value: Gdk.FileList, _x: float, _y: float) -> bool:
        opened = False
        for gfile in value.get_files():
            path = gfile.get_path()
            if path:
                opened = self.open_path(path) is not None or opened
        return opened

    # ============================================================ title/status
    def update_title(self, tab: EditorTab | None = None) -> None:
        tab = tab or self.current_tab()
        if tab is None:
            self.set_title("PyNotepad")
            return
        star = "*" if tab.is_modified() else ""
        self.set_title(f"{star}{tab.display_name()} - PyNotepad")

    def update_status(self, tab: EditorTab | None = None) -> None:
        tab = tab or self.current_tab()
        if tab is None:
            return
        line, column = tab.cursor_position()
        zoom = round(self.settings.font_size / DEFAULT_FONT_SIZE * 100)
        self.status.set_text(
            f"Ln {line + 1}, Col {column + 1}   |   {tab.buffer.get_char_count()} chars   |   "
            f"{zoom}%   |   {document.EOL_NAMES[tab.eol]}   |   "
            f"{encoding_display_name(tab.encoding, tab.bom)}"
        )

    def flash(self, message: str, seconds: int = 8) -> None:
        """Show a short-lived message at the left of the status bar."""
        self.notice.set_text(message)
        if self._notice_source:
            GLib.source_remove(self._notice_source)
        self._notice_source = GLib.timeout_add_seconds(seconds, self._clear_notice)

    def _clear_notice(self) -> bool:
        self.notice.set_text("")
        self._notice_source = 0
        return GLib.SOURCE_REMOVE

    # ============================================================ file actions
    def open_dialog(self) -> None:
        dialog = Gtk.FileDialog(title="Open")
        current = self.current_tab()
        if current is not None and current.path:
            dialog.set_initial_folder(Gio.File.new_for_path(os.path.dirname(current.path)))

        def done(source: Gtk.FileDialog, result) -> None:
            try:
                files = source.open_multiple_finish(result)
            except GLib.Error:
                return  # cancelled
            for index in range(files.get_n_items()):
                path = files.get_item(index).get_path()
                if path:
                    self.open_path(path)

        dialog.open_multiple(self, None, done)

    def open_path(self, path: str, *, interactive: bool = True) -> EditorTab | None:
        """Open ``path`` in a tab (reusing an existing tab or an empty one).

        A path that does not exist yet opens as an empty tab that will create the
        file on first save, like ``notepad newfile.txt``. During session restore
        (``interactive=False``) problems are skipped silently.
        """
        path = os.path.abspath(path)
        existing = self.find_tab(path)
        if existing is not None:
            self.show_tab(existing)
            return existing

        loaded = None
        signature = diskwatch.signature(path)  # taken before reading, so a racing write is noticed
        if os.path.exists(path):
            try:
                loaded = document.load(path)
            except BinaryFileError:
                if interactive:
                    dialogs.show_error(self, "This looks like a binary file", path)
                return None
            except OSError as error:
                log.warning("Could not open %s: %s", path, error)
                if interactive:
                    dialogs.show_error(self, "Could not open file", str(error))
                return None
        elif not interactive:
            return None  # a file from the last session that no longer exists

        current = self.current_tab()
        tab = current if current is not None and current.is_pristine() else self._make_tab()
        tab.path = path
        tab.disk_signature = signature
        if loaded is not None:
            tab.encoding, tab.bom, tab.eol = loaded.encoding, loaded.bom, loaded.eol
            tab.set_content(loaded.text)
        tab.guess_language()
        if tab.tab_label is not None:
            tab.tab_label.refresh(tab)
        self.show_tab(tab)
        self.update_title(tab)
        self.update_status(tab)
        self.save_session()
        return tab

    def save_tab(self, tab: EditorTab, then: Callable[[], None] | None = None) -> None:
        if not tab.path:
            self.save_tab_as(tab, then)
            return
        if self._write_tab(tab) and then:
            then()

    def _write_tab(self, tab: EditorTab) -> bool:
        assert tab.path
        try:
            tab.encoding, tab.bom = document.save(
                tab.path, tab.get_content(), tab.encoding, tab.bom, tab.eol
            )
        except OSError as error:
            dialogs.show_error(self, "Could not save file", str(error))
            return False
        tab.disk_signature = diskwatch.signature(tab.path)  # our own write is not an "external" change
        tab.buffer.set_modified(False)
        tab.guess_language()
        self.recovery.remove(tab.tab_id)
        tab.snapshot_stale = False
        if tab.tab_label is not None:
            tab.tab_label.refresh(tab)
        self.update_title()
        self.update_status(tab)
        self.save_session()
        return True

    def save_tab_as(self, tab: EditorTab, then: Callable[[], None] | None = None) -> None:
        dialog = Gtk.FileDialog(title="Save As")
        if tab.path:
            dialog.set_initial_file(Gio.File.new_for_path(tab.path))
        else:
            dialog.set_initial_name(f"{tab.display_name()}.txt")

        def done(source: Gtk.FileDialog, result) -> None:
            try:
                gfile = source.save_finish(result)
            except GLib.Error:
                return  # cancelled
            previous = tab.path
            tab.path = gfile.get_path()
            if self._write_tab(tab):
                if then:
                    then()
            else:
                tab.path = previous

        dialog.save(self, None, done)

    def save_all(self) -> None:
        self._save_sequence([t for t in self.tabs() if t.is_modified()])

    def _save_sequence(self, pending: list[EditorTab]) -> None:
        if pending:
            self.save_tab(pending[0], lambda: self._save_sequence(pending[1:]))

    def confirm_discard(self, tab: EditorTab, proceed: Callable[[], None]) -> None:
        """Call ``proceed`` once ``tab`` has no unsaved work (saved or knowingly discarded)."""
        if not tab.is_modified():
            proceed()
            return

        def answered(choice: str) -> None:
            if choice == "save":
                self.save_tab(tab, proceed)
            elif choice == "discard":
                self.recovery.remove(tab.tab_id)
                proceed()

        dialogs.ask_save_changes(self, tab.display_name(), answered)

    # ================================================================ closing
    def _on_close_request(self, *_args: object) -> bool:
        """Window manager / Ctrl+Q asked us to close.

        GTK ignores ``close()`` while a close-request handler is running, so the
        real work happens from an idle callback; here we only say "not yet".
        """
        if self._force_close:
            return False
        if not self._close_pending:
            self._close_pending = True
            GLib.idle_add(self._begin_close)
        return True

    def _begin_close(self) -> bool:
        self._close_pending = False  # a later close request may start a fresh flow
        if self.settings.keep_unsaved_on_quit and self._snapshot_all_dirty():
            # Notepad-style: no prompts. Unsaved tabs are parked in the recovery store
            # and come back, still modified, on the next launch.
            self._finish_close()
        else:
            # Either the user prefers prompts, or a snapshot could not be written:
            # never lose work silently, so fall back to asking.
            self._confirm_all(self.tabs(), self._finish_close)
        return GLib.SOURCE_REMOVE

    def _confirm_all(self, pending: list[EditorTab], done: Callable[[], None]) -> None:
        if not pending:
            done()
            return
        tab, rest = pending[0], pending[1:]
        if not tab.is_modified():
            self._confirm_all(rest, done)
            return
        self.show_tab(tab)
        self.confirm_discard(tab, lambda: self._confirm_all(rest, done))

    def _finish_close(self) -> None:
        self.save_session()      # while the tabs still exist
        self._closing = True
        if not self.is_maximized():
            width, height = self.get_default_size()
            if width > 0 and height > 0:
                self.settings.window_width, self.settings.window_height = width, height
        self.settings.window_maximized = self.is_maximized()
        self._persist_settings()
        for source in (self._autosave_source, self._notice_source):
            if source:
                GLib.source_remove(source)
        self._autosave_source = self._notice_source = 0
        self._force_close = True
        self.close()

    # ================================================== session + crash recovery
    def save_session(self) -> None:
        """Remember the tab layout. Untitled tabs are only listed if they hold text."""
        if self._restoring or self._closing:
            return
        saved: list[SessionTab] = []
        active = 0
        current = self.current_tab()
        for tab in self.tabs():
            modified = tab.is_modified()
            if not tab.path and not modified:
                continue
            if tab is current:
                active = len(saved)
            line, column = tab.cursor_position()
            saved.append(SessionTab(
                path=tab.path, line=line, column=column,
                snapshot_id=tab.tab_id if modified else None,
            ))
        try:
            Session(tabs=saved, active=active).save()
        except OSError as error:
            log.warning("Could not save session: %s", error)

    def restore_previous_state(self, session: Session) -> None:
        """Rebuild last session's tabs in order, including unsaved edits and untitled tabs."""
        self._restoring = True
        restored_count = 0
        try:
            snapshots = {s.id: s for s in self.recovery.load_all()}
            restored: list[EditorTab] = []
            for item in session.tabs:
                snapshot = snapshots.pop(item.snapshot_id, None) if item.snapshot_id else None
                tab = self.open_path(item.path, interactive=False) if item.path else None
                if tab is None and snapshot is not None:
                    # Untitled tab, or a file that has since disappeared: rebuild from the snapshot.
                    tab = self._make_tab()
                    tab.path = item.path
                    tab.guess_language()
                if tab is None:
                    continue
                if snapshot is not None:
                    self._apply_snapshot(tab, snapshot)
                    restored_count += 1
                tab.goto_line(item.line, item.column)
                restored.append(tab)
            # Snapshots the session doesn't mention (e.g. a crash before it was written).
            restored_count += self._restore_recovered(list(snapshots.values()))
            if self.notebook.get_n_pages() == 0:
                self._make_tab()
            if restored:
                self.show_tab(restored[min(session.active, len(restored) - 1)])
        finally:
            self._restoring = False
        self.save_session()
        self.update_title()
        self.update_status()
        if restored_count:
            plural = "" if restored_count == 1 else "s"
            self.flash(f"Restored unsaved changes in {restored_count} document{plural}.")

    def _apply_snapshot(self, tab: EditorTab, snapshot: Snapshot) -> None:
        tab.tab_id = snapshot.id  # the tab now owns the snapshot file: saving/discarding deletes it
        tab.recovered = True
        tab.encoding, tab.bom, tab.eol = snapshot.encoding, snapshot.bom, snapshot.eol
        tab.set_content(snapshot.text, modified=True)
        if tab.tab_label is not None:
            tab.tab_label.refresh(tab)

    def _restore_recovered(self, snapshots: list[Snapshot]) -> int:
        count = 0
        for snapshot in snapshots:
            tab = self.find_tab(snapshot.path) if snapshot.path else None
            if tab is not None and tab.recovered:
                tab = None  # two snapshots for one file: give the second its own tab
            if tab is None:
                tab = self._make_tab()
                tab.path = snapshot.path
                tab.guess_language()
            self._apply_snapshot(tab, snapshot)
            count += 1
        return count

    def _start_autosave(self) -> None:
        interval = self.settings.autosave_interval
        if interval > 0:
            self._autosave_source = GLib.timeout_add_seconds(interval, self._autosave_tick)

    def _write_snapshot(self, tab: EditorTab) -> bool:
        snapshot = Snapshot(
            id=tab.tab_id, text=tab.get_content(), path=tab.path,
            encoding=tab.encoding, bom=tab.bom, eol=tab.eol, saved_at=time.time(),
        )
        try:
            self.recovery.write(snapshot)
        except (OSError, ValueError) as error:
            log.warning("Could not write recovery snapshot: %s", error)
            return False
        tab.snapshot_stale = False
        return True

    def _snapshot_all_dirty(self) -> bool:
        """Snapshot every modified tab. True only if all of them were written."""
        ok = True
        for tab in self.tabs():
            if tab.is_modified() and not self._write_snapshot(tab):
                ok = False
        return ok

    def _autosave_tick(self) -> bool:
        for tab in self.tabs():
            if tab.is_modified() and tab.snapshot_stale:
                self._write_snapshot(tab)
        return GLib.SOURCE_CONTINUE

    # ======================================================== external changes
    def _on_active_changed(self, *_args: object) -> None:
        if self.is_active():
            self.check_external_changes()

    def check_external_changes(self) -> None:
        """Look for files modified or deleted by other programs (runs when the window is focused).

        Only the visible tab may ask a question; background tabs are checked when you
        switch to them.
        """
        current = self.current_tab()
        for tab in self.tabs():
            self._check_tab(tab, prompt=tab is current)

    def _check_tab(self, tab: EditorTab, *, prompt: bool) -> None:
        if not tab.path or tab.external_prompt_open or self._restoring:
            return
        state = diskwatch.compare(tab.disk_signature, diskwatch.signature(tab.path))
        if state is diskwatch.DiskState.UNCHANGED:
            return
        if state is diskwatch.DiskState.DELETED:
            self._handle_deleted(tab)
        elif not tab.is_modified():
            self._reload_from_disk(tab, announce=True)  # nothing to lose: just follow the file
        elif prompt:
            self._ask_reload(tab)

    def _handle_deleted(self, tab: EditorTab) -> None:
        tab.disk_signature = None
        tab.snapshot_stale = True
        tab.buffer.set_modified(True)  # so closing the tab asks before the text is lost
        self.flash(f"{tab.display_name()} was deleted or moved on disk. Save to recreate it.")

    def _ask_reload(self, tab: EditorTab) -> None:
        tab.external_prompt_open = True

        def answered(choice: str) -> None:
            tab.external_prompt_open = False
            if choice == "reload":
                self._reload_from_disk(tab, announce=False)
            else:
                # Keep my version: remember the new disk state so we stop asking.
                tab.disk_signature = diskwatch.signature(tab.path)

        dialogs.ask_file_changed(self, tab.display_name(), answered)

    def _reload_from_disk(self, tab: EditorTab, *, announce: bool) -> None:
        assert tab.path
        signature = diskwatch.signature(tab.path)
        try:
            loaded = document.load(tab.path)
        except (BinaryFileError, OSError) as error:
            tab.disk_signature = signature  # don't retry on every focus change
            self.flash(f"Could not reload {tab.display_name()}: {error}")
            return
        line, column = tab.cursor_position()
        tab.encoding, tab.bom, tab.eol = loaded.encoding, loaded.bom, loaded.eol
        tab.set_content(loaded.text)
        tab.disk_signature = signature
        self.recovery.remove(tab.tab_id)
        tab.goto_line(line, column)
        if tab.tab_label is not None:
            tab.tab_label.refresh(tab)
        if tab is self.current_tab():
            self.update_title(tab)
            self.update_status(tab)
        if announce:
            self.flash(f"{tab.display_name()} changed on disk and was reloaded.")

    # ================================================================ settings
    def _persist_settings(self) -> None:
        try:
            self.settings.save()
        except OSError as error:
            log.warning("Could not save settings: %s", error)

    def _wrap_mode(self) -> Gtk.WrapMode:
        return Gtk.WrapMode.WORD_CHAR if self.settings.word_wrap else Gtk.WrapMode.NONE

    def _scheme(self) -> GtkSource.StyleScheme | None:
        manager = GtkSource.StyleSchemeManager.get_default()
        dark = self.settings.dark_mode
        return manager.get_scheme("Adwaita-dark" if dark else "Adwaita") or manager.get_scheme(
            "oblivion" if dark else "classic"
        )

    def _apply_pango_font(self, desc: Pango.FontDescription) -> None:
        family = desc.get_family()
        if family:
            self.settings.font_family = family
        size = desc.get_size()
        if size > 0:
            self.settings.font_size = max(6, min(60, int(round(size / Pango.SCALE))))
        weight = desc.get_weight()
        self.settings.font_weight = str(int(weight)) if weight else "normal"
        self._apply_font()
        self.settings.save()
        self.update_status()

    def _choose_font(self) -> None:
        desc = Pango.FontDescription()
        desc.set_family(self.settings.font_family)
        desc.set_size(self.settings.font_size * Pango.SCALE)
        if self.settings.font_weight.isdigit():
            desc.set_weight(Pango.Weight(int(self.settings.font_weight)))

        if hasattr(Gtk, "FontDialog"):
            dialog = Gtk.FontDialog(title="Choose Font")

            def on_done(dlg: Gtk.FontDialog, result: Gio.AsyncResult) -> None:
                try:
                    chosen = dlg.choose_font_finish(result)
                except GLib.Error:
                    return
                if chosen is not None:
                    self._apply_pango_font(chosen)

            dialog.choose_font(self, desc, None, on_done)
        else:
            dialog = Gtk.FontChooserDialog(title="Choose Font", transient_for=self, modal=True)
            dialog.set_font_desc(desc)

            def on_response(dlg: Gtk.FontChooserDialog, response: int) -> None:
                if response == Gtk.ResponseType.OK:
                    chosen = dlg.get_font_desc()
                    if chosen is not None:
                        self._apply_pango_font(chosen)
                dlg.destroy()

            dialog.connect("response", on_response)
            dialog.present()

    def _apply_font(self) -> None:
        family = self.settings.font_family.replace('"', "")
        weight = self.settings.font_weight
        css = (
            f'textview {{ font-family: "{family}"; font-weight: {weight}; '
            f"font-size: {self.settings.font_size}pt; }}\n"
            "headerbar {\n"
            "  min-height: 40px;\n"
            "  padding: 2px 6px;\n"
            "  border-bottom: 1px solid alpha(currentColor, 0.08);\n"
            "}\n"
            "menubar {\n"
            "  padding: 2px 6px;\n"
            "  border-bottom: 1px solid alpha(currentColor, 0.08);\n"
            "}\n"
            ".tab-pill {\n"
            "  padding: 5px 12px;\n"
            "  border-radius: 6px;\n"
            "  opacity: 0.72;\n"
            "}\n"
            ".tab-pill:hover {\n"
            "  background-color: alpha(currentColor, 0.08);\n"
            "  opacity: 0.95;\n"
            "}\n"
            ".tab-pill.active-tab {\n"
            "  background-color: alpha(currentColor, 0.14);\n"
            "  font-weight: 600;\n"
            "  opacity: 1.0;\n"
            "}\n"
        )
        if hasattr(self.css, "load_from_string"):
            self.css.load_from_string(css)
        else:
            self.css.load_from_data(css.encode())

    def _toggle_wrap(self, enabled: bool) -> None:
        self.settings.word_wrap = enabled
        for tab in self.tabs():
            tab.view.set_wrap_mode(self._wrap_mode())
        self._persist_settings()

    def _toggle_dark(self, enabled: bool) -> None:
        self.settings.dark_mode = enabled
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", enabled)
        scheme = self._scheme()
        for tab in self.tabs():
            tab.apply_scheme(scheme)
        self._persist_settings()

    def _toggle_keep_unsaved(self, enabled: bool) -> None:
        self.settings.keep_unsaved_on_quit = enabled
        self._persist_settings()

    def _toggle_status_bar(self, enabled: bool) -> None:
        self.settings.show_status_bar = enabled
        self.status_bar.set_visible(enabled)
        self._persist_settings()

    def _zoom(self, delta: int) -> None:
        size = DEFAULT_FONT_SIZE if delta == 0 else self.settings.font_size + delta
        self.settings.font_size = max(6, min(60, size))
        self._apply_font()
        self.update_status()
        self._persist_settings()

    # =================================================================== edit
    def show_find(self) -> None:
        self.findbar.open()

    def show_goto(self, tab: EditorTab) -> None:
        def go(number: int) -> None:
            tab.goto_line(number - 1)
            tab.view.grab_focus()

        dialogs.goto_line_dialog(
            self, tab.buffer.get_line_count(), tab.cursor_position()[0] + 1, go
        )

    @staticmethod
    def _insert_time_date(tab: EditorTab) -> None:
        tab.buffer.insert_at_cursor(datetime.now().astimezone().strftime("%H:%M %Y-%m-%d"), -1)

    # ============================================================ actions + menu
    def _add_action(self, name: str, callback: Callable[[], object]) -> None:
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", lambda *_: callback())
        self.add_action(action)

    def _add_tab_action(self, name: str, callback: Callable[[EditorTab], object]) -> None:
        def run() -> None:
            tab = self.current_tab()
            if tab is not None:
                callback(tab)

        self._add_action(name, run)

    def _add_toggle(self, name: str, callback: Callable[[bool], None], state: bool) -> None:
        action = Gio.SimpleAction.new_stateful(name, None, GLib.Variant.new_boolean(state))

        def activate(source: Gio.SimpleAction, _parameter: object) -> None:
            enabled = not source.get_state().get_boolean()
            source.set_state(GLib.Variant.new_boolean(enabled))
            callback(enabled)

        action.connect("activate", activate)
        self.add_action(action)

    def _new_window(self) -> None:
        win = NotepadWindow(self.get_application(), Settings.load(), RecoveryStore())
        win.new_tab()
        win.present()

    def _print_tab(self, tab: EditorTab) -> None:
        op = Gtk.PrintOperation()
        compositor = GtkSource.PrintCompositor.new_from_view(tab.view)

        def on_begin_print(operation: Gtk.PrintOperation, context: Gtk.PrintContext) -> None:
            while not compositor.paginate(context):
                pass
            operation.set_n_pages(compositor.get_n_pages())

        def on_draw_page(
            _operation: Gtk.PrintOperation, context: Gtk.PrintContext, page_nr: int
        ) -> None:
            compositor.draw_page(context, page_nr)

        op.connect("begin-print", on_begin_print)
        op.connect("draw-page", on_draw_page)
        op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self)

    def _setup_actions(self) -> None:
        s = self.settings
        self._add_action("new_tab", self.new_tab)
        self._add_action("new_window", self._new_window)
        self._add_action("open", self.open_dialog)
        self._add_tab_action("save", self.save_tab)
        self._add_tab_action("save_as", self.save_tab_as)
        self._add_action("save_all", self.save_all)
        self._add_tab_action("print", self._print_tab)
        self._add_tab_action("close_tab", self.close_tab)
        self._add_action("quit", self.close)

        self._add_tab_action("undo", lambda t: t.buffer.undo())
        self._add_tab_action("redo", lambda t: t.buffer.redo())
        self._add_tab_action("cut", lambda t: t.view.emit("cut-clipboard"))
        self._add_tab_action("copy", lambda t: t.view.emit("copy-clipboard"))
        self._add_tab_action("paste", lambda t: t.view.emit("paste-clipboard"))
        self._add_tab_action(
            "select_all",
            lambda t: t.buffer.select_range(t.buffer.get_start_iter(), t.buffer.get_end_iter()),
        )
        self._add_action("find", self.show_find)
        self._add_action("find_next", lambda: self.findbar.find_next())
        self._add_action("find_prev", lambda: self.findbar.find_prev())
        self._add_action("choose_font", self._choose_font)
        self._add_tab_action("bold", lambda t: t.toggle_format("bold"))
        self._add_tab_action("italic", lambda t: t.toggle_format("italic"))
        self._add_tab_action("underline", lambda t: t.toggle_format("underline"))
        self._add_tab_action("strikethrough", lambda t: t.toggle_format("strikethrough"))
        self._add_tab_action("goto", self.show_goto)
        self._add_tab_action("time_date", self._insert_time_date)

        self._add_toggle("wrap", self._toggle_wrap, s.word_wrap)
        self._add_toggle("status_bar", self._toggle_status_bar, s.show_status_bar)
        self._add_toggle("dark", self._toggle_dark, s.dark_mode)
        self._add_toggle("keep_unsaved", self._toggle_keep_unsaved, s.keep_unsaved_on_quit)
        self._add_action("zoom_in", lambda: self._zoom(+1))
        self._add_action("zoom_out", lambda: self._zoom(-1))
        self._add_action("zoom_reset", lambda: self._zoom(0))
        self._add_action("next_tab", lambda: self._cycle_tab(+1))
        self._add_action("prev_tab", lambda: self._cycle_tab(-1))

    @staticmethod
    def _section(items: list[tuple[str, str]]) -> Gio.Menu:
        menu = Gio.Menu()
        for label, action in items:
            menu.append(label, action)
        return menu

    def _build_menu(self) -> Gio.Menu:
        section = self._section
        menubar = Gio.Menu()

        file_menu = Gio.Menu()
        file_menu.append_section(None, section([
            ("New Tab", "win.new_tab"), ("New Window", "win.new_window"), ("Open...", "win.open")]))
        file_menu.append_section(None, section([
            ("Save", "win.save"), ("Save As...", "win.save_as"), ("Save All", "win.save_all"),
            ("Print...", "win.print")]))
        file_menu.append_section(None, section([
            ("Close Tab", "win.close_tab"), ("Quit", "win.quit")]))
        menubar.append_submenu("File", file_menu)

        edit_menu = Gio.Menu()
        edit_menu.append_section(None, section([("Undo", "win.undo"), ("Redo", "win.redo")]))
        edit_menu.append_section(None, section([
            ("Cut", "win.cut"), ("Copy", "win.copy"), ("Paste", "win.paste"),
            ("Select All", "win.select_all")]))
        edit_menu.append_section(None, section([
            ("Find / Replace...", "win.find"), ("Go To Line...", "win.goto"),
            ("Time/Date", "win.time_date")]))
        menubar.append_submenu("Edit", edit_menu)

        format_menu = Gio.Menu()
        format_menu.append_section(None, section([
            ("Bold", "win.bold"),
            ("Italic", "win.italic"),
            ("Underline", "win.underline"),
            ("Strikethrough", "win.strikethrough"),
        ]))
        format_menu.append_section(None, section([
            ("Font...", "win.choose_font"),
            ("Word Wrap", "win.wrap"),
        ]))
        menubar.append_submenu("Format", format_menu)

        view_menu = Gio.Menu()
        view_menu.append_section(None, section([
            ("Status Bar", "win.status_bar"),
            ("Dark Mode", "win.dark"),
            ("Remember Unsaved Tabs on Quit", "win.keep_unsaved")]))
        view_menu.append_section(None, section([
            ("Zoom In", "win.zoom_in"), ("Zoom Out", "win.zoom_out"),
            ("Reset Zoom", "win.zoom_reset")]))
        view_menu.append_section(None, section([
            ("Next Tab", "win.next_tab"), ("Previous Tab", "win.prev_tab")]))
        menubar.append_submenu("View", view_menu)
        return menubar
