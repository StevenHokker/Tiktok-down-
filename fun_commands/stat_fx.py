"""Эффекты карточек статистики: NumPy (глитч, развёртка, зерно), CairoSVG (векторные лучи, дуги, кольца), Pillow (холст).

Те же библиотеки, что в /погоде (fun_commands/weather_art): numpy считает массивы целиком, cairosvg рисует
тонкий вектор, Pillow склеивает. Если cairosvg не поставлен, вектор рисуется Pillow по тому же списку
фигур (чуть менее гладко), так что карточка никогда не падает из-за отсутствия libcairo.

Модуль ничего не знает про данные: ему отдают координаты и цвета.
"""
import io
import math
import random

import numpy as np

# Палитра только красно-чёрная с белым. Старые имена ICE/BLUE/VIOLET/AMBER/MINT оставлены
# (на них ссылаются тесты и другие места), но теперь это оттенки красного и белый.
BG = (2, 1, 2)
ICE = (236, 232, 232)          # белый
BLUE = (112, 14, 20)           # тёмно-красный
VIOLET = (178, 22, 30)         # красный средний
AMBER = (255, 112, 98)         # горячий красный
MINT = (255, 255, 255)
CRIMSON = (255, 34, 40)
PALE = (255, 232, 226)

# тепловая шкала: тёмно-красный → красный → горячий красный → белый (самое жаркое)
_THERMAL = [(0.0, (96, 12, 18)), (0.30, (168, 20, 28)), (0.58, (255, 34, 40)),
            (0.82, (255, 120, 108)), (1.0, (255, 246, 240))]


def thermal(t):
    t = min(1.0, max(0.0, float(t)))
    for (a, ca), (b, cb) in zip(_THERMAL, _THERMAL[1:]):
        if t <= b:
            k = (t - a) / (b - a)
            return tuple(int(x + (y - x) * k) for x, y in zip(ca, cb))
    return _THERMAL[-1][1]


def scale(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


# ───────────────────────── фон ─────────────────────────
# Кибер-готика: чёрный собор, нарисованный тонкой красной линией. Стрельчатые арки с двумя ланцетами и
# окулусом, витражные панели, роза-розетка в углу, карниз-линейка с засечками. Поверх камня идёт «схемотехника»:
# дорожки с изломами в 45°, узлы и редкие шестнадцатеричные метки. Всё очень тёмное и рисуется Pillow (без
# cairosvg). В Sheet.finish() фон ещё и приглушается под текстом и графиками, так что читать он не мешает.

BAY = 360                 # ширина одного пролёта: три пролёта на карточку
STOREY = 800              # высота яруса


def _font_mono(size):
    from pathlib import Path
    from PIL import ImageFont
    p = Path(__file__).resolve().parent / "fonts" / "AnonymousPro-Regular.ttf"
    try:
        return ImageFont.truetype(str(p), size)
    except Exception:
        return ImageFont.load_default()


def _arch(d, x0, x1, ya, fill, width, k):
    """Стрельчатая арка (равносторонняя): две дуги радиуса = пролёту. Пятá на высоте ya."""
    w = x1 - x0
    d.arc(((x1 - w) * k, (ya - w) * k, (x1 + w) * k, (ya + w) * k), 180, 240, fill=fill, width=width)
    d.arc(((x0 - w) * k, (ya - w) * k, (x0 + w) * k, (ya + w) * k), 300, 360, fill=fill, width=width)


def _arch_mask(x0, x1, ya, yb):
    """Маска внутренности арки в её собственных координатах: пересечение двух кругов над линией пят плюс
    прямоугольник вниз до yb. Возвращает (маска, левый-верх на листе)."""
    from PIL import Image, ImageChops, ImageDraw
    w = int(x1 - x0)
    top = int(ya - w)
    size = (w + 1, max(2, int(yb - top) + 1))
    cy = int(ya - top)
    m1 = Image.new("L", size, 0)
    m2 = Image.new("L", size, 0)
    ImageDraw.Draw(m1).ellipse((w - w, cy - w, w + w, cy + w), fill=255)
    ImageDraw.Draw(m2).ellipse((0 - w, cy - w, 0 + w, cy + w), fill=255)
    m = ImageChops.multiply(m1, m2)
    d = ImageDraw.Draw(m)
    d.rectangle((0, cy + 1, size[0], size[1]), fill=0)
    d.rectangle((0, cy, w, size[1]), fill=255)
    return m, (int(x0), top)


def _rose(d, soft, cx, cy, R, k):
    """Роза-розетка: кольца, 12 спиц, кольцо лепестков из кругов и мелкие глазки по внешнему краю."""
    def circ(layer, x, y, r, width=2):
        layer.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), outline=255, width=width * k // 2 or 1)
    circ(d, cx, cy, R, 3)
    circ(d, cx, cy, R - 14, 2)
    circ(soft, cx, cy, R * 0.72, 2)
    circ(d, cx, cy, R * 0.36, 2)
    circ(soft, cx, cy, R * 0.12, 2)
    for i in range(12):
        a = math.radians(i * 30)
        soft.line(((cx + math.sin(a) * R * 0.12) * k, (cy - math.cos(a) * R * 0.12) * k,
                   (cx + math.sin(a) * (R - 14)) * k, (cy - math.cos(a) * (R - 14)) * k), fill=255, width=k)
        ax = math.radians(i * 30 + 15)
        circ(soft, cx + math.sin(a) * R * 0.54, cy - math.cos(a) * R * 0.54, R * 0.17, 2)
        circ(soft, cx + math.sin(ax) * R * 0.86, cy - math.cos(ax) * R * 0.86, R * 0.055, 2)
        circ(soft, cx + math.sin(a) * R * 0.86, cy - math.cos(a) * R * 0.86, R * 0.032, 2)


def background(w, h, seed=1):
    """Кибер-готический фон: RGB-картинка Pillow w×h. Самое яркое в нём заметно тусклее любого текста."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    w, h = int(w), int(h)
    rnd = random.Random(int(seed) * 7919 + 13)
    k = 2                                                           # рисуем вдвое крупнее и усредняем: линии гладкие
    main = Image.new("L", (w * k, h * k), 0)
    soft = Image.new("L", (w * k, h * k), 0)
    node = Image.new("L", (w * k, h * k), 0)
    pane = Image.new("L", (w, h), 0)
    glass = Image.new("L", (w, h), 0)                               # заливка ланцетов и лепестков: «витраж»
    dm, ds, dn = ImageDraw.Draw(main), ImageDraw.Draw(soft), ImageDraw.Draw(node)
    bays = max(3, int(math.ceil(w / BAY)))
    px = [i * BAY for i in range(bays + 1)]                         # оси колонн
    storeys = int(math.ceil(h / STOREY)) + 1
    labels = []

    for s_ in range(storeys):
        y0 = s_ * STOREY - 40
        ya = y0 + 340                                               # линия пят арок
        yb = y0 + STOREY - 70                                       # низ ярусной панели, над карнизом
        for i in range(bays):
            x0, x1 = px[i], px[i + 1]
            xm = (x0 + x1) / 2
            _arch(dm, x0, x1, ya, 255, 3, k)                        # внешняя арка и колонны
            _arch(ds, x0 + 16, x1 - 16, ya + 6, 255, 2, k)          # внутренний наличник
            dm.line((x0 * k, ya * k, x0 * k, yb * k), fill=255, width=3)
            dm.line((x1 * k, ya * k, x1 * k, yb * k), fill=255, width=3)
            ds.line(((x0 + 16) * k, (ya + 6) * k, (x0 + 16) * k, yb * k), fill=255, width=2)
            ds.line(((x1 - 16) * k, (ya + 6) * k, (x1 - 16) * k, yb * k), fill=255, width=2)
            m, at = _arch_mask(x0 + 16, x1 - 16, ya + 6, yb)         # витражная панель: еле заметная заливка
            pane.paste(150 if (i + s_) % 2 == 0 else 100, at, m)
            # два ланцета и окулус над ними
            lw_ = (BAY - 2 * 44 - 26) / 2
            for j in range(2):
                lx0 = x0 + 44 + j * (lw_ + 26)
                lx1 = lx0 + lw_
                lya = ya + 22
                _arch(ds, lx0, lx1, lya, 255, 2, k)
                ds.line((lx0 * k, lya * k, lx0 * k, yb * k - 40 * k), fill=255, width=2)
                ds.line((lx1 * k, lya * k, lx1 * k, yb * k - 40 * k), fill=255, width=2)
                ds.line((lx0 * k, (yb - 40) * k, lx1 * k, (yb - 40) * k), fill=255, width=2)
                _arch(dm, lx0 + 12, lx1 - 12, lya + 14, 255, 2, k)
                gm, gat = _arch_mask(lx0 + 2, lx1 - 2, lya + 4, yb - 42)
                glass.paste(255 if (i + j + s_) % 3 else 140, gat, gm)
            for r_, wd in ((40, 3), (26, 2), (9, 2)):
                (dm if r_ == 40 else ds).ellipse(((xm - r_) * k, (ya - 165 - r_) * k, (xm + r_) * k, (ya - 165 + r_) * k),
                                                  outline=255, width=wd)
            for t in range(6):                                      # спицы окулуса
                a = math.radians(t * 60 + 30)
                ds.line((xm * k, (ya - 165) * k, (xm + math.sin(a) * 40) * k, (ya - 165 - math.cos(a) * 40) * k),
                        fill=255, width=2)
            dn.ellipse(((xm - 4) * k, (ya - 165 - 4) * k, (xm + 4) * k, (ya - 165 + 4) * k), fill=255)
            dn.ellipse(((xm - 4) * k, (ya - 345 - 4) * k, (xm + 4) * k, (ya - 345 + 4) * k), fill=255)   # узел в замке арки
        # карниз-линейка: линия на всю ширину и засечки
        yr = y0 + STOREY - 38
        dm.line((0, yr * k, w * k, yr * k), fill=255, width=3)
        for tx in range(0, w, 12):
            tl = 14 if tx % 60 == 0 else 7
            ds.line((tx * k, yr * k + 6 * k, tx * k, (yr + 6 + tl) * k), fill=255, width=2 if tx % 60 == 0 else 1)
        if s_ % 2 == 0:
            labels.append((rnd.randint(1, bays) * BAY + 10, yr + 30, f"{rnd.randint(0, 0xFFFF):04X}"))

    # «схемотехника»: вертикальные дорожки вдоль колонн, излом в 45°, узел на конце
    for i, x in enumerate(px):
        y = rnd.randint(-120, 100)
        side = 1 if i % 2 == 0 else -1
        off = side * 12
        while y < h + 80:
            seg = rnd.randint(140, 420)
            ds.line(((x + off) * k, y * k, (x + off) * k, (y + seg) * k), fill=255, width=2)
            jog = 18
            ds.line(((x + off) * k, (y + seg) * k, (x + off + side * jog) * k, (y + seg + jog) * k), fill=255, width=2)
            off += side * jog
            ex, ey = x + off, y + seg + jog
            dn.ellipse(((ex - 4) * k, (ey - 4) * k, (ex + 4) * k, (ey + 4) * k), fill=255)
            if rnd.random() < 0.55:                                  # ответвление с контактной площадкой
                L = rnd.randint(30, 80) * side
                ds.line((ex * k, ey * k, (ex + L) * k, ey * k), fill=255, width=2)
                dn.rectangle(((ex + L - 4) * k, (ey - 4) * k, (ex + L + 4) * k, (ey + 4) * k), outline=255, width=2)
            if rnd.random() < 0.5:
                labels.append((ex + (10 if side > 0 else -58), ey + 4, f"{rnd.randint(0, 0xFFFF):04X}"))
            off = side * 12 if rnd.random() < 0.5 else off
            y = ey + rnd.randint(30, 160)

    # роза-розетка вверху справа, обрезана краем листа; под ней арки стёрты, чтобы линии не путались
    rx, ry, rr = w - 120, 150, 300
    for layer in (dm, ds, dn):
        layer.ellipse(((rx - rr - 8) * k, (ry - rr - 8) * k, (rx + rr + 8) * k, (ry + rr + 8) * k), fill=0)
    pane_d = ImageDraw.Draw(pane)
    pane_d.ellipse((rx - rr - 8, ry - rr - 8, rx + rr + 8, ry + rr + 8), fill=0)
    glass_d = ImageDraw.Draw(glass)
    glass_d.ellipse((rx - rr - 8, ry - rr - 8, rx + rr + 8, ry + rr + 8), fill=0)
    _rose(dm, ds, rx, ry, rr, k)
    # витражные лепестки розы: кольцо кругов с глубокой заливкой
    for i in range(12):
        a = math.radians(i * 30)
        cxp, cyp, rp = rx + math.sin(a) * rr * 0.54, ry - math.cos(a) * rr * 0.54, rr * 0.17
        glass_d.ellipse((cxp - rp, cyp - rp, cxp + rp, cyp + rp), fill=255 if i % 2 == 0 else 150)
    dn.ellipse(((w - 120 - 6) * k, (150 - 6) * k, (w - 120 + 6) * k, (150 + 6) * k), fill=255)

    def down(layer):
        return layer.resize((w, h), Image.LANCZOS)
    m_, s_img, n_ = (np.asarray(down(x), np.float32) / 255.0 for x in (main, soft, node))
    txt = Image.new("L", (w, h), 0)
    td = ImageDraw.Draw(txt)
    tf = _font_mono(13)
    for x, y, t in labels:
        if 0 <= x < w - 50 and 0 <= y < h:
            td.text((x, y), "0x" + t, font=tf, fill=255, anchor="ls")
    t_ = np.asarray(txt, np.float32) / 255.0
    p_ = np.asarray(pane, np.float32) / 255.0

    # подложка: чёрный с еле заметным бордовым свечением сверху (за розой) и снизу
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    xx = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    glow = np.exp(-(((xx - (1 - 120 / w)) * 1.4) ** 2 + (yy * h / 520.0) ** 2))
    low = np.exp(-(((1 - yy) * h / 360.0) ** 2)) * 0.6
    base = np.empty((h, w, 3), np.float32)
    for c in range(3):
        base[..., c] = BG[c] + glow * (26, 3, 7)[c] + low * (12, 1, 3)[c]

    lines = np.clip(m_ + s_img * 0.8 + n_, 0, 1)
    glow_l = np.asarray(Image.fromarray((lines * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)), np.float32) / 255.0
    g_ = np.asarray(glass, np.float32) / 255.0
    out = base
    out += pane_c(p_)
    out += g_[..., None] * np.array((24, 2, 11), np.float32)
    for layer, col in ((m_, (98, 15, 22)), (s_img, (58, 9, 14)), (n_, (136, 30, 36)), (t_, (70, 22, 26))):
        out += layer[..., None] * np.array(col, np.float32)
    out += glow_l[..., None] * np.array((34, 4, 8), np.float32)
    cap = np.array((150, 40, 52), np.float32)                       # мягкий потолок яркости: ни одна точка не спорит с текстом
    out = cap * np.tanh(out / cap)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def pane_c(p):
    """Заливка витражных панелей: тёмно-бордовая, у соседних пролётов разной глубины."""
    return p[..., None] * np.array((14, 1, 5), np.float32)


# ───────────────────────── вектор ─────────────────────────

def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c[:3])


def circle_pts(x, y, r, n=14):
    return [(x + math.cos(2 * math.pi * i / n) * r, y + math.sin(2 * math.pi * i / n) * r) for i in range(n)]


class Vec:
    """Список тонких фигур в окне (x0, y0, w, h) холста. Координаты глобальные, как на карточке.
    Рисуется как «свет» на чёрном и потом складывается с карточкой режимом screen."""

    def __init__(self, x0, y0, w, h):
        self.x0, self.y0, self.w, self.h = int(x0), int(y0), int(w), int(h)
        self.items = []

    def path(self, pts, color, width=2.0, op=1.0):
        self.items.append(("l", list(pts), color, float(width), float(op)))

    def line(self, x0, y0, x1, y1, color, width=2.0, op=1.0):
        self.path([(x0, y0), (x1, y1)], color, width, op)

    def poly(self, pts, color, op=1.0):
        self.items.append(("p", list(pts), color, 0.0, float(op)))

    def dot(self, x, y, r, color, op=1.0):
        self.poly(circle_pts(x, y, r, 10 if r < 6 else 18), color, op)

    def arc(self, cx, cy, r, a0, a1, color, width=4.0, op=1.0, step=2.0):
        """Дуга по часовой от верха: углы в градусах, 0 = вверх."""
        n = max(2, int(abs(a1 - a0) / step) + 1)
        pts = []
        for i in range(n):
            a = math.radians(a0 + (a1 - a0) * i / (n - 1))
            pts.append((cx + math.sin(a) * r, cy - math.cos(a) * r))
        self.path(pts, color, width, op)

    def svg(self):
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                 f'viewBox="0 0 {self.w} {self.h}">']
        for kind, pts, col, wd, op in self.items:
            d = "M" + "L".join(f"{x - self.x0:.1f},{y - self.y0:.1f}" for x, y in pts)
            if kind == "l":
                parts.append(f'<path d="{d}" fill="none" stroke="{_hex(col)}" stroke-width="{wd:.1f}" '
                             f'stroke-linecap="round" stroke-linejoin="round" stroke-opacity="{op:.2f}"/>')
            else:
                parts.append(f'<path d="{d}Z" fill="{_hex(col)}" fill-opacity="{op:.2f}"/>')
        parts.append("</svg>")
        return "".join(parts)

    def render(self):
        """RGB-слой на чёрном. CairoSVG, а если его нет, то Pillow по тому же списку фигур."""
        from PIL import Image
        if not self.items:
            return Image.new("RGB", (self.w, self.h), (0, 0, 0))
        try:
            import cairosvg
            buf = io.BytesIO()
            cairosvg.svg2png(bytestring=self.svg().encode("utf-8"), write_to=buf,
                             output_width=self.w, output_height=self.h)
            buf.seek(0)
            rgba = Image.open(buf).convert("RGBA")
            out = Image.new("RGB", (self.w, self.h), (0, 0, 0))
            out.paste(rgba.convert("RGB"), (0, 0), rgba.split()[3])
            return out
        except Exception:
            return self._fallback()

    def _fallback(self):
        from PIL import Image, ImageDraw
        k = 2
        big = Image.new("RGB", (self.w * k, self.h * k), (0, 0, 0))
        dr = ImageDraw.Draw(big, "RGBA")
        for kind, pts, col, wd, op in self.items:
            P = [((x - self.x0) * k, (y - self.y0) * k) for x, y in pts]
            fill = tuple(int(v) for v in col[:3]) + (int(255 * op),)
            if kind == "l":
                dr.line(P, fill=fill, width=max(1, int(round(wd * k))), joint="curve")
            else:
                dr.polygon(P, fill=fill)
        return big.resize((self.w, self.h), Image.LANCZOS)


def crown(vec, cx, cy, r0, r1, rnd, count=120, up_only=False, color=None, op=1.0):
    """Лучи-корона как на референсе: тонкие линии из одной точки, длина случайная, часть синих и янтарных.
    up_only: только верхняя половина (корона над головой). color: один цвет вместо красного."""
    lo, hi = (-88, 88) if up_only else (0, 360)
    for _ in range(count):
        a = rnd.uniform(lo, hi)
        length = r0 + (r1 - r0) * rnd.random() ** 0.7
        sa, ca = math.sin(math.radians(a)), -math.cos(math.radians(a))
        pick = rnd.random()
        col = color or (ICE if pick < 0.07 else (AMBER if pick < 0.10 else CRIMSON))
        wd = rnd.choice((1.0, 1.0, 1.5, 2.0))
        o = rnd.uniform(0.35, 0.95) * op
        r_in = r0 + rnd.random() * (r1 - r0) * 0.25
        vec.line(cx + sa * r_in, cy + ca * r_in, cx + sa * length, cy + ca * length, col, wd, o)
    for k in range(4):                                             # тонкие кольца и точки на них
        rr = r0 + (r1 - r0) * (0.18 + 0.22 * k)
        vec.arc(cx, cy, rr, lo - 5, hi + 5, color or CRIMSON, 1.0, 0.35 * op)
        for _ in range(14):
            a = math.radians(rnd.uniform(lo, hi))
            vec.dot(cx + math.sin(a) * rr, cy - math.cos(a) * rr, rnd.choice((1.5, 2.0, 2.6)),
                    ICE if rnd.random() < 0.15 else (color or PALE), 0.7 * op)


# ───────────────────────── постобработка ─────────────────────────

def _glitch(a, boxes, rnd, bands):
    """Сдвиги тонких полос строк с расщеплением цвета. Полосы ложатся только на свободные от текста и
    графиков строки, поэтому надписи и данные не страдают."""
    h = a.shape[0]
    busy = np.zeros(h + 40, bool)
    for x0, y0, x1, y1 in boxes:
        busy[max(0, int(y0) - 6):int(y1) + 7] = True
    done = 0
    for _ in range(bands * 12):
        if done >= bands:
            break
        bh = rnd.randint(2, 20)
        y0 = rnd.randint(0, max(0, h - bh - 1))
        if busy[y0:y0 + bh + 6].any():
            continue
        dx = rnd.choice((-1, 1)) * rnd.randint(12, 80)
        seg = a[y0:y0 + bh].copy()
        out = np.roll(seg, dx, axis=1)
        out[..., 0] = np.maximum(out[..., 0], np.roll(seg[..., 0], dx + rnd.randint(6, 20), axis=1))  # красный «призрак», голубой не появляется
        a[y0:y0 + bh] = out
        busy[max(0, y0 - 3):y0 + bh + 3] = True
        done += 1
    return a


def quiet_mask(w, h, boxes=(), guard=(), quiet=()):
    """Карта громкости фона 0..1: под текстом фон почти гаснет (0.10), под графиками тише в три раза, под
    портретами и полосами цифр тоже. Края размыты, поэтому «окна» в узоре не видны как прямоугольники."""
    from PIL import Image, ImageFilter
    m = np.ones((h, w), np.float32)

    def cut(rects, level, pad_x, pad_y):
        for x0, y0, x1, y1 in rects:
            xa, xb = max(0, int(x0) - pad_x), min(w, int(x1) + pad_x)
            ya, yb = max(0, int(y0) - pad_y), min(h, int(y1) + pad_y)
            if xb > xa and yb > ya:
                m[ya:yb, xa:xb] = np.minimum(m[ya:yb, xa:xb], level)
    cut(guard, 0.34, 0, 6)
    cut(quiet, 0.30, 6, 6)
    cut(boxes, 0.10, 16, 12)
    img = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(11))
    return np.asarray(img, np.float32) / 255.0


def under(im, bg_img, mask):
    """Фон (RGB) × карта громкости, сложенный с готовой карточкой режимом screen."""
    from PIL import Image, ImageChops
    b = np.asarray(bg_img, np.float32) * mask[..., None]
    return ImageChops.screen(im, Image.fromarray(np.clip(b, 0, 255).astype(np.uint8), "RGB"))


def post(im, boxes, seed=1, bands=3, bloom=0.0):
    """Лёгкая плёнка: пара глитч-полос в пустых строках, строчная развёртка, мягкая виньетка, чуть зерна.
    Размытия нет: картинка резкая. → PIL RGB."""
    from PIL import Image, ImageFilter
    rnd = random.Random(seed)
    a = np.array(im.convert("RGB"), dtype=np.uint8)
    h, w, _ = a.shape
    if bands:
        a = _glitch(a, boxes, rnd, bands)
    f = a.astype(np.float32)
    if bloom:                                                       # необязательное свечение, по умолчанию выключено
        small = Image.fromarray(a).resize((max(2, w // 4), max(2, h // 4)), Image.BOX)
        s_ = np.asarray(small, np.float32)
        s_ = np.clip((s_ - 80.0) / 175.0, 0.0, 1.0) * s_
        blur = Image.fromarray(s_.astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
        f += np.asarray(blur.resize((w, h), Image.BILINEAR), np.float32) * bloom
    rows = 1.0 - 0.06 * (np.arange(h) % 3 == 0)                    # строчная развёртка, потише прежней
    f *= rows[:, None, None]
    yy = np.abs(np.linspace(-1, 1, h, dtype=np.float32))[:, None]
    xx = np.abs(np.linspace(-1, 1, w, dtype=np.float32))[None, :]
    f *= (1.0 - 0.12 * (xx ** 2 + yy ** 2 * 0.35))[..., None]
    rng = np.random.default_rng(seed)                              # зерно, ступенчатое: PNG остаётся лёгким
    gh, gw = h // 2 + 1, w // 2 + 1
    g = np.round(rng.normal(0.0, 1.0, (gh, gw)).astype(np.float32) * 1.0) * 2.0
    g = np.repeat(np.repeat(g, 2, 0), 2, 1)[:h, :w]
    f += g[..., None]
    return Image.fromarray(np.clip(f, 0, 255).astype(np.uint8), "RGB")
