import tempfile
import time
import unittest
from pathlib import Path

from internals import antispam as a


class _TmpDb(unittest.TestCase):
    def setUp(self):
        self._old_db, self._old_persist = a.DB_FILE, a._persist
        a.DB_FILE = Path(tempfile.mkdtemp(prefix="antispam_")) / "t.db"
        a._persist = False
        a.init()
        a.reset()

    def tearDown(self):
        a.DB_FILE, a._persist = self._old_db, self._old_persist
        a.reset()

    def spam(self, chat=1, user=5, base=0):
        for i in range(a.MAX_COMMANDS + 1):
            verdict = a.check(chat, user, base + i)
        return verdict


class Persistence(_TmpDb):
    def test_pause_survives_restart(self):
        self.assertEqual(self.spam(), a.WARN)
        a.remember_name(1, 5, "Вася")
        self.assertGreater(a.block_seconds(1, 5), 0)

        a.reset()                      # имитация перезапуска: память пуста
        self.assertEqual(a.block_seconds(1, 5), 0)
        a.init()                       # ...и загрузка из базы
        self.assertGreater(a.block_seconds(1, 5), 0)
        self.assertEqual(a.strikes(1, 5), 1)
        self.assertEqual(a.check(1, 5, 999), a.BLOCKED)
        self.assertIn("Вася", a.list_text(1))

    def test_free_removes_from_db(self):
        self.spam()
        self.assertTrue(a.free(1, 5))
        a.reset()
        a.init()
        self.assertEqual(a.block_seconds(1, 5), 0)
        self.assertEqual(a.strikes(1, 5), 0)

    def test_settings_migrate_and_persist(self):
        a.configure(1, ["chat", "7", "40"])
        a.reset()
        a.init()
        self.assertEqual((a.get(1)["chat_max"], a.get(1)["chat_window"]), (7, 40))


class ChatLimit(_TmpDb):
    def test_busy_when_many_users(self):
        a.configure(1, ["chat", "5", "30"])
        verdicts = [a.check(1, 100 + i, i, now=i * 0.1) for i in range(8)]
        self.assertEqual(verdicts[:5], [a.OK] * 5)
        self.assertEqual(verdicts[5:], [a.BUSY] * 3)

    def test_window_drains(self):
        a.configure(1, ["chat", "2", "30"])
        a.check(1, 1, 1, now=0)
        a.check(1, 2, 2, now=1)
        self.assertEqual(a.check(1, 3, 3, now=2), a.BUSY)
        self.assertEqual(a.check(1, 4, 4, now=40), a.OK)

    def test_busy_notice_once_per_window(self):
        self.assertTrue(a.busy_notice(1, now=0))
        self.assertFalse(a.busy_notice(1, now=5))
        self.assertTrue(a.busy_notice(1, now=a.CHAT_WINDOW + 1))

    def test_off_and_validation(self):
        a.configure(1, ["chat", "off"])
        self.assertEqual(a.get(1)["chat_max"], 0)
        for i in range(60):
            self.assertEqual(a.check(1, 100 + i, i, now=i * 0.01), a.OK)
        self.assertIn("❌", a.configure(1, ["chat", "9999", "30"]))

    def test_blocked_user_not_counted_in_chat(self):
        a.configure(1, ["chat", "6", "30"])
        self.spam(user=5)
        self.assertEqual(a.check(1, 6, 900, now=time.monotonic()), a.OK)


class CleanupAndInfo(_TmpDb):
    def test_cleanup_drops_stale_state(self):
        a.check(1, 5, 1, now=0)
        a._strikes[(1, 5)] = (1, 0)
        a._names[(1, 5)] = "Вася"
        a.cleanup(now=a.FORGIVE_AFTER + 10)
        self.assertEqual(a._hits, {})
        self.assertEqual(a._strikes, {})
        self.assertEqual(a._names, {})

    def test_cleanup_keeps_active_block(self):
        self.assertEqual(self.spam(), a.WARN)
        a.cleanup()
        self.assertGreater(a.block_seconds(1, 5), 0)
        self.assertEqual(a.strikes(1, 5), 1)

    def test_final_step_and_list(self):
        self.assertEqual(a.list_text(1), "✅ Сейчас никто не в паузе.")
        a.configure(1, ["block", "60"])
        self.spam()
        self.assertTrue(a.is_final_step(1, 5))
        self.assertIn("5", a.configure(1, ["list"]))


if __name__ == "__main__":
    unittest.main()
