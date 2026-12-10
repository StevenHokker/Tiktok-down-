import asyncio
import json
import random
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from tests import _stubs  # noqa: F401

ROOT = _stubs.ROOT

from fun_commands import court, court_lines as L  # noqa: E402


class Database(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads(
            (ROOT / "fun_commands/court_cases.json").read_text(encoding="utf-8"))

    def test_every_article_has_several_circumstances_and_sanctions(self):
        self.assertGreaterEqual(len(self.cases), 20)
        numbers = [c["number"] for c in self.cases]
        self.assertEqual(len(numbers), len(set(numbers)), "повторяющиеся статьи")
        for case in self.cases:
            self.assertTrue(case["title"], case["number"])
            self.assertGreaterEqual(len(case["circumstances"]), 3, case["number"])
            self.assertEqual(len(case["circumstances"]), len(set(case["circumstances"])))
            self.assertTrue(case["sanctions"], case["number"])

    def test_sanctions_are_well_formed_and_roll(self):
        for case in self.cases:
            for kind, spec in case["sanctions"].items():
                self.assertIn(kind, court._MIN, f"{case['number']}: {kind}")
                if isinstance(spec, list):
                    self.assertEqual(len(spec), 2)
                    self.assertLess(spec[0], spec[1])
            for severity in (0, 0.5, 1):
                text = court.roll_punishment(case["sanctions"], severity, soft=True)
                self.assertTrue(text.strip())

    def test_pick_case_avoids_recent_repeats(self):
        court._RECENT.clear()
        seen = [court.pick_case(7)[1] for _ in range(30)]
        self.assertEqual(len(seen), len(set(seen)))


class Lines(unittest.TestCase):
    def test_every_shout_has_lines_for_both_sides_and_outcomes(self):
        self.assertEqual(set(L.SHOUTS), set(L.LINES))
        self.assertEqual(len(L.SHOUTS), 9)
        for shout in L.SHOUTS:
            for side in ("prosecutor", "lawyer"):
                for outcome in ("ok", "fail"):
                    pool = L.LINES[shout][side][outcome]
                    self.assertGreaterEqual(len(pool), 3, (shout, side, outcome))
                    self.assertEqual(len(pool), len(set(pool)))
                    for line in pool:
                        leftover = re.sub(r"\{number\}", "", line.removeprefix(L.REACTIVE))
                        self.assertNotIn("{", leftover)
                        self.assertNotIn("}", leftover)

    def test_pools_for_jury_floor_and_verdicts_exist(self):
        for kind in ("crit_ok", "ok", "fail", "crit_fail"):
            self.assertTrue(L.JURY_HEADERS[kind])
            self.assertGreaterEqual(len(L.JURY_REACTIONS[kind]), 4)
        for side in ("prosecutor", "lawyer"):
            for outcome in ("ok", "fail"):
                self.assertTrue(L.LEAD_INS[(side, outcome)])
        self.assertTrue(L.FLOOR_PROSECUTOR and L.FLOOR_LAWYER)
        self.assertTrue(L.VERDICT_GUILTY and L.VERDICT_INNOCENT)


class Logic(unittest.TestCase):
    def make_trial(self):
        return court.Trial(chat_id=1, number="158")

    def test_prosecutor_never_answers_a_speech_that_did_not_happen(self):
        for outcome in (True, False):
            for _ in range(300):
                trial = self.make_trial()
                roll = court.Roll([12], 12, 0, 12, outcome)
                shout, lead, line = court.make_performance(trial, "prosecutor", roll, rnd=1)
                self.assertNotIn(L.REACTIVE, line)
                pool = [x.removeprefix(L.REACTIVE).replace("{number}", "158")
                        for x in L.LINES[shout]["prosecutor"]["ok" if outcome else "fail"]]
                self.assertIn(line, pool)
                original = [x for x in L.LINES[shout]["prosecutor"]["ok" if outcome else "fail"]
                            if x.removeprefix(L.REACTIVE).replace("{number}", "158") == line]
                self.assertFalse(original[0].startswith(L.REACTIVE))

    def test_lawyer_and_later_rounds_can_use_every_shout(self):
        seen = set()
        for _ in range(400):
            trial = self.make_trial()
            roll = court.Roll([15], 15, 0, 15, True)
            seen.add(court.make_performance(trial, "prosecutor", roll, rnd=2)[0])
        self.assertEqual(seen, set(L.SHOUTS))

    def test_shouts_and_lines_do_not_repeat_within_a_trial(self):
        for _ in range(100):
            trial = self.make_trial()
            roll = court.Roll([15], 15, 0, 15, True)
            shouts = [court.make_performance(trial, "lawyer", roll, rnd=r)[0] for r in (1, 2, 3)]
            self.assertEqual(len(set(shouts)), 3)
        self.assertTrue(L.REACTIVE.strip())


class Dice(unittest.TestCase):
    def test_natural_20_and_1_override_dc(self):
        with mock.patch.object(court.random, "randint", return_value=20):
            roll = court.roll_d20(25, -5)
        self.assertTrue(roll.success)
        self.assertEqual(roll.kind, "crit_ok")
        with mock.patch.object(court.random, "randint", return_value=1):
            roll = court.roll_d20(2, 5)
        self.assertFalse(roll.success)
        self.assertEqual(roll.kind, "crit_fail")

    def test_dc_and_modifier(self):
        with mock.patch.object(court.random, "randint", return_value=9):
            self.assertFalse(court.roll_d20(11).success)
            self.assertTrue(court.roll_d20(11, 2).success)

    def test_disadvantage_takes_worse(self):
        with mock.patch.object(court.random, "randint", side_effect=[17, 4]):
            roll = court.roll_d20(11, disadvantage=True)
        self.assertEqual(roll.natural, 4)
        self.assertFalse(roll.success)

    def test_momentum(self):
        crit_fail = court.Roll([1], 1, 0, 1, False)
        crit_ok = court.Roll([20], 20, 0, 20, True)
        plain = court.Roll([10], 10, 0, 10, False)
        self.assertEqual(court.momentum(None)[0], 0)
        self.assertEqual(court.momentum(crit_fail)[0], 2)
        self.assertEqual(court.momentum(crit_ok)[0], -2)
        self.assertEqual(court.momentum(plain)[0], 0)


def _rolls(*successes, totals=None):
    totals = totals or [15 if s else 5 for s in successes]
    return [court.Roll([t], t, 0, t, s) for s, t in zip(successes, totals)]


class Verdict(unittest.TestCase):
    def test_majority_of_successes_decides(self):
        for _ in range(200):
            r = court.tally(_rolls(True, True, False), _rolls(True, False, False))
            self.assertTrue(r["guilty"])
            self.assertGreater(r["guilty_votes"], court.JURY_SIZE // 2)
            r = court.tally(_rolls(False, False, True), _rolls(True, True, False))
            self.assertFalse(r["guilty"])
            self.assertLess(r["guilty_votes"], court.JURY_SIZE // 2)
            self.assertEqual(r["guilty_votes"] + r["innocent_votes"], court.JURY_SIZE)

    def test_tie_goes_to_higher_total(self):
        r = court.tally(_rolls(True, False, True, totals=[19, 3, 18]),
                        _rolls(False, True, True, totals=[4, 12, 13]))
        self.assertEqual(r["tiebreak"], "prosecutor")
        self.assertTrue(r["guilty"])

    def test_dead_heat_acquits(self):
        r = court.tally(_rolls(True, False, False, totals=[12, 5, 5]),
                        _rolls(True, False, False, totals=[12, 5, 5]))
        self.assertEqual(r["tiebreak"], "even")
        self.assertFalse(r["guilty"])
        self.assertEqual(r["guilty_votes"], court.JURY_SIZE // 2)

    def test_sweep_can_be_unanimous(self):
        votes = {court.tally(_rolls(True, True, True), _rolls(False, False, False))["guilty_votes"]
                 for _ in range(100)}
        self.assertEqual(votes, {court.JURY_SIZE})


class Punishment(unittest.TestCase):
    def test_severity_shifts_measure(self):
        sanctions = {"prison": [12, 120]}
        low = [court.roll_punishment(sanctions, 0.0) for _ in range(200)]
        high = [court.roll_punishment(sanctions, 1.0) for _ in range(200)]

        def months(text):
            years = re.search(r"(\d+) (?:год|года|лет)", text)
            rest = re.search(r"(\d+) мес", text)
            return (int(years.group(1)) * 12 if years else 0) + (int(rest.group(1)) if rest else 0)

        self.assertLess(sum(map(months, low)) / 200, sum(map(months, high)) / 200)
        self.assertTrue(all(12 <= months(t) <= 120 for t in low + high))

    def test_probation_text_only_for_prison_when_soft(self):
        self.assertIn("условно", court.roll_punishment({"prison": 24}, 0.5, soft=True))
        self.assertNotIn("условно", court.roll_punishment({"prison": 24}, 0.5, soft=False))
        self.assertNotIn("условно", court.roll_punishment({"fine": 80000}, 0.5, soft=True))


# ───────────── Прогон заседания на фейковом клиенте ─────────────

class FakeNewMessage:
    def __init__(self, pattern=None, **kwargs):
        self.pattern = re.compile(pattern)


class FakeClient:
    def __init__(self):
        self.handlers = []
        self.sent = []
        self.edits = []
        self.deleted = []

    def on(self, builder):
        def decorator(fn):
            self.handlers.append((builder.pattern, fn))
            return fn
        return decorator

    async def send_human_message(self, chat_id, text, **kwargs):
        msg = SimpleNamespace(id=1000 + len(self.sent), text=text,
                              reply_to=kwargs.get("reply_to"))
        self.sent.append(msg)
        return msg

    async def edit_message(self, chat_id, message_id, text, **kwargs):
        self.edits.append(SimpleNamespace(id=message_id, text=text))

    async def delete_messages(self, chat_id, ids):
        self.deleted.append(list(ids))

    async def get_entity(self, username):
        return USERS[username]


def user(uid, name, username=None):
    return SimpleNamespace(id=uid, first_name=name, username=username,
                           bot=False, deleted=False)


USERS = {"@ivan_petrov": user(1, "Иван", "ivan_petrov")}
CHAT = -100500


class FakeEvent:
    _ids = iter(range(1, 10 ** 6))

    def __init__(self, text, sender, reply=None):
        self.text = text
        self.id = next(FakeEvent._ids)
        self.chat_id = CHAT
        self.is_group = True
        self.sender = sender
        self.sender_id = sender.id
        self.reply = reply
        self.pattern_match = None

    async def get_sender(self):
        return self.sender

    async def get_reply_message(self):
        return self.reply


def make_reply(sender):
    msg = FakeEvent("привет", sender)
    return msg


class Session(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = FakeClient()
        patcher = mock.patch.object(court, "events", SimpleNamespace(NewMessage=FakeNewMessage))
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in (("RECRUIT_SECONDS", 0.3), ("TURN_SECONDS", 0.3)):
            p = mock.patch.object(court, name, value)
            p.start()
            self.addCleanup(p.stop)
        court.TRIALS.clear()
        court.register_court(self.client)
        self.accused = user(1, "Иван")
        self.prosecutor = user(2, "Пётр")
        self.lawyer = user(3, "Анна")

    async def dispatch(self, event):
        for pattern, fn in self.client.handlers:
            match = pattern.match(event.text)
            if match:
                event.pattern_match = match
                await fn(event)

    async def start_trial(self):
        event = FakeEvent("/суд", self.prosecutor, reply=make_reply(self.accused))
        return asyncio.create_task(self.dispatch(event))

    async def play_rolls(self, task, players):
        """Бросает кубик за того, чей сейчас ход, пока заседание не закончится."""
        while not task.done():
            trial = court.TRIALS.get(CHAT)
            if trial and trial.waiting:
                who = players.get(trial.waiting)
                if who is not None:
                    await self.dispatch(FakeEvent("/бросок", who))
            await asyncio.sleep(0.01)
        await task

    def texts(self):
        return "\n".join(m.text for m in self.client.sent)

    async def test_full_trial_with_two_players(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.play_rolls(task, {"prosecutor": self.prosecutor, "lawyer": self.lawyer})

        pings = [m for m in self.client.sent if "ваш ход" in m.text]
        self.assertEqual(len(pings), 6)
        self.assertEqual(sum("РАУНД 1 из 3" in m.text for m in pings), 2)
        self.assertEqual(sum("РАУНД 3 из 3" in m.text for m in pings), 2)
        # прокурор всегда говорит первым в каждом раунде
        self.assertIn("🔴", pings[0].text)
        self.assertIn("🔵", pings[1].text)

        # карточка дела она же протокол: все шесть ходов в одном сообщении
        protocol = self.client.edits[-1].text
        for rnd in (1, 2, 3):
            self.assertEqual(protocol.count(f"<b>Р{rnd}</b>"), 2)
        self.assertIn("ПРОТОКОЛ ЗАСЕДАНИЯ", protocol)
        self.assertIn("Пётр", protocol)    # роли видны в карточке
        self.assertIn("Анна", protocol)
        self.assertEqual(self.client.edits[-1].id, self.client.sent[0].id)

        # вердикт приходит отдельным сообщением
        verdict = self.client.sent[-1].text
        self.assertIn("ГОЛОСА ПРИСЯЖНЫХ", verdict)
        self.assertTrue("ВИНОВЕН." in verdict or "ОПРАВДАН." in verdict)
        self.assertEqual(("НАКАЗАНИЕ" in verdict), ("ВИНОВЕН." in verdict))

        # от суда остаются карточка и вердикт, приглашения удалены
        deleted = [i for batch in self.client.deleted for i in batch]
        self.assertNotIn(self.client.sent[0].id, deleted, "карточку дела удалять нельзя")
        self.assertNotIn(self.client.sent[-1].id, deleted, "вердикт удалять нельзя")
        self.assertEqual(sorted(deleted), sorted(m.id for m in pings))
        self.assertEqual(len(court.TRIALS), 0)

    async def test_round_messages_are_deleted_when_next_round_starts(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
        seen_at_round_2 = None
        while not task.done():
            trial = court.TRIALS.get(CHAT)
            if trial and trial.waiting:
                if trial.round == 2 and trial.waiting == "prosecutor" and seen_at_round_2 is None:
                    seen_at_round_2 = [i for b in self.client.deleted for i in b]
                who = self.prosecutor if trial.waiting == "prosecutor" else self.lawyer
                await self.dispatch(FakeEvent("/бросок", who))
            await asyncio.sleep(0.01)
        await task
        # к началу 2-го раунда сообщения 1-го уже удалены, а 2-й ещё нет
        self.assertTrue(seen_at_round_2)
        round2_msg = self.client.sent[3].id
        self.assertNotIn(round2_msg, seen_at_round_2)

    async def test_cleanup_can_be_switched_off(self):
        with mock.patch.object(court, "CLEANUP", False):
            task = await self.start_trial()
            await asyncio.sleep(0.05)
            await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
            await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
            await self.play_rolls(task, {"prosecutor": self.prosecutor, "lawyer": self.lawyer})
        self.assertEqual(self.client.deleted, [])

    async def test_player_commands_are_never_deleted(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        commands = [FakeEvent("/суд прокурор", self.prosecutor),
                    FakeEvent("/суд адвокат", self.lawyer)]
        for command in commands:
            await self.dispatch(command)
        await self.play_rolls(task, {"prosecutor": self.prosecutor, "lawyer": self.lawyer})
        deleted = [i for batch in self.client.deleted for i in batch]
        self.assertTrue(all(i >= 1000 for i in deleted), "удалены не только сообщения бота")

    async def test_first_to_claim_gets_the_role(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        late = user(9, "Опоздавший")
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.dispatch(FakeEvent("/суд прокурор", late))
        await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
        trial = court.TRIALS[CHAT]
        self.assertEqual(trial.players["prosecutor"].id, 2)
        self.assertEqual(trial.players["lawyer"].id, 3)
        await self.play_rolls(task, {"prosecutor": self.prosecutor, "lawyer": self.lawyer})
        self.assertTrue(any(
            phrase in self.texts() for phrase in L.ROLE_TAKEN
        ), "опоздавшему не сообщили, что роль занята")

    async def test_accused_cannot_take_any_role_and_nobody_holds_both(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд прокурор", self.accused))
        await self.dispatch(FakeEvent("/суд адвокат", self.accused))
        trial = court.TRIALS[CHAT]
        self.assertIsNone(trial.players["prosecutor"])
        self.assertIsNone(trial.players["lawyer"])
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.dispatch(FakeEvent("/суд адвокат", self.prosecutor))
        self.assertIsNone(trial.players["lawyer"])
        await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
        await self.play_rolls(task, {"prosecutor": self.prosecutor, "lawyer": self.lawyer})

    async def test_wrong_player_cannot_roll(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
        for _ in range(200):
            await asyncio.sleep(0.005)
            trial = court.TRIALS[CHAT]
            if trial.waiting == "prosecutor":
                break
        await self.dispatch(FakeEvent("/бросок", self.lawyer))   # не его очередь
        self.assertEqual(court.TRIALS[CHAT].waiting, "prosecutor")
        self.assertIn("не ваша очередь", self.texts())
        await self.play_rolls(task, {"prosecutor": self.prosecutor, "lawyer": self.lawyer})

    async def test_missing_lawyer_is_replaced_by_duty_lawyer(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.play_rolls(task, {"prosecutor": self.prosecutor})
        protocol = self.client.edits[-1].text
        self.assertIn("Дежурный адвокат", protocol)
        self.assertEqual(protocol.count("<b>Р"), 6)

    async def test_idle_player_gets_disadvantage_roll(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
        await task  # никто не бросает
        protocol = self.client.edits[-1].text
        self.assertEqual(protocol.count("время вышло"), 6)
        self.assertIn("ГОЛОСА ПРИСЯЖНЫХ", self.texts())

    async def test_nobody_comes_case_is_dismissed(self):
        task = await self.start_trial()
        await task
        self.assertTrue(any(m.text.startswith("🚪") for m in self.client.sent))
        self.assertEqual(len(court.TRIALS), 0)

    async def test_second_trial_is_refused_while_first_runs(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        other = FakeEvent("/суд", self.lawyer, reply=make_reply(self.accused))
        await self.dispatch(other)
        self.assertIn("уже идёт заседание", self.texts())
        await task

    async def test_role_commands_ignored_without_trial(self):
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.dispatch(FakeEvent("/бросок", self.prosecutor))
        self.assertEqual(self.client.sent, [])

    async def test_accused_by_username(self):
        event = FakeEvent("/суд @ivan_petrov", self.prosecutor)
        task = asyncio.create_task(self.dispatch(event))
        await asyncio.sleep(0.05)
        self.assertEqual(court.TRIALS[CHAT].accused.id, 1)
        await task


class Arguments(unittest.TestCase):
    """/бросок <аргумент>: выкрики, бонус, протокол."""

    def make_trial(self):
        return court.Trial(chat_id=1, number="158")

    def test_shout_is_parsed_only_at_the_start_with_exclamation(self):
        self.assertEqual(court.parse_roll_text("Objection! Свидетель путает даты"),
                         ("Objection!", "Свидетель путает даты"))
        self.assertEqual(court.parse_roll_text("hold it!   Подсудимый кивнул"),
                         ("Hold it!", "Подсудимый кивнул"))
        self.assertEqual(court.parse_roll_text("Протестую! Это домыслы"),
                         ("Objection!", "Это домыслы"))
        self.assertEqual(court.parse_roll_text("OBJECTION"), ("Objection!", ""))
        # без «!» и не одним словом это обычный текст
        shout, text = court.parse_roll_text("Тишина в зале была подозрительной")
        self.assertIsNone(shout)
        self.assertEqual(text, "Тишина в зале была подозрительной")
        self.assertEqual(court.parse_roll_text(""), (None, ""))
        self.assertEqual(court.parse_roll_text(None), (None, ""))

    def test_every_parsed_shout_exists_in_lines(self):
        for shout in court.SHOUT_KEYS.values():
            self.assertIn(shout, L.SHOUTS)

    def test_text_is_cleaned_and_trimmed(self):
        shout, text = court.parse_roll_text("a\u200bб\nв   " + "ж" * 400)
        self.assertNotIn("\u200b", text)
        self.assertNotIn("\n", text)
        self.assertLessEqual(len(text), court.ARG_MAX_LEN)

    def test_argument_bonus_rules(self):
        trial = self.make_trial()
        good = "Камера показывает только руку, а лица на записи нет"
        self.assertEqual(court.argument_bonus(trial, good), (court.ARG_BONUS, ""))
        # повтор (с другим регистром и знаками) бонуса не даёт
        self.assertEqual(court.argument_bonus(trial, good.upper() + "!!!"), (0, "repeat"))
        self.assertEqual(court.argument_bonus(trial, "Это были мои крошки"), (0, "short"))
        self.assertEqual(court.argument_bonus(trial, "а" * 40), (0, "short"))
        self.assertEqual(court.argument_bonus(trial, "да да да да да да да да да"), (0, "short"))
        self.assertEqual(court.argument_bonus(trial, ""), (0, ""))

    def test_contextual_shouts(self):
        ok = court.Roll([12], 12, 0, 12, True)
        bad = court.Roll([5], 5, 0, 5, False)
        crit = court.Roll([20], 20, 0, 20, True)
        blunder = court.Roll([1], 1, 0, 1, False)
        pick = court.contextual_shout
        self.assertEqual(pick("prosecutor", crit, 2, bad), "Take that!")
        self.assertEqual(pick("lawyer", ok, 2, blunder), "Shut up!")
        self.assertEqual(pick("prosecutor", ok, 3, bad), "Eureka!")
        self.assertEqual(pick("lawyer", bad, 1, ok), "Not so fast!")
        self.assertEqual(pick("prosecutor", bad, 1, None), "Hold it!")
        self.assertEqual(pick("prosecutor", ok, 2, bad), "Gotcha!")
        self.assertEqual(pick("prosecutor", bad, 2, ok), "Objection!")
        self.assertIsNone(pick("prosecutor", ok, 2, None))

    def test_performance_uses_context_and_player_choices(self):
        trial = self.make_trial()
        crit = court.Roll([20], 20, 0, 20, True)
        self.assertEqual(court.make_performance(trial, "lawyer", crit, 2)[0], "Take that!")
        # выкрик игрока важнее контекста, текст игрока заменяет реплику бота
        trial = self.make_trial()
        shout, lead, line = court.make_performance(
            trial, "lawyer", crit, 2, forced_shout="Objection!", custom_line="Свой довод")
        self.assertEqual((shout, line), ("Objection!", "Свой довод"))
        self.assertTrue(lead)

    def test_judge_answers_only_objections(self):
        ok = court.Roll([15], 15, 0, 15, True)
        bad = court.Roll([3], 3, 0, 3, False)
        self.assertIn(court.judge_reaction("Objection!", ok), court.JUDGE_OBJECTION["ok"])
        self.assertIn(court.judge_reaction("Objection!", bad), court.JUDGE_OBJECTION["fail"])
        self.assertEqual(court.judge_reaction("Hold it!", ok), "")
        for text in court.JUDGE_OBJECTION["ok"]:
            self.assertIn("принят", text)
        for text in court.JUDGE_OBJECTION["fail"]:
            self.assertIn("отклонён", text)

    def test_max_modifier_is_four(self):
        trial = self.make_trial()
        trial.dc = 11
        trial.case = {"title": "t", "number": "158"}
        trial.players = {"prosecutor": None, "lawyer": None}
        text = "Камера показывает только руку, а лица на записи нет"
        prev = court.Roll([1], 1, 0, 1, False)
        roll = court.resolve_turn(trial, "lawyer", 2, prev, False, text)
        self.assertEqual(roll.mod, 4)
        self.assertEqual([m for m in trial.log[-1].mods], [("аргумент", 2), ("зал", 2)])

    def test_protocol_fits_one_message_even_with_long_texts(self):
        trial = court.Trial(chat_id=1, number="158", dc=11)
        trial.accused = user(1, "Иван")
        trial.case = {"title": "Заголовок " * 30, "number": "158"}
        trial.circumstance = "Обстоятельство. " * 25
        trial.players = {"prosecutor": user(2, "Пётр"), "lawyer": user(3, "Анна")}
        trial.opening = ["🔔 " + random.choice(L.OPENING)]
        for i in range(6):
            side = "prosecutor" if i % 2 == 0 else "lawyer"
            raw = f"Objection! довод {i} " + "очень длинный аргумент " * 30
            court.resolve_turn(trial, side, i // 2 + 1, None, False, raw)
        text = court.card_text(trial, recruiting=False)
        self.assertLessEqual(len(text), 4096)
        self.assertEqual(text.count("<b>Р"), 6)
        self.assertEqual(text.count("<b>"), text.count("</b>"))


class ArgumentSession(Session):
    """Игроки пишут текст после /бросок: он попадает в протокол."""

    async def play_with_text(self, task, players, texts):
        while not task.done():
            trial = court.TRIALS.get(CHAT)
            if trial and trial.waiting:
                who = players[trial.waiting]
                text = texts(trial.waiting, trial.round)
                await self.dispatch(FakeEvent(f"/бросок {text}".strip(), who))
            await asyncio.sleep(0.01)
        await task

    async def run_with_texts(self, texts):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))
        await self.play_with_text(
            task, {"prosecutor": self.prosecutor, "lawyer": self.lawyer}, texts)
        return self.client.edits[-1].text

    async def test_player_arguments_land_in_protocol_with_bonus(self):
        def texts(side, rnd):
            return f"Довод номер {rnd} стороны {side} звучит совершенно убедительно"
        protocol = await self.run_with_texts(texts)
        for rnd in (1, 2, 3):
            for side in ("prosecutor", "lawyer"):
                self.assertIn(f"Довод номер {rnd} стороны {side} звучит", protocol)
        self.assertEqual(protocol.count("аргумент +2"), 6)
        self.assertNotIn("время вышло", protocol)

    async def test_player_shout_and_judge_reaction(self):
        def texts(side, rnd):
            if side == "prosecutor" and rnd == 1:
                return "Objection! Свидетель путает даты и время визита"
            return ""
        protocol = await self.run_with_texts(texts)
        self.assertIn("«OBJECTION!»", protocol)
        self.assertIn("Свидетель путает даты и время визита", protocol)
        self.assertTrue(
            any(x in protocol for x in court.JUDGE_OBJECTION["ok"] + court.JUDGE_OBJECTION["fail"]))

    async def test_short_text_is_shown_but_gives_no_bonus(self):
        protocol = await self.run_with_texts(lambda side, rnd: "Это домыслы")
        self.assertEqual(protocol.count("Это домыслы"), 6)
        self.assertEqual(protocol.count("аргумент +2"), 0)
        self.assertEqual(protocol.count("аргумент слабоват, бонуса нет"), 6)

    async def test_copying_the_same_argument_gives_bonus_only_once(self):
        text = "Камера показывает только руку, а лица на записи нет"
        protocol = await self.run_with_texts(lambda side, rnd: text)
        self.assertEqual(protocol.count("аргумент +2"), 1)
        self.assertEqual(protocol.count("такой довод уже звучал, бонуса нет"), 5)

    async def test_bare_roll_still_works_with_bot_lines(self):
        protocol = await self.run_with_texts(lambda side, rnd: "")
        self.assertEqual(protocol.count("<b>Р"), 6)
        self.assertNotIn("бонуса нет", protocol)
        self.assertNotIn("аргумент +2", protocol)



class MainRights(unittest.TestCase):
    """/суд прокурор и /суд адвокат пропускаются для всех, /суд остаётся ограниченным."""

    def test_main_exempts_only_role_subcommands(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn('PUBLIC_SUBCOMMANDS = {"/суд": {"прокурор", "адвокат"}}', source)
        self.assertIn("and not is_public_subcommand(command, parts)", source)
        self.assertIn('"/бросок"', source)
        self.assertIn('"/суд",\n    "/апокалипсис"', source)  # /суд всё ещё в RESTRICTED_COMMANDS


if __name__ == "__main__":
    unittest.main()
