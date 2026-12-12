"""Веб-слой: права, свидетели через Telethon, оба круга допроса, лидеры присяжных."""
import asyncio, hashlib, unittest
from unittest import mock

from tests import _stubs  # noqa: F401
from tests.test_court import DEF, LAW, LEAD1, LEAD2, PROS, Game
from fun_commands import court as C, court_engine as E, court_web as W

WIT = {"id": 900, "name": "Свидетель"}
OUT = {"id": 901, "name": "Зритель"}
code = lambda s: hashlib.sha256(s.encode()).hexdigest()[:12].upper()


class Web(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.users = {"p": PROS, "l": LAW, "d": DEF, "w": WIT, "o": OUT, "a": LEAD1, "b": LEAD2}
        db = {"_bind": {code(k): v for k, v in self.users.items()}}
        for patch in (mock.patch.object(W, "DB", db), mock.patch.object(W, "save", lambda: None),
                      mock.patch.object(C, "resolve_user", mock.AsyncMock(return_value=dict(WIT, bot=False)))):
            patch.start(); self.addCleanup(patch.stop)

    def send(self, who, verb, arg="", dice=12, cid=""):
        g = self.g
        g.rng.queue = [dice] * 3
        session = mock.Mock(trial=g.t, lock=asyncio.Lock())

        async def deliver(*_):
            g.drain()
        with mock.patch.object(W, "random", g.rng), mock.patch.object(W.time, "time", lambda: g.now):
            asyncio.run(W.web_command(None, session, {"s": who, "v": verb, "a": arg, "id": cid}, deliver))

    def view(self, who):
        return W.state(self.g.t)["players"][code(who)]

    def verbs(self, who):
        return {a["v"] for a in self.view(who)["acts"]} - {"улика", "противоречие"}

    def test_witness_invite_and_both_cross_circles(self):
        g = self.g
        g.to_round(3)
        self.assertEqual(self.verbs("p"), {"свидетель", "без"})
        self.send("p", "свидетель", "@witness")
        C.resolve_user.assert_awaited_once()
        self.assertEqual(self.view("w")["role"], "invited_witness")
        self.assertEqual(self.verbs("w"), {"принять", "отказаться"})
        self.send("w", "принять")
        self.send("l", "без", "свидетеля")
        self.send("w", "показание", "Я всё видел.")
        for lead, other, target, third in (("p", "l", "d", "возражение"), ("l", "p", "w", "допрос")):
            self.assertEqual(self.verbs(lead), {"допрос"})
            self.assertEqual(self.verbs(other), set())
            self.send(lead, "допрос", "Где вы были?")
            self.assertEqual(self.verbs(target), {"ответ"})
            self.send(target, "ответ", "Дома.")
            self.assertEqual(self.verbs(other), {"возражение", "допрос", "пропустить"})
            self.send(other, third, "Наводящий вопрос.")
            answering = lead if third == "возражение" else target
            self.assertEqual(W.state(g.t)["mode"], "defend" if third == "возражение" else "answer")
            self.assertEqual(self.verbs(answering), {"ответ"})
            self.send(answering, "ответ", "Отвечаю.")
        self.assertEqual(g.t.rnd, 4)

    def test_only_two_leaders_play(self):
        g = self.g
        g.to_deliberation(leaders=False)
        g.t.leaders = {"obv": LEAD1, "def": LEAD2}
        g.t.phase = "deliberation"
        self.assertEqual(self.view("o"), {"role": "spectator", "acts": [], "voted": False, "ack": None})
        self.assertEqual(self.view("a")["role"], "leader_obv")
        self.assertIn("убедить", self.verbs("a"))
        self.assertEqual(self.verbs("p"), set())
        self.assertEqual(W.state(g.t)["jurors"], 7)

    def test_rejection_and_repeat(self):
        g = self.g
        d = W.room(g.t)
        self.send("o", "обвинение", "речь", cid="x")
        self.assertTrue(d["ack"][code("o")]["err"])
        self.send("p", "улика", "нож", cid="y")
        self.send("p", "улика", "нож", cid="y")
        self.assertEqual(len(g.t.evidence), 1)
        self.assertEqual({k for p in W.state(g.t)["players"].values() for k in p}, {"role", "acts", "voted", "ack"})
