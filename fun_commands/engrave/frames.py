"""Рамы и подложки: чёрные плиты с резными краями, готическая арка шапки, стрельчатое окно портрета, кольцо камеи."""
import math

from fun_commands.engrave import sigils
from fun_commands.engrave.core import BLACK, CARMINE, CRIMSON, catmull, lerp, normals, resample


def plaque(eng, x0, y0, x1, y1, corners=True, edge=CARMINE, lite=False, solid=True):
    """Глухая чёрная подложка с резными краями: рваный контур, двойная рамка с засечками, сколы,
    по углам оккультные знаки. Под текстом это чёрный лист #050303, на котором буквы читаются."""
    r, sc = eng.rng, eng.sc
    outer = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if solid:
        sc.fill(eng.ragged(outer, amp=2.2, step=11, notch=0.14), BLACK, smooth=False)
    ins = 7
    inner = [(x0 + ins, y0 + ins), (x1 - ins, y0 + ins), (x1 - ins, y1 - ins), (x0 + ins, y1 - ins), (x0 + ins, y0 + ins)]
    for a, b in zip(inner, inner[1:]):
        eng.carved_line([a, lerp(a, b, 0.5), b], edge, 1.8, 1.0, tick=0 if lite else 16, tick_len=4)
    ins2 = 13
    inner2 = [(x0 + ins2, y0 + ins2), (x1 - ins2, y0 + ins2), (x1 - ins2, y1 - ins2), (x0 + ins2, y1 - ins2), (x0 + ins2, y0 + ins2)]
    for a, b in zip(inner2, inner2[1:]):
        eng.burin([a, lerp(a, b, 0.25), lerp(a, b, 0.5), lerp(a, b, 0.75), b], 1.0, edge, 0.8, "blunt", 0.3)
    eng.chips_along(outer, edge, 10 if lite else 26, size=(1.5, 4.0))
    if corners:
        gl = sigils.GLYPHS
        for i, (cx, cy) in enumerate(((x0 + 24, y0 + 24), (x1 - 24, y0 + 24), (x1 - 24, y1 - 24), (x0 + 24, y1 - 24))):
            sc.fill([(cx + math.cos(a / 8 * 6.283) * 13, cy + math.sin(a / 8 * 6.283) * 13) for a in range(8)], BLACK)
            sigils.ring(eng, cx, cy, 12, edge, 1.3, 1.0, 2)
            sigils.glyph(eng, gl[(int(x0 + y0 + i * 3)) % len(gl)], cx, cy - 1, 5.5, edge, 1.2)


def lancet(x0, y0, w, h, inset=0.0):
    """Контур стрельчатого окна: стены вертикальны, верх две дуги, сходящиеся в острие."""
    xa, xb = x0 + inset, x0 + w - inset
    ya = y0 + inset
    yb = y0 + h - inset
    ww = xb - xa
    ys = ya + ww * 0.66
    xm = (xa + xb) / 2
    hm = ys - ya
    cx_l = ((xm - xa) ** 2 + hm ** 2) / (2 * (xm - xa)) + xa
    Rl = cx_l - xa
    a_end = math.atan2(-hm, xm - cx_l)
    pts = [(xa, yb), (xa, ys)]
    n = 14
    for i in range(1, n + 1):
        a = math.pi + (a_end + 2 * math.pi - math.pi) * i / n if a_end < 0 else math.pi + (a_end - math.pi) * i / n
        pts.append((cx_l + math.cos(a) * Rl, ys + math.sin(a) * Rl))
    cx_r = xb - ((xb - xm) ** 2 + hm ** 2) / (2 * (xb - xm))
    Rr = xb - cx_r
    for i in range(n - 1, -1, -1):
        a_ = math.atan2(-hm, xm - cx_r)
        a = a_ * (1 - i / n) * 0 + (a_ + (0 - a_) * (1 - i / n))
        pts.append((cx_r + math.cos(a) * Rr, ys + math.sin(a) * Rr))
    pts += [(xb, ys), (xb, yb)]
    return pts


def lancet_frame(eng, x0, y0, w, h, band=22, hot=True):
    """Рама стрельчатого окна: рельефная лента со штриховкой, внутри чёрное окно (в него потом встаёт портрет).
    Возвращает контур окна, по нему вырезается портрет."""
    sc = eng.sc
    outer = lancet(x0, y0, w, h)
    inner = lancet(x0, y0, w, h, band)
    sc.fill(eng.ragged(outer, amp=1.6, step=9, notch=0.1), CARMINE, smooth=False)
    # лента: полосы между внешним и внутренним контурами по ходу контура
    m = min(len(outer), len(inner))
    O = outer[:m]
    I = inner[:m]
    eng.contour_hatch(O, I, 7, BLACK, w=(0.9, 1.7), cut=(0.0, 0.08), bias=1.0)
    eng.contour_hatch(O, I, 3, CRIMSON, w=(0.8, 1.4), cut=(0.02, 0.2), bias=0.5)
    eng.ribs(O, I, 3, BLACK, w=(0.8, 1.4), bow=(0.0, 1.0), cut=(0.2, 0.4)) if False else None
    sc.fill(inner, BLACK, smooth=False)
    eng.jagged_shadow(outer, light=(-0.7, -0.7), depth=band * 0.8, step=8, drops=6, chips=6)
    eng.chips_along(outer, BLACK, 14, size=(1.5, 3.5))
    for k in (0.5, 0.78):                                    # ромбы-заклёпки на стенах
        for xx in (x0 + band / 2, x0 + w - band / 2):
            yy = y0 + h * k
            sc.dot(xx, yy, 5, BLACK)
            sc.dot(xx, yy, 3, CRIMSON)
    return inner


def cameo_ring(eng, cx, cy, r, hot=False, lite=False):
    """Кольцо камеи вокруг окна радиуса r: двойное кольцо, зарубки, четыре ромба."""
    sc = eng.sc
    R = r + max(4, r * 0.2)
    col = CRIMSON
    sc.fill([(cx + math.cos(a / 30 * 6.283) * (R + 1.5), cy + math.sin(a / 30 * 6.283) * (R + 1.5)) for a in range(30)], BLACK)
    sigils.ring(eng, cx, cy, R, col, max(1.6, r * 0.07), 1.0, 3)
    sigils.ring(eng, cx, cy, r + 2, CARMINE, max(1.2, r * 0.05), 1.0, 3)
    if not lite:
        for i in range(24):
            a = i / 24 * 2 * math.pi
            eng.stroke_between((cx + math.cos(a) * (r + 4), cy + math.sin(a) * (r + 4)), (cx + math.cos(a) * (R - 2), cy + math.sin(a) * (R - 2)),
                               1.2, CARMINE, 1.0, 0.0, "blunt", 0.1)
        for a in (0, math.pi / 2, math.pi, 3 * math.pi / 2):
            sc.dot(cx + math.cos(a) * (R + 2), cy + math.sin(a) * (R + 2), max(3.0, r * 0.1), col)
    return R


def panel(eng, x0, y0, x1, y1):
    """Спокойная плита под блок текста: глухой чёрный лист, одна резная рамка и четыре ромба по углам."""
    sc = eng.sc
    sc.fill(eng.ragged([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], amp=1.2, step=16, notch=0.04), BLACK, smooth=False)
    i = 6
    corners = [(x0 + i, y0 + i), (x1 - i, y0 + i), (x1 - i, y1 - i), (x0 + i, y1 - i)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        eng.burin([a, lerp(a, b, 0.33), lerp(a, b, 0.66), b], 2.0, CARMINE, 1.0, "blunt", 0.25)
    for cx, cy in corners:
        sc.dot(cx, cy, 4.5, CRIMSON)


def solid(eng, x0, y0, x1, y1):
    """Чёрная подложка без рамки (под заголовком)."""
    eng.sc.fill(eng.ragged([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], amp=1.0, step=16, notch=0.03), BLACK, smooth=False)


def rule(eng, x0, x1, y, color=CARMINE, mark=True):
    """Тонкая резная линия-разделитель, по желанию с ромбом посередине."""
    xm = (x0 + x1) / 2
    eng.burin([(x0, y), (lerp((x0, y), (x1, y), 0.5)[0], y), (x1, y)], 1.6, color, 1.0, "lens", 0.2)
    if mark:
        eng.sc.dot(xm, y, 4.0, CRIMSON)


def slim_header(eng, y0, x0=40, x1=1040, rise=58):
    """Тонкая килевидная арка со шпилем вместо тяжёлой шапки. Возвращает y нижней кромки."""
    sc = eng.sc
    w = x1 - x0
    xm = (x0 + x1) / 2
    yb = y0 + rise + 14
    half = [(0.0, 0.0), (0.03, -0.3), (0.16, -0.58), (0.32, -0.78), (0.44, -0.9), (0.495, -0.985)]
    for sg in (-1, 1):
        pts = [((x0 + 6 + (xm - x0 - 6) * 2 * px) if sg < 0 else (x1 - 6 - (x1 - 6 - xm) * 2 * px), yb + py * rise) for px, py in half]
        cl = resample(catmull(pts, 8), 6.0)
        nr = normals(cl)
        A = [(x + nx * 7, y + ny * 7) for (x, y), (nx, ny) in zip(cl, nr)]
        B = [(x - nx * 7, y - ny * 7) for (x, y), (nx, ny) in zip(cl, nr)]
        sc.fill(eng.ragged(A + list(reversed(B)), amp=0.9, step=10, notch=0.05), CARMINE)
        eng.contour_hatch([lerp(a, b, 0.5) for a, b in zip(A, B)], B, 2, BLACK, w=(0.8, 1.4), cut=(0.05, 0.3))
        eng.burin([(x + nx * 15, y + ny * 15) for (x, y), (nx, ny) in zip(cl, nr)], 1.2, CRIMSON, 0.9, "blunt", 0.2)
        sc.dot(pts[0][0], yb + 2, 5, CRIMSON)
    apex = (xm, yb - rise)
    sp = [(apex[0], apex[1] - 26), (apex[0] + 7, apex[1] - 2), (apex[0] - 7, apex[1] - 2)]
    sc.fill(sp, CRIMSON, smooth=False)
    return yb + 8
