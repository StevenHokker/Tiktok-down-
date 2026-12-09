# -*- coding: utf-8 -*-
"""Интерактивное обучение на странице древа: смайлик и рука, все разделы, лёгкость для телефона."""
import re
import unittest

from tests import _stubs  # noqa: F401

from fun_commands import family_html as fh
from fun_commands import family_tour as ft

ROOT = _stubs.ROOT


class TourAssets(unittest.TestCase):
    def test_images_are_tiny(self):
        for name in ("tour_emoji.png", "tour_hand.png"):
            path = ft.ASSETS / name
            self.assertTrue(path.exists(), name)
            self.assertLess(path.stat().st_size, 16 * 1024, name)
            self.assertTrue(path.read_bytes().startswith(b"\x89PNG"))

    def test_images_are_embedded_in_script(self):
        js = ft.build_js()
        self.assertEqual(js.count("data:image/png;base64,"), 2)
        self.assertNotIn("__TU_", js)


class TourSays(unittest.TestCase):
    def test_say_files_exist_and_are_small(self):
        for name in ft.SAY_FILES:
            path = ft.ASSETS / name
            self.assertTrue(path.exists(), name)
            self.assertLess(path.stat().st_size, 64 * 1024, name)

    def test_says_are_embedded_and_random(self):
        js = ft.build_js()
        self.assertEqual(js.count("data:audio/mpeg;base64,"), len(ft.SAY_FILES))
        self.assertNotIn("__TU_", js)
        self.assertIn("Math.random()", ft.JS)
        self.assertIn("lastSay", ft.JS)                    # одна и та же реплика подряд не играет
        self.assertIn("lsg('ftsnd')==='off'", ft.JS)       # выключенный «♪» глушит смайлик

    def test_missing_files_do_not_break_tour(self):
        old = ft.SAY_FILES
        try:
            ft.SAY_FILES = ("no_such_file.mp3",)
            self.assertEqual(ft._says(), [])
            self.assertIn("SAYS=[]", ft.build_js())
        finally:
            ft.SAY_FILES = old


class TourWiring(unittest.TestCase):
    def test_script_css_and_help_button_are_installed(self):
        self.assertIn("window.__ftTour", fh.PAGE_JS)
        self.assertIn(".tuB{", fh.PAGE_CSS)
        self.assertIn('id="tuGo"', fh.PAGE_UI)
        # запуск из справки и одно предложение при первом входе
        self.assertIn("window.__ftTour.offer()", fh.PAGE_JS)
        self.assertLess(fh.PAGE_JS.index("window.__ftTour={"), fh.PAGE_JS.index("window.__ftReady=true"))

    def test_every_section_has_a_step(self):
        # у каждого раздела страницы есть шаг, а его цель есть в разметке
        for sel in ("#sb", "#info", "#flt", "#reset", "#zin", "#gUp", "#home", "#mm", "#meBtn", "#feedBtn",
                    "#tlBtn", "#tlRange", "#tlClose", "#legend", "#fx", "#snd", "#png", "#bHelp"):
            self.assertIn("'" + sel + "'", ft.JS, sel)
            if sel not in ("#info .go",):
                self.assertIn('id="%s"' % sel[1:], fh.PAGE_UI, sel)
        for title in ("Поиск", "Карточка", "Досье", "Пол для подписей", "Связь между людьми", "Фильтр",
                      "Масштаб", "Поколения", "Миникарта", "Моя семья", "Лента событий", "Время",
                      "Легенда", "Эффекты", "Звук", "Картинка", "Помощь"):
            self.assertIn("k:'%s" % title, ft.JS, title)

    def test_steps_that_may_be_absent_are_skipped(self):
        for title in ("Лента событий", "Время", "Поколения", "Фильтр", "Пол для подписей"):
            line = next(l for l in ft.JS.splitlines() if l.startswith("{k:'%s" % title))
            self.assertIn("skip:", line, title)


class TourIsLight(unittest.TestCase):
    def test_no_heavy_things_in_tour(self):
        text = ft.CSS + ft.JS
        for bad in ("<canvas", "backdrop-filter", "filter:", "mix-blend-mode", "will-change", "perspective",
                    "WebGL", "requestAnimationFrame", "setInterval", "fetch(", "XMLHttpRequest", "box-shadow:0 0 0 9999"):
            self.assertNotIn(bad, text, bad)
        self.assertNotRegex(ft.CSS, r"#[0-9a-fA-F]{8}(?![0-9a-fA-F])")
        self.assertNotIn("</", ft.JS)        # не ломает <script>

    def test_only_two_transform_animations(self):
        self.assertEqual(sorted(re.findall(r"@keyframes (\w+)", ft.CSS)), ["tuBob", "tuPoke"])
        self.assertNotRegex(ft.CSS, r"@keyframes[^{]+\{[^@]*?(left|top|width|height|box-shadow)\s*:")

    def test_animations_stop_for_still_mode(self):
        self.assertIn("body.still .tuM", ft.CSS)
        self.assertIn("prefers-reduced-motion", ft.CSS)

    def test_nothing_is_built_before_start(self):
        # DOM создаётся только в mk(), которую вызывает start(); при загрузке вызываются лишь offer и кнопка
        self.assertIn("function mk(){\n  if(box)return;", ft.JS)
        self.assertNotRegex(ft.JS, r"\n(?:mk|start)\(\)")

    def test_page_overlay_does_not_block_touches(self):
        self.assertIn("pointer-events:none", ft.CSS)       # у руки
        self.assertNotIn("inset:0", ft.CSS)                # нет затемняющего слоя на весь экран


if __name__ == "__main__":
    unittest.main()
