import tempfile
import unittest
from pathlib import Path

from pynotepad.recovery import RecoveryStore, Snapshot


class RecoveryStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "recovery"
        self.store = RecoveryStore(self.dir)

    def test_empty_when_directory_missing(self):
        self.assertEqual(self.store.load_all(), [])

    def test_write_and_load(self):
        snap = Snapshot(id="abc", text="unsaved\ntext", path="/home/u/a.txt",
                        encoding="cp1252", bom=False, eol="\r\n", saved_at=5.0)
        self.store.write(snap)
        self.assertEqual(self.store.load_all(), [snap])

    def test_overwrite_keeps_single_file(self):
        self.store.write(Snapshot(id="abc", text="one"))
        self.store.write(Snapshot(id="abc", text="two"))
        loaded = self.store.load_all()
        self.assertEqual([s.text for s in loaded], ["two"])

    def test_remove(self):
        self.store.write(Snapshot(id="abc", text="x"))
        self.store.remove("abc")
        self.store.remove("abc")  # removing twice is fine
        self.assertEqual(self.store.load_all(), [])

    def test_oldest_first(self):
        self.store.write(Snapshot(id="new", text="n", saved_at=20.0))
        self.store.write(Snapshot(id="old", text="o", saved_at=10.0))
        self.assertEqual([s.id for s in self.store.load_all()], ["old", "new"])

    def test_corrupt_and_invalid_files_are_skipped(self):
        self.store.write(Snapshot(id="good", text="ok"))
        (self.dir / "bad.json").write_text("{nope")
        (self.dir / "notext.json").write_text('{"path": "/x"}')
        self.assertEqual([s.id for s in self.store.load_all()], ["good"])

    def test_id_comes_from_file_name_and_fields_are_validated(self):
        (self.dir).mkdir(parents=True)
        (self.dir / "real.json").write_text(
            '{"id": "../../evil", "text": "t", "eol": "xx", "bom": "yes", "path": 3}'
        )
        snap = self.store.load_all()[0]
        self.assertEqual((snap.id, snap.eol, snap.bom, snap.path), ("real", "\n", False, None))

    def test_unsafe_ids_cannot_escape_the_directory(self):
        outside = self.dir.parent / "outside.json"
        outside.write_text("{}")
        self.store.remove("../outside")  # silently ignored
        self.assertTrue(outside.exists())
        with self.assertRaises(ValueError):
            self.store.write(Snapshot(id="../outside", text="x"))

    def test_files_with_odd_names_are_ignored(self):
        self.dir.mkdir(parents=True)
        (self.dir / "bad name.json").write_text('{"text": "t"}')
        self.assertEqual(self.store.load_all(), [])

    def test_clear(self):
        self.store.write(Snapshot(id="a", text="1"))
        self.store.write(Snapshot(id="b", text="2"))
        self.store.clear()
        self.assertEqual(self.store.load_all(), [])


if __name__ == "__main__":
    unittest.main()
