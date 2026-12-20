import unittest

from tests import _stubs  # noqa: F401

from work_commands.youtube import (
    ALLOWED_QUALITIES, _validate, friendly_error,
)


class Validate(unittest.TestCase):
    def test_accepts_youtube(self):
        for url in ("https://www.youtube.com/watch?v=abc",
                    "https://youtu.be/abc",
                    "https://m.youtube.com/watch?v=abc"):
            _validate(url, "720")  # не должно падать

    def test_rejects_bad_hosts(self):
        for url in ("http://youtube.com/watch?v=1",
                    "https://evil.com/youtube.com",
                    "https://youtube.com.evil.com/x",
                    "https://notyoutu.be/x",
                    "file:///etc/passwd"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    _validate(url, "720")

    def test_quality_whitelist(self):
        for q in ALLOWED_QUALITIES:
            _validate("https://youtu.be/abc", q)
        for q in ("0", "999", "720; rm -rf /", "", "best"):
            with self.subTest(q=q):
                with self.assertRaises(ValueError):
                    _validate("https://youtu.be/abc", q)


class FriendlyError(unittest.TestCase):
    def test_hides_links(self):
        out = friendly_error(Exception("ERROR https://youtu.be/abc private"))
        self.assertNotIn("youtu.be", out)

    def test_empty_error_has_text(self):
        self.assertTrue(friendly_error(Exception()))


if __name__ == "__main__":
    unittest.main()
