"""Интерфейс карточки в SVG: шапка, плашки-наклейки, температура, дуга солнца, карточки прогноза, лента.

Текст рисуется в SVG (stroke-linejoin round + paint-order stroke), плашки — слегка кривые <path> со смещённой тенью и
заклёпками. Все тексты и цвета приходят готовыми в spec, отсюда только рисование.
"""
import math

from .characters import draw_drop, draw_hero
from .landscape import W_, H_
from .svgkit import (INK, WHITE, Frame, Pen, blob, dots_d, fit_size, lerp, n, panel_path, smooth, sticker, text_width, wrap)


def _hz(doc, y0, y1):
    """Предупреждающая лента: жёлто-чёрные полосы."""
    hgt = y1 - y0
    doc.path(Pen().m(0, y0).l(W_, y0).l(W_, y1).l(0, y1).z().d(), fill=(255, 204, 0))
    stripes = Pen()
    for x in range(-hgt, W_ + hgt, 44):
        stripes.m(x, y1).l(x + 22, y1).l(x + 22 + hgt, y0).l(x + hgt, y0).z()
    doc.clipped(Pen().m(0, y0).l(W_, y0).l(W_, y1).l(0, y1).z().d(), lambda: doc.path(stripes.d(), fill=INK))
    for y in (y0, y1):
        doc.path(Pen().m(-4, y).l(W_ + 4, y).d(), stroke=INK, sw=5, cap="butt")


def _text_in(doc, fr, lx, ly, s, size, **kw):
    """Текст внутри повёрнутой плашки: позиция через Frame, угол — самого кадра."""
    X, Y = fr(lx, ly)
    doc.text(X, Y, s, size * fr.s, angle=fr.angle, **kw)


def _sun_marker(doc, mx, my, body, glow_only=False):
    r = 19
    if body == "sun":
        if not glow_only:
            rays = Pen()
            for i in range(8):
                a = math.radians(i * 45)
                rays.m(mx + math.cos(a) * r * 1.2, my + math.sin(a) * r * 1.2).l(mx + math.cos(a) * r * 1.65, my + math.sin(a) * r * 1.65)
            doc.path(rays.d(), stroke=INK, sw=5)
        disc = blob(mx, my, r, r, pts=8)
        if glow_only:
            doc.path(disc, fill=(255, 222, 64))
        else:
            doc.toon(disc, (255, 222, 64), shade=(255, 176, 44), light=(255, 246, 170), o=2.6, sd=4)
    else:
        from .characters import crescent_d
        d = crescent_d(mx, my, r * 1.05, Frame())
        if glow_only:
            doc.path(d, fill=(255, 238, 140))
        else:
            doc.toon(d, (255, 238, 140), shade=(240, 196, 92), o=2.6, sd=3)


def sun_marker_glow(doc, spec):
    """Маркер солнца/луны на дуге для слоя свечения."""
    x0, x1, yb, hgt = 392, 688, 1136, 54
    frac = spec["frac"]
    _sun_marker(doc, x0 + (x1 - x0) * frac, yb - hgt * math.sin(math.pi * frac), spec["body"], glow_only=True)


def _forecast_card(doc, rnd, spec, card, cx, cy, ang, th, night, snow):
    sc = 0.94
    fr = Frame(cx, cy, sc, ang)
    L = lambda x, y: fr(x - 150, y - 195)                      # локальные координаты карточки 300 × 390
    cat = card["cat"]
    T = lambda lx, ly, *a, **k: _text_in(doc, fr, lx - 150, ly - 195, *a, **k)      # текст в локальных координатах карточки

    def box(x0, y0, x1, y1, r, wob=1.0):
        return panel_path(x0 - 150, y0 - 195, x1 - x0, y1 - y0, rnd, r=r, wob=wob, fr=fr)
    shadow_d = box(0, 0, 300, 390, 14)
    doc.path(shadow_d, fill=INK, stroke=INK, sw=4, transform=f"translate({n(14 * sc)},{n(16 * sc)})")
    doc.path(shadow_d, fill=INK, stroke=INK, sw=4)
    doc.path(box(6, 6, 294, 384, 11), fill=th["frame"])
    doc.path(box(18, 18, 282, 372, 8), fill=INK)
    body_d = box(23, 23, 277, 367, 6, wob=0.4)
    tc, bc = spec["day_sky"][cat]

    def painted():
        for i in range(6):
            pts = [L(x, 23 + 344 * i / 6 + (8 if i else 0) * math.sin(x / 40 + i)) for x in range(10, 300, 20)]
            pts = [L(0, 23 + 344 * i / 6)] + pts + [L(310, 23 + 344 * i / 6)]
            d = smooth(pts, closed=False) + "L" + "L".join(f"{n(px)},{n(py)}" for px, py in (L(310, 400), L(-10, 400))) + "Z"
            doc.path(d, fill=lerp(tc, bc, i / 5))
        doc.path(dots_d(body_d, 16.0, rmax=5.2, max_dots=150), fill=WHITE, opacity=0.24)          # комикс-растр, крупнее к низу-справа
        if night:
            doc.path(body_d, fill=(14, 16, 60), opacity=0.4)
    doc.clipped(body_d, painted)
    if snow:                                                             # снежная шапка
        pts = [L(8 + i * 10, 22 + 9 * math.sin(i * 0.9) + (6 if i % 4 == 0 else 0)) for i in range(29)]
        d = smooth(pts, closed=False) + f"L{n(L(292, -6)[0])},{n(L(292, -6)[1])}L{n(L(8, -6)[0])},{n(L(8, -6)[1])}Z"
        doc.path(d, fill=WHITE, stroke=INK, sw=4)

    # плашка с днём недели: загнутые концы ленты за карточкой
    tail_col = lerp(spec["accents"][cat], INK, 0.38)
    for sx in (-1, 1):
        x0, x1 = (30, 48) if sx < 0 else (252, 270)
        notch = x0 + 8 if sx < 0 else x1 - 8
        d = Pen(fr).m(*(x0 - 150, 14 - 195)).l(x1 - 150, 14 - 195).l(x1 - 150, 64 - 195).l(x0 - 150, 64 - 195)
        d = d.q(notch - 150, 39 - 195, x0 - 150, 14 - 195) if sx < 0 else d
        doc.path(d.z().d() if sx < 0 else Pen(fr).m(x0 - 150, 14 - 195).l(x1 - 150, 14 - 195).q(notch - 150, 39 - 195, x1 - 150, 64 - 195).l(x0 - 150, 64 - 195).z().d(),
                 fill=tail_col, stroke=INK, sw=3.4)
    doc.path(box(36, -6, 264, 60, 6), fill=INK)
    doc.path(box(42, 0, 258, 54, 3), fill=spec["accents"][cat])
    nm = card["name"].upper()
    T(150, 28, nm, fit_size(nm, 200, 34, 18, 5), stroke=5)
    for ux, uy in ((11, 11), (289, 11), (11, 379), (289, 379)):
        px, py = L(ux, uy)
        doc.path(blob(px, py, 4.6, 4.6, pts=6), fill=(176, 182, 198), stroke=INK, sw=2)
    T(150, 84, card["date_txt"], 24, stroke=5)

    gx, gy = L(150, 236)
    doc.path(blob(gx, gy, 58 * sc, 9 * sc, pts=8, rot=ang), fill=INK, opacity=0.22)      # тень героя на «полу» карточки
    hx, hy = L(150, 180)
    draw_hero(cat, False, doc, None, Frame(hx, hy, 142 * sc, ang), rnd, small=True)
    for tx, ty, ta in ((22, 8, -38), (278, 8, 38)):                                       # полоски скотча по углам
        tf = Frame(*L(tx, ty), sc, ang + ta)
        tape = Pen(tf).m(-30, -11).l(30, -11).q(24, 0, 30, 11).l(-30, 11).q(-24, 0, -30, -11).z().d()
        doc.path(tape, fill=(255, 238, 160), stroke=INK, sw=2.6, opacity=0.92)
        doc.path(Pen(tf).m(-18, -11).l(-18, 11).m(0, -11).l(0, 11).m(18, -11).l(18, 11).d(), stroke=(240, 190, 90), sw=2.4, opacity=0.8)
    T(150, 266, card["desc"], fit_size(card["desc"], 236, 24, 15, 4), stroke=4)
    T(150, 305, card["hi"], 60, fill=card["hi_col"], stroke=8)

    doc.path(box(46, 330, 254, 366, 5), fill=INK)
    doc.path(box(51, 335, 249, 361, 2), fill=WHITE)
    if card["rain"] is not None:
        T(108, 348, card["lo"], 24, fill=INK, stroke=0)
        dx, dy = L(168, 350)
        draw_drop(doc, Frame(0, 0, 1.0), dx, dy, 6 * sc, 2)
        T(207, 348, f"{card['rain']}%", 24, fill=INK, stroke=0)
    else:
        T(150, 348, card["lo"], 24, fill=INK, stroke=0)


def draw_ui(doc, spec, rnd):
    """Рисует весь интерфейс на передний план. Возвращает данные для растрового довеска (позиция флага)."""
    th, acc = spec["th"], spec["acc"]
    out = {}

    # шапка: город
    city = spec["city"].upper()
    doc.text(W_ / 2, 112, city, fit_size(city, 940, 124, 56, 12), fill=WHITE, stroke=12, depth=14, angle=-2,
             depth_fill=lerp(acc, INK, 0.3))

    # плашка с датой и временем
    line = spec["line"]
    size = fit_size(line, 820, 38, 22)
    pw = text_width(line, size) + 70
    pill = Frame(W_ / 2, 218, 1.0, 1.5)
    sticker(doc, W_ / 2 - pw / 2, 218 - 31, pw, 62, WHITE, rnd, o=6, r=8, rivets=False, angle=1.5)
    doc.text(W_ / 2, 218, line, size, fill=INK, stroke=0, angle=1.5)

    # регион и флаг
    if spec["region"]:
        fwid = 78 if spec.get("cc") else 0
        rs = fit_size(spec["region"], 900 - fwid, 32, 20, 6)
        tw = text_width(spec["region"], rs, 6)
        left = W_ / 2 - (fwid + tw) / 2
        if fwid:
            out["flag"] = (left + 34, 282)
        doc.text(left + fwid + tw / 2, 280, spec["region"], rs, stroke=6)

    # правая колонка: фраза, «ощущается как»
    lines = wrap(spec["label"], 300, 44)[:2]
    sh = 46 + 56 * len(lines)
    top_y = 340
    scx, scy, sang = 860, top_y + sh / 2, -4
    sticker(doc, scx - 175, scy - sh / 2, 350, sh, acc, rnd, o=7, r=8, rivets=True, angle=sang)
    sfr = Frame(scx, scy, 1.0, sang)
    for i, ln in enumerate(lines):
        _text_in(doc, sfr, 0, -sh / 2 + 23 + 56 * i + 28, ln, fit_size(ln, 310, 44, 22, 5), stroke=6)

    tcx, tcy, tang = 850, top_y + sh + 22 + 52, 3
    sticker(doc, tcx - 165, tcy - 52, 330, 104, WHITE, rnd, o=7, r=8, rivets=False, angle=tang)
    tfr = Frame(tcx, tcy, 1.0, tang)
    px, py = tfr(-165 + 33, -52 + 53)
    string = Pen(tfr).m(-165 + 33, -52 + 53).q(-165 - 14, -52 + 58, -165 - 24, -52 + 30).q(-165 - 32, -52 + 2, -165 - 10, -52 - 4).q(-165 + 8, -52 - 8, -165 + 4, -52 + 12).d()
    doc.path(string, stroke=INK, sw=6.4)
    doc.path(string, stroke=(250, 226, 150), sw=3)
    doc.path(blob(px, py, 11, 11, pts=6), fill=INK)
    doc.path(blob(px, py, 11, 11, pts=6), stroke=(200, 205, 225), sw=2.6)
    _text_in(doc, tfr, 25, -52 + 28, "ощущается как", fit_size("ощущается как", 240, 26, 16, 0), fill=INK, stroke=0)
    _text_in(doc, tfr, 25, -52 + 72, spec["feels_txt"], 44, fill=spec["feels_col"], stroke=6)

    # огромная температура
    ts = fit_size(spec["temp_txt"], 880, 290, 160, 16)
    doc.text(W_ / 2, 838, spec["temp_txt"], ts, fill=spec["temp_col"], stroke=16, depth=22, angle=-2,
             depth_fill=lerp(spec["temp_col"], INK, 0.55))

    # восход / закат и дуга
    for cx, name, key, col, up in ((190, "восход", "sunrise", th["sunrise"], True), (890, "закат", "sunset", th["sunset"], False)):
        ang = -1.5 if up else 1.5
        sticker(doc, cx - 150, 1108 - 33, 300, 66, col, rnd, o=7, r=8, rivets=False, angle=ang)
        fr = Frame(cx, 1108, 1.0, ang)
        tri = (Pen(fr).m(-150 + 36, -33 + 22).q(-150 + 44, -33 + 32, -150 + 52, -33 + 44).l(-150 + 20, -33 + 44).z() if up else
               Pen(fr).m(-150 + 20, -33 + 22).l(-150 + 52, -33 + 22).q(-150 + 44, -33 + 33, -150 + 36, -33 + 44).z())
        doc.path(tri.d(), fill=INK)
        txt = f"{name} {spec[key]}"
        _text_in(doc, fr, 30, 1, txt, fit_size(txt, 214, 32, 20, 0), fill=INK, stroke=0)
    x0, x1, yb, hgt = 392, 688, 1136, 54
    for i in range(23):
        t = i / 22
        x, y = x0 + (x1 - x0) * t, yb - hgt * math.sin(math.pi * t)
        doc.path(blob(x, y, 5.2, 5.2, pts=6), fill=WHITE, stroke=INK, sw=2)
    frac = spec["frac"]
    _sun_marker(doc, x0 + (x1 - x0) * frac, yb - hgt * math.sin(math.pi * frac), spec["body"])

    # три карточки прогноза
    for i, card in enumerate(spec["cards"][:3]):
        _forecast_card(doc, rnd, spec, card, (190, 540, 890)[i], 1366, (-3.5, 1.2, 3.5)[i], th, spec["night"], spec["cat"] == "snow")

    _hz(doc, 0, 16)
    _hz(doc, H_ - 18, H_)
    doc.text(W_ / 2, 1562, "Погода: Open-Meteo.com", 24, stroke=5)
    return out
