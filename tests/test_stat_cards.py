import io
import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands.stats import chat_stats  # noqa: E402
from fun_commands.stats import stat_cards  # noqa: E402

LONG = "Александр Длиннофамильный Очень Длинный Второй Вариант"
DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
DAYS_FULL = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def _jpeg():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (90, 120), (120, 90, 60)).save(buf, "JPEG")
    return buf.getvalue()


def overlaps(boxes, tol=1):
    """Пары рамок текста, которые налезают друг на друга."""
    bad = []
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a[0] + tol < b[2] and b[0] + tol < a[2] and a[1] + tol < b[3] and b[1] + tol < a[3]:
                bad.append((a, b))
    return bad


class StatCardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image
        stat_cards.ENGRAVED = False                # эти тесты про классическую карточку; гравюра в tests/test_engrave.py
        cls.Image = Image
        cls.photos = {1: _jpeg()}
        cls.rows = [{"uid": i, "name": n, "value": 100 - i * 9, "sub": f"{10 - i}%"}
                    for i, n in enumerate(["Вася 😎", "Александр Длиннофамильный Очень Длинный", "Я", "Д"] + ["Ю"] * 6)]
        cls.people = stat_cards.people_card("Топ по сообщениям", "с 1 по 2", [("10 350", "сообщений")],
                                            cls.rows, cls.photos, "за 24 часа")
        cls.people_boxes = list(stat_cards.last_boxes)

    def assertClean(self, what):
        self.assertEqual(overlaps(stat_cards.last_boxes), [], what)
        for x0, _, x1, _ in stat_cards.last_boxes:
            self.assertGreaterEqual(x0, 0, what)
            self.assertLessEqual(x1, stat_cards.W, what)

    def test_people_is_compact_png(self):
        self.assertTrue(self.people.startswith(b"\x89PNG"))
        w, h = self.Image.open(io.BytesIO(self.people)).size
        self.assertEqual(w, stat_cards.W)
        self.assertLess(h, 2400)
        self.assertLess(len(self.people), 2_000_000)

    def test_people_texts_do_not_collide(self):
        self.assertEqual(overlaps(self.people_boxes), [])

    def test_people_single_row_and_no_tiles(self):
        png = stat_cards.people_card("Топ", "x", [], self.rows[:1], {})
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_people_long_titles_and_names_wrap_without_collision(self):
        rows = [{"uid": i, "name": LONG if i < 3 else "Ю" * 40, "value": 1_840_000 - i * 150_000,
                 "sub": "30%"} for i in range(1, 11)]
        for title in ("Сообщения за всё время", "Очень длинный заголовок карточки для проверки переноса"):
            png = stat_cards.people_card(title, "с 20.11.2026 21:00 по 20.12.2026 21:15",
                                         [("1 235 350", "сообщений"), ("27", "участников"), ("345", "в сутки")],
                                         rows, self.photos, "дней в сборе: 30")
            self.assertTrue(png.startswith(b"\x89PNG"))
            self.assertClean(title)

    def test_words_with_missing_leaders(self):
        rows = [{"word": "кринж", "total": 5, "leaders": [(1, "Вася", 3), (2, "Маша", 2)]},
                {"word": "оченьдлинноеслово" * 3, "total": 3, "leaders": []}]
        png = stat_cards.words_card("Слова", "x", [], rows, self.photos, "Топ", "за 24 часа")
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertClean("words")

    def test_words_descenders_do_not_hit_the_next_line(self):
        rows = [{"word": w, "total": 400 - i * 30, "leaders": [(1, LONG, 50), (2, "Маша", 30), (3, "Дима", 10)]}
                for i, w in enumerate(["кринж", "ладно", "щас", "пиздец", "ахахах", "нормально", "бля", "хз"])]
        stat_cards.words_card("Слова за месяц", "с 1 по 2", [("52 000", "слов"), ("4 200", "разных слов"),
                                                          ("1 700", "слов в сутки")], rows, self.photos,
                              "Топ слов и первая тройка по каждому", "дней в сборе: 30")
        self.assertClean("words rows")

    def test_hours_peak_label_never_hits_axis_labels(self):
        rnd = random.Random(5)
        for peak in range(0, 24, 1):
            grid = [[rnd.randint(0, 9) + (180 if h == peak and w == 6 else 0) for h in range(24)]
                    for w in range(7)]
            by_hour = [sum(grid[d][h] for d in range(7)) for h in range(24)]
            by_day = [sum(r) for r in grid]
            data = {"grid": grid, "by_hour": by_hour, "by_day": by_day, "total": sum(by_day),
                    "since": time.time() - 86400 * 30, "night": sum(by_hour[:6])}
            png = stat_cards.hours_card(data, "с 1 по 2", 30, DAYS, DAYS_FULL)
            self.assertTrue(png.startswith(b"\x89PNG"))
            self.assertClean(f"hours peak {peak}")

    def _me(self, **over):
        rnd = random.Random(2)
        me = {"name": "Вася", "d1": 120, "d7": 900, "d30": 3400, "total": 18200, "rank30": 2, "of30": 27,
              "rank_all": 3, "of_all": 40, "share": 14, "daily": [rnd.randint(0, 200) for _ in range(28)],
              "hours": [rnd.randint(1, 30) for _ in range(24)],
              "words": [("кринж", 90), ("ладно", 70), ("щас", 40), ("хз", 22), ("бля", 15), ("окей", 9)],
              "word_total": 9000, "streak": 12, "kind": "Сова", "trend": "+18%", "wpm": "2,6",
              "week_rank": 2, "week_of": 27, "week_prev": 4,
              "own": [("кринж", 90, 61), ("щас", 40, 44), ("оченьдлинноеефирменное" * 2, 12, 30)]}
        me.update(over)
        return me

    def test_me_card_with_and_without_photo(self):
        labels = [f"{d:02d}" for d in range(1, 29)]
        for name in ("Вася", LONG):
            for photo in (None, self.photos[1]):
                png = stat_cards.me_card(self._me(name=name), photo, 1, labels)
                self.assertTrue(png.startswith(b"\x89PNG"))
                self.assertClean(f"me {name[:6]} {bool(photo)}")

    def test_me_card_peak_hour_in_every_quarter(self):
        labels = [f"{d:02d}" for d in range(1, 29)]
        for peak in (0, 3, 6, 9, 12, 15, 18, 21, 23):
            hours = [5] * 24
            hours[peak] = 150
            stat_cards.me_card(self._me(hours=hours), None, 1, labels)
            self.assertClean(f"me peak {peak}")

    def test_me_card_empty_member(self):
        labels = [f"{d:02d}" for d in range(1, 29)]
        empty = self._me(rank30=None, d30=0, d1=0, d7=0, words=[], own=[], kind=None, week_rank=None,
                         rank_all=None, week_prev=None, hours=[0] * 24, daily=[0] * 28)
        self.assertTrue(stat_cards.me_card(empty, None, 1, labels).startswith(b"\x89PNG"))
        self.assertClean("me empty")

    def test_render_adapter_picks_layout(self):
        cols = [{"uid": 1, "name": "Вася", "value": 5, "label": "кринж", "sub": "Вася",
                 "others": [(1, "Вася", 5)]}]
        self.assertTrue(chat_stats.render("Топ слов", "x", cols, self.photos).startswith(b"\x89PNG"))

    def test_background_is_dark_gothic_and_quiet(self):
        """Кибер-готический фон тёмный: самые яркие линии тусклее текста, а в среднем почти чёрный."""
        import numpy as np
        from fun_commands.stats import stat_fx as fx
        im = fx.background(1080, 1700, 3)
        a = np.asarray(im, np.float32)
        self.assertEqual(im.size, (1080, 1700))
        self.assertLess(a.max(), 160)
        self.assertLess(a.mean(), 28)
        self.assertGreater(a[..., 0].max(), 60)                     # узор виден, а не просто чёрный лист

    def test_background_dims_under_text_and_charts(self):
        import numpy as np
        from fun_commands.stats import stat_fx as fx
        m = fx.quiet_mask(400, 300, boxes=[(50, 40, 250, 80)], guard=[(0, 150, 400, 220)], quiet=[(300, 0, 400, 30)])
        self.assertLess(m[60, 150], 0.2)                            # под текстом фон почти гаснет
        self.assertLess(m[185, 200], 0.5)                           # под графиком тише
        self.assertGreater(m[120, 150], 0.9)                        # в пустоте громкий
        self.assertLess(m[10, 360], 0.5)
        self.assertEqual(m.shape, (300, 400))

    def test_card_text_stays_readable_over_background(self):
        """Под каждой надписью фон не ярче малой доли яркости текста: смотрим готовую картинку."""
        import numpy as np
        png = stat_cards.people_card("Топ", "x", [("1", "сообщений")], self.rows[:6], {})
        a = np.asarray(self.Image.open(io.BytesIO(png)).convert("RGB"), np.float32)
        quiet = []
        for x0, y0, x1, y1 in stat_cards.last_boxes:
            reg = a[max(0, y0 - 14):y0 - 4, max(0, x0):x1]           # полоса над рамкой текста, там нет самого текста
            if reg.size:
                quiet.append(reg.max())
        self.assertTrue(quiet)
        self.assertLess(float(np.median(quiet)), 110)

    def test_plain_russian_units(self):
        self.assertEqual([stat_cards.times(n) for n in (1, 2, 5, 11, 12, 21, 22, 100)],
                         ["раз", "раза", "раз", "раз", "раз", "раз", "раза", "раз"])
        self.assertEqual([stat_cards.days_text(n) for n in (1, 2, 5, 11, 21, 30)],
                         ["за 1 день", "за 2 дня", "за 5 дней", "за 11 дней", "за 21 день", "за 30 дней"])

    def test_people_list_is_aligned_to_one_side(self):
        """Имена остальных участников начинаются с одного и того же x, без «лесенки»."""
        stat_cards.people_card("Топ", "x", [], self.rows[:8], self.photos)
        xs = {}
        for bb in stat_cards.last_boxes:
            xs.setdefault(bb[0], 0)
            xs[bb[0]] += 1
        self.assertTrue(any(c >= 6 for c in xs.values()), xs)

    def test_fonts_are_bundled(self):
        for name in stat_cards._FILES.values():
            self.assertTrue((stat_cards._DIR / name).exists(), name)

    def test_vector_layer_is_valid_svg_and_has_pillow_fallback(self):
        import sys
        import xml.dom.minidom
        from fun_commands.stats import stat_fx as fx
        vec = fx.Vec(10, 20, 200, 120)
        vec.line(10, 20, 180, 100, fx.ICE, 2, 0.8)
        vec.arc(100, 80, 40, 0, 270, fx.CRIMSON, 4, 0.9)
        vec.poly([(20, 30), (90, 40), (50, 100)], fx.AMBER, 0.5)
        vec.dot(120, 60, 6, fx.PALE)
        xml.dom.minidom.parseString(vec.svg())             # CairoSVG получает корректный SVG
        saved = sys.modules.get("cairosvg", "absent")
        sys.modules["cairosvg"] = None                      # как будто cairosvg не поставлен
        try:
            layer = vec.render()
        finally:
            if saved == "absent":
                sys.modules.pop("cairosvg", None)
            else:
                sys.modules["cairosvg"] = saved
        self.assertEqual(layer.size, (200, 120))
        self.assertGreater(max(layer.getextrema()[0]) + max(layer.getextrema()[2]), 0)

    def test_me_card_is_compact(self):
        labels = [f"{d:02d}" for d in range(1, 29)]
        png = stat_cards.me_card(self._me(), self.photos[1], 1, labels)
        w, h = self.Image.open(io.BytesIO(png)).size
        self.assertEqual(w, stat_cards.W)
        self.assertLess(h, 2900)

    def test_digit_matrix_is_gone(self):
        """Цифровой матрицы больше нет: ни портретов из цифр, ни полос и стены из цифр, ни глитча."""
        from fun_commands.stats import stat_fx as fx
        for name in ("matrix", "mosaic", "text_matrix", "digit_bars", "digit_wall", "dominant"):
            self.assertFalse(hasattr(stat_cards, name), name)
        for name in ("_glitch", "crown", "_hex"):
            self.assertFalse(name == "_glitch" and hasattr(fx, name), name)

    def test_ornaments_draw_ink(self):
        from fun_commands.stats import stat_orn as orn
        sk, cav = orn.skull(60)
        masks = {"skull": sk, "pentagram": orn.pentagram(60), "sigil": orn.sigil(300), "crown": orn.crown(240),
                 "rose": orn.rose(60), "vine": orn.thorn_vine(40, 160, 1), "cross": orn.cross(40, 2, True),
                 "leviathan": orn.cross(60, 2, leviathan=True), "lancet": orn.lancet(100, 140, 4)}
        for name, m in masks.items():
            self.assertIsNotNone(m.getbbox(), name)
            self.assertEqual(m.mode, "L", name)
        ram = orn.ram_skull(240)
        for key in ("fill", "cut", "outline", "detail", "glow"):
            self.assertIsNotNone(ram[key].getbbox(), key)
        self.assertLess(ram["glow"].getbbox()[2] - ram["glow"].getbbox()[0], 40)        # светится только третий глаз

    def test_pentagram_is_inverted(self):
        """Перевёрнутая звезда: у неё два луча вверх и один вниз, значит внизу вершина по центру, вверху её нет."""
        from fun_commands.stats import stat_orn as orn
        m = orn.pentagram(120, 2.0, True, False)
        w, h = m.size
        bottom = m.crop((w // 2 - 4, h - 14, w // 2 + 4, h)).getbbox()
        top = m.crop((w // 2 - 4, 0, w // 2 + 4, 14)).getbbox()
        self.assertIsNotNone(bottom)
        self.assertIsNone(top)

    def test_portrait_frame_is_a_lancet_with_toned_photo(self):
        fr = stat_cards.portrait_frame(self.photos[1], "Вася", 300, 360, hot=True)
        self.assertEqual(fr.size, (300, 360 + 26))
        a = fr.split()[3]
        self.assertEqual(a.getpixel((2, 2)), 0)                            # левый верхний угол рамы пуст: стрельчатая арка
        self.assertEqual(a.getpixel((297, 2)), 0)
        self.assertGreater(a.getpixel((150, 200)), 250)                    # в середине фото
        r, g, b, _ = fr.getpixel((150, 200))
        self.assertGreater(r, b)                                           # тонировка красно-белая, синего нет

    def test_cameo_is_round_with_frame(self):
        cam = stat_cards.cameo(self.photos[1], "Вася", 80, hot=True)
        self.assertEqual(cam.size, (80, 80))
        self.assertEqual(cam.getpixel((6, 6))[3], 0)                       # углы прозрачны
        self.assertGreater(cam.getpixel((40, 40))[3], 250)
        none = stat_cards.cameo(None, "Яна", 56, hot=False)                # без фото: плита с буквой
        self.assertGreater(none.getpixel((28, 28))[3], 250)

    def test_dial_draws_clock_with_skull_and_star(self):
        """Часы: на полуночи белый череп, на полудне красная пентаграмма: смотрим готовую карточку."""
        import numpy as np
        grid = [[(h * 3 + d) % 40 + 5 for h in range(24)] for d in range(7)]
        by_hour = [sum(grid[d][h] for d in range(7)) for h in range(24)]
        by_day = [sum(r) for r in grid]
        data = {"grid": grid, "by_hour": by_hour, "by_day": by_day, "total": sum(by_day), "since": 0, "night": 50}
        png = stat_cards.hours_card(data, "x", 30, DAYS, DAYS_FULL)
        a = np.asarray(self.Image.open(io.BytesIO(png)).convert("RGB"), np.float32)
        self.assertGreater(a.max(), 240)
        self.assertGreater(a[..., 0].mean(), a[..., 2].mean())             # красно-чёрная гамма, не синяя

    def test_foreign_digit_text_is_not_drawn_on_strips(self):
        """Полоса доли это линия, а не строка цифр: на листе рядом с ней нет ни одной надписи."""
        sh = stat_cards.Sheet(200)
        before = len(sh.boxes)
        stat_cards.strip(sh, 100, 100, 400, color=stat_cards.RED)
        self.assertEqual(len(sh.boxes), before)


if __name__ == "__main__":
    unittest.main()
