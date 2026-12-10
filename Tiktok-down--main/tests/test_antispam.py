import unittest

from internals import antispam as a


class AntispamTests(unittest.TestCase):
    def setUp(self):
        a.reset()

    def test_normal_use_is_ok(self):
        for i in range(a.MAX_COMMANDS):
            self.assertEqual(a.check(1, 5, i, now=i * 0.1), a.OK)

    def test_spam_warns_once_then_blocks(self):
        for i in range(a.MAX_COMMANDS):
            a.check(1, 5, i, now=i * 0.1)
        self.assertEqual(a.check(1, 5, 100, now=1.0), a.WARN)
        self.assertEqual(a.check(1, 5, 101, now=2.0), a.BLOCKED)
        self.assertEqual(a.block_seconds(1, 5, now=1.0), a.BLOCK_STEPS[0])

    def test_same_message_counted_once(self):
        for i in range(a.MAX_COMMANDS):
            a.check(1, 5, i, now=i * 0.1)
        self.assertEqual(a.check(1, 5, 100, now=1.0), a.WARN)
        self.assertEqual(a.check(1, 5, 100, now=1.0), a.BLOCKED)

    def test_block_expires(self):
        for i in range(a.MAX_COMMANDS + 1):
            a.check(1, 5, i, now=i * 0.1)
        later = 1.0 + a.BLOCK_STEPS[0] + 1
        self.assertEqual(a.check(1, 5, 200, now=later), a.OK)

    def test_repeat_offense_longer_block(self):
        t = 0.0
        for rnd in range(2):
            for i in range(a.MAX_COMMANDS + 1):
                verdict = a.check(1, 5, rnd * 100 + i, now=t)
            self.assertEqual(verdict, a.WARN)
            self.assertEqual(a.block_seconds(1, 5, now=t), a.BLOCK_STEPS[rnd])
            t += a.BLOCK_STEPS[rnd] + 1

    def test_users_and_chats_independent(self):
        for i in range(a.MAX_COMMANDS + 1):
            a.check(1, 5, i, now=i * 0.1)
        self.assertEqual(a.check(1, 6, 300, now=1.0), a.OK)
        self.assertEqual(a.check(2, 5, 301, now=1.0), a.OK)

    def test_slow_user_never_blocked(self):
        for i in range(30):
            self.assertEqual(a.check(1, 5, i, now=i * 3.0), a.OK)

    def test_format(self):
        self.assertEqual(a.format_duration(60), "1 мин")
        self.assertEqual(a.format_duration(45), "45 сек")


if __name__ == "__main__":
    unittest.main()
