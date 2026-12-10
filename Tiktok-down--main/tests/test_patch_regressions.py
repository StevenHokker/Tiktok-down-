import ast
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401

from work_commands.tiktok.handler import TIKTOK_REGEX

ROOT = Path(__file__).resolve().parents[1]


def _set_from_main(name):
    tree = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return set(ast.literal_eval(node.value))
    raise AssertionError(name)


class TikTokRegexPunctuation(unittest.TestCase):
    def test_trailing_punctuation_is_cut(self):
        cases = {
            "смотри (https://vm.tiktok.com/ZMabc/)": ["https://vm.tiktok.com/ZMabc/"],
            "https://www.tiktok.com/@u/video/123.": ["https://www.tiktok.com/@u/video/123"],
            "https://vt.tiktok.com/abc/, круто": ["https://vt.tiktok.com/abc/"],
            "https://www.tiktok.com/@u/video/1?x=1": ["https://www.tiktok.com/@u/video/1?x=1"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(TIKTOK_REGEX.findall(text), expected)

    def test_other_subdomains(self):
        self.assertEqual(
            TIKTOK_REGEX.findall("https://m.tiktok.com/v/123.html"),
            ["https://m.tiktok.com/v/123.html"],
        )

    def test_foreign_hosts_ignored(self):
        for text in ("https://eviltiktok.com/x", "https://tiktok.com.evil.com/x"):
            with self.subTest(text=text):
                self.assertEqual(TIKTOK_REGEX.findall(text), [])


class CommandLists(unittest.TestCase):
    def test_no_overlap_between_restricted_and_owner_only(self):
        owner_only = _set_from_main("OWNER_ONLY_COMMANDS")
        restricted = _set_from_main("RESTRICTED_COMMANDS")
        self.assertEqual(owner_only & restricted, set())


if __name__ == "__main__":
    unittest.main()
