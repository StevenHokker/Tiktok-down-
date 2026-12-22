import unittest

from tests import _stubs  # noqa: F401

from internals import glyphs


class Glyphs(unittest.TestCase):
    def test_clean_keeps_fancy_letters_and_emoji(self):
        self.assertEqual(glyphs.clean(" 𝓐𝓵𝓮𝔁 🔥 "), "𝓐𝓵𝓮𝔁 🔥")

    def test_clean_drops_direction_override_and_zalgo(self):
        self.assertEqual(glyphs.clean("a\u202eb"), "ab")
        self.assertLessEqual(len(glyphs.clean("x" + "\u0336" * 40)), 3)

    def test_plain_understands_decorated_words(self):
        self.assertEqual(glyphs.plain("м̷͢у̸̷х с̷͜о̸͢з̶н̷͜а̸н̷͢и̶е й̷ ё̸"), "мух сознание й ё")

    def test_marks_and_decor_are_drawable(self):
        font = str(_stubs.ROOT / "fun_commands/fonts/FiraSans-Bold.ttf")
        for token, _ in glyphs.tokens("м̷͢у̸̷х̶͜а̴ п̷͜и̸͢в̶о ⋆˚✿˖"):
            text, path = glyphs._resolve(token, font)
            self.assertEqual(text, token)
            self.assertTrue(all(glyphs._has(path or font, c) for c in text))

    def test_uses_emoji_library(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from PIL import Image, ImageFont
        font = ImageFont.truetype(str(_stubs.ROOT / "fun_commands/fonts/FiraSans-Bold.ttf"), 32)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(glyphs, "LIBRARY", Path(folder)), \
                mock.patch.dict(glyphs._pictures, clear=True), mock.patch.object(glyphs, "_emoji_font", lambda: None):
            Image.new("RGBA", (72, 72), "red").save(Path(folder) / "1f1ef_1f1f5.png")
            self.assertEqual(glyphs.runs("🇯🇵", font), [("🇯🇵", None)])

    def test_draws_mixed_text(self):
        from PIL import Image, ImageFont
        font = ImageFont.truetype(str(_stubs.ROOT / "fun_commands/fonts/FiraSans-Bold.ttf"), 32)
        text = "Вася 𝓐 ꧁ 漢 🔥 \U000e0000"
        for mode in ("RGB", "RGBA"):
            im = Image.new(mode, (600, 80))
            draw = glyphs.draw_on(im)
            draw.text((10, 50), text, font=font, fill=(255, 255, 255), anchor="ls")
            self.assertIsNotNone(im.getbbox())
            self.assertGreater(draw.textlength(text, font=font), draw.textlength("Вася", font=font))


if __name__ == "__main__":
    unittest.main()
