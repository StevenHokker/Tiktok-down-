"""Конвейер карточки погоды: NumPy (небо, зерно) → CairoSVG (три слоя) → Pillow (эффекты)."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tests import _stubs  # noqa: F401,E402

from fun_commands import weather  # noqa: E402
from fun_commands.weather_art import pipeline  # noqa: E402
from fun_commands.weather_art.sky_numpy import generate_paper_grain_numpy, generate_sky_numpy  # noqa: E402
from tests.test_weather import PLACE, forecast  # noqa: E402


def spec_for(code, is_day):
    return weather.build_spec(weather.parse_weather(PLACE, forecast(code, is_day)))


class WeatherArtTest(unittest.TestCase):
    def test_numpy_sky_and_grain(self):
        sky = generate_sky_numpy(200, 300, center=(60, 90))
        self.assertEqual((sky.shape, str(sky.dtype)), ((300, 200, 3), "uint8"))
        grain = generate_paper_grain_numpy(200, 300)
        self.assertEqual(grain.shape, (300, 200))
        self.assertTrue(225 < grain.mean() < 252)                      # светлое зерно: multiply слегка темнит, не гасит

    def test_halftone_dots_shrink_from_center(self):
        sky = generate_sky_numpy(600, 600, center=(300, 300), ray_strength=0, dot_step=20, dot_rmax=8, dot_alpha=1.0,
                                 top=(0, 0, 0), bot=(0, 0, 0)).astype(float)
        mid, edge = sky[250:350, 250:350].mean(), sky[500:600, 500:600].mean()
        self.assertGreater(mid, edge)                                  # у центра точки крупнее, значит светлее

    def test_vector_layers_use_only_paths(self):
        for code, day in ((0, 1), (63, 1), (73, 0), (95, 1), (45, 1)):
            layers = pipeline.build_svg_layers(spec_for(code, day))
            for name in ("far", "glow", "fg"):
                svg = layers[name]
                for banned in ("<rect", "<circle", "<ellipse", "<polygon", "<filter"):
                    self.assertNotIn(banned, svg, (name, banned, code))
            fg = layers["fg"]
            self.assertIn("<clipPath", fg)
            self.assertIn('paint-order="stroke"', fg)
            self.assertIn('stroke-linejoin="round"', fg)
            self.assertRegex(fg, r"d=\"[^\"]*C[^\"]*\"")               # кубические кривые Безье
            self.assertRegex(fg, r"d=\"[^\"]*Q[^\"]*\"")               # квадратичные
            self.assertNotRegex(fg, r"<path d=\"<")                    # в d не должен попасть объект вместо строки

    def test_layers_are_separate_and_render_transparent(self):
        try:
            import cairosvg  # noqa: F401
        except ImportError:
            self.skipTest("нет cairosvg")
        layers = pipeline.build_svg_layers(spec_for(0, 1))
        self.assertEqual(len({layers["far"], layers["glow"], layers["fg"]}), 3)
        far = pipeline.render_svg_layer(layers["far"])
        self.assertEqual((far.mode, far.size), ("RGBA", (1080, 1600)))
        self.assertEqual(far.getpixel((540, 20))[3], 0)                # верх дальнего слоя прозрачный: небо отдельно

    def test_misregistration_shifts_only_one_channel(self):
        from PIL import Image
        im = Image.new("RGB", (8, 4), (0, 0, 0))
        im.putpixel((3, 1), (200, 100, 50))
        out = pipeline._misregister(im, 1, 0, 0)
        self.assertEqual(out.getpixel((4, 1)), (200, 0, 0))
        self.assertEqual(out.getpixel((3, 1)), (0, 100, 50))

    def test_fog_mask_is_vertical_gradient(self):
        mask = pipeline._vertical_band((50, 400), 100, 300, 200)
        col = [mask.getpixel((10, y)) for y in (50, 110, 200, 290, 350)]
        self.assertEqual((col[0], col[4]), (0, 0))
        self.assertGreater(col[2], col[1])
        self.assertGreater(col[2], col[3])

    def test_toon_three_tones_dots_and_weighted_outline(self):
        from fun_commands.weather_art.svgkit import Doc, dots_d
        doc = Doc(200, 200)
        d = "M20,100C20,20 180,20 180,100C180,180 20,180 20,100Z"
        doc.toon(d, (255, 255, 255), shade=(180, 190, 230), light=(255, 255, 255), o=8, deep=True, dots=True)
        svg = doc.svg()
        self.assertEqual(svg.count("<clipPath"), 1)
        self.assertIn("translate(", svg)                                  # смещённые копии: тени и утолщённая обводка
        self.assertGreaterEqual(svg.count("<path"), 6)
        self.assertNotEqual(dots_d(d, 10), "M0,0")
        self.assertLessEqual(dots_d(d, 3).count("Z"), 170)                # растр не раздувает SVG

    def test_hero_uses_gradient_and_has_no_removed_props(self):
        layers = pipeline.build_svg_layers(spec_for(0, 1))
        self.assertIn("<radialGradient", layers["glow"])                  # объёмное солнце
        rain = pipeline.build_svg_layers(spec_for(63, 1))["fg"]
        self.assertNotIn("#ec5c46", rain)                                 # у тучи нет зонтика (красные доли купола)
        night = pipeline.build_svg_layers(spec_for(0, 0))["glow"]
        self.assertIn("<radialGradient", night)                           # луна тоже с градиентом
        self.assertNotIn("#6078e6", night)                                # и без ночного колпака
        snow = pipeline.build_svg_layers(spec_for(73, 1))["fg"]
        self.assertIn("#ff5660", snow)                                    # а вязаная шапка облака в снегу на месте

    def test_extruded_text_has_colored_side(self):
        from fun_commands.weather_art.svgkit import Doc
        doc = Doc(100, 100)
        doc.text(50, 50, "A", 40, stroke=8, depth=10, depth_fill=(10, 80, 160))
        self.assertIn("#0a50a0", doc.svg())

    def test_no_group_opacity_anywhere(self):
        """opacity создаёт в CairoSVG полноразмерный буфер на каждый элемент — только fill-/stroke-opacity."""
        for code, day in ((0, 0), (73, 1), (63, 1)):
            for name, svg in pipeline.build_svg_layers(spec_for(code, day)).items():
                if name != "extras":
                    self.assertNotRegex(svg, r"\sopacity=", (name, code))

    def test_bloom_does_not_cut_holes_behind_foreground(self):
        """Источник света, закрытый передним планом, светит сквозь него; открытый — защищён от своего ореола."""
        from PIL import Image
        glow = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        for x0 in (30, 130):                                   # два окна: левое закрыто деревом, правое открыто
            for x in range(x0, x0 + 24):
                for y in range(90, 114):
                    glow.putpixel((x, y), (255, 226, 110, 255))
        fg_alpha = Image.new("L", (200, 200), 0)
        for x in range(10, 70):
            for y in range(60, 140):
                fg_alpha.putpixel((x, y), 255)
        halo = pipeline._bloom(glow, fg_alpha)
        self.assertGreater(sum(halo.getpixel((42, 102))), 60)  # закрытое окно: ореол поверх дерева есть
        self.assertEqual(halo.getpixel((142, 102)), (0, 0, 0))  # открытое: собственные пиксели не засвечены ореолом
        self.assertGreater(sum(halo.getpixel((125, 102))), 20)  # рядом с ним ореол виден

    def test_halos_returned_for_bloom_not_drawn_as_discs(self):
        night = pipeline.build_svg_layers(spec_for(0, 0))
        self.assertTrue(night["extras"]["halos"])                # окна, фонари, светлячки
        self.assertNotIn('fill-opacity="0.45"', night["glow"])   # жёстких полупрозрачных «блинов» в слое нет

    def test_grade_matrix_matches_image_enhance(self):
        from PIL import Image, ImageChops, ImageEnhance
        import random
        rnd = random.Random(1)
        im = Image.new("RGB", (64, 64))
        im.putdata([(rnd.randint(0, 255), rnd.randint(0, 255), rnd.randint(0, 255)) for _ in range(64 * 64)])
        ref = ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.08)).enhance(1.12)
        diff = ImageChops.difference(ref, pipeline._grade(im)).getextrema()
        self.assertLessEqual(max(hi for _, hi in diff), 4)

    def test_jpeg_output(self):
        data = weather.render_weather(weather.parse_weather(PLACE, forecast(0, 1)), "JPEG")
        self.assertEqual(data[:3], b"\xff\xd8\xff")
        try:
            import cairosvg  # noqa: F401
        except ImportError:
            return
        from PIL import Image
        import io
        self.assertEqual(Image.open(io.BytesIO(data)).size, (1080, 1600))


class WeatherCooldownTest(unittest.TestCase):
    def setUp(self):
        weather._weather_last.clear()

    def test_chat_wide_cooldown_math(self):
        self.assertEqual(weather.cooldown_left(1, now=100), 0)
        weather.start_cooldown(1, now=100)
        self.assertAlmostEqual(weather.cooldown_left(1, now=105), 15)
        self.assertEqual(weather.cooldown_left(1, now=120), 0)
        self.assertEqual(weather.cooldown_left(2, now=105), 0)      # другой чат не затронут
        weather.reset_cooldown(1)
        self.assertEqual(weather.cooldown_left(1, now=101), 0)

    def test_old_chats_are_forgotten(self):
        weather.start_cooldown(1, now=0)
        weather.start_cooldown(2, now=4000)
        self.assertNotIn(1, weather._weather_last)

    def _run_handler(self, calls):
        """Гоняет настоящий обработчик /погода с поддельным клиентом; возвращает (сообщения бота, число рендеров)."""
        import asyncio
        handlers, said, rendered = [], [], []

        class Client:
            def on(self, _ev):
                return lambda fn: handlers.append(fn) or fn

        class Ev:
            def __init__(self, chat, sender, city, mid):
                self.chat_id, self.sender_id, self.id = chat, sender, mid
                self.raw_text = f"/погода {city}"
                self.pattern_match = type("M", (), {"group": lambda _s, _i: city})()

                async def send(chat_id, text, reply_to=None):
                    said.append(text)
                self.client = type("C", (), {"send_human_message": staticmethod(send)})()

        async def fake_send_png(event, data, name="top.png"):
            rendered.append(name)

        saved = (weather.fetch_weather, weather.render_weather, weather.cs._send_png, weather.cs._last_run.copy())
        weather.fetch_weather = lambda city: None if city == "Нигдеград" else {"city": city}
        weather.render_weather = lambda data, fmt="PNG": b"img"
        weather.cs._send_png = fake_send_png
        try:
            weather.register_weather(Client())
            for chat, sender, city, mid in calls:
                asyncio.run(handlers[0](Ev(chat, sender, city, mid)))
        finally:
            weather.fetch_weather, weather.render_weather, weather.cs._send_png = saved[:3]
            weather.cs._last_run.clear()
            weather.cs._last_run.update(saved[3])
        return said, rendered

    def test_second_request_in_chat_is_blocked_even_from_another_user(self):
        weather.cs._warned.clear()
        said, rendered = self._run_handler([(-100, 1, "Москва", 1), (-100, 2, "Тула", 2)])
        self.assertEqual(rendered, ["weather.jpg"])
        self.assertEqual(len(said), 1)
        self.assertIn("20 секунд", said[0])

    def test_other_chat_is_not_blocked(self):
        weather.cs._warned.clear()
        said, rendered = self._run_handler([(-100, 1, "Москва", 1), (-200, 2, "Тула", 2)])
        self.assertEqual(rendered, ["weather.jpg", "weather.jpg"])
        self.assertEqual(said, [])

    def test_unknown_city_does_not_burn_cooldown(self):
        weather.cs._warned.clear()
        said, rendered = self._run_handler([(-100, 1, "Нигдеград", 1), (-100, 2, "Москва", 2)])
        self.assertEqual(said, ["Не нашёл такой город."])
        self.assertEqual(rendered, ["weather.jpg"])


if __name__ == "__main__":
    unittest.main()
