"""Орнаменты карточек статистики: череп, рогатая сущность, пентаграмма, сигил, стрельчатая рама.

Всё рисуется Pillow с четырёхкратным запасом и сжимается обратно, поэтому линии гладкие без cairosvg.
Функции отдают маски «L» (белое = чернила): цвет им даёт тот, кто рисует карточку. Так один и тот же знак
может быть красной линией на фоне, белой гравюрой на портрете или тёмной заливкой под текстом.
Модуль ничего не знает про данные и Telegram.
"""
import functools
import math
import threading
from collections import OrderedDict

K = 4                                     # запас по разрешению

_MEMO_MAX = 96                            # масок в кэше на всё приложение (большие вроде сигила весят до ~2 МБ)
_MEMO = OrderedDict()
_MEMO_LOCK = threading.Lock()


def _clone(v):
    """Независимая копия результата: маски PIL копируются, tuple/list/dict обходятся рекурсивно."""
    if hasattr(v, "copy") and hasattr(v, "getbbox"):
        return v.copy()
    if isinstance(v, tuple):
        return tuple(_clone(x) for x in v)
    if isinstance(v, list):
        return [_clone(x) for x in v]
    if isinstance(v, dict):
        return {k: _clone(x) for k, x in v.items()}
    return v


def _memo(fn):
    """Орнамент зависит только от своих аргументов (seed-ы заданы явно), а рисуется с 4-кратным запасом и сжимается
    LANCZOS: это самая дорогая часть карточек. Считаем один раз, отдаём копии: результат тот же до пикселя."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        key = (fn.__name__, args, tuple(sorted(kwargs.items())))
        try:
            hash(key)
        except TypeError:
            return fn(*args, **kwargs)                       # нехэшируемый аргумент: без кэша
        with _MEMO_LOCK:
            hit = _MEMO.get(key)
            if hit is not None:
                _MEMO.move_to_end(key)
        if hit is None:
            hit = fn(*args, **kwargs)
            with _MEMO_LOCK:
                _MEMO[key] = hit
                while len(_MEMO) > _MEMO_MAX:
                    _MEMO.popitem(last=False)
        return _clone(hit)
    return wrapper


# ───────────────────────── геометрия ─────────────────────────

def _smooth(pts, n=10):
    """Замкнутая гладкая кривая через точки (Catmull-Rom)."""
    out = []
    m = len(pts)
    for i in range(m):
        p0, p1, p2, p3 = pts[(i - 1) % m], pts[i], pts[(i + 1) % m], pts[(i + 2) % m]
        for j in range(n):
            t = j / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[a]) + (-p0[a] + p2[a]) * t + (2 * p0[a] - 5 * p1[a] + 4 * p2[a] - p3[a]) * t2
                                    + (-p0[a] + 3 * p1[a] - 3 * p2[a] + p3[a]) * t3) for a in (0, 1)))
    return out


def _bez(p0, p1, p2, n=18):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in (i / n for i in range(n + 1))]


def _mirror(right):
    """Правая половина (сверху вниз) → замкнутый контур, левая половина зеркальная."""
    left = [(-x, y) for x, y in reversed(right[1:-1])]
    return right + left


class _Pen:
    """Холст-маска с единичными координатами: центр (0, 0), ±1 = полразмера."""

    def __init__(self, w, h, sx, sy, cx, cy, line):
        from PIL import Image, ImageDraw
        self.w, self.h = int(w), int(h)
        self.im = Image.new("L", (self.w * K, self.h * K), 0)
        self.d = ImageDraw.Draw(self.im)
        self.sx, self.sy, self.cx, self.cy = sx * K, sy * K, cx * K, cy * K
        self.lw = max(1, int(round(line * K)))

    def P(self, pt):
        return (self.cx + pt[0] * self.sx, self.cy + pt[1] * self.sy)

    def poly(self, pts, fill=255):
        self.d.polygon([self.P(p) for p in pts], fill=fill)

    def stroke(self, pts, closed=False, width=None, fill=255):
        q = [self.P(p) for p in pts]
        if closed:
            q = q + [q[0]]
        self.d.line(q, fill=fill, width=width or self.lw, joint="curve")
        r = (width or self.lw) / 2                                   # круглые концы
        for x, y in (q[0], q[-1]):
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def circle(self, c, r, fill=None, outline=255, width=None):
        x, y = self.P(c)
        rr = r * self.sx
        self.d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=fill, outline=outline,
                       width=(width or self.lw) if outline is not None else 0)

    def done(self):
        from PIL import Image
        return self.im.resize((self.w, self.h), Image.LANCZOS)


# ───────────────────────── пентаграмма ─────────────────────────

def star_points(cx, cy, r, inverted=True, rot=0.0):
    """Пять вершин звезды. inverted=True: два луча вверх, один вниз (перевёрнутая)."""
    base = math.pi / 2 if inverted else -math.pi / 2
    return [(cx + math.cos(base + rot + i * 2 * math.pi / 5) * r,
             cy + math.sin(base + rot + i * 2 * math.pi / 5) * r) for i in range(5)]


@_memo
def pentagram(d, line=1.6, inverted=True, ring=True, double=False):
    """Пентаграмма в круге, маска d×d."""
    d = int(d)
    p = _Pen(d, d, d / 2, d / 2, d / 2, d / 2, line)
    r = 0.94 if ring else 0.98
    if ring:
        p.circle((0, 0), 0.96)
        if double:
            p.circle((0, 0), 0.86, width=max(1, int(p.lw / K * 0.6 * K)))
    v = star_points(0, 0, r * (0.86 if ring and double else 0.96 if ring else 1.0), inverted)
    p.stroke([v[0], v[2], v[4], v[1], v[3]], closed=True)
    return p.done()


# ───────────────────────── череп ─────────────────────────

_SKULL_R = [(0.0, -1.0), (0.44, -0.96), (0.76, -0.74), (0.88, -0.36), (0.83, 0.06), (0.70, 0.30), (0.67, 0.50),
            (0.53, 0.60), (0.49, 0.74), (0.44, 0.92), (0.22, 1.0), (0.0, 1.02)]


@_memo
def skull(w, line=1.8, jaw=True):
    """Череп анфас: возвращает (контур, полости). Размер w по ширине, высота примерно 1.12·w."""
    w = int(w)
    h = int(w * 1.12)
    s = w / 1.9
    out = _Pen(w, h, s * 0.95, s, w / 2, h * 0.49, line)
    cav = _Pen(w, h, s * 0.95, s, w / 2, h * 0.49, line)
    outline = _smooth(_mirror(_SKULL_R), 8)
    out.stroke(outline, closed=True)
    cav.poly(outline, 40)                                            # слабая подложка: череп чуть темнее фона
    for sg in (-1, 1):                                               # глазницы: округлые, скошены вниз наружу
        eye = _smooth([(sg * 0.12, -0.10), (sg * 0.34, -0.20), (sg * 0.58, -0.10), (sg * 0.60, 0.12),
                       (sg * 0.46, 0.30), (sg * 0.24, 0.28), (sg * 0.12, 0.10)], 6)
        cav.poly(eye, 255)
        out.stroke(eye, closed=True)
    nose = _smooth([(0.0, 0.20), (-0.10, 0.46), (-0.04, 0.44), (0.0, 0.50), (0.04, 0.44), (0.10, 0.46)], 4)
    cav.poly(nose, 255)
    out.stroke(nose, closed=True, width=max(1, int(out.lw * 0.8)))
    if jaw:
        y0, y1 = 0.70, 0.96
        out.stroke([(-0.42, y0), (0.42, y0)], width=max(1, int(out.lw * 0.8)))
        for i in range(-3, 4):                                       # зубы: тонкие вертикали
            x = i * 0.12
            if abs(x) < 0.43:
                out.stroke([(x, y0), (x * 0.96, y1 - 0.02 * abs(i))], width=max(1, int(out.lw * 0.7)))
        out.stroke([(-0.40, y1 - 0.02), (-0.2, 1.0), (0.2, 1.0), (0.4, y1 - 0.02)], width=max(1, int(out.lw * 0.8)))
    out.stroke([(-0.64, 0.42), (-0.54, 0.54)], width=max(1, int(out.lw * 0.7)))       # скулы
    out.stroke([(0.64, 0.42), (0.54, 0.54)], width=max(1, int(out.lw * 0.7)))
    return out.done(), cav.done()


# ───────────────────────── рогатый череп с третьим глазом ─────────────────────────

_RAM_R = [(0.0, -0.80), (0.30, -0.76), (0.52, -0.58), (0.60, -0.30), (0.57, -0.02), (0.68, 0.20), (0.62, 0.42),
          (0.42, 0.52), (0.35, 0.68), (0.32, 0.86), (0.0, 0.90)]


def _horn(sg, steps=44):
    """Бараний рог: спираль закручивается вверх, наружу и вниз. → (внешняя кромка, внутренняя кромка, рёбра)."""
    cx, cy = sg * 0.98, -0.40
    outer, inner, ribs = [], [], []
    for i in range(steps + 1):
        f = i / steps
        phi = math.radians(180 + 270 * f)
        r = 0.52 * math.exp(-1.18 * f)
        t = 0.30 * (1 - f) ** 0.85 + 0.018
        ca, sa = math.cos(phi), math.sin(phi)
        outer.append((cx + sg * (r + t / 2) * ca, cy + (r + t / 2) * sa))
        inner.append((cx + sg * (r - t / 2) * ca, cy + (r - t / 2) * sa))
        if i % 3 == 1 and 0.06 < f < 0.9:                                       # поперечные рёбра рога
            k = 0.18
            ribs.append(((cx + sg * (r - t / 2 + t * 0.05) * ca, cy + (r - t / 2 + t * 0.05) * sa),
                         (cx + sg * (r + t / 2 - t * k) * math.cos(phi + 0.10), cy + (r + t / 2 - t * k) * math.sin(phi + 0.10))))
    return outer, inner, ribs


@_memo
def ram_skull(w, line=1.6):
    """Рогатый череп анфас с третьим глазом, клыками и серповидными бивнями (по гравюре-референсу).
    Возвращает словарь масок w×h: fill (силуэт, заливка костью), cut (чёрные впадины), outline (внешний контур),
    detail (внутренние штрихи: рёбра рогов, зубы, трещины, точки), glow (третий глаз и зрачки). Высота ≈ 0.78·w."""
    w = int(w)
    h = int(w * 0.76)
    s = w / 3.0
    kw = dict(w=w, h=h, sx=s, sy=s, cx=w / 2, cy=h * 0.55, line=line)
    P = {n: _Pen(**kw) for n in ("fill", "cut", "outline", "detail", "glow")}
    thin = max(1, int(P["detail"].lw * 0.7))
    face = _smooth(_mirror(_RAM_R), 8)
    P["fill"].poly(face)
    P["outline"].stroke(face, closed=True)
    for sg in (-1, 1):
        outer, inner, ribs = _horn(sg)
        band = outer + inner[::-1]
        P["fill"].poly(band)
        P["outline"].stroke(band)                                                  # основание рога не обводим
        for a_, b_ in ribs:
            P["detail"].stroke([a_, b_], width=thin)
        eye = _smooth([(sg * 0.10, -0.12), (sg * 0.30, -0.20), (sg * 0.50, -0.08), (sg * 0.52, 0.14), (sg * 0.38, 0.28),
                       (sg * 0.18, 0.26), (sg * 0.10, 0.08)], 6)                 # глазницы: широкие, скошенные
        P["cut"].poly(eye)
        P["detail"].stroke(eye, closed=True, width=thin)
        tusk = _bez((sg * 0.66, 0.30), (sg * 1.10, 0.28), (sg * 1.18, 0.62), 12)  # серповидный бивень у скулы
        tusk2 = _bez((sg * 1.18, 0.62), (sg * 0.98, 0.50), (sg * 0.66, 0.46), 12)
        P["fill"].poly(tusk + tusk2)
        P["outline"].stroke(tusk + tusk2[:-3], width=thin)
        for k in range(4):                                                         # крапчатая фактура скулы
            x, y = sg * (0.44 + 0.07 * k), 0.40 + 0.03 * (k % 2)
            P["detail"].circle((x, y), 0.012, fill=255, outline=None)
        P["detail"].stroke([(sg * 0.46, -0.44), (sg * 0.40, -0.34), (sg * 0.44, -0.28)], width=thin)   # трещины
        fang = _bez((sg * 0.20, 0.70), (sg * 0.24, 0.84), (sg * 0.19, 1.00), 8)
        fang += _bez((sg * 0.19, 1.00), (sg * 0.15, 0.84), (sg * 0.10, 0.70), 8)
        P["fill"].poly(fang)
        P["outline"].stroke(fang, closed=True, width=thin)
    nose = _smooth([(0.0, 0.14), (-0.13, 0.42), (-0.05, 0.40), (0.0, 0.48), (0.05, 0.40), (0.13, 0.42)], 5)
    P["cut"].poly(nose)
    P["detail"].stroke(nose, closed=True, width=thin)
    P["detail"].stroke([(-0.20, 0.70), (0.20, 0.70)], width=thin)                    # зубы
    for i in range(-3, 4):
        x = i * 0.058
        if abs(x) < 0.19:
            P["detail"].stroke([(x, 0.70), (x * 1.02, 0.84 - 0.01 * abs(i))], width=thin)
    eye = _bez((-0.14, -0.50), (0.0, -0.64), (0.14, -0.50), 10) + _bez((0.14, -0.50), (0.0, -0.38), (-0.14, -0.50), 10)
    P["detail"].stroke(eye, closed=True, width=thin)                                 # третий глаз
    P["glow"].circle((0, -0.50), 0.055, fill=255, outline=None)
    P["detail"].stroke([(0, -0.36), (0, -0.24)], width=thin)
    return {k: v.done() for k, v in P.items()}


@_memo
def horned(w, line=1.6):
    """Контур рогатого черепа линиями (без заливки): (линии, свечение третьего глаза). Для фона и мелких знаков."""
    from PIL import ImageChops
    m = ram_skull(w, line)
    return ImageChops.lighter(m["outline"], m["detail"]), m["glow"]


# ───────────────────────── сигил ─────────────────────────

@_memo
def sigil(d, line=1.6):
    """Большой круг-сигил: тройное кольцо, часовые засечки, пентаграмма, малые окружности в вершинах. Маска d×d."""
    d = int(d)
    p = _Pen(d, d, d / 2, d / 2, d / 2, d / 2, line)
    thin = max(1, int(p.lw / K * 0.6 * K))
    p.circle((0, 0), 0.98)
    p.circle((0, 0), 0.92, width=thin)
    p.circle((0, 0), 0.70, width=thin)
    for i in range(72):                                              # засечки между кольцами
        a = math.radians(i * 5)
        r1 = 0.92 if i % 6 else 0.86
        p.stroke([(math.sin(a) * 0.98, -math.cos(a) * 0.98), (math.sin(a) * r1, -math.cos(a) * r1)],
                 width=thin if i % 6 else p.lw)
    v = star_points(0, 0, 0.70, True)
    p.stroke([v[0], v[2], v[4], v[1], v[3]], closed=True)
    for x, y in v:                                                   # малые кольца в вершинах и ромбы между ними
        p.circle((x * 1.0, y * 1.0), 0.05, width=thin)
    for i in range(5):
        a = math.pi / 2 + math.pi / 5 + i * 2 * math.pi / 5
        x, y = math.cos(a) * 0.82, math.sin(a) * 0.82
        p.poly([(x, y - 0.045), (x + 0.03, y), (x, y + 0.045), (x - 0.03, y)])
    p.circle((0, 0), 0.22, width=thin)
    out = p.done()
    from PIL import ImageChops
    for i in range(20):                                              # руны в кольце между окружностями 0.70 и 0.92
        a = math.radians(i * 18 + 9)
        g = glyph(max(12, int(d * 0.058)), 100 + i, max(1.0, line * 0.8))
        x = int(d / 2 + math.sin(a) * d / 2 * 0.81 - g.width / 2)
        y = int(d / 2 - math.cos(a) * d / 2 * 0.81 - g.height / 2)
        rot = g.rotate(-i * 18 - 9, resample=2, expand=False)
        piece = out.crop((x, y, x + g.width, y + g.height))
        out.paste(ImageChops.lighter(piece, rot), (x, y))
    lev = cross(max(14, int(d * 0.17)), max(1.0, line * 0.9), leviathan=True)           # лавиафанов крест в центре
    out.paste(ImageChops.lighter(out.crop((int(d / 2 - lev.width / 2), int(d / 2 - lev.height / 2),
                                           int(d / 2 - lev.width / 2) + lev.width, int(d / 2 - lev.height / 2) + lev.height)), lev),
              (int(d / 2 - lev.width / 2), int(d / 2 - lev.height / 2)))
    return out


# ───────────────────────── стрельчатая рама ─────────────────────────

@_memo
def lancet(w, h, inset=0, k=3):
    """Маска стрельчатого окна w×h: равносторонняя арка сверху, прямые стены вниз. inset: отступ внутрь."""
    from PIL import Image, ImageChops, ImageDraw
    w, h, k = int(w), int(h), int(k)
    i = float(inset)
    x0, x1 = i, w - i
    wi = x1 - x0
    ya = i + wi * math.sin(math.radians(60))                          # линия пят
    m1 = Image.new("L", (w * k, h * k), 0)
    m2 = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(m1).ellipse(((x1 - wi) * k, (ya - wi) * k, (x1 + wi) * k, (ya + wi) * k), fill=255)
    ImageDraw.Draw(m2).ellipse(((x0 - wi) * k, (ya - wi) * k, (x0 + wi) * k, (ya + wi) * k), fill=255)
    m = ImageChops.multiply(m1, m2)
    d = ImageDraw.Draw(m)
    d.rectangle((0, int(ya * k) + 1, w * k, h * k), fill=0)
    d.rectangle((int(x0 * k), int(ya * k), int(x1 * k), int((h - i) * k)), fill=255)
    return m.resize((w, h), Image.LANCZOS)


def ring_between(outer, inner):
    """Кольцо между двумя масками (outer минус inner)."""
    from PIL import ImageChops
    return ImageChops.subtract(outer, inner)


def tint(mask, color, op=1.0):
    """Маска → RGBA заданного цвета."""
    from PIL import Image
    a = mask.point(lambda v: int(v * op))
    out = Image.new("RGBA", mask.size, tuple(color[:3]) + (0,))
    out.putalpha(a)
    return out


@_memo
def diamond(d, color, op=1.0):
    from PIL import Image, ImageDraw
    d = int(d)
    big = Image.new("L", (d * K, d * K), 0)
    ImageDraw.Draw(big).polygon([(d * K / 2, 0), (d * K - 1, d * K / 2), (d * K / 2, d * K - 1), (0, d * K / 2)], fill=255)
    return tint(big.resize((d, d), Image.LANCZOS), color, op)


# ───────────────────────── вензели, терновник, розы ─────────────────────────

def _leaf(p, x, y, ang, size, width=None):
    """Лист аканта: миндалина с жилкой. ang в радианах, 0 = вправо."""
    ca, sa = math.cos(ang), math.sin(ang)

    def R(u, v):
        return (x + (u * ca - v * sa) * size, y + (u * sa + v * ca) * size)
    side = _bez(R(0, 0), R(0.45, -0.46), R(1.0, 0.0), 10)
    back = _bez(R(1.0, 0.0), R(0.50, 0.30), R(0, 0), 10)
    p.stroke(side + back[1:], width=width)
    p.stroke([R(0.05, 0.0), R(0.78, -0.02)], width=max(1, int((width or p.lw) * 0.6)))


def _flame(p, x, y, ang, length, curl, wid, lw):
    """Изогнутый лист-язык: от основания идёт по дуге, ширина растёт и сходит на острие. Жилка по центру,
    боковые насечки: так режут вензели на гравюре."""
    n = 26
    cx_, cy_ = [x], [y]
    th = ang
    for i in range(n):
        t = i / n
        th += curl / n
        cx_.append(cx_[-1] + math.cos(th) * length / n)
        cy_.append(cy_[-1] + math.sin(th) * length / n)
    left, right = [], []
    for i in range(n + 1):
        t = i / n
        wd = wid * (math.sin(math.pi * min(1.0, t * 1.08)) ** 0.75) * (1 - 0.25 * t)
        j = min(i, n - 1)
        dx, dy = cx_[j + 1] - cx_[j], cy_[j + 1] - cy_[j]
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L
        left.append((cx_[i] + nx * wd, cy_[i] + ny * wd))
        right.append((cx_[i] - nx * wd, cy_[i] - ny * wd))
    p.stroke(left + right[::-1], closed=True, width=lw)
    p.stroke(list(zip(cx_[1:-2], cy_[1:-2])), width=max(1, int(lw * 0.6)))
    for i in range(4, n - 3, 4) if wid > 0.06 else ():                            # насечки к краям
        p.stroke([(cx_[i], cy_[i]), left[i + 1]], width=max(1, int(lw * 0.5)))
        p.stroke([(cx_[i], cy_[i]), right[i + 1]], width=max(1, int(lw * 0.5)))


@_memo
def crown(w, line=1.4, spire=True):
    """Барочный венец над стрельчатой рамой: ланцетный шпиль с язычком пламени, две дуги-плеча и веер изогнутых
    листьев с каждой стороны (по гравюре-референсу). Маска w×h, h ≈ 0.62·w. Основание шпиля у нижнего края."""
    w = int(w)
    h = int(w * 0.62)
    s = w / 2.2
    p = _Pen(w, h, s, s, w / 2, h - 0.12 * s, line)
    thin = max(1, int(p.lw * 0.65))
    for k, (hw_, top_) in enumerate(((0.26, -1.02), (0.17, -0.92)) if spire else ()):   # шпиль: два вложенных ланцета
        lw_ = p.lw if k == 0 else thin
        left = _bez((-hw_, 0.0), (-hw_, -0.55), (0.0, top_), 18)
        right = _bez((0.0, top_), (hw_, -0.55), (hw_, 0.0), 18)
        p.stroke(left + right[1:], width=lw_)
    flame = _bez((0.0, -0.30), (-0.07, -0.55), (0.0, -0.80), 10) + _bez((0.0, -0.80), (0.07, -0.55), (0.0, -0.30), 10)
    p.stroke(flame, closed=True, width=thin)
    for sg in (-1, 1):
        outer = _bez((sg * 0.26, -0.58), (sg * 0.74, -0.74), (sg * 0.92, -0.20), 26)          # дуги-плечи
        inner = _bez((sg * 0.26, -0.40), (sg * 0.66, -0.52), (sg * 0.80, -0.14), 26)
        p.stroke(outer)
        p.stroke(inner, width=thin)
        for idx, (t, ln, wd) in enumerate(((0.10, 0.62, 0.062), (0.38, 0.56, 0.058), (0.68, 0.46, 0.052))):
            ax, ay = outer[int(t * 26)]
            ang = -math.pi / 2 + sg * (0.10 + 0.55 * t)
            _flame(p, ax, ay, ang, ln, sg * (0.9 + 0.3 * idx), wd + 0.01, p.lw if idx == 0 else thin)
        _flame(p, sg * 0.30, -0.36, -math.pi / 2 + sg * 0.10, 0.50, sg * 1.2, 0.045, thin)    # язычок у шпиля
    p.stroke([(-0.32, 0.0), (0.32, 0.0)], width=thin)
    for x in (-0.18, 0.0, 0.18):
        p.circle((x, 0.0), 0.022, fill=255, outline=None)
    return p.done()


@_memo
def rose(d, line=1.3):
    """Роза сверху: тугая спираль в центре и три кольца лепестков-чашечек. Маска d×d."""
    d = int(d)
    p = _Pen(d, d, d / 2, d / 2, d / 2, d / 2, line)
    pts = []
    for i in range(70):
        a = i * 0.36
        pts.append((math.cos(a) * (0.03 + 0.0021 * i * i / 4.0) * 0.7, math.sin(a) * (0.03 + 0.0021 * i * i / 4.0) * 0.7))
    p.stroke(pts, width=max(1, int(p.lw * 0.8)))
    for r, n, off in ((0.60, 6, 0.1), (0.44, 5, 0.65), (0.30, 4, 1.15)):
        for k in range(n):
            a0 = off + k * 2 * math.pi / n
            span = 2 * math.pi / n * 1.28
            arc = []
            for i in range(17):
                t = i / 16
                rr = r * (1 + 0.20 * math.sin(math.pi * t)) * (1 - 0.05 * t)
                arc.append((math.cos(a0 + span * t) * rr, math.sin(a0 + span * t) * rr))
            p.stroke(arc)
            a1 = a0 + span
            p.stroke([arc[-1], (math.cos(a1 + 0.12) * r * 0.74, math.sin(a1 + 0.12) * r * 0.74)],
                     width=max(1, int(p.lw * 0.7)))
    return p.done()


@_memo
def thorn_vine(w, h, seed=0, line=1.4, thorns=True):
    """Терновая лоза: плавная волна с шипами через равные промежутки и парой листьев. Маска w×h, лоза идёт сверху вниз."""
    import random
    rnd = random.Random(seed)
    w, h = int(w), int(h)
    p = _Pen(w, h, w / 2, w / 2, w / 2, 0, line)
    n = 70
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append((math.sin(t * math.pi * 3.2 + seed) * 0.5, t * h / (w / 2)))
    p.stroke(pts)
    for i in range(4, n - 2, 6):
        x, y = pts[i]
        dx, dy = pts[i + 1][0] - x, pts[i + 1][1] - y
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L
        sg = 1 if (i // 6) % 2 else -1
        if thorns:
            p.stroke([(x, y), (x + sg * nx * 0.16 + dx / L * 0.05, y + sg * ny * 0.16 + dy / L * 0.05)],
                     width=max(1, int(p.lw * 1.3)))
        if i % 18 == 4:
            _leaf(p, x, y, math.atan2(sg * ny, sg * nx) + 0.2, 0.34, width=max(1, int(p.lw * 0.8)))
    return p.done()


# ───────────────────────── руны и кресты ─────────────────────────

@_memo
def glyph(d, seed, line=1.4):
    """Выдуманный знак вроде тех, что пишут вокруг сигила: 2–4 штриха и точка на сетке 3×4. Маска d×d."""
    import random
    rnd = random.Random(seed)
    d = int(d)
    p = _Pen(d, d, d / 2, d / 2, d / 2, d / 2, line)
    gx = (-0.42, 0.0, 0.42)
    gy = (-0.62, -0.20, 0.20, 0.62)
    nodes = [(x, y) for x in gx for y in gy]
    cur = rnd.choice(nodes)
    for _ in range(rnd.randint(2, 4)):
        nxt = rnd.choice([q for q in nodes if q != cur and (abs(q[0] - cur[0]) < 0.9)])
        p.stroke([cur, nxt])
        cur = nxt if rnd.random() < 0.7 else rnd.choice(nodes)
    p.circle((rnd.choice(gx), rnd.choice((-0.9, 0.9))), 0.05, fill=255, outline=None)
    return p.done()


@_memo
def cross(d, line=1.6, inverted=False, leviathan=False):
    """Крест. inverted: перевёрнутый (длинная часть вверх, перекладина снизу). leviathan: двойная перекладина над знаком ∞."""
    d = int(d)
    p = _Pen(d, d, d / 2, d / 2, d / 2, d / 2, line)
    if leviathan:
        p.stroke([(0, -0.92), (0, 0.40)])
        p.stroke([(-0.30, -0.62), (0.30, -0.62)])
        p.stroke([(-0.20, -0.36), (0.20, -0.36)])
        inf = []
        for i in range(41):
            t = i / 40 * 2 * math.pi
            inf.append((0.46 * math.sin(t), 0.66 + 0.20 * math.sin(2 * t) * 0.9))
        p.stroke(inf, closed=True)
        return p.done()
    top, bot = (-0.92, 0.92)
    bar = 0.30 if not inverted else -0.30
    p.stroke([(0, top), (0, bot)])
    p.stroke([(-0.40, bar), (0.40, bar)])
    return p.done()


def grit(mask, amount=0.25, seed=1, scale=3):
    """Печатная зернистость: мелкие пропуски и крошка вдоль краёв, как на оттиске. amount 0..1, масштаб в пикселях."""
    import numpy as np
    from PIL import Image
    a = np.asarray(mask, np.float32) / 255.0
    h, w = a.shape
    rng = np.random.default_rng(seed)
    n = rng.random((h // scale + 2, w // scale + 2)).astype(np.float32)
    n = np.asarray(Image.fromarray((n * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR), np.float32) / 255.0
    keep = (n > amount * 0.9).astype(np.float32)
    dust = (rng.random((h, w)) > 1 - amount * 0.02).astype(np.float32)
    edge = np.clip(a * 0 + 0, 0, 1)
    out = a * (0.35 + 0.65 * keep)
    return Image.fromarray(np.clip(out * 255, 0, 255).astype(np.uint8), "L")


def dotted(mask, period=6, duty=0.5):
    """Превращает сплошное кольцо в пунктир-«гравировку»: нарезка диагональными штрихами."""
    import numpy as np
    from PIL import Image
    a = np.asarray(mask, np.float32)
    h, w = a.shape
    yy, xx = np.mgrid[0:h, 0:w]
    keep = (((xx + yy) % period) < period * duty).astype(np.float32)
    return Image.fromarray((a * keep).astype(np.uint8), "L")
