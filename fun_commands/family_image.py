# -*- coding: utf-8 -*-
"""Рисует семейное древо картинкой (PNG) с помощью Pillow.

Вход: словарь graph
  focus     id участника, чьё древо рисуем
  title     заголовок
  people    {id: имя}
  level     {id: поколение}: предки отрицательные, потомки положительные
  parents   {ребёнок: [родители]} (только среди показанных людей)
  marriages [(a, b, кровосмесительный?)]

Для Termux: pkg install python-pillow
Шрифт берётся из папки fonts/ рядом с main.py (любой .ttf с кириллицей),
иначе из системных (на Android это Roboto).
"""

import glob
import io
import math
import os
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FONT_PATTERNS = [
    str(ROOT / "fonts" / "*.ttf"),
    str(ROOT / "fonts" / "*.otf"),
    "/system/fonts/Roboto-Regular.ttf",
    "/system/fonts/Roboto*Regular*.ttf",
    "/system/fonts/NotoSans-Regular.ttf",
    "/system/fonts/NotoSans*Regular*.ttf",
    "/system/fonts/DroidSans.ttf",
    "/system/fonts/Roboto*.ttf",
    os.path.expandvars("$PREFIX/share/fonts/**/DejaVuSans.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/**/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]

# Внешний вид
MARGIN = 40
TITLE_H = 84
BOX_H = 58
BOX_PAD = 22
BOX_MIN_W = 130
BOX_MAX_W = 270
SPOUSE_GAP = 60
UNIT_GAP = 40
ROW_GAP = 96
MAX_SIDE = 2600

BG = (251, 247, 239)
BOX_FILL = (255, 255, 255)
BOX_LINE = (201, 185, 154)
FOCUS_FILL = (255, 243, 196)
FOCUS_LINE = (224, 168, 0)
TEXT = (43, 43, 43)
MUTED = (122, 112, 94)
EDGE = (138, 127, 106)
HEART = (224, 66, 106)
DANGER = (211, 47, 47)

_font_path = None
_font_cache = {}


def _has_cyrillic(path):
    from PIL import ImageFont
    try:
        font = ImageFont.truetype(path, 24)
        return font.getmask("Яй").getbbox() is not None
    except Exception:
        return False


def find_font_path():
    global _font_path
    if _font_path:
        return _font_path
    for pattern in FONT_PATTERNS:
        for path in sorted(glob.glob(pattern, recursive=True)):
            if _has_cyrillic(path):
                _font_path = path
                return path
    return None


def get_font(size):
    from PIL import ImageFont
    font = _font_cache.get(size)
    if font is None:
        font = _font_cache[size] = ImageFont.truetype(find_font_path(), size)
    return font


def clean_name(name):
    """Оставляет буквы, цифры и знаки: эмодзи и «зальго» шрифт не нарисует."""
    out = []
    for ch in str(name or ""):
        cat = unicodedata.category(ch)
        if cat[0] in "LNP" or cat == "Zs":
            out.append(ch)
    text = " ".join("".join(out).split())
    return text or "Участник"


def fit_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…"


def heart_points(cx, cy, size):
    pts = []
    for i in range(48):
        t = 2 * math.pi * i / 48
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t)
              - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * size / 34, cy + y * size / 34))
    return pts


def draw_dashed(draw, p1, p2, color, width=3, dash=10, gap=7):
    x1, y1 = p1
    x2, y2 = p2
    length = math.hypot(x2 - x1, y2 - y1)
    if length == 0:
        return
    dx, dy = (x2 - x1) / length, (y2 - y1) / length
    pos = 0
    while pos < length:
        end = min(pos + dash, length)
        draw.line(
            [(x1 + dx * pos, y1 + dy * pos), (x1 + dx * end, y1 + dy * end)],
            fill=color, width=width,
        )
        pos += dash + gap


def draw_warning(draw, cx, cy, size, font):
    h = size
    draw.polygon(
        [(cx, cy - h * 0.55), (cx + h * 0.55, cy + h * 0.4), (cx - h * 0.55, cy + h * 0.4)],
        fill=DANGER,
    )
    draw.text((cx, cy + h * 0.1), "!", fill=(255, 255, 255), font=font, anchor="mm")


# ═══════════ Раскладка ═══════════

def build_layout(graph, box_w):
    people = graph["people"]
    level = graph["level"]
    parents = graph["parents"]

    # Блоки: пара на одном уровне рисуется вместе
    unit_of, units = {}, []
    for a, b, _inc in graph["marriages"]:
        if a in level and b in level and level[a] == level[b] \
                and a not in unit_of and b not in unit_of:
            unit_of[a] = unit_of[b] = len(units)
            units.append([a, b])
    for pid in people:
        if pid not in unit_of:
            unit_of[pid] = len(units)
            units.append([pid])

    ulevel = [level[u[0]] for u in units]
    levels = sorted(set(ulevel))
    rows = {lv: [i for i, l in enumerate(ulevel) if l == lv] for lv in levels}

    up = [set() for _ in units]
    down = [set() for _ in units]
    for child, plist in parents.items():
        if child not in unit_of:
            continue
        for parent in plist:
            if parent in unit_of and unit_of[parent] != unit_of[child]:
                up[unit_of[child]].add(unit_of[parent])
                down[unit_of[parent]].add(unit_of[child])

    width = [
        sum(box_w[p] for p in u) + SPOUSE_GAP * (len(u) - 1) for u in units
    ]

    # Семьи (если заданы) идут подряд и не перемешиваются
    group = graph.get("group") or {}

    def gkey(i):
        return group.get(units[i][0], 0)

    # Порядок в рядах: сначала по имени, затем несколько проходов по средним
    for lv in levels:
        rows[lv].sort(key=lambda i: (gkey(i), clean_name(people[units[i][0]]).lower()))

    def index_map():
        pos = {}
        for lv in levels:
            row = rows[lv]
            for k, i in enumerate(row):
                pos[i] = (k + 0.5) / len(row)
        return pos

    for _ in range(4):
        pos = index_map()
        for lv in levels[1:]:
            rows[lv].sort(key=lambda i: (gkey(i), (
                sum(pos[j] for j in up[i]) / len(up[i]) if up[i] else pos[i])))
            pos = index_map()
        for lv in reversed(levels[:-1]):
            rows[lv].sort(key=lambda i: (gkey(i), (
                sum(pos[j] for j in down[i]) / len(down[i]) if down[i] else pos[i])))
            pos = index_map()

    # Координаты: начальная упаковка и сглаживание по связям
    x = {}
    for lv in levels:
        cur = 0
        for i in rows[lv]:
            x[i] = cur + width[i] / 2
            cur += width[i] + UNIT_GAP
        total = cur - UNIT_GAP
        for i in rows[lv]:
            x[i] -= total / 2

    def place(lv, desired):
        row = rows[lv]
        new = {}
        prev = None
        for i in row:
            cx = desired[i]
            if prev is not None:
                cx = max(cx, new[prev] + (width[prev] + width[i]) / 2 + UNIT_GAP)
            new[i] = cx
            prev = i
        shift = sum(desired[i] - new[i] for i in row) / len(row)
        for i in row:
            x[i] = new[i] + shift

    for _ in range(14):
        for lv in levels[1:]:
            place(lv, {i: (sum(x[j] for j in up[i]) / len(up[i]) if up[i] else x[i])
                       for i in rows[lv]})
        for lv in reversed(levels[:-1]):
            place(lv, {i: (sum(x[j] for j in down[i]) / len(down[i]) if down[i] else x[i])
                       for i in rows[lv]})

    left = min(x[i] - width[i] / 2 for i in x)
    right = max(x[i] + width[i] / 2 for i in x)
    return units, unit_of, rows, levels, x, width, left, right


def build_png(graph, max_side=None):
    """PNG-байты с древом. Бросает исключение, если нельзя нарисовать."""
    from PIL import Image, ImageDraw

    if not find_font_path():
        raise RuntimeError(
            "нет шрифта с кириллицей: положи любой .ttf в папку fonts/"
        )

    names = {pid: clean_name(n) for pid, n in graph["people"].items()}
    graph = dict(graph, people=names)
    font = get_font(24)
    small = get_font(18)
    big = get_font(34)

    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    box_w, labels = {}, {}
    for pid, name in names.items():
        text = fit_text(probe, name, font, BOX_MAX_W - 2 * BOX_PAD)
        labels[pid] = text
        box_w[pid] = max(
            BOX_MIN_W, int(probe.textlength(text, font=font)) + 2 * BOX_PAD)

    units, unit_of, rows, levels, ux, uwidth, left, right = build_layout(graph, box_w)

    title = graph.get("title") or "Семейное древо"
    title_w = int(probe.textlength(title, font=big))
    content_w = max(right - left, title_w, 520)
    img_w = int(content_w + 2 * MARGIN)
    row_index = {lv: k for k, lv in enumerate(levels)}
    img_h = int(TITLE_H + len(levels) * BOX_H + (len(levels) - 1) * ROW_GAP + MARGIN + 50)

    offset_x = MARGIN + (content_w - (right - left)) / 2 - left

    # Положение каждой коробки
    box = {}      # id -> (cx, top)
    for lv in levels:
        top = TITLE_H + row_index[lv] * (BOX_H + ROW_GAP)
        for i in rows[lv]:
            cur = ux[i] - uwidth[i] / 2 + offset_x
            for pid in units[i]:
                box[pid] = (cur + box_w[pid] / 2, top)
                cur += box_w[pid] + SPOUSE_GAP

    img = Image.new("RGB", (img_w, img_h), BG)
    draw = ImageDraw.Draw(img)

    draw.text((img_w / 2, TITLE_H / 2 + 6), title, fill=TEXT, font=big, anchor="mm")

    marriage_of = {}
    for a, b, inc in graph["marriages"]:
        marriage_of[a] = (b, inc)
        marriage_of[b] = (a, inc)

    # Линии «родитель → ребёнок»
    for child, plist in graph["parents"].items():
        if child not in box:
            continue
        cx, ctop = box[child]
        sources = []
        shown = [p for p in plist if p in box]
        if (len(shown) == 2 and unit_of[shown[0]] == unit_of[shown[1]]
                and len(units[unit_of[shown[0]]]) == 2):
            a, b = shown
            (ax, atop), (bx, _bt) = box[a], box[b]
            sources.append(((ax + box_w[a] / 2 + bx - box_w[b] / 2) / 2,
                            atop + BOX_H / 2 + 14, atop + BOX_H))
        else:
            for p in shown:
                px, ptop = box[p]
                sources.append((px, ptop + BOX_H, ptop + BOX_H))
        for sx, sy, ybot in sources:
            ymid = ybot + ROW_GAP * 0.5
            draw.line([(sx, sy), (sx, ymid), (cx, ymid), (cx, ctop)],
                      fill=EDGE, width=3, joint="curve")

    # Брак между людьми из разных рядов: линия под коробками
    for a, b, inc in graph["marriages"]:
        if a in box and b in box and unit_of[a] != unit_of[b]:
            p1 = (box[a][0], box[a][1] + BOX_H / 2)
            p2 = (box[b][0], box[b][1] + BOX_H / 2)
            draw_dashed(draw, p1, p2, DANGER if inc else HEART, width=3)

    # Коробки
    for pid, (cx, top) in box.items():
        w = box_w[pid]
        focus = pid == graph["focus"]
        draw.rounded_rectangle(
            [cx - w / 2, top, cx + w / 2, top + BOX_H], radius=14,
            fill=FOCUS_FILL if focus else BOX_FILL,
            outline=FOCUS_LINE if focus else BOX_LINE,
            width=4 if focus else 2,
        )
        draw.text((cx, top + BOX_H / 2), labels[pid], fill=TEXT, font=font, anchor="mm")

    # Сердечки между супругами в одном ряду
    has_incest = has_marriage = False
    for a, b, inc in graph["marriages"]:
        has_marriage = True
        has_incest = has_incest or inc
        if a in box and b in box and unit_of[a] == unit_of[b]:
            left_id, right_id = sorted((a, b), key=lambda p: box[p][0])
            x1 = box[left_id][0] + box_w[left_id] / 2
            x2 = box[right_id][0] - box_w[right_id] / 2
            y = box[left_id][1] + BOX_H / 2
            color = DANGER if inc else HEART
            draw.line([(x1, y), (x2, y)], fill=color, width=3)
            draw.polygon(heart_points((x1 + x2) / 2, y - 1, 26), fill=color)
            if inc:
                draw_warning(draw, (x1 + x2) / 2, y - 34, 22, small)
        elif a in box and b in box:
            mx = (box[a][0] + box[b][0]) / 2
            my = (box[a][1] + box[b][1]) / 2 + BOX_H / 2
            draw.polygon(heart_points(mx, my, 24), fill=DANGER if inc else HEART)
            if inc:
                draw_warning(draw, mx, my - 30, 22, small)

    # Легенда
    ly = img_h - 30
    lx = MARGIN
    if has_marriage:
        draw.polygon(heart_points(lx + 10, ly, 20), fill=HEART)
        draw.text((lx + 28, ly), "брак", fill=MUTED, font=small, anchor="lm")
        lx += 110
    if has_incest:
        draw_warning(draw, lx + 10, ly, 18, get_font(14))
        draw.text((lx + 28, ly), "кровосмесительный брак", fill=MUTED, font=small, anchor="lm")

    longest = max(img.size)
    limit = max_side or MAX_SIDE
    if longest > limit:
        ratio = limit / longest
        img = img.resize((int(img.width * ratio), int(img.height * ratio)),
                         Image.LANCZOS)

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
