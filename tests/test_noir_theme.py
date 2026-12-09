# -*- coding: utf-8 -*-
"""Тема 2 «манга-нуар»: переключается командой /тема 2, не трогает разметку и скрипты древа."""
import re
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401
from internals import theme as theme_mod
from tree_site import noir

PAGE = ('<html><head><meta name="theme-color" content="#11151b"></head><body><div id="wrap"><svg>'
        '<rect class="card" x="10" y="20" width="200" height="90" rx="13"/></svg></div>'
        '<div class="introBox"><div class="introSigil">✥</div><h1>Хроники рода</h1><p id="introSub"></p>'
        '<button id="enter" type="button">Войти</button></div>'
        '<p>Кровные (золотые подписи), не кровные (голубые)</p></body></html>')


class NoirTheme(unittest.TestCase):
    def test_theme_two_is_registered(self):
        self.assertIn(2, theme_mod.THEMES)
        self.assertEqual(theme_mod.THEMES[0], "Основная")
        self.assertIn("🎄", theme_mod.THEMES[1])

    def test_theme_command_accepts_two(self):
        from administration import themes
        with mock.patch.object(themes, "set_theme") as st:
            out = themes.run_command("/тема 2")
        st.assert_called_once_with(2)
        self.assertIn("✅", out)
        self.assertIn("/тема 2", themes.theme_list())
        self.assertIn("Нет такой темы", themes.run_command("/тема 3"))

    def test_apply_keeps_structure_and_adds_style(self):
        out = noir.apply(PAGE)
        self.assertIn('id="enter"', out)                       # скрипты находят элементы по прежним id
        self.assertIn('class="card"', out)
        self.assertIn('class="nf"', out)                       # красный уголок рядом с карточкой
        self.assertEqual(out.count("<style>"), 1)
        self.assertIn("Кровные (красные подписи)", out)
        self.assertNotIn("золотые", out)

    def test_page_is_selfcontained_and_phone_friendly(self):
        css = noir.CSS
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{8}(?![0-9a-fA-F])", css))   # старые WebView не знают 8-значный hex
        self.assertNotIn("http", css.replace("http://www.w3.org/2000/svg", ""))   # никаких внешних шрифтов и картинок
        self.assertNotIn("@import", css)
        self.assertNotIn("backdrop-filter", css)
        self.assertNotIn("blur(", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("body.still", css)                       # кнопка «✦» выключает движение

    def test_music_is_theme_specific_and_published(self):
        from publishing import github_pages
        import tree_site.page as page
        self.assertIn(noir.MUSIC_FILE, github_pages.ASSET_FILES)
        self.assertIn("/assets/rumble.mp3", noir.music(page.ASSETS, "https://u.github.io/r"))
        self.assertTrue(noir.music(page.ASSETS).startswith("data:audio/mpeg;base64,"))
        for base in (None, "https://u.github.io/r"):
            with mock.patch.object(page, "get_theme", return_value=2):
                out = page.build_page("t", "<svg></svg>", "", None, {}, sound_base=base)
            self.assertIn("rumble.mp3" if base else "data:audio/mpeg", out)
        with mock.patch.object(page, "get_theme", return_value=0):
            self.assertNotIn("rumble.mp3", page.build_page("t", "<svg></svg>", "", None, {}, sound_base="https://u.github.io/r"))

    def test_card_press_animation(self):
        self.assertIn("#wrap .p:active", noir.CSS)
        self.assertIn("translate(-3px,-4px)", noir.CSS)
        self.assertIn("translate(12px,6px)", noir.CSS)

    def test_default_theme_is_untouched(self):
        import tree_site.page as page
        with mock.patch.object(page, "get_theme", return_value=0):
            out = page.build_page("t", "<svg></svg>", "", None, {})
        self.assertNotIn("nstamp", out)


if __name__ == "__main__":
    unittest.main()
