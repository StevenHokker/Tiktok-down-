# -*- coding: utf-8 -*-
"""internals.human_behavior: паузы, индикаторы, лимит в минуту, файлы."""
import asyncio
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401

from internals import human_behavior as hb


class FakeClient:
    def __init__(self):
        self.events = []
        self._self_id = 1

    async def send_message(self, entity, message=None, **kw):
        self.events.append(("msg", entity, message, kw.get("reply_to")))
        return "m"

    async def send_file(self, entity, file=None, **kw):
        self.events.append(("file", entity, file))
        return "f"

    async def send_read_acknowledge(self, entity, max_id=None):
        self.events.append(("read", entity, max_id))

    def action(self, entity, kind):
        outer = self

        class CM:
            async def __aenter__(self):
                outer.events.append(("action+", kind))

            async def __aexit__(self, *a):
                outer.events.append(("action-", kind))
        return CM()


def run(coro):
    return asyncio.run(coro)


class Pure(unittest.TestCase):
    def test_action_kind(self):
        self.assertEqual(hb.action_kind("a/b/v.MP4"), "video")
        self.assertEqual(hb.action_kind(["x.jpg", "y.jpg"]), "photo")
        self.assertEqual(hb.action_kind("doc.pdf"), "document")
        self.assertEqual(hb.action_kind(None), "document")


class Installed(unittest.TestCase):
    def setUp(self):
        self.sleeps = []

        async def fake_sleep(t):
            self.sleeps.append(t)
        p = mock.patch.object(hb.asyncio, "sleep", fake_sleep)
        p.start()
        self.addCleanup(p.stop)
        self.c = FakeClient()
        hb.install_human_behavior(self.c)

    def test_message_goes_through_typing(self):
        run(self.c.send_message(-100, "привет"))
        kinds = [e[0] for e in self.c.events]
        self.assertEqual(kinds, ["action+", "action-", "msg"])
        self.assertGreater(len(self.sleeps), 0)

    def test_self_chat_has_no_delay(self):
        run(self.c.send_message("me", "лог"))
        self.assertEqual([e[0] for e in self.c.events], ["msg"])
        self.assertEqual(self.sleeps, [])

    def test_file_has_upload_indicator(self):
        run(self.c.send_file(-100, "video.mp4"))
        self.assertEqual(self.c.events, [("action+", "video"), ("file", -100, "video.mp4"), ("action-", "video")])

    def test_file_to_self_untouched(self):
        run(self.c.send_file("me", "x.log"))
        self.assertEqual(self.c.events, [("file", "me", "x.log")])

    def test_default_reply_applies_to_files_and_messages(self):
        tok = hb.DEFAULT_REPLY.set((-100, 55))
        try:
            run(self.c.send_message(-100, "ответ"))
        finally:
            hb.DEFAULT_REPLY.reset(tok)
        self.assertIn(("msg", -100, "ответ", 55), self.c.events)

    def test_rate_limit_per_minute_waits(self):
        clock = [1000.0]
        with mock.patch.object(hb.time, "monotonic", lambda: clock[0]):
            for i in range(hb.MAX_PER_MINUTE):
                run(self.c.send_message(-100, "м%d" % i))
            self.sleeps.clear()
            run(self.c.send_message(-100, "лишнее"))
        self.assertTrue(any(s >= 30 for s in self.sleeps), self.sleeps)

    def test_read_ack_only_when_enabled(self):
        tok = hb.DEFAULT_REPLY.set((-100, 7))
        try:
            with mock.patch.object(hb, "READ_BEFORE_REPLY", False):
                run(self.c.send_message(-100, "а"))
            self.assertFalse(any(e[0] == "read" for e in self.c.events))
            with mock.patch.object(hb, "READ_BEFORE_REPLY", True):
                run(self.c.send_message(-100, "б"))
        finally:
            hb.DEFAULT_REPLY.reset(tok)
        self.assertIn(("read", -100, 7), self.c.events)

    def test_install_twice_is_safe(self):
        first = self.c.send_message
        hb.install_human_behavior(self.c)
        self.assertIs(first, self.c.send_message)


class FixedRng:
    """Подмена random: середина диапазона, медиана, без «долгих» отвлечений."""

    def uniform(self, a, b):
        return (a + b) / 2

    def lognormvariate(self, mu, sigma):
        import math
        return math.exp(mu)

    def random(self):
        return 1.0


class Timing(unittest.TestCase):
    def test_typing_grows_with_text_and_is_bounded(self):
        rng = FixedRng()
        short = hb.typing_duration("да", rng)
        mid = hb.typing_duration("а" * 60, rng)
        huge = hb.typing_duration("а" * 5000, rng)
        self.assertGreaterEqual(short, hb.TYPING_LIMITS[0])
        self.assertGreater(mid, short)
        self.assertLessEqual(huge, hb.TYPING_LIMITS[1] + 1e-9)

    def test_typing_speed_differs_between_messages(self):
        values = {round(hb.typing_duration("а" * 30), 2) for _ in range(30)}
        self.assertGreater(len(values), 5)

    def test_think_delay_bounds(self):
        for _ in range(500):
            d = hb.think_delay()
            self.assertGreaterEqual(d, hb.THINK_LIMITS[0])
            self.assertLessEqual(d, hb.THINK_LIMITS[1] + hb.SLOW_EXTRA[1])

    def test_think_delay_median_is_near_setting(self):
        rng = FixedRng()
        self.assertAlmostEqual(hb.think_delay(rng), hb.THINK_MEDIAN, places=6)

    def test_speed_profile_scales_pauses(self):
        import sys
        cfg = sys.modules["config"]
        rng = FixedRng()
        base = hb.typing_duration("а" * 60, rng)
        try:
            cfg.HUMAN_PROFILE = "осторожный"
            self.assertAlmostEqual(hb.typing_duration("а" * 60, rng), base * 1.6)
            cfg.HUMAN_SPEED = 0.5
            self.assertAlmostEqual(hb.typing_duration("а" * 60, rng), base * 0.5)
            cfg.HUMAN_SPEED = 99          # вне допустимого: берём профиль
            self.assertAlmostEqual(hb.speed_factor(), 1.6)
        finally:
            for name in ("HUMAN_PROFILE", "HUMAN_SPEED"):
                if hasattr(cfg, name):
                    delattr(cfg, name)
        self.assertEqual(hb.speed_factor(), 1.0)


class Pacing(Installed):
    def test_long_text_is_typed_in_two_bursts(self):
        run(self.c.send_message(-100, "а" * (hb.LONG_TEXT + 1)))
        kinds = [e[0] for e in self.c.events]
        self.assertEqual(kinds, ["action+", "action-", "action+", "action-", "msg"])

    def test_short_text_is_typed_once(self):
        run(self.c.send_message(-100, "а" * hb.LONG_TEXT))
        self.assertEqual([e[0] for e in self.c.events], ["action+", "action-", "msg"])

    def test_typing_time_follows_length(self):
        with mock.patch.object(hb, "COLD_START_SEC", 0), mock.patch.object(hb, "think_delay", lambda: 0):
            run(self.c.send_message(-100, "да"))
            short = max(self.sleeps)
            self.sleeps.clear()
            run(self.c.send_message(-101, "а" * 100))
        self.assertGreater(max(self.sleeps), short)

    def test_cold_start_stretches_first_replies(self):
        with mock.patch.object(hb, "COLD_START_SPREAD", 500.0), mock.patch.object(hb, "think_delay", lambda: 0), \
                mock.patch.object(hb.random, "uniform", lambda a, b: b):
            run(self.c.send_message(-100, "да"))
        self.assertTrue(any(s >= 500 for s in self.sleeps), self.sleeps)

    def test_account_wide_limit_applies_across_chats(self):
        clock = [1000.0]
        with mock.patch.object(hb.time, "monotonic", lambda: clock[0]):
            for chat in range(hb.GLOBAL_PER_MINUTE):
                run(self.c.send_message(-1000 - chat, "м"))
            self.sleeps.clear()
            run(self.c.send_message(-5000, "лишнее"))
        self.assertTrue(any(s >= 30 for s in self.sleeps), self.sleeps)

    def test_pause_between_any_two_sends(self):
        clock = [1000.0]
        with mock.patch.object(hb.time, "monotonic", lambda: clock[0]):
            run(self.c.send_message(-100, "а"))
            self.sleeps.clear()
            with mock.patch.object(hb, "GLOBAL_GAP", (7.0, 7.0)):
                run(self.c.send_message(-200, "б"))
        self.assertTrue(any(abs(s - 7.0) < 1e-6 for s in self.sleeps), self.sleeps)

    def test_burst_in_one_chat_adds_pause(self):
        clock = [1000.0]
        with mock.patch.object(hb.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(hb, "BURST_EXTRA", (50.0, 50.0)):
            for _ in range(hb.BURST_FREE):
                run(self.c.send_message(-100, "а"))
            self.sleeps.clear()
            run(self.c.send_message(-100, "б"))
        self.assertTrue(any(s >= 50 for s in self.sleeps), self.sleeps)

    def test_no_burst_pause_for_calm_chat(self):
        clock = [1000.0]
        with mock.patch.object(hb.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(hb, "BURST_EXTRA", (50.0, 50.0)):
            for _ in range(hb.BURST_FREE - 1):
                run(self.c.send_message(-100, "а"))
                clock[0] += 30
            self.sleeps.clear()
            run(self.c.send_message(-100, "б"))
        self.assertFalse(any(s >= 50 for s in self.sleeps), self.sleeps)

    def test_read_ack_comes_after_a_pause(self):
        tok = hb.DEFAULT_REPLY.set((-100, 9))
        try:
            run(self.c.send_message(-100, "а"))
        finally:
            hb.DEFAULT_REPLY.reset(tok)
        self.assertIn(("read", -100, 9), self.c.events)
        self.assertTrue(any(hb.READ_DELAY[0] <= s <= hb.READ_DELAY[1] for s in self.sleeps), self.sleeps)

    def test_file_waits_before_upload(self):
        run(self.c.send_file(-100, "video.mp4"))
        self.assertGreater(sum(self.sleeps), 0.5)


if __name__ == "__main__":
    unittest.main()
