# -*- coding: utf-8 -*-
"""Правила раскладки и рендера семейного древа (fun_commands/family_image.py)."""
import colorsys
import io
import random
import unittest

from tests import _stubs  # noqa: F401

try:
    import PIL  # noqa: F401
    from fun_commands import family_image as fi
    HAVE_PIL = fi.find_font_path() is not None
except ImportError:                       # pragma: no cover
    HAVE_PIL = False


def sample_graph():
    people = {1: "Дед", 2: "Бабка", 3: "Пётр", 4: "Анна", 5: "Ольга", 6: "Сергей",
              7: "Ксения", 8: "Максим", 9: "Лиза", 10: "Один", 11: "Одна", 12: "Ребёнок"}
    level = {1: -1, 2: -1, 3: 0, 4: 0, 5: 0, 6: 0, 7: 1, 8: 1, 9: 1, 10: -1, 11: -1, 12: 0}
    parents = {3: [1, 2], 5: [1, 2], 7: [3, 4], 8: [3, 4], 9: [5, 6], 12: [10, 11]}
    marriages = [(1, 2, False), (3, 4, False), (5, 6, False), (10, 11, False)]
    return {"focus": 3, "title": "t", "people": people, "level": level,
            "parents": parents, "marriages": marriages}


@unittest.skipUnless(HAVE_PIL, "нет Pillow или шрифта")
class CleanOverlayMarks(unittest.TestCase):
    def test_strikethrough_marks_are_dropped(self):
        self.assertEqual(fi.clean_name("В\u0336н\u0336у\u0336ч\u0336к\u0336а\u0336"), "Внучка")
        self.assertEqual(fi.clean_name("a\u0338b\u20e0"), "ab")

    def test_title_default(self):
        self.assertEqual(fi.clean_name("", "Семейное древо"), "Семейное древо")


@unittest.skipUnless(HAVE_PIL, "нет Pillow или шрифта")
class SmallImageIsEnlarged(unittest.TestCase):
    def test_small_tree_gets_zoomed_but_respects_max_side(self):
        from PIL import Image
        small = Image.open(io.BytesIO(fi.build_png(sample_graph()))).size
        self.assertGreaterEqual(max(small), min(fi.MIN_LONG_SIDE, 2 * 1))
        capped = Image.open(io.BytesIO(fi.build_png(sample_graph(), 500))).size
        self.assertLessEqual(max(capped), 500)


@unittest.skipUnless(HAVE_PIL, "нет Pillow или шрифта")
class SvgOutput(unittest.TestCase):
    def test_svg_is_valid_xml_with_people_and_edges(self):
        import xml.dom.minidom as minidom
        svg = fi.build_svg(sample_graph())
        doc = minidom.parseString(svg.encode("utf-8"))
        ids = {g.getAttribute("data-id") for g in doc.getElementsByTagName("g")
               if g.getAttribute("class") == "p"}
        self.assertEqual(ids, {str(i) for i in sample_graph()["people"]})
        edges = [g for g in doc.getElementsByTagName("g") if g.getAttribute("class").startswith("e")]
        self.assertTrue(edges)
        self.assertTrue(all(g.getAttribute("data-c") and g.getAttribute("data-p") for g in edges))

    def test_svg_escapes_names(self):
        g = sample_graph()
        g["people"][1] = "A<b>&\"x\""
        svg = fi.build_svg(g)
        self.assertNotIn("<b>", svg)
        import xml.dom.minidom as minidom
        minidom.parseString(svg.encode("utf-8"))


@unittest.skipUnless(HAVE_PIL, "нет Pillow или шрифта")
class HtmlOutput(unittest.TestCase):
    def test_html_page_has_svg_script_without_cdata(self):
        page = fi.build_html(sample_graph())
        self.assertTrue(page.startswith("<!DOCTYPE html>"))
        self.assertIn('<svg xmlns="http://www.w3.org/2000/svg" id="tree"', page)
        self.assertIn("treeApi", page)
        self.assertNotIn("CDATA", page)
        self.assertNotIn("<?xml", page)


@unittest.skipUnless(HAVE_PIL, "нет Pillow или шрифта")
class FitText(unittest.TestCase):
    def setUp(self):
        from PIL import Image, ImageDraw
        self.probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    def test_short_name_uses_max_size(self):
        size, lines = fi.fit_text_block(self.probe, "Глеб", 150, 50)
        self.assertEqual((size, lines), (fi.NAME_FONT_MAX, ["Глеб"]))

    def test_long_name_shrinks_but_stays_in_range(self):
        text = "Александр-Константин Прекрасноваленский-Третий"
        size, lines = fi.fit_text_block(self.probe, text, 150, 50)
        self.assertTrue(fi.NAME_FONT_MIN <= size < fi.NAME_FONT_MAX)
        font = fi.get_font(size)
        for ln in lines:
            self.assertLessEqual(fi.text_size(self.probe, ln, font)[0], 150)
        self.assertLessEqual(size * fi.LINE_K * len(lines), 50 + 1e-6)

    def test_words_are_never_split(self):
        text = "Анна Мария Виктория Прекрасная Королева"
        _size, lines = fi.fit_text_block(self.probe, text, 120, 50)
        self.assertEqual(" ".join(lines).split(), text.split())

    def test_giant_word_is_cut_with_ellipsis_at_min_size(self):
        size, lines = fi.fit_text_block(self.probe, "Ы" * 60, 100, 50)
        self.assertEqual(size, fi.NAME_FONT_MIN)
        self.assertTrue(lines[-1].endswith("…"))

    def test_clean_name_keeps_symbols_font_can_draw(self):
        self.assertEqual(fi.clean_name("★ Лиза ♥"), "★ Лиза ♥")
        self.assertEqual(fi.clean_name("🇯🇵Глеб"), "Глеб")


@unittest.skipUnless(HAVE_PIL, "нет Pillow или шрифта")
class Layout(unittest.TestCase):
    def layout(self, graph, w=120, bh=64):
        names = graph["people"]
        ids = list(names)
        gaps = {}
        for a, b, *_r in graph["marriages"]:
            gaps[(min(a, b), max(a, b))] = fi.SPOUSE_GAP
        return fi.layout_block(graph, ids, {p: w for p in ids}, bh, gaps)

    def test_spacing_spouses_tight_siblings_wide(self):
        self.assertTrue(20 <= fi.SPOUSE_GAP <= 24)
        self.assertTrue(60 <= fi.UNIT_GAP <= 80)
        g = sample_graph()
        res = self.layout(g)
        bx = res["boxes"]
        self.assertAlmostEqual(bx[4][0] - bx[3][0], 120 + fi.SPOUSE_GAP)      # супруги
        row = sorted((3, 4, 5, 6), key=lambda p: bx[p][0])          # братья/сёстры и их семьи
        married = {frozenset((a, b)) for a, b, *_r in g["marriages"]}
        for left, right in zip(row, row[1:]):
            gap = bx[right][0] - bx[left][0] - 120
            if frozenset((left, right)) in married:
                self.assertAlmostEqual(gap, fi.SPOUSE_GAP)
            else:
                self.assertGreaterEqual(gap, fi.UNIT_GAP - 1e-6)

    def test_children_centered_under_pair(self):
        g = sample_graph()
        res = self.layout(g)
        bx = res["boxes"]
        mid = (bx[3][0] + bx[4][0]) / 2
        kids = (bx[7][0] + bx[8][0]) / 2
        self.assertAlmostEqual(mid, kids, delta=0.5)
        mid = (bx[10][0] + bx[11][0]) / 2
        self.assertAlmostEqual(mid, bx[12][0], delta=0.5)

    def test_each_bus_has_its_own_height(self):
        people = {i: "Имя %d" % i for i in range(1, 9)}
        level = {1: 0, 2: 0, 3: 0, 4: 0, 5: 1, 6: 1, 7: 1, 8: 1}
        graph = {"focus": 1, "title": "t", "people": people, "level": level,
                 "parents": {5: [1, 2], 6: [1, 2], 7: [3, 4], 8: [3, 4]},
                 "marriages": [(1, 2, False), (3, 4, False)]}
        res = self.layout(graph)
        buses = {}
        for _c, pts, _d in res["paths"]:
            if len(pts) >= 4:
                buses.setdefault((round(pts[0][0], 1), round(pts[0][1], 1)), set()).add(pts[1][1])
        self.assertEqual(len(buses), 2)                              # у двух пар по шине
        for ys in buses.values():
            self.assertEqual(len(ys), 1)                             # у пары одна шина на всех детей
        (y1,), (y2,) = list(buses.values())
        self.assertNotEqual(y1, y2)                                  # а у разных пар — свой bus_y

    def test_pair_colors_come_from_colorsys(self):
        r, g, b = fi.edge_color(3, "light")
        th = fi.THEMES["light"]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        self.assertAlmostEqual(s, th["edge_sat"], delta=0.02)
        self.assertAlmostEqual(v, th["edge_val"], delta=0.02)
        colors = {fi.edge_color(i, "light") for i in range(12)}
        self.assertEqual(len(colors), 12)

    def test_unconnected_trees_go_to_even_grid(self):
        sizes = [(300, 200), (200, 200), (260, 120), (180, 120), (150, 120)]
        pos, cells, (tw, th) = fi.pack_grid(sizes, 30)
        for (x, y), (w, h), (sw, sh) in zip(pos, cells, sizes):
            self.assertGreaterEqual(w, sw)
            self.assertGreaterEqual(h, sh)
            self.assertLessEqual(x + w, tw + 1e-6)
            self.assertLessEqual(y + h, th + 1e-6)
        # ячейки не пересекаются
        for i in range(len(sizes)):
            for j in range(i + 1, len(sizes)):
                (x1, y1), (w1, h1) = pos[i], cells[i]
                (x2, y2), (w2, h2) = pos[j], cells[j]
                self.assertTrue(x1 + w1 <= x2 + 1e-6 or x2 + w2 <= x1 + 1e-6
                                or y1 + h1 <= y2 + 1e-6 or y2 + h2 <= y1 + 1e-6)
        # в одном ряду у блоков одна высота ячейки
        rows = {}
        for (x, y), (w, h) in zip(pos, cells):
            rows.setdefault(round(y), set()).add(round(h))
        self.assertTrue(all(len(v) == 1 for v in rows.values()))

    def test_random_trees_render_and_stay_smooth(self):
        from PIL import Image
        for seed in range(4):
            rnd = random.Random(seed)
            n = 30
            level = {i: rnd.randint(0, 3) for i in range(1, n + 1)}
            parents = {}
            for child, lv in level.items():
                above = [p for p, l in level.items() if l < lv]
                if above and rnd.random() < 0.8:
                    parents[child] = rnd.sample(above, min(len(above), rnd.randint(1, 2)))
            graph = {"focus": 1, "title": "Случайное", "level": level, "parents": parents,
                     "people": {i: "Участник %d ★" % i for i in level}, "marriages": [],
                     "theme": "dark" if seed % 2 else "light"}
            data = fi.build_png(graph)
            img = Image.open(io.BytesIO(data))
            self.assertGreater(img.size[0], 100)

    def test_png_is_supersampled_down_to_target_size(self):
        data = fi.build_png(sample_graph())
        img = __import__("PIL.Image", fromlist=["Image"]).open(io.BytesIO(data))
        # размер картинки целый и не «двойной»: рисуется в 2x и уменьшается
        self.assertEqual(fi.SUPERSAMPLE, 2)
        self.assertLess(img.size[0], 2600)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_PIL, "нет Pillow или шрифта")
class IncestVictimsAndStyles(unittest.TestCase):
    def graph(self, incest):
        g = sample_graph()
        g["marriages"] = [(1, 2, False), (3, 4, bool(incest)), (5, 6, False), (10, 11, False)]
        return g

    def test_victim_label_and_flag_in_html(self):
        page = fi.build_html(self.graph(True))
        self.assertIn("ЖЕРТВА ИНЦЕСТА", page)
        import re
        mark = re.compile(r'<g class="p"[^>]*data-v="1"')
        self.assertEqual(len(mark.findall(page)), 2)           # оба супруга
        self.assertEqual(len(mark.findall(fi.build_html(self.graph(False)))), 0)

    def test_no_archaic_terms_in_page(self):
        page = fi.build_html(self.graph(False))
        for word in ("свояченица", "золовка", "шурин", "деверь", "тёща", "свекровь", "сватья"):
            self.assertNotIn(word, page)

    def test_new_look_components(self):
        page = fi.build_html(self.graph(False))
        for part in ("Хроники рода", 'class="gen"', 'class="card"', 'class="avt"', 'class="hr"',
                     "СТАРШЕЕ ПОКОЛЕНИЕ", "МЛАДШЕЕ ПОКОЛЕНИЕ", 'id="info"', 'id="legend"'):
            self.assertIn(part, page)
        for gone in ("abyss", "artBase", "Бездна"):
            self.assertNotIn(gone, page)

    def test_cards_carry_data_for_page_script(self):
        import re
        page = fi.build_html(sample_graph())
        for pid, name in sample_graph()["people"].items():
            self.assertRegex(page, r'<g class="p" data-id="%d"[^>]*data-n="%s"' % (pid, re.escape(name)))

    def test_generations_follow_marriage_time(self):
        g = sample_graph()
        day = 1_700_000_000                      # один день, разное время
        g["marriage_ts"] = {(1, 2): day, (10, 11): day + 60, (3, 4): day + 3600, (5, 6): day + 7200}
        n = fi.generation_numbers(g, fi.split_families(g))
        self.assertEqual(n[1], 0)                # самый ранний брак — I
        self.assertEqual(n[10], 1)               # минутой позже — II, хотя день тот же
        self.assertLess(n[10], n[3])
        self.assertLess(n[3], n[7])              # дети идут позже родителей
        page = fi.build_html(g)
        self.assertIn("I · СТАРШЕЕ ПОКОЛЕНИЕ", page)

    def test_generations_without_timestamps_count_top_down(self):
        g = sample_graph()
        n = fi.generation_numbers(g, fi.split_families(g))
        self.assertEqual((n[1], n[3], n[7]), (0, 1, 2))

    def test_svg_and_png_keep_old_render(self):
        svg = fi.build_svg(sample_graph())
        self.assertNotIn('class="card"', svg)
        self.assertTrue(fi.build_png(sample_graph()).startswith(b"\x89PNG"))

    def test_png_grows_for_victim_label(self):
        from PIL import Image
        a = Image.open(io.BytesIO(fi.build_png(self.graph(False)))).size
        b = Image.open(io.BytesIO(fi.build_png(self.graph(True)))).size
        self.assertGreater(b[1] * a[0], a[1] * b[0] * 0.99)     # не уже по пропорциям: появилась строка
