"""Мультяшный инструментарий на Pillow: контур, тень, блик, сплайны, шрифт.

Рисуем в «единицах» (например, 0..100), а холст внутри увеличен в k раз и в конце
уменьшается: края получаются гладкими. Каждая деталь (`part`) получает тёмный контур,
мягкую тень с одной стороны и тонкий блик с другой, как в мультфильмах.
"""
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

OUT = (46, 32, 58)
WHITE = (255, 255, 255)

_HERE = Path(__file__).resolve().parent
_FONT_FILES = [
    _HERE / "fonts" / "ComicRelief-Bold.ttf",       # свой шрифт лежит рядом: везде одинаково
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    Path("/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    Path("/data/data/com.termux/files/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    Path("/system/fonts/Roboto-Bold.ttf"),
    Path("/system/fonts/DroidSans-Bold.ttf"),
]
_fonts = {}


def font(size):
    size = int(size)
    if size in _fonts:
        return _fonts[size]
    found = None
    for path in _FONT_FILES:
        try:
            if path.exists():
                found = ImageFont.truetype(str(path), size)
                break
        except Exception:
            found = None
    if found is None:
        try:
            found = ImageFont.load_default(size)
        except TypeError:
            found = ImageFont.load_default()
    _fonts[size] = found
    return found


# ───────────── цвета ─────────────

def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a[:3], b[:3]))


def dark(c, t=0.28):
    return mix(c, (40, 14, 72), t)


def light(c, t=0.35):
    return mix(c, (255, 255, 255), t)


# ───────────── кривые ─────────────

def spline(pts, closed=True, n=12):
    """Гладкая кривая Катмулла-Рома через точки."""
    m = len(pts)
    out = []
    rng = range(m) if closed else range(m - 1)
    for i in rng:
        p0 = pts[(i - 1) % m] if (closed or i > 0) else pts[0]
        p1 = pts[i]
        p2 = pts[(i + 1) % m]
        p3 = pts[(i + 2) % m] if (closed or i + 2 < m) else pts[-1]
        for j in range(n):
            t = j / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[a]) + (-p0[a] + p2[a]) * t + (2 * p0[a] - 5 * p1[a] + 4 * p2[a] - p3[a]) * t2
                       + (-p0[a] + 3 * p1[a] - 3 * p2[a] + p3[a]) * t3) for a in (0, 1)))
    if not closed:
        out.append(pts[-1])
    return out


def arc_pts(cx, cy, rx, ry, a0, a1, n=24):
    """Точки дуги эллипса, углы в градусах (0 = вправо, 90 = вниз)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def egg_pts(cx, cy, a, b, n=72):
    return [(cx + a * math.sin(t) * (1 - 0.14 * math.cos(t)), cy - b * math.cos(t))
            for t in (2 * math.pi * i / n for i in range(n))]


_LUT = [0 if v < 5 else min(255, (v - 5) * 12) for v in range(256)]


def _dilate(mask, r):
    if r < 1:
        return mask
    return mask.filter(ImageFilter.GaussianBlur(r / 2.0)).point(_LUT)


# ───────────── перо ─────────────

class Pen:
    """Рисует фигуры в единицах холста. fill: число (маска) или цвет."""

    def __init__(self, draw, k, fill):
        self.d, self.k, self.fill = draw, k, fill

    def _p(self, pts):
        return [(x * self.k, y * self.k) for x, y in pts]

    def ell(self, cx, cy, rx, ry=None, fill=None):
        ry = rx if ry is None else ry
        k = self.k
        self.d.ellipse(((cx - rx) * k, (cy - ry) * k, (cx + rx) * k, (cy + ry) * k),
                       fill=self.fill if fill is None else fill)

    def poly(self, pts, fill=None):
        self.d.polygon(self._p(pts), fill=self.fill if fill is None else fill)

    def rrect(self, x0, y0, x1, y1, r, fill=None):
        k = self.k
        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        self.d.rounded_rectangle((x0 * k, y0 * k, x1 * k, y1 * k), r * k,
                                 fill=self.fill if fill is None else fill)

    def line(self, pts, w, fill=None, caps=True):
        fill = self.fill if fill is None else fill
        pp = self._p(pts)
        self.d.line(pp, fill=fill, width=max(1, int(w * self.k)), joint="curve")
        if caps:
            r = w * self.k / 2
            for x, y in (pp[0], pp[-1]):
                self.d.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def curve(self, pts, w, fill=None, closed=False):
        self.line(spline(pts, closed=closed), w, fill)

    def blob(self, pts, fill=None):
        self.poly(spline(pts), fill)


# ───────────── холст ─────────────

class Canvas:
    def __init__(self, w, h, k=3):
        self.w, self.h, self.k = w, h, k
        self.W, self.H = round(w * k), round(h * k)
        self.img = Image.new("RGBA", (self.W, self.H), OUT + (0,))

    # маска фигуры
    def mask(self, fn):
        m = Image.new("L", (self.W, self.H), 0)
        fn(Pen(ImageDraw.Draw(m), self.k, 255))
        return m

    def pen(self, color):
        if len(color) == 3:
            color = tuple(color) + (255,)
        return Pen(ImageDraw.Draw(self.img), self.k, color)

    def part(self, fn, fill, ow=1.3, shade=2.2, hl=1.0, shade_col=None):
        """Деталь: контур + заливка + тень снизу справа + блик сверху слева. Возвращает маску."""
        m = self.mask(fn)
        box = m.getbbox()
        if not box:
            return m
        pad = int(ow * self.k * 2 + 8)
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(self.W, box[2] + pad), min(self.H, box[3] + pad))
        sub = m.crop(box)
        at = box[:2]
        if ow > 0:
            self.img.paste(OUT + (255,), at, _dilate(sub, ow * self.k))
        self.img.paste(tuple(fill[:3]) + (255,), at, sub)
        if shade:
            d = max(1, int(shade * self.k))
            rim = ImageChops.subtract(sub, ImageChops.offset(sub, -int(d * 0.8), -d))
            self.img.paste(tuple(shade_col or dark(fill, 0.22))[:3] + (255,), at, rim)
        if hl:
            d = max(1, int(hl * self.k))
            rim = ImageChops.subtract(sub, ImageChops.offset(sub, d, d))
            self.img.paste(tuple(light(fill, 0.45)) + (255,), at, rim)
        return m

    def clip(self, mask, fn, color):
        """Раскрашивает внутри маски (полоски, пятна, узоры на теле)."""
        layer = Image.new("L", (self.W, self.H), 0)
        fn(Pen(ImageDraw.Draw(layer), self.k, 255))
        self.img.paste(tuple(color[:3]) + (255,), (0, 0), ImageChops.multiply(layer, mask))

    def glint(self, cx, cy, rx, ry=None, color=WHITE):
        self.pen(color).ell(cx, cy, rx, ry)

    def shadow(self, cx, cy, rx, ry, alpha=70):
        layer = Image.new("L", (self.W, self.H), 0)
        ImageDraw.Draw(layer).ellipse(((cx - rx) * self.k, (cy - ry) * self.k,
                                       (cx + rx) * self.k, (cy + ry) * self.k), fill=alpha)
        layer = layer.filter(ImageFilter.GaussianBlur(max(1, ry * self.k * 0.35)))
        self.img.paste((30, 20, 50, 255), (0, 0), layer)

    def result(self, size_w, size_h=None):
        size_w = int(size_w)
        size_h = int(size_h or size_w * self.h / self.w)
        if size_w and size_h and self.W % size_w == 0 and self.H % size_h == 0 and self.W // size_w == self.H // size_h > 1:
            return self.img.reduce(self.W // size_w)         # целое число раз: усреднение блоков, быстро и гладко
        return self.img.resize((size_w, size_h), Image.LANCZOS)
