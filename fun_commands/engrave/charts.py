"""Графики-гравюры: обелиски-стелы (столбцы), астролябия (круг по часам), клинки (доли), ромбы-камни (день × час)."""
import math

from fun_commands.engrave import sigils
from fun_commands.engrave.core import BLACK, BLOOD, CARMINE, CRIMSON, SEAL, catmull, lerp, resample
from fun_commands.engrave.sigils import arc_pts


def obelisk(eng, xc, w, base_y, h, hot=False, lite=False, glyph_seed=0):
    """Резная стела вместо столбца: скошенная вершина, левая грань светлее правой, вертикальная штриховка тени,
    руны и пояса внутри, трещины и сколы по контуру. Возвращает (x_верха, y_верха)."""
    sc, r = eng.sc, eng.rng
    h = max(h, 10.0)
    pyr = min(h * 0.45, w * 0.8)
    bw = w / 2
    skew = w * 0.14
    base_h = min(9.0, h * 0.18)
    bl, br = (xc - bw * 1.08, base_y), (xc + bw * 1.08, base_y)
    sl, sr = (xc - bw * 0.9, base_y - base_h), (xc + bw * 0.9, base_y - base_h)
    tl, tr = (xc - bw * 0.82, base_y - h + pyr), (xc + bw * 0.82, base_y - h + pyr)
    apex = (xc + skew, base_y - h)
    body = [bl, (xc - bw * 1.08, base_y - base_h), tl, apex, tr, (xc + bw * 1.08, base_y - base_h), br]
    main = BLOOD if hot else CARMINE
    light_c = BLOOD if hot else CRIMSON
    sc.fill(eng.ragged(body, amp=max(0.9, w * 0.03), step=9, notch=0.12), main, smooth=False)
    # левая грань светлее
    ridge_x = xc + skew * 0.6
    left = [(xc - bw * 0.88, base_y - base_h), tl, apex, (ridge_x, base_y - base_h)]
    sc.fill(eng.ragged(left, amp=max(0.8, w * 0.02), step=8, notch=0.1), light_c, 0.95 if not hot else 1.0, smooth=False)
    # правая грань: вертикальная штриховка тени, граница рваная
    right = [(ridge_x, base_y - base_h), apex, tr, (xc + bw * 0.9, base_y - base_h)]
    nR = max(4, int(w / (2.6 if not lite else 4.5)))
    A = [(ridge_x + (apex[0] - ridge_x) * (1 - i / 10) * 0, base_y - base_h - i * (h - base_h) / 10) for i in range(11)]
    Bx = [(xc + bw * 0.9 - (bw * 0.9 - bw * 0.82) * min(1.0, i / 6), base_y - base_h - i * (h - base_h) / 10) for i in range(11)]
    Aa = [(ridge_x + (apex[0] - ridge_x) * max(0.0, (i - 5) / 5) , y) for i, (_, y) in enumerate(A)]
    eng.contour_hatch(Aa, Bx, nR, BLACK, w=(0.9, 2.0), cut=(0.0, 0.25), bias=0.8, op=0.95)
    eng.jagged_shadow(body, light=(-1.0, -0.15), depth=w * 0.32, step=8, drops=0 if lite else 5, chips=0 if lite else 5,
                      thresh=0.3)
    # пояса и руны на левой грани
    top_free = base_y - h + pyr
    if h > 46 and not lite:
        yy = base_y - base_h - 26
        k = 0
        while yy > top_free + 14:
            eng.stroke_between((xc - bw * 0.78, yy), (ridge_x - 2, yy), 1.3, BLACK, 0.9, 0.0, "blunt", 0.3)
            if w >= 34 and yy - 24 > top_free:
                sigils.rune(eng, (xc - bw * 0.78 + ridge_x) / 2, yy - 13, 15, BLACK, 1.5, 0.9)
            yy -= 26 + (glyph_seed + k) % 3 * 6
            k += 1
    # линии граней и вершины
    eng.carved_line([(ridge_x, base_y - base_h), (ridge_x + (apex[0] - ridge_x) * 0.0, base_y - h + pyr * 0.1), apex], BLACK, 1.8, 0.9)
    eng.carved_line([tl, apex], BLACK, 1.4, 0.9)
    eng.carved_line([tl, (ridge_x, top_free + 4), tr], BLACK, 1.4, 0.9)
    if h > 40 and not lite:
        eng.crack(apex[0] - w * 0.1, apex[1] + pyr * 0.5, 1.6 + r.j(0.4), min(h * 0.35, 60), BLACK, 1.6)
    eng.chips_along(body, BLACK, 4 if lite else 9, size=(1.0, 2.4))
    # основание-постамент
    sc.fill(eng.ragged([bl, br, (xc + bw * 1.08, base_y - base_h), (xc - bw * 1.08, base_y - base_h)], amp=0.8, step=7), main, smooth=False)
    eng.stroke_between((xc - bw * 1.1, base_y - base_h), (xc + bw * 1.1, base_y - base_h), 1.6, BLACK, 1.0, 0.0, "blunt")
    return apex


def blade(eng, x0, x1, ymid, hh, frac, hot=False, color_main=None):
    """Клинок вместо полосы: остриё справа, жёлоб посередине, рваная кромка, диагональная насечка.
    Под ним тонкая борозда-дорожка на всю длину."""
    sc, r = eng.sc, eng.rng
    L = (x1 - x0)
    eng.carved_line([(x0, ymid), lerp((x0, ymid), (x1, ymid), 0.5), (x1, ymid)], CARMINE, 1.0, 0.7)
    xe = x0 + max(hh * 2.2, L * frac)
    xe = min(xe, x1)
    top = ymid - hh / 2
    bot = ymid + hh / 2
    tip = xe
    shaft = xe - hh * 1.2
    poly = [(x0, top + hh * 0.12), (shaft, top), (tip, ymid), (shaft, bot), (x0, bot - hh * 0.12)]
    col = BLOOD if hot else CRIMSON
    sc.fill(eng.ragged(poly, amp=0.9, step=7, notch=0.1), col, smooth=False)
    # жёлоб и фаски
    eng.stroke_between((x0 + 4, ymid), (tip - hh * 0.9, ymid), max(1.6, hh * 0.14), BLACK, 0.95, 0.0, "blunt", 0.3)
    low = [(x0, ymid + hh * 0.08), (shaft, ymid + hh * 0.08), (tip - 2, ymid + 0.5), (shaft, bot), (x0, bot - hh * 0.12)]
    eng.hatch_polygon(low, 62, 3.0, BLACK, w=(0.6, 1.3), skip=0.15, bow=0.5)
    eng.jagged_shadow(poly, light=(-0.3, -1.0), depth=hh * 0.5, step=6, drops=0, chips=2, thresh=0.3)
    eng.chips_along(poly, BLACK, max(2, int(L * frac / 60)), size=(1.0, 2.2))
    # гарда в начале
    sc.fill([(x0 - 3, top - 3), (x0 + 5, top - 1), (x0 + 5, bot + 1), (x0 - 3, bot + 3)], CARMINE, smooth=False)
    return xe


def astrolabe(eng, cx, cy, r_in, r_out, values, peak=None, hub_star=True, calm=False):
    """Средневековая астролябия: ступица со звездой, 24 штрихованных сектора (длина = число сообщений), тройные
    кольца, минутная и часовая шкала, алхимические знаки по окружности, готическая стрелка на пиковый час.
    Возвращает словарь радиусов: ring_text (где ставить цифры часов), outer (внешний радиус), peak_tip."""
    sc, r = eng.sc, eng.rng
    n = 24
    vmax = max(values) or 1
    if peak is None:
        peak = values.index(max(values))
    step = 2 * math.pi / n
    base = -math.pi / 2
    R_ticks = r_out + 8
    R_band0, R_band1 = r_out + 46, r_out + 86
    R_sym = R_band1 + 26
    R_end = R_sym + 24
    if calm:
        R_ticks = r_out + 3
        R_band0, R_band1 = r_out + 16, r_out + 66
        R_sym = R_band1
        R_end = R_band1 + 6
    # круговые подложки
    sc.fill([(cx + math.cos(a / 60 * 6.283) * (R_end + 8), cy + math.sin(a / 60 * 6.283) * (R_end + 8)) for a in range(60)], BLACK)
    ring_list = [(R_end, 2.2, CRIMSON), (R_band1, 1.6, CRIMSON), (R_band0, 2.0, CRIMSON), (r_out + 3, 1.4, CARMINE), (r_in - 2, 1.8, CRIMSON)] if calm else \
        [(R_end, 2.4, CRIMSON), (R_end - 7, 1.0, CARMINE), (R_band1, 1.8, CRIMSON), (R_band0, 2.6, CRIMSON), (R_band0 - 6, 1.0, CARMINE),
         (r_out + 3, 1.6, CRIMSON), (r_in - 2, 1.8, CRIMSON)] + ([(r_in * 0.55, 1.2, CARMINE)] if hub_star else [])
    for rr, w_, col in ring_list:
        sigils.ring(eng, cx, cy, rr, col, w_, 1.0, 4)
    # деления: 96 минутных, 24 часовых, 8 римских двойных
    for i in (range(0, 96, 4) if calm else range(96)):
        a = base + i * step / 4
        big = i % 4 == 0
        l1 = 16 if i % 12 == 0 else (11 if big else 5)
        if calm:
            l1 = 12 if i % 12 == 0 else 7
        eng.stroke_between((cx + math.cos(a) * R_ticks, cy + math.sin(a) * R_ticks),
                           (cx + math.cos(a) * (R_ticks + l1), cy + math.sin(a) * (R_ticks + l1)),
                           2.0 if i % 12 == 0 else 1.3, CRIMSON, 1.0, 0.0, "blunt", 0.1)
        if i % 12 == 0 and not calm:
            for d in (-0.015, 0.015):
                eng.stroke_between((cx + math.cos(a + d) * (R_ticks + 4), cy + math.sin(a + d) * (R_ticks + 4)),
                                   (cx + math.cos(a + d) * (R_ticks + 17), cy + math.sin(a + d) * (R_ticks + 17)), 1.0, CRIMSON, 0.9, 0.0, "blunt", 0.1)
    # части суток: штриховка кольца (ночь густо, день редко)
    parts = [(0, 6, 3.0, 40), (6, 12, 4.0, 90), (12, 18, 5.0, 130), (18, 24, 3.6, 60)]
    for h0, h1, gap, ang in ([] if calm else parts):
        a0, a1 = base + h0 * step + 0.012, base + h1 * step - 0.012
        A = arc_pts(cx, cy, R_band0 + 4, a0, a1, 30)
        B = arc_pts(cx, cy, R_band0 + 14, a0, a1, 30)
        cnt = int(abs(a1 - a0) * (R_band0 + 9) / gap)
        eng.ribs(A, B, max(1, int(30 / cnt * 3)), CARMINE, w=(0.8, 1.4), bow=(0, 0.5), cut=(0.0, 0.1))
    # алхимические знаки и руны на внешнем кольце
    for i in ([] if calm else range(24)):
        a = base + (i + 0.5) * step
        x, y = cx + math.cos(a) * R_sym, cy + math.sin(a) * R_sym
        if i % 2:
            sigils.rune(eng, x, y, 17, CARMINE, 1.4)
        else:
            sigils.glyph(eng, sigils.GLYPHS[(i // 2) % len(sigils.GLYPHS)], x, y, 7.5, CARMINE, 1.4)
    # спицы
    for h in ([] if calm else range(0, 24, 3)):
        a = base + h * step
        eng.carved_line([(cx + math.cos(a) * r_in * 0.55, cy + math.sin(a) * r_in * 0.55), (cx + math.cos(a) * r_in, cy + math.sin(a) * r_in)],
                        CARMINE, 1.2, 0.9, tick=0)
    # секторы-стрелы
    for h, v in enumerate(values):
        frac = v / vmax
        ro = r_in + (r_out - r_in) * (0.1 + 0.9 * frac) if v else r_in + 3
        a_c = base + (h + 0.5) * step
        hw = step * 0.42
        a0, a1 = a_c - hw, a_c + hw
        hot = h == peak and v > 0
        edge_in = arc_pts(cx, cy, r_in, a0, a1, 6)
        edge_out = arc_pts(cx, cy, ro, a0, a1, 6)
        poly = edge_in + list(reversed(edge_out))
        main = BLOOD if hot else (CRIMSON if frac > 0.55 else CARMINE)
        # остриё сектора: заострённый верх, рваный
        tip = (cx + math.cos(a_c) * (ro + (r_out - r_in) * 0.05), cy + math.sin(a_c) * (ro + (r_out - r_in) * 0.05))
        sector = edge_in + [edge_out[-1], tip, edge_out[0]][:3][::-1][::-1]
        sector = edge_in + [edge_out[-1], tip, edge_out[0]]
        sc.fill(eng.ragged(sector, amp=0.9, step=6, notch=0.08), main, smooth=False)
        # контурная штриховка: дуги по ширине сектора, радиальные линии по краю
        ncur = max(2, min(4, int((ro - r_in) / 14))) if calm else max(2, int((ro - r_in) / 6.5))
        for k in range(ncur):
            rr = r_in + 4 + (ro - r_in - 6) * (k + 0.5) / ncur
            a_s = a0 + hw * r.uniform(0.05, 0.5)
            a_e = a1 - hw * r.uniform(0.05, 0.4)
            eng.burin(arc_pts(cx, cy, rr, a_s, a_e, 7), r.uniform(0.7, 1.5), BLACK, 0.9, "lens", 0.3)
        A = arc_pts(cx, cy, r_in + 2, a_c, a1, 4)
        B = [(cx + math.cos(a_c + (a1 - a_c) * (1 - 0.0)) * rr, cy + math.sin(a_c + (a1 - a_c)) * rr) for rr in
             [r_in + 2 + (ro - r_in - 4) * i / 4 for i in range(5)]]
        for k in range(0 if calm else 4):                    # тень на правой половине: радиальные штрихи
            ang = a_c + hw * (0.25 + 0.2 * k)
            eng.stroke_between((cx + math.cos(ang) * (r_in + 3), cy + math.sin(ang) * (r_in + 3)),
                               (cx + math.cos(ang) * (ro - 2), cy + math.sin(ang) * (ro - 2)), 1.1, BLACK, 0.85, 0.0, "lens", 0.2)
        if not calm:
            eng.jagged_shadow(sector, light=(math.cos(a_c + 1.57) * -1, math.sin(a_c + 1.57) * -1), depth=(ro - r_in) * 0.16, step=6,
                              drops=0, chips=1, thresh=0.5)
        # граница сектора: тонкие радиальные резы
        for ang in (() if calm else (a0, a1)):
            eng.stroke_between((cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in), (cx + math.cos(ang) * (r_out + 3), cy + math.sin(ang) * (r_out + 3)),
                               0.9, CARMINE, 0.55, 0.0, "blunt", 0.1)
    # ступица: звезда и кольца
    if hub_star:
        sigils.star(eng, cx, cy, r_in * 0.5, 8, 3, CRIMSON, 1.5)
        sigils.ring(eng, cx, cy, r_in * 0.33, CRIMSON, 1.6, 1.0, 3)
    # готическая стрелка на пик
    a = base + (peak + 0.5) * step
    tipr = r_out + (10 if calm else 38)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    shaft0 = r_in * (0.26 if hub_star else 0.66)
    shaft1 = tipr - 46
    shaft = [(cx + ux * shaft0 + nx * 5, cy + uy * shaft0 + ny * 5), (cx + ux * shaft1 + nx * 3, cy + uy * shaft1 + ny * 3),
             (cx + ux * shaft1 - nx * 3, cy + uy * shaft1 - ny * 3), (cx + ux * shaft0 - nx * 5, cy + uy * shaft0 - ny * 5)]
    sc.fill(shaft, BLACK, smooth=False)
    head = [(cx + ux * tipr, cy + uy * tipr), (cx + ux * (tipr - 30) + nx * 15, cy + uy * (tipr - 30) + ny * 15),
            (cx + ux * (tipr - 22) + nx * 4, cy + uy * (tipr - 22) + ny * 4), (cx + ux * (tipr - 22) - nx * 4, cy + uy * (tipr - 22) - ny * 4),
            (cx + ux * (tipr - 30) - nx * 15, cy + uy * (tipr - 30) - ny * 15)]
    sc.fill([(cx + ux * (shaft0) + nx * 3.2, cy + uy * (shaft0) + ny * 3.2), (cx + ux * shaft1 + nx * 2.4, cy + uy * shaft1 + ny * 2.4),
             (cx + ux * shaft1 - nx * 2.4, cy + uy * shaft1 - ny * 2.4), (cx + ux * (shaft0) - nx * 3.2, cy + uy * (shaft0) - ny * 3.2)], BLOOD, smooth=False)
    sc.fill([(cx + ux * (shaft1 - 4), cy + uy * (shaft1 - 4)), (cx + ux * (tipr - 30) + nx * 17, cy + uy * (tipr - 30) + ny * 17),
             (cx + ux * (tipr + 3), cy + uy * (tipr + 3)), (cx + ux * (tipr - 30) - nx * 17, cy + uy * (tipr - 30) - ny * 17)], BLACK, smooth=False)
    sc.fill(head, BLOOD, smooth=False)
    eng.hatch_polygon(head, math.degrees(a) + 90, 3.4, BLACK, w=(0.6, 1.2), skip=0.25)
    for k in range(0 if calm else 4):                        # оперение у ступицы и зубцы на древке
        t = shaft0 + 14 + k * 11
        for sg in (-1, 1):
            eng.stroke_between((cx + ux * t, cy + uy * t), (cx + ux * (t + 12) + nx * sg * 11, cy + uy * (t + 12) + ny * sg * 11), 1.8, BLOOD, 1.0, 0.0, "ramp", 0.2)
    for k in range(0 if calm else 6):
        t = shaft0 + 30 + k * (shaft1 - shaft0 - 36) / 6
        eng.stroke_between((cx + ux * t + nx * 4, cy + uy * t + ny * 4), (cx + ux * t - nx * 4, cy + uy * t - ny * 4), 1.0, BLACK, 0.9, 0.0, "blunt", 0.1)
    return {"ring_text": (R_band0 + R_band1) / 2, "outer": R_end, "peak_tip": (cx + ux * tipr, cy + uy * tipr), "band": (R_band0, R_band1)}


def lozenge_wall(eng, x0, y0, px, py, grid, peak_d, peak_h):
    """Стена «день × час»: ячейка это камень-ромб с резьбой. Чем больше сообщений, тем крупнее ромб и гуще штриховка;
    пиковый камень кроваво-алый."""
    sc, r = eng.sc, eng.rng
    biggest = max(max(row) for row in grid) or 1
    for d, row in enumerate(grid):
        for h, v in enumerate(row):
            cx, cy = x0 + (h + 0.5) * px, y0 + (d + 0.5) * py
            f = (v / biggest) ** 0.5 if v else 0.0
            hot = d == peak_d and h == peak_h and v
            if not v:
                sc.dot(cx, cy, 1.6, CARMINE, 0.8)
                continue
            hh = 4.0 + f * (py * 0.44)
            hw = hh * 0.78
            dia = [(cx, cy - hh), (cx + hw, cy), (cx, cy + hh), (cx - hw, cy)]
            col = BLOOD if hot else (CRIMSON if f > 0.45 else CARMINE)
            sc.fill(dia, col, smooth=False)
            if hh > 6:
                sc.fill([(cx, cy - hh), (cx + hw, cy), (cx, cy + hh), (cx + hw * 0.1, cy)], BLACK, 0.55, smooth=False)
            if hh > 99:
                for k in range(int(hh / 3.5)):
                    yy = cy - hh * 0.6 + k * 3.6
                    eng.stroke_between((cx - hw * 0.35, yy + hw * 0.35), (cx + hw * 0.35, yy - hw * 0.1), 0.8, BLACK, 0.7, 0.0, "blunt", 0.1)
    return y0 + len(grid) * py


def bar(eng, x0, x1, ymid, h, frac, hot=False):
    """Чистая полоса-клинок: тонкая дорожка на всю длину, поверх заливка с остриём и одной бороздой."""
    sc = eng.sc
    eng.burin([(x0, ymid), ((x0 + x1) / 2, ymid), (x1, ymid)], 1.6, CARMINE, 0.9, "blunt", 0.2)
    xe = min(x1, x0 + max(h * 2.4, (x1 - x0) * frac))
    poly = [(x0, ymid - h / 2), (xe - h * 0.9, ymid - h / 2), (xe, ymid), (xe - h * 0.9, ymid + h / 2), (x0, ymid + h / 2)]
    sc.fill(eng.ragged(poly, amp=0.6, step=12, notch=0.04), BLOOD if hot else CRIMSON, smooth=False)
    eng.stroke_between((x0 + 3, ymid + h * 0.16), (xe - h * 1.1, ymid + h * 0.16), 1.3, BLACK, 0.75, 0.0, "blunt", 0.1)
    return xe
