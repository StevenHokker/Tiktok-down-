import ast
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests import _stubs  # noqa: F401

ROOT = _stubs.ROOT


class Files(unittest.TestCase):
    def test_example_config_has_required_keys(self):
        tree = ast.parse((ROOT / "config.example.py").read_text(encoding="utf-8"))
        names = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
                 for t in n.targets if isinstance(t, ast.Name)}
        self.assertTrue({"API_ID", "API_HASH", "SESSION_NAME",
                         "DOWNLOAD_DIR", "MAX_FILE_SIZE"} <= names)

    def test_example_config_has_no_real_secrets(self):
        text = (ROOT / "config.example.py").read_text(encoding="utf-8")
        self.assertIn("API_ID = 0", text)
        self.assertIn('API_HASH = ""', text)

    def test_requirements_cover_runtime_libs(self):
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        for lib in ("telethon", "requests", "beautifulsoup4", "yt-dlp", "gallery-dl"):
            self.assertIn(lib, req)

    def test_gitignore_protects_secrets(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("config.py", "*.session", "cookies.txt", "*.db",
                        "downloads/", "*.mp4"):
            self.assertIn(pattern, ignore)

    def test_warcrime_cases_valid(self):
        data = json.loads((ROOT / "fun_commands/games/warcrime_cases.json")
                          .read_text(encoding="utf-8"))
        self.assertGreater(len(data), 0)
        ids = [c["id"] for c in data]
        self.assertEqual(len(ids), len(set(ids)), "повторяющиеся id")
        for c in data:
            for key in ("id", "title", "date", "place", "details", "verdict"):
                self.assertTrue(c.get(key), f"{c.get('id')}: пустое поле {key}")


class RightsCleanup(unittest.TestCase):
    def test_removes_only_stale_commands(self):
        from permissions.rights_cleanup import prune_stale_rights
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "r.db"
            with sqlite3.connect(db) as c:
                c.execute("CREATE TABLE command_rights (chat_id INTEGER, "
                          "command TEXT, mode TEXT)")
                c.executemany("INSERT INTO command_rights VALUES (?,?,?)",
                              [(1, "/pidor", "allow"), (1, "/old", "deny")])
            valid = {"/pidor", "/a", "/b", "/c", "/d"}
            removed = prune_stale_rights(db, valid)
            self.assertEqual(removed, [(1, "/old")])
            with sqlite3.connect(db) as c:
                left = c.execute("SELECT command FROM command_rights").fetchall()
            self.assertEqual(left, [("/pidor",)])

    def test_does_nothing_when_command_list_suspiciously_short(self):
        from permissions.rights_cleanup import prune_stale_rights
        # Защита от стирания всех прав, если команды не успели зарегистрироваться.
        self.assertEqual(prune_stale_rights("/nonexistent.db", {"/a"}), [])


class AutoBackup(unittest.TestCase):
    def test_backup_excludes_secrets(self):
        from tools import auto_backup
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, body in (("main.py", "x"), ("config.py", "SECRET"),
                               ("cookies.txt", "SECRET"),
                               ("config.py.bak", "SECRET"),
                               ("cookies.txt.old", "SECRET"),
                               ("session.session", "SECRET"),
                               ("session.session-journal", "SECRET"),
                               ("notes.txt", "ok")):
                (root / name).write_text(body)
            old = (auto_backup.ROOT, auto_backup.BACKUP_DIR)
            auto_backup.ROOT = root
            auto_backup.BACKUP_DIR = root / "auto_backups"
            try:
                path = auto_backup.make_backup()
                with zipfile.ZipFile(path) as z:
                    names = set(z.namelist())
            finally:
                auto_backup.ROOT, auto_backup.BACKUP_DIR = old
        self.assertIn("main.py", names)
        self.assertIn("notes.txt", names)
        for secret in ("config.py", "cookies.txt", "config.py.bak", "cookies.txt.old",
                       "session.session",
                       "session.session-journal"):
            self.assertNotIn(secret, names)


if __name__ == "__main__":
    unittest.main()
