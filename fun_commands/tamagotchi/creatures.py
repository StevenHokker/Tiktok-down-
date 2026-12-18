"""Встроенные питомцы, нарисованные кодом: у каждого имени свой персонаж, плюс яйцо в гнезде.

Рисуем на холсте 100x100 «единиц», ноги стоят примерно на y=93. Все персонажи используют общий
набор лиц (`eyes`, `mouth`, `brows`), поэтому стадии, самочувствие и настроение работают у всех:
  состояние: healthy sad weak sick dying dead
  настроение happy: радость от кормления/ласки/игры
  стадия: размер (baby мельче, elder крупнее), у старейшин очки, седые брови и трость
"""
import math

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
        c.part(lambda p: p.ell(ex, ey, r * 0.66, r * 0.84), pupil, ow=0, shade=0, hl=0)
        c.glint(ex - r * 0.2, ey - r * 0.3, r * 0.22, r * 0.27)
        c.glint(ex + r * 0.24, ey + r * 0.28, r * 0.11)
        sclera = None
    else:
        sclera = c.part(lambda p: p.ell(ex, ey, r, r * 1.1), WHITE, ow=1.2, shade=1.0, hl=0)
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
            c.part(lambda p: p.ell(px, py, pr, pr * 1.1), iris or pupil, ow=0, shade=0, hl=0)
            if iris:
                c.part(lambda p: p.ell(px, py + pr * 0.1, pr * 0.55, pr * 0.62), pupil, ow=0, shade=0, hl=0)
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
        for s in (-1, 1):
            g.c.pen(mix(color, g.col((255, 200, 200)), 0.1)).ell(x + s * gap / 2, y, r, r * 0.62)


def _dmouth(g, x, y, w, depth, fangs=False, tongue=True, teeth=False):
    c = g.c
    pts = arc_pts(x, y, w, depth, 0, 180, 18)
    inner = c.part(lambda p: p.poly(pts), (92, 26, 52), ow=1.0, shade=0, hl=0)
    if tongue:
        c.clip(inner, lambda p: p.ell(x, y + depth * 0.95, w * 0.62, depth * 0.55), (255, 124, 150))
    if teeth:
        c.clip(inner, lambda p: p.rrect(x - w, y - 1, x + w, y + depth * 0.3, 0.6), WHITE)
    if fangs:
        for s in (-1, 1):
            c.part(lambda p, s=s: p.poly([(x + s * w * 0.72, y), (x + s * w * 0.42, y), (x + s * w * 0.57, y + depth * 0.5)]),
                   WHITE, ow=0.6, shade=0, hl=0)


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
    basket = g.col((200, 142, 86))
    c.part(lambda p: p.ell(50, 83, 40, 10), dark(basket, 0.3), ow=1.3, shade=0, hl=0)
    pts = egg_pts(50, 58, 25, 33)
    e = c.part(lambda p: p.poly(pts), shell, ow=1.5, shade=3.2, hl=1.2)
    for dx, dy, rr in ((-9, -10, 5.5), (10, -2, 4.5), (-5, 12, 5), (12, 14, 3.3), (-14, 3, 3), (3, -20, 3)):
        c.clip(e, lambda p, dx=dx, dy=dy, rr=rr: p.ell(50 + dx, 58 + dy, rr), spot)
    c.clip(e, lambda p: p.rrect(20, 52, 80, 56.5, 1), mix(spot, WHITE, 0.15))
    if st in ("sad", "weak", "sick", "dying", "dead"):
        zig = [(40, 34), (46, 42), (42, 49), (51, 56), (46, 63)]
        c.pen(OUT).line(zig, 1.0 + 0.3 * ("sad weak sick dying dead".split().index(st)) / 2)
    c.glint(40, 40, 3.2, 6.2, (255, 255, 255))
    rim = [(12, 83)] + arc_pts(50, 83, 38, 12, 0, 180, 24)[::-1] + [(88, 83)]
    front = c.part(lambda p: p.poly(arc_pts(50, 82, 39, 13, 0, 180, 24)), basket, ow=1.4, shade=2.0, hl=0.8)
    c.clip(front, lambda p: [p.line([(x, 78), (x - 5, 100)], 0.9) for x in range(14, 90, 7)], dark(basket, 0.3))
    c.clip(front, lambda p: [p.line([(x, 78), (x + 5, 100)], 0.9) for x in range(14, 90, 7)], light(basket, 0.18))
    if st == "healthy":
        star4(c, 78, 28, 4.0)
        star4(c, 22, 44, 2.6, (255, 255, 255))
    g.top = (50, 26)
    fx(g)


# ───────────── персонажи ─────────────

def draw_blob(g, base):
    """Запасной питомец: желейный колобок с ушками."""
    c = g.c
    B = g.col(base)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.poly([(50 + s * 12, 36), (50 + s * 30, 22), (50 + s * 27, 46)]), B, ow=1.3)
    body = c.part(lambda p: p.blob([(50, 34), (74, 46), (82, 68), (72, 88), (50, 93), (28, 88), (18, 68), (26, 46)]), B, ow=1.5, shade=3.4)
    c.clip(body, lambda p: p.ell(50, 78, 19, 13), light(B, 0.4))
    for s in (-1, 1):
        c.part(lambda p, s=s: p.ell(50 + s * 15, 92, 8, 4), dark(B, 0.2), ow=1.1)
    eyes(g, 50, 60, 24, 8.5)
    brows(g, "neutral", lift=1.6)
    cheeks(g, 50, 70, 38, 4.5)
    mouth(g, 50, 72, 7)
    c.glint(34, 50, 3.4, 5)
    g.top = (50, 30)


def draw_leech(g, base=None):
    """хуесос: сердитая фиолетовая пиявка с присоской вместо рта."""
    c = g.c
    B, Lt, Dk = g.col((158, 84, 205)), g.col((226, 152, 240)), g.col((112, 52, 156))
    for s in (-1, 1):
        limb(g, [(50 + s * 25, 58), (50 + s * 36, 70)], 8, B)
        c.part(lambda p, s=s: p.ell(50 + s * 14, 92, 10, 5), Dk, ow=1.2)
    body = c.part(lambda p: p.blob([(50, 17), (70, 25), (81, 47), (77, 72), (66, 90), (50, 94), (34, 90), (23, 72), (19, 47), (30, 25)]),
                  B, ow=1.5, shade=3.4)
    c.clip(body, lambda p: [p.curve([(14, y), (50, y + 6), (86, y)], 2.4) for y in (62, 72, 82)], Dk)
    c.clip(body, lambda p: p.ell(50, 74, 20, 16), Lt)
    eyes(g, 50, 36, 22, 8.2)
    brows(g, "angry", lift=1.8)
    # присоска
    open_r = {"healthy": 9.5, "sad": 8, "weak": 7, "sick": 7, "dying": 5.5, "dead": 6}[g.state] + (1.8 if g.happy else 0)
    my = 56
    c.part(lambda p: p.ell(50, my, open_r + 2.6), (240, 126, 160), ow=1.2, shade=1.2, hl=0.6)
    inner = c.part(lambda p: p.ell(50, my, open_r), (86, 18, 52), ow=1.0, shade=0, hl=0)
    n = 14
    for i in range(n):
        a = 2 * math.pi * i / n
        r0, r1 = open_r, open_r * 0.66
        pt = lambda r, da: (50 + r * math.cos(a + da), my + r * math.sin(a + da))
        c.pen(WHITE).poly([pt(r0, -0.12), pt(r0, 0.12), pt(r1, 0)])
    c.clip(inner, lambda p: p.ell(50, my + open_r * 0.2, open_r * 0.42, open_r * 0.34), (255, 130, 160))
    if g.state == "dead":
        c.pen(OUT).line([(44, my - 4), (56, my + 4)], 1.0)
        c.pen(OUT).line([(44, my + 4), (56, my - 4)], 1.0)
    if g.happy:
        drop(c, 62, my + 12, 2.2, (190, 230, 255))
    cheeks(g, 50, 46, 42, 4.2, (255, 130, 190))
    g.top = (50, 15)


def draw_imp(g, base=None):
    """чертоплет: красный чёртик, у которого на голове цветёт чертополох."""
    c = g.c
    R, Dk = g.col((236, 84, 78)), g.col((150, 36, 56))
    Gr, Pu = g.col((96, 172, 92)), g.col((170, 90, 220))
    # хвост со стрелкой
    c.part(lambda p: p.curve([(74, 82), (90, 80), (92, 66)], 2.4), Dk, ow=1.0, shade=0, hl=0)
    c.part(lambda p: p.poly([(92, 58), (87, 68), (97, 68)]), Dk, ow=1.0, shade=0, hl=0)
    # листья чертополоха у ног
    for s in (-1, 1):
        c.part(lambda p, s=s: p.poly([(50 + s * 10, 94), (50 + s * 36, 80), (50 + s * 32, 90), (50 + s * 42, 86), (50 + s * 22, 96)]),
               Gr, ow=1.1, shade=1.2, hl=0.4)
    for s in (-1, 1):
        limb(g, [(50 + s * 26, 66), (50 + s * 37, 76)], 7, R)
        c.part(lambda p, s=s: p.ell(50 + s * 13, 91, 9, 5), Dk, ow=1.2)
    for s in (-1, 1):                                     # рожки
        c.part(lambda p, s=s: p.poly([(50 + s * 17, 40), (50 + s * 33, 22), (50 + s * 29, 47)]), Dk, ow=1.2, shade=1.0)
    body = c.part(lambda p: p.ell(50, 66, 29, 27), R, ow=1.5, shade=3.4)
    c.clip(body, lambda p: p.ell(50, 80, 18, 11), light(R, 0.3))
    # чертополох
    c.part(lambda p: p.ell(50, 40, 13, 10), Gr, ow=1.3, shade=2.0)
    for i in range(-3, 4):
        c.part(lambda p, i=i: p.poly([(50 + i * 3.2, 36), (50 + i * 6.4, 16 - abs(i) * 0.4), (50 + i * 3.2 + 3.4, 36)]),
               Pu if i % 2 else light(Pu, 0.25), ow=0.7, shade=0, hl=0)
    c.pen(dark(Gr, 0.3)).line([(40, 40), (50, 46), (60, 40)], 0.9)
    c.pen(dark(Gr, 0.3)).line([(44, 36), (50, 42), (56, 36)], 0.9)
    eyes(g, 50, 61, 22, 7.2, iris=(255, 196, 40))
    brows(g, "angry", lift=1.7)
    cheeks(g, 50, 70, 38, 4, (255, 150, 120))
    mouth(g, 50, 71, 8.5, fangs=True)
    g.top = (50, 14)


def draw_surfer(g, base=None):
    """сын амелиуса: калифорнийский чилл-пацан в очках, кепке и гавайке."""
    c = g.c
    T, Sh, Cap = g.col((246, 178, 104)), g.col((54, 190, 190)), g.col((250, 250, 255))
    # доска
    c.part(lambda p: p.ell(18, 62, 9, 32), g.col((255, 120, 110)), ow=1.4, shade=2.0)
    c.pen(g.col((255, 255, 255))).line([(18, 34), (18, 90)], 2.4)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.ell(50 + s * 13, 92, 10, 5), g.col((250, 250, 255)), ow=1.2)
    limb(g, [(26, 66), (20, 72)], 7, T)
    limb(g, [(74, 66), (84, 74)], 7, T)
    body = c.part(lambda p: p.blob([(50, 28), (72, 38), (79, 62), (72, 86), (50, 92), (28, 86), (21, 62), (28, 38)]), T, ow=1.5, shade=3.4)
    shirt = lambda p: p.poly([(10, 64), (90, 64), (90, 100), (10, 100)])
    c.clip(body, shirt, Sh)
    c.clip(body, lambda p: [p.ell(x, y, 3.0) for x, y in ((32, 72), (50, 79), (66, 70), (42, 87), (60, 88))], g.col((255, 226, 110)))
    c.clip(body, lambda p: [p.ell(x, y, 1.7) for x, y in ((32, 72), (50, 79), (66, 70))], g.col((255, 120, 120)))
    c.pen(OUT).line([(40, 64), (50, 74), (60, 64)], 1.0)
    # кепка
    c.part(lambda p: p.poly(arc_pts(50, 38, 25, 22, 180, 360, 24)), Cap, ow=1.4, shade=2.4)
    c.part(lambda p: p.poly([(50, 36), (82, 38), (86, 43), (50, 42)]), g.col((240, 70, 70)), ow=1.2, shade=0.8)
    c.pen(OUT).line([(50, 16), (50, 37)], 0.7)
    # очки
    ex = 22
    for s in (-1, 1):
        lens = c.part(lambda p, s=s: p.rrect(50 + s * ex / 2 - 10, 41, 50 + s * ex / 2 + 10, 55, 6), (36, 32, 52), ow=1.2, shade=0, hl=0)
        c.clip(lens, lambda p, s=s: p.poly([(50 + s * ex / 2 - 6, 56), (50 + s * ex / 2 - 1, 40), (50 + s * ex / 2 + 2, 40), (50 + s * ex / 2 - 3, 56)]),
               (96, 90, 130))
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
    g.eye = None if g.stage != "elder" else (50, 48, ex, 6.5)
    g.top = (50, 14)


def draw_vacuum(g, base=None):
    """пердун пылесосить: пылесос на колёсах, оставляющий за собой зелёное облачко."""
    c = g.c
    Rd, Gy = g.col((228, 72, 78)), g.col((88, 92, 112))
    puffs = [(14, 74, 7), (8, 66, 5.5), (18, 64, 5), (6, 78, 4)] if not g.happy else [(14, 74, 9), (6, 64, 7), (19, 62, 6.5), (4, 78, 5.5), (12, 86, 4)]
    for x, y, r in puffs:
        c.part(lambda p, x=x, y=y, r=r: p.ell(x, y, r), mix(g.col((156, 214, 96)), WHITE, 0.1), ow=1.0, shade=1.2, hl=0.5)
    for dy in (-6, 0, 6):
        c.pen(OUT).line(spline([(24, 58 + dy), (28, 55 + dy), (24, 52 + dy)], closed=False, n=5), 0.7)
    # шланг
    c.part(lambda p: p.curve([(76, 54), (92, 58), (94, 76), (86, 88)], 5.4), Gy, ow=1.3, shade=1.4, hl=0.6)
    c.part(lambda p: p.rrect(80, 86, 98, 93, 2.5), dark(Gy, 0.2), ow=1.2, shade=0, hl=0)
    # ручка
    c.part(lambda p: p.curve([(34, 30), (40, 20), (60, 20), (66, 30)], 3.6), Gy, ow=1.2, shade=0.8, hl=0.4)
    body = c.part(lambda p: p.rrect(20, 28, 80, 86, 20), Rd, ow=1.5, shade=3.4)
    c.clip(body, lambda p: p.rrect(20, 28, 80, 41, 10), light(Rd, 0.28))
    c.clip(body, lambda p: p.rrect(20, 78, 80, 90, 4), dark(Rd, 0.25))
    win = c.part(lambda p: p.ell(50, 71, 11), g.col((196, 238, 255)), ow=1.2, shade=0, hl=0)
    c.clip(win, lambda p: [p.ell(x, y, r) for x, y, r in ((46, 74, 1.6), (53, 70, 1.3), (50, 78, 1.4), (55, 76, 1.0), (45, 68, 1.0))], (150, 120, 90))
    c.glint(46, 66, 2.4, 1.6)
    for x in (30, 70):
        c.part(lambda p, x=x: p.ell(x, 89, 8.4), (58, 56, 70), ow=1.3, shade=1.4, hl=0.5)
        c.part(lambda p, x=x: p.ell(x, 89, 3.4), (190, 190, 205), ow=0.8, shade=0, hl=0)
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
    for s in (-1, 1):
        c.part(lambda p, s=s: p.rrect(50 + s * 13 - 7, 82, 50 + s * 13 + 7, 94, 3), dark(Bl, 0.3), ow=1.2)
    for s in (-1, 1):
        limb(g, [(50 + s * 22, 68), (50 + s * 33, 78)], 6, Lt)
    # диплом
    c.part(lambda p: p.rrect(78, 64, 84, 90, 2.5), g.col((255, 244, 214)), ow=1.2, shade=1.0)
    c.part(lambda p: p.rrect(77, 72, 85, 76, 1.2), g.col((230, 64, 70)), ow=0.9, shade=0, hl=0)
    c.part(lambda p: p.ell(83, 78, 4.3), g.col((246, 202, 80)), ow=1.0, shade=0.6, hl=0.3)
    body = c.part(lambda p: p.rrect(30, 58, 70, 88, 10), Bl, ow=1.5, shade=3.0)
    gx, gy = 50, 73
    gear = lambda p: (p.ell(gx, gy, 7.2), [p.poly([(gx + 9.5 * math.cos(a) - 2 * math.sin(a), gy + 9.5 * math.sin(a) + 2 * math.cos(a)),
                                                     (gx + 9.5 * math.cos(a) + 2 * math.sin(a), gy + 9.5 * math.sin(a) - 2 * math.cos(a)),
                                                     (gx + 5 * math.cos(a) + 2 * math.sin(a), gy + 5 * math.sin(a) - 2 * math.cos(a)),
                                                     (gx + 5 * math.cos(a) - 2 * math.sin(a), gy + 5 * math.sin(a) + 2 * math.cos(a))])
                                        for a in [i * math.pi / 4 for i in range(8)]], p.ell(gx, gy, 3, fill=0))
    c.part(gear, Yl, ow=1.0, shade=1.0, hl=0.4)
    # голова
    head = c.part(lambda p: p.rrect(24, 22, 76, 64, 16), Lt, ow=1.5, shade=3.0)
    c.part(lambda p: p.rrect(46, 62, 54, 66, 1.5), dark(Bl, 0.3), ow=0.8, shade=0, hl=0)
    # каска
    c.part(lambda p: p.poly(arc_pts(50, 34, 28, 24, 180, 360, 24)), Yl, ow=1.4, shade=2.6)
    c.part(lambda p: p.rrect(20, 32, 80, 38, 3), dark(Yl, 0.12), ow=1.2, shade=0.8)
    c.part(lambda p: p.rrect(46, 12, 54, 34, 3), light(Yl, 0.25), ow=0.9, shade=0, hl=0)
    c.part(lambda p: p.ell(50, 22, 4.2), (255, 255, 255), ow=0.9, shade=0, hl=0)
    c.glint(50, 22, 2.0, 2.0, (255, 236, 150))
    # очки-«ботаники»
    eyes(g, 50, 48, 22, 7.2, iris=(70, 130, 220))
    for s in (-1, 1):
        c.pen(OUT).line(arc_pts(50 + s * 11, 48, 10.2 * g.ek, 10.6 * g.ek, 0, 360, 28), 0.8)
    c.pen(OUT).line([(50 - 11 + 10.2, 48), (50 + 11 - 10.2, 48)], 0.8)
    c.pen((255, 255, 255)).line([(50 - 1, 46), (50 + 1, 46)], 0.5)
    brows(g, "neutral", lift=2.0)
    cheeks(g, 50, 57, 40, 3.6)
    mouth(g, 50, 57, 6)
    g.top = (50, 12)


def draw_pig(g, base=None):
    """5opka: розовый поросёнок «Борька» в футболке с номером 5."""
    c = g.c
    Pk, Dp, Sn = g.col((255, 174, 196)), g.col((236, 120, 156)), g.col((255, 206, 218))
    Gr = g.col((70, 196, 126))
    c.part(lambda p: p.curve([(70, 80), (82, 78), (84, 70), (79, 69), (78, 74)], 2.4), Dp, ow=1.0, shade=0, hl=0)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.poly([(50 + s * 14, 28), (50 + s * 33, 20), (50 + s * 31, 42)]), Dp, ow=1.3, shade=1.2)
        c.part(lambda p, s=s: p.ell(50 + s * 12, 92, 10, 5), Dp, ow=1.2)
    for s in (-1, 1):
        limb(g, [(50 + s * 22, 68), (50 + s * 33, 78)], 7, Pk)
    tor = c.part(lambda p: p.rrect(32, 62, 68, 92, 11), Gr, ow=1.5, shade=3.0)
    c.clip(tor, lambda p: p.rrect(32, 62, 68, 67, 2), dark(Gr, 0.2))
    t = c.img
    from PIL import ImageDraw
    d = ImageDraw.Draw(t)
    f = font(int(17 * c.k))
    d.text((50 * c.k, 77.5 * c.k), "5", font=f, fill=WHITE, anchor="mm", stroke_width=int(0.9 * c.k), stroke_fill=OUT)
    c.part(lambda p: p.ell(50, 46, 30, 26), Pk, ow=1.5, shade=3.4)
    c.part(lambda p: p.ell(50, 56, 13, 9.5), Sn, ow=1.3, shade=1.2)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.ell(50 + s * 4.4, 56, 1.9, 2.9), dark(Dp, 0.3), ow=0, shade=0, hl=0)
    eyes(g, 50, 42, 26, 6.4, kind="dot")
    brows(g, "neutral", lift=2.2, w=2.0)
    cheeks(g, 50, 50, 50, 4.4, (255, 110, 140))
    if g.happy or g.state == "healthy":
        pass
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
        c.part(lambda p, s=s: p.ell(50 + s * 14, 92, 10.5, 5), dark(Fu, 0.25), ow=1.2)
    pts = []
    for i in range(36):
        a = 2 * math.pi * i / 36
        rr = 1 + (0.07 if i % 2 else -0.02)
        pts.append((50 + 33 * rr * math.cos(a), 62 + 31 * rr * math.sin(a)))
    for s in (-1, 1):
        c.part(lambda p, s=s: p.poly([(50 + s * 20, 38), (50 + s * 36, 22), (50 + s * 33, 44)]), Hn, ow=1.3, shade=1.2)
    limb(g, [(20, 70), (13, 80)], 8, Fu)
    body = c.part(lambda p: p.poly(pts), Fu, ow=1.5, shade=3.4)
    c.clip(body, lambda p: p.ell(50, 80, 20, 14), Lt)
    # цилиндр
    c.part(lambda p: p.rrect(34, 6, 66, 32, 3), (50, 44, 66), ow=1.4, shade=2.0)
    c.part(lambda p: p.rrect(34, 22, 66, 28, 1), Cr, ow=1.0, shade=0, hl=0)
    c.part(lambda p: p.ell(50, 33, 24, 4.6), (50, 44, 66), ow=1.4, shade=1.2)
    # деньги в руке
    limb(g, [(80, 70), (86, 78)], 8, Fu)
    for i in range(3):
        c.part(lambda p, i=i: p.rrect(78 - i * 0.4, 74 - i * 4.6, 94 - i * 0.4, 79 - i * 4.6, 1.2), g.col((112, 200, 120)), ow=0.9, shade=0.6, hl=0)
    c.part(lambda p: p.rrect(84, 70, 88, 90, 1.5), g.col((246, 216, 96)), ow=0.9, shade=0, hl=0)
    eyes(g, 50, 52, 24, 7.8)
    # монокль
    x, y, gap, r = g.eye
    c.pen((246, 200, 70)).line(arc_pts(x + gap / 2, y, r * 1.25, r * 1.32, 0, 360, 28), 1.1)
    c.pen((246, 200, 70)).line([(x + gap / 2 + r * 0.9, y + r * 1.0), (x + gap / 2 + 9, y + 24)], 0.5)
    brows(g, "angry", lift=1.7)
    # усы
    if g.state not in ("dead",):
        for s in (-1, 1):
            c.part(lambda p, s=s: p.curve([(50, 63), (50 + s * 9, 62), (50 + s * 14, 66), (50 + s * 14, 60)], 3.0), (86, 52, 46), ow=0.9, shade=0, hl=0.3)
    mouth(g, 50, 71, 8, fangs=True)
    # галстук-бабочка
    for s in (-1, 1):
        c.part(lambda p, s=s: p.poly([(50, 85), (50 + s * 11, 79), (50 + s * 11, 91)]), Cr, ow=1.1, shade=0.8, hl=0)
    c.part(lambda p: p.ell(50, 85, 3.2), dark(Cr, 0.2), ow=0.9, shade=0, hl=0)
    cheeks(g, 50, 62, 50, 3.6)
    g.top = (50, 4)


def draw_chomper(g, base=None):
    """вротберунчик: колобок, который почти целиком состоит из рта."""
    c = g.c
    Co, Lt = g.col((255, 128, 102)), g.col((255, 182, 150))
    for s in (-1, 1):
        c.part(lambda p, s=s: p.ell(50 + s * 15, 91, 11, 5.5), g.col((70, 90, 200)), ow=1.2)
        limb(g, [(50 + s * 33, 62), (50 + s * 42, 74)], 7, Co)
    body = c.part(lambda p: p.ell(50, 56, 38, 34), Co, ow=1.5, shade=3.6)
    # стебельки с глазами сверху
    for s in (-1, 1):
        c.part(lambda p, s=s: p.ell(50 + s * 19, 24, 11), Lt, ow=1.3, shade=1.4)
    eyes(g, 50, 24, 38, 7.4)
    brows(g, "neutral", lift=1.9)
    # рот
    o = {"healthy": 1.0, "sad": 0.58, "weak": 0.5, "sick": 0.6, "dying": 0.4, "dead": 0.6}[g.state] + (0.12 if g.happy else 0)
    my = 62
    mw, mh = 28 * (0.7 + 0.3 * o), 25 * o
    mpts = arc_pts(50, my - mh * 0.15, mw, mh, 0, 180, 24) + arc_pts(50, my - mh * 0.15, mw, mh * 0.36, 180, 360, 12)
    mo = c.part(lambda p: p.poly(mpts), (110, 18, 44), ow=1.4, shade=0, hl=0)
    c.clip(mo, lambda p: p.ell(50, my + mh * 0.82, mw * 0.62, mh * 0.55), (255, 120, 150))
    tw = mw * 2 / 5
    for i in range(5):
        x0 = 50 - mw + i * tw
        c.part(lambda p, x0=x0: p.rrect(x0 + 0.6, my - mh * 0.55, x0 + tw - 0.6, my - mh * 0.55 + 7.5 * min(1, o + 0.2), 1.6), WHITE, ow=0.9, shade=0.8, hl=0)
    if g.state == "dead":
        c.part(lambda p: p.rrect(54, my + 3, 66, my + 18, 4), (255, 130, 150), ow=0.9, shade=0, hl=0)
    cheeks(g, 50, 52, 80, 4.2, (255, 90, 120))
    g.top = (50, 8)


def draw_meteor(g, base=None):
    """зигомет: метеорит с хвостом пламени и кратерами."""
    c = g.c
    Rk, Lv = g.col((196, 108, 74)), g.col((255, 206, 80))
    Fo, Fi = g.col((255, 148, 52)), g.col((255, 224, 96))
    # хвост: пламя с острыми языками тянется вверх-влево от метеорита
    c.part(lambda p: p.poly([(4, 4), (30, 20), (50, 30), (64, 48), (46, 62), (32, 48), (22, 54), (28, 40), (8, 40), (26, 32), (6, 22), (24, 22)]),
           Fo, ow=1.4, shade=0, hl=0)
    c.part(lambda p: p.poly([(20, 14), (38, 28), (52, 38), (50, 54), (36, 46), (28, 48), (32, 38), (20, 36), (32, 30), (22, 24)]),
           Fi, ow=0.9, shade=0, hl=0)
    pts = [(56, 30), (74, 36), (84, 54), (80, 74), (62, 86), (44, 82), (32, 66), (34, 46), (44, 34)]
    for s in (-1, 1):
        limb(g, [(56 + s * 27, 64), (56 + s * 36, 72)], 6.5, Rk)
    body = c.part(lambda p: p.blob(pts), Rk, ow=1.6, shade=3.6)
    for x, y, r in ((70, 48, 5.2), (46, 72, 4.2), (72, 72, 3.2)):
        c.part(lambda p, x=x, y=y, r=r: p.ell(x, y, r, r * 0.8), dark(Rk, 0.28), ow=0.9, shade=0, hl=0.8)
    c.clip(body, lambda p: [p.line([(52, 36), (56, 42), (52, 47)], 1.0), p.line([(78, 62), (70, 64), (72, 68)], 1.0)], Lv)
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
    c.part(lambda p: p.blob([(50, 16), (76, 24), (84, 50), (80, 76), (68, 82), (32, 82), (20, 76), (16, 50), (24, 24)]), Hr, ow=1.5, shade=3.0)
    for s in (-1, 1):
        c.part(lambda p, s=s: p.ell(50 + s * 11, 91, 8.5, 4.5), g.col((236, 90, 120)), ow=1.2)
        c.part(lambda p, s=s: p.rrect(50 + s * 11 - 2.6, 78, 50 + s * 11 + 2.6, 90, 2), Sk, ow=1.1, shade=0.8, hl=0)
    for s in (-1, 1):
        limb(g, [(50 + s * 14, 69), (50 + s * 24, 77)], 5.4, Sk)
    dress = c.part(lambda p: p.poly([(38, 66), (62, 66), (72, 86), (28, 86)]), Dr, ow=1.4, shade=2.2)
    c.clip(dress, lambda p: p.rrect(20, 80, 80, 84, 1), light(Dr, 0.3))
    star4(c, 50, 76, 3.8, g.col((255, 232, 110)), ow=0.6)
    c.part(lambda p: p.ell(50, 44, 27, 24), Sk, ow=1.5, shade=3.0)
    # чёлка
    c.part(lambda p: p.poly([(22, 42), (24, 28), (34, 18), (50, 15), (66, 18), (76, 28), (78, 42), (70, 34), (62, 40), (54, 31), (44, 40), (36, 32), (30, 42)]),
           Hr, ow=1.3, shade=2.0)
    # бант
    for s in (1, -1):
        c.part(lambda p, s=s: p.poly([(68, 20), (68 + s * 0 + 15, 10), (82, 28)]) if s == 1 else p.poly([(68, 20), (58, 6), (76, 8)]), Bw, ow=1.2, shade=1.2)
    c.part(lambda p: p.ell(68, 19, 4), dark(Bw, 0.15), ow=1.0, shade=0, hl=0)
    star4(c, 28, 26, 3.4, (255, 255, 255), ow=0.6)
    eyes(g, 50, 46, 24, 7.6, iris=(40, 190, 190))
    x, y, gap, r = g.eye
    if g.state not in ("dead",) and not g.happy:
        for s in (-1, 1):
            c.pen(OUT).line([(x + s * gap / 2 + s * r * 0.9, y - r * 0.5), (x + s * gap / 2 + s * r * 1.5, y - r * 0.95)], 0.9)
            c.pen(OUT).line([(x + s * gap / 2 + s * r * 0.95, y - r * 0.1), (x + s * gap / 2 + s * r * 1.6, y - r * 0.3)], 0.9)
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
        c.part(lambda p, s=s: p.ell(50 + s * 13, 92, 10.5, 5), g.col((250, 250, 255)), ow=1.2)
        limb(g, [(50 + s * 10, 83), (50 + s * 13, 90)], 6.5, Gd)
    for s in (-1, 1):
        limb(g, [(cx + s * 33, 58), (cx + s * 43, 68)], 6, g.col((250, 250, 255)))
    def ring(p):
        p.ell(cx, cy, 36)
        p.ell(cx, cy, 27, fill=0)
        for ang in (0, 180, 90):
            a = math.radians(ang)
            p.line([(cx, cy), (cx + 30 * math.cos(a), cy + 30 * math.sin(a))], 11, fill=255, caps=False)
    rg = c.part(ring, Gy, ow=1.6, shade=2.8)
    for a0, a1 in ((150, 210), (-30, 30)):
        c.clip(rg, lambda p, a0=a0, a1=a1: p.line(arc_pts(cx, cy, 31.5, 31.5, a0, a1, 12), 7.5), Rd)
    c.part(lambda p: p.ell(cx, cy, 20.5), Yl, ow=1.5, shade=3.0)
    # кепка
    c.part(lambda p: p.poly(arc_pts(cx, 18, 17, 11, 180, 360, 20)), g.col((60, 120, 220)), ow=1.4, shade=1.6)
    c.part(lambda p: p.poly([(cx - 4, 17), (cx + 24, 17), (cx + 28, 22), (cx - 4, 22)]), dark(g.col((60, 120, 220)), 0.25), ow=1.2, shade=0.6, hl=0)
    c.part(lambda p: p.ell(cx, 17, 3), Yl, ow=0.8, shade=0, hl=0)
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
    c = Canvas(BASE, BASE, size * k / BASE)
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
