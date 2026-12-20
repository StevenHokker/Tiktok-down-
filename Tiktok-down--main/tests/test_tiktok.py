import unittest
import urllib.error

from tests import _stubs  # noqa: F401

from work_commands.tiktok.downloader import _validate_tiktok_url
from work_commands.tiktok.handler import (
    TIKTOK_REGEX, TikTokRedirectGuard, resolve_url, safe_error,
)


class ValidateUrl(unittest.TestCase):
    def test_accepts_tiktok_https(self):
        for url in (
            "https://www.tiktok.com/@user/video/123",
            "https://vm.tiktok.com/ZMabc/",
            "https://tiktok.com/@u/photo/1",
        ):
            self.assertEqual(_validate_tiktok_url(url), url)

    def test_rejects_other_hosts_and_schemes(self):
        for url in (
            "http://www.tiktok.com/@u/video/1",          # не https
            "https://evil.com/tiktok.com",               # чужой домен
            "https://tiktok.com.evil.com/x",             # подмена поддомена
            "https://eviltiktok.com/x",                  # суффикс без точки
            "https://user:pw@www.tiktok.com/x",          # логин в ссылке
            "file:///etc/passwd",
            "ftp://tiktok.com/x",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    _validate_tiktok_url(url)


class Regex(unittest.TestCase):
    def test_finds_links_in_text(self):
        text = "смотри https://vm.tiktok.com/ZM1/ и http://www.tiktok.com/@a/video/2 круто"
        self.assertEqual(
            TIKTOK_REGEX.findall(text),
            ["https://vm.tiktok.com/ZM1/", "http://www.tiktok.com/@a/video/2"],
        )

    def test_ignores_other_sites(self):
        self.assertEqual(TIKTOK_REGEX.findall("https://youtube.com/watch?v=1"), [])
        self.assertEqual(TIKTOK_REGEX.findall("https://nottiktok.com/x"), [])


class SafeError(unittest.TestCase):
    def test_strips_links(self):
        out = safe_error(Exception("fail https://www.tiktok.com/@u/video/1 boom"))
        self.assertNotIn("tiktok.com", out)
        self.assertIn("[ссылка]", out)

    def test_limits_length_and_handles_empty(self):
        self.assertLessEqual(len(safe_error(Exception("x" * 2000))), 500)
        self.assertEqual(safe_error(Exception()), "Exception")


class Redirects(unittest.TestCase):
    def _redirect(self, url):
        return TikTokRedirectGuard().redirect_request(
            None, None, 302, "Found", {}, url
        )

    def test_blocks_foreign_and_insecure_redirects(self):
        for url in ("https://evil.com/", "http://www.tiktok.com/x",
                    "https://tiktok.com.evil.com/"):
            with self.subTest(url=url):
                with self.assertRaises(urllib.error.HTTPError):
                    self._redirect(url)

    def test_resolve_url_leaves_foreign_links_alone(self):
        # Не TikTok: сеть не трогаем, ссылка возвращается как есть.
        self.assertEqual(resolve_url("https://example.com/a"), "https://example.com/a")


if __name__ == "__main__":
    unittest.main()
