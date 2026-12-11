import asyncio
import json
import random
import re
import sys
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
        for kind in ("crit_ok", "ok", "neutral", "fail", "crit_fail"):
            self.assertTrue(L.JURY_HEADERS[kind])
            self.assertGreaterEqual(len(L.JURY_REACTIONS[kind]), 4)
        for side in ("prosecutor", "lawyer", "defendant"):
            for outcome in ("ok", "fail"):
                self.assertTrue(L.LEAD_INS[(side, outcome)])
        self.assertTrue(L.FLOOR_DEFENDANT and L.CROSS_QUESTIONS and L.CROSS_ANNOUNCE)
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
        self.assertEqual(seen, set(L.SHOUTS) - {"Objection!"})  # без хода соперника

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





# ───────────── Присяжные, показания, события, голосование ─────────────

sys.path.insert(0, str(ROOT / "tools"))
import court_sim as sim  # noqa: E402
from fun_commands import court_data as D  # noqa: E402


def jury_trial(scores=None, rng=None):
    """Заседание без Telegram; scores задаёт шкалу присяжных вручную."""
    trial = court.new_trial(rng or random.Random(1),
                            prosecutor=sim.PROSECUTOR, lawyer=sim.LAWYER)
    if scores is not None:
        for j, s in zip(trial.jury, scores):
            j.score = j.start = s
            j.gain = 1.0
    return trial


class JuryEngine(unittest.TestCase):
    def test_twelve_jurors_two_of_each_type_start_near_zero(self):
        rng = random.Random(5)
        for _ in range(300):
            jury = court.make_jury(rng)
            self.assertEqual(len(jury), 12)
            for kind in D.TYPE_ORDER:
                self.assertEqual(sum(j.kind == kind for j in jury), 2)
            self.assertTrue(all(abs(j.score) <= 1 for j in jury))
            self.assertLessEqual(abs(sum(j.score for j in jury)), D.START_BALANCE)
            self.assertEqual(len({j.num for j in jury}), 12)

    def test_scale_and_single_step_limits(self):
        rng = random.Random(2)
        trial = jury_trial()
        for _ in range(40):
            before = [j.score for j in trial.jury]
            court.jury_apply(trial, (9, 9, 9, 9, 9, 9), 2, "event", "x", rng=rng)
            for old, j in zip(before, trial.jury):
                self.assertLessEqual(abs(j.score - old), D.MAX_STEP)
                self.assertLessEqual(abs(j.score), D.SCALE)
        for _ in range(40):
            court.jury_apply(trial, (-9,) * 6, 2, "event", "x", rng=rng)
        self.assertTrue(all(-D.SCALE <= j.score <= D.SCALE for j in trial.jury))

    def test_extreme_opinions_move_slower(self):
        rng = random.Random(3)
        self.assertEqual(court.Juror(1, "empath", score=4).shift(2, rng), 1)
        self.assertEqual(court.Juror(1, "empath", score=3).shift(2, rng), 2)
        self.assertEqual(court.Juror(1, "empath", score=5).shift(-2, rng), -2)  # назад — без ослабления
        self.assertEqual(court.Juror(1, "empath", score=6).shift(2, rng), 0)

    def test_repeating_one_action_loses_force(self):
        means = [0.0, 0.0, 0.0]
        rng = random.Random(7)
        for _ in range(300):
            trial = jury_trial([0] * 12, rng)
            for step in range(3):
                impact = court.jury_apply(trial, (1,) * 6, 2, "prosecutor", "probe",
                                          rng=rng, fatigue=("prosecutor", "probe"))
                means[step] += impact.total / 300
        self.assertGreater(means[0], means[1] + 1)
        self.assertGreater(means[1], means[2] + 1)

    def test_one_action_is_counted_once(self):
        trial = jury_trial([0] * 12)
        first = court.jury_apply(trial, (1,) * 6, 1, "prosecutor", "accusation",
                                 key=("roll", 1, "prosecutor", "main"))
        snapshot = [j.score for j in trial.jury]
        again = court.jury_apply(trial, (1,) * 6, 1, "prosecutor", "accusation",
                                 key=("roll", 1, "prosecutor", "main"))
        self.assertIsNotNone(first)
        self.assertIsNone(again)
        self.assertEqual(snapshot, [j.score for j in trial.jury])
        self.assertEqual(len(trial.impacts), 1)

    def test_tables_are_complete_and_types_differ(self):
        for kind, spec in D.ACTIONS.items():
            for name in ("good", "bad"):
                table = spec[name]
                self.assertEqual(len(table), 6, (kind, name))
                self.assertTrue(all(x >= 0 for x in table), (kind, name))
                self.assertGreater(len(set(table)), 1, f"{kind}/{name}: все типы одинаковы")
            self.assertIn(spec["side"], court.SIDES)
            self.assertIn(kind, D.MOMENTS)
        for kind, table in D.FIXED_EFFECTS.items():
            self.assertEqual(len(table), 6)
        # скептик острее всех реагирует на найденные противоречия
        good = court.effect_table("expose", "ok")
        self.assertEqual(max(good), good[D.TYPE_ORDER.index("skeptic")])
        # одно выступление давит на типы по-разному, а провал бьёт по выступающему
        self.assertTrue(all(x >= 0 for x in court.effect_table("probe", "ok")))
        self.assertTrue(all(x <= 0 for x in court.effect_table("probe", "fail")))
        self.assertTrue(all(x <= 0 for x in court.effect_table("testimony", "ok")))
        self.assertTrue(all(x >= 0 for x in court.effect_table("testimony", "crit_fail")))

    def test_roll_bands(self):
        def roll(natural, dc=11, mod=0):
            total = natural + mod
            return court.Roll([natural], natural, mod, total,
                              natural == 20 or (natural != 1 and total >= dc), False, dc)
        self.assertEqual(roll(20).band, "crit_ok")
        self.assertEqual(roll(1).band, "crit_fail")
        self.assertEqual(roll(15).band, "ok")
        self.assertEqual(roll(11).band, "neutral")
        self.assertEqual(roll(10).band, "neutral")
        self.assertEqual(roll(8).band, "fail")
        self.assertEqual(court.Roll([12], 12, 0, 12, True).band, "ok")   # без СЛ — по успеху

    def test_roll_effect_depends_on_outcome_strength(self):
        rng = random.Random(4)
        sums = {}
        for band in ("crit_ok", "ok", "neutral", "fail", "crit_fail"):
            total = 0
            for _ in range(200):
                trial = jury_trial([0] * 12, rng)
                total += court.jury_apply(
                    trial, court.effect_table("accusation", band), 1, "prosecutor",
                    "accusation", rng=rng).total
            sums[band] = total / 200
        self.assertGreater(sums["crit_ok"], sums["ok"])
        self.assertGreater(sums["ok"], sums["neutral"])
        self.assertGreater(sums["neutral"], 0)
        self.assertLess(sums["neutral"], sums["ok"] / 2)
        self.assertLess(sums["fail"], 0)
        self.assertLess(sums["crit_fail"], sums["fail"])


class Statements(unittest.TestCase):
    def test_parse_defendant(self):
        p = court.parse_defendant
        self.assertEqual(p(None), ("testify", ""))
        self.assertEqual(p("Признаю."), ("admit", ""))
        self.assertEqual(p("признаю, я сорвался"), ("admit", "я сорвался"))
        self.assertEqual(p("МОЛЧУ"), ("silent", ""))
        self.assertEqual(p("подтверждаю"), ("confirm", ""))
        self.assertEqual(p("меняю я был дома"), ("change", "я был дома"))
        self.assertEqual(p("Я не виноват"), ("testify", "Я не виноват"))
        self.assertEqual(p("молчунья я не была"), ("testify", "молчунья я не была"))

    def make(self):
        return jury_trial([0] * 12)

    def test_silence_never_changes_position_or_hurts(self):
        trial = self.make()
        before = [j.score for j in trial.jury]
        court.defendant_turn(trial, 1, "statement", "молчу")
        self.assertEqual(court.effective_stance(trial), "silent")
        self.assertEqual(before, [j.score for j in trial.jury])
        self.assertIsNone(trial.log[-1].roll)
        self.assertEqual(trial.contradictions, [])
        court.defendant_turn(trial, 1, "statement", "Я не виноват и могу это подробно объяснить суду")
        court.defendant_turn(trial, 2, "statement", "молчу")
        self.assertEqual(court.effective_stance(trial), "deny")   # молчание не отменяет отрицание
        self.assertEqual(trial.contradictions, [])

    def test_timeout_and_absence_are_silence_not_confession(self):
        for kwargs in ({"timed_out": True}, {"absent": True}):
            trial = self.make()
            turn = court.defendant_turn(trial, 1, "statement", "признаю", **kwargs)
            self.assertEqual(trial.statements[-1].stance, "silent")
            self.assertNotIn("admitted", trial.flags)
            self.assertIsNone(turn.roll)
            self.assertIn("признани", turn.line.lower())

    def test_admission_does_not_roll_and_is_not_a_guaranteed_conviction(self):
        trial = self.make()
        turn = court.defendant_turn(trial, 1, "statement", "признаю")
        self.assertIsNone(turn.roll)
        self.assertEqual(court.effective_stance(trial), "admit")
        self.assertGreater(sum(j.score for j in trial.jury), 0)
        # даже при признании адвокат и присяжные оставляют шанс на оправдание
        rate, _, _ = sim.rate(300, seed=3, defendant=sim.admit, modes={"lawyer": "win"})
        self.assertLess(rate, 0.9)

    def test_repeating_the_same_admission_adds_little(self):
        rng = random.Random(9)
        first = second = 0
        for _ in range(200):
            trial = jury_trial([0] * 12, rng)
            court.defendant_turn(trial, 1, "statement", "признаю", rng=rng)
            first += trial.impacts[-1].total
            court.defendant_turn(trial, 2, "statement", "подтверждаю", rng=rng)
            second += trial.impacts[-1].total
        self.assertGreater(first, 3 * second)

    def test_clarification_is_not_punished_but_change_and_flip_are_recorded(self):
        trial = self.make()
        court.defendant_turn(trial, 1, "statement", "Весь вечер я был дома и смотрел фильм")
        court.defendant_turn(trial, 2, "statement", "Я был дома, фильм смотрел допоздна")
        self.assertEqual(trial.statements[-1].kind, "clarify")
        self.assertEqual(trial.contradictions, [])
        self.assertIn("Уточнение", "\n".join(trial.log[-1].extra))

        court.defendant_turn(trial, 3, "answer", "меняю Я вообще был в магазине")
        self.assertEqual([c.kind for c in trial.contradictions], ["change"])
        self.assertEqual(trial.contradictions[0].severity, 1)

        court.defendant_turn(trial, 4, "last", "признаю")
        self.assertEqual([c.kind for c in trial.contradictions], ["change", "shift"])

        trial = self.make()
        court.defendant_turn(trial, 1, "statement", "признаю")
        court.defendant_turn(trial, 2, "statement", "Я ничего не делал и готов это доказать")
        self.assertEqual(trial.contradictions[0].kind, "retract")
        self.assertEqual(trial.contradictions[0].severity, 2)

    def test_bot_does_not_judge_the_meaning_of_words(self):
        trial = self.make()
        court.defendant_turn(trial, 1, "statement", "Я вернулся домой в 8 вечера и никуда не выходил")
        court.defendant_turn(trial, 3, "answer", "Я вернулся домой в 11 вечера, пока гулял")
        self.assertEqual(trial.statements[-1].kind, "clarify")
        self.assertEqual(trial.contradictions, [])

    def test_tactics_are_chosen_automatically(self):
        trial = self.make()
        self.assertEqual(court.prosecutor_kind(trial, 1), "accusation")
        self.assertEqual(court.prosecutor_kind(trial, 2), "evidence_review")   # подсудимый молчал
        court.defendant_turn(trial, 1, "statement", "Я не виноват и могу это подробно объяснить суду")
        self.assertEqual(court.prosecutor_kind(trial, 2), "probe")
        self.assertEqual(court.prosecutor_kind(trial, 3), "cross_review")
        self.assertEqual(court.prosecutor_kind(trial, 4), "closing_pros")
        self.assertEqual(court.lawyer_kind(trial, 4), "closing_def")

        trial.def_last = {"act": "testify", "band": "ok"}
        self.assertEqual(court.lawyer_kind(trial, 1), "amplify")
        trial.def_last = {"act": "testify", "band": "fail"}
        self.assertEqual(court.lawyer_kind(trial, 1), "rehabilitate")
        trial.def_last = {"act": "silent", "band": None}
        self.assertEqual(court.lawyer_kind(trial, 1), "weakness")
        trial.def_last = {"act": "admit", "band": None}
        self.assertEqual(court.lawyer_kind(trial, 1), "mitigate")
        self.assertEqual(court.prosecutor_kind(jury_trial_admit(), 2), "press_confession")

        trial.contradictions.append(court.Contradiction("change", 1, 2))
        self.assertEqual(court.lawyer_kind(trial, 2), "explain")
        self.assertEqual(court.prosecutor_kind(trial, 3), "expose")

    def test_unexplained_contradictions_help_the_prosecutor_until_explained(self):
        trial = self.make()
        trial.contradictions.append(court.Contradiction("change", 1, 2))
        mods, _ = court.build_mods(trial, "prosecutor", "expose")
        self.assertIn(("противоречия", 1), mods)
        trial.contradictions[0].explained = True
        mods, _ = court.build_mods(trial, "prosecutor", "expose")
        self.assertNotIn(("противоречия", 1), mods)

    def test_lawyer_can_explain_a_contradiction(self):
        trial = self.make()
        trial.contradictions.append(court.Contradiction("change", 1, 2))
        with mock.patch.object(court.random, "randint", return_value=17):
            court.resolve_turn(trial, "lawyer", 2)
        self.assertEqual(trial.log[-1].kind, "explain")
        self.assertTrue(trial.contradictions[0].explained)

        trial = self.make()
        trial.contradictions.append(court.Contradiction("change", 1, 2))
        with mock.patch.object(court.random, "randint", return_value=3):
            court.resolve_turn(trial, "lawyer", 2)
        self.assertFalse(trial.contradictions[0].explained)   # провал не объясняет


def jury_trial_admit():
    trial = jury_trial([0] * 12)
    court.defendant_turn(trial, 1, "statement", "признаю")
    return trial


class Events(unittest.TestCase):
    def test_library_size_and_shape(self):
        events = D.EVENTS
        self.assertGreaterEqual(len(events), 24)
        self.assertEqual(len({e["id"] for e in events}), len(events))
        for cat in D.CATEGORIES:
            self.assertGreaterEqual(sum(e["cat"] == cat for e in events), 5, cat)
        for e in events:
            self.assertTrue(e["title"] and e["text"], e["id"])
            self.assertEqual(len(e["jury"]), 6, e["id"])
            self.assertTrue(all(abs(v) <= D.MAX_STEP for v in e["jury"]), e["id"])
            self.assertLessEqual(abs(sum(e["jury"])), 5, f"{e['id']}: событие слишком решающее")
            self.assertTrue(set(e.get("next", {})) <= set(court.SIDES), e["id"])
            self.assertTrue(all(abs(v) <= 1 for v in e.get("next", {}).values()), e["id"])
            self.assertIn(e.get("fx"), (None, "drift", "reset_momentum", "explain_one"))
            self.assertLessEqual(len(e["text"]), 220, e["id"])

    def test_library_is_not_tilted_to_one_side(self):
        sums = [sum(e["jury"]) for e in D.EVENTS]
        self.assertLess(abs(sum(sums) / len(sums)), 0.7)
        self.assertGreaterEqual(sum(s > 0 for s in sums), 6)
        self.assertGreaterEqual(sum(s < 0 for s in sums), 6)
        self.assertGreaterEqual(sum(s == 0 for s in sums), 4)   # нейтральные и спорные

    def test_each_event_changes_each_juror_by_at_most_two(self):
        rng = random.Random(8)
        for e in D.EVENTS:
            trial = jury_trial([0] * 12, rng)
            for j in trial.jury:
                j.gain = 1.2
            court.apply_event(trial, e, 2, rng)
            self.assertTrue(all(abs(j.score) <= D.MAX_STEP for j in trial.jury), e["id"])
            self.assertLessEqual(abs(sum(j.score for j in trial.jury)), 12, e["id"])

    def test_events_are_not_equally_effective_against_all_types(self):
        for e in D.EVENTS:
            if any(e["jury"]):
                self.assertGreater(len(set(e["jury"])), 1, e["id"])

    def test_event_conditions_keep_the_story_consistent(self):
        by_id = {e["id"]: e for e in D.EVENTS}
        trial = jury_trial([0] * 12)
        # версия о времени событий не звучит после признания вины
        court.defendant_turn(trial, 1, "statement", "признаю")
        self.assertFalse(court.event_allowed(by_id["B4"], trial, 2))
        self.assertFalse(court.event_allowed(by_id["B2"], trial, 2))
        self.assertFalse(court.event_allowed(by_id["B1"], trial, 2))
        self.assertTrue(court.event_allowed(by_id["C6"], trial, 2))

        trial = jury_trial([0] * 12)   # подсудимый молчал: свидетелю защиты подтверждать нечего
        court.defendant_turn(trial, 1, "statement", "молчу")
        self.assertFalse(court.event_allowed(by_id["B2"], trial, 2))
        self.assertFalse(court.event_allowed(by_id["C8"], trial, 2))
        self.assertTrue(court.event_allowed(by_id["B4"], trial, 2))

        trial.flags.add("w_pros")      # есть свидетель обвинения: версию о времени не вводим
        self.assertFalse(court.event_allowed(by_id["B4"], trial, 2))

        trial = jury_trial([0] * 12)
        trial.circumstance = "Подсудимый написал в общий чат длинное сообщение"
        self.assertTrue(court.event_allowed(by_id["B6"], trial, 2))
        trial.circumstance = "Подсудимый съел чужой борщ"
        self.assertFalse(court.event_allowed(by_id["B6"], trial, 2))

        for e in D.EVENTS:             # только 2 и 3 раунды
            self.assertFalse(court.event_allowed(e, trial, 1))
            self.assertFalse(court.event_allowed(e, trial, 4))

    def test_two_events_per_trial_never_repeat_and_vary_category(self):
        rng = random.Random(11)
        same = 0
        for _ in range(400):
            trial = jury_trial(rng=rng)
            a = court.do_event(trial, 2, rng)
            b = court.do_event(trial, 3, rng)
            self.assertNotEqual(a.event["id"], b.event["id"])
            same += a.event["cat"] == b.event["cat"]
        self.assertLess(same / 400, 0.25)

    def test_event_modifier_is_spent_by_the_next_roll(self):
        trial = jury_trial([0] * 12)
        ev = next(e for e in D.EVENTS if e["id"] == "A1")
        note = court.apply_event(trial, ev, 2)
        self.assertIn("прокурора +1", note.hint)
        mods, _ = court.build_mods(trial, "prosecutor", "accusation")
        self.assertEqual(sum(v for _, v in mods), 1)
        mods, _ = court.build_mods(trial, "prosecutor", "accusation")
        self.assertEqual(sum(v for _, v in mods), 0)       # один раз
        self.assertEqual(trial.pending["prosecutor"], [])

    def test_special_effects(self):
        by_id = {e["id"]: e for e in D.EVENTS}
        trial = jury_trial([4, -4, 3, 0, 1, 2, -2, 5, 0, 0, 0, 0])
        court.apply_event(trial, by_id["D1"], 2)
        self.assertEqual([j.score for j in trial.jury], [3, -3, 2, 0, 1, 1, -1, 4, 0, 0, 0, 0])
        trial.seq.append(("pros", court.Roll([20], 20, 0, 20, True)))
        court.apply_event(trial, by_id["D3"], 3)
        self.assertEqual(trial.seq, [])
        trial.contradictions.append(court.Contradiction("change", 1, 2))
        court.apply_event(trial, by_id["A4"], 3)
        self.assertTrue(trial.contradictions[0].explained)

    def test_event_is_shown_in_telegram_style(self):
        trial = jury_trial([0] * 12)
        note = court.apply_event(trial, D.EVENTS[0], 2)
        text = court.event_text(note)
        self.assertIn("СОБЫТИЕ", text)
        self.assertIn(D.EVENTS[0]["title"], text)
        self.assertEqual(trial.log[-1], note)


class Votes(unittest.TestCase):
    def test_thresholds(self):
        trial = jury_trial([3, 2, 6, -2, -3, -6, 2, 2, -2, -2, 3, -3])
        result = court.deliberate(trial)
        self.assertEqual(result["guilty_votes"], 6)
        self.assertEqual(result["innocent_votes"], 6)
        self.assertEqual(result["undecided"], 0)
        trial = jury_trial([3] * 12)
        self.assertEqual(court.deliberate(trial)["guilty_votes"], 12)
        trial = jury_trial([-2] * 12)
        self.assertEqual(court.deliberate(trial)["guilty_votes"], 0)

    def test_tie_is_decided_by_overall_opinion_then_presumption(self):
        trial = jury_trial([4] * 6 + [-2] * 6)
        result = court.deliberate(trial)
        self.assertEqual((result["guilty_votes"], result["innocent_votes"]), (6, 6))
        self.assertTrue(result["guilty"])
        self.assertEqual(result["tiebreak"], "opinion")
        trial = jury_trial([2] * 6 + [-4] * 6)
        result = court.deliberate(trial)
        self.assertFalse(result["guilty"])
        self.assertEqual(result["tiebreak"], "opinion")
        trial = jury_trial([2] * 6 + [-2] * 6)
        result = court.deliberate(trial)
        self.assertFalse(result["guilty"])
        self.assertEqual(result["tiebreak"], "presumption")

    def test_undecided_jurors_do_not_always_vote_one_way(self):
        rng = random.Random(21)
        guilty_counts = []
        for _ in range(400):
            trial = jury_trial([0] * 12, rng)
            result = court.deliberate(trial, rng)
            self.assertEqual(result["undecided"], 12)
            guilty_counts.append(result["guilty_votes"])
        mean = sum(guilty_counts) / len(guilty_counts)
        self.assertTrue(5 <= mean <= 7, mean)
        self.assertGreater(len(set(guilty_counts)), 6)
        for score in (-1, 1):
            votes = [court.undecided_vote(court.Juror(1, "impartial", score=score), jury_trial(), rng)
                     for _ in range(400)]
            self.assertTrue(any(votes) and not all(votes))

    def test_juror_type_only_nudges_the_vote(self):
        rng = random.Random(22)
        trial = jury_trial()
        for kind in D.TYPE_ORDER:
            votes = [court.undecided_vote(court.Juror(1, kind, score=0), trial, rng)
                     for _ in range(500)]
            self.assertTrue(0.25 < sum(votes) / 500 < 0.75, kind)
        # обвинительный присяжный с отрицательной шкалой не обязан голосовать за обвинение
        trial = jury_trial([-3] + [0] * 11)
        trial.jury[0].kind = "accusatory"
        self.assertFalse(court.deliberate(trial)["votes"][0][1])

    def test_skeptic_and_empath_follow_the_course_of_trial(self):
        trial = jury_trial()
        self.assertEqual(court.type_bias("skeptic", trial), 0)
        trial.contradictions.append(court.Contradiction("change", 1, 2))
        self.assertEqual(court.type_bias("skeptic", trial), 1)
        trial.contradictions[0].explained = True
        self.assertEqual(court.type_bias("skeptic", trial), -1)
        self.assertEqual(court.type_bias("empath", trial), 0)
        trial.flags.add("remorse")
        self.assertEqual(court.type_bias("empath", trial), -1)
        trial.flags.add("evidence_pro")
        self.assertEqual(court.type_bias("legalist", trial), 1)

    def test_every_trial_ends_with_a_verdict(self):
        rng = sim.SimRng(31)
        for policy in (sim.deny, sim.admit, sim.silent, sim.flip, sim.mixed):
            for _ in range(60):
                result, trial = sim.play(rng, defendant=policy)
                self.assertIsInstance(result["guilty"], bool)
                self.assertEqual(result["guilty_votes"] + result["innocent_votes"], 12)
                self.assertTrue(all(abs(j.score) <= 6 for j in trial.jury))

    def test_card_has_everything_and_fits_a_caption(self):
        rng = sim.SimRng(41)
        for _ in range(80):
            result, trial = sim.play(rng, defendant=sim.mixed)
            trial.accused.first_name = "Очень Длинное Имя " * 3
            text = court.final_text(trial, result)
            body = court.plain(text)
            self.assertLessEqual(len(body), 1024)
            for part in ("ИТОГИ СУДЕБНОГО РАЗБИРАТЕЛЬСТВА", "Дело №", "Подсудимый:", "Прокурор:",
                         "Адвокат:", "Обвинительный приговор:", "Оправдательный приговор:"):
                self.assertIn(part, body)
            self.assertEqual("ВИНОВЕН." in body, result["guilty"])
            self.assertEqual("ОПРАВДАН." in body, not result["guilty"])
            self.assertEqual("НАКАЗАНИЕ" in body, result["guilty"])
            self.assertIn("КЛЮЧЕВЫЕ МОМЕНТЫ", body)

    def test_statistics_show_every_juror_after_the_trial(self):
        rng = sim.SimRng(42)
        result, trial = sim.play(rng, defendant=sim.flip)
        text = court.stats_text(trial, result)
        self.assertIn("СТАТИСТИКА СОВЕЩАНИЯ", text)
        for j in trial.jury:
            self.assertIn(f"№{j.num:>2}", text)
        self.assertIn("Влияние событий и выступлений", text)
        self.assertIn("Показания:", text)

    def test_mitigating_circumstances_soften_the_sentence(self):
        rng = random.Random(51)
        trial = jury_trial([3] * 12, rng)
        result = court.deliberate(trial, rng)
        trial.case = {"number": "158", "title": "t", "sanctions": {"prison": [2, 60]}}
        hard = [court.final_text(trial, result, random.Random(i)) for i in range(60)]
        trial.flags.add("mitigating")
        soft = [court.final_text(trial, result, random.Random(i)) for i in range(60)]
        self.assertTrue(all("условно" in t for t in soft))
        self.assertTrue(any("условно" not in t for t in hard))
        self.assertTrue(all("смягчающие" in t for t in soft))


class Balance(unittest.TestCase):
    """Статистика на тысячах заседаний: ни один сценарий не решён заранее."""
    N = 500

    def rate(self, **kwargs):
        return sim.rate(self.N, seed=1234, **kwargs)

    def test_defendant_strategies(self):
        deny, _, _ = self.rate(defendant=sim.deny)
        silent, _, _ = self.rate(defendant=sim.silent)
        admit, _, _ = self.rate(defendant=sim.admit)
        flip, _, _ = self.rate(defendant=sim.flip)
        self.assertTrue(0.25 < deny < 0.65, deny)
        self.assertTrue(0.25 < silent < 0.65, silent)
        self.assertTrue(0.55 < admit < 0.95, admit)       # признание сильно, но не гарантия
        self.assertTrue(0.45 < flip < 0.9, flip)
        self.assertLess(flip, admit + 0.05)               # смена показаний не равна признанию
        self.assertGreater(flip, deny)                    # но противоречия ощутимы

    def test_sweeps_are_strong_but_not_certain(self):
        pros, votes, _ = self.rate(modes={"prosecutor": "win"})
        self.assertTrue(0.75 < pros < 0.995, pros)        # выигрыш всех раундов — хорошие шансы
        lawyer, _, _ = self.rate(modes={"lawyer": "win"})
        defendant, _, _ = self.rate(modes={"defendant": "win"})
        self.assertTrue(0.03 < lawyer < 0.4, lawyer)
        self.assertTrue(0.03 < defendant < 0.4, defendant)
        even, _, unanimous = self.rate()
        self.assertLess(unanimous, 0.2)

    def test_events_matter_but_do_not_decide(self):
        pro, _, _ = self.rate(events=sim.tilted(1))
        con, _, _ = self.rate(events=sim.tilted(-1))
        base, _, _ = self.rate()
        self.assertTrue(0.4 < pro < 0.9, pro)
        self.assertTrue(0.1 < con < 0.6, con)
        self.assertGreater(pro, base)
        self.assertLess(con, base)

    def test_jury_makeup_does_not_decide_the_outcome(self):
        rng = sim.SimRng(77)
        results = {-1: [0, 0], 0: [0, 0], 1: [0, 0]}
        for _ in range(1500):
            result, trial = sim.play(rng, defendant=sim.deny, events=[])
            start = sum(j.start for j in trial.jury)
            results[start][0] += result["guilty"]
            results[start][1] += 1
        rates = [g / n for g, n in (results[-1], results[1]) if n > 100]
        self.assertTrue(len(rates) == 2)
        self.assertLess(abs(rates[0] - rates[1]), 0.2)

    def test_players_arguments_help_a_little(self):
        base, _, _ = self.rate(defendant=sim.deny)
        argued, _, _ = self.rate(defendant=sim.deny, arguing=True)
        self.assertTrue(0.2 < argued < 0.8, argued)



# ───────────── Прогон заседания на фейковом клиенте ─────────────

class FakeNewMessage:
    def __init__(self, pattern=None, **kwargs):
        self.pattern = re.compile(pattern)


class FakeChatAction:
    """Заглушка events.ChatAction: telethon получает сам класс."""


class FakeClient:
    def __init__(self):
        self.handlers = []
        self.action_handlers = []
        self.sent = []
        self.edits = []
        self.deleted = []
        self.files = []

    def on(self, builder):
        def decorator(fn):
            if builder is FakeChatAction:
                self.action_handlers.append(fn)
            else:
                self.handlers.append((builder.pattern, fn))
            return fn
        return decorator

    async def send_human_message(self, chat_id, text, **kwargs):
        msg = SimpleNamespace(id=1000 + len(self.sent), text=text,
                              reply_to=kwargs.get("reply_to"))
        self.sent.append(msg)
        return msg

    async def send_file(self, chat_id, file, **kwargs):
        msg = SimpleNamespace(id=1000 + len(self.sent), text=kwargs["caption"],
                              reply_to=kwargs.get("reply_to"))
        self.sent.append(msg)
        self.files.append((file.name, file.getvalue().decode("utf-8-sig")))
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
    return FakeEvent("привет", sender)


def left(user_id):
    return SimpleNamespace(chat_id=CHAT, user_left=True, user_kicked=False,
                           user_id=user_id, user_ids=[user_id])


class LeaveHandlerRegistration(unittest.TestCase):
    def test_leave_handler_bypasses_the_message_only_wrapper_of_main(self):
        """main.py подменяет client.add_event_handler обёрткой, рассчитанной на
        сообщения; на событиях выхода из чата она падает (нет sender_id)."""
        class RealLikeClient(FakeClient):
            def add_event_handler(self, callback, event=None):
                self.direct.append((callback.__name__, event))

        client = RealLikeClient()
        client.direct = []
        client.add_event_handler = lambda *a, **k: self.fail("обёртка main.py не должна вызываться")
        with mock.patch.object(court, "events",
                               SimpleNamespace(NewMessage=FakeNewMessage, ChatAction=FakeChatAction)):
            court.register_court(client)
        self.assertEqual(client.direct, [("court_leave_handler", FakeChatAction)])
        self.assertEqual(len(client.handlers), 3)      # три команды идут обычным путём


class Session(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = FakeClient()
        patcher = mock.patch.object(
            court, "events",
            SimpleNamespace(NewMessage=FakeNewMessage, ChatAction=FakeChatAction))
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in (("RECRUIT_SECONDS", 0.3), ("TURN_SECONDS", 0.3),
                            ("QUESTION_SECONDS", 0.3), ("VERDICT_PAUSE", 0)):
            p = mock.patch.object(court, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(court.random, "uniform", return_value=0.0)   # дежурные без пауз
        p.start()
        self.addCleanup(p.stop)
        court.TRIALS.clear()
        court.register_court(self.client)
        self.accused = user(1, "Иван")
        self.prosecutor = user(2, "Пётр")
        self.lawyer = user(3, "Анна")
        self.trial = None

    @property
    def everyone(self):
        return {"prosecutor": self.prosecutor, "lawyer": self.lawyer,
                "defendant": self.accused}

    async def dispatch(self, event):
        for pattern, fn in self.client.handlers:
            match = pattern.match(event.text)
            if match:
                event.pattern_match = match
                await fn(event)

    async def start_trial(self):
        event = FakeEvent("/суд", self.prosecutor, reply=make_reply(self.accused))
        return asyncio.create_task(self.dispatch(event))

    async def join(self, task, prosecutor=True, lawyer=True):
        await asyncio.sleep(0.05)
        if prosecutor:
            await self.dispatch(FakeEvent("/суд прокурор", self.prosecutor))
        if lawyer:
            await self.dispatch(FakeEvent("/суд адвокат", self.lawyer))

    async def play_rolls(self, task, players, text_for=None, on_wait=None):
        """Бросает кубик за того, чей сейчас ход, пока заседание не закончится."""
        while not task.done():
            trial = court.TRIALS.get(CHAT)
            if trial is not None:
                self.trial = trial
            if trial and trial.waiting:
                if on_wait is not None:
                    await on_wait(trial)
                who = players.get(trial.waiting)
                if who is not None and trial.waiting:
                    text = text_for(trial.waiting, trial) if text_for else ""
                    await self.dispatch(FakeEvent(f"/бросок {text}".strip(), who))
            await asyncio.sleep(0.01)
        await task

    async def run_full(self, text_for=None, players=None, join=(True, True), on_wait=None):
        task = await self.start_trial()
        await self.join(task, *join)
        await self.play_rolls(task, self.everyone if players is None else players, text_for, on_wait)
        return self.client.files[0][1] if self.client.files else ""

    def turns(self):
        """Тексты сообщений о ходах."""
        return "\n".join(m.text for m in self.client.sent if "· раунд " in m.text)

    def texts(self):
        return "\n".join(m.text for m in self.client.sent)

    def defendant_turns(self):
        return [m.text for m in self.client.sent
                if "ПОДСУДИМЫЙ</b>" in m.text and "· раунд " in m.text]

    async def test_full_four_round_trial_with_three_players(self):
        protocol = await self.run_full()
        pings = [m for m in self.client.sent if "<code>/бросок" in m.text and "РАУНД" in m.text]
        self.assertEqual(len(pings), 12)
        for rnd in (1, 2, 3, 4):
            self.assertEqual(sum(f"РАУНД {rnd} из 4" in m.text for m in pings), 3)
        self.assertIn("🔴", pings[0].text)                    # первым говорит прокурор
        self.assertIn("🟡", pings[1].text)                    # затем подсудимый
        self.assertIn("🔵", pings[2].text)                    # затем адвокат
        self.assertIn("Предъявление обвинения", pings[0].text)
        self.assertIn("вопрос", pings[7].text)                # в 3-м раунде адвокат спрашивает

        # порядок говорящих по всем 12 ходам
        order = []
        for m in self.client.sent:
            if "· раунд " in m.text:
                order.append(("ПРОКУРОР" if "ПРОКУРОР" in m.text else
                              "АДВОКАТ" if "АДВОКАТ" in m.text else "ПОДСУДИМЫЙ", m.text))
        self.assertEqual([o[0] for o in order], [
            "ПРОКУРОР", "ПОДСУДИМЫЙ", "АДВОКАТ",
            "ПРОКУРОР", "ПОДСУДИМЫЙ", "АДВОКАТ",
            "АДВОКАТ", "ПОДСУДИМЫЙ", "ПРОКУРОР",
            "ПРОКУРОР", "АДВОКАТ", "ПОДСУДИМЫЙ",
        ])
        events = [m for m in self.client.sent if "СОБЫТИЕ" in m.text]
        self.assertEqual(len(events), 2)                      # во втором и третьем раундах
        i_event = [self.client.sent.index(e) for e in events]
        second_round = [i for i, m in enumerate(self.client.sent) if "раунд 2 из 4" in m.text and "· раунд" in m.text]
        self.assertTrue(second_round[0] < i_event[0] < second_round[1])

        self.assertEqual(protocol.count("· раунд "), 12)
        self.assertEqual(protocol.count("СОБЫТИЕ"), 2)
        self.assertIn("СТАТИСТИКА СОВЕЩАНИЯ", protocol)
        self.assertNotIn("<b>", protocol)
        # внутренние числа присяжных во время заседания не показываются
        live = self.texts()
        self.assertNotIn("шкал", live.lower())
        self.assertNotIn("Скептик", live)

        verdict = self.client.sent[-1].text
        self.assertLessEqual(len(court.plain(verdict)), 1024)
        self.assertIn("ИТОГИ СУДЕБНОГО РАЗБИРАТЕЛЬСТВА", verdict)
        self.assertTrue("ВИНОВЕН." in verdict or "ОПРАВДАН." in verdict)
        self.assertEqual("НАКАЗАНИЕ" in verdict, "ВИНОВЕН." in verdict)
        self.assertIn("Пётр", verdict)
        self.assertIn("Анна", verdict)
        self.assertIn("Иван", verdict)

        # всё заседание стёрто, остались карточка дела и вердикт
        deleted = [i for batch in self.client.deleted for i in batch]
        self.assertNotIn(self.client.sent[0].id, deleted, "карточку дела удалять нельзя")
        self.assertNotIn(self.client.sent[-1].id, deleted, "вердикт удалять нельзя")
        self.assertEqual(sorted(deleted), sorted(set(deleted)))
        for m in self.client.sent[1:-1]:
            self.assertIn(m.id, deleted, m.text[:40])
        self.assertTrue(any(i < 1000 for i in deleted), "команды игроков тоже убираются")
        self.assertEqual(self.client.sent[-1].reply_to, self.client.sent[0].id)
        self.assertEqual(len(court.TRIALS), 0)                # состояние очищено

    async def test_defendant_silence_is_not_a_confession(self):
        await self.run_full(lambda side, trial: "молчу" if side == "defendant" else "")
        turns = self.defendant_turns()
        self.assertEqual(len(turns), 4)
        self.assertFalse(any("🎲" in t for t in turns))
        self.assertTrue(all("<i>" in t for t in turns))
        self.assertNotIn("admitted", self.trial.flags)
        self.assertEqual(self.trial.contradictions, [])
        self.assertEqual(court.effective_stance(self.trial), "silent")
        self.assertEqual(self.trial.rolls["defendant"], [])

    async def test_defendant_admission_has_no_roll_until_last_word(self):
        await self.run_full(lambda side, trial: "признаю" if side == "defendant" else "")
        turns = self.defendant_turns()
        self.assertEqual([("🎲" in t) for t in turns], [False, False, False, True])
        self.assertEqual(len(self.trial.rolls["defendant"]), 1)   # последнее слово бросает всегда
        self.assertEqual(self.trial.contradictions, [])

    async def test_defendant_who_does_not_answer_keeps_silent(self):
        players = {"prosecutor": self.prosecutor, "lawyer": self.lawyer}
        protocol = await self.run_full(players=players)
        turns = self.defendant_turns()
        self.assertEqual(len(turns), 4)
        self.assertTrue(all("🎲" not in t for t in turns))
        self.assertIn("не означает признание", "\n".join(turns))
        self.assertTrue(all(s.stance == "silent" for s in self.trial.statements))
        self.assertIn("ИТОГИ", protocol + self.client.sent[-1].text)

    async def test_changed_testimony_is_recorded_and_lawyer_explains(self):
        def text_for(side, trial):
            if side != "defendant":
                return ""
            if trial.round == 1:
                return "Я не был там и всё время находился дома, что подтвердит любой сосед"
            if trial.round == 2:
                return "меняю Я заходил туда ненадолго, но ничего не брал"
            return "молчу"
        protocol = await self.run_full(text_for)
        self.assertEqual([c.kind for c in self.trial.contradictions], ["change"])
        self.assertIn("Показания изменены", protocol)
        lawyer_r2 = [t.kind for t in self.trial.log
                     if isinstance(t, court.Turn) and t.side == "lawyer" and t.rnd == 2]
        self.assertEqual(lawyer_r2, ["explain"])
        prosecutor_r3 = [t.kind for t in self.trial.log
                         if isinstance(t, court.Turn) and t.side == "prosecutor" and t.rnd == 3]
        self.assertIn(prosecutor_r3[0], ("expose", "cross_review"))

    async def test_retracting_a_confession_is_a_heavy_contradiction(self):
        def text_for(side, trial):
            if side != "defendant":
                return ""
            return "признаю" if trial.round == 1 else "меняю Я ничего не делал и ничего не признавал"
        protocol = await self.run_full(text_for)
        self.assertEqual(self.trial.contradictions[0].kind, "retract")
        self.assertIn("отказался от признания", protocol)

    async def test_first_roll_counts_once(self):
        async def double(trial):
            if trial.waiting == "prosecutor":
                trial.roll_event = None  # лишнее /бросок сразу после зачтённого игнорируется
        task = await self.start_trial()
        await self.join(task)
        sent = 0
        while not task.done():
            trial = court.TRIALS.get(CHAT)
            if trial is not None:
                self.trial = trial
            if trial and trial.waiting:
                who = self.everyone[trial.waiting]
                await self.dispatch(FakeEvent("/бросок", who))
                await self.dispatch(FakeEvent("/бросок", who))   # дубль
                await self.dispatch(FakeEvent("/бросок", who))
                sent += 1
            await asyncio.sleep(0.01)
        await task
        self.assertEqual(len(self.trial.rolls["prosecutor"]), 4)
        self.assertEqual(len(self.trial.rolls["lawyer"]), 3)
        self.assertEqual(len(self.trial.rolls["defendant"]), 4)
        keys = [k for k in self.trial.applied if k[0] == "roll"]
        self.assertEqual(len(keys), len(set(keys)))

    async def test_round_messages_are_deleted_when_next_round_starts(self):
        seen = {}

        async def watch(trial):
            if trial.round == 2 and trial.waiting == "prosecutor" and "r2" not in seen:
                seen["r2"] = [i for b in self.client.deleted for i in b]
        await self.run_full(on_wait=watch)
        self.assertTrue(seen["r2"])
        round2_msg = [m for m in self.client.sent if "РАУНД 2 из 4" in m.text][0].id
        self.assertNotIn(round2_msg, seen["r2"])

    async def test_cleanup_can_be_switched_off(self):
        with mock.patch.object(court, "CLEANUP", False):
            await self.run_full()
        self.assertEqual(self.client.deleted, [])

    async def test_last_turn_stays_on_screen_during_the_pause(self):
        marks = []
        original_delete = self.client.delete_messages

        async def spy(chat_id, ids):
            marks.append(len(self.client.sent))
            await original_delete(chat_id, ids)
        self.client.delete_messages = spy

        async def fake_sleep(seconds, _real=asyncio.sleep):
            if seconds == court.VERDICT_PAUSE or seconds == 15:
                pauses.append(any("Присяжные удаляются" in m.text for m in self.client.sent))
            await _real(0 if seconds >= 1 else seconds)
        pauses = []
        with mock.patch.object(court, "VERDICT_PAUSE", 15), \
                mock.patch.object(court.asyncio, "sleep", fake_sleep):
            await self.run_full()
        self.assertEqual(pauses, [True], "пауза должна идти после объявления совещания")
        last_turn = max(i for i, m in enumerate(self.client.sent) if "· раунд 4 из 4" in m.text)
        self.assertGreater(marks[-1], last_turn + 1, "очистка началась раньше паузы")

    async def test_verdict_goes_after_cleanup_not_before(self):
        order = []
        original_delete = self.client.delete_messages

        async def spy(chat_id, ids):
            order.append(("delete", len(self.client.files)))
            await original_delete(chat_id, ids)
        self.client.delete_messages = spy
        await self.run_full()
        last_delete = max(i for i, (kind, _) in enumerate(order) if kind == "delete")
        self.assertEqual(order[last_delete][1], 0, "вердикт ушёл раньше, чем убрали заседание")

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
        self.assertEqual(trial.players["defendant"].id, 1)
        await self.play_rolls(task, self.everyone)
        self.assertTrue(any(p in self.texts() for p in L.ROLE_TAKEN))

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
        await self.play_rolls(task, self.everyone)

    async def test_wrong_player_cannot_roll(self):
        task = await self.start_trial()
        await self.join(task)
        for _ in range(200):
            await asyncio.sleep(0.005)
            if court.TRIALS[CHAT].waiting == "prosecutor":
                break
        await self.dispatch(FakeEvent("/бросок", self.lawyer))    # не его очередь
        await self.dispatch(FakeEvent("/бросок", self.accused))   # и не очередь подсудимого
        self.assertEqual(court.TRIALS[CHAT].waiting, "prosecutor")
        self.assertEqual(self.texts().count("не ваша очередь"), 2)
        await self.play_rolls(task, self.everyone)

    async def test_stranger_roll_is_ignored(self):
        task = await self.start_trial()
        await self.join(task)
        for _ in range(200):
            await asyncio.sleep(0.005)
            if court.TRIALS[CHAT].waiting:
                break
        await self.dispatch(FakeEvent("/бросок", user(77, "Посторонний")))
        self.assertNotIn("не ваша очередь", self.texts())
        await self.play_rolls(task, self.everyone)

    async def test_missing_lawyer_is_replaced_by_duty_lawyer(self):
        players = {"prosecutor": self.prosecutor, "defendant": self.accused}
        await self.run_full(players=players, join=(True, False))
        self.assertIn("Дежурный адвокат", self.turns())
        self.assertEqual(self.turns().count("· раунд "), 12)
        self.assertEqual(self.turns().count("АДВОКАТ</b>"), 4)

    async def test_missing_prosecutor_is_replaced_by_duty_prosecutor(self):
        players = {"lawyer": self.lawyer, "defendant": self.accused}
        await self.run_full(players=players, join=(False, True))
        self.assertIn("Дежурный прокурор", self.turns())

    async def test_idle_players_get_disadvantage_rolls(self):
        await self.run_full(players={})
        self.assertEqual(self.texts().lower().count("время вышло: кубик"), 7)   # 4 прокурора + 3 адвоката
        self.assertIn("ИТОГИ СУДЕБНОГО РАЗБИРАТЕЛЬСТВА", self.texts())
        self.assertTrue(all(s.stance == "silent" for s in self.trial.statements))

    async def test_nobody_comes_case_is_dismissed(self):
        task = await self.start_trial()
        await task
        self.assertTrue(any(m.text.startswith("🚪") for m in self.client.sent))
        self.assertEqual(len(court.TRIALS), 0)

    async def test_second_trial_is_refused_while_first_runs(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        await self.dispatch(FakeEvent("/суд", self.lawyer, reply=make_reply(self.accused)))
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

    async def test_accused_leaving_mid_trial_means_silence_in_absentia(self):
        gone = {"done": False}

        async def leave(trial):
            if trial.round == 2 and trial.waiting == "prosecutor" and not gone["done"]:
                gone["done"] = True
                for handler in self.client.action_handlers:
                    await handler(left(1))
        await self.run_full(on_wait=leave)
        self.assertIn("заочно", self.texts())
        self.assertIsNone(self.trial.players["defendant"])
        turns = self.defendant_turns()
        self.assertEqual(len(turns), 4)
        self.assertTrue(all("🎲" not in t for t in turns[1:]))
        self.assertNotIn("admitted", self.trial.flags)
        self.assertEqual(len(court.TRIALS), 0)

    async def test_lawyer_leaving_is_replaced_by_duty_lawyer(self):
        gone = {"done": False}

        async def leave(trial):
            if trial.round == 2 and trial.waiting == "lawyer" and not gone["done"]:
                gone["done"] = True
                for handler in self.client.action_handlers:
                    await handler(left(3))
        await self.run_full(on_wait=leave)
        self.assertIn("Дежурный адвокат", self.turns())
        self.assertIn("покинул зал", self.texts())
        self.assertEqual(self.turns().count("АДВОКАТ</b>"), 4)

    async def test_accused_leaving_before_start_closes_the_case(self):
        task = await self.start_trial()
        await asyncio.sleep(0.05)
        for handler in self.client.action_handlers:
            await handler(left(1))
        await task
        self.assertIn("Дело закрыто", self.texts())
        self.assertEqual(len(court.TRIALS), 0)

    async def test_unrelated_departure_changes_nothing(self):
        task = await self.start_trial()
        await self.join(task)
        for handler in self.client.action_handlers:
            await handler(left(555))
        trial = court.TRIALS[CHAT]
        self.assertEqual({k: v.id for k, v in trial.players.items()},
                         {"prosecutor": 2, "lawyer": 3, "defendant": 1})
        await self.play_rolls(task, self.everyone)

    async def test_turn_time_is_three_and_a_half_minutes(self):
        self.assertEqual(court.span(210), "3,5 мин.")
        self.assertEqual(court.span(120), "2 мин.")
        self.assertEqual(court.span(45), "45 сек.")
        trial = court.new_trial(random.Random(3), prosecutor=self.prosecutor,
                                lawyer=self.lawyer, accused=self.accused)
        with mock.patch.object(court, "TURN_SECONDS", 210), \
                mock.patch.object(court, "QUESTION_SECONDS", 210):
            for side, step in (("prosecutor", "main"), ("lawyer", "main"),
                               ("lawyer", "question"), ("defendant", "statement")):
                self.assertIn("3,5 мин.", court.floor_text(trial, side, 2, step))

    async def test_floor_text_explains_defendant_choices(self):
        trial = court.new_trial(random.Random(3), prosecutor=self.prosecutor,
                                lawyer=self.lawyer, accused=self.accused)
        for rnd, step in ((1, "statement"), (3, "answer"), (4, "last")):
            text = court.floor_text(trial, "defendant", rnd, step)
            for word in ("/бросок признаю", "/бросок молчу", "/бросок ваши показания"):
                self.assertIn(word, text)
        self.assertIn("меняю", court.floor_text(trial, "defendant", 2, "statement"))
        self.assertNotIn("меняю", court.floor_text(trial, "defendant", 1, "statement"))
        self.assertIn("вопрос", court.floor_text(trial, "lawyer", 3, "question"))

    async def test_player_arguments_land_in_protocol_with_bonus(self):
        counter = iter(range(1000))

        def text_for(side, trial):
            if side == "defendant":
                return "молчу"
            return f"Довод номер {next(counter)}: камера показывает только руку, лица на записи нет"
        protocol = await self.run_full(text_for)
        self.assertIn("камера показывает только руку", protocol)
        self.assertEqual(protocol.count("аргумент +2"), 7)

    async def test_short_text_is_shown_but_gives_no_bonus(self):
        protocol = await self.run_full(lambda s, t: "молчу" if s == "defendant" else "Это были мои крошки")
        self.assertIn("Это были мои крошки", protocol)
        self.assertNotIn("аргумент +2", protocol)
        self.assertEqual(protocol.count("аргумент слабоват, бонуса нет"), 7)

    async def test_copying_the_same_argument_gives_bonus_only_once(self):
        text = "Камера показывает только руку, а лица на записи нет"
        protocol = await self.run_full(lambda s, t: "молчу" if s == "defendant" else text)
        self.assertEqual(protocol.count("аргумент +2"), 1)
        self.assertEqual(protocol.count("такой довод уже звучал, бонуса нет"), 6)

    async def test_lawyer_question_is_used_and_helps_the_defendant(self):
        question = "Скажите суду, где вы находились в момент, о котором говорит обвинение"
        protocol = await self.run_full(lambda s, t: question if (s == "lawyer" and t.round == 3) else "")
        self.assertIn(question + "?", protocol)
        answer_roll = self.trial.log
        answers = [t for t in answer_roll if isinstance(t, court.Turn)
                   and t.side == "defendant" and t.step == "answer"]
        self.assertIn(("вопрос защиты", 1), answers[0].mods)

    async def test_bare_roll_still_works_with_bot_lines(self):
        protocol = await self.run_full()
        self.assertEqual(protocol.count("· раунд "), 12)
        self.assertNotIn("бонуса нет", protocol)
        self.assertNotIn("аргумент +2", protocol)

    async def test_crash_inside_trial_clears_state(self):
        with mock.patch.object(court, "do_event", side_effect=RuntimeError("boom")), \
                mock.patch.object(court, "log"):   # ожидаемая поломка, трейсбек не нужен
            task = await self.start_trial()
            await self.join(task)
            await self.play_rolls(task, self.everyone)
        self.assertIn("Ошибка суда", self.texts())
        self.assertEqual(len(court.TRIALS), 0)

class Arguments(unittest.TestCase):
    """/бросок <аргумент>: выкрики, бонус, протокол."""

    def make_trial(self):
        return court.Trial(chat_id=1, number="158")

    def test_text_is_cleaned_and_trimmed(self):
        text = court.clean_argument("a\u200bб\nв   " + "ж" * 400)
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
        self.assertEqual(pick("prosecutor", ok, court.ROUNDS, bad), "Eureka!")
        self.assertEqual(pick("lawyer", bad, 1, ok), "Objection!")
        self.assertEqual(pick("prosecutor", bad, 1, None), "Hold it!")
        self.assertEqual(pick("prosecutor", ok, 2, bad), "Gotcha!")
        self.assertEqual(pick("prosecutor", bad, 2, ok), "Objection!")
        self.assertIsNone(pick("prosecutor", ok, 2, None))

    def test_objection_follows_every_successful_turn_only(self):
        trial = self.make_trial()
        ok = court.Roll([12], 12, 0, 12, True)
        bad = court.Roll([5], 5, 0, 5, False)
        for rnd in (1, 2, 3):
            self.assertEqual(court.make_performance(
                trial, "lawyer", ok, rnd, prev=ok)[0], "Objection!")
        for _ in range(100):
            self.assertNotEqual(court.make_performance(
                trial, "prosecutor", bad, 2, prev=bad)[0], "Objection!")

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
