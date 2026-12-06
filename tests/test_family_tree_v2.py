import asyncio
import random
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401

from fun_commands import marriage as m
from tests.test_shelter import Base, FakeClient, FakeEvent, make_user

CHAT = 1


def scenario(db):
    """1 «Я» женился на 2 «Антвор», усыновили 4 «Говно»; ушёл от 2 к 3 «Моча»."""
    for uid, name in ((1, "Я"), (2, "Антвор"), (3, "Моча"), (4, "Говно")):
        m.remember(db, CHAT, uid, name)
    m.create_marriage(db, CHAT, 1, 2, False)
    m.create_adoption(db, CHAT, 1, 2, 4)
    m.end_marriage(db, CHAT, 1)
    m.create_marriage(db, CHAT, 1, 3, False)


def set_genders(db, **kw):
    for uid, g in kw.items():
        m.set_pref(db, int(uid[1:]), "gender", g)


class StepAdoption(Base):
    def test_new_couple_adopts_child_of_ex(self):
        with m.session() as db:
            scenario(db)
            self.assertIsNone(m.adopt_error(db, CHAT, 1, 3, 4))
            self.assertEqual(m.step_parent_of_pair(db, CHAT, 1, 3, 4), 3)
            m.create_adoption(db, CHAT, 1, 3, 4)
            self.assertEqual(m.load_parents(db, CHAT)[4], {1, 2, 3})
            self.assertEqual(m.load_parent_kinds(db, CHAT), {(4, 3): "step"})

    def test_first_adoption_is_not_step(self):
        with m.session() as db:
            scenario(db)
            self.assertEqual(m.load_parent_kinds(db, CHAT), {})
            self.assertIsNone(m.step_parent_of_pair(db, CHAT, 1, 2, 4))

    def test_pair_without_a_parent_of_the_child_is_refused(self):
        with m.session() as db:
            scenario(db)
            m.create_marriage(db, CHAT, 20, 21, False)
            self.assertIn("уже есть родители", m.adopt_error(db, CHAT, 20, 21, 4))

    def test_current_parents_cannot_adopt_again(self):
        with m.session() as db:
            scenario(db)
            m.create_adoption(db, CHAT, 1, 3, 4)
            self.assertIsNotNone(m.adopt_error(db, CHAT, 1, 3, 4))

    def test_step_parents_limit(self):
        with m.session() as db:
            scenario(db)
            m.create_adoption(db, CHAT, 1, 3, 4)               # приёмный №1
            m.end_marriage(db, CHAT, 1)
            m.create_marriage(db, CHAT, 1, 5, False)
            self.assertIsNone(m.adopt_error(db, CHAT, 1, 5, 4))
            m.create_adoption(db, CHAT, 1, 5, 4)               # приёмный №2
            m.end_marriage(db, CHAT, 1)
            m.create_marriage(db, CHAT, 1, 6, False)
            self.assertIn("максимум", m.adopt_error(db, CHAT, 1, 6, 4))

    def test_stale_kind_is_cleared_and_ignored(self):
        with m.session() as db:
            scenario(db)
            db.execute("INSERT INTO parent_kinds VALUES (?, 4, 9, 'step')", (CHAT,))
            self.assertEqual(m.load_parent_kinds(db, CHAT), {})   # родителя 9 нет в parents


class Exes(Base):
    def test_exes_and_years(self):
        with m.session() as db:
            scenario(db)
            exes = m.load_exes(db, CHAT)
            self.assertEqual([(a, b) for a, b, *_ in exes], [(1, 2)])
            _a, _b, married, divorced = exes[0]
            self.assertEqual(m.year_span(married, divorced), str(m.year_of(married)))
            # женились снова — это уже не «бывшие»
            m.create_marriage(db, CHAT, 2, 4, False)
            m.end_marriage(db, CHAT, 4)
            self.assertEqual({(a, b) for a, b, *_ in m.load_exes(db, CHAT)}, {(1, 2), (2, 4)})

    def test_year_span_range(self):
        import time
        first = time.mktime((2024, 5, 1, 12, 0, 0, 0, 0, -1))
        last = time.mktime((2025, 6, 1, 12, 0, 0, 0, 0, -1))
        self.assertEqual(m.year_span(first, last), "2024–2025")


class Labels(Base):
    def test_labels_for_every_focus(self):
        with m.session() as db:
            scenario(db)
            m.create_adoption(db, CHAT, 1, 3, 4)
            set_genders(db, u1="m", u2="f", u3="f", u4="f")
            g1 = m.collect_family(db, CHAT, 1)
            g4 = m.collect_family(db, CHAT, 4)
            g3 = m.collect_family(db, CHAT, 3)
        self.assertEqual(g1["labels"], {2: "бывшая жена", 3: "жена", 4: "дочь"})
        self.assertEqual(g4["labels"], {1: "отец", 2: "мать", 3: "мачеха"})
        self.assertEqual(g3["labels"], {1: "муж", 4: "падчерица", 2: "мать ребёнка"})

    def test_marks_in_graph(self):
        with m.session() as db:
            scenario(db)
            m.create_adoption(db, CHAT, 1, 3, 4)
            g = m.collect_family(db, CHAT, 1)
        self.assertEqual(g["kinds"], {(4, 3): "step"})
        self.assertEqual([(a, b) for a, b, _span in g["exes"]], [(1, 2)])
        self.assertEqual(g["marriages"], [(1, 3, False)])
        self.assertEqual(set(g["marriage_notes"]), {(1, 3)})
        self.assertEqual(g["level"][2], g["level"][1])       # бывший в одном ряду со мной

    def test_neutral_forms_without_gender(self):
        with m.session() as db:
            scenario(db)
            m.create_adoption(db, CHAT, 1, 3, 4)
            g = m.collect_family(db, CHAT, 1)
        self.assertEqual(g["labels"], {2: "бывший(ая) супруг(а)", 3: "супруг(а)", 4: "ребёнок"})

    def test_role_labels_distant_relatives(self):
        parents = {3: {1, 2}, 4: {1, 2}, 5: {1, 9}, 1: {10, 11}, 6: {3}, 7: {6}, 8: {1}}
        gender = {10: "m", 11: "f", 4: "f", 5: "m", 6: "f", 7: "m"}.get
        shown = {1, 2, 3, 4, 5, 6, 7, 10, 11}
        labels = m.role_labels(3, parents, {}, None, set(), gender, shown)
        self.assertEqual(labels[1], "родитель")
        self.assertEqual(labels[10], "дедушка")
        self.assertEqual(labels[11], "бабушка")
        self.assertEqual(labels[4], "сестра")
        self.assertEqual(labels[5], "сводный брат")
        self.assertEqual(labels[6], "дочь")
        self.assertEqual(labels[7], "внук")
        self.assertNotIn(3, labels)


    def test_gender_only_from_explicit_choice(self):
        with m.session() as db:
            scenario(db)
            self.assertIsNone(m.gender_of(db, CHAT, 3))        # по имени не угадывается
            m.set_pref(db, 3, "gender", "m")
            self.assertEqual(m.gender_of(db, CHAT, 3), "m")
            m.set_pref(db, 3, "gender", "n")
            self.assertIsNone(m.gender_of(db, CHAT, 3))

    def test_gender_reset_runs_once(self):
        with m.session() as db:
            scenario(db)
            m.set_pref(db, 3, "gender", "f")
            m.set_pref(db, 4, "gender", "m")
            db.execute("DROP TABLE IF EXISTS app_flags")
            self.assertEqual(m.reset_all_genders_once(db), 2)
            self.assertIsNone(m.gender_of(db, CHAT, 3))
            self.assertIsNone(m.gender_of(db, CHAT, 4))
            m.set_pref(db, 3, "gender", "f")                   # после сброса выбор людей сохраняется
            self.assertEqual(m.reset_all_genders_once(db), 0)
            self.assertEqual(m.gender_of(db, CHAT, 3), "f")


class Rendering(Base):
    def setUp(self):
        super().setUp()
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow не установлен")
        from fun_commands import family_image as fi
        if not fi.find_font_path():
            self.skipTest("нет шрифта с кириллицей")
        self.fi = fi

    def png(self, graph, theme):
        from PIL import Image
        import io
        graph = dict(graph, theme=theme)
        data = self.fi.build_png(graph)
        self.assertTrue(data.startswith(b"\x89PNG"))
        return Image.open(io.BytesIO(data)).convert("RGB")

    def test_both_themes_for_member_and_chat(self):
        with m.session() as db:
            scenario(db)
            m.create_adoption(db, CHAT, 1, 3, 4)
            member = m.collect_family(db, CHAT, 1)
            chat = m.collect_chat_family(db, CHAT)
        for graph in (member, chat):
            light, dark = self.png(graph, "light"), self.png(graph, "dark")
            self.assertEqual(light.getpixel((0, 0)), self.fi.THEMES["light"]["bg"])
            self.assertEqual(dark.getpixel((0, 0)), self.fi.THEMES["dark"]["bg"])
        self.assertEqual(chat["exes"][0][:2], (1, 2))
        self.assertEqual(chat["kinds"], {(4, 3): "step"})

    def test_unknown_theme_falls_back_to_light(self):
        with m.session() as db:
            scenario(db)
            graph = m.collect_family(db, CHAT, 1)
        img = self.png(graph, "что-то")
        self.assertEqual(img.getpixel((0, 0)), self.fi.THEMES["light"]["bg"])

    def test_chain_ex_me_spouse(self):
        with m.session() as db:
            scenario(db)
            graph = m.collect_family(db, CHAT, 1)
        ids = list(graph["people"])
        box_w = {p: 150 for p in ids}
        res = self.fi.layout_block(graph, ids, box_w, 58, {})
        unit = max(res["units"], key=len)
        self.assertEqual(len(unit), 3)
        self.assertEqual(unit[1], 1)                 # я посередине: бывший и нынешний по бокам
        self.assertEqual({unit[0], unit[2]}, {2, 3})

    def test_old_style_graph_still_renders(self):
        graph = {
            "focus": 3, "title": "t", "people": {1: "А", 2: "Б", 3: "В"},
            "level": {1: -1, 2: -1, 3: 0}, "parents": {3: [1, 2]},
            "marriages": [(1, 2, False)],
        }
        self.assertEqual(self.png(graph, "light").size[0] > 100, True)

    def test_dashed_only_for_step_paths(self):
        graph = {
            "focus": 3, "title": "t", "people": {1: "А", 2: "Б", 3: "В", 4: "Г"},
            "level": {1: -1, 2: -1, 3: 0, 4: 0}, "parents": {3: [1, 2], 4: [1, 2]},
            "kinds": {(4, 2): "step"}, "marriages": [(1, 2, False)],
        }
        ids = list(graph["people"])
        res = self.fi.layout_block(graph, ids, {p: 150 for p in ids}, 58, {})
        self.assertEqual(sorted(d for _c, _p, d in res["paths"]), [False, True])

    def test_random_trees_do_not_crash(self):
        for seed in range(6):
            rnd = random.Random(seed)
            n = 26
            level = {i: rnd.randint(0, 3) for i in range(1, n + 1)}
            people = {i: f"Участник {i}" for i in level}
            parents, kinds = {}, {}
            for child, lv in level.items():
                above = [p for p, l in level.items() if l < lv]
                if above and rnd.random() < 0.8:
                    chosen = rnd.sample(above, min(len(above), rnd.randint(1, 3)))
                    parents[child] = chosen
                    for p in chosen[2:]:
                        kinds[(child, p)] = "step"
            by_level = {}
            for p, l in level.items():
                by_level.setdefault(l, []).append(p)
            marriages, exes = [], []
            for l, group in by_level.items():
                rnd.shuffle(group)
                for a, b in zip(group[::4], group[1::4]):
                    marriages.append((min(a, b), max(a, b), False))
                for a, b in zip(group[2::4], group[3::4]):
                    exes.append((min(a, b), max(a, b), "2024–2025"))
                if len(group) > 4:
                    a, b = group[0], group[3]
                    exes.append((min(a, b), max(a, b), "2023"))
            graph = {
                "focus": 1, "title": "Случайное", "people": people, "level": level,
                "parents": parents, "kinds": kinds, "marriages": marriages, "exes": exes,
                "labels": {i: "двоюродная сестра по отчиму" for i in range(2, 6)},
            }
            for theme in ("light", "dark"):
                self.assertGreater(len(self.png(graph, theme).tobytes()), 0)

    def test_helpers(self):
        pts = [(0, 0), (0, 50), (50, 50)]
        rounded = self.fi.round_corners(pts, radius=10)
        self.assertEqual(rounded[0], pts[0])
        self.assertEqual(rounded[-1], pts[-1])
        self.assertGreater(len(rounded), 3)
        self.assertEqual(self.fi.normalize_theme("Тёмная"), "dark")
        self.assertEqual(self.fi.normalize_theme(" light "), "light")
        self.assertIsNone(self.fi.normalize_theme("розовая"))


class Commands(Base):
    def setUp(self):
        super().setUp()
        self.users = {i: make_user(i, f"U{i}") for i in range(1, 6)}
        self.bot = FakeClient(self.users)
        m.register_marriage(self.bot)
        self.addCleanup(mock.patch.stopall)

    def run_cmd(self, name, uid, arg=None):
        async def go():
            ev = FakeEvent(self.bot, self.users[uid], None, arg=arg)
            await self.bot.handlers[name](ev)
        asyncio.run(go())
        return self.bot.sent[-1] if self.bot.sent else ""

    def test_gender_command(self):
        self.assertIn("мужской", self.run_cmd("set_gender", 1, "м"))
        with m.session() as db:
            self.assertEqual(m.get_prefs(db, 1)[0], "m")
        self.assertIn("женский", self.run_cmd("set_gender", 1, "Ж"))
        self.assertIn("нейтральными", self.run_cmd("set_gender", 1, "нет"))
        with m.session() as db:
            self.assertEqual(m.get_prefs(db, 1)[0], "n")
        self.run_cmd("set_gender", 1, "сброс")
        with m.session() as db:
            self.assertIsNone(m.get_prefs(db, 1)[0])
        self.assertIn("❓", self.run_cmd("set_gender", 1, "вертолёт"))
        self.assertIn("не задан", self.run_cmd("set_gender", 2))

    def test_theme_word_still_works_for_png(self):
        """Команды /темадрева больше нет; разовое слово («тёмная») для PNG и тема по умолчанию остаются."""
        with m.session() as db:
            self.assertEqual(m.tree_theme(db, 1), "light")
            self.assertEqual(m.tree_theme(db, 1, "тёмная"), "dark")
        with self.assertRaises(KeyError):
            self.run_cmd("set_tree_theme", 1)


class TextTree(Base):
    def test_text_mentions_exes(self):
        with m.session() as db:
            scenario(db)
            member = m.render_tree(db, CHAT, 1)
            chat = m.render_chat_tree(m.collect_chat_family(db, CHAT))
        self.assertIn("💔 Бывшие: Антвор", member)
        self.assertIn("Антвор 💔 Я", chat)


class Unadopt(Base):
    def setUp(self):
        super().setUp()
        with m.session() as db:
            for uid, name in ((1, "Мама"), (2, "Папа"), (5, "Брат"), (6, "Сестра"), (7, "Внук")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 5)
            m.create_adoption(db, CHAT, 1, 2, 6)
            m.create_marriage(db, CHAT, 5, 6, True)          # брат и сестра: кровосмешение
            m.create_adoption(db, CHAT, 5, 6, 7)

    def test_parents_removed_marriage_stays_and_incest_flag_rewritten(self):
        with m.session() as db:
            self.assertEqual(m.remove_parents(db, CHAT, 6), [1, 2])
            self.assertEqual(m.refresh_incest_flags(db, CHAT), [(5, 6)])
            self.assertEqual(m.spouse_of(db, CHAT, 5), (6, False))      # брак остался, уже не инцест
            self.assertNotIn(6, m.load_parents(db, CHAT))
            self.assertEqual(m.load_parents(db, CHAT)[5], {1, 2})       # у брата родители на месте
            self.assertEqual(m.load_parents(db, CHAT)[7], {5, 6})       # свои дети остаются

    def test_incest_stays_when_relation_remains(self):
        with m.session() as db:
            m.end_marriage(db, CHAT, 5)
            m.end_marriage(db, CHAT, 1)
            m.create_marriage(db, CHAT, 1, 5, True)                    # мать и сын
            m.remove_parents(db, CHAT, 6)
            self.assertEqual(m.refresh_incest_flags(db, CHAT), [])
            self.assertEqual(m.spouse_of(db, CHAT, 1), (5, True))

    def test_step_kinds_are_removed_too(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 5, 9, False)
            m.create_adoption(db, CHAT, 5, 9, 6)                       # приёмный у 6: 9 (если пара подходит)
            m.remove_parents(db, CHAT, 6)
            self.assertEqual(m.load_parent_kinds(db, CHAT), {})

    def test_command_is_owner_only(self):
        source = (_stubs.ROOT / "main.py").read_text(encoding="utf-8")
        owner_line = next(x for x in source.splitlines() if x.startswith("OWNER_ONLY_COMMANDS"))
        self.assertIn('"/разусыновить"', owner_line)


class UnadoptCommand(Base):
    def setUp(self):
        super().setUp()
        self.users = {i: make_user(i, f"U{i}") for i in (1, 2, 5, 6)}
        self.bot = FakeClient(self.users)
        m.register_marriage(self.bot)
        with m.session() as db:
            for uid in self.users:
                m.remember(db, CHAT, uid, f"U{uid}")
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 5)
            m.create_adoption(db, CHAT, 1, 2, 6)
            m.create_marriage(db, CHAT, 5, 6, True)

    def run_cmd(self, out, target=6):
        ev = FakeEvent(self.bot, self.users[1], self.users[target], out=out)
        asyncio.run(self.bot.handlers["force_unadopt"](ev))

    def test_only_creator_can_use_it(self):
        self.run_cmd(out=False)
        self.assertEqual(self.bot.sent, [])
        with m.session() as db:
            self.assertEqual(m.load_parents(db, CHAT)[6], {1, 2})

    def test_creator_unadopts_and_incest_is_rewritten(self):
        self.run_cmd(out=True)
        self.assertEqual(len(self.bot.sent), 1)
        self.assertIn("разусыновл", self.bot.sent[0])
        self.assertIn("больше не считается кровосмесительным", self.bot.sent[0])
        with m.session() as db:
            self.assertNotIn(6, m.load_parents(db, CHAT))
            self.assertEqual(m.spouse_of(db, CHAT, 5), (6, False))

    def test_no_parents_nothing_to_do(self):
        self.run_cmd(out=True, target=1)
        self.assertIn("нет родителей", self.bot.sent[0])


if __name__ == "__main__":
    unittest.main()
