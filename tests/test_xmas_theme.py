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
            self.assertIn("getBoundingClientRect", out)           # сани за древом: попадание считаем сами
        self.assertIn("/assets/sleigh.mp3", x.sleigh_sound(ASSETS, "https://u.github.io/r"))

    def test_no_sound_file_means_no_audio_script_but_offscreen_effects_pause(self):
        out = x.apply(PAGE, "")
        self.assertNotIn("new Audio(", out)
        self.assertIn("IntersectionObserver", out)
        self.assertNotIn("xpan", out)               # при перетаскивании ничего не останавливается

    def test_sky_flies_behind_cards_and_props_are_translucent(self):
        out = x.apply(PAGE)
        self.assertLess(out.index('id="xsky"'), out.index('id="wrap"'))
        self.assertIn("#xsky{position:fixed;inset:0;z-index:0;", out)
        self.assertIn(".xp{position:absolute;top:-34px;opacity:.6;", out)

    def test_main_theme_effects_are_kept_and_recolored(self):
        page = PAGE.replace("</svg>", '<linearGradient id="shnA"><stop stop-color="#f0d49a"/>'
                            '<animate values="#f0d49a;#8fd0ed;#eaa9bf"/></linearGradient></svg>', 1)
        out = x.apply(page)
        self.assertNotIn("#wrap .shn,#wrap .fl{display:none}", out)
        self.assertIn("#wrap .fl{stroke:#ffe2a0}", out)
        for old in ("#f0d49a", "#8fd0ed", "#eaa9bf"):
            self.assertNotIn(old, out[out.index('id="shnA"'):out.index("</linearGradient>")])
        self.assertIn("#wrap .fl.xoff{animation-play-state:paused}", x.CSS)
        self.assertNotIn("xpan", x.CSS)

    def test_kinship_colors_green_for_blood_white_for_non_blood(self):
        for rule in ('#wrap .rs.b text{fill:#b6f5c4}', '#wrap .rs.n text{fill:#fff}',
                     '#wrap .p.rb:where(:not([data-v="1"]))>.card{stroke:#b6f5c4}',
                     '#wrap .p.rm:where(:not([data-v="1"]))>.card{stroke:#fff}'):
            self.assertIn(rule, x.CSS)
        page = PAGE.replace("<div", "<p>Кровные (золотые подписи); не кровные (голубые) — супруги. "
                            "золотой пунктир — кровные родственники, голубой точечный — родня по браку</p><div", 1)
        out = x.apply(page)
        self.assertIn("Кровные (светло-зелёные подписи)", out)
        self.assertIn("не кровные (белые)", out)
        self.assertIn("белый точечный — родня по браку", out)
        self.assertNotIn("золотой пунктир", out)

    def test_no_eight_digit_hex_colors(self):
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{8}(?![0-9a-fA-F])", x.CSS))


if __name__ == "__main__":
    unittest.main()
