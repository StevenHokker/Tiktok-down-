import unittest

from internals import antispam as a


class AntispamTimeTests(unittest.TestCase):
    def setUp(self):
        a.reset()

    def run_every(self, gap, count, start=0):
        for i in range(count):
            now = start + i * gap
            if a.check(1, 5, now=now) == a.WARN:
                return i + 1, now
        return None, None

    def test_slow_steady_spam_is_caught(self):
        self.assertEqual(self.run_every(7, 60)[0], 31)
        a.reset()
        self.assertEqual(self.run_every(30, 100)[0], 61)

    def test_normal_use_is_free(self):
        self.assertIsNone(self.run_every(120, 200)[0])

    def test_long_memory_survives_pause(self):
        _, now = self.run_every(7, 60)
        self.assertEqual(self.run_every(7, 60, now + 61)[0], 30)
        self.assertEqual(a.strikes(1, 5), 2)

    def test_calm_forgives_one_strike_at_a_time(self):
        for start in (0, 100, 500):
            self.run_every(1, 10, start)
        self.assertEqual(a.strikes(1, 5), 3)
        self.run_every(1, 10, 7000)
        self.assertEqual(a.strikes(1, 5), 1)


if __name__ == "__main__":
    unittest.main()
