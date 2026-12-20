import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests import _stubs  # noqa: F401

from internals import blocked_users as b

CHAT = -100


class BlockedUsersTests(unittest.TestCase):
    def setUp(self):
        self._old = b.DB_FILE
        self._tmp = tempfile.TemporaryDirectory()
        b.DB_FILE = Path(self._tmp.name) / "rights.db"
        b.init()

    def tearDown(self):
        b.DB_FILE = self._old
        b.BLOCKED_USERS.clear()
        self._tmp.cleanup()

    def test_block_unblock(self):
        self.assertFalse(b.is_blocked(CHAT, 5))
        b.block(CHAT, 5, "Вася")
        self.assertTrue(b.is_blocked(CHAT, 5))
        self.assertFalse(b.is_blocked(CHAT - 1, 5))   # в другом чате не заблокирован
        self.assertTrue(b.has_blocked(CHAT))
        self.assertTrue(b.unblock(CHAT, 5))
        self.assertFalse(b.unblock(CHAT, 5))
        self.assertFalse(b.has_blocked(CHAT))

    def test_persists_after_restart(self):
        b.block(CHAT, 7, "Петя")
        b.BLOCKED_USERS.clear()
        b.init()
        self.assertTrue(b.is_blocked(CHAT, 7))

    def test_filter_users(self):
        users = [SimpleNamespace(id=i) for i in (1, 2, 3)]
        self.assertEqual(len(b.filter_users(CHAT, users)), 3)
        b.block(CHAT, 2)
        self.assertEqual([u.id for u in b.filter_users(CHAT, users)], [1, 3])


if __name__ == "__main__":
    unittest.main()
