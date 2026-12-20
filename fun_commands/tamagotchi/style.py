"""Комикс-финиш карточки питомца в языке карточки погоды, но только на Pillow и без дорогих шагов.

Из погоды взято: жёлто-чёрная лента, наклейки с жёсткой тенью и заклёпками, скотч, растр из точек,
крупнее к низу и вправо, сдвиг красного канала на пиксель, зерно бумаги, лёгкая цветокоррекция.
Всё тяжёлое (зерно, лента, скотч, фон) считается один раз и кэшируется, на каждый кадр анимации
остаются три быстрых операции: матрица цвета, умножение на зерно и сдвиг канала.
"""
from PIL import Image, ImageChops, ImageDraw

from .gfx import OUT, WHITE, mix

TAPE_YELLOW = (255, 204, 0)
SCOTCH = (255, 238, 160)
SCOTCH_STRIPE = (240, 190, 90)
METAL = (176, 182, 198)

_cache = {}


def _cached(key, make):
    if key not in _cache:
        if len(_cache) > 60:
            _cache.pop(next(iter(_cache)))
        _cache[key] = make()
    return _cache[key]


# ───────────── финиш: цвет, зерно, сдвиг краски ─────────────

def grain(size, seed=7):
    """Зерно бумаги (RGB для умножения). Считается один раз на размер, у всех кадров оно одно: видео не «кипит»."""
    def make():
        noise = Image.effect_noise(size, 40)
        lut = [max(240, min(255, int(250 + (v - 128) * 0.11))) for v in range(256)]
        noise = noise.point(lut)
        return Image.merge("RGB", (noise, noise, noise))
    return _cached(("grain", size, seed), make)


def grade(img, contrast=1.07, saturation=1.1, mean=122.0):
    """Контраст и насыщенность одной матрицей. Средняя яркость задана числом, поэтому кадры не мерцают."""
    wr, wg, wb = 0.299, 0.587, 0.114
    rows = []
    for i in range(3):
        row = [(1 - saturation) * w for w in (wr, wg, wb)]
        row[i] += saturation
        rows.append([contrast * v for v in row])
    off = (1 - contrast) * mean
    return img.convert("RGB", tuple(v for i in range(3) for v in rows[i] + [off]))


def misregister(img, dx=1):
    """Комиксный сдвиг красного канала, как при неточной печати."""
    r, g, b = img.split()
    shifted = r.copy()
    shifted.paste(r.crop((0, 0, r.width - dx, r.height)), (dx, 0))
    return Image.merge("RGB", (shifted, g, b))


def finish(img, grain_img=None):
    """Цвет, зерно, сдвиг краски. Принимает RGB, возвращает RGB."""
    img = grade(img.convert("RGB"))
    if grain_img is not None:
        img = ImageChops.multiply(img, grain_img)
    return misregister(img)


# ───────────── фон: градиент и растр из точек ─────────────

def background(top, bot, dot, size):
    """Градиентный фон с растром: точки растут к низу и вправо, как у карточки погоды."""
    def make():
        w, h = size
        ramp = Image.linear_gradient("L").resize((w, h), Image.BILINEAR)
        img = Image.composite(Image.new("RGB", size, bot), Image.new("RGB", size, top), ramp).convert("RGBA")
        k = 2
        mask = Image.new("L", (w * k, h * k), 0)
        d = ImageDraw.Draw(mask)
        step = 44
        for row, y in enumerate(range(22, h, step)):
            for x in range(22 + (step // 2 if row % 2 else 0), w, step):
                t = 0.5 * x / w + 0.5 * y / h
                r = (1.6 + 5.2 * t * t) * k
                d.ellipse((x * k - r, y * k - r, x * k + r, y * k + r), fill=255)
        mask = mask.reduce(k).point(lambda v: int(v * 0.8))
        img.paste(dot, (0, 0), mask)
        return img
    return _cached(("bg", top, bot, dot, size), make).copy()


# ───────────── жёлто-чёрная лента ─────────────

def hazard(width, height):
    """Предупреждающая лента: жёлтая с чёрными полосами и контуром сверху и снизу."""
    def make():
        k = 2
        img = Image.new("RGBA", (width * k, height * k), TAPE_YELLOW + (255,))
        d = ImageDraw.Draw(img)
        hh = height * k
        for x in range(-hh, width * k + hh, 44 * k):
            d.polygon([(x, hh), (x + 22 * k, hh), (x + 22 * k + hh, 0), (x + hh, 0)], fill=OUT + (255,))
        d.rectangle((0, 0, width * k, 2 * k), fill=OUT + (255,))
        d.rectangle((0, hh - 2 * k, width * k, hh), fill=OUT + (255,))
        return img.reduce(k)
    return _cached(("hazard", width, height), make)


# ───────────── скотч ─────────────

def tape(angle, w=96, h=34):
    """Полоска скотча с зубчатыми краями, повёрнутая на angle градусов. Готовый RGBA-спрайт."""
    def make():
        k = 3
        img = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        pts = [(0, 0), (w * k, 0)]
        for i in range(4):                                    # правый зубчатый край
            pts += [(w * k - 6 * k, (i + 0.5) * h * k / 4), (w * k, (i + 1) * h * k / 4)]
        pts += [(0, h * k)]
        for i in range(4):                                    # левый зубчатый край
            pts += [(6 * k, h * k - (i + 0.5) * h * k / 4), (0, h * k - (i + 1) * h * k / 4)]
        d.polygon(pts, fill=SCOTCH + (235,), outline=OUT + (255,))
        for x in (0.3, 0.5, 0.7):
            d.line((w * k * x, 4 * k, w * k * x, h * k - 4 * k), fill=SCOTCH_STRIPE + (200,), width=2 * k)
        img = img.reduce(k)
        return img.rotate(angle, resample=Image.BICUBIC, expand=True)
    return _cached(("tape", angle, w, h), make)


def stick_tape(img, cx, cy, angle, w=96, h=34):
    spr = tape(angle, w, h)
    img.alpha_composite(spr, (int(cx - spr.width / 2), int(cy - spr.height / 2)))


# ───────────── заклёпки и жёсткие тени ─────────────

def rivet(c, x, y, r=5.0):
    """Заклёпка на холсте gfx.Canvas."""
    c.part(lambda p: p.ell(x, y, r), METAL, ow=1.3, shade=1.0, hl=0.8)
    c.pen(mix(METAL, OUT, 0.55)).line([(x - r * 0.45, y + r * 0.1), (x + r * 0.45, y - r * 0.1)], 1.0, caps=False)


def hard_shadow(c, x0, y0, x1, y1, r, dx=10, dy=12):
    """Жёсткая тень плашки: тот же контур, сдвинутый вниз и вправо, залитый чернилами."""
    c.pen(OUT).rrect(x0 + dx, y0 + dy, x1 + dx, y1 + dy, r)


def hard_shadow_ell(c, cx, cy, r, dx=6, dy=8):
    c.pen(OUT).ell(cx + dx, cy + dy, r)
