# -*- coding: utf-8 -*-
"""publishing.site_sync.sweep_site: с сайта автоматически уходит старая музыка и старые страницы древ."""
import tempfile
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401
from publishing import site_sync as sp


def put(root, rel, data="x"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.site = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.pages = {"c/abc/index.html", "c/abc/u1.html"}
        self.assets = {"santa_claus.mp3", "tree-1.css"}

    def sweep(self):
        return sp.sweep_site(self.site, self.pages, self.assets)

    def test_keeps_current_files(self):
        for rel in self.pages:
            put(self.site, rel)
        put(self.site, "assets/santa_claus.mp3")
        put(self.site, "assets/tree-1.css")
        put(self.site, "README.md")
        put(self.site, ".nojekyll", "")
        put(self.site, ".git/HEAD", "ref")
        put(self.site, "404.html", "<p>404</p>")
        self.assertEqual(self.sweep(), [])
        self.assertTrue((self.site / "README.md").exists())
        self.assertTrue((self.site / "404.html").exists())
        self.assertTrue((self.site / ".git/HEAD").exists())

    def test_removes_old_music_styles_and_pages(self):
        put(self.site, "c/abc/index.html")
        put(self.site, "assets/old_song.mp3")
        put(self.site, "assets/tree-0.css")
        put(self.site, "assets/santa_claus.mp3")
        put(self.site, "c/oldslug/index.html")
        put(self.site, "c/abc/u99.html")
        put(self.site, "t/x/index.html")
        gone = set(self.sweep())
        self.assertEqual(gone, {"assets/old_song.mp3", "assets/tree-0.css", "c/oldslug/index.html",
                                "c/abc/u99.html", "t/x/index.html"})
        self.assertTrue((self.site / "assets/santa_claus.mp3").exists())
        self.assertTrue((self.site / "c/abc/index.html").exists())
        self.assertFalse((self.site / "c/oldslug").exists())     # пустая папка тоже ушла

    def test_old_tree_in_root_replaced_and_foreign_html_kept(self):
        put(self.site, "index.html", '<html><div id="wrap"></div></html>')
        put(self.site, "old_tree.html", '<script>ls("ftsnd")</script>')
        put(self.site, "about.html", "<h1>моя страница</h1>")
        put(self.site, "music.mp3", "x")
        gone = set(self.sweep())
        self.assertEqual(gone, {"index.html", "old_tree.html", "music.mp3"})
        self.assertEqual((self.site / "index.html").read_bytes(), sp.STUB)
        self.assertTrue((self.site / "about.html").exists())      # чужое не трогаем

    def test_stub_index_and_custom_index_untouched(self):
        put(self.site, "index.html", sp.STUB)
        self.assertEqual(self.sweep(), [])
        put(self.site, "index.html", "<h1>Мой сайт</h1>")
        self.assertEqual(self.sweep(), [])
        self.assertEqual((self.site / "index.html").read_text(encoding="utf-8"), "<h1>Мой сайт</h1>")


if __name__ == "__main__":
    unittest.main()
