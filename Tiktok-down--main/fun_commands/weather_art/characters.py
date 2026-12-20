"""Герои погоды и мелкие значки (капли, снежинки, искры) — только <path> с кривыми Безье.

Герой рисуется в «долях героя» (центр (0, 0), размер 1.0) через Frame: масштаб и наклон уже в точках.
Часть героя светится (солнце, луна, молния): эти детали уходят в слой свечения, остальное — в передний план.
"""
import math

from .svgkit import INK, WHITE, Frame, Pen, blob, dot_d, lerp, n, smooth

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


def draw_drops(doc, fr, items, ow, fill=(96, 184, 255)):
    """Много капель одним <path> (контур + заливка) и одним — блики. items: [(cx, cy, r)]."""
    doc.path("".join(drop_d(cx, cy, r, fr) for cx, cy, r in items), fill=fill, stroke=INK, sw=ow)
    hl = []
    for cx, cy, r in items:
        px, py = fr(cx - r * 0.45, cy + r * 0.05)
        hl.append(blob(px, py, fr.len(r) * 0.24, pts=6))
    doc.path("".join(hl), fill=WHITE)


def draw_flakes(doc, fr, items, ow):
    """Много снежинок: чёрная обводка и белая сердцевина — по одному <path> на все. items: [(cx, cy, r)]."""
    pen, centers = Pen(fr), []
    for cx, cy, r in items:
        for i in range(3):
            a = math.radians(i * 60 + 15)
            pen.m(cx - r * math.cos(a), cy - r * math.sin(a)).l(cx + r * math.cos(a), cy + r * math.sin(a))
        px, py = fr(cx, cy)
        centers.append(blob(px, py, fr.len(r) * 0.22, pts=6))
    d = pen.d()
    doc.path(d, stroke=INK, sw=ow * 2.6)
    doc.path(d, stroke=WHITE, sw=ow)
    doc.path("".join(centers), fill=WHITE)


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
    """Мордочка. Глаза — чёрные «бобы» с двумя бликами (никаких белков), у каждого настроения свой глаз и рот.
    lw — базовая толщина линий в пикселях; big — крупный герой (там добавляется радужка)."""

    def __init__(self, doc, fr):
        self.doc, self.fr = doc, fr
        self.lw = max(2.0, fr.s * 0.028)
        self.big = fr.s > 300

    def blob_(self, x, y, rx, ry, fill, outline=True, rnd=None):
        X, Y = self.fr(x, y)
        d = blob(X, Y, self.fr.len(rx), self.fr.len(ry), rnd=rnd)
        self.doc.path(d, fill=fill, stroke=INK if outline else None, sw=self.lw)

    def _shine(self, x, y, r, look=(0, 0), extra=False):
        px, py = x + look[0] * r * 0.14, y + look[1] * r * 0.14
        self.blob_(px - r * 0.2, py - r * 0.3, r * 0.3, r * 0.3, WHITE, outline=False)
        self.blob_(px + r * 0.22, py + r * 0.4, r * 0.13, r * 0.13, WHITE, outline=False)
        if extra:
            self.blob_(px + r * 0.3, py - r * 0.05, r * 0.09, r * 0.09, WHITE, outline=False)

    def eye(self, x, y, r, look=(0, 0), extra=False):
        """Круглый добрый глаз-боб: тёмный овал, крупный блик сверху-слева, малый снизу-справа."""
        self.blob_(x, y, r * 0.74, r * 1.1, INK, outline=False)
        if self.big:                                              # светлая радужка в нижней части глаза
            X, Y = self.fr(x, y)
            d = blob(X, Y, self.fr.len(r * 0.74), self.fr.len(r * 1.1), pts=8)
            self.doc.clipped(d, lambda: self.blob_(x, y + r * 0.7, r * 0.7, r * 0.5, (86, 96, 170), outline=False))
        self._shine(x, y, r, look, extra)

    def eye_happy(self, x, y, r):
        self.arc(x, y + r * 0.25, r * 0.95, r * 0.8, 200, 340, self.lw * 1.6)

    def eye_sleep(self, x, y, r, side=1):
        self.arc(x, y - r * 0.15, r * 0.95, r * 0.65, 20, 160, self.lw * 1.5)
        for k in (0, 1):                                           # две реснички у внешнего края
            ax, ay = x + side * r * (0.85 + 0.1 * k), y + r * (0.2 + 0.18 * k)
            self.line([(ax, ay), (ax + side * r * 0.32, ay + r * (0.1 - 0.2 * k))], self.lw)

    def eye_angry(self, x, y, r, side):
        """Злой глаз: верхнее веко срезано косо, к переносице вниз."""
        s_ = side
        pts = [(x + s_ * 0.7 * r, y - 0.78 * r), (x - s_ * 0.78 * r, y - 0.08 * r), (x - s_ * 0.62 * r, y + 0.82 * r),
               (x, y + 1.0 * r), (x + s_ * 0.74 * r, y + 0.7 * r)]
        d = smooth(pts, self.fr, closed=True, k=0.7)
        self.doc.path(d, fill=INK, stroke=INK, sw=self.lw * 0.5)
        self.blob_(x - s_ * 0.05 * r, y + 0.3 * r, r * 0.2, r * 0.2, WHITE, outline=False)
        self.blob_(x + s_ * 0.22 * r, y + 0.58 * r, r * 0.09, r * 0.09, WHITE, outline=False)

    def eye_bored(self, x, y, r, lid, look=(1, 0.2)):
        """Скучающий глаз: веко цвета облака закрывает верхнюю половину."""
        self.eye(x, y, r, look)
        d = (Pen(self.fr).m(x - r * 1.05, y - r * 1.3).l(x + r * 1.05, y - r * 1.3).l(x + r * 1.05, y - r * 0.08)
             .q(x, y + r * 0.02, x - r * 1.05, y - r * 0.08).z().d())
        self.doc.path(d, fill=lid)
        self.doc.path(Pen(self.fr).m(x - r * 1.0, y - r * 0.08).q(x, y + r * 0.02, x + r * 1.0, y - r * 0.08).d(), stroke=INK, sw=self.lw * 1.3)

    def line(self, pts, w=None, color=INK):
        pen = Pen(self.fr)
        if len(pts) == 2:
            (a, b), (c, d) = pts
            pen.m(a, b).q((a + c) / 2, (b + d) / 2 - 0.004, c, d)
        else:
            self.doc.path(smooth(pts, self.fr, closed=False), stroke=color, sw=w or self.lw)
            return
        self.doc.path(pen.d(), stroke=color, sw=w or self.lw)

    def brow(self, x0, y0, x1, y1, w=None):
        self.doc.path(Pen(self.fr).m(x0, y0).q((x0 + x1) / 2, (y0 + y1) / 2 - 0.012, x1, y1).d(), stroke=INK, sw=w or self.lw * 1.5)

    def arc(self, x, y, rx, ry, a0, a1, w=None, color=INK):
        self.doc.path(smooth(arc_pts(x, y, rx, ry, a0, a1, 6), self.fr, closed=False), stroke=color, sw=w or self.lw)

    # рты
    def mouth_cat(self, x, y, w):
        """Мордочка «ω»: две маленькие дуги."""
        self.arc(x - w * 0.5, y, w * 0.5, w * 0.42, 5, 175, self.lw * 1.3)
        self.arc(x + w * 0.5, y, w * 0.5, w * 0.42, 5, 175, self.lw * 1.3)

    def mouth_grin(self, x, y, rx, ry, tongue=True, teeth=True):
        d = (Pen(self.fr).m(x - rx, y).c(x - rx * 0.95, y + ry * 1.5, x + rx * 0.95, y + ry * 1.5, x + rx, y)
             .q(x, y - ry * 0.2, x - rx, y).z().d())
        self.doc.path(d, fill=MOUTH, stroke=INK, sw=self.lw * 1.1)

        def inner():
            if teeth:
                self.doc.path(Pen(self.fr).m(x - rx, y - ry * 0.3).l(x + rx, y - ry * 0.3).l(x + rx, y + ry * 0.36)
                              .q(x, y + ry * 0.5, x - rx, y + ry * 0.36).z().d(), fill=WHITE)
            if tongue:
                self.blob_(x, y + ry * 0.95, rx * 0.46, ry * 0.4, PINK, outline=False)
        self.doc.clipped(d, inner)

    def mouth_o(self, x, y, rx, ry):
        self.blob_(x, y, rx, ry, MOUTH)

    def mouth_wave(self, x, y, w):
        self.line([(x - w, y), (x - w * 0.33, y + w * 0.16), (x + w * 0.33, y - w * 0.16), (x + w, y + w * 0.02)], self.lw * 1.2)

    def mouth_frown(self, x, y, w):
        self.line([(x - w, y + w * 0.5), (x - w * 0.5, y + w * 0.12), (x + w * 0.5, y + w * 0.12), (x + w, y + w * 0.5)], self.lw * 1.3)

    def mouth_fangs(self, x, y, w):
        """Оскал: волнистая верхняя линия и два клыка."""
        d = Pen(self.fr).m(x - w, y).q(x, y - w * 0.24, x + w, y)
        for i in range(1, 6):
            d.l(x + w - i * w * 0.4, y + (w * 0.62 if i % 2 == 0 else w * 0.04))
        self.doc.path(d.z().d(), fill=WHITE, stroke=INK, sw=self.lw)

    def cheek(self, x, y, rx, ry=None):
        self.blob_(x, y, rx, ry or rx * 0.7, CHEEK, outline=False)
        X, Y = self.fr(x, y)
        r = self.fr.len(rx) * 0.9
        self.doc.path(Pen().m(X - r * 0.5, Y - r * 0.05).l(X - r * 0.15, Y - r * 0.4).m(X, Y - r * 0.05).l(X + r * 0.35, Y - r * 0.4).d(),
                      stroke=(255, 235, 240), sw=max(1.2, self.lw * 0.35), opacity=0.85)

    def zzz(self, x, y, size):
        px, py = self.fr(x, y)
        self.doc.text(px, py, "z", self.fr.len(size), fill=WHITE, stroke=max(2, self.fr.s * 0.014))


# ───────────── конечности и реквизит ─────────────

def limb(doc, fr, a, b, w, fill, shade, o, hand=True, hand_r=None, mitt=None):
    """Ручка-«колбаска» из точки a в b (доли героя) с варежкой-кулачком на конце."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    ux, uy, px, py = dx / L, dy / L, -dy / L, dx / L
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    pts = [(a[0] + px * w / 2, a[1] + py * w / 2), (m[0] + px * w * 0.42, m[1] + py * w * 0.42),
           (b[0] + px * w * 0.5, b[1] + py * w * 0.5), (b[0] + ux * w * 0.5, b[1] + uy * w * 0.5),
           (b[0] - px * w * 0.5, b[1] - py * w * 0.5), (m[0] - px * w * 0.42, m[1] - py * w * 0.42),
           (a[0] - px * w / 2, a[1] - py * w / 2), (a[0] - ux * w * 0.5, a[1] - uy * w * 0.5)]
    doc.toon(smooth(pts, fr), fill, shade=shade, o=o * 0.75, sd=max(2.0, o * 0.9))
    if hand:
        X, Y = fr(*b)
        r = fr.len(hand_r or w * 0.78)
        mf, ms = mitt or (fill, shade)
        doc.toon(blob(X, Y, r, r * 0.95, pts=8), mf, shade=ms, light=lerp(mf, WHITE, 0.6), o=o * 0.75, sd=max(2.0, o * 0.9))
        return X, Y


def draw_mug(doc, fr, x, y, s, o, steam=True):
    """Кружка с кофе и струйками пара (пар — белые Q-штрихи)."""
    hnd = Pen(fr).m(x + 0.46 * s, y - 0.22 * s).c(x + 0.86 * s, y - 0.3 * s, x + 0.86 * s, y + 0.26 * s, x + 0.4 * s, y + 0.24 * s).d()
    doc.path(hnd, stroke=INK, sw=o * 2.0)
    doc.path(hnd, stroke=(255, 120, 100), sw=o * 0.8)
    body = (Pen(fr).m(x - 0.5 * s, y - 0.45 * s).q(x - 0.55 * s, y + 0.1 * s, x - 0.42 * s, y + 0.45 * s)
            .q(x, y + 0.54 * s, x + 0.42 * s, y + 0.45 * s).q(x + 0.55 * s, y + 0.1 * s, x + 0.5 * s, y - 0.45 * s)
            .q(x, y - 0.52 * s, x - 0.5 * s, y - 0.45 * s).z().d())
    doc.toon(body, (255, 120, 100), shade=(220, 76, 76), light=(255, 178, 160), o=o * 0.7, sd=max(2, o * 0.8))
    X, Y = fr(x, y - 0.44 * s)
    doc.path(blob(X, Y, fr.len(0.46 * s), fr.len(0.11 * s), pts=8), fill=(110, 60, 40), stroke=INK, sw=max(1.6, o * 0.6))
    if steam:
        for dx in (-0.18, 0.14):
            doc.path(Pen(fr).m(x + dx * s, y - 0.62 * s).q(x + (dx + 0.18) * s, y - 0.85 * s, x + dx * s, y - 1.08 * s)
                     .q(x + (dx - 0.16) * s, y - 1.28 * s, x + dx * s, y - 1.45 * s).d(), stroke=WHITE, sw=max(2, o * 0.8), opacity=0.9)


def wavy_bar(fr, x0, x1, y, h, amp, k=5):
    """Туманная лента: верх и низ — волны из Q-кривых."""
    pen = Pen(fr).m(x0, y)
    for i in range(k):
        a, b = x0 + (x1 - x0) * i / k, x0 + (x1 - x0) * (i + 1) / k
        pen.q((a + b) / 2, y + (amp if i % 2 == 0 else -amp), b, y)
    pen.q(x1 + h * 0.3, y + h * 0.5, x1, y + h)
    for i in range(k):
        a, b = x1 - (x1 - x0) * i / k, x1 - (x1 - x0) * (i + 1) / k
        pen.q((a + b) / 2, y + h + (amp if i % 2 else -amp), b, y + h)
    return pen.q(x0 - h * 0.3, y + h * 0.5, x0, y).z().d()


# ───────────── солнце и луна ─────────────

def sun_rays_d(x, y, R, fr, n_sp=10, long=1.72, short=1.2, rot=0.0):
    pen = Pen(fr)
    for i in range(n_sp):
        a = 2 * math.pi * i / n_sp - math.pi / 2 + rot
        da = math.pi / n_sp
        tip = (x + math.cos(a) * R * long, y + math.sin(a) * R * long)
        v0 = (x + math.cos(a - da) * R * short, y + math.sin(a - da) * R * short)
        mid = (short + long) / 2 * 0.78
        c0 = (x + math.cos(a - da * 0.3) * R * mid, y + math.sin(a - da * 0.3) * R * mid)
        c1 = (x + math.cos(a + da * 0.3) * R * mid, y + math.sin(a + da * 0.3) * R * mid)
        if i == 0:
            pen.m(*v0)
        pen.q(*c0, *tip)
        pen.q(*c1, x + math.cos(a + da) * R * short, y + math.sin(a + da) * R * short)
    return pen.z().d()


def draw_sun(doc, fr, x, y, R, rnd, face=True, o=None):
    """Солнце: две ступени лучей, градиентный диск, лицо: в очках с зубастой улыбкой или подмигивающее."""
    o = o or max(3.5, fr.s * 0.034)
    big = fr.s > 300
    doc.toon(sun_rays_d(x, y, R, fr, 10, 1.78, 1.25, math.pi / 10), (255, 150, 44), shade=(232, 100, 36), o=o * 0.9, deep=big)
    doc.toon(sun_rays_d(x, y, R, fr, 10, 1.46, 1.1), (255, 190, 52), shade=(245, 132, 36), light=(255, 224, 120), o=o * 0.85, deep=big)
    X, Y = fr(x, y)
    rr = fr.len(R)
    grad = doc.radial([(0, (255, 248, 170)), (0.55, (255, 226, 70)), (1, (255, 190, 50))], X, Y, rr * 1.05, X - rr * 0.3, Y - rr * 0.35)
    disc = blob(X, Y, rr, rr, rnd=rnd, jit=0.012, pts=10)
    doc.toon(disc, grad, shade=(255, 170, 44), light=(255, 250, 200), o=o, deep=big, dots=big)
    doc.clipped(disc, lambda: doc.path(smooth([fr(x - 0.78 * R, y - 0.1 * R), fr(x - 0.6 * R, y - 0.55 * R), fr(x - 0.15 * R, y - 0.8 * R)],
                                              Frame(), closed=False), stroke=WHITE, sw=max(2.5, rr * 0.07), opacity=0.8))
    if not face:
        return
    f = Face(doc, fr)
    if face == "peek":                                                       # выглядывает из-за тучи: глаз, подмигивание, ω-рот
        f.eye(x - 0.34 * R, y - 0.08 * R, 0.2 * R)
        f.arc(x + 0.36 * R, y - 0.06 * R, 0.19 * R, 0.12 * R, 200, 340, f.lw * 1.4)
        f.mouth_cat(x, y + 0.26 * R, 0.34 * R)
        for sx in (-1, 1):
            f.cheek(x + sx * 0.62 * R, y + 0.2 * R, 0.13 * R)
        return
    ly = y - 0.12 * R
    for sx in (-1, 1):
        cx = x + sx * 0.46 * R
        lens = rrect_d(cx - 0.38 * R, ly - 0.26 * R, cx + 0.38 * R, ly + 0.30 * R, 0.16 * R, fr)
        doc.path(lens, fill=INK, stroke=INK, sw=f.lw * 0.6)
        glint = (Pen(fr).m(cx - 0.14 * R, ly - 0.2 * R).q(cx - 0.05 * R, ly - 0.25 * R, cx + 0.06 * R, ly - 0.2 * R)
                 .q(cx - 0.05 * R, ly - 0.02 * R, cx - 0.16 * R, ly + 0.16 * R).q(cx - 0.24 * R, ly + 0.2 * R, cx - 0.32 * R, ly + 0.16 * R)
                 .q(cx - 0.22 * R, ly - 0.02 * R, cx - 0.14 * R, ly - 0.2 * R).z().d())
        doc.clipped(lens, lambda g=glint: doc.path(g, fill=WHITE, opacity=0.92))
        f.line([(x + sx * 0.84 * R, ly - 0.1 * R), (x + sx * 1.0 * R, ly - 0.2 * R)], f.lw * 1.3)
    f.line([(x - 0.1 * R, ly - 0.1 * R), (x + 0.1 * R, ly - 0.1 * R)], f.lw * 1.7)
    f.mouth_grin(x, y + 0.34 * R, 0.4 * R, 0.34 * R)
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
    ks = [k for k, _, _ in outer]
    start = next((i for i in range(len(ks)) if (ks[i] - 10) % 360 not in ks), 0)
    outer = outer[start:] + outer[:start]
    iks = [k for k, _, _ in inner]
    istart = next((i for i in range(len(iks)) if (iks[i] - 10) % 360 not in iks), 0)
    inner = inner[istart:] + inner[:istart]
    pts = [(px, py) for _, px, py in outer] + [(px, py) for _, px, py in reversed(inner)]
    return smooth(pts, fr, closed=True)


def draw_moon(doc, fr, x, y, R, rnd, face=True, o=None):
    """Луна: градиентный серп с кратерами (clipPath), спит."""
    o = o or max(3.5, fr.s * 0.034)
    big = fr.s > 300
    d = crescent_d(x, y, R, fr)
    X, Y = fr(x - 0.3 * R, y - 0.2 * R)
    grad = doc.radial([(0, (255, 252, 214)), (0.6, (255, 238, 140)), (1, (246, 212, 108))], X, Y, fr.len(R) * 1.5)
    doc.toon(d, grad, shade=(240, 196, 92), light=(255, 252, 210), o=o, deep=big, dots=big)

    def craters():
        for cx, cy, r in ((-0.66, 0.38, 0.13), (-0.34, 0.76, 0.09), (-0.84, -0.06, 0.07), (-0.2, 0.34, 0.06)):
            px, py = fr(x + cx * R, y + cy * R)
            rr = fr.len(r * R)
            doc.path(blob(px, py, rr, rr * 0.85, pts=7), fill=(238, 206, 112), opacity=0.9)
            doc.path(blob(px - rr * 0.1, py - rr * 0.12, rr * 0.7, rr * 0.55, pts=7), fill=(222, 186, 96), opacity=0.7)
    doc.clipped(d, craters)
    if not face:
        return
    f = Face(doc, fr)
    f.eye_sleep(x - 0.55 * R, y - 0.02 * R, 0.2 * R, side=-1)
    f.cheek(x - 0.68 * R, y + 0.24 * R, 0.15 * R)
    f.arc(x - 0.5 * R, y + 0.42 * R, 0.13 * R, 0.09 * R, 20, 160, f.lw * 1.2)
    f.zzz(x + 0.45 * R, y - 0.25 * R, 0.5 * R)
    f.zzz(x + 0.82 * R, y - 0.62 * R, 0.32 * R)


# ───────────── облачные герои ─────────────

def draw_cloud(doc, fr, x, y, s, fill, shade, light, rnd, o=None, jit=0.008, glint=True):
    """Облако: три тона, растр в тени (для крупных) и белые блики-штрихи в верхне-левой части."""
    o = o or max(3.5, fr.s * 0.034)
    big = fr.s * s > 300
    d = cloud_d(fr, x, y, s, rnd, jit)
    doc.toon(d, fill, shade=shade, light=light, o=o, deep=big, dots=big)
    if glint:
        w = max(2.0, fr.s * s * 0.02)

        def marks():
            doc.path(smooth([fr(x + c[0] * s, y + c[1] * s) for c in ((-0.265, -0.04), (-0.27, -0.1), (-0.225, -0.15))], Frame(), closed=False),
                     stroke=WHITE, sw=w, opacity=0.85)
            doc.path(Pen(fr).m(x - 0.1 * s, y - 0.225 * s).q(x - 0.05 * s, y - 0.25 * s, x, y - 0.255 * s).d(), stroke=WHITE, sw=w, opacity=0.85)
        doc.clipped(d, marks)
    return d


def draw_hero(cat, night, fg, glow, fr, rnd, small=False):
    """Герой погоды в кадре fr. Светящиеся части (солнце, луна, молния) рисуются в doc glow, остальное — в fg."""
    glow = glow or fg
    o = max(3.5, fr.s * 0.034)
    if cat == "clear":
        if night:
            draw_moon(glow, fr, 0, 0, 0.30, rnd, o=o)
        else:
            draw_sun(glow, fr, 0, 0, 0.27, rnd, o=o)
        return
    fill, shade, light = CLOUD_COL[cat]
    cx, cy = 0.0, (0.04 if cat == "partly" else -0.08)
    lwid = 0.085
    mitt = ((255, 86, 96), (214, 52, 78))
    if cat == "partly":
        if night:
            draw_moon(glow, fr, -0.2, -0.22, 0.19, rnd, face=False, o=o)
        else:
            draw_sun(glow, fr, -0.21, -0.3, 0.16, rnd, face="peek", o=o)
    if cat == "cloudy":
        draw_cloud(fg, fr, 0.22, -0.2, 0.55, (226, 232, 244), (170, 182, 208), None, rnd, o=o, glint=False)
        bf = Face(fg, fr)
        for sx in (0.17, 0.27):
            bf.blob_(sx, -0.215, 0.018, 0.024, INK, outline=False)
    if cat == "thunder":
        bolt = bolt_d(-0.5, cy - 0.1, 0.44, fr)
        glow.toon(bolt, (255, 224, 60), shade=(255, 170, 40), light=(255, 250, 190), o=o * 0.5)
        for sx, sy, r in ((-0.66, cy - 0.28, 0.04), (-0.36, cy - 0.22, 0.03), (-0.68, cy + 0.12, 0.025)):
            glow.path(spark_d(sx, sy, r, fr), fill=(255, 240, 150), stroke=INK, sw=max(1.5, o * 0.4))
    # руки позади туловища
    if cat == "partly":
        limb(fg, fr, (-0.3, cy + 0.01), (-0.47, cy - 0.12), lwid, fill, shade, o)
        limb(fg, fr, (0.3, cy + 0.03), (0.44, cy + 0.1), lwid, fill, shade, o)
    elif cat == "snow":
        limb(fg, fr, (-0.3, cy + 0.02), (-0.46, cy - 0.1), lwid, fill, shade, o, mitt=mitt)
        limb(fg, fr, (0.3, cy + 0.02), (0.46, cy - 0.1), lwid, fill, shade, o, mitt=mitt)
    elif cat == "fog":
        limb(fg, fr, (-0.3, cy + 0.05), (-0.4, cy + 0.2), lwid, fill, shade, o)
        limb(fg, fr, (0.3, cy + 0.05), (0.4, cy + 0.2), lwid, fill, shade, o)
    elif cat == "rain":
        limb(fg, fr, (-0.3, cy + 0.06), (-0.4, cy + 0.2), lwid, fill, shade, o)
        limb(fg, fr, (0.3, cy + 0.06), (0.4, cy + 0.2), lwid, fill, shade, o)
    elif cat == "thunder":
        limb(fg, fr, (-0.3, cy + 0.04), (-0.46, cy + 0.07), lwid, fill, shade, o)
        limb(fg, fr, (0.3, cy + 0.05), (0.42, cy + 0.17), lwid, fill, shade, o)
    elif cat == "cloudy":
        limb(fg, fr, (-0.3, cy + 0.05), (-0.4, cy + 0.19), lwid, fill, shade, o)

    draw_cloud(fg, fr, cx, cy, 1.0, fill, shade, light, rnd, o=o)
    f = Face(fg, fr)
    ex, ey, my, e = 0.112, cy - 0.03, cy + 0.085, 0.056

    if cat == "partly":                                   # радостный: бобы смотрят на солнце, мордочка ω
        for sx in (-1, 1):
            f.eye(sx * ex, ey, e, look=(-1, -0.8))
            f.cheek(sx * 0.2, my - 0.01, 0.03)
        f.mouth_cat(0, my - 0.02, 0.07)
    elif cat == "cloudy":                                 # скучающий: веки наполовину, волнистый рот, кружка
        for sx in (-1, 1):
            f.eye_bored(sx * ex, ey, e, fill)
        f.brow(-ex - 0.05, ey - 0.095, -ex + 0.05, ey - 0.095, f.lw * 1.2)
        f.brow(ex - 0.05, ey - 0.12, ex + 0.05, ey - 0.095, f.lw * 1.2)
        f.mouth_wave(0, my, 0.05)
        limb(fg, fr, (0.27, cy + 0.06), (0.36, cy + 0.15), lwid, fill, shade, o)
        draw_mug(fg, fr, 0.40, cy + 0.15, 0.1, o)
    elif cat == "fog":                                    # сонный: повязка на лбу, закрытые глаза с ресничками
        for sx in (-1, 1):
            fg.path(Pen(fr).m(sx * 0.17, cy - 0.15).q(sx * 0.27, cy - 0.15, sx * 0.34, cy - 0.11).d(), stroke=(60, 50, 130), sw=f.lw * 1.6)
        mask = smooth([(-0.19, cy - 0.17), (0, cy - 0.2), (0.19, cy - 0.17), (0.2, cy - 0.12), (0, cy - 0.095), (-0.2, cy - 0.12)], fr)
        fg.toon(mask, (96, 80, 190), shade=(66, 54, 150), light=(150, 134, 235), o=o * 0.55, sd=max(2, o * 0.6))
        fg.path(spark_d(0, cy - 0.148, 0.03, fr), fill=(255, 232, 110), stroke=INK, sw=max(1.2, o * 0.3))
        for sx in (-1, 1):
            f.eye_sleep(sx * ex, ey + 0.012, e, side=sx)
            f.cheek(sx * 0.2, my, 0.03)
        f.mouth_o(0, my + 0.01, 0.02, 0.028)
        f.zzz(0.3, cy - 0.2, 0.13)
        for i, (dx, wd) in enumerate(((-0.05, 0.64), (0.07, 0.52), (-0.02, 0.58))):
            yy = 0.12 + i * 0.08
            fg.toon(wavy_bar(fr, dx - wd / 2, dx + wd / 2, yy, 0.045, 0.012), (240, 244, 250), shade=(196, 206, 224), o=o * 0.4,
                    sd=max(2, o * 0.5), weight=False)
    elif cat == "rain":                                   # грустный: большие влажные глаза, брови домиком, дрожащий рот
        for sx in (-1, 1):
            f.eye(sx * ex, ey, e * 1.08, look=(0, -0.9), extra=True)
            f.brow(sx * (ex + 0.07), ey - 0.085, sx * (ex - 0.05), ey - 0.128, f.lw * 1.4)
        f.mouth_frown(0, my + 0.03, 0.05)
        draw_drops(fg, fr, [(sx * (ex + 0.03), ey + 0.1, 0.016) for sx in (-1, 1)], max(2, f.lw * 0.7))
        drops = ((-0.16, 0.27), (0.0, 0.36), (0.15, 0.27)) if small else \
            ((-0.2, 0.28), (-0.07, 0.38), (0.08, 0.27), (0.2, 0.37), (-0.13, 0.5), (0.02, 0.5), (0.14, 0.5))
        draw_drops(fg, fr, [(x, y, 0.04 if small else 0.032) for x, y in drops], max(2, f.lw * 0.8))
    elif cat == "snow":                                   # счастливый: глаза-дуги, широкая улыбка, щёки, шапка
        for sx in (-1, 1):
            f.eye_happy(sx * ex, ey + 0.012, e)
            f.cheek(sx * 0.19, my - 0.01, 0.035)
        f.mouth_grin(0, my - 0.015, 0.058, 0.052)
        hy = cy - 0.12
        dome = Pen(fr).m(-0.17, hy).c(-0.19, hy - 0.26, 0.19, hy - 0.26, 0.17, hy).q(0, hy + 0.025, -0.17, hy).z().d()
        fg.toon(dome, (255, 86, 96), shade=(214, 52, 78), light=(255, 150, 150), o=o * 0.55)
        fg.toon(rrect_d(-0.19, cy - 0.153, 0.19, cy - 0.097, 0.03, fr), WHITE, shade=(206, 222, 244), o=o * 0.55)
        px, py = fr(0, cy - 0.305)
        fg.toon(blob(px, py, fr.len(0.05), fr.len(0.05), rnd=rnd, jit=0.1, pts=7), WHITE, shade=(206, 222, 244), o=o * 0.5)
        flakes = ((-0.17, 0.27, 0.06), (0.0, 0.35, 0.065), (0.16, 0.27, 0.06)) if small else \
            ((-0.2, 0.3, 0.045), (-0.05, 0.38, 0.05), (0.1, 0.4, 0.045), (0.36, 0.42, 0.045),
             (-0.14, 0.52, 0.04), (0.04, 0.52, 0.045), (-0.38, 0.38, 0.035))
        draw_flakes(fg, fr, flakes, max(2, f.lw * 0.6))
    elif cat == "thunder":                                # злой: скошенные веки, густые брови, оскал, жилка-«злость»
        for sx in (-1, 1):
            f.eye_angry(sx * ex, ey + 0.005, e * 0.95, sx)
            f.brow(sx * (ex + 0.09), ey - 0.13, sx * (ex - 0.06), ey - 0.062, f.lw * 2.0)
            f.cheek(sx * 0.2, my - 0.01, 0.03)
        f.mouth_fangs(0, my, 0.06)
        vx, vy = 0.2, cy - 0.2
        for sgn in (-1, 1):
            fg.path(Pen(fr).m(vx + sgn * 0.045, vy - 0.045).q(vx + sgn * 0.012, vy - 0.012, vx + sgn * 0.045, vy + 0.03).d(),
                    stroke=(255, 70, 70), sw=f.lw * 1.2)
            fg.path(Pen(fr).m(vx - 0.045, vy + sgn * 0.045).q(vx - 0.012, vy + sgn * 0.012, vx + 0.03, vy + sgn * 0.045).d(),
                    stroke=(255, 70, 70), sw=f.lw * 1.2)
        hx, hy = fr(-0.46, cy + 0.07)
        fg.toon(blob(hx, hy, fr.len(lwid * 0.85), fr.len(lwid * 0.8), pts=8), fill, shade=shade, light=lerp(fill, WHITE, 0.4),
                o=o * 0.75, sd=max(2.0, o * 0.9))
        for k in range(3):
            fg.path(Pen().m(hx - fr.len(0.02) + k * fr.len(0.02), hy - fr.len(0.04)).l(hx - fr.len(0.02) + k * fr.len(0.02), hy + fr.len(0.01)).d(),
                    stroke=INK, sw=max(1.4, o * 0.4))
