import tempfile
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401

from fun_commands import marriage as m

CHAT = 1


class MarriageTests(unittest.TestCase):
    def setUp(self):
        self._old = m.DB
        self._tmp = tempfile.TemporaryDirectory()
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()
        m._PENDING.clear()

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def family(self, db):
        # 1+2 усыновили 3 и 4; 5+6 женаты и усыновили 7
        for a, b in ((1, 2), (5, 6)):
            m.create_marriage(db, CHAT, a, b, False)
        for p1, p2, c in ((1, 2, 3), (1, 2, 4), (5, 6, 7)):
            m.create_adoption(db, CHAT, p1, p2, c)

    def test_relations(self):
        with m.session() as db:
            self.family(db)
            par = m.load_parents(db, CHAT)
        self.assertEqual(m.relation(par, 1, 3).tier, 3)      # родитель и ребёнок
        self.assertEqual(m.relation(par, 3, 4).label, "брат и сестра")
        self.assertIsNone(m.relation(par, 3, 7))
        self.assertIsNone(m.relation(par, 1, 5))

    def test_grandparent_and_uncle(self):
        with m.session() as db:
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)
            m.create_adoption(db, CHAT, 1, 2, 4)
            m.create_marriage(db, CHAT, 3, 9, False)
            m.create_adoption(db, CHAT, 3, 9, 10)
            par = m.load_parents(db, CHAT)
        self.assertEqual(m.relation(par, 1, 10).tier, 2)     # дед и внук
        self.assertEqual(m.relation(par, 4, 10).tier, 2)     # дядя и племянник

    def test_cousins_are_far(self):
        with m.session() as db:
            m.create_adoption(db, CHAT, 1, 2, 3)
            m.create_adoption(db, CHAT, 1, 2, 4)
            m.create_adoption(db, CHAT, 3, 8, 10)
            m.create_adoption(db, CHAT, 4, 9, 11)
            par = m.load_parents(db, CHAT)
        self.assertEqual(m.relation(par, 10, 11).tier, 1)

    def test_lower_reputation_means_higher_chance(self):
        for tier in (1, 2, 3):
            low = m.incest_chance(tier, -20)
            mid = m.incest_chance(tier, 0)
            high = m.incest_chance(tier, 20)
            self.assertGreater(low, mid)
            self.assertGreater(mid, high)
            self.assertGreaterEqual(high, m.CHANCE_MIN)
            self.assertLessEqual(low, m.CHANCE_MAX)

    def test_closer_relation_is_harder(self):
        self.assertLess(m.incest_chance(3, 0), m.incest_chance(1, 0))

    def test_adopt_rules(self):
        with m.session() as db:
            self.family(db)
            m.create_marriage(db, CHAT, 20, 21, False)
            self.assertIsNone(m.adopt_error(db, CHAT, 20, 21, 30))
            self.assertIsNotNone(m.adopt_error(db, CHAT, 20, 21, 20))   # себя
            self.assertIsNotNone(m.adopt_error(db, CHAT, 20, 21, 3))    # уже есть родители
            self.assertIsNotNone(m.adopt_error(db, CHAT, 20, 21, 5))    # женат
            # нельзя усыновить собственного предка
            self.assertIsNotNone(m.adopt_error(db, CHAT, 3, 99, 1))

    def test_divorce_orphans_children(self):
        with m.session() as db:
            self.family(db)
            orphans = []
            self.assertEqual(m.end_marriage(db, CHAT, 1, orphans), 2)
            self.assertEqual(sorted(orphans), [3, 4])
            self.assertIsNone(m.spouse_of(db, CHAT, 2))
            self.assertIsNone(m.end_marriage(db, CHAT, 1))
            par = m.load_parents(db, CHAT)
            self.assertNotIn(3, par)
            self.assertNotIn(4, par)
            self.assertEqual(par[7], {5, 6})          # чужая семья не тронута
            m.create_marriage(db, CHAT, 20, 21, False)
            self.assertIsNone(m.adopt_error(db, CHAT, 20, 21, 3))   # сироту можно усыновить снова

    def test_purge_stale_parents(self):
        with m.session() as db:
            self.family(db)
            m.create_adoption(db, CHAT, 1, 9, 30)     # старая связь: 1 и 9 не женаты
            self.assertEqual(m.purge_stale_parents(db), 1)
            self.assertEqual(m.purge_stale_parents(db), 0)
            par = m.load_parents(db, CHAT)
        self.assertNotIn(30, par)
        self.assertEqual(par[3], {1, 2})

    def test_orphan_registry_and_bonus(self):
        with m.session() as db:
            self.family(db)
            m.end_marriage(db, CHAT, 1)
            self.assertEqual([r["user_id"] for r in m.list_orphans(db, CHAT)], [3, 4])
            self.assertIn("СИРОТЫ ЧАТА (2)", m.render_orphans(db, CHAT))
            m.create_marriage(db, CHAT, 1, 9, False)
            self.assertFalse(m.create_adoption(db, CHAT, 1, 9, 3))   # бывшие родители: без бонуса
            m.create_marriage(db, CHAT, 20, 21, False)
            self.assertTrue(m.create_adoption(db, CHAT, 20, 21, 4))  # чужие: бонус
            self.assertEqual(m.list_orphans(db, CHAT), [])
            self.assertIn("Сирот нет", m.render_orphans(db, CHAT))
            m.end_marriage(db, CHAT, 20)
            m.create_marriage(db, CHAT, 30, 31, False)
            self.assertFalse(m.create_adoption(db, CHAT, 30, 31, 4))  # неделя ещё не прошла
            self.assertFalse(m.create_adoption(db, CHAT, 30, 31, 50)) # не сирота: без бонуса

    def test_large_family_chance(self):
        self.assertEqual(m.large_family_chance(0), m.LARGE_BASE)
        self.assertGreater(m.large_family_chance(10), m.large_family_chance(5))
        self.assertGreater(m.large_family_chance(5), m.LARGE_BASE)
        self.assertLess(m.large_family_chance(-5), m.LARGE_BASE)
        self.assertLess(m.large_family_chance(-20), m.large_family_chance(-5))
        self.assertGreaterEqual(m.large_family_chance(-999), m.CHANCE_MIN)
        self.assertLessEqual(m.large_family_chance(999), m.CHANCE_MAX)

    def test_couple_children(self):
        with m.session() as db:
            self.family(db)
            self.assertEqual(m.couple_children(db, CHAT, 1, 2), {3, 4})
            self.assertEqual(m.couple_children(db, CHAT, 1, 6), set())

    def test_tree_renders(self):
        with m.session() as db:
            self.family(db)
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вера"), (4, "Глеб")):
                m.remember(db, CHAT, uid, name)
            text = m.render_tree(db, CHAT, 3)
            kids = m.render_tree(db, CHAT, 1)
        self.assertIn("Анна", text)
        self.assertIn("Глеб", text)          # брат
        self.assertIn("Супруг", kids)
        self.assertIn("Вера", kids)

    def test_tree_empty(self):
        with m.session() as db:
            m.remember(db, CHAT, 50, "Один")
            self.assertIn("Пока пусто", m.render_tree(db, CHAT, 50))


if __name__ == "__main__":
    unittest.main()


class ListAndProfile(unittest.TestCase):
    def setUp(self):
        self._old = m.DB
        self._tmp = tempfile.TemporaryDirectory()
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def test_duration_format(self):
        self.assertEqual(m.format_duration(600), "менее часа")
        self.assertEqual(m.format_duration(5 * 3600), "5 ч")
        self.assertEqual(m.format_duration(86400 * 3 + 5 * 3600), "3 дн. 5 ч (всего 77 ч)")
        self.assertEqual(m.format_duration(86400 * 2), "2 дн. (всего 48 ч)")
        self.assertEqual(m.format_duration(-5), "менее часа")

    def test_list_and_profile(self):
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вера"), (4, "Глеб"), (5, "Дима")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_marriage(db, CHAT, 3, 4, False)
            db.execute("UPDATE marriages SET since=? WHERE user_a=1", (1000,))
            db.execute("UPDATE marriages SET since=? WHERE user_a=3", (1000 + 86400,))
            m.create_adoption(db, CHAT, 1, 2, 5)
            now = 1000 + 86400 * 2 + 3600
            lst = m.render_marriage_list(db, CHAT, now=now)
            prof = m.render_marriage_profile(db, CHAT, 2, now=now)
            single = m.render_marriage_profile(db, CHAT, 5, now=now)
        self.assertIn("(2)", lst)
        self.assertLess(lst.index("Анна"), lst.index("Вера"))   # давние первыми
        self.assertIn("2 дн. 1 ч", lst)
        self.assertIn("Борис + Анна", prof)
        self.assertIn("№1 из 2", prof)
        self.assertIn("Дима", prof)
        self.assertIn("не состоит в браке", single)

    def test_empty_list(self):
        with m.session() as db:
            self.assertIn("Пока ни одного", m.render_marriage_list(db, CHAT))


class FamilyImage(unittest.TestCase):
    def setUp(self):
        self._old = m.DB
        self._tmp = tempfile.TemporaryDirectory()
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def graph(self):
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вера"), (4, "🇯🇵Глеб")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)
            m.create_adoption(db, CHAT, 1, 2, 4)
            return m.collect_family(db, CHAT, 3)

    def test_collect_family(self):
        g = self.graph()
        self.assertEqual(g["level"][1], -1)
        self.assertEqual(g["level"][4], 0)       # брат на том же уровне
        self.assertEqual(g["marriages"], [(1, 2, False)])
        self.assertEqual(set(g["parents"][3]), {1, 2})

    def test_alone_has_no_graph(self):
        with m.session() as db:
            m.remember(db, CHAT, 9, "Один")
            self.assertIsNone(m.collect_family(db, CHAT, 9))

    def test_png_is_drawn(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow не установлен")
        from fun_commands import family_image as fi
        if not fi.find_font_path():
            self.skipTest("нет шрифта с кириллицей")
        data = fi.build_png(self.graph())
        self.assertTrue(data.startswith(b"\x89PNG"))

    def test_clean_name_strips_emoji(self):
        from fun_commands import family_image as fi
        self.assertEqual(fi.clean_name("🇯🇵Глеб"), "Глеб")
        self.assertEqual(fi.clean_name("🙂"), "Участник")
