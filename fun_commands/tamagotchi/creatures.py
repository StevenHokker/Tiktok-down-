"""Встроенные питомцы, нарисованные кодом: у каждого имени свой персонаж, плюс яйцо в гнезде.

Рисуем на холсте 100x100 «единиц», ноги стоят примерно на y=93. Все персонажи используют общий
набор лиц (`eyes`, `mouth`, `brows`), поэтому стадии, самочувствие и настроение работают у всех:
  состояние: healthy sad weak sick dying dead
  настроение happy: радость от кормления/ласки/игры
  стадия: размер (baby мельче, elder крупнее), у старейшин очки, седые брови и трость
"""
import math
import random

from PIL import Image

from .gfx import OUT, WHITE, Canvas, arc_pts, dark, egg_pts, font, light, mix, spline

BASE = 100
STAGE_SCALE = {"egg": 1.0, "baby": 0.62, "teen": 0.78, "adult": 0.92, "elder": 1.0}


def tint(c, state):
    r, g, b = c[:3]
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    gray = (lum, lum, lum)
    if state == "sad":
        return mix(mix(c, gray, 0.15), (120, 150, 210), 0.08)
    if state == "weak":
        return mix(mix(c, gray, 0.35), WHITE, 0.08)
    if state == "sick":
        return mix(mix(c, gray, 0.2), (140, 205, 90), 0.42)
    if state == "dying":
        return mix(mix(c, gray, 0.55), WHITE, 0.15)
    if state == "dead":
        return mix(gray, (150, 150, 165), 0.5)
    return tuple(c[:3])


class G:
    """Контекст рисования питомца."""

    def __init__(self, c, stage, state, mood):
        self.c, self.stage, self.state, self.mood = c, stage, state, mood
        self.happy = mood == "happy" and state not in ("dying", "dead")
        self.ek = {"baby": 1.22, "teen": 1.08}.get(stage, 1.0)       # у малышей глаза крупнее
        self.eye = None                                              # где были глаза (для очков)
        self.top = (50, 14)                                          # макушка (для нимба)

    def col(self, rgb):
        return tint(rgb, self.state)


# ───────────── мелкие детали ─────────────

def star4(c, x, y, r, color=(255, 232, 110), ow=0.7):
    pts = []
    for i in range(8):
        a = math.pi / 4 * i - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.32
        pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
    c.part(lambda p: p.poly(pts), color, ow=ow, shade=0, hl=0)


def heart(c, x, y, r, color=(255, 92, 132), ow=0.9):
    def fn(p):
        p.ell(x - r * 0.5, y - r * 0.35, r * 0.55, r * 0.55)
        p.ell(x + r * 0.5, y - r * 0.35, r * 0.55, r * 0.55)
        p.poly([(x - r * 1.02, y - r * 0.1), (x + r * 1.02, y - r * 0.1), (x, y + r * 1.0)])
    c.part(fn, color, ow=ow, shade=r * 0.18, hl=r * 0.1)
    c.glint(x - r * 0.55, y - r * 0.5, r * 0.15, r * 0.1)


def drop(c, x, y, r, color=(140, 205, 255)):
    c.part(lambda p: (p.ell(x, y + r * 0.35, r * 0.8, r * 0.85),
                      p.poly([(x - r * 0.62, y + r * 0.1), (x + r * 0.62, y + r * 0.1), (x, y - r * 1.25)])),
           color, ow=0.8, shade=r * 0.2, hl=0.5)


def halo(c, x, y, rx):
    def fn(p):
        p.ell(x, y, rx, rx * 0.3)
        p.ell(x, y, rx * 0.66, rx * 0.15, fill=0)
    c.part(fn, (255, 222, 90), ow=1.0, shade=0.8, hl=0.4)


def limb(g, pts, w, col, ow=1.2):
    g.c.part(lambda p: p.curve(pts, w), col, ow=ow, shade=w * 0.22, hl=0.5)


def organic(cx, cy, rx, ry, n=16, j=0.045, seed=1, pear=0.0):
    """Контур «как у живого»: эллипс с неровностями и (pear) более широким низом."""
    rnd = random.Random(seed)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n - math.pi / 2
        k = 1 + rnd.uniform(-j, j)
        sx = 1 + pear * math.sin(a)
        pts.append((cx + rx * k * sx * math.cos(a), cy + ry * k * math.sin(a)))
    return pts


def fuzzy(cx, cy, rx, ry, n=44, amp=0.075, seed=2):
    """Лохматый контур: зубчики разной длины по краю."""
    rnd = random.Random(seed)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        k = 1 + (amp if i % 2 else -amp * 0.35) * rnd.uniform(0.55, 1.35)
        pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
    return pts


def sheen(g, mask, x, y, rx, ry, a=0.55, rot_blur=None):
    """Мягкий глянцевый блик внутри формы."""
    g.c.soft(mask, lambda p: p.ell(x, y, rx, ry), (255, 255, 255), blur=rot_blur or min(rx, ry) * 0.35, alpha=a)


def belly(g, body, x, y, rx, ry, color, a=0.95):
    """Светлое брюшко с мягким краем вместо резкого овала."""
    g.c.soft(body, lambda p: p.ell(x, y, rx, ry), color, blur=min(rx, ry) * 0.16, alpha=a)


def speckle(g, mask, color, pts, rr=1.0):
    g.c.clip(mask, lambda p: [p.ell(x, y, r * rr) for x, y, r in pts], color)


# ───────────── лицо ─────────────

def _eye(g, ex, ey, r, s, kind, body, iris):
    c, st = g.c, g.state
    if g.happy:
        c.pen(OUT).line(arc_pts(ex, ey + r * 0.4, r * 0.85, r * 0.8, 205, 335, 12), r * 0.42)
        return
    if st == "dead":
        d, w = r * 0.78, r * 0.34
        p = c.pen(OUT)
        p.line([(ex - d, ey - d), (ex + d, ey + d)], w)
        p.line([(ex - d, ey + d), (ex + d, ey - d)], w)
        return
    pupil = (48, 34, 70)
    if kind == "dot":
        c.part(lambda p: p.ell(ex, ey, r * 0.66, r * 0.84), pupil, ow=0, shade=1.4, hl=0, tex=0)
        c.glint(ex - r * 0.2, ey - r * 0.3, r * 0.22, r * 0.27)
        c.glint(ex + r * 0.24, ey + r * 0.28, r * 0.11)
        sclera = None
    else:
        sclera = c.part(lambda p: p.ell(ex, ey, r, r * 1.1), WHITE, ow=1.2, shade=2.0, hl=0.3, tex=0)
        c.soft(sclera, lambda p: p.ell(ex, ey - r * 1.3, r * 1.5, r * 0.8), (120, 96, 160), blur=r * 0.10, alpha=0.34)
        if st == "dying":                              # головокружение: спираль
            pts = []
            for i in range(40):
                a = i * 0.55
                rr = r * 0.12 + r * 0.7 * i / 40
                pts.append((ex + rr * math.cos(a) * s, ey + rr * math.sin(a)))
            c.pen(OUT).line(pts, r * 0.2)
        else:
            tiny = st in ("weak", "sick")
            pr = r * (0.42 if tiny else 0.58)
            px, py = ex - s * r * 0.06, ey + r * (0.22 if st == "sad" else 0.06)
            ir = c.part(lambda p: p.ell(px, py, pr, pr * 1.1), iris or pupil, ow=0.4 if iris else 0, shade=1.6 if iris else 0, hl=0, tex=0)
            if iris:
                c.soft(ir, lambda p: p.ell(px, py + pr * 0.55, pr * 0.8, pr * 0.5), light(iris, 0.55), blur=pr * 0.16, alpha=0.8)
                c.part(lambda p: p.ell(px, py + pr * 0.1, pr * 0.55, pr * 0.62), pupil, ow=0, shade=0, hl=0, tex=0)
            c.glint(px - pr * 0.35, py - pr * 0.4, pr * 0.34, pr * 0.38)
            c.glint(px + pr * 0.38, py + pr * 0.45, pr * 0.16)
    if st in ("sad", "weak", "sick", "dying") and sclera is not None:
        # веко
        if st == "sad":
            y_in, y_out = ey - r * 0.55, ey + r * 0.05
        elif st == "dying":
            y_in = y_out = ey - r * 0.05
        else:
            y_in = y_out = ey - r * 0.02
        x_in, x_out = ex - s * r * 1.3, ex + s * r * 1.3
        poly = [(x_in, y_in), (x_out, y_out), (x_out, ey - r * 2), (x_in, ey - r * 2)]
        c.clip(sclera, lambda p: p.poly(poly), body)
        c.pen(OUT).line([(x_in, y_in), (x_out, y_out)], r * 0.18, caps=False)
    if st == "sad":
        drop(c, ex + s * r * 0.5, ey + r * 1.35, r * 0.34)


def eyes(g, x, y, gap, r, kind="big", body=(230, 230, 230), iris=None):
    r *= g.ek
    g.eye = (x, y, gap, r)
    for s in (-1, 1):
        _eye(g, x + s * gap / 2, y, r, s, kind, body, iris)


def brows(g, kind="angry", col=OUT, w=None, lift=1.7):
    if g.eye is None or g.state == "dead":
        return
    x, y, gap, r = g.eye
    st = g.state
    if g.happy:
        kind = "up"
    elif st in ("sad", "weak", "sick", "dying"):
        kind = "sad"
    w = w or r * 0.46
    for s in (-1, 1):
        ex = x + s * gap / 2
        if kind == "angry":
            a, b = (ex + s * r * 0.95, y - r * lift), (ex - s * r * 0.7, y - r * (lift - 0.55))
        elif kind == "sad":
            a, b = (ex + s * r * 0.95, y - r * (lift - 0.5)), (ex - s * r * 0.75, y - r * (lift + 0.2))
        elif kind == "up":
            a, b = (ex + s * r * 0.9, y - r * (lift - 0.1)), (ex - s * r * 0.9, y - r * (lift + 0.1))
        else:
            a, b = (ex + s * r * 0.9, y - r * (lift - 0.15)), (ex - s * r * 0.9, y - r * (lift - 0.15))
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - r * 0.12)
        g.c.pen(col).line(spline([a, mid, b], closed=False, n=6), w)


def cheeks(g, x, y, gap, r, color=(255, 120, 150)):
    if g.state in ("healthy", "sad") or g.happy:
        for s_ in (-1, 1):
            g.c.blush(x + s_ * gap / 2, y, r * 1.25, r * 0.78, mix(color, g.col((255, 200, 200)), 0.1), alpha=0.62)


def _dmouth(g, x, y, w, depth, fangs=False, tongue=True, teeth=False):
    c = g.c
    pts = arc_pts(x, y, w, depth, 0, 180, 18)
    inner = c.part(lambda p: p.poly(pts), (92, 26, 52), ow=1.0, shade=1.8, hl=0, tex=0)
    if tongue:
        c.soft(inner, lambda p: p.ell(x, y + depth * 0.95, w * 0.62, depth * 0.55), (255, 124, 150), blur=depth * 0.10, alpha=0.95)
        c.soft(inner, lambda p: p.ell(x - w * 0.12, y + depth * 0.78, w * 0.22, depth * 0.14), (255, 196, 210), blur=depth * 0.06, alpha=0.7)
    if teeth:
        c.clip(inner, lambda p: p.rrect(x - w, y - 1, x + w, y + depth * 0.3, 0.6), WHITE)
    if fangs:
        for s in (-1, 1):
            c.part(lambda p, s=s: p.poly([(x + s * w * 0.72, y), (x + s * w * 0.42, y), (x + s * w * 0.57, y + depth * 0.5)]),
                   WHITE, ow=0.6, shade=0.8, hl=0, tex=0)


def mouth(g, x, y, w, fangs=False, teeth=False):
    c, st = g.c, g.state
    if g.happy:
        _dmouth(g, x, y - w * 0.15, w * 1.05, w * 0.95, fangs, True, teeth)
    elif st == "dead":
        c.pen(OUT).line([(x - w * 0.6, y), (x + w * 0.6, y)], 1.0)
        c.part(lambda p: p.rrect(x + w * 0.05, y, x + w * 0.55, y + w * 0.9, w * 0.22), (255, 130, 150), ow=0.8, shade=0, hl=0)
    elif st == "dying":
        c.part(lambda p: p.ell(x, y + w * 0.1, w * 0.26, w * 0.34), (92, 26, 52), ow=0.9, shade=0, hl=0)
    elif st == "sick":
        pts = [(x - w * 0.7 + i * w * 0.35, y + (w * 0.12 if i % 2 else -w * 0.12)) for i in range(5)]
        c.pen(OUT).line(pts, 1.0)
        c.part(lambda p: p.rrect(x + w * 0.1, y + w * 0.1, x + w * 0.5, y + w * 0.75, w * 0.2), (130, 210, 100), ow=0.8, shade=0, hl=0)
    elif st == "weak":
        c.pen(OUT).line(spline([(x - w * 0.5, y), (x - w * 0.15, y + w * 0.12), (x + w * 0.2, y - w * 0.1), (x + w * 0.5, y + w * 0.05)],
                               closed=False, n=6), 1.0)
    elif st == "sad":
        c.pen(OUT).line(arc_pts(x, y + w * 0.55, w * 0.62, w * 0.45, 205, 335, 12), 1.1)
    else:
        _dmouth(g, x, y - w * 0.1, w * 0.78, w * 0.62, fangs, True, teeth)


def fx(g):
    """Эффекты состояния над питомцем и вокруг."""
    c, st = g.c, g.state
    tx, ty = g.top
    if st == "weak":
        drop(c, tx + 15, ty + 8, 2.6)
    elif st == "sick":
        for dx, dy, rr in ((-16, 10, 3.0), (17, 14, 2.3), (12, 2, 1.6)):
            c.part(lambda p, dx=dx, dy=dy, rr=rr: p.ell(tx + dx, ty + dy, rr), (160, 225, 110), ow=0.7, shade=0, hl=0)
            c.glint(tx + dx - rr * 0.3, ty + dy - rr * 0.3, rr * 0.28)
    elif st == "dying":
        for k in range(3):
            a = k * 2.1 + 0.4
            star4(c, tx + 17 * math.cos(a), ty + 8 + 6 * math.sin(a), 3.0, (255, 240, 150))
        halo(c, tx, ty - 5, 11)
    elif st == "dead":
        halo(c, tx, ty - 5, 12)


def elder(g):
    """Очки, седые брови и трость."""
    if g.stage != "elder" or g.eye is None or g.state == "dead":
        return
    c = g.c
    x, y, gap, r = g.eye
    for s in (-1, 1):
        ex = x + s * gap / 2
        c.pen(OUT).line(arc_pts(ex, y, r * 1.28, r * 1.36, 0, 360, 28), 1.05)
        c.pen(OUT).line(arc_pts(ex, y, r * 1.28, r * 1.36, 215, 260, 6), 0.4)
        c.part(lambda p, ex=ex, s=s: p.curve([(ex - s * r * 0.4, y - r * 1.45), (ex + s * r * 0.4, y - r * 1.8), (ex + s * r * 1.4, y - r * 1.4)], r * 0.55),
               (246, 246, 250), ow=0.9, shade=0.4, hl=0)
    c.pen(OUT).line([(x - gap / 2 + r * 1.28, y), (x + gap / 2 - r * 1.28, y)], 0.9)
    pts = [(89, 94), (89, 66), (87, 61), (82, 60), (80, 64)]
    c.part(lambda p: p.curve(pts, 2.4), (150, 100, 60), ow=0.9, shade=0.6, hl=0.4)


def finish(g):
    elder(g)
    fx(g)


# ───────────── яйцо в гнезде ─────────────

def draw_egg(g, base):
    c, st = g.c, g.state
    shell = g.col((252, 246, 232))
    spot = g.col(base)
    straw = g.col((214, 160, 92))
    straw_d = dark(straw, 0.3)
    # задняя часть гнезда: солома торчит во все стороны
    c.part(lambda p: p.ell(50, 83, 41, 10.5), straw_d, ow=1.3, shade=0, hl=0, tex=0.6)
    rnd = random.Random(4)
    for i in range(34):
        a = math.pi * (1 + i / 33.0)
        x0, y0 = 50 + 34 * math.cos(a), 82 + 7 * math.sin(a)
        x1, y1 = 50 + (42 + rnd.uniform(-3, 5)) * math.cos(a), 82 + (13 + rnd.uniform(0, 6)) * math.sin(a)
        c.pen(mix(straw, light(straw, 0.35), rnd.random())).line(spline([(x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2 - 2), (x1, y1)], closed=False, n=4), 1.1)
    pts = egg_pts(50, 58, 25, 33)
    e = c.part(lambda p: p.poly(pts), shell, ow=1.5, shade=4.0, hl=1.6, tex=0.5)
    c.soft(e, lambda p: p.ell(58, 76, 22, 14), mix(shell, (210, 176, 140), 0.5), blur=3.0, alpha=0.55)
    # пятна разной формы и размера, без «идеальных кружков»
    rnd = random.Random(9)
    for i in range(11):
        dx, dy = rnd.uniform(-19, 19), rnd.uniform(-26, 24)
        if (dx / 21.0) ** 2 + (dy / 30.0) ** 2 > 1:
            continue
        rr = rnd.uniform(1.8, 5.2)
        rot = rnd.uniform(0, math.pi)
        blob = [(50 + dx + rr * math.cos(rot + t) * (1 + 0.35 * math.sin(3 * t + i)), 58 + dy + rr * 0.72 * math.sin(rot + t) * (1 + 0.35 * math.cos(2 * t))) for t in [k * 0.52 for k in range(12)]]
        c.clip(e, lambda p, blob=blob: p.blob(blob), mix(spot, WHITE, 0.1 * (i % 3)))
    c.soft(e, lambda p: p.rrect(24, 53, 76, 56, 1), mix(spot, WHITE, 0.2), blur=0.6, alpha=0.5)
    if st in ("sad", "weak", "sick", "dying", "dead"):
        zig = [(40, 34), (46, 42), (42, 49), (51, 56), (46, 63)]
        n = "sad weak sick dying dead".split().index(st)
        c.pen(OUT).line(zig, 1.0 + 0.3 * n / 2)
        c.pen(light(shell, 0.6)).line([(x + 1, y) for x, y in zig], 0.5)
    sheen(g, e, 40, 40, 4, 9, 0.85)
    c.glint(36, 31, 1.4, 2.4)
    # передняя стенка гнезда, сплетённая из соломы
    front = c.part(lambda p: p.poly(arc_pts(50, 82, 40, 13.5, 0, 180, 26)), straw, ow=1.4, shade=2.6, hl=1.0, tex=0.9)
    c.clip(front, lambda p: [p.line([(x, 76), (x - 5, 100)], 1.0) for x in range(10, 92, 6)], straw_d)
    c.clip(front, lambda p: [p.line(spline([(10, 82 + r * 4), (50, 87 + r * 4), (90, 82 + r * 4)], closed=False, n=8), 0.9) for r in range(4)], light(straw, 0.28))
    if st == "healthy":
        star4(c, 78, 28, 4.0)
        star4(c, 22, 44, 2.6, (255, 255, 255))
    g.top = (50, 26)
    fx(g)


def draw_blob(g, base):
    """Запасной питомец: пушистый желейный колобок с ушками."""
    c = g.c
    B = g.col(base)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob([(50 + s * 11, 40), (50 + s * 22, 20), (50 + s * 33, 24), (50 + s * 29, 46)]), B, ow=1.3, shade=2.0, hl=0.6)
        c.part(lambda p, s=s: p.blob([(50 + s * 17, 38), (50 + s * 24, 27), (50 + s * 29, 30), (50 + s * 26, 42)]), light(B, 0.45), ow=0, shade=0.8, hl=0, tex=0)
    body = c.part(lambda p: p.blob(organic(50, 64, 33, 30, n=15, j=0.04, seed=3, pear=0.1)), B, ow=1.5, shade=3.8)
    c.fur(body, dark(B, 0.2), n=80, length=2.4, width=0.45, seed=4)
    c.fur(body, light(B, 0.4), n=50, length=2.0, width=0.4, seed=5, bias=(0.3, -1.0))
    belly(g, body, 50, 80, 19, 13, light(B, 0.42))
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob(organic(50 + s * 15, 92, 9, 4.4, n=10, seed=6 + s)), dark(B, 0.2), ow=1.1, shade=1.4)
    eyes(g, 50, 60, 24, 8.5)
    brows(g, "neutral", lift=1.6)
    cheeks(g, 50, 70, 38, 4.5)
    mouth(g, 50, 72, 7)
    sheen(g, body, 36, 48, 7, 11, 0.5)
    g.top = (50, 30)


def draw_leech(g, base=None):
    """хуесос: сердитая фиолетовая пиявка с присоской вместо рта."""
    c = g.c
    B, Lt, Dk = g.col((158, 84, 205)), g.col((226, 152, 240)), g.col((112, 52, 156))
    for s in (-1, 1):
        limb(g, [(50 + s * 25, 58), (50 + s * 33, 66), (50 + s * 38, 72)], 8, B)
        c.part(lambda p, s=s: p.blob(organic(50 + s * 14, 92, 11, 5.4, n=10, seed=5 + s)), Dk, ow=1.2, shade=1.6)
    body = c.part(lambda p: p.blob([(50, 17), (70, 25), (81, 47), (77, 72), (66, 90), (50, 94), (34, 90), (23, 72), (19, 47), (30, 25)]),
                  B, ow=1.5, shade=3.8, hl=1.2)
    # складки сегментов: тёмная бороздка и светлый «валик» под ней
    for y in (58, 69, 80):
        line = spline([(15, y), (50, y + 7), (85, y)], closed=False, n=10)
        c.soft(body, lambda p, line=line: p.line(line, 2.6, caps=False), Dk, blur=0.5, alpha=0.85)
        c.soft(body, lambda p, line=line: p.line([(x, yy + 2.6) for x, yy in line], 1.5, caps=False), Lt, blur=0.5, alpha=0.5)
    belly(g, body, 50, 75, 20, 16, Lt)
    for k in range(3):                                                  # складочки на брюшке
        c.soft(body, lambda p, k=k: p.line(spline([(38, 68 + k * 7), (50, 71 + k * 7), (62, 68 + k * 7)], closed=False, n=6), 1.2, caps=False), mix(Lt, Dk, 0.4), blur=0.35, alpha=0.7)
    speckle(g, body, light(B, 0.28), [(30, 40, 1.8), (70, 36, 1.4), (33, 53, 1.2), (69, 55, 1.6), (26, 66, 1.2), (75, 68, 1.3), (44, 26, 1.0), (60, 23, 1.3), (80, 50, 1.0)])
    speckle(g, body, dark(B, 0.25), [(31, 41, 0.8), (71, 37, 0.6), (70, 56, 0.8), (27, 67, 0.6)])
    sheen(g, body, 33, 32, 5.5, 13, 0.6)
    sheen(g, body, 66, 24, 2.6, 5, 0.4)
    eyes(g, 50, 36, 22, 8.2)
    brows(g, "angry", lift=1.8)
    # присоска-рот: губа, горло и два ряда зубов
    open_r = {"healthy": 9.5, "sad": 8, "weak": 7, "sick": 7, "dying": 5.5, "dead": 6}[g.state] + (1.8 if g.happy else 0)
    my = 56
    lip = c.part(lambda p: p.ell(50, my, open_r + 2.9), (240, 126, 160), ow=1.2, shade=2.4, hl=1.0, tex=0.4)
    c.soft(lip, lambda p: p.ell(46, my - open_r * 0.9, open_r * 0.7, open_r * 0.25), (255, 214, 226), blur=0.5, alpha=0.7)
    inner = c.part(lambda p: p.ell(50, my, open_r), (86, 18, 52), ow=1.0, shade=2.4, hl=0, tex=0)
    c.soft(inner, lambda p: p.ell(50, my + open_r * 0.1, open_r * 0.62, open_r * 0.62), (150, 40, 90), blur=open_r * 0.12, alpha=0.8)
    n = 14
    for i in range(n):
        a = 2 * math.pi * i / n
        r0, r1 = open_r, open_r * 0.64
        pt = lambda r, da: (50 + r * math.cos(a + da), my + r * math.sin(a + da))
        c.part(lambda p, pt=pt, r0=r0, r1=r1: p.poly([pt(r0, -0.13), pt(r0, 0.13), pt(r1, 0)]), WHITE, ow=0.35, shade=0.6, hl=0, tex=0)
    for i in range(9):
        a = 2 * math.pi * (i + 0.5) / 9
        r0, r1 = open_r * 0.64, open_r * 0.36
        pt = lambda r, da: (50 + r * math.cos(a + da), my + r * math.sin(a + da))
        c.pen((255, 236, 240)).poly([pt(r0, -0.16), pt(r0, 0.16), pt(r1, 0)])
    c.soft(inner, lambda p: p.ell(50, my + open_r * 0.14, open_r * 0.36, open_r * 0.30), (255, 130, 160), blur=open_r * 0.08, alpha=0.95)
    if g.state == "dead":
        c.pen(OUT).line([(44, my - 4), (56, my + 4)], 1.0)
        c.pen(OUT).line([(44, my + 4), (56, my - 4)], 1.0)
    if g.happy:
        drop(c, 62, my + 12, 2.2, (190, 230, 255))
    elif g.state == "healthy":                                          # капелька слизи из пасти
        drop(c, 55, my + open_r + 6, 1.5, (200, 240, 255))
    cheeks(g, 50, 46, 42, 4.2, (255, 130, 190))
    g.top = (50, 15)


def draw_imp(g, base=None):
    """чертоплет: красный чёртик, у которого на голове цветёт чертополох."""
    c = g.c
    R, Dk = g.col((236, 84, 78)), g.col((150, 36, 56))
    Gr, Pu = g.col((96, 172, 92)), g.col((170, 90, 220))
    # хвост со стрелкой
    c.part(lambda p: p.curve([(74, 82), (86, 86), (93, 76), (91, 64)], 2.6), Dk, ow=1.0, shade=1.0, hl=0.3)
    c.part(lambda p: p.blob([(91, 56), (86, 66), (91, 64), (97, 67), (95, 60)]), Dk, ow=1.0, shade=0.8, hl=0, tex=0)
    # листья чертополоха у ног: зубчатые
    for s in (-1, 1):
        lf = [(50 + s * 10, 94), (50 + s * 22, 86), (50 + s * 36, 78), (50 + s * 31, 85), (50 + s * 41, 85), (50 + s * 33, 90), (50 + s * 42, 92), (50 + s * 22, 97)]
        c.part(lambda p, lf=lf: p.poly(lf), Gr, ow=1.1, shade=1.6, hl=0.6)
        c.pen(light(Gr, 0.4)).line([(50 + s * 12, 93), (50 + s * 36, 82)], 0.6)
    for s in (-1, 1):
        limb(g, [(50 + s * 26, 66), (50 + s * 33, 71), (50 + s * 38, 77)], 7, R)
        c.part(lambda p, s=s: p.blob(organic(50 + s * 13, 91, 9.4, 5, n=10, seed=3 + s)), Dk, ow=1.2, shade=1.4)
    for s in (-1, 1):                                       # рожки: изогнутые, с ребристостью
        horn = c.part(lambda p, s=s: p.blob([(50 + s * 15, 44), (50 + s * 22, 33), (50 + s * 30, 23), (50 + s * 36, 17), (50 + s * 33, 31), (50 + s * 28, 46)]), Dk, ow=1.2, shade=1.8, hl=0.6)
        c.clip(horn, lambda p, s=s: [p.line([(50 + s * (19 + i * 3.4), 44 - i * 6), (50 + s * (28 + i * 3.4), 41 - i * 6)], 0.9) for i in range(4)], dark(Dk, 0.3))
        c.soft(horn, lambda p, s=s: p.ell(50 + s * 33, 21, 3, 4), (255, 190, 180), blur=0.6, alpha=0.6)
    body = c.part(lambda p: p.blob(organic(50, 66, 30, 28, n=16, j=0.035, seed=7, pear=0.1)), R, ow=1.5, shade=3.8)
    belly(g, body, 50, 80, 19, 11, light(R, 0.36))
    c.clip(body, lambda p: [p.line(arc_pts(x, y, 3.4, 2.6, 15, 165, 6), 0.45) for y in (54, 62, 70, 78) for x in range(24 + (y % 2) * 3, 80, 7)], dark(R, 0.16))
    sheen(g, body, 36, 52, 5, 9, 0.5)
    # чертополох: чашелистики с прожилками и колючие лепестки
    c.part(lambda p: p.blob(organic(50, 40, 14, 10.5, n=12, j=0.03, seed=2)), Gr, ow=1.3, shade=2.4, hl=0.8)
    for i in range(-3, 4):
        c.part(lambda p, i=i: p.blob([(50 + i * 3.0, 36), (50 + i * 5.2 - 0.8, 24 - abs(i) * 0.9), (50 + i * 6.6, 15 - abs(i) * 0.9), (50 + i * 5.4 + 1.2, 26 - abs(i) * 0.9), (50 + i * 3.0 + 3.4, 36)]),
               Pu if i % 2 else light(Pu, 0.25), ow=0.7, shade=0.9, hl=0.3, tex=0)
    c.pen(dark(Gr, 0.3)).line([(40, 40), (50, 46), (60, 40)], 0.9)
    c.pen(dark(Gr, 0.3)).line([(44, 36), (50, 42), (56, 36)], 0.9)
    c.pen(light(Gr, 0.3)).line([(42, 38), (50, 44)], 0.5)
    eyes(g, 50, 61, 22, 7.2, iris=(255, 196, 40))
    brows(g, "angry", lift=1.7)
    cheeks(g, 50, 70, 38, 4, (255, 150, 120))
    mouth(g, 50, 71, 8.5, fangs=True)
    g.top = (50, 14)


def draw_surfer(g, base=None):
    """сын амелиуса: калифорнийский чилл-пацан в очках, кепке и гавайке."""
    c = g.c
    T, Sh, Cap = g.col((246, 178, 104)), g.col((54, 190, 190)), g.col((250, 250, 255))
    # доска с полосой и плавником
    board = c.part(lambda p: p.blob(organic(18, 62, 9.4, 33, n=14, j=0.012, seed=9)), g.col((255, 120, 110)), ow=1.4, shade=2.6, hl=1.0)
    c.clip(board, lambda p: p.line([(18, 30), (18, 94)], 2.6), g.col((255, 255, 255)))
    c.soft(board, lambda p: p.ell(15.5, 46, 1.8, 12), (255, 255, 255), blur=0.5, alpha=0.6)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob(organic(50 + s * 13, 92, 10.4, 5, n=10, seed=4 + s)), g.col((250, 250, 255)), ow=1.2, shade=1.6)
    limb(g, [(26, 66), (23, 69), (20, 72)], 7, T)
    limb(g, [(74, 66), (80, 70), (84, 74)], 7, T)
    body = c.part(lambda p: p.blob([(50, 28), (72, 38), (79, 62), (72, 86), (50, 92), (28, 86), (21, 62), (28, 38)]), T, ow=1.5, shade=3.8)
    shirt = lambda p: p.poly([(10, 64), (90, 64), (90, 100), (10, 100)])
    c.clip(body, shirt, Sh)
    c.soft(body, lambda p: p.ell(36, 76, 8, 12), light(Sh, 0.3), blur=1.2, alpha=0.5)
    for fx_, fy_, rr in ((32, 72, 4.4), (66, 71, 4.0), (50, 80, 4.6), (42, 88, 3.6), (60, 89, 3.8)):    # гибискусы
        petals = lambda p, fx_=fx_, fy_=fy_, rr=rr: [p.ell(fx_ + rr * 0.78 * math.cos(a), fy_ + rr * 0.78 * math.sin(a), rr * 0.66) for a in [i * 2 * math.pi / 5 + 0.3 for i in range(5)]]
        c.clip(body, petals, g.col((255, 226, 110)))
        c.clip(body, lambda p, fx_=fx_, fy_=fy_, rr=rr: p.ell(fx_, fy_, rr * 0.32), g.col((255, 120, 120)))
    for dx, dy in ((38, 94), (63, 77), (28, 80)):                                    # листики между цветами
        c.clip(body, lambda p, dx=dx, dy=dy: p.blob([(dx, dy), (dx + 3, dy - 3), (dx + 7, dy - 1), (dx + 3, dy + 2)]), dark(Sh, 0.2))
    for k, y in enumerate((70, 82, 90)):                                             # складки ткани
        c.soft(body, lambda p, y=y: p.line(spline([(24, y), (50, y + 3), (76, y)], closed=False, n=6), 1.8, caps=False), dark(Sh, 0.32), blur=0.6, alpha=0.4)
    c.pen(OUT).line([(40, 64), (50, 74), (60, 64)], 1.0)
    c.part(lambda p: p.poly([(40, 64), (50, 75), (46, 64)]), light(Sh, 0.2), ow=0.5, shade=0.6, hl=0, tex=0)
    c.part(lambda p: p.poly([(60, 64), (50, 75), (54, 64)]), dark(Sh, 0.12), ow=0.5, shade=0.6, hl=0, tex=0)
    # выгоревшие прядки из-под кепки
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob([(50 + s * 23, 36), (50 + s * 27, 42), (50 + s * 26, 50), (50 + s * 22, 45)]), g.col((232, 186, 96)), ow=0.9, shade=1.0, hl=0.3, tex=0.6)
    # кепка со швами и пуговкой
    cap = c.part(lambda p: p.poly(arc_pts(50, 38, 25, 22, 180, 360, 24)), Cap, ow=1.4, shade=3.0, hl=1.0, tex=0.8)
    c.soft(cap, lambda p: p.ell(40, 24, 7, 4), (255, 255, 255), blur=0.8, alpha=0.7)
    c.part(lambda p: p.blob([(50, 36), (68, 36), (84, 38), (88, 43), (70, 44), (50, 42)]), g.col((240, 70, 70)), ow=1.2, shade=1.6, hl=0.6)
    c.pen(OUT).line(spline([(50, 16), (47, 26), (45, 37)], closed=False, n=6), 0.7)
    c.pen(OUT).line(spline([(50, 16), (54, 26), (58, 37)], closed=False, n=6), 0.7)
    c.part(lambda p: p.ell(50, 16, 2), g.col((240, 70, 70)), ow=0.6, shade=0.6, hl=0, tex=0)
    # очки
    ex = 22
    for s in (-1, 1):
        lens = c.part(lambda p, s=s: p.blob([(50 + s * ex / 2 - 10, 42), (50 + s * ex / 2 + 10, 42), (50 + s * ex / 2 + 9, 52), (50 + s * ex / 2 + 4, 56), (50 + s * ex / 2 - 4, 56), (50 + s * ex / 2 - 9, 52)]),
                      (36, 32, 52), ow=1.2, shade=1.4, hl=0, tex=0)
        c.soft(lens, lambda p, s=s: p.ell(50 + s * ex / 2 + 3, 52, 8, 3.6), (120, 100, 170), blur=0.8, alpha=0.7)
        c.clip(lens, lambda p, s=s: p.poly([(50 + s * ex / 2 - 6, 56), (50 + s * ex / 2 - 1, 40), (50 + s * ex / 2 + 2, 40), (50 + s * ex / 2 - 3, 56)]), (150, 140, 190))
    c.pen(OUT).line([(50 - 1.5, 46), (50 + 1.5, 46)], 1.2)
    g.eye = (50, 48, ex, 6.5 * g.ek)
    if g.state == "dead":
        for s in (-1, 1):
            px = 50 + s * ex / 2
            c.pen(WHITE).line([(px - 4, 44), (px + 4, 52)], 1.1)
            c.pen(WHITE).line([(px - 4, 52), (px + 4, 44)], 1.1)
    elif g.state in ("sad", "dying") and not g.happy:
        for s in (-1, 1):
            drop(c, 50 + s * ex / 2 + s * 5, 61, 2.1)
    elif g.state in ("weak", "sick"):
        c.pen(WHITE).line([(30, 50), (36, 45)], 0.9)
    else:
        for s in (-1, 1):
            c.pen((250, 250, 255)).line([(50 + s * ex / 2 - 6, 52), (50 + s * ex / 2 - 2, 44)], 0.9)
    mouth(g, 50, 63, 6.5, teeth=True)
    cheeks(g, 50, 58, 42, 3.6, (255, 130, 120))
    c.blush(50, 54, 2.8, 1.8, (255, 150, 120), alpha=0.5)                             # загорелый носик
    g.eye = None if g.stage != "elder" else (50, 48, ex, 6.5)
    g.top = (50, 14)


def draw_vacuum(g, base=None):
    """пердун пылесосить: пылесос на колёсах, оставляющий за собой зелёное облачко."""
    c = g.c
    Rd, Gy = g.col((228, 72, 78)), g.col((88, 92, 112))
    puffs = [(14, 74, 7), (8, 66, 5.5), (18, 64, 5), (6, 78, 4)] if not g.happy else [(14, 74, 9), (6, 64, 7), (19, 62, 6.5), (4, 78, 5.5), (12, 86, 4)]
    for x, y, r in puffs:                                     # пушистое облачко: пузыри с бликами и мягкой тенью
        pf = c.part(lambda p, x=x, y=y, r=r: p.ell(x, y, r), mix(g.col((156, 214, 96)), WHITE, 0.1), ow=1.0, shade=2.0, hl=0.8, tex=0.5)
        c.soft(pf, lambda p, x=x, y=y, r=r: p.ell(x - r * 0.3, y - r * 0.35, r * 0.4, r * 0.3), (255, 255, 255), blur=r * 0.1, alpha=0.7)
    for dy in (-6, 0, 6):
        c.pen(OUT).line(spline([(24, 58 + dy), (28, 55 + dy), (24, 52 + dy)], closed=False, n=5), 0.7)
    # гофрированный шланг
    hose = c.part(lambda p: p.curve([(76, 54), (92, 58), (94, 76), (86, 88)], 5.6), Gy, ow=1.3, shade=2.0, hl=0.8)
    c.clip(hose, lambda p: [p.line([(x - 3, y - 3), (x + 3, y + 3)], 1.0) for x, y in spline([(76, 54), (92, 58), (94, 76), (86, 88)], closed=False, n=7)[::3]], dark(Gy, 0.3))
    c.part(lambda p: p.rrect(80, 86, 98, 93, 2.5), dark(Gy, 0.2), ow=1.2, shade=1.2, hl=0.5)
    for x in (84, 89, 94):
        c.pen(dark(Gy, 0.5)).line([(x, 88), (x, 91.5)], 0.7)
    # ручка с резиновой накладкой
    c.part(lambda p: p.curve([(34, 30), (40, 20), (60, 20), (66, 30)], 3.8), Gy, ow=1.2, shade=1.6, hl=0.7)
    c.part(lambda p: p.rrect(42, 17.5, 58, 22.5, 2), dark(Gy, 0.25), ow=0.9, shade=0.8, hl=0.3, tex=0)
    body = c.part(lambda p: p.rrect(20, 28, 80, 86, 20), Rd, ow=1.5, shade=4.0, hl=1.4)
    c.soft(body, lambda p: p.rrect(20, 28, 80, 41, 10), light(Rd, 0.35), blur=1.2, alpha=0.9)
    c.soft(body, lambda p: p.rrect(20, 78, 80, 90, 4), dark(Rd, 0.35), blur=1.0, alpha=0.9)
    sheen(g, body, 29, 52, 2.6, 15, 0.62)                              # глянцевая полоса сбоку
    for i in range(3):                                                  # вентиляционные щели
        c.part(lambda p, i=i: p.rrect(40, 31.5 + i * 2.6, 60, 33 + i * 2.6, 0.7), dark(Rd, 0.45), ow=0, shade=0, hl=0, tex=0)
    for bx, by in ((26, 34), (74, 34), (26, 82), (74, 82)):             # болтики
        c.part(lambda p, bx=bx, by=by: p.ell(bx, by, 1.5), mix(Gy, WHITE, 0.4), ow=0.5, shade=0.5, hl=0, tex=0)
        c.pen(dark(Gy, 0.4)).line([(bx - 0.8, by), (bx + 0.8, by)], 0.35)
    c.pen(dark(Rd, 0.3)).line(spline([(32, 85), (38, 83), (36, 80)], closed=False, n=4), 0.5)   # царапинка
    win = c.part(lambda p: p.ell(50, 71, 11), g.col((196, 238, 255)), ow=1.4, shade=2.4, hl=0, tex=0)
    c.soft(win, lambda p: p.ell(50, 78, 9, 5), g.col((150, 120, 90)), blur=1.2, alpha=0.5)
    c.clip(win, lambda p: [p.ell(x, y, r) for x, y, r in ((46, 74, 1.6), (53, 70, 1.3), (50, 78, 1.4), (55, 76, 1.0), (45, 68, 1.0))], (150, 120, 90))
    c.glint(46, 66, 2.6, 1.6)
    c.pen((255, 255, 255)).line(arc_pts(50, 71, 8, 8, 200, 250, 6), 0.7)
    for x in (30, 70):                                                  # колёса с протектором и колпаками
        wl = c.part(lambda p, x=x: p.ell(x, 89, 8.4), (58, 56, 70), ow=1.3, shade=2.4, hl=0.8)
        c.clip(wl, lambda p, x=x: [p.line([(x + 8.4 * math.cos(a), 89 + 8.4 * math.sin(a)), (x + 6.2 * math.cos(a), 89 + 6.2 * math.sin(a))], 0.8, caps=False) for a in [i * math.pi / 6 for i in range(12)]], (30, 28, 40))
        c.part(lambda p, x=x: p.ell(x, 89, 3.6), (190, 190, 205), ow=0.8, shade=1.0, hl=0.4, tex=0)
        c.pen((120, 120, 140)).ell(x, 89, 1.2)
    eyes(g, 50, 45, 22, 8)
    brows(g, "neutral", lift=1.6)
    cheeks(g, 50, 54, 38, 4)
    mouth(g, 50, 56, 6.5)
    g.top = (50, 17)


def draw_polytech(g, base=None):
    """алабуга политех: робот-студент в каске, с шестерёнкой и дипломом."""
    c = g.c
    Bl, Lt = g.col((104, 158, 224)), g.col((150, 196, 245))
    Yl = g.col((252, 200, 44))
    Mt = g.col((170, 178, 196))
    for s in (-1, 1):                                                   # ноги-поршни
        c.part(lambda p, s=s: p.rrect(50 + s * 13 - 7, 82, 50 + s * 13 + 7, 94, 3), dark(Bl, 0.3), ow=1.2, shade=2.0, hl=0.6)
        c.part(lambda p, s=s: p.rrect(50 + s * 13 - 4.6, 80, 50 + s * 13 + 4.6, 85, 1.5), Mt, ow=0.8, shade=0.8, hl=0.3, tex=0)
    for s in (-1, 1):                                                   # руки: шарнир и трубка
        limb(g, [(50 + s * 22, 68), (50 + s * 28, 73), (50 + s * 33, 78)], 6, Lt)
        c.part(lambda p, s=s: p.ell(50 + s * 22, 67, 3.6), Mt, ow=0.9, shade=1.2, hl=0.5, tex=0)
        c.part(lambda p, s=s: p.ell(50 + s * 34, 79, 3.4), Mt, ow=0.9, shade=1.2, hl=0.5, tex=0)
    # диплом со свитком и сургучной печатью
    roll = c.part(lambda p: p.rrect(78, 64, 84, 90, 2.5), g.col((255, 244, 214)), ow=1.2, shade=1.8, hl=0.5, tex=0.5)
    c.part(lambda p: p.ell(81, 64.5, 3.2, 1.6), g.col((236, 220, 180)), ow=0.8, shade=0, hl=0, tex=0)
    c.part(lambda p: p.rrect(77, 72, 85, 76, 1.2), g.col((230, 64, 70)), ow=0.9, shade=0.8, hl=0.3, tex=0)
    c.part(lambda p: p.ell(83, 78, 4.3), g.col((246, 202, 80)), ow=1.0, shade=1.4, hl=0.5, tex=0)
    body = c.part(lambda p: p.rrect(30, 58, 70, 88, 10), Bl, ow=1.5, shade=3.6, hl=1.2)
    # технические швы, заклёпки и индикаторы
    c.pen(dark(Bl, 0.28)).line([(30, 66), (70, 66)], 0.6)
    c.pen(light(Bl, 0.4)).line([(30, 67), (70, 67)], 0.4)
    for bx, by in ((34, 62), (66, 62), (34, 84), (66, 84)):
        c.part(lambda p, bx=bx, by=by: p.ell(bx, by, 1.5), mix(Mt, WHITE, 0.3), ow=0.5, shade=0.5, hl=0, tex=0)
    for i, col in enumerate(((120, 230, 130), (255, 220, 90), (250, 110, 110))):
        c.part(lambda p, i=i: p.ell(35 + i * 4.4, 70.5, 1.3), g.col(col), ow=0.5, shade=0.4, hl=0, tex=0)
    gx, gy = 50, 77
    def gear(p):
        p.ell(gx, gy, 6.4)
        for a in [i * math.pi / 4 for i in range(8)]:
            p.poly([(gx + 8.6 * math.cos(a) - 1.9 * math.sin(a), gy + 8.6 * math.sin(a) + 1.9 * math.cos(a)),
                    (gx + 8.6 * math.cos(a) + 1.9 * math.sin(a), gy + 8.6 * math.sin(a) - 1.9 * math.cos(a)),
                    (gx + 4.6 * math.cos(a) + 2.1 * math.sin(a), gy + 4.6 * math.sin(a) - 2.1 * math.cos(a)),
                    (gx + 4.6 * math.cos(a) - 2.1 * math.sin(a), gy + 4.6 * math.sin(a) + 2.1 * math.cos(a))])
        p.ell(gx, gy, 2.6, fill=0)
    c.part(gear, Yl, ow=1.0, shade=1.6, hl=0.6, tex=0)
    # голова: скруглённая «коробка» с боковыми болтами-ушами
    for s in (-1, 1):
        c.part(lambda p, s=s: p.rrect(50 + s * 27 - 3, 38, 50 + s * 27 + 3, 52, 2), Mt, ow=1.0, shade=1.4, hl=0.5, tex=0)
        c.pen(dark(Mt, 0.4)).line([(50 + s * 27 - 1.6, 45), (50 + s * 27 + 1.6, 45)], 0.5)
    head = c.part(lambda p: p.rrect(24, 22, 76, 64, 16), Lt, ow=1.5, shade=3.6, hl=1.2)
    c.soft(head, lambda p: p.rrect(26, 48, 74, 62, 8), dark(Lt, 0.14), blur=1.0, alpha=0.5)
    c.part(lambda p: p.rrect(46, 62, 54, 66, 1.5), dark(Bl, 0.3), ow=0.8, shade=0.8, hl=0, tex=0)
    # каска с рёбрами и лампой
    helm = c.part(lambda p: p.poly(arc_pts(50, 34, 28, 24, 180, 360, 24)), Yl, ow=1.4, shade=3.2, hl=1.2)
    c.soft(helm, lambda p: p.ell(38, 20, 9, 4), (255, 250, 200), blur=0.9, alpha=0.8)
    c.part(lambda p: p.rrect(20, 32, 80, 38, 3), dark(Yl, 0.12), ow=1.2, shade=1.4, hl=0.5)
    c.part(lambda p: p.rrect(46, 12, 54, 34, 3), light(Yl, 0.25), ow=0.9, shade=1.0, hl=0.4, tex=0)
    c.part(lambda p: p.ell(50, 22, 4.2), (255, 255, 255), ow=0.9, shade=1.0, hl=0, tex=0)
    c.glint(50, 22, 2.0, 2.0, (255, 236, 150))
    eyes(g, 50, 48, 22, 7.2, iris=(70, 130, 220))
    for s in (-1, 1):
        c.pen(OUT).line(arc_pts(50 + s * 11, 48, 10.2 * g.ek, 10.6 * g.ek, 0, 360, 28), 0.8)
        c.pen((255, 255, 255)).line(arc_pts(50 + s * 11, 48, 8.6 * g.ek, 9.0 * g.ek, 210, 260, 6), 0.7)   # блик на линзе
    c.pen(OUT).line([(50 - 11 + 10.2, 48), (50 + 11 - 10.2, 48)], 0.8)
    brows(g, "neutral", lift=2.0)
    cheeks(g, 50, 57, 40, 3.6)
    mouth(g, 50, 57, 6)
    g.top = (50, 12)


def draw_pig(g, base=None):
    """5opka: розовый поросёнок «Борька» в футболке с номером 5."""
    c = g.c
    Pk, Dp, Sn = g.col((255, 174, 196)), g.col((236, 120, 156)), g.col((255, 206, 218))
    Gr = g.col((70, 196, 126))
    tail = spline([(68, 82), (80, 84), (86, 76), (80, 70), (75, 74), (79, 78)], closed=False, n=6)
    c.part(lambda p: p.line(tail, 2.4), Dp, ow=1.0, shade=1.0, hl=0.3)
    for s in (-1, 1):
        ear = c.part(lambda p, s=s: p.blob([(50 + s * 13, 30), (50 + s * 22, 17), (50 + s * 33, 19), (50 + s * 34, 30), (50 + s * 31, 42), (50 + s * 22, 40)]), Dp, ow=1.3, shade=2.0, hl=0.7)
        c.soft(ear, lambda p, s=s: p.blob([(50 + s * 19, 30), (50 + s * 24, 23), (50 + s * 29, 25), (50 + s * 28, 35), (50 + s * 23, 37)]), light(Dp, 0.45), blur=1.0, alpha=0.8)
        hoof = c.part(lambda p, s=s: p.blob(organic(50 + s * 12, 92, 10, 5, n=10, seed=2 + s)), Dp, ow=1.2, shade=1.8)
        c.pen(dark(Dp, 0.4)).line([(50 + s * 12, 88.5), (50 + s * 12, 95)], 0.6)
    for s in (-1, 1):
        limb(g, [(50 + s * 22, 68), (50 + s * 28, 72), (50 + s * 34, 78)], 7, Pk)
        c.part(lambda p, s=s: p.blob(organic(50 + s * 35, 79, 4.4, 4, n=8, seed=7 + s)), Sn, ow=1.0, shade=1.0, hl=0.3, tex=0.5)
    tor = c.part(lambda p: p.rrect(32, 62, 68, 92, 11), Gr, ow=1.5, shade=3.6, hl=1.0, tex=0.8)
    c.clip(tor, lambda p: p.rrect(32, 62, 68, 67, 2), dark(Gr, 0.2))
    for k in range(3):                                                  # складки на футболке
        c.soft(tor, lambda p, k=k: p.line(spline([(36 + k * 2, 82 + k * 3), (46, 86 + k * 2), (62 - k * 2, 84 + k * 3)], closed=False, n=6), 1.4, caps=False), dark(Gr, 0.35), blur=0.5, alpha=0.5)
    from PIL import ImageDraw
    d = ImageDraw.Draw(c.img)
    f = font(int(17 * c.k))
    d.text((50 * c.k, 77.5 * c.k), "5", font=f, fill=WHITE, anchor="mm", stroke_width=int(0.9 * c.k), stroke_fill=OUT)
    head = c.part(lambda p: p.blob(organic(50, 46, 30, 26, n=16, j=0.02, seed=11, pear=0.06)), Pk, ow=1.5, shade=3.8)
    c.fur(head, light(Pk, 0.4), n=14, length=2.0, width=0.5, seed=3, bias=(0.2, -1.0), box=(38, 24, 62, 30))   # чубчик
    sheen(g, head, 36, 33, 6, 5, 0.55)
    sn = c.part(lambda p: p.blob(organic(50, 56, 13.4, 9.8, n=12, j=0.02, seed=5)), Sn, ow=1.3, shade=2.4, hl=1.0, tex=0.4)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.ell(50 + s * 4.4, 56, 1.9, 2.9), dark(Dp, 0.3), ow=0, shade=1.0, hl=0, tex=0)
    c.pen(light(Sn, 0.5)).line(arc_pts(50, 53, 9, 5, 200, 260, 6), 0.7)
    eyes(g, 50, 42, 26, 6.4, kind="dot")
    brows(g, "neutral", lift=2.2, w=2.0)
    cheeks(g, 50, 50, 50, 4.4, (255, 110, 140))
    if g.state in ("sad", "weak", "sick", "dying", "dead"):
        mouth(g, 50, 65, 5)
    else:
        c.pen(OUT).line(arc_pts(50, 62, 5.5, 3.5, 20, 160, 8), 0.9)
    g.top = (50, 15)


def draw_beast(g, base=None):
    """мистер бист: пушистый монстр-джентльмен с цилиндром, моноклем, усами и пачкой денег."""
    c = g.c
    Fu, Lt = g.col((116, 104, 214)), g.col((176, 166, 245))
    Hn, Cr = g.col((255, 236, 200)), g.col((232, 60, 70))
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob(organic(50 + s * 14, 92, 11, 5.2, n=10, seed=2 + s)), dark(Fu, 0.25), ow=1.2, shade=1.6)
    for s in (-1, 1):                                                   # рога: ребристые, закрученные
        horn = c.part(lambda p, s=s: p.blob([(50 + s * 18, 42), (50 + s * 25, 32), (50 + s * 32, 22), (50 + s * 36, 20), (50 + s * 35, 30), (50 + s * 31, 44)]), Hn, ow=1.3, shade=2.0, hl=0.8)
        c.clip(horn, lambda p, s=s: [p.line([(50 + s * (21 + i * 3), 42 - i * 5.4), (50 + s * (32 + i * 3), 39 - i * 5.4)], 0.8) for i in range(4)], dark(Hn, 0.22))
    limb(g, [(20, 70), (16, 75), (13, 80)], 8, Fu)
    body = c.part(lambda p: p.poly(fuzzy(50, 62, 33, 31, n=40, amp=0.07, seed=4)), Fu, ow=1.5, shade=4.0, hl=1.2)
    c.fur(body, dark(Fu, 0.22), n=190, length=3.4, width=0.55, seed=6)
    c.fur(body, light(Fu, 0.35), n=120, length=3.0, width=0.5, seed=7, bias=(0.3, -1.0))
    belly(g, body, 50, 80, 20, 14, Lt, 0.92)
    c.fur(body, light(Lt, 0.35), n=60, length=2.6, width=0.45, seed=8, box=(32, 70, 68, 92))
    sheen(g, body, 33, 50, 5, 9, 0.35)
    # цилиндр: блеск, лента, пряжка
    hat = c.part(lambda p: p.rrect(34, 6, 66, 32, 3), (50, 44, 66), ow=1.4, shade=3.0, hl=1.0, tex=0.2)
    c.soft(hat, lambda p: p.rrect(37, 8, 41, 30, 2), (200, 190, 240), blur=0.6, alpha=0.6)
    c.part(lambda p: p.rrect(34, 22, 66, 28, 1), Cr, ow=1.0, shade=1.0, hl=0.4, tex=0)
    c.part(lambda p: p.rrect(46, 21.5, 54, 28.5, 1), (246, 206, 80), ow=0.7, shade=0.7, hl=0.3, tex=0)
    c.part(lambda p: p.rrect(48.4, 23.6, 51.6, 26.4, 0.6), dark(Cr, 0.3), ow=0, shade=0, hl=0, tex=0)
    c.part(lambda p: p.ell(50, 33, 24, 4.6), (50, 44, 66), ow=1.4, shade=1.6, hl=0.6, tex=0.2)
    # деньги в руке
    limb(g, [(80, 70), (84, 74), (86, 78)], 8, Fu)
    for i in range(3):
        c.part(lambda p, i=i: p.rrect(78 - i * 0.4, 74 - i * 4.6, 94 - i * 0.4, 79 - i * 4.6, 1.2), g.col((112, 200, 120)), ow=0.9, shade=1.0, hl=0.3, tex=0)
        c.pen(g.col((70, 150, 84))).line([(81 - i * 0.4, 76.5 - i * 4.6), (91 - i * 0.4, 76.5 - i * 4.6)], 0.5)
    c.part(lambda p: p.rrect(84, 70, 88, 90, 1.5), g.col((246, 216, 96)), ow=0.9, shade=0.8, hl=0.3, tex=0)
    eyes(g, 50, 52, 24, 7.8)
    x, y, gap, r = g.eye
    c.pen((246, 200, 70)).line(arc_pts(x + gap / 2, y, r * 1.25, r * 1.32, 0, 360, 28), 1.1)
    c.pen((255, 240, 170)).line(arc_pts(x + gap / 2, y, r * 1.1, r * 1.16, 200, 250, 6), 0.6)
    c.pen((246, 200, 70)).line(spline([(x + gap / 2 + r * 0.9, y + r * 1.0), (x + gap / 2 + 9, y + 14), (x + gap / 2 + 8, y + 26)], closed=False, n=6), 0.5)
    brows(g, "angry", lift=1.7)
    if g.state not in ("dead",):                                        # усы: кисточки волосков
        for s in (-1, 1):
            c.part(lambda p, s=s: p.curve([(50, 63), (50 + s * 9, 62), (50 + s * 14, 66), (50 + s * 14, 60)], 3.0), (86, 52, 46), ow=0.9, shade=1.0, hl=0.3)
            for i in range(5):
                c.pen((60, 36, 32)).line([(50 + s * (4 + i * 2.4), 62.4 + (i % 2) * 0.6), (50 + s * (6 + i * 2.2), 64.6 + i * 0.5)], 0.35)
    mouth(g, 50, 71, 8, fangs=True)
    for s in (-1, 1):                                                   # бабочка с складками
        c.part(lambda p, s=s: p.poly([(50, 85), (50 + s * 11, 79), (50 + s * 11, 91)]), Cr, ow=1.1, shade=1.4, hl=0.4, tex=0)
        c.pen(dark(Cr, 0.3)).line([(50 + s * 3, 85), (50 + s * 10, 81.4)], 0.4)
        c.pen(dark(Cr, 0.3)).line([(50 + s * 3, 85), (50 + s * 10, 88.6)], 0.4)
    c.part(lambda p: p.ell(50, 85, 3.2), dark(Cr, 0.2), ow=0.9, shade=0.8, hl=0.3, tex=0)
    cheeks(g, 50, 62, 50, 3.6)
    g.top = (50, 4)


def draw_chomper(g, base=None):
    """вротберунчик: колобок, который почти целиком состоит из рта."""
    c = g.c
    Co, Lt = g.col((255, 128, 102)), g.col((255, 182, 150))
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob(organic(50 + s * 15, 91, 11.4, 5.6, n=10, seed=3 + s)), g.col((70, 90, 200)), ow=1.2, shade=2.0, hl=0.6)
        limb(g, [(50 + s * 33, 62), (50 + s * 38, 67), (50 + s * 42, 74)], 7, Co)
    # стебли глаз растут из головы
    for s in (-1, 1):
        c.part(lambda p, s=s: p.curve([(50 + s * 15, 36), (50 + s * 18, 30), (50 + s * 19, 24)], 7.6), Lt, ow=1.2, shade=1.6, hl=0.6)
    body = c.part(lambda p: p.blob(organic(50, 56, 38, 34, n=18, j=0.03, seed=5, pear=0.07)), Co, ow=1.5, shade=4.0, hl=1.2)
    speckle(g, body, dark(Co, 0.14), [(22, 48, 1.8), (78, 50, 1.6), (26, 38, 1.2), (74, 36, 1.4), (30, 76, 1.5), (72, 78, 1.8), (18, 62, 1.1), (84, 64, 1.3), (50, 86, 1.6), (40, 82, 1.0)])
    speckle(g, body, light(Co, 0.35), [(24, 46, 0.9), (76, 49, 0.8), (31, 77, 0.8)])
    sheen(g, body, 30, 40, 6, 9, 0.5)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob(organic(50 + s * 19, 24, 11.4, 11.4, n=12, j=0.015, seed=8 + s)), Lt, ow=1.3, shade=2.2, hl=0.8)
    eyes(g, 50, 24, 38, 7.4)
    brows(g, "neutral", lift=1.9)
    # рот: глубина, нёбо, язык и аккуратные зубы
    o = {"healthy": 1.0, "sad": 0.58, "weak": 0.5, "sick": 0.6, "dying": 0.4, "dead": 0.6}[g.state] + (0.12 if g.happy else 0)
    my = 62
    mw, mh = 28 * (0.7 + 0.3 * o), 25 * o
    mpts = arc_pts(50, my - mh * 0.15, mw, mh, 0, 180, 24) + arc_pts(50, my - mh * 0.15, mw, mh * 0.36, 180, 360, 12)
    mo = c.part(lambda p: p.poly(mpts), (110, 18, 44), ow=1.4, shade=2.6, hl=0, tex=0)
    c.soft(mo, lambda p: p.ell(50, my - mh * 0.3, mw * 0.9, mh * 0.5), (60, 6, 28), blur=mh * 0.12, alpha=0.8)
    c.soft(mo, lambda p: p.ell(50, my + mh * 0.82, mw * 0.62, mh * 0.55), (255, 120, 150), blur=mh * 0.07, alpha=1.0)
    c.soft(mo, lambda p: p.ell(50, my + mh * 0.5, mw * 0.06, mh * 0.5), (230, 80, 120), blur=0.4, alpha=0.7)
    c.soft(mo, lambda p: p.ell(44, my + mh * 0.66, mw * 0.2, mh * 0.12), (255, 205, 220), blur=mh * 0.05, alpha=0.8)
    tw = mw * 2 / 5
    for i in range(5):
        x0 = 50 - mw + i * tw
        c.part(lambda p, x0=x0: p.blob([(x0 + 0.5, my - mh * 0.58), (x0 + tw - 0.5, my - mh * 0.58), (x0 + tw - 0.9, my - mh * 0.55 + 6.4 * min(1, o + 0.2)), (x0 + tw / 2, my - mh * 0.55 + 8.2 * min(1, o + 0.2)), (x0 + 0.9, my - mh * 0.55 + 6.4 * min(1, o + 0.2))]),
               WHITE, ow=0.9, shade=1.4, hl=0, tex=0)
    if g.state == "dead":
        c.part(lambda p: p.rrect(54, my + 3, 66, my + 18, 4), (255, 130, 150), ow=0.9, shade=0.8, hl=0, tex=0)
    cheeks(g, 50, 52, 66, 4.2, (255, 90, 120))
    g.top = (50, 8)


def draw_meteor(g, base=None):
    """зигомет: метеорит с хвостом пламени и кратерами."""
    c = g.c
    Rk, Lv = g.col((196, 108, 74)), g.col((255, 206, 80))
    Fo, Fi, Fr = g.col((255, 148, 52)), g.col((255, 224, 96)), g.col((236, 80, 50))
    # хвост: слои пламени с изогнутыми языками, свечение вокруг
    c.blush(40, 38, 26, 22, Fo, alpha=0.35, blur=0.5)
    def tongue(base_pt, tip, w, bend):
        bx, by = base_pt
        tx, ty = tip
        mx, my_ = (bx + tx) / 2 + bend[0], (by + ty) / 2 + bend[1]
        nx, ny = -(ty - by), (tx - bx)
        nl = math.hypot(nx, ny) or 1
        nx, ny = nx / nl * w, ny / nl * w
        return [(bx + nx, by + ny), (mx + nx * 0.7, my_ + ny * 0.7), (tx, ty), (mx - nx * 0.7, my_ - ny * 0.7), (bx - nx, by - ny)]
    c.part(lambda p: p.blob(tongue((56, 46), (8, 12), 11, (-2, 6))), Fr, ow=1.4, shade=0, hl=0, tex=0)
    c.part(lambda p: p.blob(tongue((54, 44), (12, 36), 8, (-4, -4))), Fr, ow=1.2, shade=0, hl=0, tex=0)
    c.part(lambda p: p.blob(tongue((56, 42), (32, 12), 6, (4, -3))), Fr, ow=1.2, shade=0, hl=0, tex=0)
    c.part(lambda p: p.blob(tongue((58, 46), (10, 14), 9, (0, 5))), Fo, ow=1.0, shade=0, hl=0, tex=0)
    c.part(lambda p: p.blob(tongue((56, 44), (18, 38), 6, (-3, -3))), Fo, ow=0.9, shade=0, hl=0, tex=0)
    c.part(lambda p: p.blob(tongue((58, 46), (22, 20), 7, (0, 4))), Fi, ow=0.8, shade=0, hl=0, tex=0)
    c.part(lambda p: p.blob(tongue((58, 48), (32, 30), 4, (0, 2))), (255, 252, 214), ow=0, shade=0, hl=0, tex=0)
    pts = organic(58, 58, 25, 28, n=15, j=0.12, seed=12)
    for s in (-1, 1):
        limb(g, [(56 + s * 27, 64), (56 + s * 31, 68), (56 + s * 36, 72)], 6.5, Rk)
    body = c.part(lambda p: p.blob(pts), Rk, ow=1.6, shade=4.2, hl=1.2)
    c.soft(body, lambda p: p.ell(40, 48, 12, 20), (255, 150, 60), blur=2.4, alpha=0.5)         # отсвет пламени
    c.fur(body, dark(Rk, 0.3), n=60, length=2.2, width=0.55, seed=3, bias=(1, 1))             # шершавая порода
    for x, y, r in ((70, 48, 5.2), (46, 74, 4.4), (72, 72, 3.4), (62, 36, 2.6)):               # кратеры: тень сверху, свет снизу
        cr = c.part(lambda p, x=x, y=y, r=r: p.ell(x, y, r, r * 0.8), dark(Rk, 0.34), ow=0.9, shade=2.0, hl=0, tex=0)
        c.soft(cr, lambda p, x=x, y=y, r=r: p.ell(x + r * 0.2, y + r * 0.5, r * 0.8, r * 0.35), light(Rk, 0.25), blur=r * 0.12, alpha=0.8)
    for zig in ([(52, 36), (56, 42), (52, 47), (55, 52)], [(80, 60), (72, 63), (74, 68), (68, 70)]):   # раскалённые трещины
        c.soft(body, lambda p, zig=zig: p.line(zig, 2.6, caps=False), (255, 140, 50), blur=0.9, alpha=0.8)
        c.clip(body, lambda p, zig=zig: p.line(zig, 1.0), Lv)
    sheen(g, body, 70, 42, 3, 6, 0.3)
    eyes(g, 58, 54, 22, 7.2)
    brows(g, "angry", lift=1.7)
    mouth(g, 58, 66, 7, fangs=g.happy)
    cheeks(g, 58, 61, 38, 3.8, (255, 150, 110))
    star4(c, 88, 24, 4.6)
    star4(c, 14, 82, 3.4, (255, 255, 255))
    star4(c, 90, 86, 2.8, (255, 220, 120))
    g.top = (56, 22)


def draw_diva(g, base=None):
    """Аля: вредная модница с огромным бантом и звёздочкой в причёске."""
    c = g.c
    Sk, Hr = g.col((255, 222, 200)), g.col((232, 72, 150) if g.stage != "elder" else (206, 206, 222))
    Dr, Bw = g.col((170, 132, 240)), g.col((255, 214, 80))
    hair = c.part(lambda p: p.blob([(50, 14), (72, 20), (84, 46), (82, 74), (76, 86), (66, 80), (34, 80), (24, 86), (18, 74), (16, 46), (28, 20)]), Hr, ow=1.5, shade=3.6, hl=1.2)
    for k in range(9):                                                  # пряди
        xx = 24 + k * 6.5
        c.soft(hair, lambda p, xx=xx: p.line(spline([(xx, 22), (xx + (k - 4) * 1.3, 52), (xx + (k - 4) * 2.2, 84)], closed=False, n=8), 1.1, caps=False), dark(Hr, 0.3), blur=0.35, alpha=0.6)
    c.soft(hair, lambda p: p.line(spline([(26, 30), (22, 52), (24, 72)], closed=False, n=6), 3.2, caps=False), light(Hr, 0.5), blur=0.8, alpha=0.7)
    c.soft(hair, lambda p: p.line(spline([(74, 28), (79, 50), (77, 70)], closed=False, n=6), 2.4, caps=False), light(Hr, 0.4), blur=0.7, alpha=0.5)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob(organic(50 + s * 11, 91, 8.8, 4.6, n=10, seed=3 + s)), g.col((236, 90, 120)), ow=1.2, shade=1.6, hl=0.6)
        c.part(lambda p, s=s: p.rrect(50 + s * 11 - 2.6, 78, 50 + s * 11 + 2.6, 90, 2), Sk, ow=1.1, shade=1.2, hl=0, tex=0.4)
        c.pen(g.col((236, 90, 120))).line([(50 + s * 11 - 5, 90), (50 + s * 11 + 5, 90)], 0.8)           # ремешок
    for s in (-1, 1):
        limb(g, [(50 + s * 14, 69), (50 + s * 19, 72), (50 + s * 24, 77)], 5.4, Sk)
    dress = c.part(lambda p: p.poly([(38, 66), (62, 66), (72, 86), (28, 86)]), Dr, ow=1.4, shade=3.0, hl=0.8, tex=0.6)
    for k in range(6):                                                  # складки юбки
        xx = 32 + k * 7.2
        c.soft(dress, lambda p, xx=xx, k=k: p.line([(44 + (k - 2.5) * 3, 68), (xx, 86)], 1.5, caps=False), dark(Dr, 0.28), blur=0.4, alpha=0.6)
    c.soft(dress, lambda p: p.rrect(20, 80, 80, 84, 1), light(Dr, 0.4), blur=0.4, alpha=0.9)
    c.part(lambda p: p.poly([(44, 66), (50, 71), (56, 66)]), light(Dr, 0.45), ow=0.6, shade=0.6, hl=0, tex=0)
    star4(c, 50, 77, 3.8, g.col((255, 232, 110)), ow=0.6)
    face = c.part(lambda p: p.blob(organic(50, 44, 27, 24, n=14, j=0.015, seed=6, pear=0.05)), Sk, ow=1.5, shade=3.2, hl=1.0, tex=0.5)
    # чёлка с отдельными прядями
    c.part(lambda p: p.poly([(22, 42), (24, 28), (34, 18), (50, 15), (66, 18), (76, 28), (78, 42), (72, 38), (68, 46), (62, 38), (56, 45), (50, 34), (44, 44), (38, 36), (32, 46), (28, 38)]),
           Hr, ow=1.3, shade=2.6, hl=1.0)
    c.soft(face, lambda p: p.ell(50, 34, 20, 4), dark(Sk, 0.3), blur=0.9, alpha=0.5)
    c.pen(light(Hr, 0.45)).line(spline([(32, 24), (42, 19), (54, 18)], closed=False, n=6), 1.0)
    # бант с двумя петлями, узлом и хвостиками
    for s in (-1, 1):
        c.part(lambda p, s=s: p.blob([(68, 19), (68 + s * 6, 8), (68 + s * 15, 6), (68 + s * 17, 17), (68 + s * 10, 27)]) if s > 0 else p.blob([(68, 19), (62, 10), (55, 8), (53, 18), (60, 26)]), Bw, ow=1.2, shade=2.0, hl=0.7, tex=0.3)
    c.pen(dark(Bw, 0.28)).line([(70, 16), (80, 14)], 0.5)
    c.pen(dark(Bw, 0.28)).line([(66, 17), (57, 15)], 0.5)
    c.part(lambda p: p.ell(68, 19, 4), dark(Bw, 0.15), ow=1.0, shade=1.0, hl=0.3, tex=0)
    star4(c, 28, 26, 3.4, (255, 255, 255), ow=0.6)
    eyes(g, 50, 46, 24, 7.6, iris=(40, 190, 190))
    x, y, gap, r = g.eye
    if g.state not in ("dead",) and not g.happy:
        for s in (-1, 1):
            c.pen(OUT).line([(x + s * gap / 2 + s * r * 0.9, y - r * 0.5), (x + s * gap / 2 + s * r * 1.5, y - r * 0.95)], 0.9)
            c.pen(OUT).line([(x + s * gap / 2 + s * r * 0.95, y - r * 0.1), (x + s * gap / 2 + s * r * 1.6, y - r * 0.3)], 0.9)
            c.pen(OUT).line([(x + s * gap / 2 + s * r * 0.85, y - r * 0.8), (x + s * gap / 2 + s * r * 1.25, y - r * 1.2)], 0.7)
    brows(g, "neutral", col=dark(Hr, 0.35), lift=1.9, w=1.8)
    cheeks(g, 50, 56, 44, 4.4)
    mouth(g, 50, 61, 5)
    g.top = (50, 8)


def draw_wheel(g, base=None):
    """сруль: рулевое колесо в кепке и кроссовках, которому всё «с руля»."""
    c = g.c
    Gy, Gd = g.col((84, 90, 112)), g.col((56, 60, 78))
    Rd, Yl = g.col((236, 70, 76)), g.col((255, 214, 80))
    cx, cy = 50, 50
    for s in (-1, 1):
        sh = c.part(lambda p, s=s: p.blob(organic(50 + s * 13, 92, 11, 5.4, n=12, seed=2 + s)), g.col((250, 250, 255)), ow=1.2, shade=2.0, hl=0.6)
        c.pen(Rd).line(arc_pts(50 + s * 13, 92, 8, 3.4, 190, 350, 8), 0.9)
        for i in range(3):                                              # шнурки
            c.pen(dark(Gy, 0.2)).line([(50 + s * 13 - 3, 89.6 + i * 0.1), (50 + s * 13 + 3, 91 + i * 0.1)], 0.4)
        limb(g, [(50 + s * 10, 83), (50 + s * 13, 90)], 6.5, Gd)
    for s in (-1, 1):
        limb(g, [(cx + s * 33, 58), (cx + s * 38, 63), (cx + s * 43, 68)], 6, g.col((250, 250, 255)))
        c.part(lambda p, s=s: p.blob(organic(cx + s * 44, 69, 4.6, 4.2, n=8, seed=5 + s)), g.col((250, 250, 255)), ow=1.1, shade=1.2, hl=0.4)
    def ring(p):
        p.ell(cx, cy, 36)
        p.ell(cx, cy, 27, fill=0)
        for ang in (0, 180, 90):
            a = math.radians(ang)
            p.line([(cx, cy), (cx + 30 * math.cos(a), cy + 30 * math.sin(a))], 11, fill=255, caps=False)
    rg = c.part(ring, Gy, ow=1.6, shade=3.6, hl=1.2, tex=0.8)
    # накладки на руле и прострочка
    for a0, a1 in ((150, 210), (-30, 30)):
        c.clip(rg, lambda p, a0=a0, a1=a1: p.line(arc_pts(cx, cy, 31.5, 31.5, a0, a1, 12), 7.5), Rd)
        c.soft(rg, lambda p, a0=a0, a1=a1: p.line(arc_pts(cx, cy, 31.5, 31.5, a0, a1, 12), 3.0), light(Rd, 0.4), blur=0.8, alpha=0.5)
    for a in range(0, 360, 12):
        r_ = math.radians(a)
        c.clip(rg, lambda p, r_=r_: p.line([(cx + 33.4 * math.cos(r_), cy + 33.4 * math.sin(r_)), (cx + 35.2 * math.cos(r_), cy + 35.2 * math.sin(r_))], 0.55, caps=False), dark(Gy, 0.4))
    for a in range(0, 360, 10):
        r_ = math.radians(a)
        c.clip(rg, lambda p, r_=r_: p.line([(cx + 30.4 * math.cos(r_), cy + 30.4 * math.sin(r_)), (cx + 30.8 * math.cos(r_ + 0.05), cy + 30.8 * math.sin(r_ + 0.05))], 0.5, caps=False), (250, 240, 200))
    sheen(g, rg, 28, 24, 8, 3.4, 0.5)
    hub = c.part(lambda p: p.ell(cx, cy, 20.5), Yl, ow=1.5, shade=3.6, hl=1.2, tex=0.5)
    c.soft(hub, lambda p: p.ell(cx - 5, cy - 7, 8, 5), (255, 252, 214), blur=1.2, alpha=0.8)
    c.pen(dark(Yl, 0.22)).line(arc_pts(cx, cy, 18, 18, 20, 160, 14), 0.5)
    # кепка
    cap = c.part(lambda p: p.poly(arc_pts(cx, 18, 17, 11, 180, 360, 20)), g.col((60, 120, 220)), ow=1.4, shade=2.4, hl=0.8, tex=0.6)
    c.soft(cap, lambda p: p.ell(cx - 6, 11, 5, 2.6), (170, 210, 255), blur=0.8, alpha=0.8)
    c.part(lambda p: p.blob([(cx - 4, 17), (cx + 24, 17), (cx + 28, 22), (cx - 4, 22)]), dark(g.col((60, 120, 220)), 0.25), ow=1.2, shade=1.6, hl=0, tex=0.4)
    c.part(lambda p: p.ell(cx, 17, 3), Yl, ow=0.8, shade=0.8, hl=0.3, tex=0)
    eyes(g, cx, 46, 15, 5.7)
    brows(g, "neutral", lift=1.9, w=1.6)
    cheeks(g, cx, 52, 26, 3.0)
    mouth(g, cx, 56, 5.2, teeth=True)
    g.top = (cx, 8)


CHARACTERS = {
    "leech": draw_leech,       # хуесос
    "imp": draw_imp,           # чертоплет
    "surfer": draw_surfer,     # сын амелиуса
    "vacuum": draw_vacuum,     # пердун пылесосить
    "polytech": draw_polytech,  # алабуга политех
    "pig": draw_pig,           # 5opka
    "beast": draw_beast,       # мистер бист
    "chomper": draw_chomper,   # вротберунчик
    "meteor": draw_meteor,     # зигомет
    "diva": draw_diva,         # Аля еврейка
    "wheel": draw_wheel,       # сруль
}

_cache = {}


def make_creature(look, base_color, size, stage, state, mood=None, k=3):
    """RGBA-квадрат size x size: питомец стоит на нижней линии. Результат кэшируется."""
    key = (look, base_color, size, stage, state, mood)
    if key in _cache:
        return _cache[key].copy()
    c = Canvas(BASE, BASE, size * k / BASE, grain=0.6)
    g = G(c, stage, state, mood)
    if stage == "egg":
        draw_egg(g, base_color)
    else:
        CHARACTERS.get(look, lambda gg, _=None: draw_blob(gg, base_color))(g) if look in CHARACTERS else draw_blob(g, base_color)
        finish(g)
    full = c.result(size, size)
    sc = STAGE_SCALE.get(stage, 1.0)
    if sc < 1.0:
        small = full.resize((int(size * sc), int(size * sc)), Image.LANCZOS)
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.alpha_composite(small, ((size - small.size[0]) // 2, int(size * 0.94) - small.size[1] + int(size * 0.02)))
        full = out
    if len(_cache) > 96:
        _cache.pop(next(iter(_cache)))
    _cache[key] = full
    return full.copy()
