# -*- coding: utf-8 -*-
"""HTML древа уходит только файлом в чат (без публикации в сеть); страница лёгкая для телефона."""
import re
import unittest

from tests import _stubs  # noqa: F401

ROOT = _stubs.ROOT


class NoHosting(unittest.TestCase):
    def test_hosting_modules_are_gone(self):
        self.assertFalse((ROOT / "fun_commands" / "tree_pages.py").exists())
        self.assertFalse((ROOT / "tools" / "setup_pages.py").exists())

    def test_no_github_pages_traces_in_code_and_config(self):
        for path in list(ROOT.rglob("*.py")) + [ROOT / "config.example.py"]:
            if path.name == "test_no_hosting_and_light_page.py" or "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            for word in ("tree_pages", "GITHUB_PAGES", "api.github.com", "github.io"):
                self.assertFalse(word in text, "%s: %s" % (path.relative_to(ROOT), word))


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

    def test_art_is_drawn_once_not_in_loop(self):
        self.assertEqual(len(re.findall(r"artBase\(w,h\)", self.page)), 2)   # определение + один вызов
        self.assertTrue("ori=o" in self.page)                                    # перерисовка только при смене ориентации

    def test_palette_matches_reference(self):
        for color in ("#2de6d6", "#c8203f", "#6b2bd1"):                        # бирюза, малина, фиолет
            self.assertTrue(color in self.page, color)


if __name__ == "__main__":
    unittest.main()
