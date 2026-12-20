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
    halos = landscape.draw_emitters(glow, plan)
    sun_marker_glow(glow, spec)

    # передний план: средний и передний холмы, дома, деревья, мелочи, интерфейс
    landscape.draw_midground(fg, plan, r_fg)
    extras = draw_ui(fg, spec, r_fg)
    extras["halos"] = halos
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

_GRAIN = {}


def _grain_image(size, seed=7):
    """Зерно бумаги (L), посчитанное один раз: у всех открыток одно и то же зерно, лишние секунды не нужны."""
    from PIL import Image
    from .sky_numpy import generate_paper_grain_numpy   # NumPy грузится при первой открытке, не при старте бота
    key = (size, seed)
    if key not in _GRAIN:
        _GRAIN.clear()
        _GRAIN[key] = Image.fromarray(generate_paper_grain_numpy(size[0], size[1], seed=seed), "L")
    return _GRAIN[key]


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


def _haze(width, y0, y1, color, peak, noise_seed):
    """Дымка у земли — только полоса y0..y1 (не весь холст): цветная заливка, градиентная маска и лёгкий шум."""
    from PIL import Image, ImageChops
    from .sky_numpy import generate_noise_numpy
    h = y1 - y0
    mask = _vertical_band((width, h), 0, h, peak)
    noise = generate_noise_numpy(width, h, cells=3, octaves=2, seed=noise_seed, scale=8)
    mask = ImageChops.multiply(mask, Image.fromarray((140 + 115 * noise).astype("uint8"), "L"))
    layer = Image.new("RGBA", (width, h), tuple(color) + (0,))
    layer.putalpha(mask)
    return layer


def _bloom(glow, fg_alpha, halos=()):
    """Свечение: слой источников на чёрном, размытие в половинном (радиус 18) и четвертном (радиус 50) разрешении,
    screen двух ореолов, ореол не накладывается на сами видимые источники (их контуры остаются резкими).

    «Видимый» — это непрозрачный пиксель источника, который не закрыт передним планом. Источник, спрятанный за
    домом или деревом, светит поверх них как обычно (иначе на кроне появляются тёмные пятна-«окна»)."""
    from PIL import Image, ImageChops, ImageFilter
    size = glow.size
    black = Image.new("RGB", size, (0, 0, 0))
    black.paste(glow.convert("RGB"), mask=glow.getchannel("A"))
    half = black.reduce(2)
    if halos:                                    # мягкие ореолы окон, фонарей и светлячков рисуем сразу в половинном размере
        from PIL import ImageDraw
        hl = Image.new("RGB", half.size, (0, 0, 0))
        dr = ImageDraw.Draw(hl)
        for x, y, rx, ry, colr, k in halos:
            dr.ellipse([(x - rx) / 2, (y - ry) / 2, (x + rx) / 2, (y + ry) / 2], fill=tuple(int(v * k) for v in colr))
        half = ImageChops.add(half, hl)
    quarter = half.reduce(2)
    tight = half.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.8))
    wide = quarter.filter(ImageFilter.GaussianBlur(12.5)).point(lambda v: int(v * 0.4)).resize(half.size, Image.BILINEAR)
    halo = ImageChops.screen(tight, wide)
    solid = glow.getchannel("A").reduce(2).point(lambda v: 255 if v > 200 else 0)
    free = fg_alpha.reduce(2).point(lambda v: 255 if v < 128 else 0)
    visible = ImageChops.multiply(solid, free)
    halo = ImageChops.multiply(halo, Image.eval(visible, lambda v: 255 - v).convert("RGB"))
    return halo.resize(size, Image.BILINEAR)


def _misregister_band(c, dx=1, dy=0):
    """Сдвиг одного канала (L) на dx, dy пикселей; освободившийся край остаётся как был."""
    shifted = c.copy()
    shifted.paste(c.crop((0, 0, c.width - dx, c.height - dy)), (dx, dy))
    return shifted


def _misregister(img, dx=1, dy=0, channel=0):
    """Комиксный сдвиг краски: один канал смещён на пиксель, как при неточной печати."""
    from PIL import Image
    chans = list(img.split())
    chans[channel] = _misregister_band(chans[channel], dx, dy)
    return Image.merge("RGB", chans)


def _grade(img, contrast=1.08, saturation=1.12):
    """Контраст и насыщенность одной цветовой матрицей — то же самое, что ImageEnhance.Contrast, затем .Color,
    но за один проход (контраст считается относительно средней яркости кадра, как у ImageEnhance)."""
    from PIL import ImageStat
    mean = ImageStat.Stat(img.reduce(8).convert("L")).mean[0]
    wr, wg, wb = 0.299, 0.587, 0.114
    k, c = saturation, contrast
    rows = []
    for i in range(3):
        row = [(1 - k) * w for w in (wr, wg, wb)]
        row[i] += k
        rows.append([c * v for v in row])
    off = (1 - c) * mean
    return img.convert("RGB", tuple(v for i in range(3) for v in rows[i] + [off]))


def apply_pillow_effects(sky, far, glow, fg, spec, extras=None):
    """Собирает сцену и накладывает эффекты: DoF, дымка, bloom (screen), сдвиг краски, зерно, цветокоррекция."""
    from PIL import Image, ImageChops, ImageFilter
    size = sky.size
    scene = sky.convert("RGBA")

    far_b = far.convert("RGBa").filter(ImageFilter.GaussianBlur(radius=2.5)).convert("RGBA")   # глубина резкости
    scene.alpha_composite(far_b)

    night, cat = spec["night"], spec["cat"]
    tint = lerp(spec["bot"], (120, 110, 190) if night else (255, 255, 255), 0.5)
    scene.alpha_composite(_haze(size[0], 860, 1060, tint, 170 if cat == "fog" else 105, spec["seed"] + 11), (0, 860))
    if cat == "fog":
        scene.alpha_composite(_haze(size[0], 760, 1120, tint, 150, spec["seed"] + 12), (0, 760))

    scene.alpha_composite(glow)                                                       # резкие источники света
    if extras and extras.get("flag"):
        fl = flag_sprite(spec["cc"])
        x, y = int(extras["flag"][0] - fl.width / 2), int(extras["flag"][1] - fl.height / 2)
        fg = fg.copy()
        fg.alpha_composite(fl, (max(0, x), max(0, y)))
    scene.alpha_composite(fg)

    rgb = ImageChops.screen(scene.convert("RGB"), _bloom(glow, fg.getchannel("A"), (extras or {}).get("halos", ())))

    grain = _grain_image(size)                                                        # сдвиг краски + зерно по каналам
    r, g, b = rgb.split()
    r = _misregister_band(r, 1, 0)
    rgb = Image.merge("RGB", [ImageChops.multiply(ch, grain) for ch in (r, g, b)])
    return _grade(rgb)


# ───────────── 3. сборка ─────────────

PARALLEL = False                 # True: слои SVG в потоках (на быстрых рендерерах выигрыша нет; для экспериментов)


def compose_weather_card(spec):
    """spec → готовая RGB-картинка 1080 × 1600."""
    from PIL import Image
    from .sky_numpy import generate_sky_numpy
    layers = build_svg_layers(spec)

    def make_sky():
        return Image.fromarray(generate_sky_numpy(
            W_, H_, top=spec["top"], bot=spec["bot"], center=HERO[:2],
            ray_strength=RAY_STRENGTH[spec["cat"]], seed=spec["seed"] % 997))

    if PARALLEL:
        from concurrent.futures import ThreadPoolExecutor
        try:
            with ThreadPoolExecutor(3) as pool:
                futures = [pool.submit(render_svg_layer, layers[k]) for k in ("fg", "far", "glow")]
                sky = make_sky()
                fg, far, glow = (f.result() for f in futures)
            return apply_pillow_effects(sky, far, glow, fg, spec, layers["extras"])
        except Exception:                                    # на всякий случай: потоки не прошли — рисуем по очереди
            pass
    sky = make_sky()
    far, glow, fg = (render_svg_layer(layers[k]) for k in ("far", "glow", "fg"))
    return apply_pillow_effects(sky, far, glow, fg, spec, layers["extras"])
