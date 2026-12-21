"""Мультяшный инструментарий на Pillow: контур, тень, блик, сплайны, шрифт.

Рисуем в «единицах» (например, 0..100), а холст внутри увеличен в k раз и в конце
уменьшается: края получаются гладкими. Каждая деталь (`part`) получает тёмный контур,
мягкую тень с одной стороны и тонкий блик с другой, как в мультфильмах.
"""
import math
import random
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




def edge(fill, t=0.80):
    """Цвет контура: не один тёмный на всех, а тёмный оттенок самой заливки (меньше «векторной» жёсткости)."""
    return mix(fill, OUT, t)


def _shade_tone(fill):
    """Цвет тени: темнее и чуть холоднее заливки."""
    return mix(mix(fill, (60, 30, 96), 0.34), fill, 0.12)


def _glow_tone(fill):
    """Цвет света: теплее и светлее заливки."""
    return mix(fill, (255, 244, 222), 0.5)


_NOISE_N = 1024
_noise_base = None


def _noise(size, at):
    """Гауссов шум нужного размера. Генерируется один раз и режется по координатам детали:
    зерно получается непрерывным по холсту, а effect_noise на каждую деталь не зовётся.
    Крупным деталям (больше базиса) базис один раз вырастает до нужного размера, кратного 512."""
    global _noise_base, _NOISE_N
    w, h = size
    need = max(w, h)
    if need > _NOISE_N:
        _NOISE_N = -(-need // 512) * 512
        _noise_base = None
    if _noise_base is None:
        _noise_base = Image.effect_noise((_NOISE_N, _NOISE_N), 52)
    n = _noise_base.size[0]
    x = at[0] % (n - w + 1)
    y = at[1] % (n - h + 1)
    return _noise_base.crop((x, y, x + w, y + h))


def _over(img, color, at, mask):
    """img.paste(color, at, mask), но только по области, где маска не нулевая.
    Вне неё paste ничего не меняет (0 в маске = пиксель остаётся как был), так что результат тот же до бита,
    а цена paste пропорциональна площади: у заливки детали «подушка» под размытие в разы больше самой маски."""
    box = mask.getbbox()
    if box is None:
        return
    if box != (0, 0) + mask.size:
        mask = mask.crop(box)
        at = (at[0] + box[0], at[1] + box[1])
    img.paste(color, at, mask)


def _blur(img, r):
    """Гауссово размытие. Большие радиусы считаются на уменьшенной копии (в 2–4 раза быстрее,
    для мягких теней и бликов разницы на глаз нет); маленькие остаются точными."""
    if r < 6:
        return img.filter(ImageFilter.GaussianBlur(r))
    f = 2 if r < 14 else 4
    w, h = img.size
    small = img.resize((max(1, w // f), max(1, h // f)), Image.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(r / f))
    return small.resize((w, h), Image.BILINEAR)


_LUT = [0 if v < 5 else min(255, (v - 5) * 12) for v in range(256)]


def _dilate(mask, r):
    if r < 1:
        return mask
    return mask.filter(ImageFilter.GaussianBlur(r / 2.0)).point(_LUT)


def _dilate_box(mask, r):
    """То же, что _dilate, но считает только вокруг непустой части маски: (маска, смещение в исходной).
    У гауссова размытия ограниченный носитель (~3σ), а за запасом 4σ+6 пикселей в маске нули, так что внутри
    области результат совпадает с размытием всей картинки, а снаружи там и так 0 после порога _LUT."""
    if r < 1:
        return mask, (0, 0)
    box = mask.getbbox()
    if box is None:
        return mask, (0, 0)
    sigma = r / 2.0
    m = int(sigma * 4) + 6
    x0, y0 = max(0, box[0] - m), max(0, box[1] - m)
    x1, y1 = min(mask.width, box[2] + m), min(mask.height, box[3] + m)
    return mask.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(sigma)).point(_LUT), (x0, y0)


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
    def __init__(self, w, h, k=3, grain=0.0):
        self.w, self.h, self.k = w, h, k
        self.W, self.H = round(w * k), round(h * k)
        self.img = Image.new("RGBA", (self.W, self.H), OUT + (0,))
        self.grain = grain          # 0..1: зернистость заливки (бархат, шерсть, штукатурка)

    # маска фигуры
    def mask(self, fn):
        m = Image.new("L", (self.W, self.H), 0)
        fn(Pen(ImageDraw.Draw(m), self.k, 255))
        return m

    def pen(self, color):
        if len(color) == 3:
            color = tuple(color) + (255,)
        return Pen(ImageDraw.Draw(self.img), self.k, color)

    def part(self, fn, fill, ow=1.3, shade=2.2, hl=1.0, shade_col=None, tex=None, ink=None):
        """Деталь: цветной контур, заливка, мягкий объём (тень снизу справа, свет сверху слева),
        тонкий блик по кромке и, если нужно, зерно. Возвращает маску.

        shade и hl включают объём (0 = плоская деталь, как иконка); чем больше, тем он сильнее.
        tex: сила зерна (по умолчанию self.grain). ink: свой цвет контура.
        """
        m = self.mask(fn)
        box = m.getbbox()
        if not box:
            return m
        k = self.k
        bw, bh = box[2] - box[0], box[3] - box[1]
        rad = max(1.2, min(min(bw, bh) * 0.2, 11 * k))                 # радиус смягчения объёма в пикселях
        pad = int(ow * k * 2 + rad * 2.2 + 8)
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(self.W, box[2] + pad), min(self.H, box[3] + pad))
        sub = m.crop(box)
        at = box[:2]
        fill3 = tuple(fill[:3])
        if ow > 0:
            om, (ox, oy) = _dilate_box(sub, ow * k)
            _over(self.img, tuple(ink or edge(fill3)) + (255,), (at[0] + ox, at[1] + oy), om)
        _over(self.img, fill3 + (255,), at, sub)
        if shade or hl:
            d = max(1, int(rad * 0.55))
            if shade:
                moved = _blur(ImageChops.offset(sub, -d, -d), rad)
                soft = ImageChops.multiply(sub, ImageChops.invert(moved))
                a = min(0.9, 0.42 + shade * 0.085)
                _over(self.img, tuple(shade_col or _shade_tone(fill3))[:3] + (255,), at, soft.point(lambda v, a=a: int(min(255, v * a * 1.5))))
                # узкая жёсткая кромка тени: сохраняет «мультяшную» чёткость формы
                thin = max(1, int(shade * k * 0.32))
                rim = ImageChops.subtract(sub, ImageChops.offset(sub, -int(thin * 0.8), -thin))
                _over(self.img, tuple(shade_col or _shade_tone(fill3))[:3] + (150,), at, rim)
            if hl:
                moved = _blur(ImageChops.offset(sub, d, d), rad * 0.9)
                soft = ImageChops.multiply(sub, ImageChops.invert(moved))
                a = min(0.8, 0.22 + hl * 0.28)
                _over(self.img, _glow_tone(fill3) + (255,), at, soft.point(lambda v, a=a: int(min(255, v * a * 1.4))))
                dd = max(1, int(hl * k * 0.7))
                rim = ImageChops.subtract(sub, ImageChops.offset(sub, dd, dd))
                _over(self.img, light(fill3, 0.55) + (255,), at, rim.point(lambda v: int(v * 0.8)))
        g = self.grain if tex is None else tex
        if g > 0 and min(bw, bh) > 18 and min(fill3) < 236:
            noise = _noise(sub.size, at)
            dk = ImageChops.multiply(sub, noise.point(lambda v, g=g: int(max(0, v - 132) * 7 * g)))
            lt = ImageChops.multiply(sub, noise.point(lambda v, g=g: int(max(0, 124 - v) * 7 * g)))
            _over(self.img, _shade_tone(fill3) + (255,), at, dk.point(lambda v: v // 2))
            _over(self.img, light(fill3, 0.5) + (255,), at, lt.point(lambda v: v // 2))
        return m

    def _region(self, mask, margin=0):
        """Рамка (в пикселях), в которой что-то происходит: bbox маски плюс запас."""
        if mask is None:
            return (0, 0, self.W, self.H)
        box = mask.getbbox()
        if not box:
            return None
        m = int(margin)
        return (max(0, box[0] - m), max(0, box[1] - m), min(self.W, box[2] + m), min(self.H, box[3] + m))

    def soft(self, mask, fn, color, blur=2.0, alpha=1.0):
        """Мягкое пятно внутри маски: переливы цвета, живот, румянец, глянцевый блик."""
        r = max(0.5, blur * self.k)
        box = self._region(mask, r * 3)
        if box is None:
            return
        layer = Image.new("L", (self.W, self.H), 0)
        fn(Pen(ImageDraw.Draw(layer), self.k, 255))
        sub = _blur(layer.crop(box), r)
        if mask is not None:
            sub = ImageChops.multiply(sub, mask.crop(box))
        if alpha < 1.0:
            sub = sub.point(lambda v: int(v * alpha))
        _over(self.img, tuple(color[:3]) + (255,), box[:2], sub)

    def fur(self, mask, color, n=90, length=3.0, width=0.5, seed=1, bias=(0.0, 1.0), box=None):
        """Короткие штрихи шерсти внутри маски. bias: куда клонятся волоски (по умолчанию вниз)."""
        rnd = random.Random(seed)
        x0, y0, x1, y1 = box or tuple(v / self.k for v in (mask.getbbox() or (0, 0, 0, 0)))
        layer = Image.new("L", (self.W, self.H), 0)
        d = ImageDraw.Draw(layer)
        k = self.k
        for _ in range(n):
            x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
            a = math.atan2(bias[1], bias[0]) + rnd.uniform(-0.7, 0.7)
            ln = length * rnd.uniform(0.6, 1.2)
            mx, my = x + math.cos(a + 0.35) * ln * 0.55, y + math.sin(a + 0.35) * ln * 0.55
            d.line([(x * k, y * k), (mx * k, my * k), ((x + math.cos(a) * ln) * k, (y + math.sin(a) * ln) * k)],
                   fill=190, width=max(1, int(width * k)), joint="curve")
        box = self._region(mask)
        if box is None:
            return
        _over(self.img, tuple(color[:3]) + (255,), box[:2], ImageChops.multiply(layer.crop(box), mask.crop(box)))

    def blush(self, x, y, rx, ry, color, alpha=0.55, blur=0.35):
        """Мягкий румянец без контура."""
        k = self.k
        r = max(0.6, min(rx, ry) * blur * k)
        m = int(r * 3)
        x0, y0 = max(0, int((x - rx) * k) - m), max(0, int((y - ry) * k) - m)
        x1, y1 = min(self.W, int((x + rx) * k) + m), min(self.H, int((y + ry) * k) + m)
        if x1 <= x0 or y1 <= y0:
            return
        layer = Image.new("L", (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(layer).ellipse(((x - rx) * k - x0, (y - ry) * k - y0, (x + rx) * k - x0, (y + ry) * k - y0), fill=int(255 * alpha))
        layer = layer.filter(ImageFilter.GaussianBlur(r))
        self.img.paste(tuple(color[:3]) + (255,), (x0, y0), layer)

    def clip(self, mask, fn, color):
        """Раскрашивает внутри маски (полоски, пятна, узоры на теле)."""
        box = self._region(mask)
        if box is None:
            return
        layer = Image.new("L", (self.W, self.H), 0)
        fn(Pen(ImageDraw.Draw(layer), self.k, 255))
        _over(self.img, tuple(color[:3]) + (255,), box[:2], ImageChops.multiply(layer.crop(box), mask.crop(box)))

    def glint(self, cx, cy, rx, ry=None, color=WHITE):
        self.pen(color).ell(cx, cy, rx, ry)

    def shadow(self, cx, cy, rx, ry, alpha=70):
        k = self.k
        r = max(1, ry * k * 0.35)
        m = int(r * 3)
        x0, y0 = max(0, int((cx - rx) * k) - m), max(0, int((cy - ry) * k) - m)
        x1, y1 = min(self.W, int((cx + rx) * k) + m), min(self.H, int((cy + ry) * k) + m)
        if x1 <= x0 or y1 <= y0:
            return
        layer = Image.new("L", (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(layer).ellipse(((cx - rx) * k - x0, (cy - ry) * k - y0, (cx + rx) * k - x0, (cy + ry) * k - y0), fill=alpha)
        layer = layer.filter(ImageFilter.GaussianBlur(r))
        self.img.paste((30, 20, 50, 255), (x0, y0), layer)

    def result(self, size_w, size_h=None):
        size_w = int(size_w)
        size_h = int(size_h or size_w * self.h / self.w)
        if size_w and size_h and self.W % size_w == 0 and self.H % size_h == 0 and self.W // size_w == self.H // size_h > 1:
            return self.img.reduce(self.W // size_w)         # целое число раз: усреднение блоков, быстро и гладко
        return self.img.resize((size_w, size_h), Image.LANCZOS)
