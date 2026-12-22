import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tools import auto_backup as ab
from tools import maintenance as M


class BackupTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "main.py").write_text("x")
        self.patches = [mock.patch.object(ab, "ROOT", self.root),
                        mock.patch.object(ab, "BACKUP_DIR", self.root / "auto_backups"),
                        mock.patch.object(ab, "_external_dir", return_value=None)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def fake(self, stamp, kind=None):
        d = self.root / "auto_backups"
        d.mkdir(exist_ok=True)
        p = d / f"autobackup_{kind + '_' if kind else ''}{stamp}.zip"
        with zipfile.ZipFile(p, "w") as zf:
            zf.writestr("main.py", "old")
        return p

    def db(self, ok=True):
        p = self.root / "data.db"
        with sqlite3.connect(p) as c:
            c.execute("create table t(a)")
            c.execute("insert into t values (1)")
        if not ok:
            raw = bytearray(p.read_bytes())
            raw[4096:4196] = b"\xff" * 100
            p.write_bytes(bytes(raw))

    def test_full_keeps_seven_legacy_names_count_as_full(self):
        for i in range(1, 9):
            self.fake(f"2020010{i}_000000")
        new = ab.make_backup("full")
        names = [p.name for _k, p in ab.list_backups("full")]
        self.assertEqual(len(names), 7)
        self.assertIn(new.name, names)

    def test_data_backup_has_only_databases_and_json(self):
        self.db()
        (self.root / "a.json").write_text("{}")
        (self.root / "config.py").write_text("SECRET")
        with zipfile.ZipFile(ab.make_backup("data")) as zf:
            self.assertEqual(sorted(zf.namelist()), ["a.json", "data.db"])

    def test_corrupt_database_keeps_older_archives(self):
        old = self.fake("20200101_000000", "full")
        self.db(ok=False)
        new = ab.make_backup("full")
        self.assertTrue(old.exists() and new.exists())
        self.assertNotEqual(M.load_state(self.root)["last_good"].get("full"), new.name)

    def test_due_times_by_kind(self):
        self.assertEqual(ab.due_kind(), "full")
        ab.make_backup("full")
        self.assertIsNone(ab.due_kind())
        self.assertGreater(ab.seconds_until_due("data"), 3.9 * 3600)

    def test_restore_keeps_replaced_files_in_trash(self):
        arch = ab.make_backup("full")
        (self.root / "main.py").write_text("changed")
        self.assertEqual(ab.restore(arch.name, yes=True), 0)
        self.assertEqual((self.root / "main.py").read_text(), "x")
        self.assertTrue(list((self.root / ".trash").glob("*/main.py")))

    def test_lock_is_exclusive(self):
        with M.lock(self.root):
            with self.assertRaises(BlockingIOError):
                with M.lock(self.root, wait=0):
                    pass


if __name__ == "__main__":
    unittest.main()
