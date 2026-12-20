"""Комната питомца: стены, окно с погодой, мебель по стадии роста, свет по самочувствию.

Рисуется один раз на пару (внешность, стадия, состояние) и кэшируется.
"""
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .gfx import OUT, WHITE, Canvas, arc_pts, dark, font, light, mix, spline
from .creatures import heart, star4

RW, RH = 820, 640
HORIZON = 428            # где стена переходит в пол
RUG = (410, 552, 262, 62)

# стена, узор, пол, ковёр, акцент (шторы, мебель)
PALETTES = {
    "leech": dict(wall=(214, 188, 242), pat="dots", floor=(184, 138, 112), rug=(118, 70, 160), acc=(120, 205, 140)),
    "imp": dict(wall=(255, 202, 172), pat="stripes", floor=(190, 128, 98), rug=(100, 176, 96), acc=(160, 92, 208)),
    "surfer": dict(wall=(156, 228, 226), pat="stripes", floor=(236, 196, 138), rug=(255, 138, 120), acc=(255, 216, 90)),
    "vacuum": dict(wall=(255, 218, 218), pat="dots", floor=(196, 160, 130), rug=(92, 96, 120), acc=(228, 72, 78)),
    "polytech": dict(wall=(184, 210, 242), pat="grid", floor=(204, 172, 132), rug=(252, 200, 44), acc=(104, 158, 224)),
    "pig": dict(wall=(255, 218, 230), pat="dots", floor=(222, 176, 134), rug=(124, 202, 142), acc=(255, 160, 190)),
    "beast": dict(wall=(164, 78, 104), pat="diamonds", floor=(128, 86, 70), rug=(236, 196, 90), acc=(232, 60, 70)),
    "chomper": dict(wall=(255, 206, 166), pat="stripes", floor=(206, 150, 112), rug=(80, 108, 214), acc=(255, 128, 102)),
    "meteor": dict(wall=(66, 64, 128), pat="stars", floor=(96, 80, 130), rug=(255, 148, 52), acc=(255, 214, 80)),
    "diva": dict(wall=(255, 200, 228), pat="hearts", floor=(240, 222, 204), rug=(176, 140, 240), acc=(232, 72, 150)),
    "wheel": dict(wall=(180, 194, 212), pat="checker", floor=(168, 170, 184), rug=(236, 70, 76), acc=(255, 214, 80)),
    # внешности с картинками от автора
    "domino": dict(wall=(104, 96, 140), pat="diamonds", floor=(74, 66, 92), rug=(214, 58, 92), acc=(214, 58, 92)),
    "paws": dict(wall=(255, 226, 190), pat="stripes", floor=(214, 164, 120), rug=(122, 184, 226), acc=(240, 150, 60)),
}
# новые картинки живут в комнатах прежних персонажей
PALETTES.update({"srul": PALETTES["wheel"], "borka": PALETTES["pig"], "pylesos": PALETTES["vacuum"],
                 "snail": PALETTES["leech"], "mrbeast": PALETTES["beast"]})
GENERIC = [
    dict(wall=(200, 238, 220), pat="dots", floor=(214, 172, 130), rug=(118, 190, 160), acc=(255, 168, 138)),
    dict(wall=(255, 224, 206), pat="stripes", floor=(212, 168, 126), rug=(255, 160, 130), acc=(120, 190, 240)),
    dict(wall=(226, 214, 250), pat="stars", floor=(206, 168, 136), rug=(170, 140, 230), acc=(240, 214, 100)),
    dict(wall=(208, 230, 252), pat="grid", floor=(214, 176, 134), rug=(110, 180, 236), acc=(255, 168, 138)),
]
SKY = {   # верх, низ
    "healthy": ((104, 190, 255), (206, 240, 255)),
    "sad": ((160, 190, 226), (214, 226, 240)),
    "weak": ((142, 156, 190), (190, 198, 216)),
    "sick": ((136, 168, 150), (190, 210, 186)),
    "dying": ((70, 74, 108), (116, 120, 150)),
    "dead": ((16, 20, 56), (44, 46, 96)),
}
LIGHT = {     # множитель цвета комнаты и сила затемнения по краям
    "healthy": ((255, 255, 255), 0.10),
    "sad": ((236, 240, 252), 0.16),
    "weak": ((216, 222, 238), 0.22),
    "sick": ((206, 232, 206), 0.26),
    "dying": ((150, 150, 190), 0.38),
    "dead": ((92, 98, 150), 0.46),
}

_cache = {}


def palette_for(look, base):
    if look in PALETTES:
        return PALETTES[look]
    return GENERIC[sum(ord(ch) for ch in look) % len(GENERIC)]


# ───────────── стена и пол ─────────────

def _wall(c, pal):
    wall = pal["wall"]
    alt = mix(wall, WHITE, 0.22) if sum(wall) > 420 else mix(wall, WHITE, 0.12)
    p = c.pen(wall)
    p.rrect(0, 0, RW, HORIZON + 4, 0)
    pat = c.pen(alt)
    kind = pal["pat"]
    if kind == "stripes":
        for x in range(0, RW, 70):
            pat.rrect(x, 0, x + 34, HORIZON, 0)
    elif kind == "dots":
        for row, y in enumerate(range(24, HORIZON, 44)):
            for x in range(20 + (22 if row % 2 else 0), RW, 44):
                pat.ell(x, y, 7)
    elif kind == "grid":
        for x in range(0, RW, 48):
            pat.line([(x, 0), (x, HORIZON)], 2.2, caps=False)
        for y in range(0, HORIZON, 48):
            pat.line([(0, y), (RW, y)], 2.2, caps=False)
    elif kind == "diamonds":
        for row, y in enumerate(range(10, HORIZON, 56)):
            for x in range(10 + (28 if row % 2 else 0), RW, 56):
                pat.poly([(x, y - 14), (x + 11, y), (x, y + 14), (x - 11, y)])
    elif kind == "checker":
        for r, y in enumerate(range(0, HORIZON, 60)):
            for q, x in enumerate(range(0, RW, 60)):
                if (r + q) % 2 == 0:
                    pat.rrect(x, y, x + 60, y + 60, 0)
    elif kind in ("stars", "hearts"):
        for row, y in enumerate(range(26, HORIZON - 20, 62)):
            for x in range(24 + (31 if row % 2 else 0), RW, 62):
                if kind == "stars":
                    s = 7
                    pat.poly([(x, y - s * 1.5), (x + s * 0.45, y - s * 0.45), (x + s * 1.5, y), (x + s * 0.45, y + s * 0.45),
                              (x, y + s * 1.5), (x - s * 0.45, y + s * 0.45), (x - s * 1.5, y), (x - s * 0.45, y - s * 0.45)])
                else:
                    pat.ell(x - 4.5, y - 3, 5.2)
                    pat.ell(x + 4.5, y - 3, 5.2)
                    pat.poly([(x - 9.4, y - 1), (x + 9.4, y - 1), (x, y + 10)])
    # панель внизу стены
    pan = dark(wall, 0.16)
    c.part(lambda q: q.rrect(-10, 330, RW + 10, HORIZON + 6, 0), pan, ow=1.6, shade=0, hl=1.5)
    for x in range(40, RW, 120):
        c.part(lambda q, x=x: q.rrect(x, 346, x + 84, 410, 8), dark(pan, 0.08), ow=1.1, shade=1.2, hl=0.6)
    c.part(lambda q: q.rrect(-10, 318, RW + 10, 336, 4), mix(pal["floor"], WHITE, 0.25), ow=1.6, shade=1.6, hl=1.0)
    c.part(lambda q: q.rrect(-10, 410, RW + 10, 436, 3), mix(pal["floor"], WHITE, 0.3), ow=1.6, shade=1.6, hl=1.0)


def _floor(c, pal):
    f = pal["floor"]
    p = c.pen(f)
    p.rrect(0, HORIZON, RW, RH, 0)
    alt = mix(f, WHITE, 0.12)
    seam = dark(f, 0.28)
    ytop, ybot = HORIZON + 8, RH
    for i in range(-9, 9):
        x0t, x1t = 410 + i * 64, 410 + (i + 1) * 64
        x0b, x1b = 410 + i * 112, 410 + (i + 1) * 112
        if i % 2 == 0:
            c.pen(alt).poly([(x0t, ytop), (x1t, ytop), (x1b, ybot), (x0b, ybot)])
        c.pen(seam).line([(x0t, ytop), (x0b, ybot)], 1.8, caps=False)
    for r, y in enumerate((466, 506, 556, 614)):
        t = (y - ytop) / (ybot - ytop)
        for i in range(-9, 9):
            if (i + r) % 3 == 0:
                xa = 410 + i * (64 + 48 * t)
                xb = 410 + (i + 1) * (64 + 48 * t)
                c.pen(seam).line([(xa, y), (xb, y)], 1.6, caps=False)


def _rug(c, pal):
    cx, cy, rx, ry = RUG
    col = pal["rug"]
    c.shadow(cx, cy + 8, rx + 8, ry, 60)
    c.part(lambda q: q.ell(cx, cy, rx, ry), col, ow=2.0, shade=4.0, hl=1.6)
    c.pen(mix(col, WHITE, 0.45)).line(arc_pts(cx, cy, rx - 16, ry - 8, 0, 360, 60), 4.0)
    c.pen(dark(col, 0.18)).line(arc_pts(cx, cy, rx - 46, ry - 20, 0, 360, 60), 3.0)
    for a in range(0, 360, 30):
        r = math.radians(a)
        c.pen(mix(col, WHITE, 0.3)).ell(cx + (rx - 30) * math.cos(r), cy + (ry - 14) * math.sin(r), 3.4, 2.2)


# ───────────── окно и погода ─────────────

def _cloud(d, K, x, y, s, col, edge):
    parts = ((0, 0, 22), (22, 6, 17), (-22, 7, 16), (8, -12, 17))
    for ow, c_ in ((3, edge), (0, col)):
        for dx, dy, r in parts:
            rr = (r + ow) * s * K
            d.ellipse(((x + dx * s) * K - rr, (y + dy * s) * K - rr, (x + dx * s) * K + rr, (y + dy * s) * K + rr), fill=c_)
        d.rounded_rectangle(((x - 22 * s) * K, (y + 5 * s - ow) * K, (x + 22 * s) * K, (y + 22 * s + ow) * K), 10 * s * K, fill=c_)


def _sky(c, mask, box, state):
    x0, y0, x1, y1 = box
    K = c.k
    layer = Image.new("RGBA", c.img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    top, bot = SKY[state]
    h = int((y1 - y0) * K)
    for i in range(h):
        d.line([(x0 * K, y0 * K + i), (x1 * K, y0 * K + i)], fill=mix(top, bot, i / h) + (255,))
    mx, my = (x0 + x1) / 2, y0 + 70
    cf, ce = (255, 255, 255), (150, 172, 210)
    if state == "healthy":
        for a in range(0, 360, 30):
            r = math.radians(a)
            d.polygon([((mx + 34 * math.cos(r - 0.12)) * K, (my + 34 * math.sin(r - 0.12)) * K),
                       ((mx + 52 * math.cos(r)) * K, (my + 52 * math.sin(r)) * K),
                       ((mx + 34 * math.cos(r + 0.12)) * K, (my + 34 * math.sin(r + 0.12)) * K)], fill=(255, 232, 120, 255))
        d.ellipse(((mx - 28) * K, (my - 28) * K, (mx + 28) * K, (my + 28) * K), fill=(255, 214, 70, 255))
        d.ellipse(((mx - 20) * K, (my - 22) * K, (mx + 6) * K, (my - 2) * K), fill=(255, 238, 140, 255))
        _cloud(d, K, x0 + 46, y1 - 62, 0.9, cf, ce)
        _cloud(d, K, x1 - 40, y0 + 130, 0.6, cf, ce)
    elif state == "sad":
        d.ellipse(((mx + 8) * K, (my - 28) * K, (mx + 64) * K, (my + 28) * K), fill=(255, 230, 150, 255))
        _cloud(d, K, mx - 10, my + 6, 1.4, (240, 244, 250), (150, 166, 196))
        _cloud(d, K, x1 - 36, y1 - 70, 0.8, (232, 238, 246), (150, 166, 196))
    elif state in ("weak", "sick"):
        cc = (206, 212, 224) if state == "weak" else (200, 216, 198)
        _cloud(d, K, mx - 24, y0 + 56, 1.5, cc, (120, 132, 160))
        _cloud(d, K, x1 - 40, y0 + 100, 1.0, cc, (120, 132, 160))
        for i in range(9):
            x = x0 + 14 + i * 20
            y = y0 + 110 + (i * 37) % 90
            d.line([(x * K, y * K), ((x - 5) * K, (y + 14) * K)], fill=(150, 190, 240, 255), width=int(2.4 * K))
    elif state == "dying":
        _cloud(d, K, mx - 30, y0 + 52, 1.6, (96, 100, 132), (50, 52, 80))
        _cloud(d, K, x1 - 34, y0 + 96, 1.2, (84, 88, 120), (50, 52, 80))
        for i in range(12):
            x = x0 + 8 + i * 16
            y = y0 + 110 + (i * 53) % 90
            d.line([(x * K, y * K), ((x - 6) * K, (y + 16) * K)], fill=(170, 200, 250, 255), width=int(2.4 * K))
        bolt = [(mx + 6, y0 + 66), (mx - 12, y0 + 112), (mx + 2, y0 + 112), (mx - 14, y0 + 160), (mx + 26, y0 + 98), (mx + 10, y0 + 98), (mx + 22, y0 + 66)]
        d.polygon([(x * K, y * K) for x, y in bolt], fill=(255, 240, 120, 255))
    else:
        for sx, sy, s in ((x0 + 30, y0 + 40, 4), (x0 + 120, y0 + 24, 3), (x1 - 34, y0 + 70, 4), (x0 + 60, y0 + 120, 3), (x1 - 70, y0 + 150, 3), (x0 + 24, y0 + 190, 4)):
            d.polygon([((sx) * K, (sy - s * 2) * K), ((sx + s * 0.6) * K, (sy - s * 0.6) * K), ((sx + s * 2) * K, sy * K), ((sx + s * 0.6) * K, (sy + s * 0.6) * K),
                       (sx * K, (sy + s * 2) * K), ((sx - s * 0.6) * K, (sy + s * 0.6) * K), ((sx - s * 2) * K, sy * K), ((sx - s * 0.6) * K, (sy - s * 0.6) * K)],
                      fill=(255, 246, 200, 255))
        d.ellipse(((mx + 10) * K, (my - 30) * K, (mx + 62) * K, (my + 22) * K), fill=(255, 244, 196, 255))
        d.ellipse(((mx + 28) * K, (my - 38) * K, (mx + 80) * K, (my + 14) * K), fill=SKY["dead"][0] + (255,))
    c.img.paste(layer, (0, 0), mask)


def _window(c, pal, state):
    x0, y0, x1, y1 = 78, 76, 262, 286
    wood = (186, 132, 88)
    c.part(lambda q: q.rrect(x0 - 14, y0 - 14, x1 + 14, y1 + 14, 16), wood, ow=2.0, shade=3, hl=1.4)
    glass = c.part(lambda q: q.rrect(x0, y0, x1, y1, 8), SKY[state][1], ow=1.6, shade=0, hl=0)
    _sky(c, glass, (x0, y0, x1, y1), state)
    mx = (x0 + x1) / 2
    c.part(lambda q: q.rrect(mx - 5, y0, mx + 5, y1, 2), wood, ow=1.4, shade=1.4, hl=0.8)
    c.part(lambda q: q.rrect(x0, y0 + 96, x1, y0 + 106, 2), wood, ow=1.4, shade=1.4, hl=0.8)
    c.pen((255, 255, 255, 70)).poly([(x0 + 14, y0 + 8), (x0 + 38, y0 + 8), (x0 + 12, y0 + 78)])
    c.part(lambda q: q.rrect(x0 - 28, y1 + 10, x1 + 28, y1 + 30, 6), mix(wood, WHITE, 0.2), ow=1.8, shade=2, hl=1.0)
    # горшок с растением
    c.part(lambda q: q.poly([(x1 - 24, y1 + 8), (x1 + 8, y1 + 8), (x1 + 2, y1 - 16), (x1 - 18, y1 - 16)]), (226, 110, 86), ow=1.4, shade=2, hl=0.8)
    for a, h in ((-40, 34), (0, 40), (40, 32)):
        r = math.radians(a - 90)
        tip = (x1 - 8 + h * math.cos(r), y1 - 14 + h * math.sin(r))
        c.part(lambda q, tip=tip: q.curve([(x1 - 8, y1 - 14), ((x1 - 8 + tip[0]) / 2, (y1 - 14 + tip[1]) / 2 - 4), tip], 9), (96, 190, 100), ow=1.3, shade=1.6, hl=0.8)
    # шторы
    acc = pal["acc"]
    c.part(lambda q: q.rrect(x0 - 70, 52, x1 + 70, 62, 4), wood, ow=1.6, shade=1.4, hl=0.8)
    for x in (x0 - 76, x1 + 76):
        c.part(lambda q, x=x: q.ell(x, 57, 8), (240, 200, 110), ow=1.4, shade=1.5, hl=0.8)
    for side in (-1, 1):
        base = x0 - 14 if side < 0 else x1 + 14
        pts = [(base - side * 52, 62), (base + side * 26, 62), (base + side * 14, 150), (base + side * 30, 230), (base + side * 12, 310), (base - side * 52, 310)]
        cur = c.part(lambda q, pts=pts: q.poly(pts), acc, ow=1.8, shade=3, hl=1.0)
        c.clip(cur, lambda q, base=base, side=side: [q.line([(base - side * (40 - i * 18), 64), (base - side * (40 - i * 18) + side * 8, 310)], 3) for i in range(5)], dark(acc, 0.14))
        c.part(lambda q, base=base, side=side: q.rrect(base - side * 52, 196, base + side * 20, 208, 5), mix(acc, WHITE, 0.4), ow=1.2, shade=1, hl=0.6)


# ───────────── мебель и декор ─────────────

def _lamp(c, pal, on):
    acc = pal["acc"]
    c.pen(OUT).line([(410, 0), (410, 44)], 2.2, caps=False)
    if on:
        layer = Image.new("RGBA", c.img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).polygon([(c.k * x, c.k * y) for x, y in [(390, 92), (430, 92), (640, 470), (180, 470)]], fill=(255, 244, 190, 52))
        c.img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(10 * c.k)))
    c.part(lambda q: q.poly(arc_pts(410, 82, 36, 38, 180, 360, 18)), acc, ow=1.8, shade=3, hl=1.2)
    c.part(lambda q: q.rrect(372, 78, 448, 90, 5), dark(acc, 0.18), ow=1.6, shade=1, hl=0.6)
    c.part(lambda q: q.ell(410, 98, 12, 10), (255, 238, 150) if on else (150, 150, 160), ow=1.5, shade=0, hl=0)
    if on:
        c.glint(406, 95, 4, 3)


def _bunting(c, pal):
    cols = [pal["acc"], (255, 255, 255), pal["rug"], (255, 226, 120)]
    pts = [(0, 28), (205, 70), (410, 86), (615, 70), (820, 28)]
    curve = spline(pts, closed=False, n=20)
    c.pen(OUT).line(curve, 2.0, caps=False)
    for i in range(1, 19):
        j = int(len(curve) * i / 19.5)
        x, y = curve[j]
        col = cols[i % 4]
        c.part(lambda q, x=x, y=y: q.poly([(x - 17, y), (x + 17, y + 2), (x, y + 38)]), col, ow=1.4, shade=1.6, hl=0.6)


def _bookshelf(c, pal):
    wood = (176, 124, 82)
    c.part(lambda q: q.rrect(560, 110, 790, 432, 8), wood, ow=2.0, shade=3, hl=1.2)
    inner = dark(wood, 0.35)
    for y0, y1 in ((122, 200), (212, 292), (304, 420)):
        c.part(lambda q, y0=y0, y1=y1: q.rrect(572, y0, 778, y1, 3), inner, ow=1.2, shade=0, hl=0)
    cols = [(232, 80, 90), (90, 150, 230), (250, 200, 70), (100, 200, 140), (180, 120, 220), (255, 140, 90)]
    for row, (y1, hh) in enumerate(((200, 60), (292, 64))):
        x = 584
        for i in range(8):
            w = 14 + (i * 7 + row * 3) % 9
            h = hh - (i * 11 + row * 5) % 20
            c.part(lambda q, x=x, w=w, h=h, y1=y1: q.rrect(x, y1 - h, x + w, y1, 2), cols[(i + row * 2) % 6], ow=1.1, shade=1.0, hl=0.5)
            x += w + 3
    # нижняя полка: растение и кубок
    c.part(lambda q: q.poly([(600, 420), (650, 420), (644, 376), (606, 376)]), (232, 120, 96), ow=1.4, shade=1.6, hl=0.8)
    for a, h in ((-48, 46), (-12, 54), (24, 50), (58, 40)):
        r = math.radians(a - 90)
        tip = (625 + h * math.cos(r), 376 + h * math.sin(r))
        c.part(lambda q, tip=tip: q.curve([(625, 378), ((625 + tip[0]) / 2, (378 + tip[1]) / 2 - 6), tip], 11), (92, 188, 100), ow=1.3, shade=1.6, hl=0.8)
    c.part(lambda q: q.poly([(700, 420), (740, 420), (734, 398), (706, 398)]), (240, 200, 80), ow=1.2, shade=1, hl=0.5)
    c.part(lambda q: q.poly([(704, 398), (736, 398), (732, 366), (708, 366)]), (252, 220, 100), ow=1.2, shade=1.2, hl=0.6)
    star4(c, 720, 382, 7, (255, 255, 255), ow=0.6)


def _frame(c, x, y, w, h, kind, pal):
    wood = (176, 124, 82)
    c.part(lambda q: q.rrect(x, y, x + w, y + h, 6), wood, ow=1.8, shade=2.4, hl=1.0)
    inner = c.part(lambda q: q.rrect(x + 10, y + 10, x + w - 10, y + h - 10, 3), (255, 246, 226), ow=1.2, shade=0, hl=0)
    if kind == "sun":
        c.clip(inner, lambda q: q.ell(x + w / 2, y + h * 0.62, w * 0.28), (255, 200, 80))
        c.clip(inner, lambda q: q.rrect(x, y + h * 0.7, x + w, y + h, 0), (120, 200, 150))
    else:
        c.clip(inner, lambda q: (q.ell(x + w / 2, y + h * 0.4, w * 0.18), q.ell(x + w / 2, y + h * 0.9, w * 0.34)), pal["acc"])


def _poster(c, pal, x, y):
    c.part(lambda q: q.rrect(x, y, x + 120, y + 160, 4), (40, 36, 70), ow=1.8, shade=2, hl=0.8)
    c.part(lambda q: q.poly([(x + 70, y + 20), (x + 38, y + 86), (x + 62, y + 86), (x + 46, y + 142), (x + 92, y + 66), (x + 66, y + 66), (x + 84, y + 20)]), (255, 226, 80), ow=1.3, shade=1.6, hl=0.6)
    for i, col in enumerate((pal["acc"], (110, 220, 220))):
        c.pen(col).ell(x + 20 + i * 80, y + 20 + i * 8, 4.5)
    c.pen(pal["acc"]).rrect(x + 14, y + 146, x + 106, y + 152, 2)
    c.pen((255, 255, 255)).rrect(x + 3, y + 3, x + 6, y + 40, 1)


def _clock(c, x, y):
    c.part(lambda q: q.ell(x, y, 40), (240, 200, 110), ow=2.0, shade=3, hl=1.2)
    c.part(lambda q: q.ell(x, y, 31), (255, 250, 236), ow=1.4, shade=0, hl=0)
    for a in range(0, 360, 30):
        r = math.radians(a)
        c.pen(OUT).line([(x + 25 * math.cos(r), y + 25 * math.sin(r)), (x + 29 * math.cos(r), y + 29 * math.sin(r))], 1.8)
    c.pen(OUT).line([(x, y), (x - 8, y - 16)], 2.6)
    c.pen(OUT).line([(x, y), (x + 14, y + 4)], 2.0)
    c.pen((232, 60, 70)).ell(x, y, 3)


def _armchair(c, pal):
    acc = pal["acc"]
    x, y = 612, 322
    c.part(lambda q: q.rrect(x, y, x + 178, y + 120, 32), acc, ow=2.0, shade=4, hl=1.4)
    for s in (0, 1):
        ax = x - 14 + s * 164
        c.part(lambda q, ax=ax: q.rrect(ax, y + 60, ax + 42, y + 138, 16), dark(acc, 0.1), ow=1.8, shade=3, hl=1.0)
    c.part(lambda q: q.rrect(x + 18, y + 78, x + 160, y + 128, 14), light(acc, 0.12), ow=1.8, shade=3, hl=1.0)
    for lx in (x + 8, x + 140):
        c.part(lambda q, lx=lx: q.rrect(lx, y + 126, lx + 22, y + 138, 4), (150, 100, 66), ow=1.4, shade=0, hl=0)
    c.part(lambda q: q.poly([(x + 18, y + 82), (x + 158, y + 74), (x + 160, y + 100), (x + 18, y + 108)]), (255, 236, 200), ow=1.4, shade=2, hl=0.8)
    for i in range(5):
        c.pen(mix(acc, WHITE, 0.4)).rrect(x + 26 + i * 26, y + 84, x + 36 + i * 26, y + 104, 2)


def _beanbag(c, pal):
    acc = pal["acc"]
    pts = [(640, 468), (650, 420), (690, 386), (740, 392), (780, 430), (790, 468), (730, 480)]
    bag = c.part(lambda q: q.blob(pts), acc, ow=2.0, shade=5, hl=1.4)
    c.clip(bag, lambda q: q.ell(700, 410, 40, 14), light(acc, 0.25))
    c.pen(dark(acc, 0.22)).line([(690, 400), (686, 470)], 2.4)


def _blocks(c, x, y):
    def cube(cx, cy, s, col, ch):
        c.part(lambda q: q.rrect(cx, cy, cx + s, cy + s, 4), col, ow=1.6, shade=2.2, hl=0.8)
        c.part(lambda q: q.poly([(cx, cy), (cx + s, cy), (cx + s + 10, cy - 10), (cx + 10, cy - 10)]), light(col, 0.3), ow=1.4, shade=0, hl=0)
        d = ImageDraw.Draw(c.img)
        d.text(((cx + s / 2) * c.k, (cy + s / 2) * c.k), ch, font=font(int(s * 0.62 * c.k)), fill=WHITE, anchor="mm",
               stroke_width=int(1.2 * c.k), stroke_fill=OUT)
    cube(x, y + 52, 52, (232, 80, 90), "А")
    cube(x + 58, y + 52, 52, (90, 150, 230), "Б")
    cube(x + 29, y, 52, (250, 200, 70), "В")


def _mobile(c, pal):
    c.pen(OUT).line([(560, 0), (560, 40)], 2.0, caps=False)
    c.part(lambda q: q.rrect(500, 38, 620, 46, 3), (200, 150, 100), ow=1.6, shade=1, hl=0.6)
    for x, y, col, kind in ((510, 100, (255, 220, 90), "star"), (560, 132, (140, 200, 255), "moon"), (610, 96, (255, 160, 190), "heart")):
        c.pen(OUT).line([(x, 46), (x, y - 14)], 1.6, caps=False)
        if kind == "star":
            star4(c, x, y, 16, col, ow=1.2)
        elif kind == "heart":
            heart(c, x, y, 13, col, ow=1.2)
        else:
            c.part(lambda q, x=x, y=y: (q.ell(x, y, 15), q.ell(x + 8, y - 5, 12, fill=0)), col, ow=1.3, shade=1.4, hl=0.6)


def _bowl(c, x, y):
    c.shadow(x, y + 24, 48, 9, 70)
    c.part(lambda q: q.ell(x, y, 44, 14), (236, 90, 110), ow=1.8, shade=0, hl=0)
    c.part(lambda q: q.poly([(x - 44, y), (x + 44, y), (x + 36, y + 28), (x - 36, y + 28)]), (236, 90, 110), ow=1.8, shade=3, hl=1.2)
    inner = c.part(lambda q: q.ell(x, y, 38, 10), (120, 70, 60), ow=1.2, shade=0, hl=0)
    for dx, dy in ((-20, 0), (-8, -3), (6, 1), (18, -2), (-1, 4), (24, 3)):
        c.part(lambda q, dx=dx, dy=dy: q.ell(x + dx, y + dy - 3, 5.2, 4), (232, 170, 90), ow=0.9, shade=0, hl=0)
    heart(c, x, y + 16, 7, (255, 220, 230), ow=0.9)


def _ball(c, x, y):
    c.shadow(x, y + 24, 30, 7, 70)
    b = c.part(lambda q: q.ell(x, y, 26), (90, 160, 240), ow=1.8, shade=4, hl=1.4)
    c.clip(b, lambda q: q.rrect(x - 30, y - 6, x + 30, y + 6, 0), (255, 255, 255))
    c.clip(b, lambda q: q.line([(x - 12, y - 28), (x + 2, y + 28)], 7), (255, 214, 90))
    c.glint(x - 10, y - 12, 4.4, 6)


def _plant_floor(c, x, y):
    c.part(lambda q: q.poly([(x - 30, y), (x + 30, y), (x + 22, y + 52), (x - 22, y + 52)]), (226, 110, 86), ow=1.8, shade=3, hl=1.0)
    for a, h in ((-60, 70), (-30, 92), (0, 100), (30, 88), (60, 66)):
        r = math.radians(a - 90)
        tip = (x + h * math.cos(r), y + 6 + h * math.sin(r))
        c.part(lambda q, tip=tip: q.curve([(x, y + 4), ((x + tip[0]) / 2, (y + tip[1]) / 2 - 10), tip], 16), (82, 186, 100), ow=1.5, shade=2, hl=0.8)


def _candle(c, x, y):
    layer = Image.new("RGBA", c.img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse(((x - 90) * c.k, (y - 120) * c.k, (x + 90) * c.k, (y + 40) * c.k), fill=(255, 200, 100, 80))
    layer = layer.filter(ImageFilter.GaussianBlur(26 * c.k / 2))
    c.img.alpha_composite(layer)
    c.part(lambda q: q.rrect(x - 12, y - 40, x + 12, y + 20, 4), (250, 246, 232), ow=1.6, shade=2.4, hl=1.0)
    c.part(lambda q: q.ell(x, y + 22, 26, 7), (200, 180, 120), ow=1.5, shade=0, hl=0)
    c.part(lambda q: q.poly([(x, y - 74), (x + 9, y - 52), (x, y - 42), (x - 9, y - 52)]), (255, 190, 70), ow=1.2, shade=0, hl=0)
    c.part(lambda q: q.poly([(x, y - 62), (x + 4, y - 52), (x, y - 46), (x - 4, y - 52)]), (255, 244, 170), ow=0, shade=0, hl=0)


# ───────────── свет и растр ─────────────

SHAFT = {   # цвет и сила луча из окна по самочувствию
    "healthy": ((255, 240, 176), 58), "sad": ((236, 238, 250), 40), "weak": ((214, 222, 240), 28),
    "sick": ((214, 236, 200), 28), "dying": ((170, 180, 230), 22), "dead": ((120, 140, 230), 40),
}


def _shaft(c, state):
    """Мягкий луч из окна на стену и пол, как свет из окна в открытках."""
    col, alpha = SHAFT[state]
    layer = Image.new("RGBA", c.img.size, (0, 0, 0, 0))
    k = c.k
    ImageDraw.Draw(layer).polygon([(k * x, k * y) for x, y in ((92, 290), (250, 290), (500, 620), (196, 620))], fill=col + (alpha,))
    c.img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(7 * k)))


_HT = {}


def _halftone():
    """Комикс-растр в углах комнаты: точки крупнее к краю. Считается один раз на всё."""
    if "m" not in _HT:
        k = 2
        mask = Image.new("L", (RW * k, RH * k), 0)
        d = ImageDraw.Draw(mask)
        step = 18
        for row, y in enumerate(range(0, RH + step, step)):
            for x in range((step // 2) * (row % 2), RW + step, step):
                dx, dy = (x - RW * 0.5) / (RW * 0.5), (y - RH * 0.5) / (RH * 0.5)
                edge = max(0.0, (dx * dx + dy * dy) ** 0.5 - 0.78) * (1.0 + 0.35 * max(0.0, dx + dy))
                r = min(7.0, 9.0 * edge) * k
                if r > 0.9 * k:
                    d.ellipse((x * k - r, y * k - r, x * k + r, y * k + r), fill=255)
        _HT["m"] = mask.reduce(k).point(lambda v: int(v * 0.30))
    return _HT["m"]


def _sparkles(c, state):
    """Пылинки и искры в луче света: только у бодрых питомцев."""
    if state not in ("healthy", "sad"):
        return
    for x, y, r in ((170, 330, 7), (236, 410, 5), (330, 470, 6), (120, 480, 4), (290, 360, 4)):
        star4(c, x, y, r, (255, 255, 255), ow=0.7)


# ───────────── сборка комнаты ─────────────

def _grade(img, state):
    mul, vig = LIGHT[state]
    rgb = img.convert("RGB")
    if mul != (255, 255, 255):
        rgb = ImageChops.multiply(rgb, Image.new("RGB", rgb.size, mul))
    grad = Image.radial_gradient("L").resize(rgb.size, Image.BICUBIC)
    mask = grad.point(lambda v: int(max(0, v - 90) * 255 / 165 * vig))
    return Image.composite(Image.new("RGB", rgb.size, (24, 14, 46)), rgb, mask)


def draw_room(look, base, stage, state):
    key = (look, stage, state)
    if key in _cache:
        return _cache[key].copy()
    pal = palette_for(look, base)
    c = Canvas(RW, RH, 2)
    _wall(c, pal)
    if stage in ("egg", "baby"):
        _bunting(c, pal)
    if stage == "baby":
        _mobile(c, pal)
    _window(c, pal, state)
    if stage in ("egg", "baby", "teen"):
        _frame(c, 470, 126, 78, 96, "sun", pal) if stage != "baby" else None
    if stage == "teen":
        _poster(c, pal, 336, 96)
        _frame(c, 570, 140, 80, 100, "pet", pal)
    if stage == "adult":
        _bookshelf(c, pal)
        _frame(c, 340, 112, 86, 110, "sun", pal)
        _frame(c, 442, 136, 70, 90, "pet", pal)
    if stage == "elder":
        _clock(c, 420, 150)
        _frame(c, 484, 190, 72, 92, "pet", pal)
        _frame(c, 330, 208, 62, 78, "sun", pal)
    _floor(c, pal)
    _rug(c, pal)
    _shaft(c, state)
    if stage == "adult":
        _plant_floor(c, 92, 470)
    if stage == "elder":
        _armchair(c, pal)
    if stage == "teen":
        _beanbag(c, pal)
    _lamp(c, pal, state != "dead")
    if stage in ("egg", "baby"):
        _blocks(c, 78, 478)
    _bowl(c, 702 if stage not in ("elder", "teen") else 128, 548 if stage not in ("elder", "teen") else 552)
    _ball(c, 130 if stage in ("egg", "baby", "adult") else 710, 590)
    _sparkles(c, state)
    room = c.result(RW, RH)
    out = _grade(room, state).convert("RGBA")
    out.paste((24, 14, 46, 255), (0, 0), _halftone())
    if state == "dead":
        cd = Canvas(RW, RH, 2)
        _candle(cd, 706, 566)
        out.alpha_composite(cd.result(RW, RH))
    if len(_cache) > 40:
        _cache.pop(next(iter(_cache)))
    _cache[key] = out
    return out.copy()
