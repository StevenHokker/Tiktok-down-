import sqlite3
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tests import _stubs  # noqa: F401
from fun_commands.stats import activity
from fun_commands.stats import chat_stats as cs


def _dump(db):
    return {t: sorted(db.execute(f"SELECT {c} FROM {t}")) for t, c in (
        ("msgs", "chat_id,hour,user_id,cnt"), ("words", "chat_id,hour,user_id,word_id,cnt"))}


class ActivityTest(unittest.TestCase):
    def setUp(self):
        cs.DB_FILE = Path(tempfile.mkdtemp()) / "a.sqlite3"

    def test_pack(self):
        for words in ({}, {1: 1}, {127: 128, 169555: 70000, 10 ** 9: 1}):
            self.assertEqual(activity.unpack(activity.pack(words)), words)

    def test_migration_keeps_every_row(self):
        db = sqlite3.connect(cs.DB_FILE)
        cs._init_counters(db)
        with db:
            db.executemany("INSERT INTO msgs VALUES (?,?,?,?)", [(-1, 10, 5, 3), (-1, 11, 6, 200)])
            db.executemany("INSERT INTO words VALUES (?,?,?,?,?)",
                           [(-1, 10, 5, 1, 2), (-1, 10, 5, 900, 300), (-1, 12, 7, 2, 1)])
        before = _dump(db)
        db.close()
        conn = cs._connect()
        self.assertEqual(_dump(conn), before)
        conn.close()
        self.assertTrue(cs.DB_FILE.with_name("a_before_pack.sqlite3").exists())

    def test_write_adds_and_cleanup_subtracts(self):
        msgs = Counter({(-1, 5, 10): 2})
        words = Counter({(-1, 5, 10, "слово"): 3})
        cs._flush_sync(msgs, words, {})
        cs._flush_sync(msgs, words, {})
        conn = cs._connect()
        self.assertEqual(conn.execute("SELECT cnt FROM msgs").fetchall(), [(4,)])
        self.assertEqual(conn.execute("SELECT cnt FROM words").fetchall(), [(6,)])
        conn.close()
        cs._cleanup_apply_sync(-1, [(1, 5, 10, ["слово"] * 6)] + [(i, 5, 10, []) for i in (2, 3, 4)], [])
        conn = cs._connect()
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM activity").fetchone()[0], 0)
        conn.close()
