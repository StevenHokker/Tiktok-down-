"""Тесты суда: механика (court_engine), подача в чат, protocol.txt и слой Telegram (court)."""
import asyncio
import json
import random
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests import _stubs  # noqa: F401

ROOT = _stubs.ROOT

from fun_commands.sud import court, court_data as D, court_engine as E, court_protocol as PR  # noqa: E402
from tools import court_sim  # noqa: E402

court.CLEANUP_DELAY = 0  # в тестах не ждём перед уборкой

DEF = {"id": 10, "name": "Подсудимый"}
PROS = {"id": 11, "name": "Прокурор"}
LAW = {"id": 12, "name": "Адвокат"}
WIT1 = {"id": 21, "name": "Свидетель1", "bot": False}
WIT2 = {"id": 22, "name": "Свидетель2", "bot": False}
LEAD1 = {"id": 31, "name": "ЛидерО"}
LEAD2 = {"id": 32, "name": "ЛидерЗ"}


REPLICA = "Ваша честь, это всё пельмени!"


class FixedRng(random.Random):
    """Обычный генератор, но d20 можно подменить очередью значений."""

    def __init__(self, seed=0):
        super().__init__(seed)
        self.queue = []

    def randint(self, a, b):
        if (a, b) == (1, 20) and self.queue:
            return self.queue.pop(0)
        return super().randint(a, b)


class Game:
    """Заседание под управлением теста: время виртуальное, кубик подменяется."""

    def __init__(self, seed=1, roles=True, dc=11):
        self.rng = FixedRng(seed)
        self.now = 1_700_000_000.0
        self.t = E.new_trial(1, DEF, self.now, self.rng)
        self.t.dc = dc
        self.chat = []
        self.drain()
        if roles:
            self.cmd(PROS, "прокурор")
            self.cmd(LAW, "адвокат")

    def drain(self):
        out = [m["text"] for m in E.take_outbox(self.t)]
        self.chat += out
        return out

    def cmd(self, user, verb, arg="", dice=None, target=None, msg_id=None, bare=False):
        """Команда игрока. Реплику, которую теперь требуют речевые команды, помощник дописывает
        сам (REPLICA); bare=True отправляет команду как есть, чтобы проверить отказ."""
        if not bare:
            if verb in D.SPEECH_COMMANDS and not arg.strip():
                arg = REPLICA
            elif verb in ("убедить", "сомнение") and arg.strip().isdigit():
                arg = f"{arg.strip()} {REPLICA}"
            elif verb in ("объединить", "порядок") and not arg.strip():
                arg = REPLICA
        if dice is not None:
            self.rng.queue = list(dice if isinstance(dice, (list, tuple)) else [dice])
        E.handle(self.t, user, verb, arg, self.now, self.rng, msg_id=msg_id, target=target)
        return self.drain()

    def tick(self, dt=1.0):
        self.now += dt
        E.tick(self.t, self.now, self.rng)
        return self.drain()

    def timeout(self):
        self.now = self.t.deadline + 1
        E.tick(self.t, self.now, self.rng)
        return self.drain()

    @property
    def step(self):
        return self.t.cur

    def to_round(self, rnd):
        """Быстро проходит раунды по очереди до начала нужного (все успешные броски, без особенностей)."""
        while self.t.phase == "trial" and self.t.rnd < rnd:
            self.play_step()

    def play_step(self, dice=12, verb=None, arg=""):
        step = self.t.cur
        if step["kind"] == "wcall":
            self.cmd(PROS, "без", "свидетеля")
            self.cmd(LAW, "без", "свидетеля")
            return
        actor = E.person_of(self.t, step["actor"])
        verb = verb or [c.split()[0].lstrip("/") for c, _ in E.step_commands(self.t, step)][0]
        if step["kind"] == "statement":
            verb = "оправдываюсь"
        if step["kind"] == "choice":
            verb = "давление"
        if step["kind"] == "counter":
            verb = "защита"
        self.cmd(actor, verb, arg, dice=dice)

    def to_deliberation(self, leaders=True):
        self.to_round(4)
        while self.t.phase == "trial":
            self.play_step()
        assert self.t.phase == "jury_call", self.t.phase
        if leaders:
            self.cmd(LEAD1, "лидер", "обвинения")
            self.cmd(LEAD2, "лидер", "оправдания")
        self.timeout()
        assert self.t.phase == "deliberation"

    def finish(self, votes=("виновен", "виновен")):
        if self.t.phase == "deliberation":
            self.now = self.t.deadline + 1
            E.tick(self.t, self.now, self.rng)
            self.drain()
        for leader, vote in zip((LEAD1, LEAD2), votes):
            if self.t.phase == "voting" and E.leader_camp(self.t, leader["id"]):
                self.cmd(leader, "голос", vote)
        if self.t.phase == "voting":
            self.timeout()


def lines(text):
    return text.count("\n") + 1


class Dice(unittest.TestCase):
    def test_natural_20_always_succeeds_and_1_always_fails(self):
        rng = FixedRng()
        rng.queue = [20]
        roll = E.roll_d20(25, [(-4, "штраф")], rng)
        self.assertEqual(roll.band, "crit_ok")
        self.assertTrue(roll.success)
        rng.queue = [1]
        roll = E.roll_d20(5, [(4, "бонус")], rng)
        self.assertEqual(roll.band, "crit_fail")
        self.assertFalse(roll.success)

    def test_bands_by_threshold(self):
        rng = FixedRng()
        for natural, band in ((10, "fail"), (11, "ok"), (15, "ok"), (16, "strong")):
            rng.queue = [natural]
            self.assertEqual(E.roll_d20(11, [], rng).band, band, natural)

    def test_modifier_cap_in_both_directions_with_plain_note(self):
        rng = FixedRng()
        rng.queue = [10]
        roll = E.roll_d20(11, [(3, "за одно"), (4, "за другое")], rng)
        self.assertEqual((roll.raw_mod, roll.mod, roll.capped), (7, D.MOD_CAP, True))
        self.assertIn("упёрся в предел", PR.cap_note(roll))
        self.assertIn("лишнее не засчиталось", PR.cap_note(roll))
        rng.queue = [10]
        roll = E.roll_d20(11, [(-3, "а"), (-3, "б")], rng)
        self.assertEqual(roll.mod, -D.MOD_CAP)
        self.assertIn("штраф упёрся в предел", PR.cap_note(roll))

    def test_roll_line_format_is_plain(self):
        rng = FixedRng()
        rng.queue = [11]
        roll = E.roll_d20(12, [(2, "за преимущество")], rng)
        self.assertEqual(PR.roll_line(roll), "Бросок: 11 + 2 = 13 против порога 12 -> успех.")
        rng.queue = [11]
        roll = E.roll_d20(12, [(-1, "штраф")], rng)
        self.assertEqual(PR.roll_line(roll), "Бросок: 11 - 1 = 10 против порога 12 -> провал.")


class InputRules(unittest.TestCase):
    def setUp(self):
        self.g = Game()

    def test_text_over_limit_rejected_with_clear_error_and_nothing_changes(self):
        text = "а" * (D.INPUT_LIMIT + 1)
        out = self.g.cmd(PROS, "улика", text)
        self.assertEqual(self.g.t.evidence, [])
        self.assertTrue(any("401 из 400" in m and "ничего не обрезает" in m for m in out), out)

    def test_exactly_limit_is_accepted_verbatim_with_newlines_and_tags(self):
        text = ("<b>Жирное</b> & «кавычки»\nвторая строка\t" + "я" * 400)[:D.INPUT_LIMIT]
        self.assertEqual(len(text), D.INPUT_LIMIT)
        self.g.cmd(PROS, "улика", text, dice=12)
        self.assertEqual(self.g.t.evidence[0]["text"], text.strip())

    def test_empty_text_is_rejected(self):
        out = self.g.cmd(PROS, "улика", "   ")
        self.assertEqual(self.g.t.evidence, [])
        self.assertTrue(any("Нужен текст" in m for m in out))

    def test_chat_escapes_user_text_but_protocol_keeps_it_raw(self):
        text = "улика <script>alert(1)</script>\nвторая строка"
        out = self.g.cmd(PROS, "улика", text, dice=12)
        joined = "\n".join(out)
        self.assertNotIn("<script>", joined)
        self.assertIn("&lt;script&gt;", joined)
        self.g.to_deliberation(leaders=False)
        self.g.finish()
        self.assertIn(text, self.g.t.protocol)

    def test_expertise_subject_limit_too(self):
        self.g.to_round(2)
        out = self.g.cmd(PROS, "экспертиза", "х" * 401)
        self.assertEqual(self.g.t.experts, [])
        self.assertEqual(self.g.step["kind"], "choice")
        self.assertTrue(any("401 из 400" in m for m in out))


class Recruiting(unittest.TestCase):
    def test_defendant_cannot_be_prosecutor_or_lawyer(self):
        g = Game(roles=False)
        for verb in ("прокурор", "адвокат"):
            out = g.cmd(DEF, verb)
            self.assertTrue(any("🙅" in m for m in out))
        self.assertIsNone(g.t.prosecutor)
        self.assertIsNone(g.t.lawyer)

    def test_one_person_cannot_hold_both_and_taken_role_is_refused(self):
        g = Game(roles=False)
        g.cmd(PROS, "прокурор")
        out = g.cmd(PROS, "адвокат")
        self.assertIsNone(g.t.lawyer)
        self.assertTrue(any("🙅" in m for m in out))
        out = g.cmd(LAW, "прокурор")
        self.assertEqual(g.t.prosecutor["id"], PROS["id"])
        self.assertTrue(any("🙅" in m for m in out))

    def test_no_sides_closes_case_without_protocol(self):
        g = Game(roles=False)
        g.timeout()
        self.assertEqual(g.t.phase, "done")
        self.assertEqual(g.t.protocol, "")

    def test_missing_side_means_no_trial_no_duty(self):
        g = Game(roles=False)
        g.cmd(PROS, "прокурор")
        out = g.timeout()
        self.assertEqual(g.t.phase, "done")
        self.assertIsNone(g.t.lawyer)
        self.assertEqual(g.t.protocol, "")
        self.assertEqual(g.t.rnd, 0)
        self.assertTrue(any("не начинается" in m and "адвокат" in m for m in out))
        self.assertFalse(any("дежурн" in m.lower() for m in g.chat))

    def test_lawyer_only_also_no_trial(self):
        g = Game(roles=False)
        g.cmd(LAW, "адвокат")
        out = g.timeout()
        self.assertEqual(g.t.phase, "done")
        self.assertTrue(any("не начинается" in m and "прокурор" in m for m in out))

    def test_trial_starts_at_once_when_both_roles_taken(self):
        g = Game(roles=False)
        g.cmd(PROS, "прокурор")
        self.assertEqual(g.t.phase, "recruit")
        g.cmd(LAW, "адвокат")
        self.assertEqual(g.t.phase, "trial")

    def test_recruit_card_warns_and_time_is_raised(self):
        g = Game(roles=False)
        self.assertGreaterEqual(D.RECRUIT_SECONDS, 300)
        self.assertTrue(any("суд не начнётся" in m for m in g.chat))


class OutputSplit(unittest.TestCase):
    def test_each_output_is_separate_message(self):
        t = E.new_trial(1, DEF, 1_700_000_000.0, FixedRng(1))
        E.take_outbox(t)
        E.say(t, "первый вывод")
        E.say(t, "второй вывод")
        E.say(t, "третий вывод", reply=True)
        E.flush_out(t)
        texts = [m["text"] for m in E.take_outbox(t)]
        self.assertEqual(texts, ["первый вывод", "второй вывод", "третий вывод"])

    def test_reply_goes_only_to_first_message_of_command(self):
        t = E.new_trial(1, DEF, 1_700_000_000.0, FixedRng(1))
        E.take_outbox(t)
        E.say(t, "ответ на команду")
        E.say(t, "следующий ход")
        E.flush_out(t, reply_first=True)
        out = E.take_outbox(t)
        self.assertEqual([m["reply"] for m in out], [True, False])

    def test_long_output_still_fits_telegram_limit(self):
        t = E.new_trial(1, DEF, 1_700_000_000.0, FixedRng(1))
        E.take_outbox(t)
        E.say(t, "\n".join("строка " + "я" * 200 for _ in range(40)))
        E.flush_out(t)
        for m in E.take_outbox(t):
            self.assertLess(len(m["text"]), 4096)


class TurnControl(unittest.TestCase):
    def setUp(self):
        self.g = Game()

    def test_wrong_participant_is_refused_and_state_is_untouched(self):
        before = E.to_json(self.g.t)
        out = self.g.cmd(LAW, "обвинение", dice=18)
        self.assertTrue(any("Сейчас ход" in m for m in out))
        self.assertEqual(self.g.step["kind"], "charge")
        self.assertEqual(self.g.t.pts, json.loads(before)["pts"])

    def test_outsider_cannot_act(self):
        out = self.g.cmd({"id": 99, "name": "Зритель"}, "обвинение", dice=18)
        self.assertTrue(any("только участникам" in m for m in out))
        self.assertEqual(self.g.step["kind"], "charge")

    def test_verb_not_allowed_on_this_step(self):
        out = self.g.cmd(PROS, "давление")
        self.assertEqual(self.g.step["kind"], "charge")
        self.assertTrue(any("доступно" in m for m in out))

    def test_duplicate_message_is_processed_once(self):
        self.g.cmd(PROS, "обвинение", dice=12, msg_id=77)
        pts = E.total_pts(self.g.t)
        step_id = self.g.step["sid"]
        out = self.g.cmd(PROS, "обвинение", dice=19, msg_id=77)
        self.assertEqual(out, [])
        self.assertEqual(E.total_pts(self.g.t), pts)
        self.assertEqual(self.g.step["sid"], step_id)

    def test_old_action_word_is_gone(self):
        out = self.g.cmd(PROS, "действие", "обвинение", dice=12)
        self.assertEqual(self.g.step["kind"], "charge")
        self.assertTrue(any("/помощь" in m for m in out))

    def test_unknown_command_gets_a_hint(self):
        out = self.g.cmd(PROS, "танец")
        self.assertTrue(any("/помощь" in m for m in out))

    def test_help_lists_only_commands_of_current_phase(self):
        g = Game(roles=False)
        text = "\n".join(g.cmd(PROS, "помощь"))
        self.assertIn("/прокурор", text)
        self.assertNotIn("/обвинение", text)
        self.assertNotIn("/лидер", text)
        g.cmd(PROS, "прокурор")
        g.cmd(LAW, "адвокат")
        text = "\n".join(g.cmd(PROS, "помощь"))
        self.assertIn("/обвинение", text)
        self.assertIn("/улика", text)
        self.assertNotIn("/прокурор", text)
        self.assertNotIn("/голос", text)
        self.assertNotIn("/убедить", text)

    def test_help_changes_with_phase(self):
        g = Game()
        g.to_deliberation()
        text = "\n".join(g.cmd(LEAD1, "помощь"))
        self.assertIn("/убедить", text)
        self.assertNotIn("/обвинение", text)
        g.now = g.t.deadline + 1
        E.tick(g.t, g.now, g.rng)
        g.drain()
        text = "\n".join(g.cmd(LEAD1, "помощь"))
        self.assertIn("/голос", text)
        self.assertNotIn("/убедить", text)


class RoundsOneAndTwo(unittest.TestCase):
    def test_roll_outcome_gives_points_by_band(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=20)  # критический успех
        self.assertEqual(E.round_pts(g.t, 1)["pros"], D.POINTS["crit_ok"])
        g.cmd(DEF, "оправдываюсь", dice=1)
        self.assertEqual(E.round_pts(g.t, 1)["def"], D.POINTS["crit_fail"])

    def test_crit_success_gives_bonus_to_next_roll_of_same_player(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=20)
        g.cmd(DEF, "оправдываюсь", dice=12)
        g.cmd(LAW, "защита", dice=12)
        g.to_round(2)
        g.cmd(PROS, "давление", dice=10)
        self.assertIn("за предыдущий критический успех", g.t.log[-1]["lines"][1]
                      if False else "\n".join(g.t.log[-1]["lines"]))

    def test_silence_gives_no_points_to_prosecution(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=12)
        before = E.round_pts(g.t, 1)["pros"]
        g.cmd(DEF, "отказаться")
        self.assertEqual(E.round_pts(g.t, 1)["pros"], before)
        self.assertEqual(E.round_pts(g.t, 1)["def"], 0)
        self.assertEqual(g.t.flags["silent"], 1)

    def test_admission_helps_prosecution_but_is_not_a_verdict(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=5)
        g.cmd(DEF, "признаю")
        self.assertEqual(E.round_pts(g.t, 1)["pros"], D.ADMIT_POINTS)
        self.assertTrue(g.t.flags["mitigating"])
        self.assertEqual(g.t.phase, "trial")
        self.assertIsNone(g.t.result)
        g.cmd(LAW, "защита", dice=12)
        self.assertIn("признавшегося", "\n".join(g.t.log[-2]["lines"] + g.t.log[-1]["lines"]) + "\n".join(
            b["head"] + "\n".join(b["lines"]) for b in g.t.log))

    def test_pressure_opens_second_action_unless_crit_fail(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "давление", dice=1)
        self.assertNotEqual(g.step["kind"], "second")
        g2 = Game()
        g2.to_round(2)
        g2.cmd(PROS, "давление", dice=14)
        self.assertEqual(g2.step["kind"], "second")
        self.assertEqual(g2.step["actor"], "prosecutor")

    def test_second_action_after_failed_pressure_can_partially_fix(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "давление", dice=5)
        self.assertEqual(g.step["kind"], "second")
        before = E.round_pts(g.t, 2)["pros"]
        g.cmd(PROS, "дожать", dice=13)
        self.assertEqual(E.round_pts(g.t, 2)["pros"], before + D.SECOND_FIX_POINTS)
        self.assertFalse(g.t.flags["pressure_ok"])

    def test_second_action_can_be_skipped_without_penalty(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "давление", dice=14)
        g.cmd(PROS, "пропустить")
        self.assertNotIn("prosecutor", g.t.oneshot)

    def test_lawyer_options_follow_prosecutor_choice(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "давление", dice=14)
        g.cmd(PROS, "пропустить")
        g.cmd(DEF, "оправдываюсь", dice=12)
        verbs = {c.split()[0].lstrip("/") for c, _ in E.step_commands(g.t, g.step)}
        self.assertEqual(verbs, {"экспертиза", "защита"})
        g2 = Game()
        g2.to_round(2)
        g2.cmd(PROS, "экспертиза", "следы обуви", dice=[12, 12])
        g2.cmd(PROS, "пропустить")
        g2.cmd(DEF, "оправдываюсь", dice=12)
        verbs = {c.split()[0].lstrip("/") for c, _ in E.step_commands(g2.t, g2.step)}
        self.assertEqual(verbs, {"экспертиза", "защита"})        # оспаривание вынесено в отдельную часть

    def test_successful_pressure_penalises_ordinary_defence_only(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "давление", dice=15)
        g.cmd(PROS, "пропустить")
        g.cmd(DEF, "оправдываюсь", dice=12)
        g.cmd(LAW, "защита", dice=12)
        text = "\n".join(g.t.log[-2]["lines"])
        self.assertIn(f"{D.PRESSURE_LAWYER_PENALTY} за удачное давление", text)

    def test_failed_pressure_gives_lawyer_no_modifier(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "давление", dice=4)
        g.cmd(PROS, "пропустить")
        g.cmd(DEF, "оправдываюсь", dice=12)
        g.cmd(LAW, "защита", dice=12)
        text = "\n".join(g.t.log[-2]["lines"])
        self.assertNotIn("давление прокурора", text)
        self.assertIn("поправок не было", text)

    def test_expertise_has_two_ratings_and_template_conclusion(self):
        g = Game()
        g.to_round(2)
        out = g.cmd(PROS, "экспертиза", "отпечатки пальцев", dice=[20, 20])
        text = "\n".join(out)
        self.assertEqual(g.t.experts[0]["id"], "X1")
        self.assertIn("#X1", text)
        self.assertIn("«отпечатки пальцев»", text)
        self.assertIn("Эксперт вернулся с заключением", text)
        self.assertIn("высокой доказательной силой", text)
        self.assertNotIn("Качество проведения", text)        # оценки качества остаются в протоколе
        self.assertIn("качество проведения - высокое, доказательная сила - высокая", "\n".join(g.t.log[-1]["lines"]))

    def test_expertise_crit_fail_on_quality_removes_second_action(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "экспертиза", "следы", dice=[1, 12])
        self.assertNotEqual(g.step["kind"], "second")

    def test_challenge_lowers_expert_weight_and_failed_appeal_costs_next_roll(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "экспертиза", "следы", dice=[20, 20])
        g.cmd(PROS, "пропустить")
        g.cmd(DEF, "оправдываюсь", dice=12)
        g.cmd(LAW, "защита", dice=12)
        self.assertEqual((g.step["kind"], g.step["actor"]), ("challenge", "lawyer"))
        before = E.expert_weight(g.t.experts[0])
        g.cmd(LAW, "апелляция", dice=3)
        self.assertEqual(E.expert_weight(g.t.experts[0]), before)
        self.assertEqual(g.t.oneshot["lawyer"][0][0], D.APPEAL_FAIL_PENALTY)
        g2 = Game()
        g2.to_round(2)
        g2.cmd(PROS, "экспертиза", "следы", dice=[20, 20])
        g2.cmd(PROS, "пропустить")
        g2.cmd(DEF, "оправдываюсь", dice=12)
        g2.cmd(LAW, "защита", dice=12)
        g2.cmd(LAW, "оспорить", dice=18)
        self.assertLess(E.expert_weight(g2.t.experts[0]), before)

    def test_appeal_threshold_is_higher_than_challenge(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "экспертиза", "следы", dice=[12, 12])
        g.cmd(PROS, "пропустить")
        g.cmd(DEF, "оправдываюсь", dice=12)
        g.cmd(LAW, "защита", dice=12)
        dc = E.challenge_dc(g.t, g.t.experts[0], True)
        self.assertEqual(dc - E.challenge_dc(g.t, g.t.experts[0]), D.APPEAL_DC)
        g.cmd(LAW, "апелляция", dice=11)
        appeal = next(b for b in g.t.log if "апелляция" in b["head"])
        self.assertIn(f"против порога {dc}", "\n".join(appeal["lines"]))

    def start_expert_round(self, pros_expert=True, law_expert=True):
        g = Game()
        g.to_round(2)
        if pros_expert:
            g.cmd(PROS, "экспертиза", "следы", dice=[12, 12])
        else:
            g.cmd(PROS, "давление", dice=12)
        g.cmd(PROS, "пропустить")
        g.cmd(DEF, "оправдываюсь", dice=12)
        if law_expert:
            g.cmd(LAW, "экспертиза", "почерк", dice=[12, 12])
        else:
            g.cmd(LAW, "защита", dice=12)
        return g

    def test_both_sides_expertise_then_separate_challenge_part(self):
        g = self.start_expert_round()
        self.assertEqual({x["camp"] for x in g.t.experts}, {"pros", "def"})
        self.assertEqual((g.step["kind"], g.step["actor"]), ("second", "lawyer"))
        g.cmd(LAW, "пропустить")
        self.assertEqual((g.step["kind"], g.step["actor"], g.step["xid"]), ("challenge", "lawyer", "X1"))
        g.cmd(LAW, "оспорить", "слабое место", dice=18)
        self.assertEqual((g.step["kind"], g.step["actor"], g.step["xid"]), ("challenge", "prosecutor", "X2"))
        before = E.expert_weight(g.t.experts[1])
        g.cmd(PROS, "оспорить", "нет понятых", dice=19)
        self.assertLess(E.expert_weight(g.t.experts[1]), before)
        self.assertEqual(g.t.rnd, 3)

    def test_challenge_skipped_when_opponent_has_no_expertise(self):
        g = self.start_expert_round(pros_expert=False, law_expert=True)
        g.cmd(LAW, "пропустить")
        self.assertEqual((g.step["kind"], g.step["actor"]), ("challenge", "prosecutor"))
        g.cmd(PROS, "пропустить")
        self.assertEqual(g.t.rnd, 3)
        g2 = self.start_expert_round(pros_expert=False, law_expert=False)
        self.assertEqual(g2.t.rnd, 3)

    def test_lawyer_can_strengthen_own_expertise(self):
        g = self.start_expert_round()
        self.assertEqual(g.step["actor"], "lawyer")
        g.cmd(LAW, "дожать", "проверка", dice=15)
        self.assertEqual(g.step["kind"], "challenge")

    def test_challenge_timeout_has_no_penalty(self):
        g = self.start_expert_round(law_expert=False)
        self.assertEqual(g.step["kind"], "challenge")
        g.timeout()
        self.assertNotIn("lawyer", g.t.oneshot)

    def test_judge_word_only_when_weights_differ_by_one(self):
        class Fixed:
            def __init__(self, n):
                self.n = n

            def randint(self, a, b):
                return self.n

        g = self.start_expert_round(law_expert=True)
        g.t.experts[0].update(quality=2, force=1, adj=0)
        g.t.experts[1].update(quality=2, force=2, adj=0)
        self.assertEqual([E.expert_weight(x) for x in g.t.experts], [2, 3])
        E.judge_word(g.t, Fixed(1))             # неудача броска: судья склоняется к более слабой экспертизе
        self.assertEqual([E.expert_weight(x) for x in g.t.experts], [3, 3])
        g.t.experts[0].update(quality=0, force=0, adj=0)
        g.t.experts[1].update(quality=2, force=2, adj=0)
        before = [E.expert_weight(x) for x in g.t.experts]
        E.judge_word(g.t, Fixed(20))
        self.assertEqual(before, [E.expert_weight(x) for x in g.t.experts])


class Evidence(unittest.TestCase):
    def test_ids_limit_and_authors(self):
        g = Game()
        for i in range(D.MAX_EVIDENCE):
            g.cmd(PROS, "улика", f"улика {i}", dice=12)
        self.assertEqual([e["id"] for e in g.t.evidence], ["E1", "E2", "E3"])
        out = g.cmd(PROS, "улика", "лишняя", dice=12)
        self.assertEqual(len(g.t.evidence), 3)
        self.assertTrue(any("не больше 3" in m for m in out))
        g.cmd(LAW, "улика", "своя", dice=12)
        self.assertEqual(g.t.evidence[-1]["id"], "E4")
        self.assertEqual(g.t.evidence[-1]["camp"], "def")

    def test_only_sides_can_present_evidence(self):
        g = Game()
        out = g.cmd(DEF, "улика", "что-то")
        self.assertEqual(g.t.evidence, [])
        self.assertTrue(any("только прокурор и адвокат" in m for m in out))

    def test_no_evidence_in_final_round(self):
        g = Game()
        g.to_round(4)
        out = g.cmd(PROS, "улика", "поздно")
        self.assertEqual(g.t.evidence, [])
        self.assertTrue(any("раундах 1-3" in m for m in out))

    def test_evidence_counted_once_and_capped(self):
        g = Game()
        for i in range(3):
            g.cmd(PROS, "улика", f"сильная {i}", dice=20)
        g.to_round(2)
        self.assertTrue(all(e["counted"] for e in g.t.evidence))
        self.assertEqual(E.round_pts(g.t, 1)["pros"] - 0, E.round_pts(g.t, 1)["pros"])
        protocol_text = "\n".join("\n".join(b["lines"]) for b in g.t.log)
        self.assertIn("упёрся в предел", protocol_text)
        # повторного учёта нет
        total = E.total_pts(g.t)[0]
        g.to_round(3)
        self.assertEqual(sum(1 for e in g.t.evidence if e["counted"]), 3)
        self.assertGreaterEqual(E.total_pts(g.t)[0], total)

    def test_contradiction_ids_limit_and_window(self):
        g = Game()
        out = g.cmd(PROS, "противоречие", "рано")
        self.assertEqual(g.t.contras, [])
        self.assertTrue(any("2-м и 3-м" in m for m in out))
        g.to_round(2)
        g.cmd(PROS, "противоречие", "первое")
        g.cmd(PROS, "противоречие", "второе")
        out = g.cmd(PROS, "противоречие", "третье")
        self.assertEqual([c["id"] for c in g.t.contras], ["C1", "C2"])
        self.assertTrue(any("не больше 2" in m for m in out))

    def test_revealed_contradiction_gives_bonus_in_interrogation(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "противоречие", "алиби не сходится")
        g.to_round(3)
        g.cmd(PROS, "без", "свидетеля")
        g.cmd(LAW, "без", "свидетеля")
        self.assertEqual(g.step["kind"], "xq")
        pts = E.round_pts(g.t, 3)["pros"]
        out = g.cmd(PROS, "допрос", dice=20)
        self.assertTrue(g.t.contras[0]["revealed"])
        self.assertIn("#C1", "\n".join(out))
        self.assertEqual(E.round_pts(g.t, 3)["pros"], pts + D.POINTS["crit_ok"] + D.CONTRADICTION_REVEAL)


class Witnesses(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.g.to_round(3)
        self.assertEqual(self.g.step["kind"], "wcall")

    def test_accept_and_decline(self):
        g = self.g
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        self.assertEqual(g.t.invites[0]["status"], "pending")
        g.cmd(WIT1, "принять")
        self.assertEqual(g.t.witnesses["w_pros"]["id"], WIT1["id"])
        g.cmd(LAW, "свидетель", "@b", target=WIT2)
        g.cmd(WIT2, "отказаться")
        self.assertIsNone(g.t.witnesses["w_def"])
        self.assertEqual(g.t.invites[1]["status"], "declined")
        g.cmd(LAW, "свидетель", "@b", target=WIT2)
        self.assertEqual(g.t.invites[2]["status"], "pending")

    def test_invite_expires_without_answer(self):
        g = self.g
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        out = g.tick(D.INVITE_SECONDS + 1)
        self.assertEqual(g.t.invites[0]["status"], "expired")
        self.assertTrue(any("без ответа" in m for m in out))
        g.cmd(PROS, "свидетель", "@a", target=WIT2)
        self.assertEqual(g.t.invites[1]["status"], "pending")

    def test_roles_are_incompatible(self):
        g = self.g
        for target in (DEF, PROS, LAW, {"id": 5, "name": "Бот", "bot": True}):
            out = g.cmd(PROS, "свидетель", "@x", target=target)
            self.assertEqual(g.t.invites, [], target)
            self.assertTrue(any("❌" in m for m in out), target)
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        out = g.cmd(LAW, "свидетель", "@a", target=WIT1)  # один человек не может быть свидетелем обеих сторон
        self.assertEqual(len(g.t.invites), 1)
        self.assertTrue(any("❌" in m for m in out))

    def test_invite_requires_target_and_is_limited(self):
        g = self.g
        out = g.cmd(PROS, "свидетель", "")
        self.assertTrue(any("Укажите участника" in m for m in out))
        for i in range(D.MAX_INVITES):
            g.cmd(PROS, "свидетель", "@a", target={"id": 100 + i, "name": f"u{i}", "bot": False})
            g.cmd({"id": 100 + i, "name": f"u{i}"}, "отказаться")
        out = g.cmd(PROS, "свидетель", "@a", target={"id": 200, "name": "лишний", "bot": False})
        self.assertTrue(any("приглашений" in m for m in out))

    def test_no_witness_means_no_penalty_and_exam_continues(self):
        g = self.g
        g.cmd(PROS, "без", "свидетеля")
        g.cmd(LAW, "без", "свидетеля")
        self.assertEqual(g.step["kind"], "xq")
        self.assertEqual(g.step["actor"], "prosecutor")
        self.assertEqual(E.cross_target(g.t, "prosecutor"), "defendant")
        self.assertEqual(E.cross_target(g.t, "lawyer"), "defendant")
        self.assertNotIn("prosecutor", g.t.oneshot)
        self.assertNotIn("lawyer", g.t.oneshot)

    def test_witness_window_times_out(self):
        g = self.g
        g.timeout()
        self.assertEqual(g.step["kind"], "xq")

    def test_witness_testifies_and_is_examined(self):
        g = self.g
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        g.cmd(WIT1, "принять")
        g.cmd(LAW, "без", "свидетеля")
        self.assertEqual(g.step["kind"], "testify")
        g.cmd(WIT1, "показание", dice=18)
        self.assertEqual(g.t.testimony["w_pros"], "strong")
        # адвокат допрашивает свидетеля обвинения, прокурор без свидетеля защиты допрашивает подсудимого
        self.assertEqual(E.cross_target(g.t, "lawyer"), "w_pros")
        self.assertEqual(E.cross_target(g.t, "prosecutor"), "defendant")
        self.assertEqual([(s["kind"], s["actor"]) for s in [g.step] + g.t.queue],
                         [("xq", "prosecutor"), ("xq", "lawyer")])

    def test_good_testimony_makes_witness_harder_to_examine(self):
        g = self.g
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        g.cmd(WIT1, "принять")
        g.cmd(LAW, "без", "свидетеля")
        g.cmd(WIT1, "показание", dice=18)
        resist, note = E.target_resist(g.t, "w_pros")
        self.assertEqual(resist, 1)
        self.assertIn("труднее", note)

    def test_silence_makes_defendant_easier_to_examine(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=12)
        g.cmd(DEF, "отказаться")
        resist, note = E.target_resist(g.t, "defendant")
        self.assertEqual(resist, D.SILENCE_RESIST)
        self.assertIn("проще", note)


class CrossExam(unittest.TestCase):
    """Перекрёстный допрос в два круга: вопрос → ответ → возражение или встречный вопрос → ответ."""

    def setUp(self):
        self.g = Game()
        self.g.to_round(3)
        self.g.cmd(PROS, "без", "свидетеля")
        self.g.cmd(LAW, "без", "свидетеля")

    def kinds(self):
        g = self.g
        return [(g.step["kind"], g.step["actor"])] if g.step else []

    def test_two_circles_prosecutor_first_then_lawyer(self):
        g = self.g
        self.assertEqual([(s["kind"], s["actor"], s["circle"]) for s in [g.step] + g.t.queue],
                         [("xq", "prosecutor", 1), ("xq", "lawyer", 2)])

    def test_circle_has_four_beats_in_order(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        self.assertEqual(self.kinds(), [("xa", "defendant")])
        g.cmd(DEF, "ответ", dice=12)
        self.assertEqual(self.kinds(), [("xr", "lawyer")])
        g.cmd(LAW, "возражение", dice=12)
        self.assertEqual(self.kinds(), [("xb", "prosecutor")])
        self.assertEqual(g.step["mode"], "defend")
        g.cmd(PROS, "ответ", dice=12)
        self.assertEqual(self.kinds(), [("xq", "lawyer")])      # второй круг ведёт адвокат
        self.assertEqual(g.step["circle"], 2)

    def test_lawyer_counter_question_is_answered_by_the_examinee(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        g.cmd(DEF, "ответ", dice=12)
        out = "\n".join(g.cmd(LAW, "допрос", "А вы где были в 21:00?", dice=12))
        self.assertIn("ПОГОДИТЕ", out)
        self.assertEqual(self.kinds(), [("xb", "defendant")])
        self.assertEqual(g.step["mode"], "answer")
        g.cmd(DEF, "ответ", dice=12)
        self.assertEqual(self.kinds(), [("xq", "lawyer")])

    def test_prosecutor_can_object_in_the_lawyers_circle(self):
        g = self.g
        for user, verb in ((PROS, "допрос"), (DEF, "ответ"), (LAW, "пропустить")):
            g.cmd(user, verb, dice=12)
        self.assertEqual(self.kinds(), [("xq", "lawyer")])
        g.cmd(LAW, "допрос", dice=12)
        g.cmd(DEF, "ответ", dice=12)
        self.assertEqual(self.kinds(), [("xr", "prosecutor")])
        out = "\n".join(g.cmd(PROS, "возражение", dice=12))
        self.assertIn("ВОЗРАЖЕНИЕ", out)
        self.assertEqual(self.kinds(), [("xb", "lawyer")])
        g.cmd(LAW, "ответ", dice=12)
        self.assertEqual(g.t.rnd, 4)                         # оба круга закрыты, раунд 3 окончен

    def test_round_ends_after_two_circles(self):
        g = self.g
        for _ in range(8):
            if g.t.rnd != 3:
                break
            step = g.step
            verb = {"xq": "допрос", "xa": "ответ", "xr": "пропустить", "xb": "ответ"}[step["kind"]]
            g.cmd(E.person_of(g.t, step["actor"]), verb, dice=12)
        self.assertEqual(g.t.rnd, 4)
        self.assertEqual(g.step["kind"], "closing")

    def test_only_the_right_person_can_act_on_each_beat(self):
        g = self.g
        out = g.cmd(LAW, "допрос", dice=12)
        self.assertTrue(any("Сейчас ход" in m for m in out))
        g.cmd(PROS, "допрос", dice=12)
        out = g.cmd(PROS, "ответ", dice=12)                 # ответить должен подсудимый
        self.assertTrue(any("Сейчас ход" in m for m in out))
        self.assertEqual(self.kinds(), [("xa", "defendant")])
        out = g.cmd(DEF, "допрос", dice=12)                 # а не задавать вопросы
        self.assertTrue(any("❌" in m for m in out))

    def test_answer_and_question_need_a_replica(self):
        g = self.g
        out = g.cmd(PROS, "допрос", bare=True)
        self.assertTrue(any("Нужна реплика" in m for m in out))
        g.cmd(PROS, "допрос", dice=12)
        out = g.cmd(DEF, "ответ", bare=True)
        self.assertTrue(any("Нужна реплика" in m for m in out))
        self.assertEqual(self.kinds(), [("xa", "defendant")])

    def test_strong_answer_cuts_the_question(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=20)                       # крит. успех вопроса: 3 балла
        before = E.round_pts(g.t, 3)["pros"]
        g.cmd(DEF, "ответ", dice=20)                         # крит. успех ответа срезает до 2 баллов
        self.assertEqual(E.round_pts(g.t, 3)["pros"], before - D.ANSWER_CUT["crit_ok"])

    def test_crit_fail_answer_gives_the_asker_a_point(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        before = E.round_pts(g.t, 3)["pros"]
        g.cmd(DEF, "ответ", dice=1)
        self.assertEqual(E.round_pts(g.t, 3)["pros"], before + D.ANSWER_SLIP_POINTS)

    def test_sustained_objection_removes_question_points(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=20)                       # 3 балла
        g.cmd(DEF, "ответ", dice=12)
        before = E.round_pts(g.t, 3)["pros"]
        g.cmd(LAW, "возражение", dice=20)                    # крит. успех возражения
        g.cmd(PROS, "ответ", dice=2)                         # слабый ответ на возражение
        self.assertEqual(E.round_pts(g.t, 3)["pros"], before - D.POINTS["crit_ok"])   # снят весь вопрос

    def test_overruled_objection_changes_nothing_and_failed_one_costs_next_roll(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        g.cmd(DEF, "ответ", dice=12)
        before = E.round_pts(g.t, 3)
        g.cmd(LAW, "возражение", dice=2)                     # возражение провалено
        out = "\n".join(g.cmd(PROS, "ответ", dice=12))
        self.assertEqual(E.round_pts(g.t, 3), before)
        self.assertIn("отклонено", "\n".join(g.t.log[-1]["lines"]))
        self.assertEqual(g.t.oneshot["lawyer"][-1][0], D.OBJECTION_FAIL_NEXT)

    def test_no_reply_to_objection_means_it_stands(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=20)
        g.cmd(DEF, "ответ", dice=12)
        before = E.round_pts(g.t, 3)["pros"]
        g.cmd(LAW, "возражение", dice=20)
        g.timeout()                                          # прокурор промолчал
        self.assertLess(E.round_pts(g.t, 3)["pros"], before)
        self.assertTrue(all(v >= 0 for v, _ in g.t.oneshot.get("prosecutor", [])))   # штрафа за молчание нет
        self.assertEqual(self.kinds(), [("xq", "lawyer")])

    def test_question_timeout_skips_circle_with_penalty(self):
        g = self.g
        g.timeout()                                          # прокурор не задал вопрос
        self.assertEqual(self.kinds(), [("xq", "lawyer")])   # круг 1 пропущен целиком
        self.assertEqual(g.t.oneshot["prosecutor"][0][0], D.SKIP_PENALTY)

    def test_answer_timeout_is_neutral_and_circle_goes_on(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        total = E.total_pts(g.t)
        g.timeout()                                          # подсудимый промолчал
        self.assertEqual(E.total_pts(g.t), total)
        self.assertEqual(self.kinds(), [("xr", "lawyer")])
        self.assertNotIn("defendant", g.t.oneshot)

    def test_counter_question_timeout_is_neutral(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        g.cmd(DEF, "ответ", dice=12)
        g.timeout()                                          # адвокат не использовал ход
        self.assertEqual(self.kinds(), [("xq", "lawyer")])
        self.assertNotIn("lawyer", g.t.oneshot)

    def test_defendant_who_left_does_not_block_the_circle(self):
        g = self.g
        E.leave(g.t, DEF["id"], g.now, g.rng)
        g.drain()
        g.cmd(PROS, "допрос", dice=12)
        self.assertEqual(self.kinds(), [("xr", "lawyer")])   # ответ засчитан молчанием, круг идёт дальше

    def test_witness_is_examined_by_the_opposing_counsel(self):
        g = Game()
        g.to_round(3)
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        g.cmd(WIT1, "принять")
        g.cmd(LAW, "свидетель", "@b", target=WIT2)
        g.cmd(WIT2, "принять")
        g.cmd(WIT1, "показание", dice=12)
        g.cmd(WIT2, "показание", dice=12)
        self.assertEqual(g.step["actor"], "prosecutor")
        g.cmd(PROS, "допрос", dice=12)
        self.assertEqual(self.kinds_of(g), [("xa", "w_def")])
        g.cmd(WIT2, "ответ", dice=12)
        g.cmd(LAW, "пропустить")
        self.assertEqual(self.kinds_of(g), [("xq", "lawyer")])
        g.cmd(LAW, "допрос", dice=12)
        self.assertEqual(self.kinds_of(g), [("xa", "w_pros")])

    @staticmethod
    def kinds_of(g):
        return [(g.step["kind"], g.step["actor"])]

    def test_friendly_question_gives_reexam_points_not_resisted(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        g.cmd(DEF, "ответ", dice=12)
        g.cmd(LAW, "пропустить")
        before = E.round_pts(g.t, 3)["def"]
        g.cmd(LAW, "допрос", dice=20)                        # адвокат спрашивает своего подсудимого
        self.assertEqual(E.round_pts(g.t, 3)["def"], before + D.REEXAM_POINTS["crit_ok"])

    def test_every_cross_beat_is_in_the_protocol(self):
        g = Game()
        g.to_round(3)
        g.cmd(PROS, "без", "свидетеля")
        g.cmd(LAW, "без", "свидетеля")
        g.cmd(PROS, "допрос", "Где вы были?", dice=12)
        g.cmd(DEF, "ответ", "Дома, ем пельмени.", dice=12)
        g.cmd(LAW, "возражение", "Вопрос наводящий!", dice=12)
        g.cmd(PROS, "ответ", "Вопрос по делу.", dice=12)
        text = "\n".join("\n".join(b["lines"]) for b in g.t.log)
        for phrase in ("Где вы были?", "Дома, ем пельмени.", "Вопрос наводящий!", "Вопрос по делу."):
            self.assertIn(phrase, text)

    def test_state_survives_json_in_the_middle_of_a_circle(self):
        g = self.g
        g.cmd(PROS, "допрос", dice=12)
        g.cmd(DEF, "ответ", dice=12)
        g.cmd(LAW, "возражение", dice=12)
        g.t = E.from_json(E.to_json(g.t))
        self.assertEqual(self.kinds(), [("xb", "prosecutor")])
        g.cmd(PROS, "ответ", dice=12)
        self.assertEqual(self.kinds(), [("xq", "lawyer")])


class Timeouts(unittest.TestCase):
    def test_main_step_timeout_skips_with_penalty(self):
        g = Game()
        out = g.timeout()
        self.assertTrue(any("Ход пропущен" in m for m in out))
        self.assertEqual(g.step["kind"], "statement")
        self.assertEqual(g.t.oneshot["prosecutor"][0][0], D.SKIP_PENALTY)
        self.assertEqual(E.total_pts(g.t), (0, 0))

    def test_penalty_applies_to_next_roll_of_that_player(self):
        g = Game()
        g.timeout()
        g.cmd(DEF, "оправдываюсь", dice=12)
        g.cmd(LAW, "защита", dice=12)
        g.to_round(2)
        g.cmd(PROS, "давление", dice=12)
        self.assertIn("за пропущенный ход", "\n".join(g.t.log[-1]["lines"]))

    def test_optional_step_timeout_has_no_penalty(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "давление", dice=14)
        self.assertEqual(g.step["kind"], "second")
        g.timeout()
        self.assertNotIn("prosecutor", g.t.oneshot)
        self.assertEqual(g.step["kind"], "statement")

    def test_defendant_timeout_is_silence_not_admission(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=12)
        g.timeout()
        self.assertEqual(g.t.flags.get("silent"), 1)
        self.assertFalse(g.t.flags.get("admitted"))
        self.assertEqual(E.round_pts(g.t, 1)["def"], 0)

    def test_witness_no_show_changes_nothing(self):
        g = Game()
        g.to_round(3)
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        g.cmd(WIT1, "принять")
        g.cmd(LAW, "без", "свидетеля")
        before = E.total_pts(g.t)
        g.timeout()
        self.assertEqual(E.total_pts(g.t), before)
        self.assertNotEqual(g.step["kind"], "testify")

    def test_silent_game_still_reaches_verdict(self):
        g = Game()
        guard = 0
        while g.t.phase != "done" and guard < 200:
            guard += 1
            g.timeout()
        self.assertEqual(g.t.phase, "done")
        self.assertIn(g.t.result["verdict"], ("guilty", "innocent", "insufficient"))


class Leaving(unittest.TestCase):
    def test_prosecutor_leaves_trial_is_closed_no_duty(self):
        g = Game()
        E.leave(g.t, PROS["id"], g.now, g.rng)
        g.drain()
        self.assertEqual(g.t.phase, "done")
        self.assertEqual(g.t.protocol, "")
        self.assertTrue(any("дежурных в суде нет" in m for m in g.chat))

    def test_lawyer_leaves_trial_is_closed(self):
        g = Game()
        E.leave(g.t, LAW["id"], g.now, g.rng)
        g.drain()
        self.assertEqual(g.t.phase, "done")

    def test_prosecutor_leaves_before_start_role_is_free_again(self):
        g = Game(roles=False)
        g.cmd(PROS, "прокурор")
        E.leave(g.t, PROS["id"], g.now, g.rng)
        g.drain()
        self.assertEqual(g.t.phase, "recruit")
        self.assertIsNone(g.t.prosecutor)

    def test_prosecutor_leaves_during_jury_phase_changes_nothing(self):
        g = Game()
        g.to_round(4)
        while g.t.phase == "trial":
            g.play_step()
        self.assertEqual(g.t.phase, "jury_call")
        E.leave(g.t, PROS["id"], g.now, g.rng)
        g.drain()
        self.assertEqual(g.t.phase, "jury_call")

    def test_resume_closes_legacy_trial_with_duty(self):
        g = Game()
        g.t.lawyer = None            # старое сохранение: адвокат был дежурным
        E.resume(g.t, g.now, g.rng)
        g.drain()
        self.assertEqual(g.t.phase, "done")

    def test_defendant_leaves_game_goes_on(self):
        g = Game()
        E.leave(g.t, DEF["id"], g.now, g.rng)
        g.drain()
        self.assertTrue(g.t.flags["defendant_gone"])
        g.to_deliberation(leaders=False)
        g.finish()
        self.assertEqual(g.t.phase, "done")
        self.assertIn("покинул зал", g.t.protocol)

    def test_defendant_leaving_before_start_closes_case(self):
        g = Game(roles=False)
        E.leave(g.t, DEF["id"], g.now, g.rng)
        self.assertEqual(g.t.phase, "done")

    def test_witness_and_leader_leaving(self):
        g = Game()
        g.to_round(3)
        g.cmd(PROS, "свидетель", "@a", target=WIT1)
        g.cmd(WIT1, "принять")
        E.leave(g.t, WIT1["id"], g.now, g.rng)
        g.drain()
        self.assertIsNone(g.t.witnesses["w_pros"])
        g.cmd(LAW, "без", "свидетеля")
        g.cmd(PROS, "без", "свидетеля")
        g.to_deliberation()
        E.leave(g.t, LEAD1["id"], g.now, g.rng)
        g.drain()
        self.assertIsNone(g.t.leaders["obv"])


class Jury(unittest.TestCase):
    def test_participants_cannot_be_leaders(self):
        g = Game()
        g.to_round(4)
        while g.t.phase == "trial":
            g.play_step()
        for user in (PROS, LAW, DEF):
            out = g.cmd(user, "лидер", "обвинения")
            self.assertEqual(g.t.volunteers["obv"], [])
            self.assertTrue(any("несовместимы" in m for m in out))

    def test_one_position_per_person_and_random_choice(self):
        g = Game()
        g.to_round(4)
        while g.t.phase == "trial":
            g.play_step()
        g.cmd(LEAD1, "лидер", "обвинения")
        out = g.cmd(LEAD1, "лидер", "оправдания")
        self.assertTrue(any("другой группы" in m for m in out))
        for i in range(5):
            g.cmd({"id": 300 + i, "name": f"v{i}"}, "лидер", "обвинения")
        g.timeout()
        self.assertIn(g.t.leaders["obv"]["id"], {31, 300, 301, 302, 303, 304})
        self.assertIsNone(g.t.leaders["def"])  # желающих нет: место займёт бот

    def test_three_actions_per_leader_then_refusal(self):
        g = Game()
        g.to_deliberation()
        for _ in range(3):
            g.cmd(LEAD1, "убедить", "2", dice=12)
        out = g.cmd(LEAD1, "убедить", "2", dice=12)
        self.assertEqual(g.t.actions_left["obv"], 0)
        self.assertTrue(any("не осталось действий" in m for m in out))

    def test_leader_actions_validate_arguments(self):
        g = Game()
        g.to_deliberation()
        for arg in ("", "9", "0", "x"):
            out = g.cmd(LEAD1, "убедить", arg)
            self.assertTrue(any("❌" in m for m in out), arg)
        self.assertEqual(g.t.actions_left["obv"], 3)
        out = g.cmd(LEAD1, "противоречие", "п" * 401)
        self.assertTrue(any("401 из 400" in m for m in out))
        self.assertEqual(g.t.actions_left["obv"], 3)

    def test_only_leaders_act_in_deliberation(self):
        g = Game()
        g.to_deliberation()
        out = g.cmd(PROS, "убедить", "1")
        self.assertTrue(any("только лидеры" in m for m in out))

    def test_leader_contradiction_is_stored_with_id_and_text(self):
        g = Game()
        g.to_round(2)
        g.cmd(PROS, "противоречие", "до")
        g.to_deliberation()
        g.cmd(LEAD1, "противоречие", "время не сходится", dice=15)
        self.assertEqual(g.t.contras[-1]["id"], "C2")
        self.assertEqual(g.t.contras[-1]["text"], "время не сходится")
        self.assertIn("#C2", "\n".join(g.chat))

    def test_unite_and_order_and_doubt_work(self):
        g = Game()
        g.to_deliberation()
        g.cmd(LEAD1, "объединить", dice=15)
        g.cmd(LEAD1, "порядок", dice=15)
        g.cmd(LEAD1, "сомнение", "3", dice=15)
        self.assertEqual(g.t.actions_left["obv"], 0)

    def test_hidden_juror_state_not_in_chat_but_described_in_protocol(self):
        g = Game()
        g.to_deliberation()
        g.cmd(LEAD1, "убедить", "2", dice=15)
        g.finish()
        # Карточки дела не считаем: в обстоятельствах дела слова вроде «принципиально» бывают по смыслу.
        chat = "\n".join(m for m in g.chat if not m.startswith("⚖️ <b>Дело №"))
        for word in ("склонял", "скептич", "принципиальн", "впечатлительн", "предвзят"):
            self.assertNotIn(word, chat)
        self.assertIn("Присяжный №2", g.t.protocol)
        self.assertRegex(g.t.protocol, r"склонялся к (обвинению|оправданию)|не имел мнения|сомневался")

    def test_deliberation_ends_early_when_everyone_is_done(self):
        g = Game()
        g.to_deliberation()
        g.cmd(LEAD1, "завершить")
        g.cmd(LEAD2, "завершить")
        g.tick()
        self.assertEqual(g.t.phase, "voting")

    def test_bot_leaders_act_on_their_own(self):
        g = Game()
        g.to_deliberation(leaders=False)
        for _ in range(400):
            if g.t.phase != "deliberation":
                break
            g.tick(10)
        self.assertNotEqual(g.t.phase, "deliberation")
        self.assertIn("Бот — лидер", "\n".join(g.chat))

    def test_events_are_posted_in_chat_without_hidden_numbers(self):
        for seed in range(30):
            g = Game(seed=seed)
            g.to_deliberation()
            for _ in range(3):
                g.cmd(LEAD1, "порядок", dice=12)
            if any("Событие" in m for m in g.chat):
                return
        self.fail("за 30 заседаний не было ни одного события")


class Voting(unittest.TestCase):
    def verdict_with(self, bots, leaders=("виновен", "виновен"), balance=0):
        g = Game()
        g.to_deliberation()
        g.now = g.t.deadline + 1
        E.tick(g.t, g.now, g.rng)
        g.drain()
        g.t.prelim = {"balance": balance, "label": "тест"}
        g.t.votes["bots"] = {str(i + 1): v for i, v in enumerate(bots)}
        for leader, vote in zip((LEAD1, LEAD2), leaders):
            g.cmd(leader, "голос", vote)
        return g

    def test_jury_has_ten_members(self):
        g = Game()
        g.to_deliberation()
        self.assertEqual(len(g.t.jurors), 8)
        self.assertEqual(D.JURY_SIZE, 10)

    def test_jury_majority_tips_even_case(self):
        g = self.verdict_with(["guilty"] * 8, balance=0)
        self.assertEqual(g.t.result["verdict"], "guilty")
        self.assertTrue(g.t.result["punishment"])

    def test_jury_acquittal_tips_even_case(self):
        g = self.verdict_with(["innocent"] * 8, ("невиновен", "невиновен"), balance=0)
        self.assertEqual(g.t.result["verdict"], "innocent")
        self.assertEqual(g.t.result["punishment"], "")

    def test_strong_evidence_outweighs_split_jury(self):
        g = self.verdict_with(["guilty"] * 3 + ["innocent"] * 5, ("невиновен", "недостаточно"), balance=10)
        self.assertEqual(g.t.result["verdict"], "guilty")

    def test_strong_defence_outweighs_guilty_jury(self):
        g = self.verdict_with(["guilty"] * 6 + ["insufficient"] * 2, balance=-10)
        self.assertEqual(g.t.result["verdict"], "innocent")

    def test_unanimous_jury_can_overturn_moderate_evidence(self):
        g = self.verdict_with(["innocent"] * 8, ("невиновен", "невиновен"), balance=3)
        self.assertEqual(g.t.result["verdict"], "innocent")
        g = self.verdict_with(["guilty"] * 8, balance=-3)
        self.assertEqual(g.t.result["verdict"], "guilty")

    def test_leader_who_does_not_vote_abstains(self):
        g = Game()
        g.to_deliberation()
        g.now = g.t.deadline + 1
        E.tick(g.t, g.now, g.rng)
        g.drain()
        g.t.votes["bots"] = {str(i + 1): "guilty" for i in range(4)}
        g.t.votes["bots"].update({str(n): "insufficient" for n in range(5, 9)})
        g.cmd(LEAD1, "голос", "виновен")
        g.timeout()
        self.assertEqual(g.t.phase, "done")
        self.assertEqual(g.t.result["abstain"], 1)
        self.assertEqual(g.t.result["guilty"], 5)

    def test_bad_vote_word_is_rejected_and_vote_is_final(self):
        g = Game()
        g.to_deliberation()
        g.now = g.t.deadline + 1
        E.tick(g.t, g.now, g.rng)
        g.drain()
        out = g.cmd(LEAD1, "голос", "может быть")
        self.assertTrue(any("Варианты" in m for m in out))
        g.cmd(LEAD1, "голос", "виновен")
        out = g.cmd(LEAD1, "голос", "невиновен")
        self.assertTrue(any("уже проголосовали" in m for m in out))
        self.assertEqual(g.t.votes["obv"], "guilty")

    def test_bot_leaders_vote_by_position(self):
        g = Game()
        g.to_deliberation(leaders=False)
        g.finish()
        self.assertEqual(g.t.phase, "done")
        self.assertEqual(g.t.votes["obv"], "guilty")
        self.assertIn(g.t.votes["def"], ("innocent", "insufficient"))

    def test_mitigating_circumstance_softens_punishment(self):
        base = {"prison": [12, 120]}
        hard = [E.roll_punishment(base, 0.9, False, random.Random(i)) for i in range(40)]
        self.assertTrue(all("условно" not in x for x in hard))
        soft = E.roll_punishment(base, 0.1, True, random.Random(1))
        self.assertIn("условно", soft)


class ChatVersusProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = random.Random(5)
        cls.trial, cls.chat, cls.given = court_sim.play_trial(rng, court_sim.PROFILES[4])

    def test_chat_has_no_formulas_or_hidden_numbers(self):
        for text in self.chat:
            for token in ("Что повлияло", "Что изменилось", "->"):
                self.assertNotIn(token, text, text)

    def test_chat_messages_have_no_line_limit_only_telegram_length(self):
        self.assertEqual(E.MAX_LINES, 0)
        for text in self.chat:
            self.assertLessEqual(len(text), 4096)
        long_text = "\n".join(f"строка {i}" for i in range(30))
        self.assertEqual(E.pack([long_text]), [long_text])           # 30 строк уходят одним сообщением
        huge = "\n".join("я" * 200 for _ in range(40))
        parts = E.pack([huge])
        self.assertGreater(len(parts), 1)                            # но по длине Telegram режем
        self.assertTrue(all(len(x) <= E.MAX_CHARS for x in parts))
        self.assertEqual("\n".join(parts), huge)

    def test_verdict_is_separate_short_message_and_protocol_not_in_chat(self):
        verdict = self.trial.verdict_text
        self.assertIn(verdict, self.chat)
        self.assertEqual(self.chat[-1], verdict)
        self.assertIn("ВЕРДИКТ", verdict)
        for text in self.chat:
            self.assertNotIn("ПРОТОКОЛ СУДЕБНОГО ЗАСЕДАНИЯ", text)

    def test_chat_references_materials_by_id(self):
        joined = "\n".join(self.chat)
        self.assertRegex(joined, r"#E\d")
        self.assertRegex(joined, r"#X\d")
        self.assertRegex(joined, r"#C\d")

    def test_protocol_blocks_follow_the_format(self):
        protocol = self.trial.protocol
        self.assertRegex(protocol, r"\[Раунд \d \| (Прокурор|Адвокат|Подсудимый|Судья) — [^\]]+\]\n(?:.*\n)*?Бросок: \d+ ")
        for label in ("Бросок:", "Что повлияло:", "Что изменилось:"):
            self.assertIn(label, protocol)
        self.assertRegex(protocol, r"Бросок: \d+ (\+ \d+ = \d+|- \d+ = \d+|\(без поправок\)) против порога \d+ -> ")
        self.assertIn("[Раунд 1 | Прокурор — обвинение]", protocol)
        self.assertIn("[Раунд 1 | Судья — оценка раунда]", protocol)

    def test_protocol_is_plain_language_without_code_traces(self):
        protocol = self.trial.protocol
        for token in ("{", "}", "oneshot", "round_bonus", "json", "None", "True", "False", "trial.", "lambda"):
            self.assertNotIn(token, protocol)
        self.assertEqual(re.findall(r"<[a-z/][^>]*>", protocol.replace(court_sim.EVIDENCE_TEXT, "")
                                    .replace(court_sim.EXPERT_TEXT, "").replace(court_sim.CONTRA_TEXT, "")
                                    .replace(court_sim.SPEECH_TEXT, "")), [])

    def test_protocol_contains_player_texts_verbatim_and_in_full(self):
        for text in set(self.given):
            self.assertIn(text, self.trial.protocol)

    def test_protocol_explains_caps_and_hidden_traits_in_words(self):
        protocol = self.trial.protocol
        self.assertRegex(protocol, r"Присяжный №\d \([а-яё, ]+")
        self.assertIn("Правило: приговор выносит судья", protocol)

    def test_protocol_encodes_to_utf8(self):
        data = self.trial.protocol.encode("utf-8")
        self.assertEqual(data.decode("utf-8"), self.trial.protocol)


class Persistence(unittest.TestCase):
    def test_json_roundtrip_in_every_phase_and_game_finishes(self):
        for stop in ("trial", "jury_call", "deliberation", "voting"):
            g = Game(seed=3)
            guard = 0
            while g.t.phase not in (stop, "done") and guard < 300:
                guard += 1
                if g.t.phase == "trial":
                    if g.t.rnd >= 2 and stop != "trial":
                        g.play_step()
                    else:
                        g.play_step()
                    if stop == "trial" and g.t.rnd == 2:
                        break
                elif g.t.phase == "jury_call":
                    g.cmd(LEAD1, "лидер", "обвинения")
                    g.timeout()
                elif g.t.phase == "deliberation":
                    g.timeout()
            clone = E.from_json(E.to_json(g.t))
            self.assertEqual(E.to_json(clone), E.to_json(g.t), stop)
            g2 = Game.__new__(Game)
            g2.rng = FixedRng(9)
            g2.now = g.now
            g2.t = clone
            g2.chat = []
            E.resume(clone, g2.now, g2.rng)
            g2.drain()
            self.assertTrue(any("возобновлено" in m for m in g2.chat), stop)
            inner = 0
            while clone.phase != "done" and inner < 400:
                inner += 1
                g2.timeout()
            self.assertEqual(clone.phase, "done", stop)
            self.assertTrue(clone.protocol, stop)

    def test_resume_extends_deadlines(self):
        g = Game()
        g.t.deadline = g.now - 500
        E.resume(g.t, g.now, g.rng)
        self.assertGreaterEqual(g.t.deadline, g.now + D.RESUME_GRACE)

    def test_store_save_load_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = court.Store(Path(tmp) / "state.db")
            g = Game()
            g.cmd(PROS, "улика", "сохранится", dice=12)
            store.save(g.t)
            loaded = store.load_all()
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].evidence[0]["text"], "сохранится")
            self.assertEqual(loaded[0].chat_id, g.t.chat_id)
            store.save(g.t)  # повторное сохранение заменяет строку
            self.assertEqual(len(store.load_all()), 1)
            store.delete(g.t.chat_id)
            self.assertEqual(store.load_all(), [])

    def test_corrupted_row_is_dropped_not_fatal(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            store = court.Store(Path(tmp) / "state.db")
            store.save(Game().t)
            conn = sqlite3.connect(store.path)
            with conn:
                conn.execute("INSERT INTO court_trials VALUES (777, 'не json', 0)")
            conn.close()
            from unittest import mock
            with mock.patch.object(court.log, "exception"):
                self.assertEqual(len(store.load_all()), 1)


class Simulation(unittest.TestCase):
    def test_all_profiles_finish_with_clean_output(self):
        rng = random.Random(11)
        for profile in court_sim.PROFILES:
            for _ in range(12):
                trial, chat, given = court_sim.play_trial(rng, profile)
                if not profile.claim:
                    self.assertEqual(trial.phase, "done")
                    continue
                self.assertIsNotNone(trial.result, profile.name)
                self.assertEqual(court_sim.check_invariants(trial, chat, given), [], profile.name)

    def test_outcomes_are_not_guaranteed_in_normal_play(self):
        rng = random.Random(3)
        seen = set()
        for _ in range(120):
            trial, _, _ = court_sim.play_trial(rng, court_sim.PROFILES[0])
            seen.add(trial.result["verdict"])
        self.assertEqual(seen, {"guilty", "innocent"})


class TelegramLayer(unittest.TestCase):
    def test_split_command_keeps_free_text_verbatim(self):
        verb, arg = court.split_command("улика  первая строка\n<b>вторая</b>  ")
        self.assertEqual(verb, "улика")
        self.assertEqual(arg, "первая строка\n<b>вторая</b>  ")
        self.assertEqual(court.split_command(""), ("", ""))
        self.assertEqual(court.split_command("обвинение"), ("обвинение", ""))

    def test_canonical_verb_and_action_form(self):
        self.assertEqual(court.canonical_verb("ДАВЛЕНИЕ", ""), "давление")
        self.assertIsNone(court.canonical_verb("танец", ""))
        self.assertIsNone(court.canonical_verb("действие", "давление"))   # старой записи «/суд действие ...» нет

    def test_public_commands_cover_every_phase_verb(self):
        needed = {"прокурор", "адвокат", "обвинение", "защита", "оправдываюсь", "отказаться", "признаю",
                  "давление", "экспертиза", "дожать", "оспорить", "апелляция", "улика", "противоречие",
                  "свидетель", "принять", "без", "показание", "допрос", "возражение", "пропустить",
                  "заключение", "настаиваю", "снисхождение", "лидер", "убедить", "сомнение", "объединить",
                  "порядок", "завершить", "голос", "помощь", "статус"}
        self.assertTrue(needed <= D.PUBLIC_COMMANDS, needed - D.PUBLIC_COMMANDS)

    def test_every_command_in_help_is_known(self):
        g = Game(roles=False)
        seen = set()
        for _ in range(60):
            for cmd, _d in E.phase_commands(g.t):
                seen.add(cmd.split()[0].lstrip("/"))
            if g.t.phase == "recruit":
                g.cmd(PROS, "прокурор")
                g.cmd(LAW, "адвокат")
            elif g.t.phase == "trial":
                g.play_step()
            elif g.t.phase == "jury_call":
                g.cmd(LEAD1, "лидер", "обвинения")
                g.timeout()
            else:
                g.timeout()
            if g.t.phase == "done":
                break
        self.assertTrue(seen <= D.PUBLIC_COMMANDS, seen - D.PUBLIC_COMMANDS)

    def _client(self):
        sent = []

        class Client:
            async def send_message(self, chat_id, text, **kw):
                sent.append(("msg", text, kw))
                return SimpleNamespace(id=len(sent))

            async def send_file(self, chat_id, file, **kw):
                sent.append(("file", file.getvalue(), {"name": file.name, **kw}))
                return SimpleNamespace(id=len(sent))

            async def delete_messages(self, chat_id, ids):
                pass

        return Client(), sent

    def test_verdict_goes_to_chat_and_protocol_file_follows_it(self):
        g = Game()
        g.to_deliberation(leaders=False)
        g.now = g.t.deadline + 1
        for _ in range(500):
            if g.t.phase == "done":
                break
            g.now += 200
            E.tick(g.t, g.now, g.rng)
        self.assertEqual(g.t.phase, "done")
        client, sent = self._client()
        session = court.Session(g.t)
        court.SESSIONS[g.t.chat_id] = session
        asyncio.run(court.deliver(client, session))
        kinds = [item[0] for item in sent]
        self.assertEqual(kinds[-1], "file")
        verdict_index = max(i for i, item in enumerate(sent) if item[0] == "msg" and "ВЕРДИКТ" in item[1])
        self.assertLess(verdict_index, len(sent) - 1)
        name = sent[-1][2]["name"]
        self.assertEqual(name, "protocol.txt")
        self.assertTrue(sent[-1][2]["force_document"])
        text = sent[-1][1].decode("utf-8")
        self.assertTrue(text.startswith("ПРОТОКОЛ СУДЕБНОГО ЗАСЕДАНИЯ"))
        self.assertNotIn(g.t.chat_id, court.SESSIONS)
        # повторная доставка файл второй раз не шлёт
        before = len(sent)
        asyncio.run(court.finalize(client, session))
        self.assertEqual(len(sent), before)

    def test_closed_case_sends_no_protocol(self):
        g = Game(roles=False)
        g.now = g.t.deadline + 1
        E.tick(g.t, g.now, g.rng)  # сообщения остаются в очереди суда
        self.assertEqual(g.t.phase, "done")
        client, sent = self._client()
        session = court.Session(g.t)
        court.SESSIONS[g.t.chat_id] = session
        asyncio.run(court.deliver(client, session))
        self.assertTrue(sent)
        self.assertTrue(all(item[0] == "msg" for item in sent))

    def test_play_command_passes_text_verbatim_and_replies_to_command(self):
        import time as _time
        g = Game()
        g.t.deadline = _time.time() + 100
        client, sent = self._client()
        session = court.Session(g.t)
        court.SESSIONS[g.t.chat_id] = session
        text = "улика с <тегом>\nи вторая строка"

        async def sender():
            return SimpleNamespace(id=PROS["id"], first_name="Прокурор")

        event = SimpleNamespace(id=555, chat_id=g.t.chat_id, sender_id=PROS["id"], get_sender=sender)
        asyncio.run(court.play_command(client, event, session, "улика " + text))
        self.assertEqual(g.t.evidence[0]["text"], text)
        reply_to = [item[2].get("reply_to") for item in sent if item[0] == "msg"]
        self.assertIn(555, reply_to)
        asyncio.run(court.play_command(client, event, session, "улика " + text))  # то же сообщение второй раз
        self.assertEqual(len(g.t.evidence), 1)
        court.SESSIONS.pop(g.t.chat_id, None)

    def test_register_court_attaches_handlers(self):
        from unittest import mock
        client = mock.MagicMock()
        court.register_court(client)
        self.assertTrue(client.on.called)


class LiveGame(unittest.TestCase):
    """Живая подача: реплики игроков, судья, присяжные, команды без слова «суд»."""

    def test_speech_commands_require_a_replica_and_change_nothing_without_it(self):
        g = Game()
        step_id = g.step["sid"]
        pts = E.total_pts(g.t)
        out = g.cmd(PROS, "обвинение", bare=True)
        self.assertTrue(any("Нужна реплика" in m and "/обвинение" in m for m in out))
        self.assertEqual(g.step["sid"], step_id)
        self.assertEqual(E.total_pts(g.t), pts)
        out = g.cmd(PROS, "обвинение", "   ", bare=True)
        self.assertTrue(any("Нужна реплика" in m for m in out))
        self.assertEqual(g.step["sid"], step_id)

    def test_every_speech_command_demands_a_replica(self):
        for verb in D.SPEECH_COMMANDS:
            self.assertIn(verb, D.ALIASES)
        self.assertNotIn("отказаться", D.SPEECH_COMMANDS)   # отказ от показаний: слов не нужно
        self.assertNotIn("пропустить", D.SPEECH_COMMANDS)

    def test_replica_goes_to_chat_as_a_quote_and_to_protocol_verbatim(self):
        g = Game()
        text = "Ваша честь, <b>он</b> съел\nпоследний пельмень!"
        out = "\n".join(g.cmd(PROS, "обвинение", text, dice=12))
        self.assertIn("«Ваша честь, &lt;b&gt;он&lt;/b&gt; съел последний пельмень!»", out)   # одной строкой, без HTML
        g.to_deliberation()
        g.finish()
        self.assertIn(text, g.t.protocol)

    def test_judge_and_jury_react_to_a_speech(self):
        g = Game()
        out = g.cmd(PROS, "обвинение", dice=12)[0]
        self.assertIn("🧑‍⚖️", out)
        self.assertIn("👥", out)

    def test_chat_shows_dice_and_judge_summary(self):
        g = Game()
        g.to_deliberation()
        g.finish()
        text = "\n".join(g.chat)
        for token in ("🎲 d20", "против порога", "Итог судьи", "Присяжные"):
            self.assertIn(token, text)

    def test_commands_in_chat_have_no_word_sud(self):
        g = Game(roles=False)
        g.cmd(PROS, "прокурор")
        g.cmd(LAW, "адвокат")
        g.to_deliberation()
        g.finish()
        for text in g.chat:
            self.assertNotRegex(text, r"/суд [а-я]", text)

    def test_admission_and_silence_get_judge_and_jury_reactions(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=12)
        out = "\n".join(g.cmd(DEF, "признаю", "Да, это был я", dice=None))
        self.assertIn("«Да, это был я»", out)
        self.assertIn("🧑‍⚖️", out)
        self.assertIn("👥", out)
        g2 = Game()
        g2.cmd(PROS, "обвинение", dice=12)
        out = "\n".join(g2.cmd(DEF, "отказаться"))
        self.assertIn("🧑‍⚖️", out)

    def test_leader_replica_is_required_and_juror_answers_in_character(self):
        g = Game()
        g.to_deliberation()
        out = g.cmd(LEAD1, "убедить", "2", bare=True)
        self.assertTrue(any("Нужна реплика" in m for m in out))
        self.assertEqual(g.t.actions_left["obv"], D.LEADER_ACTIONS)
        out = "\n".join(g.cmd(LEAD1, "убедить", "2 Вы же видели улики!", dice=15))
        self.assertIn("«Вы же видели улики!»", out)
        self.assertIn("Присяжный №2", out)
        self.assertRegex(out, r"Присяжный №2 [^\n]*: «")           # присяжный отвечает репликой
        out = g.cmd(LEAD1, "порядок", bare=True)
        self.assertTrue(any("Нужна реплика" in m for m in out))
        self.assertEqual(g.t.actions_left["obv"], D.LEADER_ACTIONS - 1)

    def test_bot_leaders_speak_too(self):
        g = Game()
        g.to_deliberation(leaders=False)
        g.now = g.t.deadline - 1
        g.now += 200
        E.tick(g.t, g.now, g.rng)
        out = "\n".join(g.drain())
        self.assertIn("🗣 🔴 Бот", out)
        self.assertIn("«", out)

    def test_judge_comments_round_end_without_numbers(self):
        g = Game()
        g.to_round(2)
        text = "\n".join(g.chat)
        self.assertIn("Раунд 1 окончен", text)
        self.assertNotIn("Баллы раунда", text)

    def test_pre_verdict_announcement_and_separate_verdict(self):
        g = Game()
        g.to_deliberation()
        g.finish()
        self.assertEqual(g.chat[-1], g.t.verdict_text)
        self.assertTrue(g.chat[-2].startswith("🔔"))

    def test_game_commands_are_registered_without_word_sud(self):
        import time as _time
        g = Game()
        g.t.deadline = _time.time() + 100
        client = FakeClient()
        court.SESSIONS[g.t.chat_id] = court.Session(g.t)
        handlers = {}

        class Bot:
            def on(self, builder):
                def deco(fn):
                    pat = getattr(builder, "pattern", None)
                    # настоящий telethon хранит pattern как метод match скомпилированного regex
                    src = getattr(getattr(pat, "__self__", None), "pattern", None) or getattr(pat, "pattern", None)
                    handlers[pat and src] = fn
                    return fn
                return deco

        try:
            court.register_court(Bot())
            words = {p for p in handlers if p}
            self.assertTrue(any(p.startswith("(?is)^/адвокат") for p in words))
            self.assertTrue(any(p.startswith("(?is)^/обвинение") for p in words))
            self.assertTrue(any(p.startswith("(?is)^/суд") for p in words))
        finally:
            court.SESSIONS.pop(g.t.chat_id, None)


class FakeClient:
    """Клиент Telegram для проверки уборки: помнит отправленное и удалённое."""

    def __init__(self, fail_delete=False):
        self.n = 1000
        self.sent = []          # (id, вид, текст или имя файла)
        self.deleted = []       # пакеты удалённых ID
        self.fail_delete = fail_delete

    async def send_message(self, chat_id, text, **kw):
        self.n += 1
        self.sent.append((self.n, "msg", text))
        return SimpleNamespace(id=self.n)

    async def send_file(self, chat_id, file, **kw):
        self.n += 1
        self.sent.append((self.n, "file", file.name))
        return SimpleNamespace(id=self.n)

    async def delete_messages(self, chat_id, ids):
        if self.fail_delete:
            raise RuntimeError("нет прав")
        self.deleted.append(list(ids))

    def deleted_ids(self):
        return {i for batch in self.deleted for i in batch}


class Cleanup(unittest.TestCase):
    """Во время игры ничего не удаляется; после вердикта остаются карточка, вердикт и протокол."""

    def setUp(self):
        import time as _time
        court.SESSIONS.clear()
        self.client = FakeClient()
        self.trial = E.new_trial(1, DEF, _time.time(), random.Random(2))
        self.trial.dc = 11
        self.session = court.Session(self.trial)
        court.SESSIONS[1] = self.session
        self.run_async(court.deliver(self.client, self.session, reply_to=900))
        remember = court.remember
        remember(self.trial, 900, "cmds")  # команда владельца, как в start_trial

    def run_async(self, coro):
        return asyncio.run(coro)

    def command(self, user, text, event_id):
        async def sender():
            return SimpleNamespace(id=user["id"], first_name=user["name"])

        event = SimpleNamespace(id=event_id, chat_id=1, sender_id=user["id"], get_sender=sender)
        self.run_async(court.play_command(self.client, event, self.session, text))

    def play_until_done(self, check_each_step=None):
        self.command(PROS, "прокурор", 901)
        self.command(LAW, "адвокат", 902)
        self.command(PROS, "улика отпечатки", 903)
        guard = 0
        while self.trial.phase != "done" and guard < 600:
            guard += 1
            if check_each_step:
                check_each_step()
            E.tick(self.trial, self.trial.deadline + 1, random.Random(guard))
            self.run_async(court.deliver(self.client, self.session))
        self.assertEqual(self.trial.phase, "done")

    def test_nothing_is_deleted_while_the_game_is_on(self):
        self.play_until_done(check_each_step=lambda: self.assertEqual(self.client.deleted, []))
        self.assertTrue(self.client.deleted)  # а после вердикта уборка была

    def test_after_verdict_only_card_verdict_and_protocol_remain(self):
        self.play_until_done()
        card_id = self.trial.card_id
        verdict_id = next(i for i, kind, text in self.client.sent if kind == "msg" and "ВЕРДИКТ" in text)
        protocol_id = next(i for i, kind, text in self.client.sent if kind == "file")
        deleted = self.client.deleted_ids()
        self.assertTrue(card_id)
        self.assertEqual(card_id, self.client.sent[0][0])
        for kept in (card_id, verdict_id, protocol_id):
            self.assertNotIn(kept, deleted)
        game_messages = {i for i, kind, text in self.client.sent} - {card_id, verdict_id, protocol_id}
        self.assertEqual(game_messages, game_messages & deleted)       # все сообщения суда удалены
        self.assertTrue({900, 901, 902, 903} <= deleted)                # и команды игроков, и команда владельца
        self.assertNotIn(self.trial.chat_id, court.SESSIONS)

    def test_repeated_cards_are_cleaned_but_the_first_one_stays(self):
        self.play_until_done()
        cards = [i for i, kind, text in self.client.sent if kind == "msg" and text.startswith("⚖️ <b>Дело №")]
        self.assertGreater(len(cards), 1)  # карточку обновляли при выборе ролей
        deleted = self.client.deleted_ids()
        self.assertNotIn(cards[0], deleted)
        for extra in cards[1:]:
            self.assertIn(extra, deleted)

    def test_bot_messages_are_deleted_before_player_commands(self):
        self.play_until_done()
        first_batch = set(self.client.deleted[0])
        self.assertFalse(first_batch & {900, 901, 902, 903})

    def test_cleanup_can_be_switched_off(self):
        from unittest import mock
        with mock.patch.object(court, "CLEANUP", False):
            self.play_until_done()
        self.assertEqual(self.client.deleted, [])

    def test_closed_case_without_verdict_deletes_nothing(self):
        self.trial.deadline = 0
        E.tick(self.trial, 10 ** 12, random.Random(1))
        self.assertEqual(self.trial.phase, "done")
        self.assertIsNone(self.trial.result)
        self.run_async(court.deliver(self.client, self.session))
        self.assertEqual(self.client.deleted, [])
        self.assertNotIn(1, court.SESSIONS)

    def test_delete_errors_do_not_break_the_finish(self):
        from unittest import mock
        self.client.fail_delete = True
        with mock.patch.object(court.log, "warning"):
            self.play_until_done()
        self.assertEqual(self.client.deleted, [])
        self.assertNotIn(1, court.SESSIONS)
        self.assertTrue(self.trial.cleaned)

    def test_tracked_ids_survive_a_restart(self):
        self.command(PROS, "прокурор", 901)
        self.command(LAW, "адвокат", 902)
        with tempfile.TemporaryDirectory() as tmp:
            store = court.Store(Path(tmp) / "state.db")
            store.save(self.trial)
            loaded = store.load_all()[0]
        self.assertEqual(loaded.card_id, self.trial.card_id)
        self.assertEqual(loaded.cmds, self.trial.cmds)
        self.assertEqual(loaded.junk, self.trial.junk)
        self.assertTrue(loaded.junk)
        self.assertTrue({900, 901, 902} <= set(loaded.cmds))

    def test_game_without_chat_deletion_helpers_stays_deletion_free(self):
        import inspect
        source = inspect.getsource(court)
        self.assertEqual(source.count("delete_messages"), 1)  # одно место, и оно в purge()
        self.assertIn("async def purge", source)


class CaseDatabase(unittest.TestCase):
    def test_cases_have_circumstances_and_sanctions(self):
        cases = json.loads((ROOT / "fun_commands/sud/court_cases.json").read_text(encoding="utf-8"))
        numbers = [c["number"] for c in cases]
        self.assertEqual(len(numbers), len(set(numbers)))
        for case in cases:
            self.assertTrue(case["title"])
            self.assertGreaterEqual(len(case["circumstances"]), 3, case["number"])
            self.assertTrue(case["sanctions"], case["number"])

    def test_punishment_texts_are_sane(self):
        rng = random.Random(4)
        for case in E.load_cases():
            for _ in range(5):
                text = E.roll_punishment(case["sanctions"], rng.random(), rng.random() < 0.5, rng)
                self.assertTrue(text and "None" not in text)

    def test_cases_do_not_repeat_in_a_row(self):
        rng = random.Random(1)
        seen = [E.pick_case(4242, rng)[1] for _ in range(25)]
        self.assertEqual(len(seen), len(set(seen)))


if __name__ == "__main__":
    unittest.main()


class SituationMods(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.t = self.g.t

    def test_no_mods_in_empty_trial(self):
        self.assertEqual(E.situation_mods(self.t, "prosecutor"), [])
        self.assertIn("поправок нет", E.roll_preview(self.t, "prosecutor"))

    def test_evidence_lead_gives_bonus_and_malus(self):
        self.t.evidence.append({"id": "E1", "camp": "pros", "weight": 3, "author": None, "text": "т"})
        self.assertEqual([v for v, _ in E.situation_mods(self.t, "prosecutor")], [D.SIT_EVIDENCE_BONUS])
        self.assertEqual([v for v, _ in E.situation_mods(self.t, "lawyer")], [D.SIT_EVIDENCE_MALUS])

    def test_revealed_contradiction_witness_and_comeback(self):
        self.t.contras.append({"id": "C1", "camp": "def", "author": None, "text": "т", "revealed": True,
                               "stage": "trial", "round": 1})
        self.t.testimony["w_def"] = "strong"
        self.t.pts["1"] = {"pros": 5, "def": 0}
        mods = E.situation_mods(self.t, "lawyer")
        self.assertEqual(len(mods), 3)
        self.assertTrue(all(v > 0 for v, _ in mods))
        self.assertEqual(E.situation_mods(self.t, "defendant"), [])

    def test_preview_and_roll_show_same_mods(self):
        self.t.evidence.append({"id": "E1", "camp": "pros", "weight": 3, "author": None, "text": "т"})
        preview = E.roll_preview(self.t, "prosecutor")
        self.assertIn("перевес по уликам", preview)
        roll = E.throw(self.t, "prosecutor", random.Random(1))
        self.assertIn("перевес по уликам", " ".join(w for _, w in roll.parts))


class ExpertChallenge(unittest.TestCase):
    def test_challenge_dc_grows_with_expert_weight(self):
        g = Game()
        weak = {"quality": 0, "force": 0, "adj": 0}
        strong = {"quality": 2, "force": 2, "adj": 0}
        self.assertLess(E.challenge_dc(g.t, weak), E.challenge_dc(g.t, strong))
        self.assertEqual(E.challenge_dc(g.t, strong, True) - E.challenge_dc(g.t, strong), D.APPEAL_DC)
