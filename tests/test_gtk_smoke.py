"""Headless smoke tests for the GTK layer (window, tabs, find bar, close/restore flows).

Run them under a virtual display:

    xvfb-run -a env GTK_A11Y=none GSETTINGS_BACKEND=memory \
        PYTHONPATH=src python3 -m unittest tests.test_gtk_smoke -v

Without GTK 4 / GtkSourceView 5 / a display the tests are skipped, unless the
environment variable REQUIRE_GTK=1 is set (CI does this), in which case a missing
GTK is a failure, so the suite can never pass by silently skipping everything.

Every test gets its own temporary XDG config/data directories, so nothing here
touches the real ~/.config/pynotepad.
"""
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


def _gtk_problem():
    """Return why GTK tests can't run here, or None if they can."""
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("GtkSource", "5")
        from gi.repository import Gtk
    except (ImportError, ValueError) as error:
        return f"GTK 4 / GtkSourceView 5 not available: {error}"
    if not Gtk.init_check():
        return "no display available (run under xvfb-run)"
    return None


PROBLEM = _gtk_problem()
if PROBLEM and os.environ.get("REQUIRE_GTK"):
    raise RuntimeError(f"REQUIRE_GTK is set but GTK tests cannot run: {PROBLEM}")

if PROBLEM is None:
    from gi.repository import Gio, GLib, Gtk

    from pynotepad import dialogs
    from pynotepad.recovery import RecoveryStore
    from pynotepad.session import Session
    from pynotepad.settings import DEFAULT_FONT_SIZE, Settings
    from pynotepad.window import NotepadWindow


def pump():
    """Run pending main-loop work (idle callbacks, signal emissions)."""
    context = GLib.MainContext.default()
    while context.pending():
        context.iteration(False)


def wait_for(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        pump()
        if condition():
            return True
        time.sleep(0.01)
    return bool(condition())


def menu_action_names(model):
    names = []
    for index in range(model.get_n_items()):
        action = model.get_item_attribute_value(index, "action", None)
        if action is not None:
            names.append(action.get_string())
        for link in ("submenu", "section"):
            child = model.get_item_link(index, link)
            if child is not None:
                names.extend(menu_action_names(child))
    return names


def bump_mtime(path: Path, data: bytes):
    """Rewrite a file and make sure its mtime differs, whatever the clock granularity."""
    path.write_bytes(data)
    info = os.stat(path)
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))


@unittest.skipIf(PROBLEM, PROBLEM or "")
class GtkSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Gtk.Application(
            application_id="org.pynotepad.Tests", flags=Gio.ApplicationFlags.NON_UNIQUE
        )
        cls.app.register(None)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.files = root / "files"
        self.files.mkdir()
        env = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(root / "config"),
            "XDG_DATA_HOME": str(root / "data"),
        })
        env.start()
        self.addCleanup(env.stop)
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            window._closing = True  # no session writes while tearing down
            for source in (window._notice_source, window._autosave_source):
                if source:
                    GLib.source_remove(source)
            window.destroy()
        pump()
        self._tmp.cleanup()

    # ----------------------------------------------------------------- helpers
    def write(self, name: str, data: bytes) -> Path:
        path = self.files / name
        path.write_bytes(data)
        return path

    def make_window(self, restore=True, **overrides):
        settings = Settings(autosave_interval=0, **overrides)  # no background timers
        window = NotepadWindow(self.app, settings, RecoveryStore())
        self.windows.append(window)
        if restore:
            window.restore_previous_state(Session.load())
        return window

    # ------------------------------------------------------------------- basics
    def test_window_starts_with_one_empty_untitled_tab(self):
        w = self.make_window()
        self.assertEqual(w.notebook.get_n_pages(), 1)
        self.assertIsNone(w.current_tab().path)
        self.assertEqual(w.get_title(), "Untitled - PyNotepad")

    def test_every_menu_item_and_shortcut_has_an_action(self):
        from pynotepad.app import ACCELERATORS

        w = self.make_window()
        names = menu_action_names(w._build_menu())
        self.assertGreater(len(names), 20)
        for name in names + list(ACCELERATORS):
            self.assertTrue(name.startswith("win."), name)
            self.assertIsNotNone(w.lookup_action(name[len("win."):]), name)

    def test_open_crlf_file_shows_correct_status_and_reuses_empty_tab(self):
        w = self.make_window()
        tab = w.open_path(str(self.write("win.txt", b"one\r\ntwo\r\n")))
        self.assertEqual(w.notebook.get_n_pages(), 1)  # the empty startup tab was reused
        self.assertEqual((tab.get_content(), tab.eol), ("one\ntwo\n", "\r\n"))
        self.assertEqual(w.get_title(), "win.txt - PyNotepad")
        self.assertIn("CRLF", w.status.get_text())
        self.assertIn("UTF-8", w.status.get_text())

    def test_opening_the_same_file_twice_reuses_the_tab(self):
        w = self.make_window()
        path = str(self.write("a.txt", b"a"))
        first = w.open_path(path)
        w.new_tab()
        again = w.open_path(path)
        self.assertIs(first, again)
        self.assertIs(w.current_tab(), first)
        self.assertEqual(w.notebook.get_n_pages(), 2)

    def test_opening_a_missing_path_makes_an_empty_tab_that_saves_to_it(self):
        w = self.make_window()
        target = self.files / "brand-new.txt"
        tab = w.open_path(str(target))
        self.assertFalse(tab.is_modified())
        tab.buffer.insert_at_cursor("hello", -1)
        w.save_tab(tab)
        self.assertEqual(target.read_bytes(), b"hello")

    def test_binary_file_is_refused_with_an_error(self):
        w = self.make_window()
        path = self.write("blob.bin", bytes(range(256)))
        with mock.patch.object(dialogs, "show_error") as show_error:
            self.assertIsNone(w.open_path(str(path)))
        show_error.assert_called_once()

    def test_edit_save_roundtrip_preserves_crlf(self):
        w = self.make_window()
        path = self.write("doc.txt", b"one\r\n")
        tab = w.open_path(str(path))
        tab.buffer.insert_at_cursor("zero\n", -1)
        self.assertTrue(tab.is_modified())
        self.assertTrue(w.get_title().startswith("*"))
        w.save_tab(tab)
        self.assertFalse(tab.is_modified())
        self.assertEqual(path.read_bytes(), b"zero\r\none\r\n")

    # --------------------------------------------------------------------- tabs
    def test_closing_the_last_tab_leaves_a_fresh_empty_one(self):
        w = self.make_window()
        w.close_tab(w.current_tab())
        self.assertEqual(w.notebook.get_n_pages(), 1)
        self.assertTrue(w.current_tab().is_pristine())

    def test_closing_a_modified_tab_asks_and_respects_the_answer(self):
        w = self.make_window()
        tab = w.current_tab()
        tab.buffer.insert_at_cursor("x", -1)

        def cancel(parent, name, callback):
            callback("cancel")

        with mock.patch.object(dialogs, "ask_save_changes", cancel):
            w.close_tab(tab)
        self.assertIn(tab, w.tabs())  # cancelled: still there

        def discard(parent, name, callback):
            callback("discard")

        w.new_tab()
        with mock.patch.object(dialogs, "ask_save_changes", discard):
            w.close_tab(tab)
        self.assertNotIn(tab, w.tabs())

    def test_untitled_tabs_get_distinct_names(self):
        w = self.make_window()
        w.new_tab()
        w.new_tab()
        self.assertEqual([t.display_name() for t in w.tabs()], ["Untitled", "Untitled 2", "Untitled 3"])

    # ---------------------------------------------------------- find and replace
    def test_find_selects_matches_and_counts_them(self):
        w = self.make_window()
        tab = w.current_tab()
        tab.set_content("foo Foo bar foo")
        bar = w.findbar
        bar.search_entry.set_text("foo")
        self.assertTrue(bar.find(True))
        self.assertEqual(tab.selected_text().lower(), "foo")
        self.assertTrue(wait_for(lambda: "3 match" in bar.info.get_text()), bar.info.get_text())

    def test_find_wraps_around_and_reports_not_found(self):
        w = self.make_window()
        tab = w.current_tab()
        tab.set_content("a b a")
        bar = w.findbar
        bar.search_entry.set_text("a")
        self.assertTrue(bar.find(True))
        first = tab.cursor_position()
        self.assertTrue(bar.find(True))
        self.assertTrue(bar.find(True))  # wrapped back to the first match
        self.assertEqual(tab.cursor_position(), first)
        bar.search_entry.set_text("zzz")
        self.assertFalse(bar.find(True))
        self.assertEqual(bar.info.get_text(), "Not found")

    def test_replace_all_is_one_undo_step_and_honours_match_case(self):
        w = self.make_window()
        tab = w.current_tab()
        tab.set_content("foo Foo bar foo")
        bar = w.findbar
        bar.search_entry.set_text("foo")
        bar.replace_entry.set_text("x")
        self.assertEqual(bar.replace_all(), 3)
        self.assertEqual(tab.get_content(), "x x bar x")
        tab.buffer.undo()
        self.assertEqual(tab.get_content(), "foo Foo bar foo")  # a single undo restores everything

        bar.case_check.set_active(True)
        self.assertEqual(bar.replace_all(), 2)
        self.assertEqual(tab.get_content(), "x Foo bar x")

    def test_replace_one_replaces_the_selection_then_moves_on(self):
        w = self.make_window()
        tab = w.current_tab()
        tab.set_content("cat cat")
        bar = w.findbar
        bar.search_entry.set_text("cat")
        bar.replace_entry.set_text("dog")
        bar.find(True)
        bar.replace_one()
        self.assertEqual(tab.get_content(), "dog cat")
        self.assertEqual(tab.selected_text(), "cat")  # moved on to the next match

    # ---------------------------------------------------------- actions/settings
    def test_actions_update_settings_and_persist_them(self):
        w = self.make_window()
        w.lookup_action("wrap").activate(None)
        w.lookup_action("zoom_in").activate(None)
        w.lookup_action("dark").activate(None)
        w.lookup_action("status_bar").activate(None)
        saved = Settings.load()
        self.assertEqual(
            (saved.word_wrap, saved.font_size, saved.dark_mode, saved.show_status_bar),
            (True, DEFAULT_FONT_SIZE + 1, True, False),
        )
        self.assertEqual(w.current_tab().view.get_wrap_mode(), Gtk.WrapMode.WORD_CHAR)
        self.assertFalse(w.status_bar.get_visible())
        w.new_tab()  # new tabs inherit the wrap setting
        self.assertEqual(w.current_tab().view.get_wrap_mode(), Gtk.WrapMode.WORD_CHAR)
        w.lookup_action("zoom_reset").activate(None)
        self.assertEqual(Settings.load().font_size, DEFAULT_FONT_SIZE)

    def test_time_date_and_select_all_and_goto(self):
        w = self.make_window()
        tab = w.current_tab()
        w.lookup_action("time_date").activate(None)
        self.assertRegex(tab.get_content(), r"^\d\d:\d\d \d{4}-\d\d-\d\d$")
        tab.set_content("l1\nl2\nl3")
        tab.goto_line(2, 1)
        self.assertEqual(tab.cursor_position(), (2, 1))
        w.lookup_action("select_all").activate(None)
        self.assertEqual(tab.selected_text(), "l1\nl2\nl3")

    def test_status_bar_tracks_the_cursor(self):
        w = self.make_window()
        tab = w.current_tab()
        tab.set_content("abc\ndef")
        tab.goto_line(1, 2)
        pump()
        self.assertIn("Ln 2, Col 3", w.status.get_text())
        self.assertIn("7 chars", w.status.get_text())

    # ---------------------------------------------------------- session restore
    def test_session_restores_tabs_active_tab_and_cursor(self):
        a = self.write("a.txt", b"alpha\nbeta\n")
        b = self.write("b.txt", b"gamma")
        w1 = self.make_window()
        ta = w1.open_path(str(a))
        ta.goto_line(1, 2)
        w1.open_path(str(b))
        w1.save_session()

        w2 = self.make_window(restore=False)
        w2.restore_previous_state(Session.load())
        self.assertEqual([t.path for t in w2.tabs()], [str(a), str(b)])
        self.assertEqual(w2.current_tab().path, str(b))
        self.assertEqual(w2.tabs()[0].cursor_position(), (1, 2))

    def test_files_missing_since_last_session_are_skipped(self):
        a = self.write("a.txt", b"a")
        gone = self.write("gone.txt", b"g")
        w1 = self.make_window()
        w1.open_path(str(a))
        w1.open_path(str(gone))
        w1.save_session()
        gone.unlink()
        w2 = self.make_window(restore=False)
        w2.restore_previous_state(Session.load())
        self.assertEqual([t.path for t in w2.tabs()], [str(a)])

    # ---------------------------------------------------------- crash recovery
    def test_crash_recovery_restores_unsaved_edits(self):
        path = self.write("doc.txt", b"saved")
        w1 = self.make_window()
        titled = w1.open_path(str(path))
        titled.buffer.insert_at_cursor("EDIT ", -1)
        scratch = w1.new_tab()
        scratch.buffer.insert_at_cursor("scratch notes", -1)
        w1._autosave_tick()  # the periodic snapshot; then the "crash": no clean shutdown

        w2 = self.make_window(restore=False)
        w2.restore_previous_state(Session.load())
        by_path = {t.path: t for t in w2.tabs()}
        self.assertEqual(by_path[str(path)].get_content(), "EDIT saved")
        self.assertTrue(by_path[str(path)].is_modified())
        self.assertEqual(by_path[None].get_content(), "scratch notes")
        self.assertTrue(by_path[None].is_modified())
        self.assertIn("Restored", w2.notice.get_text())
        self.assertEqual(path.read_bytes(), b"saved")  # the file itself is untouched

    def test_saving_a_recovered_tab_removes_its_snapshot(self):
        path = self.write("doc.txt", b"saved")
        w1 = self.make_window()
        w1.open_path(str(path)).buffer.insert_at_cursor("X", -1)
        w1._autosave_tick()
        w2 = self.make_window(restore=False)
        w2.restore_previous_state(Session.load())
        self.assertEqual(len(RecoveryStore().load_all()), 1)
        w2.save_tab(w2.current_tab())
        self.assertEqual(RecoveryStore().load_all(), [])
        self.assertEqual(path.read_bytes(), b"Xsaved")

    # ------------------------------------------------- unsaved tabs across a quit
    def test_quit_keeps_unsaved_tabs_without_prompting_and_restores_them_in_order(self):
        on_disk = self.write("on_disk.txt", b"from disk")
        w1 = self.make_window()
        w1.current_tab().buffer.insert_at_cursor("first", -1)
        w1.open_path(str(on_disk))
        w1.new_tab().buffer.insert_at_cursor("second", -1)

        with mock.patch.object(dialogs, "ask_save_changes", side_effect=AssertionError("prompted")):
            self.assertTrue(w1._on_close_request())  # "not yet": the real work is deferred
            self.assertTrue(wait_for(lambda: w1._force_close))

        w2 = self.make_window(restore=False)
        w2.restore_previous_state(Session.load())
        self.assertEqual(
            [(t.path, t.get_content(), t.is_modified()) for t in w2.tabs()],
            [(None, "first", True), (str(on_disk), "from disk", False), (None, "second", True)],
        )
        self.assertEqual(w2.notebook.get_current_page(), 2)

    def test_quit_with_nothing_unsaved_closes_without_snapshots(self):
        w = self.make_window()
        self.assertTrue(w._on_close_request())
        self.assertTrue(wait_for(lambda: w._force_close))
        self.assertEqual(RecoveryStore().load_all(), [])
        self.assertFalse(w._on_close_request())  # once released, GTK may really close it

    def test_quit_prompts_when_keeping_unsaved_tabs_is_turned_off(self):
        w = self.make_window(keep_unsaved_on_quit=False)
        w.current_tab().buffer.insert_at_cursor("x", -1)
        asked = []

        def discard(parent, name, callback):
            asked.append(name)
            callback("discard")

        with mock.patch.object(dialogs, "ask_save_changes", discard):
            w._on_close_request()
            self.assertTrue(wait_for(lambda: w._force_close))
        self.assertEqual(asked, ["Untitled"])
        self.assertEqual(RecoveryStore().load_all(), [])

    def test_quit_falls_back_to_prompting_if_snapshots_cannot_be_written(self):
        w = self.make_window()
        w.current_tab().buffer.insert_at_cursor("precious", -1)
        asked = []

        def decline(parent, name, callback):
            asked.append(name)
            callback("cancel")

        with mock.patch.object(w.recovery, "write", side_effect=OSError("disk full")), \
                mock.patch.object(dialogs, "ask_save_changes", decline):
            w._on_close_request()
            self.assertTrue(wait_for(lambda: bool(asked)))
        self.assertFalse(w._force_close)  # the user cancelled: nothing was thrown away

    # --------------------------------------------------- external file changes
    def test_unmodified_tab_follows_the_file_when_it_changes_on_disk(self):
        w = self.make_window()
        path = self.write("n.txt", b"v1")
        tab = w.open_path(str(path))
        bump_mtime(path, b"version two")
        w.check_external_changes()
        self.assertEqual(tab.get_content(), "version two")
        self.assertFalse(tab.is_modified())
        self.assertIn("reloaded", w.notice.get_text())

    def test_reload_keeps_the_cursor_line(self):
        w = self.make_window()
        path = self.write("n.txt", b"a\nb\nc\n")
        tab = w.open_path(str(path))
        tab.goto_line(2, 0)
        bump_mtime(path, b"a\nb\nc\nd\n")
        w.check_external_changes()
        self.assertEqual(tab.cursor_position(), (2, 0))

    def test_modified_tab_asks_and_keep_stops_further_questions(self):
        w = self.make_window()
        path = self.write("n.txt", b"v1")
        tab = w.open_path(str(path))
        tab.buffer.insert_at_cursor("mine ", -1)
        bump_mtime(path, b"theirs")
        asked = []

        def keep(parent, name, callback):
            asked.append(name)
            callback("keep")

        with mock.patch.object(dialogs, "ask_file_changed", keep):
            w.check_external_changes()
            w.check_external_changes()  # same disk state: must not ask again
        self.assertEqual(asked, ["n.txt"])
        self.assertEqual(tab.get_content(), "mine v1")
        self.assertTrue(tab.is_modified())

    def test_modified_tab_reload_discards_my_edits(self):
        w = self.make_window()
        path = self.write("n.txt", b"v1")
        tab = w.open_path(str(path))
        tab.buffer.insert_at_cursor("mine ", -1)
        bump_mtime(path, b"theirs")

        def reload(parent, name, callback):
            callback("reload")

        with mock.patch.object(dialogs, "ask_file_changed", reload):
            w.check_external_changes()
        self.assertEqual(tab.get_content(), "theirs")
        self.assertFalse(tab.is_modified())

    def test_only_the_visible_tab_may_ask_a_question(self):
        w = self.make_window()
        path = self.write("n.txt", b"v1")
        tab = w.open_path(str(path))
        tab.buffer.insert_at_cursor("mine ", -1)
        w.new_tab()  # `tab` is now in the background
        bump_mtime(path, b"theirs")
        with mock.patch.object(dialogs, "ask_file_changed", side_effect=AssertionError("asked")):
            w.check_external_changes()
        asked = []

        def keep(parent, name, callback):
            asked.append(name)
            callback("keep")

        with mock.patch.object(dialogs, "ask_file_changed", keep):
            w.show_tab(tab)
            pump()
        self.assertEqual(asked, ["n.txt"])  # asked when the tab came to the front

    def test_our_own_save_is_not_an_external_change(self):
        w = self.make_window()
        path = self.write("n.txt", b"v1")
        tab = w.open_path(str(path))
        tab.buffer.insert_at_cursor("mine ", -1)
        w.save_tab(tab)
        with mock.patch.object(dialogs, "ask_file_changed", side_effect=AssertionError("asked")):
            w.check_external_changes()
        self.assertEqual(tab.get_content(), "mine v1")

    def test_deleted_file_marks_the_tab_modified_and_keeps_the_text(self):
        w = self.make_window()
        path = self.write("n.txt", b"v1")
        tab = w.open_path(str(path))
        path.unlink()
        w.check_external_changes()
        self.assertTrue(tab.is_modified())
        self.assertEqual(tab.get_content(), "v1")
        self.assertRegex(w.notice.get_text(), re.compile("deleted or moved"))
        w.save_tab(tab)  # saving recreates it
        self.assertEqual(path.read_bytes(), b"v1")


if __name__ == "__main__":
    unittest.main()
