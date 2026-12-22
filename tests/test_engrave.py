import io
import random
import sys
import time
import unittest
import xml.dom.minidom
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands.stats import stat_cards  # noqa: E402
from fun_commands.engrave import cards, charts, frames, photo, press, sigils  # noqa: E402
from fun_commands.engrave.core import BLACK, BLOOD, CARMINE, CRIMSON, Scene  # noqa: E402
from fun_commands.engrave.engine import EngravingEngine  # noqa: E402
from fun_commands.engrave.skull import ram_skull  # noqa: E402

DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
DAYS_FULL = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
LONG = "Александр Длиннофамильный Очень Длинный Второй Вариант"


def _jpeg():
    from PIL import Image
    buf = io.BytesIO()
    im = Image.new("RGB", (90, 120), (60, 60, 60))
    for x in range(20, 70):
        for y in range(20, 90):
            im.putpixel((x, y), (200, 180, 170))
    im.save(buf, "JPEG")
    return buf.getvalue()


def overlaps(boxes, tol=1):
    bad = []
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a[0] + tol < b[2] and b[0] + tol < a[2] and a[1] + tol < b[3] and b[1] + tol < a[3]:
                bad.append((a, b))
    return bad


class EngraveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image
        cls.Image = Image
        cls.photos = {1: _jpeg()}
        cls.rows = [{"uid": i, "name": n, "value": 100 - i * 9, "sub": f"{10 - i}%"}
                    for i, n in enumerate(["Вася 😎", "Александр Длиннофамильный Очень Длинный", "Я", "Д"] + ["Ю"] * 6)]
        stat_cards.ENGRAVED = True

    def assertClean(self, what):
        self.assertEqual(overlaps(cards.last_boxes), [], what)
        for x0, _, x1, _ in cards.last_boxes:
            self.assertGreaterEqual(x0, 0, what)
            self.assertLessEqual(x1, cards.W, what)

    def test_scene_svg_is_valid_without_filters(self):
        sc = Scene(300, 200)
        e = EngravingEngine(sc, 1)
        ram_skull(e, 150, 100, 280, lite=True)
        svg = sc.svg()
        xml.dom.minidom.parseString(svg)
        self.assertNotIn("<filter", svg)
        self.assertGreater(sc.count, 100)

    def test_skull_is_dense_engraving(self):
        sc = Scene(1000, 800)
        ram_skull(EngravingEngine(sc, 3), 500, 400, 940)
        self.assertGreater(sc.count, 150)

    def test_fallback_renders_when_cairosvg_missing(self):
        saved = sys.modules.get("cairosvg", "absent")
        sys.modules["cairosvg"] = None
        try:
            sc = Scene(200, 120)
            e = EngravingEngine(sc, 2)
            sc.fill(e.ragged([(20, 20), (180, 20), (180, 100), (20, 100)], 2, 9), CRIMSON)
            e.cross_hatch([(20, 20), (180, 20), (180, 100), (20, 100)], 8, BLACK)
            im = sc.render()
        finally:
            if saved == "absent":
                sys.modules.pop("cairosvg", None)
            else:
                sys.modules["cairosvg"] = saved
        self.assertEqual(im.size, (200, 120))
        self.assertGreater(max(im.getextrema()[0]), 100)

    def test_hatching_stays_inside_polygon(self):
        sc = Scene(200, 200)
        e = EngravingEngine(sc, 4)
        n0 = sc.count
        e.hatch_polygon([(50, 50), (150, 50), (150, 150), (50, 150)], 30, 6, BLACK)
        self.assertGreater(sc.count, n0 + 8)

    def test_press_keeps_size_and_accent_color(self):
        sc = Scene(300, 200)
        sc.fill([(20, 20), (280, 20), (280, 180), (20, 180)], BLOOD, smooth=False)
        out = press.press(sc.render(), 1)
        self.assertEqual(out.size, (300, 200))
        r, g, b = out.getpixel((150, 100))
        self.assertGreater(r, 100)
        self.assertGreater(r, g + 30)

    def test_engraved_photo_is_line_screen_in_red_bone(self):
        img = photo.engrave(self.photos[1], 120, 150, "Вася", True)
        self.assertEqual(img.size, (120, 150))
        import numpy as np
        a = np.asarray(img, np.float32)
        self.assertGreater(a[..., 0].mean(), a[..., 2].mean())       # красно-костяная гамма, не синяя
        none = photo.engrave(None, 80, 80, "Яна", False)
        self.assertEqual(none.size, (80, 80))

    def test_people_card_png_compact_and_clean(self):
        png = cards.people_card("Топ по сообщениям", "с 1 по 2", [("10 350", "сообщений")], self.rows, self.photos, "за 24 часа")
        self.assertTrue(png.startswith(b"\x89PNG"))
        w, h = self.Image.open(io.BytesIO(png)).size
        self.assertEqual(w, cards.W)
        self.assertLess(h, 3600)
        self.assertLess(len(png), 3_500_000)
        self.assertClean("people")

    def test_people_single_row_long_names(self):
        self.assertTrue(cards.people_card("Топ", "x", [], self.rows[:1], {}).startswith(b"\x89PNG"))
        rows = [{"uid": i, "name": LONG if i < 3 else "Ю" * 40, "value": 1_840_000 - i * 150_000, "sub": "30%"} for i in range(1, 11)]
        cards.people_card("Очень длинный заголовок карточки для проверки переноса", "с 20.11.2026 21:00 по 20.12.2026 21:15",
                          [("1 235 350", "сообщений"), ("27", "участников"), ("345", "в сутки")], rows, self.photos, "дней в сборе: 30")
        self.assertClean("people long")

    def test_words_card(self):
        rows = [{"word": "кринж", "total": 5, "leaders": [(1, "Вася", 3), (2, "Маша", 2)]},
                {"word": "оченьдлинноеслово" * 3, "total": 3, "leaders": []}]
        png = cards.words_card("Слова", "x", [], rows, self.photos, "Топ", "за 24 часа")
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertClean("words")
        rows = [{"word": w, "total": 400 - i * 30, "leaders": [(1, LONG, 50), (2, "Маша", 30), (3, "Дима", 10)]}
                for i, w in enumerate(["кринж", "ладно", "щас", "пиздец", "ахахах", "нормально", "бля", "хз"])]
        cards.words_card("Слова за месяц", "с 1 по 2", [("52 000", "слов"), ("4 200", "разных слов"), ("1 700", "слов в сутки")],
                         rows, self.photos, "Топ слов", "дней в сборе: 30")
        self.assertClean("words rows")

    def test_hours_peak_in_every_hour(self):
        rnd = random.Random(5)
        for peak in range(0, 24, 3):
            grid = [[rnd.randint(0, 9) + (180 if h == peak and w == 6 else 0) for h in range(24)] for w in range(7)]
            by_hour = [sum(grid[d][h] for d in range(7)) for h in range(24)]
            by_day = [sum(r) for r in grid]
            data = {"grid": grid, "by_hour": by_hour, "by_day": by_day, "total": sum(by_day), "since": time.time() - 86400 * 30,
                    "night": sum(by_hour[:6])}
            png = cards.hours_card(data, "с 1 по 2", 30, DAYS, DAYS_FULL)
            self.assertTrue(png.startswith(b"\x89PNG"))
            self.assertClean(f"hours {peak}")

    def _me(self, **over):
        rnd = random.Random(2)
        me = {"name": "Вася", "d1": 120, "d7": 900, "d30": 3400, "total": 18200, "rank30": 2, "of30": 27, "rank_all": 3,
              "of_all": 40, "share": 14, "daily": [rnd.randint(0, 200) for _ in range(28)], "hours": [rnd.randint(1, 30) for _ in range(24)],
              "words": [("кринж", 90), ("ладно", 70), ("щас", 40), ("хз", 22), ("бля", 15), ("окей", 9)], "word_total": 9000,
              "streak": 12, "kind": "Сова", "trend": "+18%", "wpm": "2,6", "week_rank": 2, "week_of": 27, "week_prev": 4,
              "own": [("кринж", 90, 61), ("щас", 40, 44), ("оченьдлинноеефирменное" * 2, 12, 30)]}
        me.update(over)
        return me

    def test_me_card_variants(self):
        labels = [f"{d:02d}" for d in range(1, 29)]
        for name in ("Вася", LONG):
            for ph in (None, self.photos[1]):
                png = cards.me_card(self._me(name=name), ph, 1, labels)
                self.assertTrue(png.startswith(b"\x89PNG"))
                self.assertClean(f"me {name[:5]} {bool(ph)}")
        empty = self._me(rank30=None, d30=0, d1=0, d7=0, words=[], own=[], kind=None, week_rank=None, rank_all=None,
                         week_prev=None, hours=[0] * 24, daily=[0] * 28)
        self.assertTrue(cards.me_card(empty, None, 1, labels).startswith(b"\x89PNG"))
        self.assertClean("me empty")

    def test_stat_cards_routes_to_engraving_and_falls_back(self):
        png = stat_cards.people_card("Топ", "x", [], self.rows[:3], {})
        self.assertTrue(png.startswith(b"\x89PNG"))
        saved = cards.people_card
        cards.people_card = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            with self.assertLogs("stat_cards", level="ERROR") as logs:           # ошибка уходит в лог, а не в консоль
                png = stat_cards.people_card("Топ", "x", [], self.rows[:3], {})      # откат на классическую карточку
            self.assertIn("people_card", logs.output[0])
        finally:
            cards.people_card = saved
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_text_is_stroked_and_palette_is_black_red(self):
        import numpy as np
        png = cards.people_card("Топ", "x", [("1", "сообщений")], self.rows[:4], {})
        a = np.asarray(self.Image.open(io.BytesIO(png)).convert("RGB"), np.float32)
        self.assertGreater(a[..., 0].mean(), a[..., 2].mean() * 1.5)           # красно-чёрная гамма
        self.assertLess(a.mean(), 60)                                           # тёмный холст
        self.assertGreater(a.max(), 230)                                        # светлый костяной текст есть


if __name__ == "__main__":
    unittest.main()
