# -*- coding: utf-8 -*-
"""Новогодняя тема: страница не тормозит (мало анимаций), сани играют звук, цвета без 8-значных hex."""
import re
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401
from fun_commands import xmas_theme as x

ASSETS = Path(__file__).resolve().parents[1] / "fun_commands" / "assets"
PAGE = ('<html><head></head><body><svg><rect class="gen" x="0" y="100" width="1800" height="80" rx="18"/></svg>'
        '<div id="wrap"></div></body></html>')


class XmasTheme(unittest.TestCase):
    def test_bulbs_are_grouped_not_animated_one_by_one(self):
        out = x.apply(PAGE)
        self.assertEqual(out.count('class="xb xb'), 3)            # три группы
        self.assertGreater(out.count("<circle"), 10)              # лампочек много
        self.assertNotIn(".xg circle{animation", out)             # но у каждой своей анимации нет
        self.assertIn("steps(1,end)", out)                        # мигание ступеньками: перерисовок мало

    def test_sleigh_plays_sound_on_click(self):
        for base in (None, "https://u.github.io/r"):
            url = x.sleigh_sound(ASSETS, base)
            self.assertTrue(url)
            out = x.apply(PAGE, url)
            self.assertIn("getElementById('xsl')", out)
            self.assertIn("new Audio(", out)
            self.assertIn("pointer-events:auto", out)             # сани принимают нажатия
        self.assertIn("/assets/sleigh.mp3", x.sleigh_sound(ASSETS, "https://u.github.io/r"))

    def test_no_sound_file_means_no_audio_script_but_blinking_pauses_on_drag(self):
        out = x.apply(PAGE, "")
        self.assertNotIn("new Audio(", out)
        self.assertIn("xpan", out)

    def test_no_eight_digit_hex_colors(self):
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{8}(?![0-9a-fA-F])", x.CSS))


if __name__ == "__main__":
    unittest.main()
