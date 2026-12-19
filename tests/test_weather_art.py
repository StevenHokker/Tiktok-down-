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


if __name__ == "__main__":
    unittest.main()
