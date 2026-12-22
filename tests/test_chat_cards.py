import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands.stats import chat_cards  # noqa: E402
from fun_commands.stats import chat_stats  # noqa: E402


class ChatCardsTest(unittest.TestCase):
    def setUp(self):
        chat_stats.DB_FILE = Path(tempfile.mkdtemp()) / "cc.sqlite3"
        now = time.time()
        h = chat_stats._hour(now)
        msgs, words = {}, {}
        for back in range(0, 600, 5):
            msgs[(1, 10, h - back)] = 3 + back % 4
            msgs[(1, 11, h - back - 1)] = 1 + back % 3
            words[(1, 10, h - back, "кринж")] = 2
        words[(1, 10, h, "ладно")] = 1
        msgs[(1, 13, h)] = 40                     # заблокированный
        chat_stats._flush_sync(msgs, words, {(1, 10): "Вася 😎", (1, 11): "Маша"})

    def test_hours(self):
        data = chat_cards._heat_sync(1, {13})
        self.assertEqual(data["total"], sum(data["by_hour"]))
        self.assertEqual(data["total"], sum(data["by_day"]))
        self.assertNotIn(40, [data["total"]])
        png = chat_cards.render_hours(data)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertIsNone(chat_cards._heat_sync(99, set()))

    def test_me(self):
        data = chat_cards._me_sync(1, 10, {13})
        self.assertEqual(data["rank30"], 1)
        self.assertEqual(data["of30"], 2)
        self.assertEqual(data["words"][0][0], "кринж")
        self.assertEqual(len(data["daily"]), chat_cards.DAILY_DAYS)
        self.assertTrue(data["d1"] <= data["d7"] <= data["d30"])
        self.assertTrue(chat_cards.render_me(data, None, 10).startswith(b"\x89PNG"))
        self.assertIsNone(chat_cards._me_sync(1, 13, {13}))
        self.assertIsNone(chat_cards._me_sync(1, 77, set()))


if __name__ == "__main__":
    unittest.main()
