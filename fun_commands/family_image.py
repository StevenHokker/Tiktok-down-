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
Раскладка: поколения рядами, каждая связная семья считается отдельно и
укладывается полками (картинка получается компактной, а не километровой),
линии разных семей разного цвета и идут по разным «шинам».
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
BOX_H = 58             # высота коробки с именем в одну строку
BOX_H2 = 84            # высота, если какое-то имя пришлось переносить на 2 строки
BOX_PAD = 22
BOX_MIN_W = 130
BOX_MAX_W = 250
SPOUSE_GAP = 60
UNIT_GAP = 44
GAP_MIN = 84           # минимальный просвет между рядами
GAP_PAD = 34           # отступ от рядов до первой линии-шины
LANE_STEP = 16         # расстояние между шинами разных семей в одном просвете
SRC_STEP = 18          # разнос точек входа в коробку, если у ребёнка несколько линий
PANEL_PAD = 30         # поля вокруг каждой семьи, когда семей несколько
PANEL_GAP = 36         # расстояние между семьями
TARGET_RATIO = 1.7     # к какому соотношению ширина:высота стремится общая картинка
MAX_SIDE = 2600

BG = (251, 247, 239)
PANEL_FILL = (246, 240, 226)
PANEL_LINE = (226, 214, 190)
BOX_FILL = (255, 255, 255)
BOX_LINE = (201, 185, 154)
FOCUS_FILL = (255, 243, 196)
FOCUS_LINE = (224, 168, 0)
TEXT = (43, 43, 43)
MUTED = (122, 112, 94)
EDGE = (138, 127, 106)
HEART = (224, 66, 106)
DANGER = (211, 47, 47)

# Линии «родитель → ребёнок» у каждой семьи своего цвета: так видно, куда что идёт
EDGE_COLORS = [
    (176, 104, 74),
    (74, 117, 150),
    (98, 145, 88),
    (146, 96, 146),
    (190, 146, 52),
    (64, 138, 138),
    (168, 92, 110),
    (108, 108, 164),
]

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


def wrap_name(draw, text, font, max_width):
    """Имя в 1–2 строки: длинное переносится по словам, остаток обрезается «…»."""
    if draw.textlength(text, font=font) <= max_width:
        return [text]
    words = text.split()
    first = ""
    for k, word in enumerate(words):
        trial = (first + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_width:
            first = trial
            continue
        if first:
            rest = " ".join(words[k:])
            return [first, fit_text(draw, rest, font, max_width)]
        break
    # первое слово не влезло целиком: режем по буквам
    cut = text
    while len(cut) > 1 and draw.textlength(cut, font=font) > max_width:
        cut = cut[:-1]
    return [cut, fit_text(draw, text[len(cut):].strip() or "…", font, max_width)]


# ═══════════ Раскладка ═══════════

def _pav(z, w):
    """Неубывающая подгонка к z (метод PAV): минимум суммы w·(y − z)²."""
    blocks = []
    for zi, wi in zip(z, w):
        blocks.append([zi * wi, wi, 1])
        while len(blocks) > 1 and \
                blocks[-2][0] / blocks[-2][1] >= blocks[-1][0] / blocks[-1][1]:
            top = blocks.pop()
            blocks[-1][0] += top[0]
            blocks[-1][1] += top[1]
            blocks[-1][2] += top[2]
    out = []
    for s, wt, cnt in blocks:
        out.extend([s / wt] * cnt)
    return out


def split_families(graph):
    """Списки id: каждая связная семья (родство + браки) отдельно, крупные первыми."""
    people = graph["people"]
    root = {p: p for p in people}

    def find(p):
        while root[p] != p:
            root[p] = root[root[p]]
            p = root[p]
        return p

    for child, plist in graph["parents"].items():
        for parent in plist:
            if child in root and parent in root:
                root[find(child)] = find(parent)
    for a, b, _inc in graph["marriages"]:
        if a in root and b in root:
            root[find(a)] = find(b)

    families = {}
    for p in people:
        families.setdefault(find(p), []).append(p)
    return sorted(
        families.values(),
        key=lambda f: (-len(f), min(str(people[p]).lower() for p in f)),
    )


def layout_block(graph, ids, box_w, bh):
    """Раскладка одной семьи. Координаты локальные: (0, 0) — левый верхний угол."""
    people = graph["people"]
    parents = graph["parents"]
    ids = sorted(ids, key=lambda p: (str(people[p]).lower(), str(p)))
    idset = set(ids)

    levels = sorted({graph["level"][p] for p in ids})
    lvl = {p: levels.index(graph["level"][p]) for p in ids}
    nrows = len(levels)

    # Блоки: пара на одном уровне рисуется вместе
    unit_of, units = {}, []
    for a, b, _inc in graph["marriages"]:
        if a in idset and b in idset and lvl[a] == lvl[b] \
                and a not in unit_of and b not in unit_of:
            unit_of[a] = unit_of[b] = len(units)
            units.append([a, b])
    for p in ids:
        if p not in unit_of:
            unit_of[p] = len(units)
            units.append([p])
    n = len(units)
    urow = [lvl[u[0]] for u in units]
    width = [sum(box_w[p] for p in u) + SPOUSE_GAP * (len(u) - 1) for u in units]

    up = [set() for _ in range(n)]
    down = [set() for _ in range(n)]
    side = [set() for _ in range(n)]     # браки между блоками разных рядов
    for child, plist in parents.items():
        if child not in idset:
            continue
        for parent in plist:
            if parent in idset and unit_of[parent] != unit_of[child]:
                up[unit_of[child]].add(unit_of[parent])
                down[unit_of[parent]].add(unit_of[child])
    for a, b, _inc in graph["marriages"]:
        if a in idset and b in idset and unit_of[a] != unit_of[b]:
            side[unit_of[a]].add(unit_of[b])
            side[unit_of[b]].add(unit_of[a])

    rows = [[] for _ in range(nrows)]
    for i in range(n):
        rows[urow[i]].append(i)

    def name_key(i):
        return str(people[units[i][0]]).lower()

    # Начальная расстановка: подряд, дети под средним родителей
    ux = {}

    def pack_row(r):
        cur = 0.0
        for i in rows[r]:
            ux[i] = cur + width[i] / 2
            cur += width[i] + UNIT_GAP
        total = cur - UNIT_GAP
        for i in rows[r]:
            ux[i] -= total / 2

    rows[0].sort(key=name_key)
    pack_row(0)
    for r in range(1, nrows):
        def first_key(i):
            nb = [ux[j] for j in (up[i] | side[i]) if j in ux]
            return (sum(nb) / len(nb) if nb else 1e9, name_key(i))
        rows[r].sort(key=first_key)
        pack_row(r)

    def place(r, desired, weight):
        row = rows[r]
        off = [0.0]
        for k in range(1, len(row)):
            off.append(off[-1] + (width[row[k - 1]] + width[row[k]]) / 2 + UNIT_GAP)
        z = [desired[i] - off[k] for k, i in enumerate(row)]
        y = _pav(z, [weight[i] for i in row])
        for k, i in enumerate(row):
            ux[i] = y[k] + off[k]

    def sweep(r, kinds):
        desired, weight = {}, {}
        for i in rows[r]:
            nb = [ux[j] for kind in kinds for j in kind[i]]
            if nb:
                desired[i] = sum(nb) / len(nb)
                weight[i] = len(nb)
            else:
                desired[i] = ux[i]
                weight[i] = 0.2
        rows[r].sort(key=lambda i: (desired[i], ux[i]))
        place(r, desired, weight)

    def crossings():
        total = 0
        for r in range(nrows - 1):
            pos = {i: k for k, i in enumerate(rows[r + 1])}
            edges = [(k, pos[j]) for k, i in enumerate(rows[r])
                     for j in down[i] if urow[j] == r + 1]
            for a in range(len(edges)):
                for b in range(a + 1, len(edges)):
                    if (edges[a][0] - edges[b][0]) * (edges[a][1] - edges[b][1]) < 0:
                        total += 1
        return total

    def stretch():
        return sum(abs(ux[i] - ux[j]) for i in range(n) for j in (down[i] | side[i]))

    best = None
    for _ in range(16):
        for r in range(1, nrows):
            sweep(r, (up, side))
        for r in range(nrows - 2, -1, -1):
            sweep(r, (down, side))
        score = crossings() * 100000 + stretch()
        if best is None or score < best[0] - 1e-6:
            best = (score, [list(r) for r in rows], dict(ux))
    _score, rows, ux = best

    # Порядок супругов внутри пары: тот, чьи родители левее, стоит левее
    for i, unit in enumerate(units):
        if len(unit) != 2:
            continue

        def pkey(p):
            ps = [unit_of[q] for q in parents.get(p, ())
                  if q in idset and unit_of[q] != i]
            return sum(ux[j] for j in ps) / len(ps) if ps else None

        ka, kb = pkey(unit[0]), pkey(unit[1])
        swap = False
        if ka is not None and kb is not None:
            swap = ka > kb
        elif ka is not None:
            swap = ka > ux[i]
        elif kb is not None:
            swap = kb < ux[i]
        if swap:
            unit.reverse()

    SIDE = 30
    left = min(ux[i] - width[i] / 2 for i in range(n)) - SIDE
    right = max(ux[i] + width[i] / 2 for i in range(n)) + SIDE
    block_w = right - left

    box = {}          # id -> (cx, row)
    for i, unit in enumerate(units):
        cur = ux[i] - width[i] / 2 - left
        for p in unit:
            box[p] = (cur + box_w[p] / 2, urow[i])
            cur += box_w[p] + SPOUSE_GAP

    row_spans = [
        [(ux[i] - left - width[i] / 2, ux[i] - left + width[i] / 2) for i in rows[r]]
        for r in range(nrows)
    ]

    # ── Источники линий: пара (из сердечка) или отдельный родитель ──
    srcs, incoming = {}, {}
    for child in ids:
        shown = [p for p in parents.get(child, ()) if p in idset]
        if (len(shown) == 2 and unit_of[shown[0]] == unit_of[shown[1]]
                and len(units[unit_of[shown[0]]]) == 2):
            keys = [("u", unit_of[shown[0]])]
        else:
            keys = [("p", p) for p in shown]
        for key in keys:
            if key[0] == "u":
                a, b = units[key[1]]
                row = urow[key[1]]
                ax = (box[a][0] + box_w[a] / 2 + box[b][0] - box_w[b] / 2) / 2
            else:
                row = lvl[key[1]]
                ax = box[key[1]][0]
            if row >= lvl[child]:
                continue                      # родитель не выше ребёнка: линию не рисуем
            src = srcs.setdefault(key, {"key": key, "ax": ax, "row": row, "kids": []})
            src["kids"].append(child)
            incoming.setdefault(child, []).append(key)

    # Точки входа в коробку ребёнка: несколько линий не сливаются в одну
    attach = {}
    for child, keys in incoming.items():
        keys.sort(key=lambda k: srcs[k]["ax"])
        cx = box[child][0]
        half = max(0.0, box_w[child] / 2 - 16)
        for k, key in enumerate(keys):
            off = (k - (len(keys) - 1) / 2) * SRC_STEP
            attach[(key, child)] = cx + max(-half, min(half, off))

    used_corr = {}

    def corridor(r, target):
        """Свободный проход между блоками ряда r, ближайший к target."""
        spans = row_spans[r]
        cands = [spans[0][0] - 16, spans[-1][1] + 16]
        cands += [(spans[k][1] + spans[k + 1][0]) / 2 for k in range(len(spans) - 1)]
        c = min(cands, key=lambda v: abs(v - target) + used_corr.get((r, round(v)), 0) * 30)
        used = used_corr.get((r, round(c)), 0)
        used_corr[(r, round(c))] = used + 1
        return c + (-1) ** used * ((used + 1) // 2) * 9

    segs = [[] for _ in range(max(nrows - 1, 0))]
    plans = []
    for src in sorted(srcs.values(), key=lambda s: (s["row"], s["ax"])):
        near = [c for c in src["kids"] if lvl[c] == src["row"] + 1]
        far = [c for c in src["kids"] if lvl[c] > src["row"] + 1]
        if near:
            xs = [src["ax"]] + [attach[(src["key"], c)] for c in near]
            seg = {"x1": min(xs), "x2": max(xs), "lane": None}
            if seg["x2"] - seg["x1"] >= 2:
                segs[src["row"]].append(seg)
            plans.append(("bus", src, near, seg))
        for c in far:
            tx = attach[(src["key"], c)]
            hs, x_prev = [], src["ax"]
            span = lvl[c] - src["row"]
            for g in range(src["row"], lvl[c]):
                if g + 1 < lvl[c]:
                    frac = (g + 1 - src["row"]) / span
                    x_next = corridor(g + 1, src["ax"] + (tx - src["ax"]) * frac)
                else:
                    x_next = tx
                seg = {"x1": min(x_prev, x_next), "x2": max(x_prev, x_next), "lane": None}
                segs[g].append(seg)
                hs.append((g, x_prev, x_next, seg))
                x_prev = x_next
            plans.append(("long", src, c, hs))

    # Шины: линии разных семей в одном просвете идут на разной высоте
    gap_h, gap_lanes = [], []
    for g, seglist in enumerate(segs):
        seglist.sort(key=lambda sg: (sg["x1"], sg["x2"]))
        ends = []
        for sg in seglist:
            for k, end in enumerate(ends):
                if sg["x1"] > end + 14:
                    sg["lane"] = k
                    ends[k] = sg["x2"]
                    break
            else:
                sg["lane"] = len(ends)
                ends.append(sg["x2"])
        count = max(1, len(ends))
        gap_lanes.append(count)
        gap_h.append(max(GAP_MIN, 2 * GAP_PAD + (count - 1) * LANE_STEP))

    row_top = [0.0]
    for g in range(nrows - 1):
        row_top.append(row_top[-1] + bh + gap_h[g])
    block_h = row_top[-1] + bh

    def lane_y(g, lane):
        start = row_top[g] + bh + (gap_h[g] - (gap_lanes[g] - 1) * LANE_STEP) / 2
        return start + lane * LANE_STEP

    # Цвет один на семью: все дети пары (и линии от любого из супругов) одного цвета
    def family_of(key):
        return key[1] if key[0] == "u" else unit_of[key[1]]

    fam_x = {}
    for s in srcs.values():
        fam_x.setdefault(family_of(s["key"]), []).append(s["ax"])
    fam_order = sorted(fam_x, key=lambda f: (sum(fam_x[f]) / len(fam_x[f]), f))
    fam_color = {f: EDGE_COLORS[k % len(EDGE_COLORS)] for k, f in enumerate(fam_order)}
    color_of = {s["key"]: fam_color[family_of(s["key"])] for s in srcs.values()}

    paths = []
    for plan in plans:
        src = plan[1]
        color = color_of[src["key"]]
        if src["key"][0] == "u":
            sy = row_top[src["row"]] + bh / 2 + 18
        else:
            sy = row_top[src["row"]] + bh
        if plan[0] == "bus":
            _kind, _src, kids, seg = plan
            for c in kids:
                tx = attach[(src["key"], c)]
                ctop = row_top[lvl[c]]
                if seg["lane"] is None or abs(tx - src["ax"]) < 2:
                    pts = [(src["ax"], sy), (tx, ctop)] if abs(tx - src["ax"]) < 2 \
                        else [(src["ax"], sy), (src["ax"], ctop - 30), (tx, ctop - 30), (tx, ctop)]
                else:
                    ly = lane_y(src["row"], seg["lane"])
                    pts = [(src["ax"], sy), (src["ax"], ly), (tx, ly), (tx, ctop)]
                paths.append((color, pts))
        else:
            _kind, _src, c, hs = plan
            pts = [(src["ax"], sy)]
            for g, x_prev, x_next, seg in hs:
                ly = lane_y(g, seg["lane"])
                pts += [(x_prev, ly), (x_next, ly)]
                if g + 1 < lvl[c]:
                    pts += [(x_next, row_top[g + 1]), (x_next, row_top[g + 1] + bh)]
            pts.append((attach[(src["key"], c)], row_top[lvl[c]]))
            paths.append((color, pts))

    boxes = {p: (cx, row_top[row]) for p, (cx, row) in box.items()}
    return {
        "boxes": boxes, "w": block_w, "h": block_h, "paths": paths,
        "units": units, "unit_of": unit_of,
    }


def pack_blocks(sizes, gap):
    """Раскладывает прямоугольники «полками» так, чтобы картинка была ближе к 1.7:1."""
    count = len(sizes)
    if count == 1:
        return [(0, 0)], sizes[0]
    order = sorted(range(count), key=lambda i: (-sizes[i][1], -sizes[i][0]))
    widest = max(w for w, _h in sizes)
    total = sum(w for w, _h in sizes) + gap * (count - 1)
    cands = sorted({widest, total} | {widest + k * (total - widest) / 14 for k in range(1, 14)})

    best = None
    for limit in cands:
        pos, x, y, shelf_h, used_w = {}, 0.0, 0.0, 0.0, 0.0
        shelves = []
        for i in order:
            w, h = sizes[i]
            if x > 0 and x + w > limit + 1e-6:
                shelves.append((y, x - gap))
                y += shelf_h + gap
                x, shelf_h = 0.0, 0.0
            pos[i] = (x, y)
            x += w + gap
            shelf_h = max(shelf_h, h)
            used_w = max(used_w, x - gap)
        shelves.append((y, x - gap))
        total_h = y + shelf_h
        score = abs(math.log(used_w / (total_h * TARGET_RATIO))) + used_w * total_h * 1e-9
        if best is None or score < best[0]:
            best = (score, pos, shelves, used_w, total_h)

    _score, pos, shelves, used_w, total_h = best
    shelf_w = dict(shelves)
    out = []
    for i in range(count):
        x, y = pos[i]
        out.append((x + (used_w - shelf_w[y]) / 2, y))   # полка по центру
    return out, (used_w, total_h)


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
    box_w, lines = {}, {}
    for pid, name in names.items():
        lines[pid] = wrap_name(probe, name, font, BOX_MAX_W - 2 * BOX_PAD)
        longest = max(int(probe.textlength(t, font=font)) for t in lines[pid])
        box_w[pid] = max(BOX_MIN_W, longest + 2 * BOX_PAD)
    bh = BOX_H2 if any(len(v) > 1 for v in lines.values()) else BOX_H

    blocks = [layout_block(graph, ids, box_w, bh) for ids in split_families(graph)]
    multi = len(blocks) > 1
    pad = PANEL_PAD if multi else 0
    positions, (packed_w, packed_h) = pack_blocks(
        [(b["w"] + 2 * pad, b["h"] + 2 * pad) for b in blocks], PANEL_GAP)

    title = graph.get("title") or "Семейное древо"
    title_w = int(probe.textlength(title, font=big))
    content_w = max(packed_w, title_w, 520)
    img_w = int(content_w + 2 * MARGIN)
    img_h = int(TITLE_H + packed_h + MARGIN + 50)
    origin_x = MARGIN + (content_w - packed_w) / 2
    origin_y = TITLE_H

    img = Image.new("RGB", (img_w, img_h), BG)
    draw = ImageDraw.Draw(img)
    draw.text((img_w / 2, TITLE_H / 2 + 6), title, fill=TEXT, font=big, anchor="mm")

    marriage_of = {}
    for a, b, inc in graph["marriages"]:
        marriage_of[a] = (b, inc)
        marriage_of[b] = (a, inc)
    has_marriage = bool(graph["marriages"])
    has_incest = any(inc for _a, _b, inc in graph["marriages"])

    all_box = {}
    for block, (px, py) in zip(blocks, positions):
        ox, oy = origin_x + px + pad, origin_y + py + pad
        if multi:
            draw.rounded_rectangle(
                [ox - pad, oy - pad, ox + block["w"] + pad, oy + block["h"] + pad],
                radius=26, fill=PANEL_FILL, outline=PANEL_LINE, width=2)
        for color, pts in block["paths"]:
            draw.line([(x + ox, y + oy) for x, y in pts], fill=color, width=3, joint="curve")
        for pid, (cx, top) in block["boxes"].items():
            all_box[pid] = (cx + ox, top + oy)

    # Браки между людьми из разных рядов: пунктир между коробками
    for a, b, inc in graph["marriages"]:
        if a in all_box and b in all_box and \
                not _same_unit(blocks, a, b):
            (ax, at), (bx, bt) = all_box[a], all_box[b]
            p1 = (ax, at + bh / 2)
            p2 = (bx, bt + bh / 2)
            draw_dashed(draw, p1, p2, DANGER if inc else HEART, width=3)

    # Коробки
    for pid, (cx, top) in all_box.items():
        w = box_w[pid]
        focus = pid == graph["focus"]
        draw.rounded_rectangle(
            [cx - w / 2, top, cx + w / 2, top + bh], radius=14,
            fill=FOCUS_FILL if focus else BOX_FILL,
            outline=FOCUS_LINE if focus else BOX_LINE,
            width=4 if focus else 2,
        )
        text_lines = lines[pid]
        step = 28
        y0 = top + bh / 2 - (len(text_lines) - 1) * step / 2
        for k, t in enumerate(text_lines):
            draw.text((cx, y0 + k * step), t, fill=TEXT, font=font, anchor="mm")

    # Сердечки между супругами и над пунктирными браками
    for a, b, inc in graph["marriages"]:
        if a not in all_box or b not in all_box:
            continue
        color = DANGER if inc else HEART
        if _same_unit(blocks, a, b):
            left_id, right_id = sorted((a, b), key=lambda p: all_box[p][0])
            x1 = all_box[left_id][0] + box_w[left_id] / 2
            x2 = all_box[right_id][0] - box_w[right_id] / 2
            y = all_box[left_id][1] + bh / 2
            draw.line([(x1, y), (x2, y)], fill=color, width=3)
            draw.polygon(heart_points((x1 + x2) / 2, y - 1, 26), fill=color)
            if inc:
                draw_warning(draw, (x1 + x2) / 2, y - 34, 22, small)
        else:
            mx = (all_box[a][0] + all_box[b][0]) / 2
            my = (all_box[a][1] + all_box[b][1]) / 2 + bh / 2
            draw.polygon(heart_points(mx, my, 24), fill=color)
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


def _same_unit(blocks, a, b):
    """True, если супруги нарисованы рядом в одном блоке (с сердечком между ними)."""
    for block in blocks:
        unit_of = block["unit_of"]
        if a in unit_of and b in unit_of:
            return unit_of[a] == unit_of[b]
    return False
