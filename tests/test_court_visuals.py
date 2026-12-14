"""Цитаты в quote, цветные шапки команд и табло настроя присяжных."""
import unittest
from types import SimpleNamespace

from tests import _stubs  # noqa: F401

from fun_commands.sud import court_data as D, court_engine as E


class Visuals(unittest.TestCase):
    def test_quote_is_a_telegram_blockquote_and_escaped(self):
        self.assertEqual(E.quote_line("а <b> & б\nв"), "<blockquote>«а &lt;b&gt; &amp; б в»</blockquote>")

    def test_team_banner_by_first_line(self):
        self.assertTrue(E.team_banner("🔴 Прокурор Иван выступил:\nтекст").startswith("🟥🟥🟥"))
        self.assertTrue(E.team_banner("🔵 Адвокат Пётр выступил:").startswith("🟦🟦🟦"))
        self.assertTrue(E.team_banner("🗣 🔴 Лидер обвинительной группы Ян:").startswith("🟥🟥🟥"))
        self.assertEqual(E.team_banner("🧑‍⚖️ Решают прокурор и адвокат"), "🧑‍⚖️ Решают прокурор и адвокат")

    def test_neutral_zone_is_narrow(self):
        self.assertLess(D.GUILTY_AT - D.INNOCENT_AT, 0.6)

    def test_board_hides_numbers_and_marks_shaky(self):
        jurors = []
        for n, s in enumerate((3.0, 0.1, -3.0), 1):
            jurors.append({"num": n, "s": s, "traits": {"skeptic": 3}})
        trial = SimpleNamespace(jurors=jurors)
        text = E.jury_board(trial)
        self.assertIn("🔴 К обвинению: №1, №2?", text)
        self.assertIn("🔵 К оправданию: №3", text)
        self.assertNotRegex(text, r"\d\.\d")


if __name__ == "__main__":
    unittest.main()
