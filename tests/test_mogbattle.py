import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _stubs  # noqa: F401

for _name in ("telethon.tl", "telethon.tl.types"):
    try:
        __import__(_name)
    except ImportError:
        sys.modules[_name] = mock.MagicMock()

from fun_commands.games import mogbattle as m  # noqa: E402


class MogbattleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old, m.DB = m.DB, Path(self.tmp.name) / "m.db"

    def tearDown(self):
        m.DB = self.old
        self.tmp.cleanup()

    def test_rules(self):
        self.assertEqual(m.fight("111", "222", 1, 99)[1], 0)
        self.assertEqual(m.fight("111", "111", 10, 20)[1], 1)
        self.assertIsNone(m.fight("123", "123", 50, 50)[1])
        self.assertEqual([m.stake(60, 50), m.stake(70, 50), m.stake(99, 1), m.stake(1, 99)],
                         [50, 120, 250, 120])
        self.assertEqual(len(m.random_moves()), 3)

    def test_aura_floor(self):
        for _ in range(6):
            m.transfer(1, (1, "a"), (2, "b"), 250)
        self.assertEqual((m.get_aura(1, 1), m.get_aura(1, 2)), (2000, 0))

    def test_bonuses(self):
        for _ in range(2):
            self.assertEqual(m.add_streak(1, (1, "a"), (2, "b"))[1], 0)
        self.assertEqual(m.add_streak(1, (1, "a"), (2, "b")), (3, 30))
        gain, aura = m.looksmax(1, (2, "b"), "2026-12-23")
        self.assertEqual(aura, 1000 + gain)
        self.assertIsNone(m.looksmax(1, (2, "b"), "2026-12-23")[0])

    def test_cards(self):
        self.assertEqual(m.parse_cards("Мью, взгляд фрейм"), "213")
        self.assertEqual(m.parse_cards("👁️🤫🦴"), "123")
        self.assertIsNone(m.parse_cards("привет, как мью?"))
        self.assertEqual(m.parse_cards("2 1 3"), "213")
        self.assertIsNone(m.parse_cards("12"))

    def test_text(self):
        text = m.battle_text(1, (1, "<a>", "111"), (2, "b", "222"))
        self.assertIn("&lt;a&gt;", text)
        self.assertEqual(m.get_aura(1, 1) + m.get_aura(1, 2), 2000)


if __name__ == "__main__":
    unittest.main()
