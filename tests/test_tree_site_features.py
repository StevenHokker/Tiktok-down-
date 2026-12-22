# -*- coding: utf-8 -*-
"""Сайт древа: события, «это я»/лента/время/миникарта, статика в assets/ (TREE_SITE_V1)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401

from tree_site import page as site_page
from fun_commands.family import marriage as m

try:
    from tree_site import image as fi
    HAVE = fi.find_font_path() is not None
except ImportError:                       # pragma: no cover
    HAVE = False

CHAT = 7


class TreeEvents(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = m.DB
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вера"), (4, "Глеб")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)
            m.create_marriage(db, CHAT, 3, 4, False)

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def test_events_kinds_and_filter(self):
        with m.session() as db:
            all_events = m.tree_events(db, CHAT, {1, 2, 3, 4})
            part = m.tree_events(db, CHAT, {1, 2})
            kinds = [e[1] for e in all_events]
            self.assertEqual(kinds.count("m"), 2)
            self.assertEqual(kinds.count("a"), 1)
            self.assertEqual(sorted(e[0] for e in all_events), [e[0] for e in all_events])
            self.assertEqual([e[1] for e in part], ["m"])             # без Веры нет ни усыновления, ни её брака
            adopt = next(e for e in all_events if e[1] == "a")
            self.assertEqual(adopt[2][0], 3)                          # первым идёт ребёнок
            self.assertCountEqual(adopt[2][1:], [1, 2])

    def test_events_after_erase(self):
        with m.session() as db:
            m.erase_person(db, CHAT, 3) if hasattr(m, "erase_person") else None
            events = m.tree_events(db, CHAT, {1, 2, 3, 4})
            if hasattr(m, "erase_person"):
                self.assertFalse(any(3 in e[2] for e in events))


@unittest.skipUnless(HAVE, "нет Pillow или шрифта")
class SitePages(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = m.DB
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вера")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)
            self.graph = m.collect_chat_family(db, CHAT)

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def test_graph_carries_events_into_page(self):
        self.assertTrue(self.graph["events"])
        page = fi.build_html(self.graph)
        self.assertIn("window.__FT=", page)
        self.assertIn('"events"', page)
        for el in ("meBtn", "feedBtn", "tlBtn", "tlBar", 'id="mm"', 'id="feed"'):
            self.assertIn(el, page)

    def test_site_page_uses_shared_assets(self):
        base = "https://own.github.io/site"
        page = fi.build_html(self.graph, sound_base=base)
        names = site_page.site_assets()
        css = next(n for n in names if n.endswith(".css"))
        js = next(n for n in names if n.endswith(".js"))
        self.assertIn('href="%s/assets/%s"' % (base, css), page)
        self.assertIn('src="%s/assets/%s"' % (base, js), page)
        self.assertNotIn("function roles(", page)                    # скрипт вынесен из страницы
        self.assertIn("function roles(", names[js])
        self.assertIn("treeApi", names[js])                          # и управление схемой тоже
        self.assertLess(len(page), 60 * 1024)
        self.assertEqual(set(names), set(site_page.site_assets()))          # имена стабильны

    def test_inline_page_stays_self_contained(self):
        page = fi.build_html(self.graph)
        self.assertIn("function roles(", page)
        self.assertNotRegex(page, r'(?:src|href)="https?://')

    def test_asset_name_changes_with_content(self):
        a = site_page.site_assets("var a=1;")
        b = site_page.site_assets("var a=2;")
        self.assertNotEqual(sorted(a), sorted(b))

    @unittest.skipUnless(shutil.which("node"), "нет node")
    def test_bundled_js_is_valid(self):
        js = next(v for k, v in site_page.site_assets().items() if k.endswith(".js"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tree.js"
            path.write_text(js, encoding="utf-8")
            res = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr[:400])


if __name__ == "__main__":
    unittest.main()
