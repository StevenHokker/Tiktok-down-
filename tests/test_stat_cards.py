import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands import chat_stats, stat_cards  # noqa: E402


def _jpeg():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (90, 120), (120, 90, 60)).save(buf, "JPEG")
    return buf.getvalue()


class StatCardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image
        cls.Image = Image
        cls.photos = {1: _jpeg()}
        cls.rows = [{"uid": i, "name": n, "value": 100 - i * 9, "sub": f"{10 - i}%"}
                    for i, n in enumerate(["Вася 😎", "Александр Длиннофамильный Очень Длинный", "Я", "Д"] + ["Ю"] * 6)]
        cls.people = stat_cards.people_card("Топ по сообщениям", "с 1 по 2", [("10 350", "сообщений")],
                                            cls.rows, cls.photos, "за 24 часа")

    def test_people_is_compact_png(self):
        self.assertTrue(self.people.startswith(b"\x89PNG"))
        w, h = self.Image.open(io.BytesIO(self.people)).size
        self.assertEqual(w, stat_cards.W)
        self.assertLess(h, 1800)
        self.assertLess(len(self.people), 1_500_000)

    def test_people_single_row_and_no_tiles(self):
        png = stat_cards.people_card("Топ", "x", [], self.rows[:1], {})
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_words_with_missing_leaders(self):
        rows = [{"word": "кринж", "total": 5, "leaders": [(1, "Вася", 3), (2, "Маша", 2)]},
                {"word": "оченьдлинноеслово" * 3, "total": 3, "leaders": []}]
        png = stat_cards.words_card("Слова", "x", [], rows, self.photos, "Топ", "за 24 часа")
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_render_adapter_picks_layout(self):
        cols = [{"uid": 1, "name": "Вася", "value": 5, "label": "кринж", "sub": "Вася",
                 "others": [(1, "Вася", 5)]}]
        self.assertTrue(chat_stats.render("Топ слов", "x", cols, self.photos).startswith(b"\x89PNG"))

    def test_fonts_are_bundled(self):
        for name in stat_cards._FILES.values():
            self.assertTrue((stat_cards._DIR / name).exists(), name)


if __name__ == "__main__":
    unittest.main()
