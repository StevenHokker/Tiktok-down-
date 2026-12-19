"""Графический конвейер карточки погоды: NumPy → CairoSVG → Pillow.

NumPy   — небо, лучи, динамический halftone, шум, зерно бумаги (математические паттерны).
CairoSVG — «ручной» вектор тремя прозрачными слоями в память (io.BytesIO):
           layer_far_hills, layer_hero_glow_sources, layer_foreground_art.
Pillow  — глубина резкости, bloom, туман, сдвиг краски, зерно, цветокоррекция.
"""
import io
import random

from . import backdrop, landscape
from .characters import draw_hero
from .flags import flag_sprite
from .landscape import H_, W_
from .sky_numpy import generate_noise_numpy, generate_paper_grain_numpy, generate_sky_numpy
from .svgkit import Doc, Frame, lerp
from .ui import draw_ui, sun_marker_glow

HERO = (376, 542, 560, -3)                 # центр, размер и наклон героя погоды
RAY_STRENGTH = {"clear": 0.16, "partly": 0.13, "cloudy": 0.09, "fog": 0.06, "rain": 0.07, "snow": 0.10, "thunder": 0.05}


# ───────────── 1. векторные слои ─────────────

def build_svg_layers(spec):
    """Три SVG-строки: дальний план, источники свечения, передний план (+ данные для растрового довеска)."""
    cat, night = spec["cat"], spec["night"]
    seed = spec["seed"]
    rnd = random.Random(seed)
    plan = landscape.plan_landscape(rnd, cat, night, spec["p"], spec["th"], spec["ground"], spec.get("temp"))
    far, glow, fg = Doc(W_, H_), Doc(W_, H_), Doc(W_, H_)
    r_far, r_glow, r_fg = (random.Random(seed + k) for k in (1, 2, 3))

    # дальний план: облака, горы, дальний холм с лесополосой, осадки
    backdrop.draw_far_props(far, r_far, cat, night)
    far_col, _mid, _front = plan["ground"]
    haze = lerp(far_col, spec["bot"], 0.45)
    landscape.draw_mountains(far, r_far, haze, cat == "snow")
    landscape.draw_hill(far, plan["pf"], far_col, r_far, o=4, band=38, snow=cat == "snow")
    landscape.draw_far_trees(far, plan["pf"], r_far, lerp(far_col, (20, 40, 40), 0.25))
    backdrop.draw_precip(far, r_far, cat)

    # источники свечения: звёзды, искры, солнце/луна/молния героя, окна, фонари, светлячки, маркер на дуге
    hero_fr = Frame(*HERO[:2], HERO[2], HERO[3])
    backdrop.draw_glow_props(glow, r_glow, cat, night, spec["acc"])
    draw_hero(cat, night, fg, glow, hero_fr, r_glow)
    landscape.draw_emitters(glow, plan)
    sun_marker_glow(glow, spec)

    # передний план: средний и передний холмы, дома, деревья, мелочи, интерфейс
    landscape.draw_midground(fg, plan, r_fg)
    extras = draw_ui(fg, spec, r_fg)
    return {"far": far.svg(), "glow": glow.svg(), "fg": fg.svg(), "extras": extras}


def render_svg_layer(svg, width=W_, height=H_):
    """SVG → прозрачный RGBA-слой Pillow. Растр идёт через память (io.BytesIO), на диск ничего не пишется."""
    import cairosvg
    from PIL import Image
    buf = io.BytesIO()
    cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=buf, output_width=width, output_height=height)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


# ───────────── 2. растровые эффекты ─────────────

def _vertical_band(size, y0, y1, peak):
    """Вертикальная маска: плавно 0 → peak → 0 между y0 и y1 (линейный градиент Pillow, зеркало и сглаживание)."""
    from PIL import Image, ImageOps
    w, h = size
    half = max(2, (y1 - y0) // 2)
    up = Image.linear_gradient("L").resize((w, half))
    mask = Image.new("L", size, 0)
    mask.paste(up, (0, y0))
    mask.paste(ImageOps.flip(up), (0, y0 + half))
    return mask.point(lambda v: int(peak * (v / 255.0) ** 1.5))


def _haze(size, color, y0, y1, peak, noise_seed):
    """Дымка у земли: цветная заливка с градиентной маской прозрачности, чуть «рваная» от шума."""
    from PIL import Image, ImageChops
    mask = _vertical_band(size, y0, y1, peak)
    noise = generate_noise_numpy(size[0], size[1], cells=3, octaves=2, seed=noise_seed)
    nimg = Image.fromarray((140 + 115 * noise).astype("uint8"), "L")
    mask = ImageChops.multiply(mask, nimg)
    layer = Image.new("RGBA", size, tuple(color) + (0,))
    layer.putalpha(mask)
    return layer


def _bloom(glow, radius=18, strength=0.85):
    """Слой свечения → RGB на чёрном, размытый: готов для режима screen."""
    from PIL import Image, ImageFilter
    black = Image.new("RGB", glow.size, (0, 0, 0))
    black.paste(glow.convert("RGB"), mask=glow.getchannel("A"))
    blurred = black.filter(ImageFilter.GaussianBlur(radius))
    return Image.blend(Image.new("RGB", glow.size, (0, 0, 0)), blurred, strength)


def _misregister(img, dx=1, dy=0, channel=0):
    """Комиксный сдвиг краски: один канал смещён на пиксель, как при неточной печати."""
    from PIL import Image
    chans = list(img.split())
    c = chans[channel]
    shifted = c.copy()
    shifted.paste(c.crop((0, 0, c.width - dx, c.height - dy)), (dx, dy))
    chans[channel] = shifted
    return Image.merge("RGB", chans)


def apply_pillow_effects(sky, far, glow, fg, spec, extras=None):
    """Собирает сцену и накладывает эффекты: DoF, дымка, bloom (screen), сдвиг краски, зерно, цветокоррекция."""
    from PIL import Image, ImageChops, ImageEnhance, ImageFilter
    size = sky.size
    scene = sky.convert("RGBA")

    scene.alpha_composite(far.filter(ImageFilter.GaussianBlur(radius=2.5)))        # глубина резкости

    night, cat = spec["night"], spec["cat"]
    tint = lerp(spec["bot"], (120, 110, 190) if night else (255, 255, 255), 0.5)
    scene.alpha_composite(_haze(size, tint, 860, 1060, 170 if cat == "fog" else 105, spec["seed"] + 11))
    if cat == "fog":
        scene.alpha_composite(_haze(size, tint, 760, 1120, 150, spec["seed"] + 12))

    scene.alpha_composite(glow)                                                       # резкие источники света
    if extras and extras.get("flag"):
        fl = flag_sprite(spec["cc"])
        x, y = int(extras["flag"][0] - fl.width / 2), int(extras["flag"][1] - fl.height / 2)
        fg = fg.copy()
        fg.alpha_composite(fl, (max(0, x), max(0, y)))
    scene.alpha_composite(fg)

    rgb = scene.convert("RGB")
    # ореол светит вокруг источника, но не поверх его плотных пикселей: контуры солнца и очки остаются резкими
    solid = glow.getchannel("A").point(lambda v: 0 if v > 200 else 255).convert("RGB")
    for radius, strength in ((18, 0.8), (50, 0.4)):                                  # bloom: тугой и широкий ореол
        rgb = ImageChops.screen(rgb, ImageChops.multiply(_bloom(glow, radius, strength), solid))

    rgb = _misregister(rgb, 1, 0, 0)
    grain = Image.fromarray(generate_paper_grain_numpy(size[0], size[1], seed=spec["seed"] % 1000 + 7), "L").convert("RGB")
    rgb = ImageChops.multiply(rgb, grain)
    rgb = ImageEnhance.Contrast(rgb).enhance(1.08)
    return ImageEnhance.Color(rgb).enhance(1.12)


# ───────────── 3. сборка ─────────────

def compose_weather_card(spec):
    """spec → готовая RGB-картинка 1080 × 1600."""
    from PIL import Image
    layers = build_svg_layers(spec)
    sky = Image.fromarray(generate_sky_numpy(
        W_, H_, top=spec["top"], bot=spec["bot"], center=HERO[:2],
        ray_strength=RAY_STRENGTH[spec["cat"]], seed=spec["seed"] % 997))
    far = render_svg_layer(layers["far"])
    glow = render_svg_layer(layers["glow"])
    fg = render_svg_layer(layers["fg"])
    return apply_pillow_effects(sky, far, glow, fg, spec, layers["extras"])
