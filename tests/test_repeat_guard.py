import unittest

from internals import repeat_guard as g


class RepeatGuardTests(unittest.TestCase):
    def setUp(self):
        g._used.clear()
        g._custom.clear()

    def ask(self, text, user=5, now=1000):
        return g.acquire(-1, user, text, now)

    def test_three_weather_calls_then_cooldown(self):
        for i in range(3):
            self.assertEqual(self.ask("/погода Москва", now=1000 + i)[0], 0)
        self.assertEqual(self.ask("/Погода@bot  москва", now=1003), (1797, True))
        self.assertEqual(self.ask("/погода Москва", now=1004), (1796, False))
        self.assertEqual(self.ask("/погода Москва", now=2800)[0], 0)

    def test_city_and_user_are_separate_but_profiles_are_shared(self):
        for _ in range(3):
            self.ask("/погода Москва")
            self.ask("/мойбрак")
        self.assertEqual(self.ask("/погода Казань")[0], 0)
        self.assertEqual(self.ask("/погода Москва", user=6)[0], 0)
        self.assertGreater(self.ask("/мойбрак @other")[0], 0)

    def test_actions_are_not_limited(self):
        for text in ("/брак @x", "/pidor", "/питомец завести", "+"):
            self.assertEqual(self.ask(text)[0], 0)
            self.assertEqual(self.ask(text)[0], 0)

    def test_refund_and_free(self):
        self.ask("/стата")
        g.refund()
        self.assertEqual(self.ask("/стата")[0], 0)
        g.free(-1, 5)
        self.assertEqual(self.ask("/стата")[0], 0)

    def test_settings(self):
        g.configure(-1, ["/стата", "неделя", "1"])
        self.ask("/стата неделя")
        self.assertEqual(self.ask("/стата неделя", now=1061)[0], 0)
        g.configure(-1, ["off"])
        self.ask("/часы")
        self.assertEqual(self.ask("/часы")[0], 0)


if __name__ == "__main__":
    unittest.main()
