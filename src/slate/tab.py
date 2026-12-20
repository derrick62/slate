# ruff: noqa: E402
"""One editor tab: a GtkSourceView plus the file state that belongs to it."""
from __future__ import annotations

import uuid
from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GtkSource", "5")
from gi.repository import Gdk, GLib, Gtk, GtkSource, Pango

from .diskwatch import FileSignature


class EditorTab(Gtk.ScrolledWindow):
    """A scrolled text view with its own buffer, undo history and file metadata."""

    def __init__(self, search_settings: GtkSource.SearchSettings) -> None:
        super().__init__(hexpand=True, vexpand=True)
        # File state. Text inside the buffer always uses "\n"; `eol` is applied on save.
        self.tab_id = uuid.uuid4().hex   # also the name of this tab's recovery snapshot
        self.path: str | None = None
        self.encoding = "utf-8"
        self.bom = False
        self.eol = "\n"
        self.untitled_number = 1
        self.recovered = False           # content came from a crash-recovery snapshot
        self.snapshot_stale = False      # edited since the last recovery snapshot
        self.disk_signature: FileSignature | None = None  # what the file looked like when we last read/wrote it
        self.external_prompt_open = False  # a "file changed on disk" question is on screen
        self.tab_label: TabLabel | None = None

        self.buffer = GtkSource.Buffer()
        self.view = GtkSource.View(
            buffer=self.buffer,
            monospace=False,
            show_line_numbers=False,
            highlight_current_line=False,
            auto_indent=False,
            tab_width=4,
            top_margin=14,
            bottom_margin=14,
            left_margin=18,
            right_margin=18,
        )
        self.set_child(self.view)

        # Highlights every match of the shared search text inside this buffer.
        self.search_context = GtkSource.SearchContext.new(self.buffer, search_settings)
        self.search_context.set_highlight(True)

        self.buffer.create_tag("bold", weight=Pango.Weight.BOLD)
        self.buffer.create_tag("italic", style=Pango.Style.ITALIC)
        self.buffer.create_tag("underline", underline=Pango.Underline.SINGLE)
        self.buffer.create_tag("strikethrough", strikethrough=True)

        self.buffer.connect("changed", self._on_changed)

    def toggle_format(self, tag_name: str) -> None:
        bounds = self.buffer.get_selection_bounds()
        if not bounds:
            return
        start, end = bounds
        tag = self.buffer.get_tag_table().lookup(tag_name)
        if tag is None:
            return
        if start.has_tag(tag):
            self.buffer.remove_tag(tag, start, end)
        else:
            self.buffer.apply_tag(tag, start, end)

    def export_format_spans(self) -> list[tuple[str, int, int]]:
        """Return [(tag_name, start_offset, end_offset), ...] for inline formatting."""
        spans: list[tuple[str, int, int]] = []
        table = self.buffer.get_tag_table()
        for name in ("bold", "italic", "underline", "strikethrough"):
            tag = table.lookup(name)
            if tag is None:
                continue
            it = self.buffer.get_start_iter()
            while not it.is_end():
                if it.starts_tag(tag):
                    start_off = it.get_offset()
                    end_it = it.copy()
                    if end_it.forward_to_tag_toggle(tag):
                        spans.append((name, start_off, end_it.get_offset()))
                        it = end_it
                        continue
                if not it.forward_to_tag_toggle(tag):
                    break
        return spans

    def apply_format_spans(self, spans: list[tuple[str, int, int]]) -> None:
        """Apply previously exported inline formatting spans to the buffer."""
        table = self.buffer.get_tag_table()
        for name, start_off, end_off in spans:
            tag = table.lookup(name)
            if tag is None:
                continue
            start = self.buffer.get_iter_at_offset(start_off)
            end = self.buffer.get_iter_at_offset(end_off)
            self.buffer.apply_tag(tag, start, end)

    # ------------------------------------------------------------------ state
    def display_name(self) -> str:
        if self.path:
            return GLib.path_get_basename(self.path)
        return "Untitled" if self.untitled_number == 1 else f"Untitled {self.untitled_number}"

    def is_modified(self) -> bool:
        return self.buffer.get_modified()

    def is_pristine(self) -> bool:
        """An empty, never-saved, unmodified tab that can be reused for an opened file."""
        return self.path is None and not self.is_modified() and self.buffer.get_char_count() == 0

    def _on_changed(self, _buffer: GtkSource.Buffer) -> None:
        self.snapshot_stale = True

    # ---------------------------------------------------------------- content
    def get_content(self) -> str:
        return self.buffer.get_text(
            self.buffer.get_start_iter(), self.buffer.get_end_iter(), False
        )

    def set_content(self, text: str, modified: bool = False) -> None:
        # Loading a file must not be undoable (Ctrl+Z would empty the document).
        self.buffer.begin_irreversible_action()
        self.buffer.set_text(text, -1)
        self.buffer.end_irreversible_action()
        self.buffer.place_cursor(self.buffer.get_start_iter())
        self.buffer.set_modified(modified)
        self.snapshot_stale = modified

    def guess_language(self) -> None:
        """Pick syntax highlighting from the file name (plain text if unknown)."""
        language = None
        if self.path:
            language = GtkSource.LanguageManager.get_default().guess_language(self.path, None)
        self.buffer.set_language(language)

    def apply_scheme(self, scheme: GtkSource.StyleScheme | None) -> None:
        if scheme is not None:
            self.buffer.set_style_scheme(scheme)

    # -------------------------------------------------------------- selection
    def selection(self) -> tuple[Gtk.TextIter, Gtk.TextIter]:
        """(start, end) of the selection, or two equal iters at the cursor."""
        a = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        b = self.buffer.get_iter_at_mark(self.buffer.get_selection_bound())
        return (a, b) if a.compare(b) <= 0 else (b, a)

    def selected_text(self) -> str:
        start, end = self.selection()
        return "" if start.equal(end) else start.get_text(end)

    def select(self, start: Gtk.TextIter, end: Gtk.TextIter) -> None:
        self.buffer.select_range(start, end)
        self.view.scroll_to_mark(self.buffer.get_insert(), 0.15, False, 0.0, 0.0)

    # ----------------------------------------------------------------- cursor
    def cursor_position(self) -> tuple[int, int]:
        """Zero-based (line, column) of the cursor."""
        it = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        return it.get_line(), it.get_line_offset()

    def goto_line(self, line: int, column: int = 0) -> None:
        """Move the cursor to a zero-based line/column and scroll it into view."""
        line = max(0, min(line, self.buffer.get_line_count() - 1))
        result = self.buffer.get_iter_at_line(line)
        it = result[1] if isinstance(result, tuple) else result  # GTK4 returns (ok, iter)
        if column > 0:
            line_end = it.copy()
            if not line_end.ends_line():
                line_end.forward_to_line_end()
            it.set_line_offset(min(column, line_end.get_line_offset()))
        self.buffer.place_cursor(it)
        GLib.idle_add(self._scroll_to_cursor)  # wait until the layout exists

    def _scroll_to_cursor(self) -> bool:
        self.view.scroll_to_mark(self.buffer.get_insert(), 0.1, True, 0.5, 0.5)
        return GLib.SOURCE_REMOVE


class TabLabel(Gtk.Box):
    """The headerbar tab pill: a clearly visible title, modified dot, and close button."""

    def __init__(
        self,
        tab: EditorTab,
        on_close: Callable[[EditorTab], None],
        on_select: Callable[[EditorTab], None] | None = None,
        on_reorder: Callable[[EditorTab, EditorTab], None] | None = None,
    ) -> None:
        super().__init__(spacing=6)
        self.add_css_class("tab-pill")
        self._tab = tab
        self._on_reorder = on_reorder
        self._label = Gtk.Label(
            ellipsize=Pango.EllipsizeMode.END,
            width_chars=12,
            max_width_chars=32,
            xalign=0.0,
            hexpand=True,
        )
        close = Gtk.Button.new_from_icon_name("window-close-symbolic")
        close.set_has_frame(False)
        close.set_focus_on_click(False)
        close.set_tooltip_text("Close tab (Ctrl+W)")
        close.connect("clicked", lambda *_: on_close(tab))

        if on_select is not None:
            click = Gtk.GestureClick.new()
            click.set_button(1)
            click.connect("pressed", lambda *_: on_select(tab))
            self._label.add_controller(click)

        middle_click = Gtk.GestureClick.new()
        middle_click.set_button(2)
        middle_click.connect("pressed", lambda *_: on_close(tab))
        self.add_controller(middle_click)

        if on_reorder is not None:
            drag = Gtk.DragSource.new()
            drag.set_actions(Gdk.DragAction.MOVE)
            drag.connect("prepare", self._on_drag_prepare)
            self.add_controller(drag)

            drop = Gtk.DropTarget.new(TabLabel, Gdk.DragAction.MOVE)
            drop.connect("drop", self._on_drop)
            self.add_controller(drop)

        self.append(self._label)
        self.append(close)
        self.refresh(tab)

    def _on_drag_prepare(self, _source: Gtk.DragSource, _x: float, _y: float) -> Gdk.ContentProvider:
        return Gdk.ContentProvider.new_for_value(self)

    def _on_drop(self, _drop: Gtk.DropTarget, value: object, _x: float, _y: float) -> bool:
        if isinstance(value, TabLabel) and value is not self and self._on_reorder is not None:
            self._on_reorder(value._tab, self._tab)
            return True
        return False

    def set_active(self, active: bool) -> None:
        if active:
            self.add_css_class("active-tab")
        else:
            self.remove_css_class("active-tab")

    def refresh(self, tab: EditorTab) -> None:
        dot = "\u2022 " if tab.is_modified() else ""
        self._label.set_text(f"{dot}{tab.display_name()}")
        self.set_tooltip_text(tab.path or tab.display_name())
