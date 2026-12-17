# -*- coding: utf-8 -*-
"""Тепловая карта слов для «/слова неделя|месяц|вся».

Площадь плитки равна числу упоминаний слова, поэтому сразу видно, что занимает чат. В плитке слово в кружке,
под ним сколько раз оно сказано, ниже три человека, говорившие его чаще всех: аватарка, имя и число раз.
Картинка 1080 пикселей в ширину, крупный сглаженный текст. Данные те же, что у остальных картинок статистики
(`chat_stats._top_all_sync`), текст сообщений не хранится.
"""
import time

from fun_commands import chat_stats as cs

W = 1080
M = 24                       # поля
HEAD_H = 250
FOOT_H = 120
GAP = 5                      # щель между плитками
MIN_SHARE = 0.7              # самая маленькая плитка не меньше 70% средней, иначе в ней ничего не разобрать
SS = 3                       # во сколько раз перерисовывается форма для гладких краёв

BG_TOP, BG_BOTTOM = (10, 4, 8), (34, 8, 16)
CREAM = (244, 214, 170)
INK = (20, 4, 10)
SALMON = (255, 150, 120)
MUTED = (214, 140, 130)
# (заливка, цвет текста): от тёмного к яркому
LEVELS = [
    ((92, 14, 30), CREAM),
    ((136, 20, 40), CREAM),
    ((184, 30, 52), CREAM),
    ((226, 70, 78), INK),
    ((246, 130, 112), INK),
]
TOP_LEVEL = ((244, 214, 170), INK)
PERIODS = {"неделя": "7 дней", "месяц": "30 дней", "вся": "всё время"}


# ───────────────────────── раскладка ─────────────────────────

def squarify(values, x, y, w, h):
    """Плитки «квадратизированной» карты: значения по убыванию, на выходе (x, y, w, h) для каждого."""
    total = float(sum(values)) or 1.0
    areas = [v * w * h / total for v in values]
    rects, i = [], 0

    def worst(row, side):
        s = sum(row)
        return max(side * side * max(row) / (s * s), s * s / (side * side * min(row)))

    while i < len(areas):
        side = min(w, h)
        row, j = [areas[i]], i + 1
        while j < len(areas) and worst(row + [areas[j]], side) <= worst(row, side):
            row.append(areas[j])
            j += 1
        s = sum(row)
        if w >= h:                       # столбец слева
            cw, cy = s / h, y
            for a in row:
                rects.append((x, cy, cw, a / cw))
                cy += a / cw
            x, w = x + cw, w - cw
        else:                            # ряд сверху
            rh, cx = s / w, x
            for a in row:
                rects.append((cx, y, a / rh, rh))
                cx += a / rh
            y, h = y + rh, h - rh
        i = j
    return rects


def layout(values, x, y, w, h):
    """Целочисленные плитки (x0, y0, x1, y1), без щелей между собой."""
    if not values:
        return []
    floor = MIN_SHARE * sum(values) / len(values)
    weights = [max(v, floor, 1) for v in values]
    return [(round(rx), round(ry), round(rx + rw), round(ry + rh))
            for rx, ry, rw, rh in squarify(weights, x, y, w, h)]


def _level(value, biggest, rank):
    if rank == 0:
        return TOP_LEVEL
    return LEVELS[min(len(LEVELS) - 1, int(((value / biggest) ** 0.55) * len(LEVELS)))]


# ───────────────────────── рисование ─────────────────────────

def _fit(d, text, max_w, size, min_size, bold=True):
    text = cs._clean(text) or "?"
    s = size
    while s > min_size and d.textlength(text, font=cs._font(s, bold)) > max_w:
        s -= 2
    f = cs._font(s, bold)
    if d.textlength(text, font=f) > max_w:
        while len(text) > 1 and d.textlength(text + "…", font=f) > max_w:
            text = text[:-1]
        text += "…"
    return text, f


def _center_text(d, cx, cy, text, font, fill):
    box = d.textbbox((0, 0), text, font=font)
    d.text((cx - (box[0] + box[2]) / 2, cy - (box[1] + box[3]) / 2), text, font=font, fill=fill)


def _shape(im, box, fill, kind="round", radius=20, outline=None, width=0):
    """Гладкая фигура: рисуется в SS раз крупнее и уменьшается, края без «лесенки»."""
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    layer = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    rect = (0, 0, w * SS - 1, h * SS - 1)
    if kind == "ellipse":
        ld.ellipse(rect, fill=fill, outline=outline, width=width * SS)
    else:
        ld.rounded_rectangle(rect, radius=radius * SS, fill=fill, outline=outline, width=width * SS)
    im.alpha_composite(layer.resize((w, h), Image.LANCZOS), (x0, y0))


def _avatar(im, x, y, dia, photos, name, uid, ring=None):
    if ring:
        _shape(im, (x - 3, y - 3, x + dia + 3, y + dia + 3), ring, "ellipse")
    im.alpha_composite(cs._avatar_image(photos.get(uid), name, uid, dia), (x, y))


def _word_tile(im, d, rect, word, total, leaders, lvl, rank, share, photos):
    a, b, c, e = rect
    w, h = c - a, e - b
    fill, textc = lvl
    compact = h < 190
    top = b + (50 if compact else 58)
    avail = e - 14 - top
    count_h = 40 if compact else 52
    flat = avail < 44 + 8 + count_h                 # совсем низкая плитка: слово и число в одну строку
    tag = f"#{rank + 1}"
    tf = cs._font(24, True)
    tw = int(d.textlength(tag, font=tf))
    _shape(im, (a + 12, b + 12, a + 12 + tw + 20, b + 12 + 36), INK, radius=18)
    d.text((a + 22, b + 15), tag, font=tf, fill=CREAM)
    if share and w >= 230 and not flat:
        st = f"{share}%"
        sf = cs._font(28, True)
        d.text((c - 16 - d.textlength(st, font=sf), b + 14), st, font=sf, fill=textc)
    clean = cs._clean(word) or "?"

    if flat:
        x0, x1 = a + 12 + tw + 20 + 14, c - 14
        cf = cs._font(34, True)
        num = "×" + cs._num(total)
        nw = d.textlength(num, font=cf)
        oh = max(40, min(64, h - 28))
        need = int(d.textlength(clean, font=cs._font(26, True)) / 0.84) + 20
        ow = max(oh, min(x1 - x0 - nw - 14, need))
        cy = b + h / 2
        _shape(im, (x0, cy - oh / 2, x0 + ow, cy + oh / 2), INK, "ellipse", outline=CREAM, width=3)
        t, f = _fit(d, word, ow * 0.84, 34, 22)
        _center_text(d, x0 + ow / 2, cy, t, f, CREAM)
        _center_text(d, x0 + ow + 14 + nw / 2, cy, num, cf, textc)
        return

    row_h = 62
    rows = min(3, len(leaders))
    while True:
        dia = min(w - 36, avail - count_h - 14 - rows * row_h, 300)
        if dia >= 80 or rows == 0:
            break
        rows -= 1
    dia = max(44, dia)
    stack = dia + 8 + count_h + (10 + rows * row_h if rows else 0)
    y = top + max(0, (avail - stack) // 2)
    cx = a + w // 2

    need = int(d.textlength(clean, font=cs._font(26, True)) / 0.84) + 20
    cw = max(dia, min(w - 24, need))             # длинное слово: кружок вытягивается в овал
    _shape(im, (cx - cw // 2, y, cx - cw // 2 + cw, y + dia), INK, "ellipse", outline=CREAM, width=3)
    t, f = _fit(d, word, cw * 0.84, min(64, max(26, int(dia * 0.36))), 22)
    _center_text(d, cx, y + dia / 2, t, f, CREAM)
    y += dia + 8
    t, f = _fit(d, "×" + cs._num(total), w - 30, 34 if compact else 46, 28)
    _center_text(d, cx, y + count_h / 2 - 2, t, f, textc)
    y += count_h + 10

    nf = cs._font(28, True)
    for uid, name, n in leaders[:rows]:
        _shape(im, (a + 12, y, c - 12, y + row_h - 6), INK, radius=16)
        ad = row_h - 16
        _avatar(im, a + 18, y + 5, ad, photos, name, uid)
        cnt = cs._num(n)
        cwid = d.textlength(cnt, font=nf)
        d.text((c - 22 - cwid, y + (row_h - 6 - 34) // 2), cnt, font=nf, fill=SALMON)
        nx = a + 18 + ad + 12
        room = c - 22 - cwid - 12 - nx
        if room >= 70:
            t, f = _fit(d, name, room, 28, 22)
            d.text((nx, y + (row_h - 6 - 34) // 2), t, font=f, fill=CREAM)
        y += row_h


def _header(im, d, period, data, days):
    d.text((M + 6, 34), "Топ слов", font=cs._font(84, True), fill=CREAM)
    pf = cs._font(34, True)
    tag = PERIODS[period]
    tw = d.textlength(tag, font=pf)
    _shape(im, (W - M - tw - 44, 52, W - M, 52 + 62), CREAM, radius=31)
    _center_text(d, W - M - tw / 2 - 22, 52 + 31, tag, pf, INK)
    d.text((M + 6, 144), cs._period(data["since"]), font=cs._font(30), fill=MUTED)
    facts = (f"слов {cs._num(data['word_total'])}  ·  разных {cs._num(data['word_unique'])}  ·  "
             f"в сутки {cs._num(round(data['word_total'] / days))}")
    t, f = _fit(d, facts, W - 2 * M - 40, 34, 24)
    _shape(im, (M, 188, W - M, 188 + 52), (50, 10, 22), radius=26)
    _center_text(d, W / 2, 188 + 26, t, f, CREAM)


def _footer(im, d, y0):
    f = cs._font(28)
    d.text((M + 6, y0 + 6), "меньше", font=f, fill=MUTED)
    x = M + 6 + d.textlength("меньше", font=f) + 18
    for fill, _ in LEVELS + [TOP_LEVEL]:
        _shape(im, (x, y0 + 10, x + 44, y0 + 40), fill, radius=8)
        x += 52
    d.text((x + 8, y0 + 6), "больше", font=f, fill=MUTED)
    d.text((M + 6, y0 + 60), "площадь плитки — сколько раз сказано слово", font=cs._font(28), fill=MUTED)


def render_heat(data, photos, kind="words", period="месяц"):
    """PNG-байты тепловой карты слов. period: неделя, месяц или вся."""
    from PIL import ImageDraw
    items = [(w, total, (data.get("leaders") or {}).get(w, [])) for w, _u, _n, total in data["words"]]
    values = [t for _, t, _ in items]
    whole = data.get("word_total") or sum(values)
    map_h = min(1800, 560 + 62 * len(items))
    height = HEAD_H + map_h + FOOT_H
    days = max(1, int((time.time() - data["since"]) // 86400) + 1)

    im = cs._gradient(W, height, BG_TOP, BG_BOTTOM).convert("RGBA")
    d = ImageDraw.Draw(im)
    _header(im, d, period, data, days)

    biggest = max(values, default=1) or 1
    for rank, (rect, item) in enumerate(zip(layout(values, M, HEAD_H, W - 2 * M, map_h), items)):
        a, b, c, e = rect
        inner = (a + GAP, b + GAP, c - GAP, e - GAP)
        if inner[2] - inner[0] < 130 or inner[3] - inner[1] < 80:
            continue
        lvl = _level(values[rank], biggest, rank)
        _shape(im, inner, lvl[0], radius=26)
        word, total, leaders = item
        share = round(values[rank] * 100 / whole) if whole else 0
        _word_tile(im, d, inner, word, total, leaders, lvl, rank, share, photos)
    _footer(im, d, HEAD_H + map_h + 14)
    return cs._to_png(im.convert("RGB"))
