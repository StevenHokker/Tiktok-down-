"""Инструменты «ручного» вектора для CairoSVG.

Правило слоя: никаких <rect>, <circle>, <polygon>, <ellipse> — только <path> с кубическими (C) и
квадратичными (Q) кривыми Безье. Овалы тоже строятся как «живые» замкнутые кривые.

Важное про CairoSVG: он не знает paint-order и фильтров, поэтому обводка текста и фигур всегда рисуется
отдельной нижней копией (paint-order="stroke" при этом тоже ставится, для рендереров, которые его понимают).
clip-path и transform никогда не вешаются на один и тот же элемент.
"""
import math

INK = (14, 10, 26)
WHITE = (255, 255, 255)
FONT_FAMILY = "DejaVu Sans"


def col(c):
    """Цвет для атрибута SVG: RGB-кортеж или готовая строка (например, url(#grad1))."""
    return c if isinstance(c, str) else hexc(c)


def hexc(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c[:3])


def n(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def lerp(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


class Frame:
    """Система координат героя: центр (cx, cy) на холсте, масштаб, поворот в градусах.
    Все точки героя пересчитываются в пиксели здесь, поэтому ни transform, ни масштабируемые штрихи не нужны."""

    def __init__(self, cx=0.0, cy=0.0, scale=1.0, angle=0.0):
        self.cx, self.cy, self.s = cx, cy, scale
        a = math.radians(angle)
        self.angle = angle
        self.ca, self.sa = math.cos(a), math.sin(a)

    def __call__(self, x, y):
        x, y = x * self.s, y * self.s
        return self.cx + x * self.ca - y * self.sa, self.cy + x * self.sa + y * self.ca

    def len(self, v):
        return v * self.s


ID = Frame()


class Pen:
    """Перо: собирает d-строку из абсолютных команд M/L/C/Q/Z, пропуская точки через Frame."""

    def __init__(self, fr=ID):
        self.fr, self.parts = fr, []

    def _p(self, x, y):
        X, Y = self.fr(x, y)
        return f"{n(X)},{n(Y)}"

    def m(self, x, y):
        self.parts.append("M" + self._p(x, y))
        return self

    def l(self, x, y):
        self.parts.append("L" + self._p(x, y))
        return self

    def q(self, x1, y1, x, y):
        self.parts.append("Q" + self._p(x1, y1) + " " + self._p(x, y))
        return self

    def c(self, x1, y1, x2, y2, x, y):
        self.parts.append("C" + self._p(x1, y1) + " " + self._p(x2, y2) + " " + self._p(x, y))
        return self

    def z(self):
        self.parts.append("Z")
        return self

    def d(self):
        return "".join(self.parts)


def smooth(pts, fr=ID, closed=True, k=1.0):
    """Кривая Безье через точки (Catmull-Rom → кубические C). Даёт мягкие «ручные» контуры."""
    P = [fr(*p) for p in pts]
    m = len(P)
    out = [f"M{n(P[0][0])},{n(P[0][1])}"]
    for i in range(m if closed else m - 1):
        p0 = P[(i - 1) % m] if (closed or i > 0) else P[0]
        p1, p2 = P[i], P[(i + 1) % m]
        p3 = P[(i + 2) % m] if (closed or i + 2 < m) else P[-1]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6 * k, p1[1] + (p2[1] - p0[1]) / 6 * k)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6 * k, p2[1] - (p3[1] - p1[1]) / 6 * k)
        out.append(f"C{n(c1[0])},{n(c1[1])} {n(c2[0])},{n(c2[1])} {n(p2[0])},{n(p2[1])}")
    if closed:
        out.append("Z")
    return "".join(out)


def blob(cx, cy, rx, ry=None, fr=ID, rnd=None, jit=0.0, pts=8, rot=0.0):
    """Живой овал: pts точек по эллипсу, радиус слегка «дышит» (jit — доля), через smooth()."""
    ry = rx if ry is None else ry
    P = []
    for i in range(pts):
        a = 2 * math.pi * i / pts + math.radians(rot)
        j = 1.0 + (rnd.uniform(-jit, jit) if rnd and jit else 0.0)
        P.append((cx + math.cos(a) * rx * j, cy + math.sin(a) * ry * j))
    return smooth(P, fr)


def scallop(cx, cy, r, bumps, rnd=None, jit=0.08, squash=1.0, fr=ID):
    """Пышный контур из дуг-«кочанов» (крона, облако): каждая дуга — квадратичная кривая Q."""
    pts = []
    for i in range(bumps):
        a = 2 * math.pi * i / bumps
        rr = r * (1 + (rnd.uniform(-jit, jit) if rnd else 0))
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr * squash))
    pen = Pen(fr)
    mid0 = ((pts[-1][0] + pts[0][0]) / 2, (pts[-1][1] + pts[0][1]) / 2)
    pen.m(*mid0)
    for i, p in enumerate(pts):
        nxt = pts[(i + 1) % len(pts)]
        mid = ((p[0] + nxt[0]) / 2, (p[1] + nxt[1]) / 2)
        a = 2 * math.pi * (i + 0.0) / bumps
        push = 1.22
        ctrl = (cx + (p[0] - cx) * push, cy + (p[1] - cy) * push)
        pen.q(ctrl[0], ctrl[1], mid[0], mid[1])
    return pen.z().d()


def wobble(p0, p1, rnd, amp=1.5, seg=3):
    """Точки неровной «от руки» линии между p0 и p1."""
    out = []
    for i in range(seg + 1):
        t = i / seg
        x, y = p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t
        if 0 < i < seg:
            x, y = x + rnd.uniform(-amp, amp), y + rnd.uniform(-amp, amp)
        out.append((x, y))
    return out


def shift_d(d, dx, dy):
    """Сдвигает абсолютные координаты d-строки (M/L/Q/C/Z): так две обводки склеиваются в один <path>."""
    import re
    out = []
    for cmd, args in re.findall(r"([MLQCZ])([^MLQCZ]*)", d):
        nums = [float(v) for v in re.split(r"[ ,]+", args.strip()) if v]
        out.append(cmd + " ".join(f"{n(nums[i] + dx)},{n(nums[i + 1] + dy)}" for i in range(0, len(nums), 2)))
    return "".join(out)


def path_bbox(d):
    """Габариты контура по всем числовым парам d-строки (опорные точки Безье — с запасом, этого хватает)."""
    import re
    nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", d)]
    xs, ys = nums[0::2], nums[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def dot_d(x, y, r):
    """Точка растра: круг из четырёх Q-кривых."""
    return (f"M{n(x - r)},{n(y)}Q{n(x - r)},{n(y - r)} {n(x)},{n(y - r)}Q{n(x + r)},{n(y - r)} {n(x + r)},{n(y)}"
            f"Q{n(x + r)},{n(y + r)} {n(x)},{n(y + r)}Q{n(x - r)},{n(y + r)} {n(x - r)},{n(y)}Z")


def dots_d(d, step, rmax=None, max_dots=140):
    """Полутоновые точки по габаритам формы: крупнее к правому-нижнему краю (там тень), сетка со сдвигом рядов."""
    x0, y0, x1, y1 = path_bbox(d)
    w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
    while (w / step + 1) * (h / (step * 0.866) + 1) > max_dots:
        step *= 1.2
    rmax = rmax or step * 0.36
    out, row, y = [], 0, y0
    while y <= y1:
        x = x0 - (step / 2 if row % 2 else 0)
        while x <= x1:
            t = max(0.0, min(1.0, ((x - x0) / w + (y - y0) / h) / 2))
            r = rmax * t ** 1.3
            if r > 0.8:
                out.append(dot_d(x, y, r))
            x += step
        y += step * 0.866
        row += 1
    return "".join(out) or "M0,0"


class Doc:
    """Один SVG-слой: defs (clipPath, градиенты) + тело."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.defs, self.body, self._n = [], [], 0

    def uid(self, pre="c"):
        self._n += 1
        return f"{pre}{self._n}"

    def add(self, s):
        self.body.append(s)

    def clip(self, d):
        d = d.d() if hasattr(d, "d") else d
        cid = self.uid("clip")
        self.defs.append(f'<clipPath id="{cid}"><path d="{d}"/></clipPath>')
        return cid

    def gradient(self, stops, x1, y1, x2, y2):
        gid = self.uid("grad")
        st = "".join(f'<stop offset="{n(o)}" stop-color="{hexc(c)}"/>' for o, c in stops)
        self.defs.append(f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" '
                         f'x1="{n(x1)}" y1="{n(y1)}" x2="{n(x2)}" y2="{n(y2)}">{st}</linearGradient>')
        return gid

    def radial(self, stops, cx, cy, r, fx=None, fy=None):
        """Радиальный градиент (userSpaceOnUse): объём солнца и луны без потери комиксной плоскости."""
        gid = self.uid("rad")
        st = "".join(f'<stop offset="{n(o)}" stop-color="{hexc(c)}"/>' for o, c in stops)
        self.defs.append(f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{n(cx)}" cy="{n(cy)}" r="{n(r)}" '
                         f'fx="{n(cx if fx is None else fx)}" fy="{n(cy if fy is None else fy)}">{st}</radialGradient>')
        return f"url(#{gid})"

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}"><defs>{"".join(self.defs)}</defs>{"".join(self.body)}</svg>')

    # ───── рисование ─────

    def path(self, d, fill=None, stroke=None, sw=0, cap="round", opacity=None, transform=None, extra=""):
        d = d.d() if hasattr(d, "d") else d                       # принимаем и готовую строку, и Pen
        a = [f'd="{d}"', f'fill="{col(fill) if fill else "none"}"']
        if stroke:
            a += [f'stroke="{col(stroke)}"', f'stroke-width="{n(sw)}"', f'stroke-linejoin="round"',
                  f'stroke-linecap="{cap}"']
        if opacity is not None:
            # не opacity: CairoSVG на каждый такой элемент заводит полноразмерный буфер (очень дорого)
            if fill:
                a.append(f'fill-opacity="{opacity}"')
            if stroke:
                a.append(f'stroke-opacity="{opacity}"')
        if transform:
            a.append(f'transform="{transform}"')
        self.add(f'<path {" ".join(a)} {extra}/>')

    def clipped(self, d_clip, draw):
        """Всё, что рисует draw(), обрезается контуром d_clip (жёсткие комиксные тени внутри формы)."""
        cid = self.clip(d_clip)
        self.add(f'<g clip-path="url(#{cid})">')
        draw()
        self.add("</g>")

    def toon(self, d, fill, shade=None, light=None, o=4.0, sd=None, ld=None, shade_fn=None, deep=False,
             dots=False, weight=True):
        """Форма в стиле стикера.

        * «живая» обводка: нижняя копия контура смещена вправо-вниз, линия толще там, где тень (как рисовал бы маркер);
        * три тона: основа, средняя тень (shade) и глубокая тень (deep) — жёсткие серпы, обрезанные clipPath;
        * dots: комикс-растр точками внутри тени (точки крупнее к краю, обрезаны контуром);
        * light: блик-кромка у верхне-левого края; shade_fn: любая своя деталь внутри контура.
        """
        d = d.d() if hasattr(d, "d") else d
        sd = sd if sd is not None else max(2.0, o * 1.3)
        ld = ld if ld is not None else max(1.5, sd * 0.55)
        # обводка и её утолщённая копия (вправо-вниз) — один узел с двумя подконтурами
        self.path(d + shift_d(d, o * 0.3, o * 0.4) if weight else d, fill=INK, stroke=INK, sw=2 * o)
        shade_t = isinstance(shade, tuple)
        base = lerp(shade, INK, 0.2) if (deep and shade_t) else (shade or fill)
        self.path(d, fill=base)
        if shade or light or shade_fn:
            def draw():
                if deep and shade_t:
                    self.path(d, fill=shade, transform=f"translate({n(-sd * 0.45)},{n(-sd * 0.36)})")
                if dots and shade_t:
                    self.path(dots_d(d, max(5.0, o * 1.5)), fill=lerp(shade, INK, 0.35), opacity=0.55)
                if shade:
                    self.path(d, fill=fill, transform=f"translate({n(-sd)},{n(-sd * 0.8)})")
                if shade_fn:
                    shade_fn()
                if light:
                    self.path(d, stroke=light, sw=ld * 1.5, transform=f"translate({n(ld * 1.6)},{n(ld * 1.6)})")
            self.clipped(d, draw)

    def line(self, d, w, color=INK, cap="round"):
        self.path(d, stroke=color, sw=w, cap=cap)

    def text(self, x, y, s, size, fill=WHITE, stroke=7, depth=0, angle=0, anchor="middle", opacity=None, depth_fill=None):
        """Стикерная типографика. (x, y) — центр текста по вертикали. Нижняя копия — обводка + выдавка,
        верхняя — заливка. paint-order="stroke" и stroke-linejoin="round" стоят на обводочной копии."""
        s = (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        base = y + size * 0.36
        rot = f' transform="rotate({n(angle)} {n(x)} {n(y)})"' if angle else ""
        common = (f'font-family="{FONT_FAMILY}" font-weight="bold" font-size="{n(size)}" text-anchor="{anchor}"')

        def t(dx, fillc, strokec=None, sw=0, extra=""):
            st = (f' stroke="{hexc(strokec)}" stroke-width="{n(sw)}" stroke-linejoin="round"' if strokec else "")
            return f'<text x="{n(x + dx)}" y="{n(base + dx)}" {common} fill="{hexc(fillc)}"{st}{extra}>{s}</text>'
        g = [f'<g{rot}>']
        step = max(1, round(stroke / 5)) if depth else 1
        for i in range(int(depth), 0, -step):                       # чёрная «колбаса» выдавки
            g.append(t(i, INK, INK, 2 * stroke))
        if stroke:                                                   # обводка самой надписи (paint-order — для тех, кто понимает)
            g.append(t(0, INK, INK, 2 * stroke, ' paint-order="stroke"'))
        if depth and depth_fill:                                     # цветная боковая грань и тонкий контур перед ней
            for i in range(int(depth), 0, -step):
                g.append(t(i, depth_fill, depth_fill, 2 * step))
            g.append(t(0, INK, INK, 7))
        op = f' fill-opacity="{opacity}"' if opacity is not None else ""
        g.append(f'<text x="{n(x)}" y="{n(base)}" {common} fill="{hexc(fill)}"{op}>{s}</text>')
        g.append("</g>")
        self.add("".join(g))


def text_width(s, size, stroke=0):
    """Ширина текста в пикселях тем же шрифтом, каким его потом нарисует CairoSVG (DejaVu Bold)."""
    from PIL import Image, ImageDraw
    from fun_commands import chat_stats as cs
    if not hasattr(text_width, "_d"):
        text_width._d = ImageDraw.Draw(Image.new("L", (1, 1)))
    return text_width._d.textlength(s, font=cs._font(int(size), True)) + 2 * stroke


def fit_size(s, max_w, size, min_size, stroke=0):
    while size > min_size and text_width(s, size, stroke) > max_w:
        size -= 2
    return size


def wrap(s, max_w, size, stroke=0):
    lines, cur = [], ""
    for word in s.split():
        t = f"{cur} {word}".strip()
        if cur and text_width(t, size, stroke) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = t
    return lines + [cur] if cur else lines


def panel_path(x, y, w, h, rnd, r=9, wob=2.6, fr=ID):
    """Слегка деформированная плашка: углы «гуляют», рёбра чуть прогнуты, всё на Q-кривых."""
    j = lambda: rnd.uniform(-wob, wob)
    C = [(x + j(), y + j()), (x + w + j(), y + j()), (x + w + j(), y + h + j()), (x + j(), y + h + j())]

    def toward(a, b, d):
        L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        return a[0] + (b[0] - a[0]) / L * d, a[1] + (b[1] - a[1]) / L * d
    ins = [toward(C[k], C[k - 1], r) for k in range(4)]
    outs = [toward(C[k], C[(k + 1) % 4], r) for k in range(4)]
    pen = Pen(fr)
    pen.m(*ins[0]).q(*C[0], *outs[0])
    for k in (1, 2, 3, 0):
        a, b = outs[k - 1], ins[k]
        bow = (rnd.uniform(-wob, wob) * 0.7, rnd.uniform(-wob, wob) * 0.7)
        pen.q((a[0] + b[0]) / 2 + bow[0], (a[1] + b[1]) / 2 + bow[1], *b)
        if k:
            pen.q(*C[k], *outs[k])
    return pen.z().d()


def sticker(doc, x, y, w, h, fill, rnd, shadow=(12, 14), o=6, r=9, rivets=True, angle=0):
    """Плашка-наклейка: смещённая тень, толстая обводка, заливка, жёсткая тень внизу и заклёпки.
    (x, y) — левый верх до поворота; поворот делается точками (Frame), без transform. Возвращает центр."""
    cx, cy = x + w / 2, y + h / 2
    fr = Frame(cx, cy, 1.0, angle)
    d = panel_path(-w / 2, -h / 2, w, h, rnd, r=r, fr=fr)
    sx, sy = shadow
    doc.path(d, fill=INK, stroke=INK, sw=o, transform=f"translate({n(sx)},{n(sy)})")
    doc.path(d, fill=INK, stroke=INK, sw=o)
    inner = panel_path(-w / 2 + o, -h / 2 + o, w - 2 * o, h - 2 * o, rnd, r=max(3, r - 3), wob=1.2, fr=fr)
    doc.path(inner, fill=lerp(fill, INK, 0.2))                       # тень: видна узкой полосой снизу-справа
    doc.clipped(inner, lambda: doc.path(inner, fill=fill, transform=f"translate({n(-o * 0.7)},{n(-o * 0.9)})"))
    if rivets:
        for ux, uy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            px, py = fr(ux * (w / 2 - o - 8), uy * (h / 2 - o - 8))
            doc.path(blob(px, py, 4.6, 4.6, pts=6), fill=(176, 182, 198), stroke=INK, sw=2.2)
    return cx, cy
