# -*- coding: utf-8 -*-
"""publishing.site_sync: звук лежит в <сайт>/assets/ и доезжает до git, а страницы остаются лёгкими."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _stubs  # noqa: F401

from fun_commands.family import marriage as m
from publishing import github_pages as tp
from publishing import site_sync as sp

try:
    from tree_site import image as fi
    HAVE = fi.find_font_path() is not None
except ImportError:                       # pragma: no cover
    HAVE = False

CHAT = 7
URL = "https://own.github.io/site"


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


@unittest.skipUnless(HAVE, "нет Pillow или шрифта")
class SiteSyncAssets(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)

        self._old_db = m.DB
        m.DB = root / "marriage.db"
        m.init_db()
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)

        self.remote = root / "remote.git"
        self.site = root / "site"
        git("init", "--bare", "-b", "main", str(self.remote))
        git("init", "-b", "main", str(self.site))
        for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git("config", k, v, cwd=self.site)
        git("remote", "add", "origin", str(self.remote), cwd=self.site)

        self.patches = [mock.patch.object(sp, "SITE_DIR", str(self.site)),
                        mock.patch.object(sp, "SITE_URL", URL)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        m.DB = self._old_db
        self._tmp.cleanup()

    def test_sync_publishes_light_pages_and_assets(self):
        stale = self.site / "assets" / "granny_menu.mp3"
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b"old")

        self.assertTrue(sp.sync_site())

        pages = list((self.site / "c").rglob("*.html"))
        self.assertTrue(pages)
        for page in pages:
            html = page.read_text("utf-8")
            self.assertNotIn("data:audio", html)                                  # звук не вшит в страницу
            self.assertIn(URL + "/assets/hymn_to_zagreus.mp3", html)
            self.assertLess(page.stat().st_size, 200 * 1024)

        for name in tp.ASSET_FILES:
            self.assertEqual((self.site / "assets" / name).read_bytes(), (tp.ASSETS / name).read_bytes())
        self.assertFalse(stale.exists())                                          # старый трек убран

        in_remote = git("ls-tree", "-r", "--name-only", "main", cwd=self.remote).split()
        self.assertIn("assets/hymn_to_zagreus.mp3", in_remote)                    # до origin доехал
        self.assertIn("assets/click.mp3", in_remote)
        self.assertNotIn("assets/granny_menu.mp3", in_remote)

    def test_without_site_url_pages_stay_self_contained(self):
        with mock.patch.object(sp, "SITE_URL", ""):
            self.assertTrue(sp.sync_site())
        page = next((self.site / "c").rglob("index.html")).read_text("utf-8")
        self.assertIn("data:audio", page)
        self.assertFalse((self.site / "assets").exists())


if __name__ == "__main__":
    unittest.main()
