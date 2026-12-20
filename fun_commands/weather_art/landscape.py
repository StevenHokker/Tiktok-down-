"""Пейзаж «ручным» вектором: холмы, домики, деревья, мелочи по погоде.

Все формы — <path> с кривыми Безье (C/Q). Тени и блики кладутся через <clipPath> строго внутрь контура.
Сначала составляется план (plan_landscape): одни и те же дома видны и в слое переднего плана, и в слое свечения
(окна, фонари), поэтому геометрия считается детерминированно от seed дома.
"""
import math
import random

from .svgkit import INK, WHITE, Frame, Pen, blob, lerp, n, scallop, smooth

W_, H_ = 1080, 1600


def ridge(rnd, base, amp, width=W_, step=6):
    ph = [rnd.uniform(0, 6.28) for _ in range(3)]
    return [(x, base + amp * (0.62 * math.sin(x / 190 + ph[0]) + 0.38 * math.sin(x / 330 + ph[2])))
            for x in range(0, width + step, step)]


def ridge_y(pts, x):
    return pts[min(len(pts) - 1, max(0, int(x // 6)))][1]


def plan_landscape(rnd, cat, night, p, th, ground, temp):
    """Детерминированный план: гребни холмов, дома, деревья, фонари, светлячки, цветы."""
    far, mid, front = ground
    pf, pm, pn = ridge(rnd, 940, 30), ridge(rnd, 1000, 20), ridge(rnd, 1058, 12)
    lit = night or th["dark"] >= 0.2 or p < 0.15
    cold = temp is None or temp < 12 or cat in ("snow", "rain", "thunder", "fog")
    houses, x = [], rnd.randint(20, 70)
    while x < 940:
        wd, ht = rnd.randint(70, 104), rnd.randint(54, 82)
        houses.append(dict(
            x=x, wd=wd, ht=ht, base=ridge_y(pm, x + wd / 2) + 30, seed=rnd.randint(0, 10 ** 6),
            wall=lerp(rnd.choice(th["walls"]), (40, 40, 110), th["dark"]),
            roof=lerp(rnd.choice(th["roofs"]), (30, 30, 90), th["dark"]),
            smoke=cold or len(houses) % 2 == 0))
        x += wd + rnd.randint(30, 90)
    mid_trees = []
    for h in houses:
        if rnd.random() < 0.7:
            tx = h["x"] + h["wd"] + rnd.randint(12, 26)
            if tx < W_ - 30:
                mid_trees.append((tx, ridge_y(pm, tx) + 24, rnd.randint(70, 104)))
    trees = [(tx, ridge_y(pn, tx) + 26, h) for tx, h in ((44, 210), (150, 150), (1040, 220), (940, 150))]
    return dict(cat=cat, night=night, p=p, th=th, ground=ground, pf=pf, pm=pm, pn=pn, lit=lit, houses=houses,
                mid_trees=mid_trees, trees=trees, snow=cat == "snow",
                lamps=[(xx, ridge_y(pn, xx) + 36) for xx in (250, 800)] if night else [],
                fireflies=[(rnd.randint(20, W_ - 20), rnd.randint(960, 1090), rnd.uniform(5, 8)) for _ in range(12)] if night else [],
                flowers=[(xx, ridge_y(pn, xx) + rnd.randint(14, 44), rnd.choice(((255, 92, 150), (255, 226, 80), WHITE)))
                         for xx in [rnd.randint(30, W_ - 30) for _ in range(16)]] if (not night and cat in ("clear", "partly")) else [],
                tufts=[(xx, ridge_y(pn, xx) + rnd.randint(8, 60)) for xx in [rnd.randint(10, W_ - 10) for _ in range(26)]],
                puddles=[(xx, ridge_y(pn, xx) + 22) for xx in (230, 520, 770)] if cat == "rain" else [],
                drifts=[(xx, ridge_y(pn, xx) + 18) for xx in range(-40, W_ + 60, 150)] if cat == "snow" else [],
                snowman=(842, ridge_y(pn, 842) + 44) if cat == "snow" else None)


# ───────────── холмы ─────────────

def _sub(pts, rnd, step=8, jit=2.0):
    out = [(x - 40 if i == 0 else x, y) for i, (x, y) in enumerate(pts[::step])]
    out = [(x, y + (rnd.uniform(-jit, jit) if 0 < i < len(out) - 1 else 0)) for i, (x, y) in enumerate(out)]
    out.append((W_ + 40, out[-1][1]))
    return out


def draw_hill(doc, pts, fill, rnd, o=5, band=34, rim=True, snow=False, tone=0.16):
    """Холм: обводка по гребню, фон, ступень тени (вторая волна ниже) и кромка света — всё внутри clipPath."""
    P = _sub(pts, rnd)
    top = smooth(P, closed=False)
    tail = f"L{W_ + 40},{H_}L-40,{H_}Z"
    full = top + tail
    doc.path(top, stroke=INK, sw=2 * o)
    doc.path(full, fill=fill)
    P2 = [(x, y + band + 9 * math.sin(x / 70 + i)) for i, (x, y) in enumerate(P)]
    d2 = smooth(P2, closed=False) + tail

    def inside():
        doc.path(d2, fill=lerp(fill, INK, tone))
        if rim:
            doc.path(top, stroke=lerp(fill, WHITE, 0.4 if not snow else 0.0), sw=6, transform="translate(0,9)")
    doc.clipped(full, inside)


def draw_mountains(doc, rnd, color, snowcap, base=905):
    """Дальний хребет: острые пики, но кривые (Q), с шапками снега для зимней погоды."""
    xs = [-40]
    while xs[-1] < W_ + 80:
        xs.append(xs[-1] + rnd.randint(110, 210))
    pen = Pen().m(xs[0], H_)
    pen.l(xs[0], base + 10)
    peaks = []
    for i in range(len(xs) - 1):
        a, b = xs[i], xs[i + 1]
        px, py = (a + b) / 2 + rnd.randint(-20, 20), base - rnd.randint(70, 150)
        peaks.append((px, py, a, b))
        pen.q((a + px) / 2 + rnd.randint(-8, 8), (base + py) / 2 + 6, px, py)
        pen.q((px + b) / 2 + rnd.randint(-8, 8), (base + py) / 2 + 6, b, base + rnd.randint(-8, 14))
    d = pen.l(xs[-1], H_).z().d()
    doc.path(d, fill=color, stroke=INK, sw=6)
    if snowcap:
        def caps():
            for px, py, a, b in peaks:
                cap = (Pen().m(px, py - 4).q((px + a) / 2 + 6, py + 40, px - 36, py + 52).q(px - 22, py + 40, px - 12, py + 58)
                       .q(px, py + 44, px + 10, py + 60).q(px + 26, py + 42, px + 38, py + 52)
                       .q((px + b) / 2 - 6, py + 40, px, py - 4).z().d())
                doc.path(cap, fill=WHITE)
        doc.clipped(d, caps)
    return d


def draw_far_trees(doc, pf, rnd, color):
    """Дальняя лесополоса на гребне: ряд пушистых кочанов (по Q-дугам), силуэтом."""
    x = 10
    while x < W_:
        r = rnd.randint(14, 24)
        y = ridge_y(pf, x) + 6
        d = scallop(x, y - r * 0.8, r, 5, rnd, 0.1, 1.15)
        doc.path(d, fill=color, stroke=INK, sw=3)
        x += rnd.randint(22, 46)


def cast_shadow(doc, x, y, w, ground, strength=0.38):
    """Плоская комиксная тень на траве: сплющенная кривая вправо от предмета (свет сверху-слева)."""
    doc.path(blob(x + w * 0.22, y, w * 0.6, max(3.0, w * 0.09), pts=8), fill=lerp(ground, INK, strength), opacity=0.6)


# ───────────── дома ─────────────

def house_geo(h):
    """Вся геометрия дома от seed: стены с наклоном, коньки, окно, дверь, труба."""
    r = random.Random(h["seed"])
    x, base, wd, ht = h["x"], h["base"], h["wd"], h["ht"]
    lean = r.uniform(-3.5, 3.5)
    top = base - ht
    g = dict(r=r, lean=lean, top=top)
    g["bl"], g["br"] = (x + r.uniform(-1.5, 1.5), base + r.uniform(0, 2.5)), (x + wd + r.uniform(-1.5, 1.5), base + r.uniform(-1, 2))
    g["tl"], g["tr"] = (x + lean + r.uniform(-1, 1), top), (x + wd + lean * 0.6 + r.uniform(-1, 1), top + r.uniform(-2, 2))
    g["eave_l"], g["eave_r"] = (x - 10 + lean, top + 6), (x + wd + 10 + lean * 0.6, top + 4 + r.uniform(-1.5, 1.5))
    g["peak"] = (x + wd * (0.5 + r.uniform(-0.06, 0.06)) + lean * 0.8, top - wd * r.uniform(0.46, 0.58))
    ww, wh = max(14, wd * 0.26), max(14, wd * 0.26)
    wx = x + wd * 0.17 + lean * 0.4
    wy = base - ht * 0.72
    g["win"] = [(wx + r.uniform(-1, 1), wy + r.uniform(-1, 1)), (wx + ww + r.uniform(-1, 1), wy + r.uniform(-1.5, 0.5)),
                (wx + ww + r.uniform(-1.5, 1), wy + wh + r.uniform(-1, 1)), (wx + r.uniform(-1, 1.5), wy + wh + r.uniform(-1, 1))]
    dw = max(14, wd * 0.22)
    dx = x + wd * 0.58 + lean * 0.2
    g["door"] = (dx, dx + dw, base - ht * 0.5)
    g["chim"] = (x + wd * r.uniform(0.62, 0.74) + lean * 0.5, g["peak"][1] + wd * 0.16)
    return g


def _wall_d(g):
    bl, br, tl, tr = g["bl"], g["br"], g["tl"], g["tr"]
    r = g["r"]
    bow = lambda a, b, k: ((a[0] + b[0]) / 2 + r.uniform(-k, k), (a[1] + b[1]) / 2 + r.uniform(-k, k))
    pen = Pen().m(*bl)
    pen.q(*bow(bl, tl, 2.2), *tl).q(*bow(tl, tr, 1.4), *tr).q(*bow(tr, br, 2.2), *br).q(*bow(br, bl, 1.4), *bl)
    return pen.z().d()


def _eave_edge(g, bumps, depth, shift=0.0):
    """Нижний край крыши: ряд выпуклых «черепичных» дуг слева направо (или обратно) с неровностью."""
    a, b = g["eave_l"], g["eave_r"]
    pts = []
    for i in range(bumps + 1):
        t = i / bumps
        pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t + shift))
    return pts


def _roof_d(g, bumps=6):
    a, b, pk, r = g["eave_l"], g["eave_r"], g["peak"], g["r"]
    sag = (pk[0] - a[0]) * 0.07
    pen = Pen().m(*a)
    pen.q((a[0] + pk[0]) / 2 + 1.5, (a[1] + pk[1]) / 2 + sag, *pk)
    pen.q((b[0] + pk[0]) / 2 - 1.5, (b[1] + pk[1]) / 2 + sag, *b)
    pts = _eave_edge(g, bumps, 4)[::-1]
    for i in range(len(pts) - 1):
        p0, p1 = pts[i], pts[i + 1]
        pen.q((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2 + r.uniform(3, 6), *p1)
    return pen.z().d()


def draw_house(doc, h, plan, rnd):
    g = house_geo(h)
    x, base, wd, ht = h["x"], h["base"], h["wd"], h["ht"]
    wall, roofc = h["wall"], h["roof"]
    lit, snow = plan["lit"], plan["snow"]
    pk, ea, eb = g["peak"], g["eave_l"], g["eave_r"]
    cx, cy = g["chim"]

    # труба за крышей
    cw = max(8, wd * 0.11)
    chim = (Pen().m(cx - cw / 2, cy + 22).q(cx - cw / 2 - 1, cy + 6, cx - cw / 2 + 0.5, cy - 8).l(cx + cw / 2 + 0.5, cy - 9)
            .q(cx + cw / 2 + 1, cy + 6, cx + cw / 2, cy + 22).z().d())
    bricks = lerp((176, 92, 80), (30, 30, 90), plan["th"]["dark"])
    doc.toon(chim, bricks, shade=lerp(bricks, INK, 0.28), o=2.6, sd=2.5)
    cap = Pen().m(cx - cw / 2 - 2.5, cy - 8).q(cx, cy - 12, cx + cw / 2 + 2.5, cy - 8).l(cx + cw / 2 + 2, cy - 14).q(cx, cy - 17, cx - cw / 2 - 2, cy - 14).z().d()
    doc.path(cap, fill=lerp(bricks, WHITE, 0.25), stroke=INK, sw=2.4)

    # стены
    wall_d = _wall_d(g)
    doc.toon(wall_d, wall, shade=lerp(wall, INK, 0.22), light=lerp(wall, WHITE, 0.55), o=3.6, sd=max(4, wd * 0.09))

    # падающая тень под карнизом: жёсткая полоса с волнистым краем, строго внутри стен
    def eave_shadow():
        a, b = g["eave_l"], g["eave_r"]
        top_edge = _eave_edge(g, 6, 0, shift=2)
        pen = Pen().m(a[0] - 4, a[1] - 2).l(b[0] + 4, b[1] - 2).l(b[0] + 4, b[1] + 11)
        pts = _eave_edge(g, 8, 0, shift=11)[::-1]
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            pen.q((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2 + 5, *p1)
        doc.path(pen.l(a[0] - 4, a[1] + 11).z().d(), fill=lerp(wall, INK, 0.4))
    doc.clipped(wall_d, eave_shadow)

    # дверь с аркой
    d0, d1, dy = g["door"]
    dbase = base - 1
    door = Pen().m(d0, dbase).l(d0 + 0.5, dy + 5).q(d0, dy - 1, (d0 + d1) / 2, dy - 1).q(d1, dy - 1, d1 - 0.5, dy + 5).l(d1, dbase).z().d()
    doorc = lerp((150, 98, 62), (30, 30, 90), plan["th"]["dark"] * 0.8)
    doc.toon(door, doorc, shade=lerp(doorc, INK, 0.3), o=2.4, sd=2.5)
    doc.path(blob(d1 - 4, (dy + dbase) / 2 + 3, 1.7, 1.7, pts=6), fill=(255, 226, 110), stroke=INK, sw=1)

    # окно: кривая рамка, переплёт, блик/свет
    win = g["win"]
    glass_d = smooth(win, closed=True, k=0.25)
    glass = (255, 226, 110) if lit else (176, 226, 255)
    doc.path(glass_d, fill=INK, stroke=INK, sw=6)
    doc.path(glass_d, fill=glass)
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = win
    mid_t, mid_b = ((x0 + x1) / 2, (y0 + y1) / 2), ((x3 + x2) / 2, (y3 + y2) / 2)
    mid_l, mid_r = ((x0 + x3) / 2, (y0 + y3) / 2), ((x1 + x2) / 2, (y1 + y2) / 2)

    def glass_detail():
        if not lit:
            doc.path(Pen().m(x0 + 2, y0 + 6).l(x0 + 8, y0 + 1).l(x0 + 11, y0 + 1).l(x0 + 1, y0 + 12).z().d(), fill=WHITE, opacity=0.8)
        else:
            doc.path(blob((x0 + x2) / 2, (y0 + y2) / 2, (x1 - x0) * 0.42, (y3 - y0) * 0.42, pts=6), fill=(255, 244, 170))
    doc.clipped(glass_d, glass_detail)
    doc.path(Pen().m(*mid_t).q(mid_t[0] + 0.8, (mid_t[1] + mid_b[1]) / 2, *mid_b).m(*mid_l).q((mid_l[0] + mid_r[0]) / 2, mid_l[1] + 0.8, *mid_r).d(),
             stroke=INK, sw=2.1)
    sill = Pen().m(x3 - 3, y3 + 1).q((x3 + x2) / 2, y3 + 3, x2 + 3, y2 + 1).l(x2 + 3, y2 + 4.5).q((x3 + x2) / 2, y3 + 6.5, x3 - 3, y3 + 4.5).z().d()
    doc.path(sill, fill=lerp(wall, WHITE, 0.6), stroke=INK, sw=2)

    # крыша
    roof_d = _roof_d(g, bumps=max(5, int(wd // 15)))

    def roof_shade():
        right = Pen().m(*pk).q((eb[0] + pk[0]) / 2 - 1.5, (eb[1] + pk[1]) / 2 + (pk[0] - ea[0]) * 0.07, *eb).l(pk[0] + 2, eb[1] + 8).z().d()
        doc.path(right, fill=lerp(roofc, INK, 0.26))
        doc.path(Pen().m(ea[0] + 6, ea[1] - 2).q((ea[0] + pk[0]) / 2 + 4, (ea[1] + pk[1]) / 2 + 6, pk[0] - 3, pk[1] + 5),
                 stroke=lerp(roofc, WHITE, 0.45), sw=3)
    doc.toon(roof_d, roofc, o=3.6, shade_fn=roof_shade)       # тень правого ската и блик — внутри clipPath крыши

    def tiles():
        tc = lerp(roofc, INK, 0.38)
        pen = Pen()                                                      # три ряда черепицы — одним <path>
        for t in (0.34, 0.58, 0.8):
            yy = pk[1] + (ea[1] - pk[1]) * t
            lx, rx = pk[0] - (pk[0] - ea[0]) * t, pk[0] + (eb[0] - pk[0]) * t
            k = max(3, int((rx - lx) / 12))
            pen.m(lx, yy)
            for i in range(k):
                a, b = lx + (rx - lx) * i / k, lx + (rx - lx) * (i + 1) / k
                pen.q((a + b) / 2, yy + 4 + g["r"].uniform(-1, 1), b, yy)
        doc.path(pen, stroke=tc, sw=1.8)
    doc.clipped(roof_d, tiles)

    if snow:                                                    # снежная шапка с «сосульками»
        def cap():
            t = 0.42
            lx, rx = pk[0] - (pk[0] - ea[0]) * t, pk[0] + (eb[0] - pk[0]) * t
            yy = pk[1] + (ea[1] - pk[1]) * t
            pen = Pen().m(lx - 10, pk[1] - 6).l(rx + 10, pk[1] - 6).l(rx + 10, yy)
            k = 5
            for i in range(k):
                a, b = rx - (rx - lx) * i / k, rx - (rx - lx) * (i + 1) / k
                pen.q((a + b) / 2, yy + 11 + g["r"].uniform(-2, 4), b, yy - 1)
            doc.path(pen.l(lx - 10, yy).z().d(), fill=WHITE)
        doc.clipped(roof_d, cap)
        doc.path(Pen().m(x - 8, base + 1).q(x + wd / 2, base - 9, x + wd + 8, base + 1).z().d(), fill=WHITE, stroke=INK, sw=2.6)

    if h["smoke"]:                                              # дымок: три вихревые кляксы
        sc = (255, 255, 255) if not plan["night"] else (190, 200, 235)
        sx, sy = cx, cy - 17
        doc.path("".join(blob(sx + dx, sy + dy, r, r * 0.86, rnd=g["r"], jit=0.14, pts=7)
                         for dx, dy, r in ((-2, 0, 5.5), (-9, -13, 7.5), (-3, -29, 9.5))), fill=sc, stroke=INK, sw=1.8)


# ───────────── деревья ─────────────

def tree_trunk_d(x, base, h, rnd):
    w = h * 0.045
    fork = base - h * 0.34
    lh = h * (0.16 + rnd.uniform(-0.02, 0.02))
    j = lambda: rnd.uniform(-1, 1)
    pen = Pen().m(x - w * 1.2, base)
    pen.c(x - w * 0.9, base - h * 0.14, x - w * 0.7, fork + h * 0.1, x - w * 0.75, fork)
    pen.c(x - w * 1.2, fork - h * 0.06, x - lh * 0.9, fork - h * 0.12, x - lh, fork - h * 0.22)
    pen.q(x - lh + w * 0.2 + j(), fork - h * 0.27, x - lh + w * 0.7, fork - h * 0.2)
    pen.c(x - lh * 0.6, fork - h * 0.12, x - w * 0.2, fork - h * 0.05, x, fork - h * 0.055)
    pen.c(x + w * 0.2, fork - h * 0.05, x + lh * 0.55, fork - h * 0.1, x + lh - w * 0.7, fork - h * 0.2)
    pen.q(x + lh - w * 0.2 + j(), fork - h * 0.27, x + lh, fork - h * 0.22)
    pen.c(x + lh * 0.9, fork - h * 0.12, x + w * 1.2, fork - h * 0.06, x + w * 0.75, fork)
    pen.c(x + w * 0.7, fork + h * 0.1, x + w * 0.9, base - h * 0.14, x + w * 1.2, base)
    return pen.z().d()


def draw_tree(doc, x, base, h, crown, snow, rnd, dead=False, night=False, gcol=None):
    trunk = (150, 98, 62)
    if gcol is not None:
        cast_shadow(doc, x, base + 2, h * 0.62, gcol)
    if dead:
        return draw_dead_tree(doc, x, base, h, rnd)
    o = max(3.0, h * 0.02)
    if snow:
        draw_conifer(doc, x, base, h, crown, rnd, o)
        return
    td = tree_trunk_d(x, base, h, rnd)
    doc.toon(td, trunk, shade=lerp(trunk, INK, 0.3), light=lerp(trunk, WHITE, 0.4), o=o * 0.9, sd=max(2.5, h * 0.02))
    # три слоя кроны: дальние кочаны темнее, передний светлее
    layers = [(-0.2, 0.66, 0.24, lerp(crown, INK, 0.28)), (0.2, 0.62, 0.23, lerp(crown, INK, 0.2)),
              (0.0, 0.8, 0.3, crown)]
    for ox, oy, rr, col in layers:
        d = scallop(x + ox * h, base - oy * h, rr * h, 7, rnd, 0.07, 0.92)
        doc.toon(d, col, shade=lerp(col, INK, 0.25), light=lerp(col, WHITE, 0.35), o=o, sd=max(3, h * 0.035))
    # листва-дуги и светлый кочан в верхне-левой части главной кроны
    main = scallop(x, base - 0.8 * h, 0.3 * h, 7, random.Random(int(x)), 0.07, 0.92)

    def leaves():
        hl = scallop(x - 0.1 * h, base - 0.9 * h, 0.12 * h, 5, rnd, 0.1)
        doc.path(hl, fill=lerp(crown, WHITE, 0.3))
        arcs = Pen()
        for i in range(6):
            ax, ay = x + rnd.uniform(-0.2, 0.22) * h, base - rnd.uniform(0.62, 0.92) * h
            arcs.m(ax - 6, ay).q(ax, ay - 5, ax + 6, ay)
        doc.path(arcs, stroke=lerp(crown, INK, 0.35), sw=max(1.6, h * 0.01))
    doc.clipped(main, leaves)


def draw_conifer(doc, x, base, h, crown, rnd, o):
    trunk = (150, 98, 62)
    t = (Pen().m(x - h * 0.05, base).q(x - h * 0.045, base - h * 0.15, x - h * 0.04, base - h * 0.3).l(x + h * 0.04, base - h * 0.3)
         .q(x + h * 0.045, base - h * 0.15, x + h * 0.05, base).z().d())
    doc.toon(t, trunk, shade=lerp(trunk, INK, 0.3), o=o * 0.8, sd=2.5)
    for i in range(3):
        yb = base - h * (0.18 + i * 0.26)
        half = h * (0.3 - i * 0.07)
        apex = (x + rnd.uniform(-2, 2), yb - h * 0.42)
        pen = Pen().m(*apex).q(x + half * 0.55, yb - h * 0.2, x + half, yb)
        k = 4
        for j in range(k):
            a, b = x + half - 2 * half * j / k, x + half - 2 * half * (j + 1) / k
            pen.q((a + b) / 2, yb + h * 0.05 + rnd.uniform(-2, 2), b, yb - 1)
        d = pen.q(x - half * 0.55, yb - h * 0.2, *apex).z().d()
        doc.toon(d, crown, shade=lerp(crown, INK, 0.25), light=lerp(crown, WHITE, 0.3), o=o, sd=max(3, h * 0.03))

        def cap():
            pen2 = Pen().m(apex[0] - half, apex[1] - 4).l(apex[0] + half, apex[1] - 4).l(apex[0] + half, yb - h * 0.17)
            kk = 5
            for j in range(kk):
                a, b = x + half - 2 * half * j / kk, x + half - 2 * half * (j + 1) / kk
                pen2.q((a + b) / 2, yb - h * 0.1 + rnd.uniform(-3, 5), b, yb - h * 0.17)
            doc.path(pen2.l(apex[0] - half, yb - h * 0.17).z().d(), fill=WHITE)
        doc.clipped(d, cap)


def draw_dead_tree(doc, x, base, h, rnd):
    """Голое дерево для грозы: ветви-штрихи на кубических кривых, снизу обводка, сверху «кора»."""
    segs = [(x, base, x + 3, base - h * 0.3, x - 3, base - h * 0.42, x, base - h * 0.55),
            (x, base - h * 0.35, x - h * 0.1, base - h * 0.45, x - h * 0.16, base - h * 0.52, x - h * 0.22, base - h * 0.62),
            (x, base - h * 0.5, x + h * 0.1, base - h * 0.6, x + h * 0.2, base - h * 0.7, x + h * 0.25, base - h * 0.8),
            (x, base - h * 0.55, x - h * 0.03, base - h * 0.7, x - h * 0.08, base - h * 0.85, x - h * 0.08, base - h * 0.95),
            (x + h * 0.14, base - h * 0.66, x + h * 0.2, base - h * 0.66, x + h * 0.26, base - h * 0.62, x + h * 0.3, base - h * 0.62),
            (x - h * 0.16, base - h * 0.52, x - h * 0.2, base - h * 0.5, x - h * 0.26, base - h * 0.5, x - h * 0.3, base - h * 0.46)]
    for w, col in ((14, INK), (7, (96, 72, 88))):
        for s in segs:
            doc.path(Pen().m(s[0], s[1]).c(*s[2:]).d(), stroke=col, sw=w)


# ───────────── мелочи ─────────────

def draw_snowman(doc, x, base, rnd):
    def ball(cx, cy, r):
        d = blob(cx, cy, r, r * 0.97, rnd=rnd, jit=0.03, pts=8)
        doc.toon(d, (250, 252, 255), shade=(206, 222, 244), light=WHITE, o=3.4, sd=max(3, r * 0.2))
    for dx, dy, r in ((0, 24, 32), (0, 70, 24), (0, 104, 17)):
        ball(x + dx, base - dy, r)
    for sgn, dy in ((-1, 94), (1, 88)):                                         # руки-веточки
        arm = Pen().m(x + sgn * 22, base - 74).q(x + sgn * 38, base - 86, x + sgn * 52, base - dy)
        doc.path(arm.d(), stroke=INK, sw=6)
        doc.path(Pen().m(x + sgn * 44, base - 88).q(x + sgn * 48, base - 98, x + sgn * 52, base - 104).d(), stroke=INK, sw=3.5)
    scarf = Pen().m(x - 19, base - 91).q(x, base - 83, x + 19, base - 91).l(x + 20, base - 82).q(x, base - 75, x - 20, base - 83).z().d()
    doc.toon(scarf, (230, 60, 70), shade=(180, 36, 56), o=2.2, sd=3)
    doc.path(Pen().m(x + 10, base - 80).q(x + 14, base - 66, x + 8, base - 58).l(x + 15, base - 59).q(x + 22, base - 70, x + 18, base - 80).z().d(),
             fill=(230, 60, 70), stroke=INK, sw=2)
    for dx in (-6, 6):
        doc.path(blob(x + dx, base - 107, 2.6, 2.6, pts=6), fill=INK)
    doc.path(Pen().m(x, base - 105).q(x + 12, base - 104.5, x + 24, base - 101).q(x + 10, base - 98, x, base - 98).z().d(),
             fill=(255, 140, 40), stroke=INK, sw=2.4)
    for yy in (base - 74, base - 60):
        doc.path(blob(x, yy, 2.5, 2.5, pts=6), fill=INK)
    hat = Pen().m(x - 12, base - 119).q(x - 13, base - 130, x - 9, base - 137).q(x, base - 140, x + 9, base - 137).q(x + 13, base - 130, x + 12, base - 119).z().d()
    brim = Pen().m(x - 21, base - 118).q(x, base - 125, x + 21, base - 118).q(x, base - 114, x - 21, base - 118).z().d()
    doc.path(hat, fill=INK, stroke=INK, sw=3)
    doc.path(brim, fill=INK, stroke=INK, sw=3)


def draw_lamp_body(doc, x, base):
    post = Pen().m(x - 4.5, base).q(x - 4, base - 50, x - 3.5, base - 100).l(x + 3.5, base - 100).q(x + 4, base - 50, x + 4.5, base).z().d()
    doc.toon(post, (60, 64, 90), shade=(40, 42, 70), o=3, sd=2)
    head = Pen().m(x - 12, base - 103).q(x - 15, base - 118, x - 11, base - 126).q(x, base - 132, x + 11, base - 126).q(x + 15, base - 118, x + 12, base - 103).q(x, base - 99, x - 12, base - 103).z().d()
    return head


def draw_puddle(doc, x, y, rnd):
    d = blob(x, y, 70, 12, rnd=rnd, jit=0.05, pts=9)
    doc.toon(d, (150, 200, 240), shade=(110, 168, 220), light=(210, 240, 255), o=3, sd=3)
    doc.path(Pen().m(x - 30, y).q(x, y - 7, x + 30, y).q(x, y + 6, x - 30, y), stroke=WHITE, sw=2)


def draw_drift(doc, x, y, rnd):
    pen = Pen().m(x - 92, y + 40).c(x - 90, y + 10, x - 40, y - 4, x - 6, y - 2).c(x + 30, y - 4, x + 84, y + 8, x + 92, y + 40).z().d()
    doc.toon(pen, (250, 252, 255), shade=(210, 228, 248), light=WHITE, o=3.6, sd=5)


def draw_flower(doc, x, y, col, rnd):
    doc.path(Pen().m(x, y + 15).q(x + rnd.uniform(-4, 4), y + 6, x, y), stroke=(30, 110, 50), sw=3)
    doc.path(Pen().m(x, y + 9).q(x + 8, y + 4, x + 11, y + 6).q(x + 6, y + 11, x, y + 9).z().d(), fill=(60, 160, 70), stroke=INK, sw=1.2)
    doc.path(scallop(x, y - 1, 6.2, 5, rnd, 0.06), fill=col, stroke=INK, sw=2)
    doc.path(blob(x, y - 1, 2.1, 2.1, pts=6), fill=(255, 200, 40))


def tuft_pen(pen, x, y, rnd):
    for dx, hh in ((-5, 10), (0, 15), (5, 11)):
        pen.m(x + dx, y).q(x + dx + rnd.uniform(-3, 3), y - hh * 0.6, x + dx * 1.5, y - hh)


def draw_tuft(doc, x, y, color, rnd):
    pen = Pen()
    tuft_pen(pen, x, y, rnd)
    doc.path(pen.d(), stroke=color, sw=2.4)


# ───────────── сборка слоёв ─────────────

def draw_midground(doc, plan, rnd):
    """Передний план: средний холм с домиками, передний холм, деревья и мелочи по погоде."""
    far, mid, front = plan["ground"]
    snow = plan["snow"]
    draw_hill(doc, plan["pm"], mid, rnd, snow=snow)
    for tx, ty, th_ in plan["mid_trees"]:
        draw_tree(doc, tx, ty, th_, lerp(plan["th"]["crown"], INK, 0.1), snow, rnd, dead=plan["cat"] == "thunder", gcol=mid)
    for h in plan["houses"]:
        cast_shadow(doc, h["x"] + h["wd"] * 0.5, h["base"] + 1, h["wd"] * 1.2, mid)
        draw_house(doc, h, plan, rnd)
    draw_hill(doc, plan["pn"], front, rnd, band=30, snow=snow)
    tuft_col = lerp(front, INK, 0.35)
    if plan["cat"] not in ("snow",):
        pen = Pen()                                                      # все травинки — одним <path>
        for x, y in plan["tufts"]:
            tuft_pen(pen, x, y, rnd)
        doc.path(pen.d(), stroke=tuft_col, sw=2.4)
    for x, y in plan["drifts"]:
        draw_drift(doc, x, y, rnd)
    if plan["snowman"]:
        cast_shadow(doc, plan["snowman"][0], plan["snowman"][1] + 2, 80, front, 0.22)
        draw_snowman(doc, plan["snowman"][0], plan["snowman"][1], rnd)
    for x, y in plan["puddles"]:
        draw_puddle(doc, x, y, rnd)
    for x, y, col in plan["flowers"]:
        draw_flower(doc, x, y, col, rnd)
    for x, y in plan["lamps"]:
        cast_shadow(doc, x, y + 1, 44, front)
        head = draw_lamp_body(doc, x, y)
        doc.path(head, fill=(255, 232, 120), stroke=INK, sw=3)
    for x, y, r in plan["fireflies"]:
        doc.path(blob(x, y, r, r, pts=6), fill=(255, 240, 150))
        doc.path(blob(x, y, r * 0.45, r * 0.45, pts=6), fill=WHITE)
    for tx, ty, h in plan["trees"]:
        draw_tree(doc, tx, ty, h, plan["th"]["crown"], snow, rnd, dead=plan["cat"] == "thunder", gcol=front)


def draw_emitters(doc, plan):
    """Что в пейзаже светится: стёкла окон в сумерках, фонари, светлячки (резкие ядра — в слой свечения).
    Мягкие ореолы не рисуются в SVG: возвращается их список для Pillow-стадии bloom (x, y, rx, ry, цвет, сила)."""
    halos = []
    for h in plan["houses"]:
        if not plan["lit"]:
            break
        win = house_geo(h)["win"]
        cx, cy = sum(p[0] for p in win) / 4, sum(p[1] for p in win) / 4
        halos.append((cx, cy, 34, 34, (255, 190, 80), 0.9))
        doc.path(smooth(win, closed=True, k=0.25), fill=(255, 226, 110))
    for x, y in plan["lamps"]:
        head = draw_lamp_body(Doc_null(), x, y)
        halos.append((x, y - 114, 64, 80, (255, 200, 90), 0.75))
        doc.path(head, fill=(255, 232, 120))
    flies = []
    for x, y, r in plan["fireflies"]:
        halos.append((x, y, r * 2.4, r * 2.4, (255, 230, 120), 0.8))
        flies.append(blob(x, y, r, r, pts=6))
    if flies:
        doc.path("".join(flies), fill=(255, 240, 150))
    return halos


class Doc_null:
    """Приёмник-пустышка: нужен, чтобы получить d головы фонаря, не рисуя столб второй раз."""
    def path(self, *a, **k):
        pass

    def toon(self, *a, **k):
        pass
