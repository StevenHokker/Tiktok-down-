import datetime
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands import weather  # noqa: E402

PLACE = {"name": "Москва", "admin1": "Москва", "country": "Россия", "latitude": 55.7, "longitude": 37.6}


def forecast(code=3, is_day=1):
    return {"utc_offset_seconds": 10800,
            "current": {"temperature_2m": -3.2, "apparent_temperature": -8.4, "weather_code": code, "is_day": is_day},
            "daily": {"time": ["2026-12-15", "2026-12-16", "2026-12-17"], "weather_code": [code, 71, 2],
                      "temperature_2m_max": [-1.4, 0.2, 3.6], "temperature_2m_min": [-5.1, -3.0, -0.4],
                      "sunrise": ["2026-12-15T08:58", "2026-12-16T08:59", None],
                      "sunset": ["2026-12-15T15:52", "2026-12-16T15:52", None],
                      "precipitation_probability_max": [20, 80, None]}}


class WeatherTest(unittest.TestCase):
    def setUp(self):
        weather._cache.clear()

    def test_parse_and_local_time(self):
        now = datetime.datetime(2026, 12, 15, 10, 5, tzinfo=datetime.timezone.utc)
        w = weather.parse_weather(PLACE, forecast(), now)
        self.assertEqual(w["local"], datetime.datetime(2026, 12, 15, 13, 5))
        self.assertEqual(len(w["days"]), 3)
        self.assertEqual(w["region"], "Россия")           # область совпала с названием: не повторяем
        self.assertFalse(w["night"])

    def test_temperature_format(self):
        self.assertEqual([weather.fmt_temp(t) for t in (3.6, -3.2, 0.2, None)], ["+4°", "−3°", "0°", "—"])

    def test_render_every_theme(self):
        for code in (0, 2, 3, 45, 61, 73, 95, 777):
            for is_day in (1, 0):
                w = weather.parse_weather(PLACE, forecast(code, is_day))
                self.assertTrue(weather.render_weather(w).startswith(b"\x89PNG"), (code, is_day))

    def test_fetch_and_cache(self):
        calls = []

        def fake(url, params):
            calls.append(url)
            return {"results": [PLACE]} if "geocoding" in url else forecast()

        first = weather.fetch_weather("Москва", fake)
        weather.fetch_weather(" москва ", fake)
        self.assertEqual(first["city"], "Москва")
        self.assertEqual(len(calls), 2)                   # второй вызов из кэша

    def test_city_not_found(self):
        self.assertIsNone(weather.fetch_weather("Нигдеград", lambda url, params: {}))

    def test_command_pattern(self):
        pat = re.compile(r"(?i)^/погода(?:@\w+)?(?:\s+(.+?))?\s*$")
        self.assertEqual(pat.match("/погода Санкт-Петербург").group(1), "Санкт-Петербург")
        self.assertIsNone(pat.match("/погода").group(1))
        self.assertIsNone(pat.match("/погодаааа"))


if __name__ == "__main__":
    unittest.main()
