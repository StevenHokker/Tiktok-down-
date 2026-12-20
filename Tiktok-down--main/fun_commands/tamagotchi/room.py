"""Комната питомца: обои и дощатый пол с объёмом, окно с погодой и пейзажем, мебель по стадии роста,
свет из окна и лампы, настроение по самочувствию.

Рисуется один раз на пару (внешность, стадия, состояние) и кэшируется. Всё держится на мягком объёме
gfx.Canvas.part: у каждой детали свой контур, тень, свет и зерно, поэтому комната не выглядит набором
плоских фигур. Поверх идут лучи света, пыль в луче, виньетка и плёночное зерно.
"""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .gfx import OUT, WHITE, Canvas, arc_pts, dark, font, light, mix, spline, edge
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


# ───────────── общие помощники ─────────────

def _layer(c):
    return Image.new("RGBA", c.img.size, (0, 0, 0, 0))


def _put(c, layer, blur=0.0):
    if blur:
        layer = layer.filter(ImageFilter.GaussianBlur(blur * c.k))
    c.img.alpha_composite(layer)


def _local(c, xs, ys, blur, color):
    """Прозрачный слой только вокруг фигуры (быстро): (слой, смещение, масштаб)."""
    K = c.k
    m = int(blur * K * 3) + 2
    x0, y0 = max(0, int(min(xs) * K) - m), max(0, int(min(ys) * K) - m)
    x1, y1 = min(c.W, int(max(xs) * K) + m), min(c.H, int(max(ys) * K) + m)
    if x1 <= x0 or y1 <= y0:
        return None
    return Image.new("RGBA", (x1 - x0, y1 - y0), tuple(color[:3]) + (0,)), x0, y0


def _glow(c, pts, color, blur=8.0):
    """Мягкий многоугольник света или тени поверх готового."""
    loc = _local(c, [p[0] for p in pts], [p[1] for p in pts], blur, color)
    if loc is None:
        return
    lay, x0, y0 = loc
    ImageDraw.Draw(lay).polygon([(x * c.k - x0, y * c.k - y0) for x, y in pts], fill=tuple(color))
    c.img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(blur * c.k)), (x0, y0))


def _glow_ell(c, x, y, rx, ry, color, blur=8.0):
    loc = _local(c, (x - rx, x + rx), (y - ry, y + ry), blur, color)
    if loc is None:
        return
    lay, x0, y0 = loc
    ImageDraw.Draw(lay).ellipse(((x - rx) * c.k - x0, (y - ry) * c.k - y0, (x + rx) * c.k - x0, (y + ry) * c.k - y0), fill=tuple(color))
    c.img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(blur * c.k)), (x0, y0))


def _vgrad(c, y0, y1, top, bot, x0=0, x1=None):
    """Вертикальный градиент прямоугольником (в единицах холста)."""
    x1 = RW if x1 is None else x1
    w, h = int((x1 - x0) * c.k), max(1, int((y1 - y0) * c.k))
    mask = Image.linear_gradient("L").resize((w, h))
    img = Image.composite(Image.new("RGB", (w, h), tuple(bot)), Image.new("RGB", (w, h), tuple(top)), mask)
    c.img.paste(img.convert("RGBA"), (int(x0 * c.k), int(y0 * c.k)))


def _shadow_under(c, x, y, rx, ry, a=90):
    c.shadow(x, y, rx, ry, a)


def _leaf(c, x, y, ang, ln, wd, col):
    """Лист: заострённый, с жилкой. ang в градусах: 0 вправо, -90 вверх."""
    a = math.radians(ang)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    pts = [(x, y),
           (x + ux * ln * 0.30 + nx * wd * 0.62, y + uy * ln * 0.30 + ny * wd * 0.62),
           (x + ux * ln * 0.66 + nx * wd * 0.50, y + uy * ln * 0.66 + ny * wd * 0.50),
           (x + ux * ln, y + uy * ln),
           (x + ux * ln * 0.66 - nx * wd * 0.50, y + uy * ln * 0.66 - ny * wd * 0.50),
           (x + ux * ln * 0.30 - nx * wd * 0.62, y + uy * ln * 0.30 - ny * wd * 0.62)]
    c.part(lambda q: q.blob(pts), col, ow=1.1, shade=1.6, hl=0.7, tex=0)
    c.pen(light(col, 0.38)).line([(x + ux * 2, y + uy * 2), (x + ux * ln * 0.88, y + uy * ln * 0.88)], 0.8)
    c.pen(dark(col, 0.12)).line([(x + ux * ln * 0.4, y + uy * ln * 0.4), (x + ux * ln * 0.62 + nx * wd * 0.3, y + uy * ln * 0.62 + ny * wd * 0.3)], 0.5)
    c.pen(dark(col, 0.12)).line([(x + ux * ln * 0.4, y + uy * ln * 0.4), (x + ux * ln * 0.62 - nx * wd * 0.3, y + uy * ln * 0.62 - ny * wd * 0.3)], 0.5)


def _plant(c, x, y, s=1.0, fan=(-62, -34, -8, 18, 44, 70), ln=70, col=(82, 186, 100), pot=(226, 110, 86)):
    """Горшок с листьями, стоящий основанием на y."""
    w0, w1, hh = 30 * s, 22 * s, 52 * s
    c.shadow(x, y + hh + 2, 34 * s, 7 * s, 70)
    for i, a in enumerate(fan):
        k = 0.82 + 0.18 * ((i * 7) % 5) / 4
        _leaf(c, x + (i - 2.5) * 2.2 * s, y + 10 * s, a - 90 + (a * 0.0), ln * s * k, 17 * s, mix(col, dark(col, 0.25), (i % 3) * 0.3))
    c.part(lambda q: q.poly([(x - w0, y), (x + w0, y), (x + w1, y + hh), (x - w1, y + hh)]), pot, ow=1.5, shade=3, hl=1.0, tex=0.5)
    c.part(lambda q: q.rrect(x - w0 - 3 * s, y - 7 * s, x + w0 + 3 * s, y + 7 * s, 4 * s), light(pot, 0.12), ow=1.4, shade=2, hl=0.8, tex=0.4)
    c.pen(dark(pot, 0.3)).ell(x, y - 2 * s, w0 - 4 * s, 3.4 * s)


# ───────────── стена и пол ─────────────

def _wall(c, pal):
    wall = pal["wall"]
    _vgrad(c, 0, HORIZON + 6, light(wall, 0.10), dark(wall, 0.07))
    alt = mix(wall, WHITE, 0.16) if sum(wall) > 420 else mix(wall, WHITE, 0.09)
    pat = c.pen(alt)
    kind = pal["pat"]
    if kind == "stripes":
        for x in range(0, RW, 70):
            pat.rrect(x, 0, x + 34, HORIZON, 0)
            c.pen(mix(alt, WHITE, 0.3)).rrect(x + 4, 0, x + 7, HORIZON, 0)
    elif kind == "dots":
        for row, y in enumerate(range(24, HORIZON, 44)):
            for x in range(20 + (22 if row % 2 else 0), RW, 44):
                pat.ell(x, y, 7)
                c.pen(mix(alt, WHITE, 0.4)).ell(x - 2, y - 2, 2.2)
    elif kind == "grid":
        for x in range(0, RW, 48):
            pat.line([(x, 0), (x, HORIZON)], 2.2, caps=False)
        for y in range(0, HORIZON, 48):
            pat.line([(0, y), (RW, y)], 2.2, caps=False)
    elif kind == "diamonds":
        for row, y in enumerate(range(10, HORIZON, 56)):
            for x in range(10 + (28 if row % 2 else 0), RW, 56):
                pat.poly([(x, y - 14), (x + 11, y), (x, y + 14), (x - 11, y)])
                c.pen(mix(alt, WHITE, 0.3)).poly([(x, y - 7), (x + 5, y), (x, y + 7), (x - 5, y)])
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
    # лепнина под потолком
    c.part(lambda q: q.rrect(-10, -12, RW + 10, 18, 3), mix(wall, WHITE, 0.55), ow=1.4, shade=2.6, hl=1.2, tex=0.3)
    c.part(lambda q: q.rrect(-10, 18, RW + 10, 25, 2), mix(wall, WHITE, 0.38), ow=1.0, shade=1.4, hl=0.7, tex=0.2)
    # панели внизу стены
    pan = mix(wall, (70, 50, 90), 0.17)
    c.part(lambda q: q.rrect(-10, 330, RW + 10, HORIZON + 6, 0), pan, ow=1.4, shade=1.2, hl=1.0, tex=0.5)
    for x in range(34, RW, 118):
        c.part(lambda q, x=x: q.rrect(x, 348, x + 88, 408, 7), mix(pan, WHITE, 0.07), ow=1.0, shade=2.2, hl=1.0, tex=0.4)
        c.part(lambda q, x=x: q.rrect(x + 10, 358, x + 78, 398, 4), mix(pan, (70, 50, 90), 0.08), ow=0.7, shade=1.6, hl=0.6, tex=0.3)
    c.part(lambda q: q.rrect(-10, 316, RW + 10, 336, 4), mix(pal["floor"], WHITE, 0.32), ow=1.4, shade=2.4, hl=1.2, tex=0.4)
    # плинтус
    c.part(lambda q: q.rrect(-10, 408, RW + 10, 440, 3), mix(pal["floor"], WHITE, 0.42), ow=1.4, shade=2.4, hl=1.2, tex=0.4)
    c.part(lambda q: q.rrect(-10, 408, RW + 10, 414, 2), mix(pal["floor"], WHITE, 0.55), ow=0.8, shade=0, hl=0.6, tex=0)


def _floor(c, pal):
    f = pal["floor"]
    rnd = random.Random(11)
    ytop, ybot = HORIZON + 10, RH + 4
    c.pen(dark(f, 0.2)).rrect(0, HORIZON, RW, RH, 0)
    rows = 4
    for i in range(-9, 9):
        x0t, x1t = 410 + i * 64, 410 + (i + 1) * 64
        x0b, x1b = 410 + i * 112, 410 + (i + 1) * 112
        tone = rnd.uniform(-0.10, 0.10)
        col = mix(f, WHITE, tone * 1.3) if tone > 0 else mix(f, (70, 34, 22), -tone * 1.5)
        c.pen(col).poly([(x0t, ytop), (x1t, ytop), (x1b, ybot), (x0b, ybot)])
        # годичные кольца и волокна дерева
        for j in range(4):
            u = rnd.uniform(0.12, 0.88)
            wob = rnd.uniform(-3.0, 3.0)
            xt, xb = x0t + (x1t - x0t) * u, x0b + (x1b - x0b) * u
            pts = [(xt, ytop), ((xt + xb) / 2 + wob, (ytop + ybot) / 2), (xb, ybot)]
            c.pen(mix(col, (92, 50, 30), 0.20 + 0.1 * (j % 2))).line(spline(pts, closed=False, n=8), 0.8 + 0.3 * (j % 2), caps=False)
        # поперечные стыки: у каждой доски свои, чтобы не выстраивались в линию
        for r in range(rows):
            t = (r + (i * 0.37) % 1.0 + 0.22) / rows
            if not 0.06 < t < 0.98:
                continue
            y = ytop + (ybot - ytop) * t
            xa, xb = x0t + (x0b - x0t) * t, x1t + (x1b - x1t) * t
            c.pen(dark(col, 0.34)).line([(xa, y), (xb, y + 0.5)], 1.5, caps=False)
            c.pen(light(col, 0.22)).line([(xa, y + 1.5), (xb, y + 2.0)], 0.8, caps=False)
            if rnd.random() < 0.32:                                          # сучок
                u = rnd.uniform(0.3, 0.7)
                kx, ky = xa + (xb - xa) * u, y + rnd.uniform(10, 22) * (0.6 + t)
                c.pen(mix(col, (80, 40, 24), 0.5)).ell(kx, ky, 4.2 * (0.6 + t), 2.4 * (0.6 + t))
                c.pen(col).ell(kx, ky, 2.2 * (0.6 + t), 1.1 * (0.6 + t))
        c.pen(dark(f, 0.42)).line([(x0t, ytop), (x0b, ybot)], 1.9, caps=False)
        c.pen(light(f, 0.30)).line([(x0t + 1.8, ytop), (x0b + 2.8, ybot)], 0.9, caps=False)
    # тень от стены и глянец
    _glow(c, [(0, HORIZON + 2), (RW, HORIZON + 2), (RW, HORIZON + 30), (0, HORIZON + 30)], (40, 20, 40, 95), 7)
    _glow(c, [(0, 470), (250, 450), (440, 640), (0, 640)], (255, 248, 230, 26), 14)


def _rug(c, pal):
    cx, cy, rx, ry = RUG
    col = pal["rug"]
    c.shadow(cx, cy + 9, rx + 10, ry + 2, 70)
    # бахрома
    for a in range(0, 360, 6):
        r = math.radians(a)
        x0, y0 = cx + (rx - 2) * math.cos(r), cy + (ry - 1) * math.sin(r)
        x1, y1 = cx + (rx + 11) * math.cos(r), cy + (ry + 6) * math.sin(r)
        c.pen(mix(col, WHITE, 0.62)).line([(x0, y0), (x1, y1)], 1.5)
    c.part(lambda q: q.ell(cx, cy, rx, ry), col, ow=1.8, shade=4.0, hl=1.4, tex=0.9)
    # тканый узор: кольца разной ширины, зигзаг и ромбики
    c.pen(mix(col, WHITE, 0.5)).line(arc_pts(cx, cy, rx - 14, ry - 7, 0, 360, 72), 4.0)
    c.pen(dark(col, 0.20)).line(arc_pts(cx, cy, rx - 26, ry - 12, 0, 360, 72), 2.4)
    c.pen(mix(col, (255, 220, 120), 0.45)).line(arc_pts(cx, cy, rx - 54, ry - 25, 0, 360, 72), 2.0)
    for a in range(0, 360, 20):
        r = math.radians(a)
        px, py = cx + (rx - 40) * math.cos(r), cy + (ry - 18) * math.sin(r)
        c.pen(mix(col, WHITE, 0.55)).poly([(px, py - 3.4), (px + 5.2, py), (px, py + 3.4), (px - 5.2, py)])
    # мягкий ворс: тёмный и светлый
    lay = _layer(c)
    rnd = random.Random(5)
    d = ImageDraw.Draw(lay)
    for _ in range(420):
        a = rnd.uniform(0, 2 * math.pi)
        rr = math.sqrt(rnd.random())
        x, y = cx + (rx - 6) * rr * math.cos(a), cy + (ry - 3) * rr * math.sin(a)
        tone = (255, 255, 255, 46) if rnd.random() < 0.5 else (40, 20, 60, 40)
        d.line([(x * c.k, y * c.k), ((x + rnd.uniform(-3, 3)) * c.k, (y + rnd.uniform(-1.2, 1.2)) * c.k)], fill=tone, width=max(1, int(0.9 * c.k)))
    c.img.alpha_composite(lay)


# ───────────── окно и погода ─────────────

def _cloud(c, x, y, s, top, bot, mask=None):
    """Мягкое облако: светлый верх, холодная тень снизу, без контура."""
    K = c.k
    loc = _local(c, (x - 48 * s, x + 48 * s), (y - 34 * s, y + 40 * s), 1.0, top)
    if loc is None:
        return
    lay, ox, oy = loc
    d = ImageDraw.Draw(lay)
    parts = ((0, 0, 22), (24, 7, 17), (-24, 8, 16), (9, -13, 17), (-9, -5, 15), (0, 12, 22))
    for col, lift in ((bot, 4 * s), (top, 0)):
        for dx, dy, r in parts:
            rr = r * s * K
            cx_, cy_ = (x + dx * s) * K - ox, (y + dy * s + lift) * K - oy
            d.ellipse((cx_ - rr, cy_ - rr, cx_ + rr, cy_ + rr), fill=tuple(col) + (255,))
    lay = lay.filter(ImageFilter.GaussianBlur(0.7 * K))
    if mask is not None:
        lay.putalpha(ImageChops.multiply(lay.getchannel("A"), mask.crop((ox, oy, ox + lay.width, oy + lay.height))))
    c.img.alpha_composite(lay, (ox, oy))


HILLS = {"healthy": ((124, 196, 120), (92, 168, 104)), "sad": ((128, 168, 130), (100, 140, 112)),
         "weak": ((132, 150, 140), (108, 124, 120)), "sick": ((140, 166, 112), (112, 138, 96)),
         "dying": ((70, 80, 100), (54, 62, 84)), "dead": ((24, 30, 64), (16, 20, 50))}


def _sky(c, mask, box, state):
    x0, y0, x1, y1 = box
    K = c.k
    top, bot = SKY[state]
    h = int((y1 - y0) * K)
    gw = int((x1 - x0) * K)
    layer = Image.new("RGBA", (gw, h), (0, 0, 0, 255))
    d = ImageDraw.Draw(layer)
    for i in range(h):
        d.line([(0, i), (gw, i)], fill=mix(top, bot, i / h) + (255,))
    c.img.paste(layer, (int(x0 * K), int(y0 * K)), mask.crop((int(x0 * K), int(y0 * K), int(x0 * K) + gw, int(y0 * K) + h)))
    mx, my = (x0 + x1) / 2, y0 + 62
    cf, cb = (255, 255, 255), (186, 204, 236)
    if state == "healthy":
        _glow_ell(c, mx, my, 70, 70, (255, 240, 170, 120), 16)               # сияние солнца
        _glow_ell(c, mx, my, 40, 40, (255, 232, 130, 190), 6)
        loc = _local(c, (mx - 60, mx + 60), (my - 60, my + 60), 0.5, (255, 236, 140))
        if loc is not None:
            rays, rx0, ry0 = loc
            rd = ImageDraw.Draw(rays)
            for a in range(0, 360, 30):
                r = math.radians(a)
                rd.polygon([((mx + 34 * math.cos(r - 0.10)) * K - rx0, (my + 34 * math.sin(r - 0.10)) * K - ry0),
                            ((mx + 56 * math.cos(r)) * K - rx0, (my + 56 * math.sin(r)) * K - ry0),
                            ((mx + 34 * math.cos(r + 0.10)) * K - rx0, (my + 34 * math.sin(r + 0.10)) * K - ry0)], fill=(255, 236, 140, 210))
            c.img.alpha_composite(rays.filter(ImageFilter.GaussianBlur(0.5 * K)), (rx0, ry0))
        c.part(lambda q: q.ell(mx, my, 27), (255, 214, 74), ow=0, shade=2.2, hl=1.2, tex=0)
        _cloud(c, x0 + 46, y1 - 78, 0.9, cf, cb, mask)
        _cloud(c, x1 - 40, y0 + 132, 0.55, cf, cb, mask)
    elif state == "sad":
        _glow_ell(c, mx + 36, my, 54, 50, (255, 232, 160, 110), 14)
        c.part(lambda q: q.ell(mx + 36, my, 24), (255, 226, 140), ow=0, shade=2.0, hl=1.0, tex=0)
        _cloud(c, mx - 10, my + 8, 1.4, (244, 247, 252), (170, 184, 212), mask)
        _cloud(c, x1 - 36, y1 - 78, 0.8, (236, 241, 248), (170, 184, 212), mask)
    elif state in ("weak", "sick"):
        cc = ((214, 220, 232), (148, 158, 184)) if state == "weak" else ((206, 222, 204), (134, 158, 134))
        _cloud(c, mx - 24, y0 + 54, 1.5, cc[0], cc[1], mask)
        _cloud(c, x1 - 40, y0 + 100, 1.0, cc[0], cc[1], mask)
        _rain(c, x0, y0, x1, 9, (176, 206, 244, 210), mask)
    elif state == "dying":
        _cloud(c, mx - 30, y0 + 52, 1.6, (104, 108, 142), (54, 56, 84), mask)
        _cloud(c, x1 - 34, y0 + 96, 1.2, (92, 96, 130), (54, 56, 84), mask)
        _rain(c, x0, y0, x1, 13, (176, 206, 252, 220), mask)
        bolt = [(mx + 6, y0 + 66), (mx - 12, y0 + 112), (mx + 2, y0 + 112), (mx - 14, y0 + 160), (mx + 26, y0 + 98), (mx + 10, y0 + 98), (mx + 22, y0 + 66)]
        _glow(c, bolt, (255, 244, 150, 150), 4)
        c.img.paste((255, 242, 130, 255), (0, 0), _poly_mask(c, bolt, mask))
    else:
        rnd = random.Random(3)
        for _ in range(16):
            sx, sy = rnd.uniform(x0 + 12, x1 - 12), rnd.uniform(y0 + 12, y1 - 60)
            _glow_ell(c, sx, sy, 3.6, 3.6, (255, 246, 200, 120), 1.2)
            c.pen((255, 248, 210)).ell(sx, sy, rnd.choice((1.0, 1.4, 1.8)))
        _glow_ell(c, mx + 36, my, 50, 50, (210, 220, 255, 70), 12)
        c.pen((250, 244, 206)).ell(mx + 36, my, 24)
        c.pen(SKY["dead"][0]).ell(mx + 46, my - 6, 20)
    # холмы и деревце в окне
    hl, hd = HILLS[state]
    gx0, gy0, gx1, gy1 = int(x0 * K), int(y0 * K), int(x1 * K), int(y1 * K)
    hills = Image.new("RGBA", (gx1 - gx0, gy1 - gy0), (0, 0, 0, 0))
    hd_ = ImageDraw.Draw(hills)
    base_y = y1 - 52
    far = spline([(x0 - 10, base_y + 8), (x0 + 50, base_y - 14), (x0 + 120, base_y + 2), (x1 + 10, base_y - 20), (x1 + 10, y1 + 4), (x0 - 10, y1 + 4)], closed=True, n=10)
    near = spline([(x0 - 10, base_y + 26), (x0 + 70, base_y + 8), (x1 - 30, base_y + 30), (x1 + 10, base_y + 14), (x1 + 10, y1 + 4), (x0 - 10, y1 + 4)], closed=True, n=10)
    hd_.polygon([((x - x0) * K, (y - y0) * K) for x, y in far], fill=mix(hl, bot, 0.45) + (255,))
    hd_.polygon([((x - x0) * K, (y - y0) * K) for x, y in near], fill=hd + (255,))
    for tx, ty, tr in ((x0 + 36, base_y + 20, 11), (x1 - 40, base_y + 22, 9)):
        hd_.rectangle(((tx - 1.6 - x0) * K, (ty - y0) * K, (tx + 1.6 - x0) * K, (ty + 14 - y0) * K), fill=(98, 66, 50, 255))
        hd_.ellipse(((tx - tr - x0) * K, (ty - tr * 1.3 - y0) * K, (tx + tr - x0) * K, (ty + tr * 0.5 - y0) * K), fill=mix(hd, (40, 120, 60), 0.4) + (255,))
    hills = hills.filter(ImageFilter.GaussianBlur(0.5 * K))
    hills.putalpha(ImageChops.multiply(hills.getchannel("A"), mask.crop((gx0, gy0, gx1, gy1))))
    c.img.alpha_composite(hills, (gx0, gy0))


def _poly_mask(c, pts, mask):
    m = Image.new("L", c.img.size, 0)
    ImageDraw.Draw(m).polygon([(x * c.k, y * c.k) for x, y in pts], fill=255)
    return ImageChops.multiply(m, mask)


def _rain(c, x0, y0, x1, n, col, mask):
    K = c.k
    gx0, gy0 = int(x0 * K), int(y0 * K)
    gx1, gy1 = int(x1 * K), int((y0 + 210) * K)
    lay = Image.new("RGBA", (gx1 - gx0, gy1 - gy0), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i in range(n * 2):
        x = x0 + 8 + (i * 47) % int(x1 - x0 - 10)
        y = y0 + 80 + (i * 37) % 100
        d.line([((x - x0) * K, (y - y0) * K), ((x - 5 - x0) * K, (y + 15 - y0) * K)], fill=col, width=max(1, int(1.6 * K)))
    lay.putalpha(ImageChops.multiply(lay.getchannel("A"), mask.crop((gx0, gy0, gx1, gy1))))
    c.img.alpha_composite(lay, (gx0, gy0))


def _window(c, pal, state):
    x0, y0, x1, y1 = 78, 76, 262, 286
    wood = (186, 132, 88)
    c.shadow((x0 + x1) / 2 + 8, (y0 + y1) / 2 + 12, 130, 150, 55)
    c.part(lambda q: q.rrect(x0 - 14, y0 - 14, x1 + 14, y1 + 14, 16), wood, ow=1.8, shade=3, hl=1.4, tex=0.6)
    glass = c.part(lambda q: q.rrect(x0, y0, x1, y1, 8), SKY[state][1], ow=1.5, shade=0, hl=0, tex=0)
    _sky(c, glass, (x0, y0, x1, y1), state)
    # внутренний свет и тень от рамы на стекле
    _glow(c, [(x0, y0), (x1, y0), (x1, y0 + 14), (x0, y0 + 14)], (40, 30, 70, 50), 3)
    mx = (x0 + x1) / 2
    c.part(lambda q: q.rrect(mx - 5, y0, mx + 5, y1, 2), wood, ow=1.3, shade=1.8, hl=1.0, tex=0.5)
    c.part(lambda q: q.rrect(x0, y0 + 96, x1, y0 + 106, 2), wood, ow=1.3, shade=1.8, hl=1.0, tex=0.5)
    # блик на стекле
    _glow(c, [(x0 + 12, y0 + 6), (x0 + 36, y0 + 6), (x0 + 10, y0 + 80), (x0 + 6, y0 + 80)], (255, 255, 255, 62), 2)
    _glow(c, [(x0 + 42, y0 + 6), (x0 + 50, y0 + 6), (x0 + 24, y0 + 70)], (255, 255, 255, 38), 1.5)
    # подоконник
    c.part(lambda q: q.rrect(x0 - 28, y1 + 10, x1 + 28, y1 + 30, 6), mix(wood, WHITE, 0.22), ow=1.6, shade=2.6, hl=1.2, tex=0.6)
    # растение на подоконнике
    _plant(c, x1 - 8, y1 - 18, 0.52, fan=(-50, -18, 14, 46), ln=62, col=(96, 190, 100), pot=(226, 110, 86))
    # шторы со складками
    acc = pal["acc"]
    c.part(lambda q: q.rrect(x0 - 70, 50, x1 + 70, 62, 5), wood, ow=1.4, shade=1.8, hl=0.9, tex=0.5)
    for x in (x0 - 78, x1 + 78):
        c.part(lambda q, x=x: q.ell(x, 56, 8.5), (240, 200, 110), ow=1.3, shade=2.4, hl=1.2, tex=0)
    for side in (-1, 1):
        base = x0 - 14 if side < 0 else x1 + 14
        pts = [(base - side * 52, 62), (base + side * 26, 62), (base + side * 16, 150), (base + side * 30, 222), (base + side * 10, 312), (base - side * 52, 312)]
        cur = c.part(lambda q, pts=pts: q.poly(pts), acc, ow=1.6, shade=2.4, hl=0.8, tex=0.5)
        for i in range(6):                                           # складки: мягкие светлые и тёмные полосы
            xx = base - side * (44 - i * 15)
            wob = [(xx, 64), (xx + side * 5, 150), (xx - side * 3, 230), (xx + side * 4, 312)]
            c.soft(cur, lambda q, wob=wob: q.line(spline(wob, closed=False, n=8), 7.0, caps=False), dark(acc, 0.30), blur=2.2, alpha=0.62)
            c.soft(cur, lambda q, wob=wob, side=side: q.line([(x_ + side * 6, y_) for x_, y_ in spline(wob, closed=False, n=8)], 5.0, caps=False), light(acc, 0.38), blur=1.8, alpha=0.5)
        # подхват с кисточкой
        c.part(lambda q, base=base, side=side: q.rrect(base - side * 52, 190, base + side * 22, 202, 5), mix(acc, WHITE, 0.4), ow=1.1, shade=1.6, hl=0.8, tex=0.2)
        tx = base - side * 14
        c.part(lambda q, tx=tx: q.poly([(tx - 3, 202), (tx + 3, 202), (tx + 5, 222), (tx - 5, 222)]), mix(acc, WHITE, 0.4), ow=0.9, shade=1.0, hl=0.4, tex=0)


# ───────────── мебель и декор ─────────────

def _lamp(c, pal, on):
    acc = pal["acc"]
    c.pen(OUT).line([(410, 0), (410, 44)], 2.0, caps=False)
    if on:
        _glow(c, [(386, 92), (434, 92), (680, 470), (140, 470)], (255, 238, 170, 38), 14)
        _glow_ell(c, 410, 104, 70, 54, (255, 232, 150, 90), 14)
    c.part(lambda q: q.poly(arc_pts(410, 82, 36, 38, 180, 360, 18)), acc, ow=1.6, shade=3.4, hl=1.3, tex=0.5)
    c.part(lambda q: q.rrect(372, 78, 448, 90, 5), dark(acc, 0.18), ow=1.4, shade=1.4, hl=0.8, tex=0.3)
    c.part(lambda q: q.ell(410, 98, 12, 10), (255, 238, 150) if on else (150, 150, 160), ow=1.2, shade=0, hl=0, tex=0)
    if on:
        c.glint(406, 95, 4, 3)


def _bunting(c, pal):
    cols = [pal["acc"], (255, 255, 255), pal["rug"], (255, 226, 120)]
    pts = [(0, 34), (205, 78), (410, 94), (615, 78), (820, 34)]
    curve = spline(pts, closed=False, n=20)
    c.pen(OUT).line(curve, 1.8, caps=False)
    for i in range(1, 19):
        j = int(len(curve) * i / 19.5)
        x, y = curve[j]
        col = cols[i % 4]
        c.part(lambda q, x=x, y=y: q.poly([(x - 17, y), (x + 17, y + 2), (x, y + 38)]), col, ow=1.2, shade=2.4, hl=0.8, tex=0.5)
        c.pen(mix(col, WHITE, 0.45)).line([(x - 11, y + 4), (x, y + 24)], 0.7)


def _book(c, x, y1, w, h, col, tilt=0.0, band=True):
    pts = [(x, y1), (x + w, y1), (x + w + tilt, y1 - h), (x + tilt, y1 - h)]
    b = c.part(lambda q: q.poly(pts), col, ow=1.0, shade=1.8, hl=0.8, tex=0.4)
    if band:
        c.clip(b, lambda q: q.poly([(x - 2, y1 - h * 0.30), (x + w + tilt + 2, y1 - h * 0.30 - tilt * 0.3), (x + w + tilt + 2, y1 - h * 0.30 - 3 - tilt * 0.3), (x - 2, y1 - h * 0.30 - 3)]), mix(col, WHITE, 0.55))
        c.clip(b, lambda q: q.poly([(x - 2, y1 - h * 0.78), (x + w + tilt + 2, y1 - h * 0.78), (x + w + tilt + 2, y1 - h * 0.78 - 2), (x - 2, y1 - h * 0.78 - 2)]), dark(col, 0.3))


def _bookshelf(c, pal):
    wood = (176, 124, 82)
    c.shadow(676, 436, 118, 10, 80)
    c.part(lambda q: q.rrect(560, 110, 790, 432, 8), wood, ow=1.8, shade=3, hl=1.2, tex=0.7)
    inner = dark(wood, 0.42)
    cells = ((122, 200), (212, 292), (304, 420))
    for y0, y1 in cells:
        cell = c.part(lambda q, y0=y0, y1=y1: q.rrect(572, y0, 778, y1, 3), inner, ow=1.0, shade=2.4, hl=0, tex=0.5)
        c.soft(cell, lambda q, y0=y0: q.rrect(560, y0 - 8, 790, y0 + 8, 0), (20, 10, 20), blur=4, alpha=0.5)    # тень от верхней полки
    cols = [(232, 80, 90), (90, 150, 230), (250, 200, 70), (100, 200, 140), (180, 120, 220), (255, 140, 90), (70, 170, 190), (200, 90, 140)]
    rnd = random.Random(21)
    for row, (y1, hh) in enumerate(((200, 62), (292, 66))):
        x = 584
        for i in range(9):
            w = rnd.randint(12, 22)
            h = hh - rnd.randint(0, 22)
            tilt = 0
            if i == 8 and row == 0:                                        # завалилась на бок
                tilt = 12
            if x + w > 770:
                break
            _book(c, x, y1, w, h, cols[(i * 3 + row * 2) % 8], tilt)
            x += w + 2
        if row == 1:                                                       # книги горкой
            c.part(lambda q: q.rrect(700, 292 - 8, 768, 292, 2), (92, 150, 220), ow=1.0, shade=1.4, hl=0.6, tex=0.4)
            c.part(lambda q: q.rrect(704, 292 - 15, 764, 292 - 8, 2), (240, 190, 70), ow=1.0, shade=1.4, hl=0.6, tex=0.4)
    # нижняя полка: растение, кубок
    _plant(c, 624, 376, 0.6, fan=(-56, -22, 12, 48), ln=56, col=(92, 188, 100), pot=(232, 120, 96))
    c.part(lambda q: q.poly([(700, 420), (742, 420), (736, 402), (706, 402)]), (222, 178, 70), ow=1.1, shade=1.6, hl=0.7, tex=0.2)
    c.part(lambda q: q.poly([(704, 402), (738, 402), (734, 372), (708, 372)]), (250, 214, 96), ow=1.1, shade=2.0, hl=1.0, tex=0.2)
    c.part(lambda q: q.ell(721, 372, 17, 4), (255, 226, 120), ow=1.0, shade=0, hl=0, tex=0)
    for s in (-1, 1):
        c.pen(OUT).line(spline([(721 + s * 16, 376), (721 + s * 24, 384), (721 + s * 14, 392)], closed=False, n=6), 1.4)
    star4(c, 721, 388, 6, (255, 255, 255), ow=0.5)


def _frame(c, x, y, w, h, kind, pal):
    wood = (176, 124, 82)
    c.shadow(x + w / 2 + 3, y + h + 5, w / 2 + 4, 4, 55)
    c.part(lambda q: q.rrect(x, y, x + w, y + h, 6), wood, ow=1.6, shade=2.6, hl=1.0, tex=0.6)
    inner = c.part(lambda q: q.rrect(x + 10, y + 10, x + w - 10, y + h - 10, 3), (255, 246, 226), ow=1.0, shade=1.4, hl=0, tex=0.3)
    if kind == "sun":
        c.soft(inner, lambda q: q.rrect(x, y, x + w, y + h * 0.62, 0), (170, 214, 250), blur=3, alpha=0.9)
        c.soft(inner, lambda q: q.ell(x + w / 2, y + h * 0.58, w * 0.22), (255, 204, 84), blur=1.0, alpha=1.0)
        c.clip(inner, lambda q: q.poly(spline([(x, y + h * 0.78), (x + w * 0.3, y + h * 0.62), (x + w * 0.62, y + h * 0.76), (x + w, y + h * 0.64), (x + w, y + h), (x, y + h)], closed=True, n=6)), (122, 200, 140))
    else:
        c.soft(inner, lambda q: q.rrect(x, y, x + w, y + h, 0), mix(pal["acc"], WHITE, 0.55), blur=2, alpha=0.8)
        c.clip(inner, lambda q: (q.ell(x + w / 2, y + h * 0.42, w * 0.17), q.ell(x + w / 2, y + h * 0.98, w * 0.34)), pal["acc"])
        c.clip(inner, lambda q: q.ell(x + w / 2 - w * 0.07, y + h * 0.4, w * 0.04), WHITE)


def _poster(c, pal, x, y):
    c.shadow(x + 62, y + 164, 62, 4, 55)
    c.part(lambda q: q.rrect(x, y, x + 120, y + 160, 4), (40, 36, 70), ow=1.6, shade=2.4, hl=0.8, tex=0.4)
    c.part(lambda q: q.poly([(x + 70, y + 20), (x + 38, y + 86), (x + 62, y + 86), (x + 46, y + 142), (x + 92, y + 66), (x + 66, y + 66), (x + 84, y + 20)]), (255, 226, 80), ow=1.2, shade=2.0, hl=0.8, tex=0)
    for i, col in enumerate((pal["acc"], (110, 220, 220))):
        c.pen(col).ell(x + 20 + i * 80, y + 20 + i * 8, 4.5)
    c.pen(pal["acc"]).rrect(x + 14, y + 146, x + 106, y + 152, 2)
    c.pen((255, 255, 255)).rrect(x + 3, y + 3, x + 6, y + 40, 1)
    for tx in (x + 4, x + 116):                                           # кусочки скотча
        c.part(lambda q, tx=tx: q.poly([(tx - 6, y - 2), (tx + 8, y + 4), (tx + 4, y + 12), (tx - 10, y + 6)]), (255, 240, 180), ow=0.5, shade=0, hl=0, tex=0)


def _clock(c, x, y):
    c.shadow(x + 3, y + 44, 38, 5, 55)
    c.part(lambda q: q.ell(x, y, 40), (240, 200, 110), ow=1.8, shade=3.4, hl=1.4, tex=0.5)
    c.part(lambda q: q.ell(x, y, 31), (255, 250, 236), ow=1.2, shade=1.8, hl=0, tex=0.2)
    for a in range(0, 360, 30):
        r = math.radians(a)
        c.pen(OUT).line([(x + 25 * math.cos(r), y + 25 * math.sin(r)), (x + 29 * math.cos(r), y + 29 * math.sin(r))], 1.6)
    c.pen(OUT).line([(x, y), (x - 8, y - 16)], 2.4)
    c.pen(OUT).line([(x, y), (x + 14, y + 4)], 1.9)
    c.pen((232, 60, 70)).ell(x, y, 3)
    c.glint(x - 14, y - 16, 5, 3)


def _armchair(c, pal):
    acc = pal["acc"]
    x, y = 612, 322
    c.shadow(x + 90, y + 142, 108, 10, 85)
    c.part(lambda q: q.rrect(x, y, x + 178, y + 120, 34), acc, ow=1.8, shade=4.4, hl=1.6, tex=0.9)
    for s in (0, 1):
        ax = x - 14 + s * 164
        c.part(lambda q, ax=ax: q.rrect(ax, y + 60, ax + 42, y + 138, 17), dark(acc, 0.08), ow=1.6, shade=3.6, hl=1.2, tex=0.9)
    cush = c.part(lambda q: q.rrect(x + 18, y + 78, x + 160, y + 128, 15), light(acc, 0.10), ow=1.6, shade=3.6, hl=1.2, tex=0.9)
    for lx in (x + 8, x + 140):
        c.part(lambda q, lx=lx: q.poly([(lx, y + 126), (lx + 22, y + 126), (lx + 18, y + 142), (lx + 4, y + 142)]), (150, 100, 66), ow=1.2, shade=1.6, hl=0.6, tex=0.5)
    # пледик
    plaid = c.part(lambda q: q.poly([(x + 22, y + 82), (x + 156, y + 72), (x + 162, y + 102), (x + 20, y + 112)]), (255, 236, 200), ow=1.2, shade=2.6, hl=0.8, tex=0.8)
    c.clip(plaid, lambda q: [q.rrect(x + 26 + i * 26, y + 70, x + 33 + i * 26, y + 114, 1) for i in range(5)], mix(acc, WHITE, 0.3))
    c.clip(plaid, lambda q: [q.rrect(x + 16, y + 86 + i * 12, x + 166, y + 90 + i * 12, 1) for i in range(2)], mix(acc, WHITE, 0.3))
    for bx, by in ((x + 50, y + 22), (x + 90, y + 18), (x + 128, y + 24)):         # пуговицы капитоне
        c.pen(dark(acc, 0.28)).ell(bx, by, 2.8)
        c.pen(light(acc, 0.35)).ell(bx - 0.8, by - 0.8, 1)


def _beanbag(c, pal):
    acc = pal["acc"]
    pts = [(640, 468), (650, 420), (690, 386), (740, 392), (780, 430), (790, 468), (730, 482)]
    c.shadow(716, 480, 84, 9, 85)
    bag = c.part(lambda q: q.blob(pts), acc, ow=1.8, shade=5.4, hl=1.6, tex=0.9)
    c.soft(bag, lambda q: q.ell(704, 412, 44, 16), light(acc, 0.35), blur=3.4, alpha=0.8)
    for pts_ in ([(690, 400), (684, 440), (690, 474)], [(740, 400), (748, 436), (742, 476)]):
        c.soft(bag, lambda q, pts_=pts_: q.line(spline(pts_, closed=False, n=6), 4.0, caps=False), dark(acc, 0.35), blur=2.0, alpha=0.7)
    c.pen(dark(acc, 0.32)).line(spline([(666, 422), (718, 440), (770, 424)], closed=False, n=8), 1.2)


def _blocks(c, x, y):
    def cube(cx, cy, s, col, ch):
        c.shadow(cx + s / 2, cy + s + 4, s * 0.62, 5, 75)
        c.part(lambda q: q.rrect(cx, cy, cx + s, cy + s, 5), col, ow=1.4, shade=2.8, hl=1.0, tex=0.4)
        c.part(lambda q: q.poly([(cx, cy), (cx + s, cy), (cx + s + 10, cy - 10), (cx + 10, cy - 10)]), light(col, 0.32), ow=1.2, shade=0, hl=0.8, tex=0.3)
        c.part(lambda q: q.poly([(cx + s, cy), (cx + s + 10, cy - 10), (cx + s + 10, cy + s - 10), (cx + s, cy + s)]), dark(col, 0.18), ow=1.2, shade=0, hl=0, tex=0.3)
        d = ImageDraw.Draw(c.img)
        d.text(((cx + s / 2) * c.k, (cy + s / 2) * c.k), ch, font=font(int(s * 0.62 * c.k)), fill=WHITE, anchor="mm",
               stroke_width=int(1.2 * c.k), stroke_fill=edge(col, 0.7))
    cube(x, y + 52, 52, (232, 80, 90), "А")
    cube(x + 58, y + 52, 52, (90, 150, 230), "Б")
    cube(x + 29, y, 52, (250, 200, 70), "В")


def _teddy(c, x, y, s=1.0):
    fur = (206, 150, 100)
    c.shadow(x, y + 42 * s, 38 * s, 6 * s, 80)
    for dx in (-1, 1):
        c.part(lambda q, dx=dx: q.ell(x + dx * 18 * s, y + 38 * s, 12 * s, 9 * s), fur, ow=1.3, shade=2.2, hl=0.8, tex=0.9)
        c.part(lambda q, dx=dx: q.ell(x + dx * 30 * s, y + 6 * s, 9 * s, 12 * s), fur, ow=1.3, shade=2.0, hl=0.8, tex=0.9)
    body = c.part(lambda q: q.ell(x, y + 14 * s, 26 * s, 28 * s), fur, ow=1.5, shade=3.4, hl=1.2, tex=1.0)
    c.soft(body, lambda q: q.ell(x, y + 22 * s, 14 * s, 15 * s), light(fur, 0.38), blur=2, alpha=0.85)
    for dx in (-1, 1):
        c.part(lambda q, dx=dx: q.ell(x + dx * 16 * s, y - 24 * s, 9 * s), fur, ow=1.3, shade=1.8, hl=0.6, tex=0.9)
        c.pen(light(fur, 0.4)).ell(x + dx * 16 * s, y - 24 * s, 4.6 * s)
    head = c.part(lambda q: q.ell(x, y - 14 * s, 22 * s, 19 * s), fur, ow=1.5, shade=3.0, hl=1.2, tex=1.0)
    c.part(lambda q: q.ell(x, y - 6 * s, 10 * s, 7.5 * s), light(fur, 0.45), ow=1.0, shade=1.0, hl=0.6, tex=0.5)
    c.pen(OUT).ell(x, y - 9 * s, 3.2 * s, 2.4 * s)
    for dx in (-1, 1):
        c.pen(OUT).ell(x + dx * 8 * s, y - 18 * s, 2.2 * s)
        c.pen(WHITE).ell(x + dx * 8 * s - 0.6, y - 18.8 * s, 0.8 * s)
    c.part(lambda q: q.poly([(x - 3 * s, y + 3 * s), (x, y + 8 * s), (x + 3 * s, y + 3 * s), (x + 8 * s, y + 6 * s), (x, y + 14 * s), (x - 8 * s, y + 6 * s)]), (232, 70, 90), ow=0.9, shade=1.0, hl=0.4, tex=0)


def _yarn_basket(c, x, y):
    c.shadow(x, y + 36, 54, 8, 80)
    rnd = random.Random(2)
    for dx, dy, r, col in ((-14, -8, 17, (232, 80, 110)), (14, -10, 15, (96, 170, 230)), (0, -22, 14, (250, 200, 70))):
        ball = c.part(lambda q, dx=dx, dy=dy, r=r: q.ell(x + dx, y + dy, r), col, ow=1.3, shade=3.2, hl=1.2, tex=0.8)
        for k in range(3):
            c.soft(ball, lambda q, dx=dx, dy=dy, r=r, k=k: q.line(arc_pts(x + dx, y + dy, r * 0.9, r * 0.5, 200 + k * 40, 330 + k * 40, 10), 1.6), dark(col, 0.25), blur=0.3, alpha=0.8)
    c.pen(OUT).line(spline([(x + 6, y - 6), (x + 36, y + 14), (x + 54, y + 24)], closed=False, n=8), 1.2)
    bk = c.part(lambda q: q.poly([(x - 44, y + 2), (x + 44, y + 2), (x + 38, y + 36), (x - 38, y + 36)]), (206, 150, 92), ow=1.5, shade=3, hl=1.0, tex=0.9)
    c.clip(bk, lambda q: [q.line([(x - 44 + i * 11, y), (x - 44 + i * 11 - 4, y + 40)], 1.0) for i in range(9)], dark((206, 150, 92), 0.26))
    c.clip(bk, lambda q: [q.line([(x - 44, y + 12 + i * 10), (x + 44, y + 12 + i * 10)], 1.0) for i in range(3)], dark((206, 150, 92), 0.22))
    c.part(lambda q: q.rrect(x - 46, y - 2, x + 46, y + 7, 4), light((206, 150, 92), 0.1), ow=1.3, shade=1.6, hl=0.8, tex=0.5)


def _mobile(c, pal):
    c.pen(OUT).line([(560, 0), (560, 40)], 1.8, caps=False)
    c.part(lambda q: q.rrect(500, 38, 620, 46, 3), (200, 150, 100), ow=1.4, shade=1.6, hl=0.8, tex=0.5)
    for x, y, col, kind in ((510, 100, (255, 220, 90), "star"), (560, 132, (140, 200, 255), "moon"), (610, 96, (255, 160, 190), "heart")):
        c.pen(OUT).line([(x, 46), (x, y - 14)], 1.4, caps=False)
        if kind == "star":
            star4(c, x, y, 16, col, ow=1.1)
        elif kind == "heart":
            heart(c, x, y, 13, col, ow=1.1)
        else:
            c.part(lambda q, x=x, y=y: (q.ell(x, y, 15), q.ell(x + 8, y - 5, 12, fill=0)), col, ow=1.2, shade=2.0, hl=0.8, tex=0)


def _bowl(c, x, y):
    c.shadow(x, y + 26, 50, 9, 80)
    c.part(lambda q: q.ell(x, y, 44, 14), (236, 90, 110), ow=1.6, shade=0, hl=0.5, tex=0.3)
    c.part(lambda q: q.poly([(x - 44, y), (x + 44, y), (x + 36, y + 28), (x - 36, y + 28)]), (236, 90, 110), ow=1.6, shade=3.4, hl=1.2, tex=0.4)
    inner = c.part(lambda q: q.ell(x, y, 38, 10), (120, 70, 60), ow=1.0, shade=1.8, hl=0, tex=0.5)
    for dx, dy in ((-24, 0), (-12, -3), (2, 1), (16, -2), (-4, 4), (26, 3), (8, -4)):
        c.part(lambda q, dx=dx, dy=dy: q.ell(x + dx, y + dy - 3, 5.2, 4), (232, 170, 90), ow=0.8, shade=1.0, hl=0.5, tex=0)
    heart(c, x, y + 16, 7, (255, 220, 230), ow=0.8)


def _ball(c, x, y):
    c.shadow(x + 4, y + 25, 30, 7, 80)
    b = c.part(lambda q: q.ell(x, y, 26), (90, 160, 240), ow=1.6, shade=4.6, hl=1.6, tex=0.2)
    c.clip(b, lambda q: q.rrect(x - 30, y - 6, x + 30, y + 6, 0), (255, 255, 255))
    c.clip(b, lambda q: q.line([(x - 12, y - 28), (x + 2, y + 28)], 7), (255, 214, 90))
    c.soft(b, lambda q: q.ell(x + 8, y + 12, 22, 16), (30, 40, 120), blur=4, alpha=0.30)
    c.glint(x - 10, y - 12, 4.4, 6)


def _plant_floor(c, x, y):
    _plant(c, x, y, 1.0, fan=(-68, -40, -14, 12, 38, 64), ln=104, col=(82, 186, 100), pot=(226, 110, 86))


def _candle(c, x, y):
    _glow_ell(c, x, y - 40, 96, 110, (255, 196, 96, 90), 22)
    c.part(lambda q: q.rrect(x - 12, y - 40, x + 12, y + 20, 4), (250, 246, 232), ow=1.4, shade=2.8, hl=1.0, tex=0.2)
    c.part(lambda q: q.ell(x, y + 22, 26, 7), (200, 180, 120), ow=1.3, shade=0, hl=0, tex=0)
    c.part(lambda q: q.poly([(x, y - 74), (x + 9, y - 52), (x, y - 42), (x - 9, y - 52)]), (255, 190, 70), ow=1.0, shade=0, hl=0, tex=0)
    c.part(lambda q: q.poly([(x, y - 62), (x + 4, y - 52), (x, y - 46), (x - 4, y - 52)]), (255, 244, 170), ow=0, shade=0, hl=0, tex=0)


# ───────────── свет и настроение ─────────────

def _grade(img, state):
    mul, vig = LIGHT[state]
    rgb = img.convert("RGB")
    if mul != (255, 255, 255):
        rgb = ImageChops.multiply(rgb, Image.new("RGB", rgb.size, mul))
    grad = Image.radial_gradient("L").resize(rgb.size, Image.BICUBIC)
    mask = grad.point(lambda v: int(max(0, v - 90) * 255 / 165 * vig))
    return Image.composite(Image.new("RGB", rgb.size, (24, 14, 46)), rgb, mask)


BEAM = {"healthy": ((255, 242, 190), 1.0), "sad": ((236, 240, 255), 0.55), "weak": ((224, 232, 250), 0.32),
        "sick": ((220, 240, 214), 0.3), "dying": ((170, 190, 250), 0.22), "dead": ((170, 190, 255), 0.30)}


def _sunbeam(img, state):
    """Луч из окна, световое пятно на полу с тенью от переплёта и пыль в луче."""
    col, power = BEAM[state]
    K = 2
    lay = Image.new("RGBA", (RW * K, RH * K), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    def P(pts):
        return [(x * K, y * K) for x, y in pts]
    a_air, a_patch = int(30 * power), int(72 * power)
    d.polygon(P([(80, 80), (260, 80), (470, 452), (214, 452)]), fill=col + (a_air,))
    # пятно на полу: четыре створки, между ними тень от переплёта
    A, B, C_, D = (210, 456), (350, 456), (540, 640), (330, 640)
    def lerp(p, q, t):
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
    for (u0, u1) in ((0.0, 0.46), (0.54, 1.0)):
        for (v0, v1) in ((0.0, 0.42), (0.50, 1.0)):
            def at(u, v):
                top, bot = lerp(A, B, u), lerp(D, C_, u)
                return lerp(top, bot, v)
            d.polygon(P([at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)]), fill=col + (a_patch,))
    lay = lay.filter(ImageFilter.GaussianBlur(3.2 * K))
    # пыль в луче
    rnd = random.Random(8)
    dd = ImageDraw.Draw(lay)
    if power > 0.5:
        for _ in range(26):
            t = rnd.random()
            x = 120 + (rnd.random() * 150) * (1 - t) + (230 + rnd.random() * 220) * t
            y = 90 + t * 350
            r = rnd.choice((1.0, 1.3, 1.8))
            dd.ellipse(((x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K), fill=(255, 250, 225, rnd.randint(110, 210)))
    lay = lay.resize((RW, RH), Image.LANCZOS)
    out = img.convert("RGBA")
    out.alpha_composite(lay)
    return out


def _film(img, amount=2):
    """Тонкое зерно поверх комнаты: убирает «пластиковую» гладкость градиентов."""
    noise = Image.effect_noise(img.size, 38)
    lo = noise.point(lambda v: max(0, 118 - v) * amount // 8)
    hi = noise.point(lambda v: max(0, v - 138) * amount // 8)
    rgb = img.convert("RGB")
    rgb.paste((255, 255, 255), (0, 0), hi)
    rgb.paste((20, 10, 30), (0, 0), lo)
    return rgb


# ───────────── сборка комнаты ─────────────

def draw_room(look, base, stage, state):
    key = (look, stage, state)
    if key in _cache:
        return _cache[key].copy()
    pal = palette_for(look, base)
    c = Canvas(RW, RH, 2, grain=0.0)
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
    if stage == "adult":
        _plant_floor(c, 92, 468)
    if stage == "elder":
        _armchair(c, pal)
        _yarn_basket(c, 96, 484)
    if stage == "teen":
        _beanbag(c, pal)
    _lamp(c, pal, state != "dead")
    if stage in ("egg", "baby"):
        _blocks(c, 78, 478)
        _teddy(c, 236, 528, 0.9) if stage == "baby" else None
    _bowl(c, 702 if stage not in ("elder", "teen") else 128, 548 if stage not in ("elder", "teen") else 552)
    _ball(c, 130 if stage in ("egg", "baby", "adult") else 710, 590)
    room = c.result(RW, RH)
    room = _sunbeam(room, state)
    out = _film(_grade(room, state)).convert("RGBA")
    if state == "dead":
        cd = Canvas(RW, RH, 2)
        _candle(cd, 706, 566)
        out.alpha_composite(cd.result(RW, RH))
    if len(_cache) > 40:
        _cache.pop(next(iter(_cache)))
    _cache[key] = out
    return out.copy()
