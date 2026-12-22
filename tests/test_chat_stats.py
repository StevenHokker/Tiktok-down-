import asyncio
import io
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands.stats import chat_stats  # noqa: E402


class ChatStatsTest(unittest.TestCase):
    def setUp(self):
        chat_stats.DB_FILE = Path(tempfile.mkdtemp()) / "cs.sqlite3"
        chat_stats._buf_msgs.clear()
        chat_stats._buf_words.clear()
        chat_stats._dirty_names.clear()
        chat_stats._month_done.clear()
        chat_stats._live_msgs.clear()
        chat_stats._live_words.clear()
        chat_stats._first_live_id.clear()
        chat_stats._catch_upper.clear()

    def test_tokenize(self):
        self.assertEqual(chat_stats.tokenize("/стата"), [])
        self.assertEqual(chat_stats.tokenize("Щас ЩАС это Нормально https://x.ru @bob привет, ёжик"), ["нормально", "привет", "ежик"])
        self.assertEqual(chat_stats.tokenize("да нет"), [])

    def test_top_and_render(self):
        now = time.time()
        h = chat_stats._hour(now)
        old = h - 30                      # вне окна
        msgs = {(1, 10, h): 50, (1, 11, h): 30, (1, 12, h): 7, (1, 13, old): 999, (1, 14, h): 3}
        words = {(1, 10, h, "ладно"): 9, (1, 11, h, "ладно"): 4, (1, 12, h, "кринж"): 8, (1, 13, old, "старое"): 99}
        names = {(1, 10): "Вася Пупкин 😎", (1, 11): "Очень Длинное Имя Участника Чата", (1, 12): "Маша"}
        chat_stats._flush_sync(msgs, words, names)
        rows, total = chat_stats._top_messages_sync(1, {14})
        self.assertEqual([r[0] for r in rows], [10, 11, 12])
        self.assertEqual(total, 87)
        wr = chat_stats._top_words_sync(1, set())
        self.assertEqual([(w, u, c) for w, u, _, c in wr], [("ладно", 10, 13), ("кринж", 12, 8)])
        png = chat_stats.render("Топ по сообщениям", "за 24 часа", chat_stats.render_messages(rows, total), {})
        self.assertTrue(png.startswith(b"\x89PNG"))
        from PIL import Image
        self.assertEqual(Image.open(io.BytesIO(png)).size[0], chat_stats.W)
        png2 = chat_stats.render("Топ слов", "x", chat_stats.render_words(wr), {})

    def test_flush_buffers(self):
        chat_stats._buf_msgs[(2, 5, chat_stats._hour(time.time()))] += 3
        asyncio.run(chat_stats.flush())
        rows, total = chat_stats._top_messages_sync(2, set())
        self.assertEqual(total, 3)

    def test_catch_up_downtime(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace as NS
        now = time.time()
        user = NS(first_name="Вася", last_name=None, username=None, bot=False)

        def msg(i, ago, text="привет всем"):
            return NS(id=i, date=datetime.fromtimestamp(now - ago, timezone.utc), sender_id=7,
                      sender=user, raw_text=text)

        # id 1-2: до простоя (уже посчитаны), 3-6: простой, 7: посчитано вживую после запуска
        history = [msg(7, 10), msg(6, 100), msg(5, 200), msg(4, 300), msg(3, 400), msg(2, 5000), msg(1, 6000)]

        class FakeClient:
            async def get_messages(self, chat, limit=1):
                return [history[0]]

            async def iter_messages(self, chat, limit=None, max_id=0):
                for m in history:
                    if max_id and m.id >= max_id:
                        continue
                    yield m

        chat_stats._first_live_id.clear()
        chat_stats._catch_upper.clear()
        chat_stats._first_live_id[1] = 7           # сообщение 7 бот посчитал сам
        asyncio.run(chat_stats.catch_up(FakeClient(), 1, now - 1000))
        rows, total = chat_stats._top_messages_sync(1, set())
        self.assertEqual(total, 4)                 # 3, 4, 5, 6; не 7 и не 1-2
        self.assertEqual(chat_stats._catch_upper[1], 6)
        wr = chat_stats._top_words_sync(1, set())
        self.assertEqual(wr[0][3], 4)

    def test_all_time(self):
        now = time.time()
        h = chat_stats._hour(now)
        # данные трёхдневной давности в окно 24 ч не входят, но в общую сводку входят
        chat_stats._flush_sync({(1, 10, h - 70): 40, (1, 11, h - 70): 5}, {(1, 10, h - 70, "привет"): 6}, {})
        chat_stats._flush_sync({(1, 10, h): 20, (1, 12, h): 8, (1, 13, h): 2},
                               {(1, 10, h, "привет"): 4, (1, 12, h, "привет"): 7, (1, 12, h, "кринж"): 5},
                               {(1, 10): "Вася", (1, 11): "Петя", (1, 12): "Маша", (1, 13): "Бан"})
        data = chat_stats._top_all_sync(1, {13})
        self.assertEqual(data["total"], 40 + 5 + 20 + 8)
        self.assertEqual(data["participants"], 3)
        self.assertEqual([u for u, _, _ in data["people"]], [10, 12, 11])
        self.assertEqual((data["words"][0][0], data["words"][0][3]), ("привет", 17))
        self.assertEqual(data["words"][0][1], 10)            # Вася сказал 10 раз, Маша 7
        self.assertIsNone(chat_stats._top_all_sync(99, set()))
        png = chat_stats.render_all(data, {})
        data["leaders"] = chat_stats._word_leaders_sync(1, [w[0] for w in data["words"]], {13})
        self.assertEqual([u for u, _, _ in data["leaders"]["привет"]], [10, 12])
        self.assertTrue(chat_stats.render_all(data, {}, "words", "Слова").startswith(b"\x89PNG"))
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual(chat_stats._top_messages_sync(1, set())[1], 30)     # окно 24 ч не изменилось

    def test_month_backfill(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace as NS
        now = time.time()
        user = NS(first_name="Вася", last_name=None, username=None, bot=False)
        # id 3 уже посчитан ботом раньше, id 4 посчитан вживую после запуска, id 0 старше месяца
        history = [NS(id=i, date=datetime.fromtimestamp(now - ago, timezone.utc), sender_id=7,
                      sender=user, raw_text="привет")
                   for i, ago in ((4, 5), (3, 3600), (2, 10 * 86400), (1, 20 * 86400), (0, 40 * 86400))]

        class FakeClient:
            async def get_messages(self, chat, limit=1):
                return [history[0]]

            async def iter_messages(self, chat, limit=None, max_id=0):
                for m in history:
                    if not max_id or m.id < max_id:
                        yield m

        old = chat_stats._hour(now - 3600)
        chat_stats._flush_sync({(1, 7, old): 1}, {(1, 7, old, "привет"): 1}, {})
        live = (1, 7, chat_stats._hour(now - 5))
        chat_stats._buf_msgs[live] += 1
        chat_stats._live_msgs[live] += 1
        chat_stats._first_live_id[1] = 4
        asyncio.run(chat_stats.month_backfill(FakeClient(), 1))
        for hours, total in ((7 * 24, 2), (30 * 24, 4), (None, 4)):
            self.assertEqual(chat_stats._top_all_sync(1, set(), hours)["total"], total, hours)
        self.assertIn(1, chat_stats._month_done_sync())

    def test_startup_runs_in_bot_loop(self):
        seen = []

        async def fake(client, down_from):
            seen.append(down_from)

        original, chat_stats._startup = chat_stats._startup, fake
        chat_stats._state["down_from"] = 123
        try:
            async def main():
                chat_stats.start_chat_stats(None)
                await chat_stats._state["startup"]
            asyncio.run(main())
        finally:
            chat_stats._startup = original
        self.assertEqual(seen, [123])

    def test_commands_do_not_queue(self):
        from types import SimpleNamespace as NS
        calls = []

        async def handler(event):
            calls.append(event.raw_text)
            await asyncio.sleep(0.01)

        run = chat_stats.one_at_a_time(handler)
        chat_stats._busy.clear()
        chat_stats._last_run.clear()

        async def main():
            event = NS(chat_id=1, raw_text="/стата месяц")
            await asyncio.gather(*(run(event) for _ in range(20)))
            await run(event)

        asyncio.run(main())
        self.assertEqual(len(calls), chat_stats.STATS_PER_CHAT)

    def test_migration_keeps_recent(self):
        conn = sqlite3.connect(str(chat_stats.DB_FILE))
        conn.execute("CREATE TABLE msgs (chat_id INTEGER, user_id INTEGER, hour INTEGER, cnt INTEGER, "
                     "PRIMARY KEY (chat_id,user_id,hour))")
        conn.execute("CREATE TABLE words (chat_id INTEGER, user_id INTEGER, hour INTEGER, word TEXT, cnt INTEGER, "
                     "PRIMARY KEY (chat_id,user_id,hour,word))")
        conn.execute("INSERT INTO msgs VALUES (1, 5, 100, 3)")
        conn.execute("INSERT INTO msgs VALUES (1, 5, 101, 4)")
        conn.execute("INSERT INTO words VALUES (1, 5, 100, 'слово', 2)")
        conn.commit()
        conn.close()
        c = chat_stats._connect()
        self.assertEqual(c.execute("SELECT cnt FROM all_msgs WHERE chat_id=1 AND user_id=5").fetchone()[0], 7)
        self.assertEqual(c.execute("SELECT cnt FROM all_words").fetchone()[0], 2)
        self.assertEqual(c.execute("SELECT since FROM all_since WHERE chat_id=1").fetchone()[0], 100)
        c.close()

    def test_top_ten(self):
        from PIL import Image
        h = chat_stats._hour(time.time())
        msgs = {(1, u, h): 100 - u * 7 for u in range(1, 13)}
        words = {(1, u, h, f"слово{chr(1072 + u)}"): 50 - u for u in range(1, 13)}
        names = {(1, u): f"Участник {u}" for u in range(1, 13)}
        chat_stats._flush_sync(msgs, words, names)
        rows, total = chat_stats._top_messages_sync(1, set())
        self.assertEqual(len(rows), 10)
        self.assertEqual(len(chat_stats._top_words_sync(1, set())), 10)
        data = chat_stats._top_all_sync(1, set())
        self.assertEqual((len(data["people"]), len(data["words"])), (10, 10))
        png = chat_stats.render("Топ", "x", chat_stats.render_messages(rows, total), {})
        w, hh = Image.open(io.BytesIO(png)).size
        self.assertEqual(w, chat_stats.W)
        self.assertGreater(hh, 1200)                          # десять строк рейтинга
        self.assertTrue(chat_stats.render_all(data, {}).startswith(b"\x89PNG"))

    def _fill(self):
        h = chat_stats._hour(time.time())
        msgs = {(1, u, h): 10 + u for u in range(1, 6)}
        words, names = {}, {(1, u): f"У{u}" for u in range(1, 6)}
        for u in range(1, 6):
            for i in range(14):
                words[(1, u, h, f"слово{chr(1072 + i)}")] = (u * 3 + i) % 7 + 1
        chat_stats._flush_sync(msgs, words, names)

    def test_leaders_batch_matches_per_word_query(self):
        self._fill()
        conn = chat_stats._connect()
        words = [r[0] for r in conn.execute("SELECT word FROM dict")][:6]
        for hours in (None, 24):
            table = "words" if hours else "all_words"
            got = chat_stats._word_leaders_sync(1, words, {2}, hours)
            for w in words:
                rows = conn.execute(
                    f"SELECT user_id, SUM(cnt) c FROM {table} JOIN dict d ON d.id=word_id WHERE chat_id=? AND d.word=? "
                    "GROUP BY user_id ORDER BY c DESC, user_id", (1, w)).fetchall()
                want = [(u, f"У{u}", n) for u, n in rows if u != 2][:3]
                self.assertEqual(got[w], want, (hours, w))
        conn.close()

    def test_top_all_has_leaders_and_can_skip_words(self):
        self._fill()
        full = chat_stats._top_all_sync(1, {2})
        self.assertEqual(len(full["words"]), 10)
        for w, uid, name, c in full["words"]:
            self.assertEqual(full["leaders"][w][0][:2], (uid, name))
        self.assertEqual(full["word_unique"], 14)
        lite = chat_stats._top_all_sync(1, {2}, None, False)
        self.assertEqual((lite["words"], lite["leaders"], lite["word_total"]), ([], {}, 0))
        self.assertEqual((lite["total"], lite["people"]), (full["total"], full["people"]))

    def test_schema_checked_once_and_bot_sent_migrates(self):
        conn = sqlite3.connect(str(chat_stats.DB_FILE))
        conn.execute("CREATE TABLE bot_sent (chat_id INTEGER, msg_id INTEGER, PRIMARY KEY (chat_id, msg_id))")
        conn.execute("INSERT INTO bot_sent VALUES (1, 5)")
        conn.commit()
        conn.close()
        c = chat_stats._connect()
        self.assertEqual(c.execute("SELECT msg_id, ts IS NOT NULL FROM bot_sent").fetchall(), [(5, 1)])
        c.close()
        self.assertIn(str(chat_stats.DB_FILE), chat_stats._schema_ready)
        chat_stats._connect().close()

    def test_bot_sent_buffered_and_seen_in_history(self):
        now = time.time()
        chat_stats._sent_recent.clear()
        del chat_stats._sent_unsaved[:]
        chat_stats._sent_recent[(1, 7)] = now
        chat_stats._sent_unsaved.append((1, 7, int(now)))
        asyncio.run(chat_stats.flush())
        self.assertEqual(chat_stats._sent_unsaved, [])
        self.assertTrue(chat_stats._is_bot_sent(1, 7))
        from datetime import datetime, timezone
        from types import SimpleNamespace as NS
        user = NS(first_name="Бот", last_name=None, username=None, bot=False)
        mk = lambda i: NS(id=i, out=True, date=datetime.fromtimestamp(now - 5, timezone.utc),
                          sender_id=9, sender=user, raw_text="привет")

        class Client:
            async def iter_messages(self, chat, limit=None, max_id=0):
                for i in (9, 7):
                    yield mk(i)
        chat_stats._sent_recent[(1, 9)] = now          # ещё не в базе, только в памяти
        msgs, _w, _n = asyncio.run(chat_stats._read_history(Client(), 1, now - 100))
        self.assertEqual(sum(msgs.values()), 0)
        chat_stats._sent_recent.clear()

    def test_old_data_kept_and_forget_chat(self):
        h = chat_stats._hour(time.time())
        for chat in (1, 2):
            chat_stats._flush_sync({(chat, 5, h - 2000): 3}, {(chat, 5, h - 2000, "привет"): 3}, {(chat, 5): "У"})
        asyncio.run(chat_stats.flush())
        self.assertEqual(chat_stats._top_all_sync(1, set(), 3000)["total"], 3)
        asyncio.run(chat_stats.forget_chat(1))
        self.assertIsNone(chat_stats._top_all_sync(1, set()))
        self.assertEqual(chat_stats._top_all_sync(2, set())["words"][0][0], "привет")

    def test_extra_month_resumes_without_double_count(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace as NS
        h = chat_stats._hour(time.time())
        top = (h - 100) * 3600
        chat_stats._flush_sync({(1, 7, h - 100): 1}, {}, {})
        user = NS(first_name="В", last_name=None, username=None, bot=False)
        history = [NS(id=i, date=datetime.fromtimestamp(top - (10 - i) * 60, timezone.utc), sender_id=7,
                      sender=user, raw_text="привет") for i in range(9, 0, -1)]
        fail = [True]

        class Client:
            async def get_entity(self, chat):
                return NS(title="t")

            async def iter_messages(self, chat, limit=None, offset_id=0, offset_date=None):
                for m in history:
                    if offset_id and m.id >= offset_id:
                        continue
                    if fail[0] and m.id == 3:
                        fail[0] = False
                        raise ConnectionError
                    yield m

        old, chat_stats.CHECKPOINT_EVERY = chat_stats.CHECKPOINT_EVERY, 2
        try:
            with self.assertRaises(ConnectionError):
                asyncio.run(chat_stats.extra_month(Client(), 1))
            asyncio.run(chat_stats.extra_month(Client(), 1))
            asyncio.run(chat_stats.extra_month(Client(), 1))
        finally:
            chat_stats.CHECKPOINT_EVERY = old
        self.assertEqual(chat_stats._top_all_sync(1, set())["total"], 10)

    def test_family_messages_removed_once(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace as NS
        now = time.time()
        h = chat_stats._hour(now - 3600)
        chat_stats._flush_sync({(1, 9, h): 5}, {(1, 9, h, "приятного"): 1}, {}, sent=[(1, 4, int(now))])
        texts = {1: "/брак @x", 2: "🎁 Вася, тебя угощают!\n\nЛови суши!\n\nПриятного аппетита!",
                 3: "обычное сообщение", 4: "/древо", 5: "/статаа"}

        class Client:
            async def get_entity(self, chat):
                return NS(title="t")

            async def iter_messages(self, chat, limit=None, offset_id=0, min_id=0):
                for i in sorted(texts, reverse=True):
                    if offset_id and i >= offset_id:
                        continue
                    if fail and i == 1:
                        fail.pop()
                        raise ConnectionError
                    yield NS(id=i, out=False, sender_id=9, raw_text=texts[i],
                             date=datetime.fromtimestamp((h * 3600) + i, timezone.utc))

        self.addCleanup(setattr, chat_stats, "CLEAN_USER_ID", chat_stats.CLEAN_USER_ID)
        chat_stats.CLEAN_USER_ID = 9
        fail = [True]
        old, chat_stats.CHECKPOINT_EVERY = chat_stats.CHECKPOINT_EVERY, 2
        self.addCleanup(setattr, chat_stats, "CHECKPOINT_EVERY", old)
        with self.assertRaises(ConnectionError):         # обрыв посреди чтения: продолжит с места
            asyncio.run(chat_stats.cleanup_history(Client(), 1, {"family": now, "games": now}))
        for _ in range(2):
            asyncio.run(chat_stats.cleanup_history(Client(), 1, {"family": now, "games": now}))
        data = chat_stats._top_all_sync(1, set())
        self.assertEqual((data["total"], data["words"]), (3, []))     # 1 и 2; 4 бот и так не считал

    def test_games_filter(self):
        for text in ("/суд @x", "/судьба 3", "/апокалипсис", "/проклятие", "/прокурор текст",
                     "🔮 ПРЕДСКАЗАНИЕ\n👤 В", "☄️ АПОКАЛИПСИС\n🌍 x", "💀 ПРОКЛЯТИЕ\n👤 В",
                     "⚖️ Дело № 3", "🔴 Прокурор: В", "⏳ Сейчас ход: адвокат"):
            self.assertTrue(chat_stats._excluded(text), text)
        for text in ("суд идёт", "привет", "/стата", "/да", "❌ нет уж", "💀 ну всё"):
            self.assertFalse(chat_stats._excluded(text), text)


if __name__ == "__main__":
    unittest.main()
