import unittest

from tests import _stubs  # noqa: F401

from internals import glyphs


class Glyphs(unittest.TestCase):
    def test_clean_keeps_fancy_letters_and_emoji(self):
        self.assertEqual(glyphs.clean(" 𝓐𝓵𝓮𝔁 🔥 "), "𝓐𝓵𝓮𝔁 🔥")

    def test_clean_drops_direction_override_and_zalgo(self):
        self.assertEqual(glyphs.clean("a\u202eb"), "ab")
        self.assertLessEqual(len(glyphs.clean("x" + "\u0336" * 40)), 3)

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
