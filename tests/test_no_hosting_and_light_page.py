# -*- coding: utf-8 -*-
"""Страница древа лёгкая для телефона и не зависит от сети; хостинг-версия не тянет звук внутрь файла."""
import re
import unittest

from tests import _stubs  # noqa: F401

ROOT = _stubs.ROOT


try:
    from fun_commands import family_image as fi
    from tests.test_family_image_layout import sample_graph
    HAVE = fi.find_font_path() is not None
except ImportError:                       # pragma: no cover
    HAVE = False


@unittest.skipUnless(HAVE, "нет Pillow или шрифта")
class LightPage(unittest.TestCase):
    def setUp(self):
        self.page = fi.build_html(sample_graph())

    def test_page_is_self_contained(self):
        self.assertNotRegex(self.page, r"(?:src|href)=[\"']https?://")
        self.assertFalse("fetch(" in self.page)
        self.assertFalse("XMLHttpRequest" in self.page)

    def test_no_heavy_effects(self):
        # getContext есть только в кнопке «Картинка» (одноразовый холст для PNG), постоянного холста нет
        for bad in ("<canvas", "backdrop-filter", "filter:blur", "<filter", "mix-blend-mode",
                    "will-change", "perspective", "WebGL", "three.js", "requestAnimationFrame(frame"):
            self.assertFalse(bad in self.page, "в странице есть тяжёлое: " + bad)

    def test_no_per_frame_background_resync(self):
        self.assertFalse("syncArt" in self.page)
        self.assertFalse("scene(" in self.page)

    def test_no_eight_digit_hex_colors(self):
        # #rrggbbaa не понимают Chrome/WebView до 62 и старый Samsung Internet
        self.assertNotRegex(self.page, r"#[0-9a-fA-F]{8}(?![0-9a-fA-F])")

    def test_intro_cannot_trap_the_page(self):
        # без JS заставка скрыта, а если скрипт упал — через несколько секунд убирается сама
        self.assertTrue("html:not(.js) #intro" in self.page)
        self.assertTrue("__ftReady" in self.page)

    def test_audio_is_created_only_after_enter(self):
        self.assertFalse("var bgm=mkAudio" in self.page)
        self.assertTrue("initAudio();playBg()" in self.page)

    def test_hosted_page_is_small_and_has_no_inline_audio(self):
        hosted = fi.build_html(sample_graph(), sound_base="https://u.github.io/r/")
        self.assertFalse("data:audio" in hosted)
        self.assertTrue("https://u.github.io/r/assets/hymn_to_zagreus.mp3" in hosted)
        self.assertLess(len(hosted), 200 * 1024)
        self.assertTrue("data:audio" in self.page)        # файловая версия по-прежнему одна

    def test_palette_matches_demo(self):
        for color in ("#d9b36c", "#79b9d7", "#11151b"):                        # золото, голубой, фон
            self.assertTrue(color in self.page, color)


if __name__ == "__main__":
    unittest.main()
