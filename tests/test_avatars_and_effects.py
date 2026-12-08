# -*- coding: utf-8 -*-
"""Аватарки в кружках, кэш фото и живые эффекты страницы древа (ветви, блики)."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _stubs  # noqa: F401

from fun_commands import avatars

try:
    from PIL import Image
    from fun_commands import family_image as fi
    from fun_commands import family_html as fh
    from tests.test_family_image_layout import sample_graph
    HAVE = fi.find_font_path() is not None
except ImportError:                       # pragma: no cover
    HAVE = False


def jpeg(w=300, h=400, color=(200, 100, 50)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG")
    return buf.getvalue()


@unittest.skipUnless(HAVE, "нет Pillow или шрифта")
class AvatarCache(unittest.TestCase):
    def setUp(self):
        self._old = avatars.DB_FILE
        avatars.DB_FILE = Path(tempfile.mkdtemp()) / "av.sqlite3"

    def tearDown(self):
        avatars.DB_FILE = self._old

    def test_process_makes_small_square(self):
        out = avatars.process(jpeg())
        im = Image.open(io.BytesIO(out))
        self.assertEqual(im.size, (avatars.SIZE, avatars.SIZE))
        self.assertLess(len(out), avatars.MAX_BYTES)
        self.assertIsNone(avatars.process(b"not an image"))

    def test_load_and_fingerprint(self):
        self.assertEqual(avatars.load([1, 2]), {})
        fp0 = avatars.fingerprint()
        conn = avatars._connect()
        avatars._save(conn, 1, avatars.process(jpeg()), "ok")
        avatars._save(conn, 2, None, "none")
        conn.commit()
        conn.close()
        got = avatars.load([1, 2, 3])
        self.assertEqual(list(got), [1])
        self.assertTrue(got[1].startswith("data:image/jpeg;base64,"))
        self.assertNotEqual(fp0, avatars.fingerprint())
        self.assertEqual(avatars.data_uri(2), "")

    def test_stale_logic(self):
        conn = avatars._connect()
        avatars._save(conn, 1, avatars.process(jpeg()), "ok")
        avatars._save(conn, 2, None, "none")
        conn.commit()
        self.assertEqual(avatars._stale(conn, [1, 2, 3]), [3])        # свежие не трогаем, нового скачаем
        conn.execute("UPDATE avatars SET checked_at=checked_at-?", (avatars.MISSING_TTL + 5,))
        conn.commit()
        self.assertEqual(avatars._stale(conn, [1, 2]), [2])           # «нет фото» перепроверяем раньше «есть»
        conn.close()

    def test_broken_cache_never_breaks_page(self):
        avatars.DB_FILE = Path(tempfile.mkdtemp()) / "no" / "such" / "dir" / "\0bad"
        with mock.patch.object(avatars.log, "warning"):
            self.assertEqual(avatars.load([1]), {})
        self.assertEqual(avatars.fingerprint(), "")


@unittest.skipUnless(HAVE, "нет Pillow или шрифта")
class PageEffects(unittest.TestCase):
    def setUp(self):
        self._old = avatars.DB_FILE
        avatars.DB_FILE = Path(tempfile.mkdtemp()) / "av.sqlite3"
        self.graph = sample_graph()
        self.ids = list(self.graph["people"])

    def tearDown(self):
        avatars.DB_FILE = self._old

    def put_photo(self, uid):
        conn = avatars._connect()
        avatars._save(conn, int(uid), avatars.process(jpeg()), "ok")
        conn.commit()
        conn.close()

    def test_photo_goes_into_circle(self):
        first = self.ids[0]
        self.put_photo(first)
        page = fi.build_html(self.graph)
        self.assertEqual(page.count('<image class="avi"'), 1)
        self.assertIn('clip-path="url(#ac%s)"' % first, page)
        self.assertIn('<clipPath id="ac%s">' % first, page)
        self.assertIn('class="avr"', page)
        self.assertIn("data:image/jpeg;base64,", page)

    def test_no_photo_keeps_initials(self):
        page = fi.build_html(self.graph)
        self.assertNotIn("<image", page)
        self.assertNotIn('class="avt ph"', page)
        self.assertIn('class="avt"', page)

    def test_every_card_has_sheen_and_gradients(self):
        page = fi.build_html(self.graph)
        self.assertEqual(page.count('class="shn"'), len(self.ids))
        for name in "ABC":
            self.assertIn('id="shn%s"' % name, page)
        self.assertIn("animateTransform", page)

    def test_branch_animation_hooks(self):
        page = fi.build_html(self.graph)
        for needle in ("@keyframes sap", "@keyframes grow", "@keyframes leaf", "function buildFx",
                       "pauseAnimations", 'id="fx"', "prefers-reduced-motion"):
            self.assertIn(needle, page)

    def test_png_export_strips_effects(self):
        page = fi.build_html(self.graph)
        self.assertIn("'.rs,.gone,.fl,.shn'", page)
        self.assertIn("c.classList.remove('live')", page)

    def test_card_html_escapes_and_is_unique(self):
        a = fh.avatar(10, 10, 21, "АБ", "data:image/jpeg;base64,AAAA", 5)
        b = fh.avatar(10, 10, 21, "АБ", "data:image/jpeg;base64,AAAA", 6)
        self.assertIn('id="ac5"', a)
        self.assertIn('id="ac6"', b)
        self.assertNotIn("<image", fh.avatar(10, 10, 21, "АБ"))

    def test_photo_page_stays_light(self):
        for uid in self.ids:
            self.put_photo(uid)
        hosted = fi.build_html(self.graph, sound_base="https://u.github.io/r/")
        self.assertLess(len(hosted), 200 * 1024 + 6 * 1024 * len(self.ids))


if __name__ == "__main__":
    unittest.main()
