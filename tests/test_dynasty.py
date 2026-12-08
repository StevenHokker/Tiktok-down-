import json
import re
import unittest

from tests import _stubs  # noqa: F401

from fun_commands import marriage as m
from fun_commands.family_image import build_html
from tests.test_shelter import Base

CHAT = 1
NAMES = {1: "Дед", 2: "Баба", 3: "Анна", 4: "Борис", 5: "Саша", 6: "Костя", 7: "Дима",
         8: "Тёща", 9: "Тесть", 10: "Чужая", 11: "Бывшая"}


def scenario(db):
    """Дед+Баба -> Анна и Борис. Анна+Саша (у Саши свои родители Тёща+Тесть) -> Костя. Борис -> Дима.
    Борис был женат на Бывшей."""
    for uid, name in NAMES.items():
        m.remember(db, CHAT, uid, name)
    m.create_marriage(db, CHAT, 1, 2, False)
    m.create_adoption(db, CHAT, 1, 2, 3)
    m.create_adoption(db, CHAT, 1, 2, 4)
    m.create_marriage(db, CHAT, 8, 9, False)
    m.create_adoption(db, CHAT, 8, 9, 5)
    m.create_marriage(db, CHAT, 3, 5, False)
    m.create_adoption(db, CHAT, 3, 5, 6)
    m.create_marriage(db, CHAT, 4, 11, False)
    m.create_adoption(db, CHAT, 4, 11, 7)
    m.end_marriage(db, CHAT, 4)


class Dynasty(Base):
    def test_ids_are_blood_plus_spouses(self):
        with m.session() as db:
            scenario(db)
            full = m.collect_chat_family(db, CHAT, limit=False)
        args = (full["parents"], full["kinds"], full["marriages"], full["exes"])
        blood, spouses = m.dynasty_ids(*args, 3)              # Анна: свой род, супруги рода отдельно
        self.assertEqual(blood, {1, 2, 3, 4, 6, 7})
        self.assertEqual(spouses, {5, 11})                    # муж Анны и бывшая жена Бориса
        self.assertNotIn(8, blood | spouses)                  # родители мужа в династию не входят
        blood, spouses = m.dynasty_ids(*args, 6)              # Костя: ребёнок обеих линий
        self.assertEqual(blood, {1, 2, 3, 4, 5, 6, 7, 8, 9})
        self.assertEqual(spouses, {11})

    def test_pages_are_shared_and_light(self):
        with m.session() as db:
            scenario(db)
            dyn = m.collect_dynasties(db, CHAT)
        mp, pages = dyn["map"], dyn["pages"]
        self.assertEqual(mp[3], mp[4])                        # брат и сестра: одна страница
        self.assertNotEqual(mp[6], mp[7])
        self.assertNotIn(10, mp)                              # человек без родни и брака страницы не получает
        page = pages[mp[3]]
        self.assertEqual(set(page["people"]), {1, 2, 3, 4, 5, 6, 7, 11})
        self.assertNotIn(8, page["people"])
        self.assertIsNone(page["focus"])
        self.assertEqual(page["dynpage"], mp[3])
        self.assertEqual(page["dyn"], mp)
        self.assertTrue(page["title"].startswith("Династия"))
        lv = page["level"]
        self.assertTrue(lv[1] == lv[2] < lv[3] == lv[5] < lv[6])     # поколения пересчитаны сверху вниз
        self.assertEqual(min(lv.values()), 0)
        kosta = pages[mp[6]]
        self.assertEqual(set(kosta["people"]), set(range(1, 10)) | {11})
        self.assertTrue(kosta["level"][8] == kosta["level"][1])

    def test_html_carries_dyn_map(self):
        with m.session() as db:
            scenario(db)
            dyn = m.collect_dynasties(db, CHAT)
        name = dyn["map"][3]
        html = build_html(dyn["pages"][name], sound_base="https://x.example")
        ft = json.loads(re.search(r"window\.__FT\s*=\s*(\{.*?\});?\s*</script>", html, re.S).group(1))
        self.assertEqual(ft["meta"]["dynpage"], name)
        self.assertEqual(ft["meta"]["dyn"]["3"], name)
        self.assertLess(len(html), 200_000)

    def test_no_family_no_dynasty(self):
        with m.session() as db:
            m.remember(db, CHAT, 1, "Один")
            self.assertIsNone(m.collect_dynasties(db, CHAT))


if __name__ == "__main__":
    unittest.main()
