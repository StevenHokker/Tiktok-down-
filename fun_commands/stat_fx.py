"""Эффекты карточек статистики: NumPy (глитч, развёртка, зерно), CairoSVG (векторные лучи, дуги, кольца), Pillow (холст).

Те же библиотеки, что в /погоде (fun_commands/weather_art): numpy считает массивы целиком, cairosvg рисует
тонкий вектор, Pillow склеивает. Если cairosvg не поставлен, вектор рисуется Pillow по тому же списку
фигур (чуть менее гладко), так что карточка никогда не падает из-за отсутствия libcairo.

Модуль ничего не знает про данные: ему отдают координаты и цвета.
"""
import io
import math
import random

import numpy as np

# Палитра только красно-чёрная с белым. Старые имена ICE/BLUE/VIOLET/AMBER/MINT оставлены
# (на них ссылаются тесты и другие места), но теперь это оттенки красного и белый.
BG = (2, 1, 2)
ICE = (236, 232, 232)          # белый
BLUE = (112, 14, 20)           # тёмно-красный
VIOLET = (178, 22, 30)         # красный средний
AMBER = (255, 112, 98)         # горячий красный
MINT = (255, 255, 255)
CRIMSON = (255, 34, 40)
PALE = (255, 232, 226)

# тепловая шкала: тёмно-красный → красный → горячий красный → белый (самое жаркое)
_THERMAL = [(0.0, (96, 12, 18)), (0.30, (168, 20, 28)), (0.58, (255, 34, 40)),
            (0.82, (255, 120, 108)), (1.0, (255, 246, 240))]


def thermal(t):
    t = min(1.0, max(0.0, float(t)))
    for (a, ca), (b, cb) in zip(_THERMAL, _THERMAL[1:]):
        if t <= b:
            k = (t - a) / (b - a)
            return tuple(int(x + (y - x) * k) for x, y in zip(ca, cb))
    return _THERMAL[-1][1]


def scale(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


# ───────────────────────── фон ─────────────────────────

def _noise(w, h, cells, octaves, seed):
    """Гладкий шум 0..1 (float32, h×w): случайная сетка, растянутая bicubic-ом. Считается в 1/4 разрешения."""
    from PIL import Image
    rng = np.random.default_rng(seed)
    k = 8                                           # дымка гладкая: считаем в 1/8 разрешения
    lw, lh = max(2, w // k), max(2, h // k)
    total = np.zeros((lh, lw), np.float32)
    amp, norm = 1.0, 0.0
    for o in range(octaves):
        gx = cells * 2 ** o
        gy = max(2, int(gx * h / w))
        grid = rng.random((gy, gx), dtype=np.float32)
        total += amp * np.asarray(Image.fromarray(grid, "F").resize((lw, lh), Image.BICUBIC), np.float32)
        norm += amp
        amp *= 0.5
    total /= norm
    big = Image.fromarray(total, "F").resize((w, h), Image.BICUBIC)
    return np.clip(np.asarray(big, np.float32), 0.0, 1.0)


def background(w, h, seed=1):
    """Чёрная плёнка с мягкой дымкой: тёмно-красные размытые пятна. RGB-картинка Pillow."""
    from PIL import Image
    w, h = int(w), int(h)
    n1 = _noise(w, h, 3, 3, seed)
    n2 = _noise(w, h, 5, 2, seed + 7)
    haze_a = np.clip((n1 - 0.55) * 2.6, 0, 1) ** 1.8
    haze_r = np.clip((n2 - 0.62) * 3.0, 0, 1) ** 2.2
    out = np.empty((h, w, 3), np.uint8)
    for c in range(3):
        ch = BG[c] + haze_a * (12, 1, 3)[c] + haze_r * (30, 2, 6)[c]
        out[..., c] = np.clip(ch, 0, 255)
    return Image.fromarray(out, "RGB")


# ───────────────────────── вектор ─────────────────────────

def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c[:3])


def circle_pts(x, y, r, n=14):
    return [(x + math.cos(2 * math.pi * i / n) * r, y + math.sin(2 * math.pi * i / n) * r) for i in range(n)]


class Vec:
    """Список тонких фигур в окне (x0, y0, w, h) холста. Координаты глобальные, как на карточке.
    Рисуется как «свет» на чёрном и потом складывается с карточкой режимом screen."""

    def __init__(self, x0, y0, w, h):
        self.x0, self.y0, self.w, self.h = int(x0), int(y0), int(w), int(h)
        self.items = []

    def path(self, pts, color, width=2.0, op=1.0):
        self.items.append(("l", list(pts), color, float(width), float(op)))

    def line(self, x0, y0, x1, y1, color, width=2.0, op=1.0):
        self.path([(x0, y0), (x1, y1)], color, width, op)

    def poly(self, pts, color, op=1.0):
        self.items.append(("p", list(pts), color, 0.0, float(op)))

    def dot(self, x, y, r, color, op=1.0):
        self.poly(circle_pts(x, y, r, 10 if r < 6 else 18), color, op)

    def arc(self, cx, cy, r, a0, a1, color, width=4.0, op=1.0, step=2.0):
        """Дуга по часовой от верха: углы в градусах, 0 = вверх."""
        n = max(2, int(abs(a1 - a0) / step) + 1)
        pts = []
        for i in range(n):
            a = math.radians(a0 + (a1 - a0) * i / (n - 1))
            pts.append((cx + math.sin(a) * r, cy - math.cos(a) * r))
        self.path(pts, color, width, op)

    def svg(self):
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                 f'viewBox="0 0 {self.w} {self.h}">']
        for kind, pts, col, wd, op in self.items:
            d = "M" + "L".join(f"{x - self.x0:.1f},{y - self.y0:.1f}" for x, y in pts)
            if kind == "l":
                parts.append(f'<path d="{d}" fill="none" stroke="{_hex(col)}" stroke-width="{wd:.1f}" '
                             f'stroke-linecap="round" stroke-linejoin="round" stroke-opacity="{op:.2f}"/>')
            else:
                parts.append(f'<path d="{d}Z" fill="{_hex(col)}" fill-opacity="{op:.2f}"/>')
        parts.append("</svg>")
        return "".join(parts)

    def render(self):
        """RGB-слой на чёрном. CairoSVG, а если его нет, то Pillow по тому же списку фигур."""
        from PIL import Image
        if not self.items:
            return Image.new("RGB", (self.w, self.h), (0, 0, 0))
        try:
            import cairosvg
            buf = io.BytesIO()
            cairosvg.svg2png(bytestring=self.svg().encode("utf-8"), write_to=buf,
                             output_width=self.w, output_height=self.h)
            buf.seek(0)
            rgba = Image.open(buf).convert("RGBA")
            out = Image.new("RGB", (self.w, self.h), (0, 0, 0))
            out.paste(rgba.convert("RGB"), (0, 0), rgba.split()[3])
            return out
        except Exception:
            return self._fallback()

    def _fallback(self):
        from PIL import Image, ImageDraw
        k = 2
        big = Image.new("RGB", (self.w * k, self.h * k), (0, 0, 0))
        dr = ImageDraw.Draw(big, "RGBA")
        for kind, pts, col, wd, op in self.items:
            P = [((x - self.x0) * k, (y - self.y0) * k) for x, y in pts]
            fill = tuple(int(v) for v in col[:3]) + (int(255 * op),)
            if kind == "l":
                dr.line(P, fill=fill, width=max(1, int(round(wd * k))), joint="curve")
            else:
                dr.polygon(P, fill=fill)
        return big.resize((self.w, self.h), Image.LANCZOS)


def crown(vec, cx, cy, r0, r1, rnd, count=120, up_only=False, color=None, op=1.0):
    """Лучи-корона как на референсе: тонкие линии из одной точки, длина случайная, часть синих и янтарных.
    up_only: только верхняя половина (корона над головой). color: один цвет вместо красного."""
    lo, hi = (-88, 88) if up_only else (0, 360)
    for _ in range(count):
        a = rnd.uniform(lo, hi)
        length = r0 + (r1 - r0) * rnd.random() ** 0.7
        sa, ca = math.sin(math.radians(a)), -math.cos(math.radians(a))
        pick = rnd.random()
        col = color or (ICE if pick < 0.07 else (AMBER if pick < 0.10 else CRIMSON))
        wd = rnd.choice((1.0, 1.0, 1.5, 2.0))
        o = rnd.uniform(0.35, 0.95) * op
        r_in = r0 + rnd.random() * (r1 - r0) * 0.25
        vec.line(cx + sa * r_in, cy + ca * r_in, cx + sa * length, cy + ca * length, col, wd, o)
    for k in range(4):                                             # тонкие кольца и точки на них
        rr = r0 + (r1 - r0) * (0.18 + 0.22 * k)
        vec.arc(cx, cy, rr, lo - 5, hi + 5, color or CRIMSON, 1.0, 0.35 * op)
        for _ in range(14):
            a = math.radians(rnd.uniform(lo, hi))
            vec.dot(cx + math.sin(a) * rr, cy - math.cos(a) * rr, rnd.choice((1.5, 2.0, 2.6)),
                    ICE if rnd.random() < 0.15 else (color or PALE), 0.7 * op)


# ───────────────────────── постобработка ─────────────────────────

def _glitch(a, boxes, rnd, bands):
    """Сдвиги тонких полос строк с расщеплением цвета. Полосы ложатся только на свободные от текста и
    графиков строки, поэтому надписи и данные не страдают."""
    h = a.shape[0]
    busy = np.zeros(h + 40, bool)
    for x0, y0, x1, y1 in boxes:
        busy[max(0, int(y0) - 6):int(y1) + 7] = True
    done = 0
    for _ in range(bands * 12):
        if done >= bands:
            break
        bh = rnd.randint(2, 20)
        y0 = rnd.randint(0, max(0, h - bh - 1))
        if busy[y0:y0 + bh + 6].any():
            continue
        dx = rnd.choice((-1, 1)) * rnd.randint(12, 80)
        seg = a[y0:y0 + bh].copy()
        out = np.roll(seg, dx, axis=1)
        out[..., 0] = np.maximum(out[..., 0], np.roll(seg[..., 0], dx + rnd.randint(6, 20), axis=1))  # красный «призрак», голубой не появляется
        a[y0:y0 + bh] = out
        busy[max(0, y0 - 3):y0 + bh + 3] = True
        done += 1
    return a


def post(im, boxes, seed=1, bands=7, bloom=0.12):
    """Глитч-полосы, красная аберрация, строчная развёртка, виньетка, зерно. Размытия нет: картинка резкая. → PIL RGB."""
    from PIL import Image, ImageFilter
    rnd = random.Random(seed)
    a = np.array(im.convert("RGB"), dtype=np.uint8)
    h, w, _ = a.shape
    if bands:
        a = _glitch(a, boxes, rnd, bands)
    f = a.astype(np.float32)
    if bloom:                                                       # необязательное свечение, по умолчанию выключено
        small = Image.fromarray(a).resize((max(2, w // 4), max(2, h // 4)), Image.BOX)
        s_ = np.asarray(small, np.float32)
        s_ = np.clip((s_ - 80.0) / 175.0, 0.0, 1.0) * s_
        blur = Image.fromarray(s_.astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
        f += np.asarray(blur.resize((w, h), Image.BILINEAR), np.float32) * bloom
    rows = 1.0 - 0.10 * (np.arange(h) % 3 == 0)                    # строчная развёртка
    f *= rows[:, None, None]
    yy = np.abs(np.linspace(-1, 1, h, dtype=np.float32))[:, None]
    xx = np.abs(np.linspace(-1, 1, w, dtype=np.float32))[None, :]
    f *= (1.0 - 0.16 * (xx ** 2 + yy ** 2 * 0.35))[..., None]
    rng = np.random.default_rng(seed)                              # зерно, ступенчатое: PNG остаётся лёгким
    gh, gw = h // 2 + 1, w // 2 + 1
    g = np.round(rng.normal(0.0, 1.0, (gh, gw)).astype(np.float32) * 1.0) * 3.0
    g = np.repeat(np.repeat(g, 2, 0), 2, 1)[:h, :w]
    f += g[..., None]
    return Image.fromarray(np.clip(f, 0, 255).astype(np.uint8), "RGB")
