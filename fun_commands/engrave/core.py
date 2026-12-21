"""Ядро гравюры: палитра, холст-сцена из SVG-путей и растеризация (CairoSVG или запасной Pillow-растеризатор).

Сцена хранит только геометрию: заливки и штрихи в виде SVG-путей (M, L, Q, Z). Никаких <filter>:
libcairo их ломает, поэтому вся сложность это сотни и тысячи мелких кривых Безье, посчитанных в Python.
Если cairosvg не поставлен, тот же самый SVG рисует маленький разборщик путей на Pillow.
"""
import functools
import io
import math
import random
import re

W = 1080

# ───────────────────────── палитра ─────────────────────────
BLACK = (5, 3, 3)            # #050303: холст, глухие подложки, вырезы
SEAL = (42, 6, 6)            # #2A0606: печати фона
CARMINE = (94, 17, 17)       # #5E1111: основная гравюра
CRIMSON = (143, 29, 29)      # #8F1D1D: свет гравюры, штриховка
BLOOD = (217, 38, 38)        # #D92626: акценты, только главное
BONE = (245, 230, 230)       # #F5E6E6: цифры и заголовки
ASH = (196, 154, 154)        # #C49A9A: подписи


def hx(c):
    return "#%02x%02x%02x" % tuple(c)


class Rng(random.Random):
    """random.Random с парой удобных методов гравёра."""

    def j(self, a):
        return self.uniform(-a, a)

    def chance(self, p):
        return self.random() < p

    def between(self, ab):
        return self.uniform(ab[0], ab[1])


# ───────────────────────── геометрия ─────────────────────────

def dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def catmull(pts, per=8, closed=False):
    """Кривая Катмулла-Рома через точки: гладкая линия по опорным точкам."""
    n = len(pts)
    if n < 3:
        return list(pts)
    out = []
    rng_ = range(n) if closed else range(n - 1)
    for i in rng_:
        p0 = pts[(i - 1) % n] if (closed or i > 0) else pts[0]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if (closed or i + 2 < n) else pts[-1]
        for k in range(per):
            t = k / per
            t2, t3 = t * t, t * t * t
            out.append((0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                               + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                        0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                               + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)))
    if not closed:
        out.append(pts[-1])
    return out


def resample(pts, step):
    """Точки вдоль ломаной через равные шаги."""
    out = [pts[0]]
    acc = 0.0
    for a, b in zip(pts, pts[1:]):
        d = dist(a, b)
        if d <= 0:
            continue
        pos = step - acc
        while pos <= d:
            out.append(lerp(a, b, pos / d))
            pos += step
        acc = (acc + d) % step if d < step - acc else d - (pos - step)
    if dist(out[-1], pts[-1]) > step * 0.3:
        out.append(pts[-1])
    return out


def normals(pts):
    """Единичные нормали (влево от направления обхода) в каждой точке ломаной."""
    n = len(pts)
    out = []
    for i in range(n):
        a = pts[max(0, i - 1)]
        b = pts[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        out.append((dy / L, -dx / L))
    return out


def poly_area(pts):
    s = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        s += x0 * y1 - x1 * y0
    return s / 2


def in_poly(x, y, poly):
    c = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            c = not c
        j = i
    return c


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def clip_line(p, q, poly):
    """Куски отрезка pq внутри многоугольника (чётно-нечётное правило). → [(a, b)]."""
    ts = [0.0, 1.0]
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ex, ey = b[0] - a[0], b[1] - a[1]
        den = dx * ey - dy * ex
        if abs(den) < 1e-9:
            continue
        t = ((a[0] - p[0]) * ey - (a[1] - p[1]) * ex) / den
        u = ((a[0] - p[0]) * dy - (a[1] - p[1]) * dx) / den
        if 0 < t < 1 and 0 <= u < 1:
            ts.append(t)
    ts.sort()
    out = []
    for t0, t1 in zip(ts, ts[1:]):
        if t1 - t0 < 1e-6:
            continue
        m = lerp(p, q, (t0 + t1) / 2)
        if in_poly(m[0], m[1], poly):
            out.append((lerp(p, q, t0), lerp(p, q, t1)))
    return out


# ───────────────────────── SVG-пути ─────────────────────────

def _f(v):
    return "%.1f" % v


def d_open(pts):
    """Открытая ломаная, сглаженная квадратичными кривыми Безье через середины звеньев."""
    n = len(pts)
    if n == 1:
        return "M%s %s" % (_f(pts[0][0]), _f(pts[0][1]))
    s = ["M%s %s" % (_f(pts[0][0]), _f(pts[0][1]))]
    if n == 2:
        s.append("L%s %s" % (_f(pts[1][0]), _f(pts[1][1])))
        return "".join(s)
    m = ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
    s.append("L%s %s" % (_f(m[0]), _f(m[1])))
    for i in range(1, n - 1):
        m = ((pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2)
        s.append("Q%s %s %s %s" % (_f(pts[i][0]), _f(pts[i][1]), _f(m[0]), _f(m[1])))
    s.append("L%s %s" % (_f(pts[-1][0]), _f(pts[-1][1])))
    return "".join(s)


def d_closed(pts, smooth=True):
    n = len(pts)
    if n < 3:
        return ""
    if not smooth:
        return "M" + "L".join("%s %s" % (_f(x), _f(y)) for x, y in pts) + "Z"
    mids = [((pts[i][0] + pts[(i + 1) % n][0]) / 2, (pts[i][1] + pts[(i + 1) % n][1]) / 2) for i in range(n)]
    s = ["M%s %s" % (_f(mids[-1][0]), _f(mids[-1][1]))]
    for i in range(n):
        s.append("Q%s %s %s %s" % (_f(pts[i][0]), _f(pts[i][1]), _f(mids[i][0]), _f(mids[i][1])))
    s.append("Z")
    return "".join(s)


def d_taper(left, right):
    """Заливной штрих с острыми кончиками: левая кромка вперёд, правая назад, обе по кривым Безье."""
    r = list(reversed(right))
    dl = d_open(left)
    dr = d_open(r)
    return dl + "L" + dr[1:] + "Z"


class Scene:
    """Список путей в порядке рисования + места под растровые портреты и тексты."""

    CHUNK = 140

    def __init__(self, w, h):
        self.w, self.h = int(w), int(h)
        self.items = []          # (ключ, d)
        self.photos = []         # (RGBA, x, y)
        self.count = 0

    # --- примитивы ---
    def fill_d(self, d, color, op=1.0):
        if d:
            self.items.append((("f", tuple(color), round(op, 2), 0), d))
            self.count += 1

    def fill(self, pts, color, op=1.0, smooth=True):
        self.fill_d(d_closed(pts, smooth), color, op)

    def stroke_d(self, d, color, width, op=1.0):
        if d:
            self.items.append((("s", tuple(color), round(op, 2), round(width, 1)), d))
            self.count += 1

    def line(self, pts, color, width, op=1.0, smooth=True):
        if len(pts) < 2:
            return
        self.stroke_d(d_open(pts) if smooth else "M" + "L".join("%s %s" % (_f(x), _f(y)) for x, y in pts),
                      color, width, op)

    def taper(self, pts, w, color, op=1.0, prof="lens", w1=None):
        """Штрих резца: линия вдоль pts, толщина w меняется по длине. prof: lens (острые концы, пузо),
        ramp (толстый старт, острый конец), blunt (почти ровный, острый конец)."""
        n = len(pts)
        if n < 2:
            return
        nr = normals(pts)
        left, right = [], []
        for i, ((x, y), (nx, ny)) in enumerate(zip(pts, nr)):
            t = i / (n - 1)
            if prof == "lens":
                k = math.sin(math.pi * t) ** 0.7
            elif prof == "ramp":
                k = (1 - t) ** 0.8 * (0.35 + 0.65 * min(1.0, t * 12 + 0.25))
            else:
                k = min(1.0, (1 - t) * 3.2) * min(1.0, 0.45 + t * 6)
            hw = max(0.18, (w if w1 is None else w + (w1 - w) * t) * k / 2)
            left.append((x + nx * hw, y + ny * hw))
            right.append((x - nx * hw, y - ny * hw))
        self.fill_d(d_taper(left, right), color, op)

    def dot(self, x, y, r, color, op=1.0):
        pts = [(x + r, y), (x, y + r * 0.9), (x - r, y), (x, y - r * 0.9)]
        self.fill(pts, color, op)

    # --- вывод ---
    def svg(self):
        out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
               % (self.w, self.h, self.w, self.h),
               '<rect width="%d" height="%d" fill="%s"/>' % (self.w, self.h, hx(BLACK))]
        i, n = 0, len(self.items)
        while i < n:
            key = self.items[i][0]
            j = i
            ds = []
            while j < n and self.items[j][0] == key and len(ds) < self.CHUNK:
                ds.append(self.items[j][1])
                j += 1
            kind, col, op, wd = key
            if kind == "f":
                out.append('<path d="%s" fill="%s"%s/>' % ("".join(ds), hx(col), "" if op >= 1 else ' fill-opacity="%s"' % op))
            else:
                out.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linecap="round" '
                           'stroke-linejoin="round"%s/>' % ("".join(ds), hx(col), wd, "" if op >= 1 else ' stroke-opacity="%s"' % op))
            i = j
        out.append("</svg>")
        return "".join(out)

    def render(self):
        """SVG → PIL RGB. CairoSVG, а если его нет, запасной разборщик на Pillow."""
        svg = self.svg()
        if "nan" in svg or "inf" in svg:
            svg = svg.replace("nan", "0").replace("inf", "0")
        try:
            import cairosvg
            from PIL import Image
            png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=self.w, output_height=self.h)
            return Image.open(io.BytesIO(png)).convert("RGB")
        except Exception:
            return raster_fallback(svg, self.w, self.h)


# ───────────────────────── запасная растеризация ─────────────────────────

_TOK = re.compile(r"([MLQZ])|(-?\d+(?:\.\d+)?)")
_PATH = re.compile(r"<path d=\"([^\"]*)\"([^>]*)/>")
_ATTR = re.compile(r"([a-z-]+)=\"([^\"]*)\"")


@functools.lru_cache(maxsize=8192)
def _parse_d(d):
    """Строка d (только M, L, Q, Z, абсолютные) → список ломаных; Безье режутся на отрезки.
    Результат кэшируется (одни и те же печати и трещины встречаются на каждой карточке), вызывающий его не меняет."""
    subs, cur = [], None
    toks = _TOK.findall(d)
    i, n = 0, len(toks)
    nums = lambda k: [float(toks[i + 1 + m][1]) for m in range(k)]  # noqa: E731
    pos = (0.0, 0.0)
    while i < n:
        cmd = toks[i][0]
        if cmd == "M":
            a = nums(2)
            cur = [(a[0], a[1])]
            subs.append(cur)
            pos = cur[0]
            i += 3
        elif cmd == "L":
            a = nums(2)
            pos = (a[0], a[1])
            cur.append(pos)
            i += 3
        elif cmd == "Q":
            a = nums(4)
            c, e = (a[0], a[1]), (a[2], a[3])
            L = dist(pos, c) + dist(c, e)
            steps = max(2, min(10, int(L / 5)))
            for k in range(1, steps + 1):
                t = k / steps
                cur.append(((1 - t) ** 2 * pos[0] + 2 * (1 - t) * t * c[0] + t * t * e[0],
                            (1 - t) ** 2 * pos[1] + 2 * (1 - t) * t * c[1] + t * t * e[1]))
            pos = e
            i += 5
        else:      # Z
            if cur:
                cur.append(cur[0])
                pos = cur[0]
            i += 1
    return subs


def raster_fallback(svg, w, h, ss=2):
    """Рисует тот же SVG через Pillow с двойной выборкой. Медленнее и грубее cairo, но карточка не падает."""
    from PIL import Image, ImageDraw
    big = Image.new("RGB", (w * ss, h * ss), BLACK)
    for m in _PATH.finditer(svg):
        attrs = dict(_ATTR.findall(m.group(2)))
        subs = _parse_d(m.group(1))
        if not subs:
            continue
        stroke = attrs.get("fill") == "none"
        col = attrs.get("stroke" if stroke else "fill", "#000000")
        rgb = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
        op = float(attrs.get("stroke-opacity" if stroke else "fill-opacity", 1))
        sw = float(attrs.get("stroke-width", 1)) * ss
        pts_all = [(x * ss, y * ss) for s in subs for x, y in s]
        x0, y0, x1, y1 = bbox(pts_all)
        pad = int(sw) + 2
        bx0, by0 = max(0, int(x0) - pad), max(0, int(y0) - pad)
        bx1, by1 = min(w * ss, int(x1) + pad + 1), min(h * ss, int(y1) + pad + 1)
        if bx1 <= bx0 or by1 <= by0:
            continue
        mask = Image.new("L", (bx1 - bx0, by1 - by0), 0)
        dr = ImageDraw.Draw(mask)
        for s in subs:
            pts = [(x * ss - bx0, y * ss - by0) for x, y in s]
            if stroke:
                if len(pts) > 1:
                    dr.line(pts, fill=255, width=max(1, int(round(sw))), joint="curve")
                    r = sw / 2
                    for q in (pts[0], pts[-1]):
                        dr.ellipse((q[0] - r, q[1] - r, q[0] + r, q[1] + r), fill=255)
            elif len(pts) > 2:
                dr.polygon(pts, fill=255)
        if op < 1:
            mask = mask.point(lambda v, o=op: int(v * o))
        big.paste(Image.new("RGB", mask.size, rgb), (bx0, by0), mask)
    return big.resize((w, h), Image.LANCZOS) if ss > 1 else big
