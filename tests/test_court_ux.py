"""Тесты понятности судебного интерфейса: итоги хода, подсказки, голосование, слияние сообщений."""
import re
import unittest

from tests import _stubs  # noqa: F401
from tests.test_court import DEF, LAW, LEAD1, LEAD2, PROS, Game

from fun_commands.sud import court_data as D, court_engine as E, court_feedback as F


def balanced_html(text):
    """Все теги из набора Telegram (b, i, code, a) закрыты в правильном порядке."""
    stack = []
    for m in re.finditer(r"<(/?)(b|i|code|a)\b[^>]*>", text):
        closing, tag = m.group(1), m.group(2)
        if closing:
            if not stack or stack.pop() != tag:
                return False
        else:
            stack.append(tag)
    return not stack


class TurnPromptMerge(unittest.TestCase):
    def test_result_and_next_prompt_arrive_in_one_message(self):
        g = Game()
        out = g.cmd(PROS, "обвинение", dice=12)
        self.assertEqual(len(out), 1, out)
        self.assertIn("Итог судьи", out[0])
        self.assertIn(D.TURN_DIVIDER, out[0])
        self.assertIn("слово вам", out[0])
        self.assertIn("/оправдываюсь", out[0])
        self.assertLess(out[0].index("Итог судьи"), out[0].index("слово вам"))

    def test_flag_off_restores_separate_messages(self):
        D.MERGE_TURN_PROMPT = False
        try:
            g = Game()
            out = g.cmd(PROS, "обвинение", dice=12)
            self.assertEqual(len(out), 2, out)
            self.assertNotIn(D.TURN_DIVIDER, "".join(out))
        finally:
            D.MERGE_TURN_PROMPT = True

    def test_card_and_verdict_are_never_merged(self):
        g = Game(roles=False)
        self.assertTrue(g.chat[0].startswith("⚖️ <b>Дело №"))
        self.assertNotIn(D.TURN_DIVIDER, g.chat[0])
        g.cmd(PROS, "прокурор")
        g.cmd(LAW, "адвокат")
        g.to_deliberation()
        g.finish()
        self.assertEqual(g.chat[-1], g.t.verdict_text)
        self.assertNotIn(D.TURN_DIVIDER, g.t.verdict_text)

    def test_timeout_notice_and_prompt_share_a_message(self):
        g = Game()
        out = g.timeout()
        self.assertTrue(any("Ход пропущен" in m and "слово вам" in m for m in out), out)

    def test_rejected_command_is_not_merged_with_anything(self):
        g = Game()
        out = g.cmd(LAW, "защита", "Реплика")
        self.assertEqual(len(out), 1)
        self.assertNotIn("слово вам", out[0])


class ResultFeedback(unittest.TestCase):
    def test_no_empty_buff_noise(self):
        g = Game()
        g.to_deliberation()
        g.finish()
        text = "\n".join(g.chat)
        self.assertNotIn("Баффов и дебаффов нет", text)
        self.assertNotIn("баллы сейчас не изменились", text)

    def test_unchanged_score_is_said_briefly(self):
        g = Game()
        g.cmd(PROS, "обвинение", dice=12)
        g.cmd(DEF, "оправдываюсь", dice=12)
        out = "\n".join(g.cmd(LAW, "защита", dice=2))      # провал: баллов нет
        self.assertIn("📊 Счёт не изменился", out)

    def test_objection_says_decision_comes_later(self):
        g = Game()
        g.to_round(3)
        g.cmd(PROS, "без", "свидетеля")
        g.cmd(LAW, "без", "свидетеля")
        g.cmd(PROS, "допрос", dice=12)
        g.cmd(DEF, "ответ", dice=12)
        out = "\n".join(g.cmd(LAW, "возражение", dice=12))
        self.assertIn("Решение по возражению: после ответа второй стороны", out)
        self.assertNotIn("Счёт не изменился", out)


class StepHints(unittest.TestCase):
    def test_hint_explains_effect_and_is_not_repeated(self):
        g = Game()
        first = "\n".join(g.chat)
        self.assertIn("💡 Бросок d20 решает", first)
        g.cmd(PROS, "обвинение", dice=12)
        g.cmd(DEF, "оправдываюсь", dice=12)
        g.cmd(LAW, "защита", dice=12)
        g.to_round(4)
        text = "\n".join(g.chat)
        self.assertEqual(text.count("Бросок d20 решает, насколько убедительна речь: удача приносит очки обвинению"), 1)
        self.assertEqual(text.count("💡 Оправдание — бросок"), 1)

    def test_hints_use_only_existing_mechanics(self):
        for kind, text in E.STEP_HINTS.items():
            self.assertNotIn("формул", text)
            self.assertLess(len(text), 260, kind)


class JuryAndVoting(unittest.TestCase):
    def setUp(self):
        self.g = Game(seed=5)
        self.g.to_deliberation()

    def test_deliberation_names_who_acts(self):
        text = "\n".join(self.g.chat)
        self.assertIn("Действуют только лидеры", text)
        self.assertIn("Остальные наблюдают", text)

    def test_no_per_juror_report_in_chat(self):
        for _ in range(3):
            self.g.cmd(LEAD1, "убедить", "3", dice=15)
        for text in self.g.chat:
            self.assertNotRegex(text, r"(?m)^№\d+:", text)

    def test_jury_moves_is_a_compact_summary(self):
        before = E.snapshot(self.g.t)
        for j in self.g.t.jurors:
            j["s"] += 1.0 if j["num"] % 2 else -1.0
        text = F.jury_moves(self.g.t, before)
        self.assertIn("к обвинению", text)
        self.assertIn("к оправданию", text)
        self.assertEqual(text.count("\n"), 0)
        self.assertEqual(F.jury_moves(self.g.t, E.snapshot(self.g.t)), "👥 Присяжные не сдвинулись 😐")

    def test_voting_progress_is_shown_step_by_step(self):
        self.g.now = self.g.t.deadline + 1
        E.tick(self.g.t, self.g.now, self.g.rng)
        start = "\n".join(self.g.drain())
        self.assertIn("ГОЛОСОВАНИЕ ПРИСЯЖНЫХ", start)
        self.assertIn("Проголосовало: 7/9", start)
        self.assertIn("Осталось голосов: 2", start)
        one = "\n".join(self.g.cmd(LEAD1, "голос", "виновен"))
        self.assertIn("Проголосовало: 8/9", one)
        self.assertIn("Осталось голосов: 1", one)

    def test_vote_summary_counts_and_explains_outcome(self):
        self.g.finish(votes=("виновен", "невиновен"))
        summary = next(m for m in self.g.chat if "ГОЛОСОВАНИЕ ПРИСЯЖНЫХ" in m and "Результат" in m)
        self.assertIn("Проголосовало: 9/9", summary)
        for token in ("Виновен:", "Невиновен:", "Недостаточно доказательств:", "нужных 5", "Счёт прений"):
            self.assertTrue(token in summary or "5 голосов" in summary, token)
        g_, i_, n_, abstain = F.vote_tally(self.g.t)
        self.assertEqual(g_ + i_ + n_ + abstain, 9)
        self.assertNotRegex(summary, r"№\d")

    def test_abstention_is_reported(self):
        self.g.now = self.g.t.deadline + 1
        E.tick(self.g.t, self.g.now, self.g.rng)
        self.g.drain()
        self.g.cmd(LEAD1, "голос", "виновен")
        self.g.timeout()
        summary = next(m for m in self.g.chat if "ГОЛОСОВАНИЕ ПРИСЯЖНЫХ" in m and "Результат" in m)
        self.assertIn("воздержались: 1", summary)
        self.assertIn("Проголосовало: 8/9", summary)

    def test_status_shows_what_is_available(self):
        g = Game()
        status = E.status_text(g.t, g.now)
        self.assertIn("Доступно:", status)
        self.assertIn("/обвинение", status)
        g.to_deliberation()
        status = E.status_text(g.t, g.now)
        self.assertIn("Ходов у лидеров осталось", status)


class MarkupAndLimits(unittest.TestCase):
    def test_every_message_is_valid_html_and_fits_telegram(self):
        for seed in (1, 2, 3):
            g = Game(seed=seed)
            g.to_deliberation()
            g.cmd(LEAD1, "убедить", "2 <b>Ваша честь</b> & «все»", dice=14)
            g.cmd(LEAD2, "сомнение", "5 текст <i>", dice=9)
            g.finish()
            for text in g.chat:
                self.assertTrue(balanced_html(text), text)
                self.assertLessEqual(len(text), 4096)

    def test_player_text_is_escaped_in_merged_messages(self):
        g = Game()
        out = g.cmd(PROS, "обвинение", "<script>alert(1)</script> & <b>", dice=12)
        self.assertNotIn("<script>", "".join(out))
        self.assertIn("&lt;script&gt;", "".join(out))

    def test_old_saved_pending_items_without_turn_flag_still_flush(self):
        t = E.new_trial(1, DEF, 1_700_000_000.0)
        E.take_outbox(t)
        t.pending.append({"text": "старый блок", "solo": False, "reply": False})   # формат до обновления
        t.pending.append({"text": "ещё блок", "solo": False, "reply": True})
        E.flush_out(t)
        self.assertEqual([m["text"] for m in E.take_outbox(t)], ["старый блок", "ещё блок"])

    def test_trial_state_roundtrip_keeps_hints(self):
        g = Game()
        restored = E.from_json(E.to_json(g.t))
        self.assertEqual(restored.flags.get("hints"), g.t.flags.get("hints"))


if __name__ == "__main__":
    unittest.main()
