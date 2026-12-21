"""Оккультные знаки и фоновые печати: пентаграмма, гексаграмма, алхимические символы, руны, созвездия, печати."""
import math

from fun_commands.engrave.core import BLACK, CARMINE, CRIMSON, SEAL, catmull, lerp


def arc_pts(cx, cy, r, a0, a1, n=None, ry=None):
    """Точки дуги (радианы, ноль справа, по часовой на экране)."""
    n = n or max(6, int(abs(a1 - a0) * r / 7))
    ry = r if ry is None else ry
    return [(cx + math.cos(a0 + (a1 - a0) * i / n) * r, cy + math.sin(a0 + (a1 - a0) * i / n) * ry) for i in range(n + 1)]


def ring(eng, cx, cy, r, color, w=1.6, op=1.0, parts=3, ry=None):
    """Кольцо резьбой: несколько дуг внахлёст, у каждой своё вздутие, радиус чуть гуляет."""
    rnd = eng.rng
    off = rnd.uniform(0, 6.28)
    for k in range(parts):
        a0 = off + k * 2 * math.pi / parts - 0.12
        a1 = off + (k + 1) * 2 * math.pi / parts + 0.12
        eng.burin(arc_pts(cx, cy, r + rnd.j(0.6), a0, a1, ry=None if ry is None else ry), w, color, op, "lens", 0.25)


def star(eng, cx, cy, r, n, step, color, w=1.6, op=1.0, rot=-math.pi / 2):
    """Звезда {n/step}: пентаграмма (5, 2), гексаграмма это два треугольника (3, 1)."""
    pts = [(cx + math.cos(rot + i * 2 * math.pi / n) * r, cy + math.sin(rot + i * 2 * math.pi / n) * r) for i in range(n)]
    seen = set()
    for i in range(n):
        j = (i + step) % n
        if (j, i) in seen:
            continue
        seen.add((i, j))
        eng.stroke_between(pts[i], pts[j], w, color, op, bow=0.8, prof="blunt")


def pentagram(eng, cx, cy, r, color, w=1.8, op=1.0, inverted=True, circled=True):
    rot = math.pi / 2 if inverted else -math.pi / 2
    star(eng, cx, cy, r, 5, 2, color, w, op, rot)
    if circled:
        ring(eng, cx, cy, r * 1.08, color, w * 0.9, op)


def hexagram(eng, cx, cy, r, color, w=1.6, op=1.0):
    star(eng, cx, cy, r, 6, 2, color, w, op)
    ring(eng, cx, cy, r * 0.58, color, w * 0.7, op, 2)


def glyph(eng, name, cx, cy, r, color, w=1.5, op=1.0):
    """Алхимические знаки: сера, ртуть, соль, огонь, вода, земля, воздух, золото, серебро, железо."""
    tri_up = [(cx, cy - r), (cx + r * 0.9, cy + r * 0.6), (cx - r * 0.9, cy + r * 0.6), (cx, cy - r)]
    tri_dn = [(cx, cy + r), (cx + r * 0.9, cy - r * 0.6), (cx - r * 0.9, cy - r * 0.6), (cx, cy + r)]
    S = lambda a, b: eng.stroke_between(a, b, w, color, op, 0.0, "blunt", 0.2)       # noqa: E731
    if name in ("fire", "sulfur", "air"):
        eng.burin(catmull(tri_up, 2) if False else tri_up, w, color, op, "blunt", 0.2)
    if name in ("water", "earth"):
        eng.burin(tri_dn, w, color, op, "blunt", 0.2)
    if name == "sulfur":
        S((cx, cy + r * 0.6), (cx, cy + r * 1.7))
        S((cx - r * 0.45, cy + r * 1.15), (cx + r * 0.45, cy + r * 1.15))
    elif name == "air":
        S((cx - r * 0.6, cy + r * 0.1), (cx + r * 0.6, cy + r * 0.1))
    elif name == "earth":
        S((cx - r * 0.6, cy - r * 0.1), (cx + r * 0.6, cy - r * 0.1))
    elif name == "mercury":
        eng.burin(arc_pts(cx, cy - r * 0.6, r * 0.55, math.pi * 1.05, math.pi * 1.95, 8), w, color, op, "lens")
        eng.burin(arc_pts(cx, cy, r * 0.5, 0, 2 * math.pi, 14), w, color, op, "blunt")
        S((cx, cy + r * 0.5), (cx, cy + r * 1.5))
        S((cx - r * 0.4, cy + r * 1.0), (cx + r * 0.4, cy + r * 1.0))
    elif name == "salt":
        eng.burin(arc_pts(cx, cy, r * 0.8, 0, 2 * math.pi, 16), w, color, op, "blunt")
        S((cx - r * 0.8, cy), (cx + r * 0.8, cy))
    elif name == "gold":
        eng.burin(arc_pts(cx, cy, r * 0.85, 0, 2 * math.pi, 16), w, color, op, "blunt")
        eng.sc.dot(cx, cy, r * 0.16, color, op)
    elif name == "silver":
        eng.burin(arc_pts(cx - r * 0.1, cy, r * 0.9, math.pi * 0.55, math.pi * 1.45, 10), w * 1.4, color, op, "lens")
    elif name == "iron":
        eng.burin(arc_pts(cx - r * 0.2, cy + r * 0.2, r * 0.6, 0, 2 * math.pi, 14), w, color, op, "blunt")
        S((cx + r * 0.2, cy - r * 0.2), (cx + r * 0.95, cy - r * 0.95))
        S((cx + r * 0.95, cy - r * 0.95), (cx + r * 0.45, cy - r * 0.95))
        S((cx + r * 0.95, cy - r * 0.95), (cx + r * 0.95, cy - r * 0.45))


GLYPHS = ["sulfur", "mercury", "salt", "fire", "water", "earth", "air", "gold", "silver", "iron"]


def rune(eng, cx, cy, h, color, w=1.5, op=1.0):
    """Случайная руна: ствол и две-три ветви под острым углом."""
    r = eng.rng
    top, bot = (cx, cy - h / 2), (cx, cy + h / 2)
    eng.stroke_between(top, bot, w, color, op, 0.0, "blunt", 0.2)
    for _ in range(r.randint(2, 3)):
        y = cy + r.uniform(-h * 0.45, h * 0.3)
        s = r.choice((-1, 1))
        eng.stroke_between((cx, y), (cx + s * h * r.uniform(0.2, 0.4), y + h * r.uniform(-0.3, 0.3)), w, color, op, 0.0, "blunt", 0.2)


def star4(eng, x, y, r, color, op=1.0):
    """Четырёхлучевая звезда: ромб из двух вытянутых штрихов."""
    eng.sc.taper([(x - r, y), (x, y), (x + r, y)], r * 0.35 + 0.6, color, op)
    eng.sc.taper([(x, y - r * 1.3), (x, y), (x, y + r * 1.3)], r * 0.35 + 0.6, color, op)


def constellation(eng, box, n, color, op=1.0):
    """Созвездие: n звёзд в рамке, соединённых ломаной ближайших соседей; яркие звёзды с лучами."""
    r = eng.rng
    x0, y0, x1, y1 = box
    pts = [(r.uniform(x0, x1), r.uniform(y0, y1)) for _ in range(n)]
    order = [pts[0]]
    left = pts[1:]
    while left:
        last = order[-1]
        nxt = min(left, key=lambda p: (p[0] - last[0]) ** 2 + (p[1] - last[1]) ** 2)
        left.remove(nxt)
        order.append(nxt)
    for a, b in zip(order, order[1:]):
        eng.stroke_between(a, b, 1.0, color, op * 0.8, 0.0, "blunt", 0.2)
    for p in order:
        if r.chance(0.4):
            star4(eng, p[0], p[1], r.uniform(3, 7), color, op)
        else:
            eng.sc.dot(p[0], p[1], r.uniform(1.0, 2.2), color, op)


def seal(eng, cx, cy, R, color, op=1.0, kind=0):
    """Большая печать: кольца с зарубками, надпись из рун и алхимических знаков, звезда внутри."""
    r = eng.rng
    ring(eng, cx, cy, R, color, 2.2, op)
    ring(eng, cx, cy, R * 0.93, color, 1.2, op)
    ring(eng, cx, cy, R * 0.74, color, 1.8, op)
    for i in range(72):                                              # зарубки на кольце
        a = i / 72 * 2 * math.pi
        l0, l1 = R * 0.93, R * (0.98 if i % 6 == 0 else 0.955)
        eng.stroke_between((cx + math.cos(a) * l0, cy + math.sin(a) * l0), (cx + math.cos(a) * l1, cy + math.sin(a) * l1),
                           1.4, color, op, 0.0, "blunt", 0.1)
    n = 12
    for i in range(n):                                               # руны и знаки между кольцами
        a = i / n * 2 * math.pi - math.pi / 2
        rr = R * 0.835
        x, y = cx + math.cos(a) * rr, cy + math.sin(a) * rr
        if i % 2:
            rune(eng, x, y, R * 0.07, color, 1.3, op)
        else:
            glyph(eng, GLYPHS[(i + kind) % len(GLYPHS)], x, y, R * 0.035, color, 1.2, op)
    if kind % 3 == 0:
        pentagram(eng, cx, cy, R * 0.68, color, 1.8, op, inverted=bool(kind % 2), circled=False)
    elif kind % 3 == 1:
        hexagram(eng, cx, cy, R * 0.68, color, 1.8, op)
    else:
        star(eng, cx, cy, R * 0.68, 7, 3, color, 1.6, op)
    ring(eng, cx, cy, R * 0.3, color, 1.4, op, 2)
    eng.cross_hatch([(cx + math.cos(a / 24 * 6.283) * R * 0.3, cy + math.sin(a / 24 * 6.283) * R * 0.3) for a in range(24)],
                    8, color, w=(0.6, 1.0), op=op * 0.8)
