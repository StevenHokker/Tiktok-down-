# -*- coding: utf-8 -*-
"""GitHub Pages: адреса страниц, запись в репозиторий и автообновление при изменении семьи."""
import base64
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import _stubs  # noqa: F401

from fun_commands import marriage as m
from fun_commands import tree_pages as tp

try:
    from fun_commands import family_image as fi
    HAVE = fi.find_font_path() is not None
except ImportError:                       # pragma: no cover
    HAVE = False

CHAT = 7


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self._data, self.text = code, data or {}, str(data)

    def json(self):
        return self._data


class FakeGitHub:
    """Хранит файлы в памяти и отвечает как Contents API."""

    def __init__(self):
        self.files, self.puts, self.fail_next = {}, [], 0

    @staticmethod
    def _blob(data):
        return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()

    def get(self, url, headers=None, params=None, timeout=None):
        path = url.split("/contents/", 1)[1]
        if path in self.files:
            return Resp(200, {"sha": self._blob(self.files[path])})
        return Resp(404)

    def put(self, url, headers=None, json=None, timeout=None):
        path = url.split("/contents/", 1)[1]
        if self.fail_next:
            self.fail_next -= 1
            return Resp(409)
        have = self.files.get(path)
        if have is not None and json.get("sha") != self._blob(have):
            return Resp(422)
        self.files[path] = base64.b64decode(json["content"])
        self.puts.append((path, json))
        return Resp(200 if have is not None else 201)


class Base(unittest.TestCase):
    def setUp(self):
        self.gh = FakeGitHub()
        cfg = {"GITHUB_TOKEN": "tok", "GITHUB_REPO": "own/site", "PAGES_SECRET": "s3cret"}
        self.patches = [mock.patch.object(_stubs.config, k, v, create=True) for k, v in cfg.items()]
        self.patches += [mock.patch("requests.get", self.gh.get), mock.patch("requests.put", self.gh.put)]
        for p in self.patches:
            p.start()
        tp._assets_done = False


    def tearDown(self):
        for p in self.patches:
            p.stop()


class Addresses(Base):
    def test_paths_are_stable_and_unguessable(self):
        a = tp.page_path(CHAT, "chat")
        self.assertEqual(a, tp.page_path(CHAT, "chat"))
        self.assertNotEqual(a, tp.page_path(CHAT + 1, "chat"))
        self.assertTrue(tp.page_path(CHAT, "u5").startswith(a))
        self.assertNotEqual(tp.page_path(CHAT, "u5"), tp.page_path(CHAT, "u6"))
        self.assertNotIn("1001234567890", tp.page_path(-1001234567890, "chat"))     # id чата в адресе не виден
        other = dict(tp.settings(), secret="другой")
        self.assertNotEqual(a, tp.page_path(CHAT, "chat", other))

    def test_base_url(self):
        self.assertEqual(tp.base_url(), "https://own.github.io/site")
        self.assertEqual(tp.base_url(dict(tp.settings(), repo="own/own.github.io")), "https://own.github.io")
        self.assertEqual(tp.base_url(dict(tp.settings(), base="https://tree.example.org/")), "https://tree.example.org")

    def test_disabled_without_settings(self):
        self.assertTrue(tp.enabled())
        self.assertFalse(tp.enabled(dict(tp.settings(), secret="")))
        with mock.patch.object(_stubs.config, "GITHUB_TOKEN", "", create=True):
            with self.assertRaises(tp.PagesError):
                tp.publish(CHAT, "chat")


class PutFile(Base):
    def test_create_update_and_skip_same(self):
        self.assertTrue(tp.put_file("a/index.html", b"one", "m"))
        self.assertNotIn("sha", self.gh.puts[-1][1])
        self.assertFalse(tp.put_file("a/index.html", b"one", "m"))          # то же содержимое: коммита нет
        self.assertEqual(len(self.gh.puts), 1)
        self.assertTrue(tp.put_file("a/index.html", b"two", "m"))
        self.assertIn("sha", self.gh.puts[-1][1])
        self.assertEqual(self.gh.files["a/index.html"], b"two")

    def test_retries_on_conflict(self):
        self.gh.fail_next = 1
        with mock.patch("time.sleep"):
            self.assertTrue(tp.put_file("x", b"1", "m"))

    def test_error_text_has_no_token(self):
        with mock.patch("requests.put", lambda *a, **k: Resp(403)):
            with self.assertRaises(tp.PagesError) as cm:
                tp.put_file("x", b"1", "m")
        self.assertNotIn("tok", str(cm.exception).replace("token", "").replace("GITHUB_TOKEN", ""))


class Fingerprint(unittest.TestCase):
    def test_changes_only_with_data(self):
        a = {"people": {1: "А", 2: "Б"}, "parents": {2: [1]}, "s": {3, 1, 2}}
        b = {"s": {2, 3, 1}, "parents": {2: [1]}, "people": {2: "Б", 1: "А"}}
        self.assertEqual(tp.fingerprint(a), tp.fingerprint(b))
        b["people"][3] = "В"
        self.assertNotEqual(tp.fingerprint(a), tp.fingerprint(b))


@unittest.skipUnless(HAVE, "нет Pillow или шрифта")
class PublishAndAutoUpdate(Base):
    def setUp(self):
        super().setUp()
        self._old = m.DB
        self._tmp = tempfile.TemporaryDirectory()
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вика")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()
        super().tearDown()

    def page(self, key="chat"):
        return self.gh.files[tp.page_path(CHAT, key) + "index.html"].decode("utf-8")

    def test_publish_gives_link_and_hosted_page(self):
        url = tp.publish(CHAT, "chat")
        self.assertTrue(url.startswith("https://own.github.io/site/t/"))
        self.assertIn("?v=", url)
        html = self.page()
        self.assertIn("Анна", html)
        self.assertNotIn("data:audio", html)
        self.assertIn("assets/hymn_to_zagreus.mp3", html)
        self.assertIn("assets/hymn_to_zagreus.mp3", " ".join(self.gh.files))       # звуки залиты отдельно

    def test_refresh_updates_only_when_family_changes(self):
        tp.publish(CHAT, "chat")
        puts = len(self.gh.puts)
        with mock.patch("time.sleep"):
            self.assertEqual(tp.refresh_all(), 0)                     # ничего не менялось
            self.assertEqual(len(self.gh.puts), puts)
            with m.session() as db:                                   # новая ветвь: усыновление
                m.create_adoption(db, CHAT, 1, 2, 3)
            self.assertEqual(tp.refresh_all(), 1)
            self.assertIn("Вика", self.page())
            self.assertEqual(tp.refresh_all(), 0)                     # и снова тишина

    def test_personal_page_is_registered_and_refreshed(self):
        tp.publish(CHAT, "u1", 1)
        self.assertIn("Анна", self.page("u1"))
        with mock.patch("time.sleep"):
            with m.session() as db:
                m.create_adoption(db, CHAT, 1, 2, 3)
            self.assertGreaterEqual(tp.refresh_all(), 1)
        self.assertIn("Вика", self.page("u1"))

    def test_empty_chat_is_not_published(self):
        with self.assertRaises(tp.PagesError):
            tp.publish(CHAT + 100, "chat")


if __name__ == "__main__":
    unittest.main()
