"""Тепловая карта слов «/слова неделя|месяц|вся»."""
import io
import time
import unittest

from tests import _stubs  # noqa: F401

from fun_commands import chat_stats, heatmap


def _data(n=20, words=False):
    people = [(100 + i, f"Участник {i}", 5000 - i * 200) for i in range(n)]
    total = sum(p[2] for p in people)
    data = {"total": total, "participants": n, "since": time.time() - 3 * 86400,
            "word_total": 0, "word_unique": 0, "people": people, "words": [], "leaders": {}}
    if words:
        names = ["привет", "очень-длинное-слово-для-проверки", "да", "ааа", "кот"] * 4
        rows = [(f"{names[i]}{i}", 100, "Вася", 900 - i * 30) for i in range(n)]
        data["words"] = rows
        data["leaders"] = {w: [(100 + k, f"Имя {k} " * 3, 50 - k) for k in range(3)] for w, *_ in rows}
        data["word_total"], data["word_unique"] = 20000, 3000
    return data


class SquarifyTests(unittest.TestCase):
    def test_areas_proportional_and_fill_the_box(self):
        values = [50, 30, 10, 5, 3, 2]
        rects = heatmap.squarify(values, 0, 0, 100, 60)
        self.assertEqual(len(rects), len(values))
        self.assertAlmostEqual(sum(w * h for _, _, w, h in rects), 100 * 60, places=3)
        for (x, y, w, h), v in zip(rects, values):
            self.assertAlmostEqual(w * h, v / sum(values) * 6000, places=3)
            self.assertGreaterEqual(x, -1e-9)
            self.assertLessEqual(x + w, 100 + 1e-6)
            self.assertLessEqual(y + h, 60 + 1e-6)

    def test_layout_has_no_gaps_and_keeps_minimum_size(self):
        rects = heatmap.layout([10000, 100, 50, 1], 6, 80, 348, 380)
        self.assertEqual(sum((c - a) * (e - b) for a, b, c, e in rects), 348 * 380)
        self.assertGreater((rects[-1][2] - rects[-1][0]) * (rects[-1][3] - rects[-1][1]), 1000)
        self.assertEqual(heatmap.layout([], 0, 0, 10, 10), [])


class RenderTests(unittest.TestCase):
    def _png(self, data, period="месяц", photos=None):
        from PIL import Image
        png = heatmap.render_heat(data, photos or {}, "words", period)
        self.assertTrue(png.startswith(b"\x89PNG"))
        return Image.open(io.BytesIO(png))

    def test_twenty_words_long_words_and_names(self):
        im = self._png(_data(20, words=True), "неделя")
        self.assertEqual(im.size[0], heatmap.W)

    def test_edge_cases(self):
        self._png(_data(1, words=True), "вся")                   # одно слово
        self._png(_data(2, words=True))
        one = _data(1, words=True)
        one["leaders"] = {}                                       # у слова нет лидеров
        self._png(one)
        zero = _data(3, words=True)
        zero["words"] = [("а", 1, "", 0), ("бб", 2, "Эй", 0), ("😀", 3, "😀😀", 0)]
        zero["leaders"] = {}
        self._png(zero)

    def test_photo_avatar(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), (200, 120, 60)).save(buf, "JPEG")
        self._png(_data(5, words=True), photos={100: buf.getvalue(), 101: b"not an image"})

    def test_same_data_same_picture(self):
        data = _data(8, words=True)
        self.assertEqual(heatmap.render_heat(data, {}, "words", "месяц"), heatmap.render_heat(data, {}, "words", "месяц"))


class DataTests(unittest.TestCase):
    def test_top_limit_is_configurable(self):
        rows = [(f"слово{i}", 100 - i) for i in range(50)]
        total, unique, top = chat_stats._word_totals(rows, 20)
        self.assertEqual((len(top), unique), (20, 50))
        self.assertEqual(len(chat_stats._word_totals(rows)[2]), chat_stats.TOP_N)
        self.assertEqual(chat_stats.HEAT_N, 20)

    def test_period_query_returns_twenty(self):
        h = chat_stats._hour(time.time())
        chat_id = 777001
        msgs = {(chat_id, u, h): 100 - u for u in range(30)}
        words = {(chat_id, u, h, f"слово{w}"): 1 + u for u in range(5) for w in range(40)}
        chat_stats._flush_sync(msgs, words, {(chat_id, u): f"Имя {u}" for u in range(30)}, False)
        data = chat_stats._top_all_sync(chat_id, set(), chat_stats.MONTH_HOURS, True, chat_stats.HEAT_N)
        self.assertEqual(len(data["words"]), 20)
        self.assertEqual(len(chat_stats._top_all_sync(chat_id, set(), None)["people"]), chat_stats.TOP_N)
        self.assertTrue(heatmap.render_heat(data, {}, "words", "месяц").startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
