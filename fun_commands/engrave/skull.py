"""Рогатый череп-ксилография с третьим глазом: роги-спирали с кольцами, клыки, рваные провалы, трещины, швы.

Геометрия задана в единицах черепа (x вправо, y вниз, ширина лица около 1.5, роги до ±1.9), потом
масштабируется. Всё складывается из сотен штрихов EngravingEngine: ни одного плавного овала без резьбы.
"""
import math

from fun_commands.engrave.core import BLACK, BLOOD, CARMINE, CRIMSON, SEAL, catmull, lerp, normals, resample
from fun_commands.engrave.engine import EngravingEngine


def _mirror(half):
    """Правая половина контура (сверху вниз) → полный контур по часовой стрелке."""
    return list(half) + [(-x, y) for x, y in reversed(half)]


def ribbon(center, w0, per=7, taper=0.85, tip=0.04):
    """Лента вдоль оси: кромки A (слева) и B (справа), ширина падает к кончику."""
    c = resample(catmull(center, per), 0.02)
    nr = normals(c)
    n = len(c)
    A, B = [], []
    for i, ((x, y), (nx, ny)) in enumerate(zip(c, nr)):
        t = i / (n - 1)
        hw = (w0 * (1 - t) ** taper + tip) / 2
        A.append((x + nx * hw, y + ny * hw))
        B.append((x - nx * hw, y - ny * hw))
    return c, A, B


# единицы черепа
CRANIUM = [(0.0, -0.99), (0.3, -0.96), (0.52, -0.87), (0.68, -0.68), (0.76, -0.44), (0.75, -0.2), (0.7, 0.08),
           (0.78, 0.34), (0.74, 0.56), (0.6, 0.7), (0.46, 0.76), (0.2, 0.8)]
ORBIT = [(0.13, -0.15), (0.30, -0.2), (0.5, -0.18), (0.64, -0.06), (0.66, 0.1), (0.58, 0.24), (0.4, 0.3), (0.22, 0.26),
         (0.12, 0.12)]
NOSE = [(0.0, 0.08), (0.1, 0.2), (0.16, 0.38), (0.13, 0.55), (0.07, 0.58), (0.03, 0.5), (0.0, 0.54)]
HORN = [(0.45, -0.72), (0.68, -1.0), (1.05, -1.14), (1.42, -1.0), (1.62, -0.7), (1.64, -0.36), (1.46, -0.14), (1.26, -0.2),
        (1.2, -0.42)]
TUSK = [(0.8, 0.46), (1.0, 0.76), (1.3, 0.86), (1.58, 0.72), (1.74, 0.44)]


def ram_skull(eng, cx, cy, size, lite=False, light=(-0.7, -0.7), eye=True):
    """Череп шириной size пикселей (вместе с рогами). lite: меньше штрихов для маленьких знаков."""
    sc, r = eng.sc, eng.rng
    s = size / 3.7
    P = lambda p: (cx + p[0] * s, cy + p[1] * s)       # noqa: E731
    dens = 0.45 if lite else 1.0

    def pl(pts):
        return [P(p) for p in pts]

    # ─── роги ───
    for sx in (1, -1):
        flip = lambda p: (p[0] * sx, p[1])             # noqa: E731
        c, A, B = ribbon([flip(p) for p in HORN], 0.46, taper=0.7)
        A, B = pl(A), pl(B)
        poly = A + list(reversed(B))
        rag = eng.ragged(poly, amp=max(1.0, s * 0.012), step=9, notch=0.1)
        sc.fill(rag, CARMINE)
        # светлая часть рога: полоска у внешней кромки, граница рваная
        mid = [lerp(a, b, 0.46) for a, b in zip(A, B)]
        sc.fill(eng.ragged(A + list(reversed(mid)), amp=max(1.0, s * 0.01), step=8, notch=0.12), CRIMSON, 0.9)
        eng.contour_hatch(mid, B, int(16 * dens) + 3, BLACK, w=(0.8, 1.7), cut=(0.02, 0.2), bias=0.8, op=0.9)
        eng.contour_hatch(A, mid, int(9 * dens) + 2, CARMINE, w=(0.8, 1.5), cut=(0.05, 0.3), op=0.9)
        step_ = 3 if not lite else 6
        eng.ribs(A, B, step_, BLACK, w=(0.8, 1.7 + s / 90), bow=(0.5, 2.5), skew=0.012 * sx, cut=(0.15, 0.4))
        if not lite:
            eng.ribs(A, B, 7, CRIMSON, w=(0.9, 1.5), bow=(0.5, 2.0), cut=(0.05, 0.25), op=0.9)
            eng.crack(*A[len(A) // 3], 1.2 * sx, s * 0.5, BLACK, 1.8)
        eng.jagged_shadow(poly, light=light, depth=s * 0.1, step=7, drops=0 if lite else 14, chips=0 if lite else 12)

    # ─── клыки-полумесяцы ───
    for sx in (1, -1):
        flip = lambda p: (p[0] * sx, p[1])             # noqa: E731
        c, A, B = ribbon([flip(p) for p in TUSK], 0.3, taper=0.85)
        A, B = pl(A), pl(B)
        poly = A + list(reversed(B))
        sc.fill(eng.ragged(poly, amp=max(1.0, s * 0.01), step=8), CARMINE)
        mid = [lerp(a, b, 0.5) for a, b in zip(A, B)]
        sc.fill(eng.ragged(A + list(reversed(mid)), amp=max(1.0, s * 0.008), step=8), CRIMSON, 0.9)
        eng.contour_hatch(mid, B, int(8 * dens) + 2, BLACK, w=(0.8, 1.6), cut=(0.0, 0.2))
        eng.ribs(A, B, 4, BLACK, w=(0.8, 1.5), bow=(0.5, 2.0), cut=(0.15, 0.4)) if not lite else None
        eng.jagged_shadow(poly, light=light, depth=s * 0.08, step=7, drops=3, chips=4)

    # ─── череп ───
    outline = pl(catmull(_mirror(CRANIUM), 6, closed=True))
    sc.fill(eng.ragged(outline, amp=s * 0.01 + 0.5, step=10, notch=0.08), CARMINE)
    # свет: рваное пятно багрового на лбу и скуле, сдвинутое к источнику света
    cen = P((0.0, -0.1))
    lit = [(cen[0] + (p[0] - cen[0]) * 0.8 + light[0] * s * 0.1, cen[1] + (p[1] - cen[1]) * 0.78 + light[1] * s * 0.1)
           for p in outline]
    sc.fill(eng.ragged(lit, amp=s * 0.022 + 0.8, step=9, notch=0.2, spike=1.4), CRIMSON)
    # контурная штриховка: кольца идут по форме свода, но только на стороне тени
    n_o = len(outline)
    nr = normals(outline)
    for k in range(int(8 * dens) + 2):
        f = 0.04 + k * 0.085
        inner = [lerp(p, cen, f) for p in outline]
        run = []
        for i in range(n_o):
            sh = nr[i][0] * -light[0] + nr[i][1] * -light[1]
            if abs(sh) > 0.25 + 0.06 * k:
                run.append(inner[i])
            elif len(run) > 5:
                eng.burin(run[1:-1], r.uniform(0.9, 1.7) * (1 + s / 220), BLACK, 0.9, "lens", 0.6)
                run = []
            else:
                run = []
        if len(run) > 5:
            eng.burin(run[1:-1], r.uniform(0.9, 1.7), BLACK, 0.9, "lens", 0.6)
    eng.jagged_shadow(outline, light=light, depth=s * 0.2, step=9, drops=16 if not lite else 3, chips=14 if not lite else 3)

    # швы свода: зубчатые линии (коронарный, сагиттальный, ламбдовидный)
    def suture(a, b, n=14, amp=0.035):
        pts = []
        for i in range(n + 1):
            t = i / n
            x, y = lerp(a, b, t)
            off = amp * (1 if i % 2 else -1) * r.uniform(0.5, 1.3)
            pts.append(P((x + off, y + off * 0.6)))
        return pts

    if not lite:
        for pts, w in ((suture((0.0, -0.96), (0.0, -0.66), 8), 1.6), (suture((-0.66, -0.75), (-0.2, -0.88), 12), 1.4),
                       (suture((0.66, -0.75), (0.2, -0.88), 12), 1.4), (suture((-0.7, -0.4), (-0.52, -0.62), 8), 1.2),
                       (suture((0.7, -0.4), (0.52, -0.62), 8), 1.2)):
            eng.burin(pts, w * (1 + s / 220), BLACK, 0.9, "blunt", 0.4)
        for ang, x, y in ((1.0, -0.35, -0.8), (2.1, 0.45, -0.7), (1.5, 0.62, -0.45), (1.6, -0.6, -0.5), (0.8, -0.1, -0.9)):
            eng.crack(*P((x, y)), ang, s * r.uniform(0.35, 0.6), BLACK, 1.7)

    # ─── провалы глазниц ───
    for sx in (1, -1):
        ob = pl([(p[0] * sx, p[1]) for p in ORBIT])
        ob = eng.ragged(catmull(ob, 5, True), amp=s * 0.009 + 0.7, step=7, notch=0.18, spike=1.2)
        sc.fill(ob, BLACK, smooth=False)
        if not lite:                                       # выщербленный верхний край над глазницей
            brow = pl([(p[0] * sx, p[1] - 0.1) for p in ORBIT[:6]])
            eng.burin(catmull(brow, 5), 2.6 + s / 90, BLACK, 1.0, "blunt", 1.0)
            eng.chips_along(ob, CRIMSON, 18, size=(1.5, 3.5))

    # ─── носовая полость ───
    nose = pl(_mirror(NOSE))
    sc.fill(eng.ragged(catmull(nose, 5, True), amp=s * 0.008 + 0.6, step=7, notch=0.16, spike=1.2), BLACK, smooth=False)

    # ─── скулы: пуантилизм и штриховка ───
    if not lite:
        for sx in (1, -1):
            zone = pl([(0.78 * sx, 0.1), (0.64 * sx, 0.3), (0.3 * sx, 0.45), (0.24 * sx, 0.62), (0.52 * sx, 0.72),
                       (0.78 * sx, 0.62), (0.82 * sx, 0.36)])
            eng.stipple(zone, 70, BLACK, r=(0.7, 1.9), bias=lambda x, y: 0.9)
            eng.hatch_polygon(zone, 60 * sx, 7, BLACK, w=(0.7, 1.4), skip=0.25)

    # ─── зубы и клыки ───
    ty0, ty1 = 0.72, 0.97
    xs = [-0.56 + i * 0.14 for i in range(9)]
    for i in range(8):
        x0, x1 = xs[i] + 0.012, xs[i + 1] - 0.012
        top = ty0 + 0.02 * math.sin(i * 1.7)
        bot = ty1 - (0.03 if i % 3 else 0.0) + r.uniform(-0.02, 0.01)
        tooth = pl([(x0, top), (x1, top), (x1 - 0.008, bot - 0.04), ((x0 + x1) / 2 + r.j(0.01), bot), (x0 + 0.008, bot - 0.04)])
        sc.fill(eng.ragged(tooth, amp=0.9, step=6, notch=0.1), lerp_color(CRIMSON, 1))
        if not lite:
            eng.hatch_polygon([lerp(tooth[0], tooth[1], 0.55), tooth[1], tooth[2], lerp(tooth[4], tooth[2], 0.55)], 90, 3.6, BLACK, w=(0.6, 1.2), skip=0.15)
        sc.line(tooth + [tooth[0]], BLACK, 1.6, 1.0, smooth=False)
    for sx in (1, -1):                                      # клыки
        fx = 0.56 * sx
        fang = pl([(fx - 0.06 * sx, 0.84), (fx + 0.06 * sx, 0.84), (fx + 0.04 * sx, 1.08), (fx + 0.015 * sx, 1.2),
                   (fx - 0.03 * sx, 1.07)])
        sc.fill(eng.ragged(fang, amp=0.8, step=6, notch=0.08), CRIMSON)
        eng.hatch_polygon(fang, 80, 3.5, BLACK, w=(0.6, 1.1), skip=0.2) if not lite else None
        sc.line(fang + [fang[0]], BLACK, 1.8, 1.0, smooth=False)
    # провал между верхней челюстью и зубами
    gum = pl([(-0.58, 0.7), (0.58, 0.7), (0.5, 0.78), (-0.5, 0.78)])
    sc.fill(eng.ragged(gum, amp=1.0, step=5, notch=0.15), BLACK, smooth=False)

    # ─── третий глаз ───
    if eye:
        third_eye(eng, *P((0.0, -0.56)), s * 0.2, rays=not lite)


def lerp_color(c, k):
    return c


def third_eye(eng, cx, cy, r, rays=True, color=CRIMSON, lid=BLACK):
    """Глаз с лучами: миндалевидное веко, радужка с кольцами, зрачок, расходящиеся резцом лучи."""
    sc, rnd = eng.sc, eng.rng
    if rays:
        for k in range(22):
            a = k / 22 * 2 * math.pi + rnd.j(0.08)
            r0, r1 = r * rnd.uniform(1.45, 1.7), r * rnd.uniform(2.0, 3.2) * (1.0 if k % 2 else 0.7)
            eng.burin([(cx + math.cos(a) * r0, cy + math.sin(a) * r0 * 0.8),
                       (cx + math.cos(a) * (r0 + r1) / 2, cy + math.sin(a) * (r0 + r1) / 2 * 0.8),
                       (cx + math.cos(a) * r1, cy + math.sin(a) * r1 * 0.8)], r * 0.07 + 0.8, lid, 0.95, "ramp")
    top = [(cx - r * 1.5, cy), (cx - r * 0.7, cy - r * 0.85), (cx, cy - r * 1.05), (cx + r * 0.7, cy - r * 0.85), (cx + r * 1.5, cy)]
    bot = [(cx + r * 1.5, cy), (cx + r * 0.7, cy + r * 0.85), (cx, cy + r * 1.05), (cx - r * 0.7, cy + r * 0.85)]
    almond = catmull(top + bot, 6, True)
    sc.fill(catmull([(x, y) for x, y in zip([p[0] for p in almond], [p[1] for p in almond])][::3], 3, True), lid)
    inner = [(cx + (x - cx) * 0.8, cy + (y - cy) * 0.74) for x, y in almond]
    sc.fill(inner, color)
    for k in range(1, 5):                                  # кольца радужки
        rr = r * (0.28 + k * 0.1)
        ring = [(cx + math.cos(a / 18 * 6.283) * rr, cy + math.sin(a / 18 * 6.283) * rr) for a in range(19)]
        eng.burin(ring, 0.9 + r * 0.02, lid, 0.8, "blunt", 0.2)
    sc.fill([(cx + math.cos(a / 14 * 6.283) * r * 0.26, cy + math.sin(a / 14 * 6.283) * r * 0.26) for a in range(14)], lid)
    sc.dot(cx - r * 0.1, cy - r * 0.1, r * 0.07, color)
    sc.line(almond + [almond[0]], lid, max(1.5, r * 0.12), 1.0)
    for k in range(7):                                      # ресницы-засечки
        a = math.pi + (k + 0.5) / 7 * math.pi
        eng.burin([(cx + math.cos(a) * r * 1.0, cy + math.sin(a) * r * 0.95), (cx + math.cos(a) * r * 1.35, cy + math.sin(a) * r * 1.3)],
                  r * 0.08 + 0.8, lid, 1.0, "ramp")
