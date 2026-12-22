import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests import _stubs  # noqa: F401

from fun_commands.family import marriage as m

CHAT = 1


class Base(unittest.TestCase):
    def setUp(self):
        self._old = m.DB
        self._tmp = tempfile.TemporaryDirectory()
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()
        m._PENDING.clear()

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()


class ShelterLogic(Base):
    def test_enter_and_list(self):  # сценарий 1
        with m.session() as db:
            m.remember(db, CHAT, 5, "Сиротка")
            self.assertIsNone(m.enter_shelter(db, CHAT, 5))
            self.assertTrue(m.in_shelter(db, CHAT, 5))
            text = m.render_shelter(db, CHAT)
        self.assertIn("Сиротка", text)
        self.assertIn("🆔 5", text)

    def test_enter_rules(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            self.assertIn("в браке", m.enter_shelter(db, CHAT, 1))
            m.create_adoption(db, CHAT, 1, 2, 3)
            self.assertIn("родители", m.enter_shelter(db, CHAT, 3))   # сценарий 8
            self.assertIsNone(m.enter_shelter(db, CHAT, 9))
            self.assertIn("уже в приюте", m.enter_shelter(db, CHAT, 9))

    def test_shelter_is_per_chat_and_paged(self):
        with m.session() as db:
            for i in range(25):
                m.enter_shelter(db, CHAT, 100 + i)
            m.enter_shelter(db, CHAT + 1, 500)
            p1 = m.render_shelter(db, CHAT, 1)
            p3 = m.render_shelter(db, CHAT, 3)
            far = m.render_shelter(db, CHAT, 99)
            other = m.render_shelter(db, CHAT + 1)
        self.assertIn("ПРИЮТ (25)", p1)
        self.assertIn("Страница 1 из 3", p1)
        self.assertIn("Страница 3 из 3", p3)
        self.assertIn("Страница 3 из 3", far)       # номер за пределами → последняя
        self.assertIn("ПРИЮТ (1)", other)
        self.assertNotIn("🆔 500", p1)

    def test_orphan_with_children(self):  # сценарий 12
        with m.session() as db:
            m.create_marriage(db, CHAT, 7, 8, False)
            m.create_adoption(db, CHAT, 7, 8, 20)
            m.end_marriage(db, CHAT, 7)
            self.assertIsNone(m.enter_shelter(db, CHAT, 7))
            self.assertEqual(m.load_parents(db, CHAT)[20], {7, 8})

    def test_adopt_from_shelter(self):  # сценарии 3, 4, 5
        with m.session() as db:
            m.enter_shelter(db, CHAT, 5)
            m.create_marriage(db, CHAT, 1, 2, False)
            err, bonus = m.adopt_from_shelter(db, CHAT, 1, 2, 5)
            self.assertIsNone(err)
            self.assertTrue(bonus)
            self.assertEqual(m.load_parents(db, CHAT)[5], {1, 2})
            self.assertFalse(m.in_shelter(db, CHAT, 5))
            self.assertEqual(m.list_shelter(db, CHAT), [])
            err, bonus = m.adopt_from_shelter(db, CHAT, 1, 2, 5)    # повтор
            self.assertIn("не в приюте", err)
            self.assertFalse(bonus)

    def test_adopt_rules_still_apply(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 20, 21, False)
            m.create_adoption(db, CHAT, 20, 21, 22)
            # 7 — дед пары 20+21 (родитель 20): усыновить предка нельзя
            db.execute("INSERT INTO parents VALUES (?, 20, 7, 1)", (CHAT,))
            m.enter_shelter(db, CHAT, 7)
            err, _ = m.adopt_from_shelter(db, CHAT, 20, 21, 7)
            self.assertIn("предка", err)
            self.assertTrue(m.in_shelter(db, CHAT, 7))
            # участник вне приюта этим путём не усыновляется
            self.assertIn("не в приюте", m.adopt_from_shelter(db, CHAT, 20, 21, 99)[0])
            # не супруги
            m.enter_shelter(db, CHAT, 50)
            self.assertIn("Состав семьи", m.adopt_from_shelter(db, CHAT, 20, 30, 50)[0])
            # самого себя усыновить нельзя (даже если он в приюте)
            db.execute("INSERT INTO shelter VALUES (?, 20, 1)", (CHAT,))
            self.assertIn("себя", m.adopt_from_shelter(db, CHAT, 20, 21, 20)[0])
            self.assertEqual(m.load_parents(db, CHAT).get(50), None)

    def test_parent_limit_still_applies(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            db.execute("INSERT INTO parents VALUES (?, 5, 8, 1)", (CHAT,))   # у 5 уже есть родитель
            db.execute("INSERT INTO shelter VALUES (?, 5, 1)", (CHAT,))      # (старые данные)
            err, bonus = m.adopt_from_shelter(db, CHAT, 1, 2, 5)
            self.assertIn("родители", err)
            self.assertTrue(m.in_shelter(db, CHAT, 5))
            self.assertEqual(m.load_parents(db, CHAT)[5], {8})

    def test_ex_spouse_in_shelter_cannot_be_adopted(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            m.end_marriage(db, CHAT, 1)
            m.enter_shelter(db, CHAT, 2)
            m.create_marriage(db, CHAT, 1, 9, False)
            err, bonus = m.adopt_from_shelter(db, CHAT, 1, 9, 2)
            self.assertIn("бывшего супруга", err)
            self.assertTrue(m.in_shelter(db, CHAT, 2))      # сирота остался в приюте
            self.assertEqual(m.load_parents(db, CHAT), {})

    def test_leave(self):  # сценарий 6
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)
            m.enter_shelter(db, CHAT, 5)
            with self.assertRaises(ValueError):
                m.create_marriage(db, CHAT, 5, 6, False)
            self.assertIsNone(m.leave_shelter(db, CHAT, 5))
            self.assertFalse(m.in_shelter(db, CHAT, 5))
            self.assertNotIn(5, m.load_parents(db, CHAT))   # ничьим ребёнком не стал
            m.create_marriage(db, CHAT, 5, 6, False)         # брак снова доступен
            self.assertIn("не в приюте", m.leave_shelter(db, CHAT, 9))
            self.assertIn("усыновили", m.leave_shelter(db, CHAT, 3))
            self.assertEqual(m.load_parents(db, CHAT)[3], {1, 2})

    def test_restart_keeps_shelter(self):  # сценарий 9
        with m.session() as db:
            m.enter_shelter(db, CHAT, 5)
        m.init_db()
        m.init_db()
        with m.session() as db:
            self.assertTrue(m.in_shelter(db, CHAT, 5))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM shelter").fetchone()[0], 1)

    def test_old_db_migration(self):
        with m.session() as db:
            db.execute("DROP TABLE shelter")
            db.execute("INSERT INTO people VALUES (?, 1, 'А')", (CHAT,))
            db.execute("INSERT INTO orphans VALUES (?, 7, 1, '')", (CHAT,))
        m.init_db()
        with m.session() as db:
            self.assertEqual(list_ids(m.list_shelter(db, CHAT)), [])
            self.assertEqual(db.execute("SELECT user_id FROM orphans").fetchone()[0], 7)   # данные не тронуты

    def test_bonus_only_once(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            m.enter_shelter(db, CHAT, 5)
            self.assertTrue(m.adopt_from_shelter(db, CHAT, 1, 2, 5)[1])
            # ребёнок остаётся с родителями и в приют вернуться не может → нового бонуса нет
            self.assertIn("родители", m.enter_shelter(db, CHAT, 5))
            # даже если связь каким-то образом пропала, неделя ещё не прошла: бонуса нет
            db.execute("DELETE FROM parents WHERE child_id=5")
            m.enter_shelter(db, CHAT, 5)
            m.create_marriage(db, CHAT, 8, 9, False)
            err, bonus = m.adopt_from_shelter(db, CHAT, 8, 9, 5)
            self.assertIsNone(err)
            self.assertFalse(bonus)

    def test_concurrent_adoption_single_winner(self):  # сценарий 10
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_marriage(db, CHAT, 3, 4, False)
            for orphan in range(100, 120):
                m.enter_shelter(db, CHAT, orphan)

        for orphan in range(100, 120):                 # много гонок подряд
            results, barrier = [], threading.Barrier(2)

            def run(p1, p2):
                barrier.wait()
                with m.session() as db:
                    results.append(m.adopt_from_shelter(db, CHAT, p1, p2, orphan))

            threads = [threading.Thread(target=run, args=args) for args in ((1, 2), (3, 4))]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(sorted(err is None for err, _b in results), [False, True])
            with m.session() as db:
                self.assertEqual(len(m.load_parents(db, CHAT)[orphan]), 2)
                self.assertFalse(m.in_shelter(db, CHAT, orphan))

    def test_ordinary_adoption_unchanged(self):  # сценарий 7 (уровень логики)
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            self.assertIsNone(m.adopt_error(db, CHAT, 1, 2, 30))
            self.assertFalse(m.create_adoption(db, CHAT, 1, 2, 30))   # бонуса за не-сироту нет
            self.assertEqual(m.load_parents(db, CHAT)[30], {1, 2})


def list_ids(rows):
    return [r["user_id"] for r in rows]


# ── Прогон настоящих обработчиков команд через заглушку клиента ──

def make_user(uid, name):
    try:
        from telethon.tl.types import User
        if isinstance(User, type):
            return User(id=uid, first_name=name)
    except Exception:
        pass
    return SimpleNamespace(id=uid, first_name=name, username=None, bot=False)


class FakeClient:
    def __init__(self, users):
        self.handlers, self.users, self.sent = {}, users, []
        self.client = self

    def on(self, _builder):
        def deco(fn):
            self.handlers[fn.__name__] = fn
            return fn
        return deco

    async def get_entity(self, key):
        if isinstance(key, int):
            return self.users[key]
        for u in self.users.values():
            if u.first_name == key:
                return u
        raise KeyError(key)

    async def send_human_message(self, chat_id, text, **_kw):
        self.sent.append(text)


class FakeEvent:
    _n = 0

    def __init__(self, bot, sender, reply_to_user=None, arg=None, out=False):
        FakeEvent._n += 1
        self.client, self.chat_id, self.id = bot, CHAT, FakeEvent._n
        self.is_group, self.out = True, out
        self._sender, self._reply = sender, reply_to_user
        self.pattern_match = SimpleNamespace(
            group=lambda i: arg if i == 1 else None, groups=lambda: (arg, None))

    async def get_sender(self):
        return self._sender

    async def get_reply_message(self):
        if self._reply is None:
            return None
        user = self._reply
        return SimpleNamespace(get_sender=lambda: _coro(user))


async def _coro(value):
    return value


class Handlers(Base):
    def setUp(self):
        super().setUp()
        self.users = {i: make_user(i, f"U{i}") for i in range(1, 12)}
        self.bot = FakeClient(self.users)
        m.register_marriage(self.bot)
        self.give = mock.patch.object(m, "give_reputation", return_value=True).start()
        mock.patch.object(m, "reputation_balance", return_value=0.0).start()
        self.addCleanup(mock.patch.stopall)
        m._LAST_PROPOSAL.clear()
        # задержка считается от time.monotonic() (аптайм системы): в первую минуту после
        # загрузки она срабатывала бы сама по себе, поэтому в тестах её выключаем
        mock.patch.object(m, "PROPOSAL_COOLDOWN", 0).start()

    def run_cmd(self, name, uid, reply=None, **kw):
        async def go():
            ev = FakeEvent(self.bot, self.users[uid],
                           self.users[reply] if reply else None, **kw)
            await self.bot.handlers[name](ev)
        asyncio.run(go())
        return self.bot.sent[-1] if self.bot.sent else ""

    def become_orphan(self, uid):
        self.run_cmd("become_orphan", uid)
        return self.run_cmd("answer_yes", uid)

    def marry(self, a, b):
        with m.session() as db:
            m.create_marriage(db, CHAT, a, b, False)

    def test_full_flow(self):
        self.marry(1, 2)
        # 1. /сирота → подтверждение → приют
        ask = self.run_cmd("become_orphan", 5)
        self.assertIn("хочешь стать сиротой", ask)
        with m.session() as db:
            self.assertFalse(m.in_shelter(db, CHAT, 5))        # до подтверждения статуса нет
        done = self.run_cmd("answer_yes", 5)
        self.assertIn("поступил", done)
        with m.session() as db:
            self.assertTrue(m.in_shelter(db, CHAT, 5))
        self.assertIn("ПРИЮТ (1)", self.run_cmd("shelter_list", 6))
        self.assertIn("уже в приюте", self.run_cmd("become_orphan", 5))
        # 2. сирота не может ни предлагать брак, ни принимать
        self.assertIn("в приюте", self.run_cmd("propose_marriage", 5, reply=6))
        self.assertIn("в приюте", self.run_cmd("propose_marriage", 6, reply=5))
        # принудительный брак тоже закрыт
        self.assertIn("в приюте", self.run_cmd("force_marry", 6, reply=5, arg="U6", out=True))
        with m.session() as db:
            self.assertIsNone(m.spouse_of(db, CHAT, 5))
        # 3. пара усыновляет сироту без его согласия: нужны /да обоих супругов
        ask = self.run_cmd("propose_adoption", 1, reply=5)
        self.assertIn("из приюта", ask)
        self.assertIn("не требуется", ask)
        self.assertIn("Ждём", self.run_cmd("answer_yes", 1))
        res = self.run_cmd("answer_yes", 2)
        self.assertIn("усыновила", res)
        self.assertIn("Бонус", res)
        with m.session() as db:                                 # 4
            self.assertEqual(m.load_parents(db, CHAT)[5], {1, 2})
            self.assertFalse(m.in_shelter(db, CHAT, 5))
        self.assertEqual(sorted(c.args[1] for c in self.give.call_args_list), [1, 2])   # 5
        self.assertTrue(all(c.args[2] == m.SHELTER_BONUS for c in self.give.call_args_list))
        # 8. после усыновления снова стать сиротой нельзя
        self.assertIn("родители", self.run_cmd("become_orphan", 5))
        self.assertIn("усыновили", self.run_cmd("stop_being_orphan", 5))
        # родительство брак не запрещает
        self.assertIn("делает предложение", self.run_cmd("propose_marriage", 5, reply=6))

    def test_leave_restores_marriage_and_cancels_old_offer(self):  # 6 и 11
        self.marry(1, 2)
        self.become_orphan(5)
        self.run_cmd("propose_adoption", 1, reply=5)           # предложение висит
        self.assertTrue(m._PENDING)
        self.run_cmd("stop_being_orphan", 5)
        self.assertIn("вышел", self.run_cmd("answer_yes", 5))
        self.assertEqual(
            [p.kind for p in m._PENDING.values()], [])         # старая заявка аннулирована
        self.assertIn("Сейчас тебе никто", self.run_cmd("answer_yes", 1))
        with m.session() as db:
            self.assertFalse(m.in_shelter(db, CHAT, 5))
            self.assertNotIn(5, m.load_parents(db, CHAT))
        self.assertIn("делает предложение", self.run_cmd("propose_marriage", 5, reply=6))

    def test_stale_offer_object_is_rejected(self):  # 11 (если объект заявки пережил выход)
        self.marry(1, 2)
        self.become_orphan(5)
        self.run_cmd("propose_adoption", 1, reply=5)
        prop = next(iter(m._PENDING.values()))
        with m.session() as db:
            m.leave_shelter(db, CHAT, 5)
        m._PENDING[(CHAT, 1)] = prop                           # «старая кнопка»
        self.run_cmd("answer_yes", 1)
        res = self.run_cmd("answer_yes", 2)
        self.assertIn("не в приюте", res)
        with m.session() as db:
            self.assertNotIn(5, m.load_parents(db, CHAT))
        self.give.assert_not_called()

    def test_two_pairs_one_orphan(self):  # 10 на уровне команд
        self.marry(1, 2)
        self.marry(3, 4)
        self.become_orphan(5)
        self.run_cmd("propose_adoption", 1, reply=5)
        self.run_cmd("propose_adoption", 3, reply=5)
        self.run_cmd("answer_yes", 1)
        self.assertIn("усыновила", self.run_cmd("answer_yes", 2))
        # заявка второй пары аннулирована, даже если «да» придёт позже
        self.assertIn("Сейчас тебе никто", self.run_cmd("answer_yes", 3))
        with m.session() as db:
            self.assertEqual(m.load_parents(db, CHAT)[5], {1, 2})

    def test_ordinary_adoption_keeps_consent(self):  # 7
        self.marry(1, 2)
        ask = self.run_cmd("propose_adoption", 1, reply=7)
        self.assertNotIn("приюта", ask)
        with m.session() as db:
            self.assertNotIn(7, m.load_parents(db, CHAT))      # без согласия не усыновили
        res = self.run_cmd("answer_yes", 7)
        self.assertIn("приняла", res)
        self.assertNotIn("Бонус", res)
        with m.session() as db:
            self.assertEqual(m.load_parents(db, CHAT)[7], {1, 2})
        self.give.assert_not_called()

    def test_marriage_offer_voided_when_target_enters_shelter(self):
        self.run_cmd("propose_marriage", 6, reply=7)           # предложение 7-му
        self.assertTrue(m._PENDING)
        self.become_orphan(7)                                  # 7 уходит в приют
        self.assertEqual(list(m._PENDING.values()), [])
        self.assertIn("Сейчас тебе никто", self.run_cmd("answer_yes", 7))
        with m.session() as db:
            self.assertIsNone(m.spouse_of(db, CHAT, 7))

    def test_decline_keeps_status(self):
        self.run_cmd("become_orphan", 5)
        self.assertIn("передумал", self.run_cmd("answer_no", 5))
        with m.session() as db:
            self.assertFalse(m.in_shelter(db, CHAT, 5))

    def test_married_cannot_become_orphan(self):
        self.marry(1, 2)
        self.assertIn("в браке", self.run_cmd("become_orphan", 1))

    def test_orphan_with_children(self):  # 12
        self.marry(1, 2)
        with m.session() as db:
            m.create_adoption(db, CHAT, 1, 2, 3)
            m.end_marriage(db, CHAT, 1)
        self.assertIn("поступил", self.become_orphan(1))
        with m.session() as db:
            self.assertEqual(m.load_parents(db, CHAT)[3], {1, 2})


if __name__ == "__main__":
    unittest.main()
