import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tools import auto_backup as ab


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "main.py").write_text("x")
        self.patches = [mock.patch.object(ab, "ROOT", self.root),
                        mock.patch.object(ab, "BACKUP_DIR", self.root / "auto_backups")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def archives(self):
        return sorted((self.root / "auto_backups").glob("autobackup_*.zip"))

    def fake_old(self, stamp):
        d = self.root / "auto_backups"
        d.mkdir(exist_ok=True)
        path = d / f"autobackup_{stamp}.zip"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("main.py", "old")
        return path

    def test_keeps_only_the_newest_archive(self):
        for stamp in ("20200101_000000", "20200102_000000", "20200103_000000"):
            self.fake_old(stamp)
        new = ab.make_backup()
        self.assertEqual(self.archives(), [new])

    def test_default_keep_is_one(self):
        self.assertEqual(ab.KEEP, 1)

    def test_broken_new_backup_keeps_old_ones(self):
        old = self.fake_old("20200101_000000")
        with mock.patch.object(ab, "_verify", return_value="ошибка CRC"):
            with self.assertRaises(RuntimeError):
                ab.make_backup()
        self.assertEqual(self.archives(), [old])

    def test_verify_detects_missing_files_and_garbage(self):
        good = self.fake_old("20200101_000000")
        self.assertIsNone(ab._verify(good, 1))
        self.assertIsNotNone(ab._verify(good, 5))
        bad = good.with_name("autobackup_bad.zip")
        bad.write_bytes(b"not a zip")
        self.assertIsNotNone(ab._verify(bad, 1))

    def test_due_time_uses_newest_archive(self):
        self.assertEqual(ab.seconds_until_due(), 0)
        ab.make_backup()
        self.assertGreater(ab.seconds_until_due(), ab.INTERVAL_H * 3600 - 60)


if __name__ == "__main__":
    unittest.main()
