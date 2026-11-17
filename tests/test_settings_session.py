import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pynotepad import paths
from pynotepad.session import Session, SessionTab
from pynotepad.settings import DEFAULT_FONT_SIZE, Settings


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)


class SettingsTests(TempDirCase):
    def test_missing_file_gives_defaults(self):
        self.assertEqual(Settings.load(self.dir / "nope.json"), Settings())

    def test_corrupt_file_gives_defaults(self):
        path = self.dir / "s.json"
        path.write_text("{ this is not json")
        self.assertEqual(Settings.load(path), Settings())

    def test_non_object_json_gives_defaults(self):
        path = self.dir / "s.json"
        path.write_text("[1, 2, 3]")
        self.assertEqual(Settings.load(path), Settings())

    def test_roundtrip(self):
        path = self.dir / "sub" / "s.json"
        original = Settings(font_size=18, word_wrap=True, dark_mode=True, autosave_interval=5)
        original.save(path)
        self.assertEqual(Settings.load(path), original)

    def test_wrong_types_fall_back_per_field(self):
        s = Settings.from_dict({"font_size": "huge", "word_wrap": 1, "dark_mode": True})
        self.assertEqual(s.font_size, DEFAULT_FONT_SIZE)
        self.assertFalse(s.word_wrap)  # 1 is not a bool
        self.assertTrue(s.dark_mode)

    def test_bool_is_not_accepted_as_int(self):
        self.assertEqual(Settings.from_dict({"font_size": True}).font_size, DEFAULT_FONT_SIZE)

    def test_values_are_clamped(self):
        s = Settings.from_dict({"font_size": 9999, "autosave_interval": -5, "window_width": 1})
        self.assertEqual((s.font_size, s.autosave_interval, s.window_width), (60, 0, 300))

    def test_keep_unsaved_on_quit_defaults_on_and_validates(self):
        self.assertTrue(Settings().keep_unsaved_on_quit)
        self.assertFalse(Settings.from_dict({"keep_unsaved_on_quit": False}).keep_unsaved_on_quit)
        self.assertTrue(Settings.from_dict({"keep_unsaved_on_quit": "no"}).keep_unsaved_on_quit)

    def test_unknown_keys_are_ignored(self):
        self.assertEqual(Settings.from_dict({"future_option": 1}), Settings())


class SessionTests(TempDirCase):
    def test_roundtrip(self):
        path = self.dir / "session.json"
        original = Session(tabs=[SessionTab("/a.txt", 3, 4), SessionTab("/b.txt")], active=1)
        original.save(path)
        self.assertEqual(Session.load(path), original)

    def test_invalid_entries_are_dropped(self):
        data = {"tabs": [{"path": "/ok"}, {"path": ""}, {"path": 5}, "junk", {"line": 1}], "active": 99}
        session = Session.from_dict(data)
        self.assertEqual(session.tabs, [SessionTab("/ok")])
        self.assertEqual(session.active, 0)

    def test_negative_positions_reset(self):
        session = Session.from_dict({"tabs": [{"path": "/x", "line": -3, "column": "a"}]})
        self.assertEqual((session.tabs[0].line, session.tabs[0].column), (0, 0))

    def test_missing_file_is_empty_session(self):
        self.assertEqual(Session.load(self.dir / "none.json"), Session())

    def test_untitled_tab_with_snapshot_roundtrips(self):
        path = self.dir / "session.json"
        original = Session(tabs=[
            SessionTab(path=None, snapshot_id="abc123"),
            SessionTab("/a.txt", 1, 2, snapshot_id="def456"),
            SessionTab("/b.txt"),
        ], active=2)
        original.save(path)
        self.assertEqual(Session.load(path), original)

    def test_entry_with_nothing_to_restore_is_dropped(self):
        session = Session.from_dict({"tabs": [{"line": 4}, {"snapshot_id": 7}]})
        self.assertEqual(session.tabs, [])

    def test_unsafe_snapshot_ids_are_rejected(self):
        session = Session.from_dict({"tabs": [
            {"path": "/a", "snapshot_id": "../../etc/passwd"},
            {"snapshot_id": "a/b"},
            {"snapshot_id": ""},
        ]})
        self.assertEqual(session.tabs, [SessionTab("/a")])

    def test_old_format_without_snapshot_ids_still_loads(self):
        session = Session.from_dict({"version": 1, "active": 1,
                                     "tabs": [{"path": "/a", "line": 1, "column": 0}, {"path": "/b"}]})
        self.assertEqual([t.path for t in session.tabs], ["/a", "/b"])
        self.assertEqual(session.active, 1)

    def test_file_is_valid_json(self):
        path = self.dir / "session.json"
        Session(tabs=[SessionTab("/é.txt")]).save(path)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["tabs"][0]["path"], "/é.txt")


class PathsTests(unittest.TestCase):
    def test_xdg_variables_are_honoured(self):
        env = {"XDG_CONFIG_HOME": "/tmp/cfg", "XDG_DATA_HOME": "/tmp/data"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(paths.settings_file(), Path("/tmp/cfg/pynotepad/settings.json"))
            self.assertEqual(paths.session_file(), Path("/tmp/cfg/pynotepad/session.json"))
            self.assertEqual(paths.recovery_dir(), Path("/tmp/data/pynotepad/recovery"))

    def test_relative_xdg_values_are_ignored(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "relative/dir"}):
            self.assertEqual(paths.config_dir(), Path.home() / ".config" / "pynotepad")


if __name__ == "__main__":
    unittest.main()
