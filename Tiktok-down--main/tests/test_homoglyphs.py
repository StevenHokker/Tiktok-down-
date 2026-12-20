# -*- coding: utf-8 -*-
"""internals.homoglyphs: подмена двух символов на похожие."""
import asyncio
import random
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401

from internals import homoglyphs as hg
from internals import human_behavior as hb
from tests.test_human_behavior import FakeClient


class SwapTests(unittest.TestCase):
    def test_exactly_two_changed(self):
        text = "привет как дела сегодня"
        for seed in range(50):
            out = hg.swap_chars(text, 2, random.Random(seed))
            self.assertEqual(len(out), len(text))
            self.assertEqual(sum(a != b for a, b in zip(text, out)), 2)

    def test_protected_parts_untouched(self):
        text = "ссылка https://tiktok.com/a @user /cmd <b>ok</b> `код` 123"
        for seed in range(100):
            out = hg.swap_chars(text, 2, random.Random(seed))
            for frag in ("https://tiktok.com/a", "@user", "/cmd", "<b>", "</b>", "`код`", "123"):
                self.assertIn(frag, out)

    def test_no_candidates(self):
        self.assertEqual(hg.swap_chars("123 !!!", 2), "123 !!!")

    def test_fewer_candidates_than_count(self):
        out = hg.swap_chars("а1", 2, random.Random(1))
        self.assertEqual(out, "a1")


class SendTests(unittest.TestCase):
    def setUp(self):
        async def fake_sleep(t):
            return None
        p = mock.patch.object(hb.asyncio, "sleep", fake_sleep)
        p.start()
        self.addCleanup(p.stop)
        _stubs.config.HOMOGLYPHS_ENABLED = True
        self.addCleanup(setattr, _stubs.config, "HOMOGLYPHS_ENABLED", False)
        self.c = FakeClient()
        hb.install_human_behavior(self.c)

    def _sent(self):
        return [e for e in self.c.events if e[0] == "msg"][0][2]

    def test_positional_message_is_swapped(self):
        asyncio.run(self.c.send_message(-100, "привет как дела"))
        sent = self._sent()
        self.assertEqual(sum(a != b for a, b in zip("привет как дела", sent)), 2)

    def test_keyword_message_is_swapped(self):
        asyncio.run(self.c.send_message(-100, message="привет как дела"))
        sent = self._sent()
        self.assertEqual(sum(a != b for a, b in zip("привет как дела", sent)), 2)

    def test_self_target_untouched(self):
        asyncio.run(self.c.send_message("me", "привет как дела"))
        self.assertEqual(self._sent(), "привет как дела")

    def test_disabled_in_config(self):
        _stubs.config.HOMOGLYPHS_ENABLED = False
        asyncio.run(self.c.send_message(-100, "привет как дела"))
        self.assertEqual(self._sent(), "привет как дела")


if __name__ == "__main__":
    unittest.main()
