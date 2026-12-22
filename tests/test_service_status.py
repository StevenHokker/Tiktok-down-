# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _stubs  # noqa: F401
from administration import service_status as S


class ServiceReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_three_quotes_and_offsets(self):
        with mock.patch.object(S.ab, "BACKUP_DIR", self.root / "none"):
            text, spans = S.build_report(self.root)
        self.assertEqual(sum(k == "quote" for k, _o, _l in spans), 3)
        raw = text.encode("utf-16-le")
        heads = [raw[o * 2:(o + n) * 2].decode("utf-16-le") for k, o, n in spans if k == "bold"]
        self.assertEqual(heads[1:], ["💾 Автобэкап", "🧹 Мусоросборник", "📦 Проект"])
        self.assertLess(len(raw) // 2, 4096)

    def test_full_backup_found_on_disk_without_state(self):
        folder = self.root / "bk"
        folder.mkdir()
        (folder / "autobackup_full_20260101_120000.zip").write_bytes(b"x" * 10)
        with mock.patch.object(S.ab, "BACKUP_DIR", folder):
            text = S.build_status(self.root)
        self.assertIn("Архивов на диске: 1", text)
        self.assertNotIn("Последний: ещё не делался", text)

    def test_external_backup_folder_is_counted(self):
        project, folder = self.root / "project", self.root / "external"
        project.mkdir()
        folder.mkdir()
        (folder / "autobackup_data_20260101_120000.zip").write_bytes(b"x" * 2048)
        with mock.patch.object(S.ab, "BACKUP_DIR", folder):
            text = S.build_status(project)
        self.assertIn("Архивы бэкапов во внешней папке: 2,0 КБ, архивов: 1", text)


if __name__ == "__main__":
    unittest.main()
