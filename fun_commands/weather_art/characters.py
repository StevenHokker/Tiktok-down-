"""Герои погоды и мелкие значки (капли, снежинки, искры) — только <path> с кривыми Безье.

Герой рисуется в «долях героя» (центр (0, 0), размер 1.0) через Frame: масштаб и наклон уже в точках.
Часть героя светится (солнце, луна, молния): эти детали уходят в слой свечения, остальное — в передний план.
"""
import math

from .svgkit import (INK, WHITE, Frame, Pen, blob, lerp, n, smooth)

CLOUD_COL = {                             # заливка, тень, блик
    "partly": ((252, 253, 255), (188, 206, 238), (255, 255, 255)),
    "cloudy": ((208, 216, 234), (150, 164, 196), (236, 240, 250)),
    "fog": ((226, 232, 240), (172, 182, 200), (250, 252, 255)),
    "rain": ((160, 178, 212), (108, 128, 176), (204, 216, 240)),
    "snow": ((240, 247, 255), (176, 200, 232), (255, 255, 255)),
    "thunder": ((122, 102, 170), (78, 62, 124), (160, 142, 206)),
}
MOUTH = (110, 26, 52)
PINK = (255, 116, 140)
CHEEK = (255, 126, 150)


# ───────────── формы ─────────────

_CLOUD = [  # шаблон облака в долях, центр (0, 0): M, затем C/Q сегменты (контрольные точки + конец)
    ("M", (-0.27, 0.17)),
    ("C", (-0.36, 0.17), (-0.39, 0.00), (-0.31, -0.03)),
    ("C", (-0.34, -0.14), (-0.21, -0.21), (-0.12, -0.15)),
    ("C", (-0.11, -0.32), (0.14, -0.34), (0.17, -0.14)),
    ("C", (0.27, -0.18), (0.37, -0.04), (0.30, 0.05)),
    ("C", (0.41, 0.07), (0.39, 0.17), (0.28, 0.17)),
    ("Q", (0.00, 0.205), (-0.27, 0.17)),
]


def cloud_d(fr, x=0.0, y=0.0, s=1.0, rnd=None, jit=0.0):
    """Облако: шесть кривых Безье с лёгкой «ручной» кривизной (jit добавляет асимметрию каждому облаку)."""
    pen = Pen(fr)

    def pt(p):
        j = (rnd.uniform(-jit, jit), rnd.uniform(-jit, jit)) if rnd and jit else (0, 0)
        return x + (p[0] + j[0]) * s, y + (p[1] + j[1]) * s
    for seg in _CLOUD:
        pts = [pt(p) for p in seg[1:]]
        if seg[0] == "M":
            pen.m(*pts[0])
        elif seg[0] == "C":
            pen.c(*pts[0], *pts[1], *pts[2])
        else:
            pen.q(*pts[0], *pts[1])
    return pen.z().d()


def rrect_d(x0, y0, x1, y1, r, fr):
    """Скруглённый прямоугольник из Q-кривых (прямоугольные примитивы под запретом)."""
    return (Pen(fr).m(x0 + r, y0).l(x1 - r, y0).q(x1, y0, x1, y0 + r).l(x1, y1 - r).q(x1, y1, x1 - r, y1)
            .l(x0 + r, y1).q(x0, y1, x0, y1 - r).l(x0, y0 + r).q(x0, y0, x0 + r, y0).z().d())


def arc_pts(x, y, rx, ry, a0, a1, k=8):
    return [(x + rx * math.cos(math.radians(a0 + (a1 - a0) * i / k)),
             y + ry * math.sin(math.radians(a0 + (a1 - a0) * i / k))) for i in range(k + 1)]


def drop_d(cx, cy, r, fr):
    """Капля: острая вершина и круглое пузо, четыре кубические кривые."""
    k = 0.5523
    cy2 = cy + 0.15 * r
    return (Pen(fr).m(cx, cy - 2 * r).c(cx + 0.2 * r, cy - 1.2 * r, cx + r, cy - 0.5 * r, cx + r, cy2)
            .c(cx + r, cy2 + k * r, cx + k * r, cy2 + r, cx, cy2 + r)
            .c(cx - k * r, cy2 + r, cx - r, cy2 + k * r, cx - r, cy2)
            .c(cx - r, cy - 0.5 * r, cx - 0.2 * r, cy - 1.2 * r, cx, cy - 2 * r).z().d())


def draw_drop(doc, fr, cx, cy, r, ow, fill=(96, 184, 255)):
    doc.path(drop_d(cx, cy, r, fr), fill=fill, stroke=INK, sw=ow)
    px, py = fr(cx - r * 0.45, cy + r * 0.05)
    doc.path(blob(px, py, fr.len(r) * 0.24, pts=6), fill=WHITE)


def draw_flake(doc, fr, cx, cy, r, ow):
    for w, col in ((ow * 2.6, INK), (ow, WHITE)):
        pen = Pen(fr)
        for i in range(3):
            a = math.radians(i * 60 + 15)
            pen.m(cx - r * math.cos(a), cy - r * math.sin(a)).l(cx + r * math.cos(a), cy + r * math.sin(a))
        doc.path(pen.d(), stroke=col, sw=w)
    px, py = fr(cx, cy)
    doc.path(blob(px, py, fr.len(r) * 0.22, pts=6), fill=WHITE)


def spark_d(cx, cy, r, fr=None, tw=0.16):
    """Четырёхлучевая искра с вогнутыми боками (Q через почти-центр)."""
    fr = fr or Frame()
    pen = Pen(fr).m(cx, cy - r)
    for (ex, ey) in ((cx + r, cy), (cx, cy + r), (cx - r, cy), (cx, cy - r)):
        pen.q(cx + (ex - cx) * tw + (cy - cy) * 0, cy + (ey - cy) * tw, ex, ey)
    return pen.z().d()


def bolt_d(cx, cy, s, fr):
    pts = [(0.10, -0.50), (-0.25, 0.08), (-0.02, 0.08), (-0.16, 0.55), (0.28, -0.12), (0.04, -0.12), (0.20, -0.50)]
    pen = Pen(fr)
    for i, (x, y) in enumerate(pts):
        (pen.m if i == 0 else pen.l)(cx + x * s, cy + y * s)
    return pen.z().d()


# ───────────── лицо ─────────────

class Face:
    """Мелкие части лица в кадре героя; lw — толщина линий в пикселях."""

    def __init__(self, doc, fr):
        self.doc, self.fr = doc, fr
        self.lw = max(2.0, fr.s * 0.028)

    def blob_(self, x, y, rx, ry, fill, outline=True, rnd=None):
        X, Y = self.fr(x, y)
        d = blob(X, Y, self.fr.len(rx), self.fr.len(ry), rnd=rnd)
        self.doc.path(d, fill=fill, stroke=INK if outline else None, sw=self.lw)

    def eye(self, x, y, r, look=(0, 0), lid=None):
        self.blob_(x, y, r, r * 1.18, WHITE)
        px, py = x + look[0] * r * 0.35, y + look[1] * r * 0.35
        self.blob_(px, py, r * 0.58, r * 0.7, INK, outline=False)
        self.blob_(px - r * 0.2, py - r * 0.25, r * 0.2, r * 0.2, WHITE, outline=False)
        if lid:
            d = (Pen(self.fr).m(x - r * 1.12, y + r * 0.02).c(x - r * 1.2, y - r * 1.7, x + r * 1.2, y - r * 1.7,
                                                                 x + r * 1.12, y + r * 0.02).z().d())
            self.doc.path(d, fill=lid)
            self.line([(x - r * 1.1, y + r * 0.02), (x + r * 1.1, y + r * 0.02)], self.lw * 1.2)

    def line(self, pts, w=None, color=INK):
        pen = Pen(self.fr)
        if len(pts) == 2:
            (a, b), (c, d) = pts
            pen.m(a, b).q((a + c) / 2, (b + d) / 2 - 0.004, c, d)
        else:
            self.doc.path(smooth(pts, self.fr, closed=False), stroke=color, sw=w or self.lw)
            return
        self.doc.path(pen.d(), stroke=color, sw=w or self.lw)

    def arc(self, x, y, rx, ry, a0, a1, w=None, color=INK):
        self.doc.path(smooth(arc_pts(x, y, rx, ry, a0, a1, 6), self.fr, closed=False), stroke=color, sw=w or self.lw)

    def mouth_open(self, x, y, rx, ry, tongue=True):
        d = (Pen(self.fr).m(x - rx, y).c(x - rx * 0.95, y + ry * 1.45, x + rx * 0.95, y + ry * 1.45, x + rx, y)
             .q(x, y - ry * 0.18, x - rx, y).z().d())
        self.doc.path(d, fill=MOUTH, stroke=INK, sw=self.lw * 1.1)
        if tongue:
            self.doc.clipped(d, lambda: self.blob_(x, y + ry * 0.78, rx * 0.4, ry * 0.36, PINK, outline=False))

    def cheek(self, x, y, rx, ry=None):
        self.blob_(x, y, rx, ry or rx * 0.7, CHEEK, outline=False)

    def zzz(self, x, y, size):
        px, py = self.fr(x, y)
        self.doc.text(px, py, "z", self.fr.len(size), fill=WHITE, stroke=max(2, self.fr.s * 0.014))


# ───────────── солнце и луна ─────────────

def sun_rays_d(x, y, R, fr, n_sp=10):
    pen = Pen(fr)
    for i in range(n_sp):
        a = 2 * math.pi * i / n_sp - math.pi / 2
        da = math.pi / n_sp
        tip = (x + math.cos(a) * R * 1.72, y + math.sin(a) * R * 1.72)
        v0 = (x + math.cos(a - da) * R * 1.2, y + math.sin(a - da) * R * 1.2)
        c0 = (x + math.cos(a - da * 0.3) * R * 1.32, y + math.sin(a - da * 0.3) * R * 1.32)
        c1 = (x + math.cos(a + da * 0.3) * R * 1.32, y + math.sin(a + da * 0.3) * R * 1.32)
        if i == 0:
            pen.m(*v0)
        pen.q(*c0, *tip)
        v1 = (x + math.cos(a + da) * R * 1.2, y + math.sin(a + da) * R * 1.2)
        pen.q(*c1, *v1)
    return pen.z().d()


def draw_sun(doc, fr, x, y, R, rnd, face=True, o=None):
    o = o or max(3.5, fr.s * 0.034)
    doc.toon(sun_rays_d(x, y, R, fr), (255, 160, 40), shade=(240, 112, 30), o=o)
    X, Y = fr(x, y)
    disc = blob(X, Y, fr.len(R), fr.len(R), rnd=rnd, jit=0.012, pts=10)
    doc.toon(disc, (255, 222, 64), shade=(255, 176, 44), light=(255, 246, 170), o=o)
    if not face:
        return
    f = Face(doc, fr)
    ly = y - 0.12 * R
    for sx in (-1, 1):
        cx = x + sx * 0.46 * R
        doc.path(rrect_d(cx - 0.38 * R, ly - 0.26 * R, cx + 0.38 * R, ly + 0.30 * R, 0.16 * R, fr), fill=INK)
        glint = (Pen(fr).m(cx - 0.12 * R, ly - 0.2 * R).q(cx - 0.04 * R, ly - 0.24 * R, cx + 0.04 * R, ly - 0.2 * R)
                 .q(cx - 0.05 * R, ly - 0.02 * R, cx - 0.14 * R, ly + 0.16 * R).q(cx - 0.22 * R, ly + 0.18 * R, cx - 0.30 * R, ly + 0.16 * R)
                 .q(cx - 0.20 * R, ly - 0.02 * R, cx - 0.12 * R, ly - 0.2 * R).z().d())
        doc.path(glint, fill=WHITE)
        f.line([(x + sx * 0.84 * R, ly - 0.1 * R), (x + sx * 1.0 * R, ly - 0.2 * R)], f.lw * 1.3)
    f.line([(x - 0.1 * R, ly - 0.1 * R), (x + 0.1 * R, ly - 0.1 * R)], f.lw * 1.7)
    f.mouth_open(x, y + 0.34 * R, 0.4 * R, 0.36 * R)
    for sx in (-1, 1):
        f.cheek(x + sx * 0.72 * R, y + 0.3 * R, 0.15 * R)


def crescent_d(x, y, R, fr, off=(0.55, -0.38), r_in=0.88):
    """Полумесяц: внешняя дуга минус внутренняя, точки на двух кругах, склеенные через smooth()."""
    ix, iy, ir = x + off[0] * R, y + off[1] * R, r_in * R
    outer = []
    for k in range(0, 360, 10):
        px, py = x + R * math.cos(math.radians(k)), y + R * math.sin(math.radians(k))
        if math.hypot(px - ix, py - iy) > ir:
            outer.append((k, px, py))
    inner = []
    for k in range(0, 360, 10):
        px, py = ix + ir * math.cos(math.radians(k)), iy + ir * math.sin(math.radians(k))
        if math.hypot(px - x, py - y) < R:
            inner.append((k, px, py))
    if not outer or not inner:
        return blob(*fr(x, y), fr.len(R), fr.len(R))
    # внешняя дуга идёт по возрастанию угла (с учётом разрыва), внутренняя — обратно
    ks = [k for k, _, _ in outer]
    start = next((i for i in range(len(ks)) if (ks[i] - 10) % 360 not in ks), 0)
    outer = outer[start:] + outer[:start]
    iks = [k for k, _, _ in inner]
    istart = next((i for i in range(len(iks)) if (iks[i] - 10) % 360 not in iks), 0)
    inner = inner[istart:] + inner[:istart]
    pts = [(px, py) for _, px, py in outer] + [(px, py) for _, px, py in reversed(inner)]
    return smooth(pts, fr, closed=True)


def draw_moon(doc, fr, x, y, R, rnd, face=True, o=None):
    o = o or max(3.5, fr.s * 0.034)
    doc.toon(crescent_d(x, y, R, fr), (255, 238, 140), shade=(240, 196, 92), light=(255, 250, 200), o=o)
    if not face:
        return
    f = Face(doc, fr)
    ex, ey = x - 0.52 * R, y - 0.1 * R
    f.arc(ex, ey, 0.18 * R, 0.1 * R, 15, 165, f.lw * 1.3)
    f.line([(ex - 0.2 * R, ey + 0.05 * R), (ex - 0.3 * R, ey)], f.lw)
    f.cheek(x - 0.66 * R, y + 0.2 * R, 0.15 * R)
    f.arc(x - 0.48 * R, y + 0.42 * R, 0.13 * R, 0.08 * R, 20, 160, f.lw * 1.2)
    f.zzz(x + 0.45 * R, y - 0.25 * R, 0.5 * R)
    f.zzz(x + 0.82 * R, y - 0.62 * R, 0.32 * R)


# ───────────── облачные герои ─────────────

def draw_cloud(doc, fr, x, y, s, fill, shade, light, rnd, o=None, jit=0.008):
    o = o or max(3.5, fr.s * 0.034)
    d = cloud_d(fr, x, y, s, rnd, jit)
    doc.toon(d, fill, shade=shade, light=light, o=o)
    return d


def draw_hero(cat, night, fg, glow, fr, rnd, small=False):
    """Герой погоды в кадре fr. Светящиеся части (солнце, луна, молния) рисуются в doc glow, остальное — в fg."""
    glow = glow or fg
    o = max(3.5, fr.s * 0.034)
    if cat == "clear":
        (draw_moon if night else draw_sun)(glow, fr, 0, 0, 0.30 if night else 0.27, rnd, o=o)
        return
    fill, shade, light = CLOUD_COL[cat]
    cx, cy = 0.0, (0.04 if cat == "partly" else -0.08)
    if cat == "partly":
        (draw_moon if night else draw_sun)(glow, fr, -0.2, -0.2, 0.19 if night else 0.15, rnd, face=False, o=o)
    if cat == "cloudy":
        draw_cloud(fg, fr, 0.22, -0.2, 0.55, (226, 232, 244), (170, 182, 208), None, rnd, o=o)
    if cat == "thunder":
        bolt = bolt_d(0.12, 0.24, 0.34, fr)
        glow.toon(bolt, (255, 224, 60), shade=(255, 170, 40), o=o * 0.5)
        if glow is not fg:
            fg.path(bolt, fill=(255, 224, 60), stroke=INK, sw=o)
    draw_cloud(fg, fr, cx, cy, 1.0, fill, shade, light, rnd, o=o)
    f = Face(fg, fr)
    ex, ey, my, e = 0.115, cy - 0.03, cy + 0.075, 0.052
    u = fr.s
    if cat == "partly":
        for sx in (-1, 1):
            f.eye(sx * ex, ey, e, look=(-1, -0.6))
        f.mouth_open(0, my - 0.01, 0.065, 0.06)
        for sx in (-1, 1):
            f.cheek(sx * 0.2, my - 0.02, 0.03)
    elif cat == "cloudy":
        for sx in (-1, 1):
            f.eye(sx * ex, ey, e, look=(1, 0.2), lid=fill)
        f.line([(-0.06, my), (0.06, my - 0.014)], f.lw * 1.2)
    elif cat == "fog":
        for sx in (-1, 1):
            f.arc(sx * ex, ey, 0.05, 0.035, 20, 160, f.lw * 1.3)
        f.blob_(0, my + 0.005, 0.024, 0.03, MOUTH)
        f.zzz(0.3, cy - 0.2, 0.13)
        for i, (dx, wd) in enumerate(((-0.05, 0.62), (0.07, 0.5), (-0.02, 0.56))):
            yy = 0.12 + i * 0.075
            fg.path(rrect_d(dx - wd / 2, yy, dx + wd / 2, yy + 0.04, 0.02, fr), fill=(240, 244, 250), stroke=INK, sw=f.lw)
    elif cat == "rain":
        for sx in (-1, 1):
            f.eye(sx * ex, ey, e, look=(0, -0.9))
            f.line([(sx * (ex + 0.07), ey - 0.085), (sx * (ex - 0.05), ey - 0.12)], f.lw * 1.2)
        f.arc(0, my + 0.045, 0.06, 0.04, 200, 340, f.lw * 1.3)
        for sx in (-1, 1):
            draw_drop(fg, fr, sx * (ex + 0.015), ey + 0.1, 0.016, max(2, f.lw * 0.7))
        drops = ((-0.16, 0.27), (0.0, 0.36), (0.15, 0.27)) if small else \
            ((-0.2, 0.28), (-0.07, 0.38), (0.08, 0.27), (0.2, 0.37), (-0.13, 0.5), (0.02, 0.5), (0.14, 0.5))
        for x, y in drops:
            draw_drop(fg, fr, x, y, 0.04 if small else 0.032, max(2, f.lw * 0.8))
    elif cat == "snow":
        for sx in (-1, 1):
            f.arc(sx * ex, ey + 0.015, 0.05, 0.04, 200, 340, f.lw * 1.3)
        f.mouth_open(0, my - 0.01, 0.06, 0.055)
        for sx in (-1, 1):
            f.cheek(sx * 0.19, my - 0.005, 0.035)
        hy = cy - 0.12
        dome = Pen(fr).m(-0.17, hy).c(-0.19, hy - 0.26, 0.19, hy - 0.26, 0.17, hy).q(0, hy + 0.025, -0.17, hy).z().d()
        fg.toon(dome, (255, 86, 96), shade=(214, 52, 78), light=(255, 150, 150), o=o * 0.55)
        fg.toon(rrect_d(-0.19, cy - 0.153, 0.19, cy - 0.097, 0.03, fr), WHITE, shade=(206, 222, 244), o=o * 0.55)
        px, py = fr(0, cy - 0.305)
        fg.toon(blob(px, py, fr.len(0.05), fr.len(0.05), rnd=rnd, jit=0.1, pts=7), WHITE, shade=(206, 222, 244), o=o * 0.5)
        flakes = ((-0.17, 0.27, 0.06), (0.0, 0.35, 0.065), (0.16, 0.27, 0.06)) if small else \
            ((-0.2, 0.28, 0.045), (-0.05, 0.36, 0.05), (0.1, 0.27, 0.045), (0.22, 0.37, 0.045),
             (-0.14, 0.5, 0.04), (0.04, 0.5, 0.045), (0.17, 0.5, 0.035))
        for x, y, r in flakes:
            draw_flake(fg, fr, x, y, r, max(2, f.lw * 0.6))
    elif cat == "thunder":
        for sx in (-1, 1):
            f.eye(sx * ex, ey, e * 0.9, look=(0, 0.3))
            f.line([(sx * (ex + 0.07), ey - 0.12), (sx * (ex - 0.06), ey - 0.065)], f.lw * 1.6)
        teeth = Pen(fr).m(-0.075, my).q(0, my - 0.012, 0.075, my)
        for i in range(1, 6):
            teeth.l(0.075 - i * 0.025, my + (0.045 if i % 2 == 0 else 0.0))
        fg.path(teeth.z().d(), fill=WHITE, stroke=INK, sw=f.lw)
        for sx in (-1, 1):
            f.cheek(sx * 0.2, my - 0.02, 0.03)
