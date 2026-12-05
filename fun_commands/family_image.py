# -*- coding: utf-8 -*-
"""Рисует семейное древо картинкой (PNG) с помощью Pillow.

Вход: словарь graph
  focus     id участника, чьё древо рисуем
  title     заголовок
  people    {id: имя}
  level     {id: поколение}: предки отрицательные, потомки положительные
  parents   {ребёнок: [родители]} (только среди показанных людей)
  marriages [(a, b, кровосмесительный?)]  действующие браки
Необязательно:
  kinds          {(ребёнок, родитель): "step"}  приёмный родитель (отчим/мачеха);
                 всё остальное считается обычным родителем
  exes           [(a, b, "2024–2025")]  бывшие браки (рисуются серым, с разбитым сердцем)
  marriage_notes {(a, b): "с 2026"}  подпись над сердцем действующего брака
  labels         {id: "жена"}  подпись роли в коробке (для /семья)
  theme          "light" | "dark"

Для Termux: pkg install python-pillow
Раскладка: поколения рядами, каждая связная семья считается отдельно и
укладывается полками (картинка получается компактной, а не километровой),
линии разных семей разного цвета и идут по разным «шинам». Супруги и бывшие
супруги ставятся в цепочку: Бывший 💔 Я ❤ Нынешний. Линия от пары идёт из её
сердечка; пунктир значит, что среди родителей есть приёмный.
Рисуется в двойном разрешении и уменьшается: линии и текст получаются гладкими.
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
LABEL_H = 24           # добавка к высоте коробки под подпись роли («жена», «сын»…)
BOX_PAD = 22
BOX_MIN_W = 130
BOX_MAX_W = 250
SPOUSE_GAP = 60        # просвет между супругами (растёт, если подпись брака шире)
EX_GAP = 100           # просвет между бывшими супругами: там годы брака
UNIT_GAP = 44
GAP_MIN = 84           # минимальный просвет между рядами
GAP_PAD = 34           # отступ от рядов до первой линии-шины
LANE_STEP = 16         # расстояние между шинами разных семей в одном просвете
SRC_STEP = 18          # разнос точек входа в коробку, если у ребёнка несколько линий
PANEL_PAD = 30         # поля вокруг каждой семьи, когда семей несколько
PANEL_GAP = 36         # расстояние между семьями
TARGET_RATIO = 1.7     # к какому соотношению ширина:высота стремится общая картинка
MAX_SIDE = 2600
SUPERSAMPLE = 2        # во сколько раз рисуем крупнее, а потом уменьшаем (сглаживание)
SS_MAX_PIXELS = 24_000_000   # если картинка в двойном размере больше — рисуем как есть
CORNER_R = 10          # скругление углов линий родства
DASH = 12              # пунктир приёмного родителя: штрих и пробел
DASH_GAP = 8

# Цвета по темам. Линии «родитель → ребёнок» у каждой семьи своего цвета: так видно, куда что идёт
THEMES = {
    "light": {
        "bg": (251, 247, 239),
        "panel_fill": (246, 240, 226),
        "panel_line": (226, 214, 190),
        "box_fill": (255, 255, 255),
        "box_line": (201, 185, 154),
        "focus_fill": (255, 243, 196),
        "focus_line": (224, 168, 0),
        "text": (43, 43, 43),
        "muted": (122, 112, 94),
        "edge": (138, 127, 106),
        "heart": (224, 66, 106),
        "danger": (211, 47, 47),
        "ex": (150, 144, 134),
        "edge_colors": [
            (176, 104, 74),
            (74, 117, 150),
            (98, 145, 88),
            (146, 96, 146),
            (190, 146, 52),
            (64, 138, 138),
            (168, 92, 110),
            (108, 108, 164),
        ],
    },
    "dark": {
        "bg": (22, 24, 30),
        "panel_fill": (31, 34, 43),
        "panel_line": (56, 61, 76),
        "box_fill": (43, 47, 58),
        "box_line": (88, 96, 116),
        "focus_fill": (78, 64, 20),
        "focus_line": (242, 190, 52),
        "text": (236, 236, 242),
        "muted": (150, 157, 172),
        "edge": (140, 148, 166),
        "heart": (255, 104, 144),
        "danger": (255, 96, 96),
        "ex": (128, 134, 150),
        "edge_colors": [
            (236, 142, 102),
            (110, 172, 222),
            (132, 200, 120),
            (196, 142, 200),
            (234, 190, 86),
            (96, 198, 198),
            (226, 132, 152),
            (152, 152, 226),
        ],
    },
}
DEFAULT_THEME = "light"

THEME_ALIASES = {
    "light": "light", "светлая": "light", "светлую": "light", "светлое": "light",
    "свет": "light", "белая": "light", "день": "light", "дневная": "light",
    "dark": "dark", "тёмная": "dark", "темная": "dark", "тёмную": "dark",
    "темную": "dark", "тёмное": "dark", "темное": "dark", "тьма": "dark",
    "ночь": "dark", "ночная": "dark", "чёрная": "dark", "черная": "dark",
}


def normalize_theme(value):
    """«тёмная», «dark»… → "dark"; «светлая», «light»… → "light"; непонятное → None."""
    if value is None:
        return None
    return THEME_ALIASES.get(str(value).strip().lower())


# Для совместимости: прежние имена цветов (светлая тема)
BG = THEMES["light"]["bg"]
TEXT = THEMES["light"]["text"]
MUTED = THEMES["light"]["muted"]
HEART = THEMES["light"]["heart"]
DANGER = THEMES["light"]["danger"]
EDGE_COLORS = THEMES["light"]["edge_colors"]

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


class Canvas:
    """Обёртка над ImageDraw: рисуем в обычных координатах, а на картинке всё в scale раз крупнее."""

    def __init__(self, img, scale):
        from PIL import ImageDraw
        self.d = ImageDraw.Draw(img)
        self.s = scale

    def _p(self, pts):
        s = self.s
        return [(x * s, y * s) for x, y in pts]

    def line(self, pts, fill, width=1, joint=None):
        kw = {"fill": fill, "width": max(1, int(round(width * self.s)))}
        if joint:
            kw["joint"] = joint
        self.d.line(self._p(pts), **kw)

    def polygon(self, pts, fill):
        self.d.polygon(self._p(pts), fill=fill)

    def rounded_rectangle(self, box, radius, fill=None, outline=None, width=1):
        s = self.s
        self.d.rounded_rectangle(
            [v * s for v in box], radius=radius * s, fill=fill, outline=outline,
            width=max(1, int(round(width * s))))

    def text(self, xy, text, fill, font, anchor="mm"):
        self.d.text((xy[0] * self.s, xy[1] * self.s), text, fill=fill, font=font, anchor=anchor)


def heart_points(cx, cy, size):
    pts = []
    for i in range(48):
        t = 2 * math.pi * i / 48
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t)
              - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * size / 34, cy + y * size / 34))
    return pts


def draw_heart(cv, cx, cy, size, color):
    cv.polygon(heart_points(cx, cy, size), fill=color)


def draw_broken_heart(cv, cx, cy, size, color, bg):
    """Разбитое сердце: сердце с «трещиной» цвета фона."""
    cv.polygon(heart_points(cx, cy, size), fill=color)
    k = size / 26.0
    crack = [(cx + 1 * k, cy - 11 * k), (cx - 4 * k, cy - 3 * k),
             (cx + 4 * k, cy + 2 * k), (cx - 1 * k, cy + 11 * k)]
    cv.line(crack, fill=bg, width=max(2.0, 2.4 * k), joint="curve")


def draw_dashed_path(cv, pts, color, width=3, dash=DASH, gap=DASH_GAP):
    """Пунктир вдоль ломаной: узор не рвётся на углах."""
    drawing, remaining = True, dash
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = math.hypot(x2 - x1, y2 - y1)
        if seg == 0:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        t = 0.0
        while t < seg - 1e-9:
            step = min(remaining, seg - t)
            if drawing:
                cv.line([(x1 + ux * t, y1 + uy * t),
                         (x1 + ux * (t + step), y1 + uy * (t + step))],
                        fill=color, width=width)
            t += step
            remaining -= step
            if remaining <= 1e-9:
                drawing = not drawing
                remaining = dash if drawing else gap


def draw_dashed(cv, p1, p2, color, width=3, dash=10, gap=7):
    draw_dashed_path(cv, [p1, p2], color, width, dash, gap)


def round_corners(pts, radius=CORNER_R, steps=7):
    """Скругляет углы ломаной (квадратичная кривая в каждом изломе)."""
    if len(pts) < 3:
        return list(pts)
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        cross = v1[0] * v2[1] - v1[1] * v2[0]
        if abs(cross) < 1e-6 * l1 * l2:          # почти прямая: угла нет
            out.append(p1)
            continue
        r = min(radius, l1 / 2, l2 / 2)
        a = (p1[0] + v1[0] / l1 * r, p1[1] + v1[1] / l1 * r)
        b = (p1[0] + v2[0] / l2 * r, p1[1] + v2[1] / l2 * r)
        for k in range(steps + 1):
            t = k / steps
            out.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * b[0],
                        (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * b[1]))
    out.append(pts[-1])
    return out


def draw_warning(cv, cx, cy, size, font, color):
    h = size
    cv.polygon(
        [(cx, cy - h * 0.55), (cx + h * 0.55, cy + h * 0.4), (cx - h * 0.55, cy + h * 0.4)],
        fill=color,
    )
    cv.text((cx, cy + h * 0.1), "!", fill=(255, 255, 255), font=font, anchor="mm")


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
    """Списки id: каждая связная семья (родство, браки и бывшие браки) отдельно, крупные первыми."""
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
    for a, b, *_rest in list(graph["marriages"]) + list(graph.get("exes", ())):
        if a in root and b in root:
            root[find(a)] = find(b)

    families = {}
    for p in people:
        families.setdefault(find(p), []).append(p)
    return sorted(
        families.values(),
        key=lambda f: (-len(f), min(str(people[p]).lower() for p in f)),
    )


def _build_units(ids, links):
    """Цепочки людей, стоящих вплотную: Бывший 💔 Я ❤ Нынешний.

    Человек в середине цепочки уже занят с двух сторон; остальные его связи
    рисуются пунктиром поверх. Возвращает (units, unit_of).
    """
    chain_of = {}
    for a, b, _kind in links:
        ca = chain_of.setdefault(a, [a])
        cb = chain_of.setdefault(b, [b])
        if ca is cb:
            continue
        if a not in (ca[0], ca[-1]) or b not in (cb[0], cb[-1]):
            continue
        if ca[-1] != a:
            ca.reverse()
        if cb[0] != b:
            cb.reverse()
        merged = ca + cb
        for p in merged:
            chain_of[p] = merged
    units, unit_of, done = [], {}, set()
    for p in ids:
        chain = chain_of.get(p) or [p]
        if id(chain) in done:
            continue
        done.add(id(chain))
        for q in chain:
            unit_of[q] = len(units)
        units.append(chain)
    return units, unit_of


def layout_block(graph, ids, box_w, bh, gaps=None):
    """Раскладка одной семьи. Координаты локальные: (0, 0) — левый верхний угол.

    gaps — {(a, b): просвет между соседями-супругами}, по умолчанию SPOUSE_GAP.
    """
    people = graph["people"]
    parents = graph["parents"]
    kinds = graph.get("kinds", {})
    gaps = gaps or {}
    ids = sorted(ids, key=lambda p: (str(people[p]).lower(), str(p)))
    idset = set(ids)

    levels = sorted({graph["level"][p] for p in ids})
    lvl = {p: levels.index(graph["level"][p]) for p in ids}
    nrows = len(levels)

    # Блоки: пара (и бывшие супруги) на одном уровне рисуются вместе, цепочкой
    links = []
    for a, b, *_rest in graph["marriages"]:
        if a in idset and b in idset and lvl[a] == lvl[b]:
            links.append((a, b, "m"))
    for a, b, *_rest in graph.get("exes", ()):
        if a in idset and b in idset and lvl[a] == lvl[b]:
            links.append((a, b, "x"))
    units, unit_of = _build_units(ids, links)
    n = len(units)
    urow = [lvl[u[0]] for u in units]

    def gap_between(a, b):
        return gaps.get((min(a, b), max(a, b)), SPOUSE_GAP)

    width = [
        sum(box_w[p] for p in u) + sum(gap_between(u[k], u[k + 1]) for k in range(len(u) - 1))
        for u in units
    ]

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
    for a, b, *_rest in list(graph["marriages"]) + list(graph.get("exes", ())):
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

    def sweep(r, kinds_):
        desired, weight = {}, {}
        for i in rows[r]:
            nb = [ux[j] for kind in kinds_ for j in kind[i]]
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

    # Порядок в цепочке: чьи родители левее, тот стоит левее (смотрим на крайних)
    for i, unit in enumerate(units):
        if len(unit) < 2:
            continue

        def pkey(p):
            ps = [unit_of[q] for q in parents.get(p, ())
                  if q in idset and unit_of[q] != i]
            return sum(ux[j] for j in ps) / len(ps) if ps else None

        ka, kb = pkey(unit[0]), pkey(unit[-1])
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
        for k, p in enumerate(unit):
            box[p] = (cur + box_w[p] / 2, urow[i])
            cur += box_w[p]
            if k + 1 < len(unit):
                cur += gap_between(p, unit[k + 1])

    row_spans = [
        [(ux[i] - left - width[i] / 2, ux[i] - left + width[i] / 2) for i in rows[r]]
        for r in range(nrows)
    ]

    # ── Источники линий: пара соседей-родителей (из сердечка) или отдельный родитель ──
    srcs, incoming, dash_of = {}, {}, {}
    for child in ids:
        shown = [p for p in parents.get(child, ()) if p in idset]
        shown_set = set(shown)
        covered, keys = set(), []
        for ui in sorted({unit_of[p] for p in shown}):
            u = units[ui]
            for k in range(len(u) - 1):
                if u[k] in shown_set and u[k + 1] in shown_set:
                    keys.append(("u", ui, k))
                    covered.update((u[k], u[k + 1]))
        for p in shown:
            if p not in covered:
                keys.append(("p", p))
        for key in keys:
            if key[0] == "u":
                a, b = units[key[1]][key[2]], units[key[1]][key[2] + 1]
                row = urow[key[1]]
                ax = (box[a][0] + box_w[a] / 2 + box[b][0] - box_w[b] / 2) / 2
                members = (a, b)
            else:
                row = lvl[key[1]]
                ax = box[key[1]][0]
                members = (key[1],)
            if row >= lvl[child]:
                continue                      # родитель не выше ребёнка: линию не рисуем
            src = srcs.setdefault(key, {"key": key, "ax": ax, "row": row, "kids": []})
            src["kids"].append(child)
            incoming.setdefault(child, []).append(key)
            dash_of[(key, child)] = any(
                kinds.get((child, q)) == "step" for q in members)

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
    for src in sorted(srcs.values(), key=lambda s: (s["row"], s["ax"], str(s["key"]))):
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

    # Цвет один на пару-источник: все дети пары одного цвета, у одиночки свой
    def family_of(key):
        return key if key[0] == "u" else ("p", unit_of[key[1]])

    fam_x = {}
    for s in srcs.values():
        fam_x.setdefault(family_of(s["key"]), []).append(s["ax"])
    fam_order = sorted(fam_x, key=lambda f: (sum(fam_x[f]) / len(fam_x[f]), str(f)))
    fam_index = {f: k for k, f in enumerate(fam_order)}
    color_idx = {s["key"]: fam_index[family_of(s["key"])] for s in srcs.values()}

    paths = []        # (номер цвета, ломаная, пунктир?)
    for plan in plans:
        src = plan[1]
        cidx = color_idx[src["key"]]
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
                paths.append((cidx, pts, dash_of[(src["key"], c)]))
        else:
            _kind, _src, c, hs = plan
            pts = [(src["ax"], sy)]
            for g, x_prev, x_next, seg in hs:
                ly = lane_y(g, seg["lane"])
                pts += [(x_prev, ly), (x_next, ly)]
                if g + 1 < lvl[c]:
                    pts += [(x_next, row_top[g + 1]), (x_next, row_top[g + 1] + bh)]
            pts.append((attach[(src["key"], c)], row_top[lvl[c]]))
            paths.append((cidx, pts, dash_of[(src["key"], c)]))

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


def _adjacent(blocks, a, b):
    """True, если a и b нарисованы рядом в одной цепочке (связь идёт прямо между коробками)."""
    for block in blocks:
        unit_of = block["unit_of"]
        if a in unit_of and b in unit_of:
            if unit_of[a] != unit_of[b]:
                return False
            unit = block["units"][unit_of[a]]
            return abs(unit.index(a) - unit.index(b)) == 1
    return False


_same_unit = _adjacent      # прежнее имя


LEGEND_ICON_W = {"heart": 26, "broken": 26, "warn": 26, "solid": 46, "dashed": 46}


def build_png(graph, max_side=None):
    """PNG-байты с древом. Бросает исключение, если нельзя нарисовать."""
    from PIL import Image, ImageDraw

    if not find_font_path():
        raise RuntimeError(
            "нет шрифта с кириллицей: положи любой .ttf в папку fonts/"
        )

    th = THEMES[normalize_theme(graph.get("theme")) or DEFAULT_THEME]
    edge_colors = th["edge_colors"]

    names = {pid: clean_name(n) for pid, n in graph["people"].items()}
    graph = dict(graph, people=names)
    marriages = list(graph["marriages"])
    exes = list(graph.get("exes", ()))
    kinds = graph.get("kinds", {})
    notes = graph.get("marriage_notes", {})
    font, small, big, tiny = get_font(24), get_font(18), get_font(34), get_font(15)

    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    labels = {}
    for pid, text in (graph.get("labels") or {}).items():
        if pid in names and text:
            labels[pid] = fit_text(probe, clean_name(text), small, BOX_MAX_W - 2 * BOX_PAD)
    box_w, lines = {}, {}
    for pid, name in names.items():
        lines[pid] = wrap_name(probe, name, font, BOX_MAX_W - 2 * BOX_PAD)
        need = max(int(probe.textlength(t, font=font)) for t in lines[pid])
        if pid in labels:
            need = max(need, int(probe.textlength(labels[pid], font=small)))
        box_w[pid] = max(BOX_MIN_W, need + 2 * BOX_PAD)
    bh = BOX_H2 if any(len(v) > 1 for v in lines.values()) else BOX_H
    if labels:
        bh += LABEL_H

    gaps = {}
    for a, b, *_rest in marriages:
        key = (min(a, b), max(a, b))
        note = notes.get(key, "")
        need = int(probe.textlength(note, font=tiny)) + 22 if note else 0
        gaps[key] = max(SPOUSE_GAP, need)
    for a, b, span in exes:
        key = (min(a, b), max(a, b))
        gaps[key] = max(EX_GAP, int(probe.textlength(span or "", font=tiny)) + 24)

    blocks = [layout_block(graph, ids, box_w, bh, gaps) for ids in split_families(graph)]
    multi = len(blocks) > 1
    pad = PANEL_PAD if multi else 0
    positions, (packed_w, packed_h) = pack_blocks(
        [(b["w"] + 2 * pad, b["h"] + 2 * pad) for b in blocks], PANEL_GAP)

    title = graph.get("title") or "Семейное древо"
    title_w = int(probe.textlength(title, font=big))
    content_w = max(packed_w, title_w, 520)

    # Легенда: показываем только то, что есть на картинке; длинная переносится
    shown = set(names)
    parents = graph["parents"]
    legend = []
    if any(a in shown and b in shown for a, b, *_r in marriages):
        legend.append(("heart", "брак"))
    if any(a in shown and b in shown for a, b, *_r in exes):
        legend.append(("broken", "развод"))
    if any(len(m) > 2 and m[2] for m in marriages):
        legend.append(("warn", "кровосмесительный брак"))
    edges = [(c, p) for c, plist in parents.items() if c in shown
             for p in plist if p in shown]
    if edges:
        legend.append(("solid", "родитель"))
    if any(kinds.get(e) == "step" for e in edges):
        legend.append(("dashed", "приёмный родитель (отчим / мачеха)"))
    legend_rows, x = [[]], 0
    for kind, text in legend:
        w = LEGEND_ICON_W[kind] + 8 + int(probe.textlength(text, font=small)) + 34
        if x and x + w - 34 > content_w:
            legend_rows.append([])
            x = 0
        legend_rows[-1].append((kind, text))
        x += w
    legend_h = max(50, len(legend_rows) * 34 + 16) if legend else 50

    img_w = int(content_w + 2 * MARGIN)
    img_h = int(TITLE_H + packed_h + MARGIN + legend_h)
    origin_x = MARGIN + (content_w - packed_w) / 2
    origin_y = TITLE_H

    ss = SUPERSAMPLE if img_w * img_h * SUPERSAMPLE ** 2 <= SS_MAX_PIXELS else 1
    img = Image.new("RGB", (img_w * ss, img_h * ss), th["bg"])
    cv = Canvas(img, ss)
    f_name, f_small, f_big = get_font(24 * ss), get_font(18 * ss), get_font(34 * ss)
    f_tiny, f_warn = get_font(15 * ss), get_font(14 * ss)
    cv.text((img_w / 2, TITLE_H / 2 + 6), title, fill=th["text"], font=f_big)
    under = th["panel_fill"] if multi else th["bg"]      # фон под сердечками (для «трещины»)

    all_box = {}
    for block, (px, py) in zip(blocks, positions):
        ox, oy = origin_x + px + pad, origin_y + py + pad
        if multi:
            cv.rounded_rectangle(
                [ox - pad, oy - pad, ox + block["w"] + pad, oy + block["h"] + pad],
                radius=26, fill=th["panel_fill"], outline=th["panel_line"], width=2)
        for cidx, pts, dashed in sorted(block["paths"], key=lambda p: p[2]):
            color = edge_colors[cidx % len(edge_colors)]
            line = round_corners([(x + ox, y + oy) for x, y in pts])
            if dashed:
                draw_dashed_path(cv, line, color, width=3)
            else:
                cv.line(line, fill=color, width=3, joint="curve")
        for pid, (cx, top) in block["boxes"].items():
            all_box[pid] = (cx + ox, top + oy)

    def link_color(kind, inc):
        if kind == "x":
            return th["ex"]
        return th["danger"] if inc else th["heart"]

    all_links = [(a, b, "m", bool(m[0]) if (m := rest) else False, notes.get((min(a, b), max(a, b)), ""))
                 for a, b, *rest in marriages]
    all_links += [(a, b, "x", False, span or "") for a, b, span in exes]

    # Связи между людьми не из одной цепочки: пунктир. В одном ряду — дугой над коробками
    # (чтобы не резать чужие коробки), в разных рядах — напрямую.
    side_geo, arcs = {}, {}
    for a, b, kind, inc, _note in all_links:
        if a not in all_box or b not in all_box or _adjacent(blocks, a, b):
            continue
        (ax, at), (bx, bt) = all_box[a], all_box[b]
        if abs(at - bt) < 1:
            k = arcs.get(at, 0)
            arcs[at] = k + 1
            h = 20 + 6 * (k % 3)
            sign = 1 if bx > ax else -1
            sa = ax + sign * min(box_w[a] / 2 - 16, 34)
            sb = bx - sign * min(box_w[b] / 2 - 16, 34)
            path = [(sa, at), (sa, at - h), (sb, at - h), (sb, at)]
            side_geo[(a, b, kind)] = (path, ((sa + sb) / 2, at - h))
        else:
            path = [(ax, at + bh / 2), (bx, bt + bh / 2)]
            side_geo[(a, b, kind)] = (path, ((ax + bx) / 2, (at + bt) / 2 + bh / 2))
        draw_dashed_path(cv, round_corners(path), link_color(kind, inc), width=3)

    # Коробки
    for pid, (cx, top) in all_box.items():
        w = box_w[pid]
        focus = pid == graph.get("focus")
        cv.rounded_rectangle(
            [cx - w / 2, top, cx + w / 2, top + bh], radius=14,
            fill=th["focus_fill"] if focus else th["box_fill"],
            outline=th["focus_line"] if focus else th["box_line"],
            width=4 if focus else 2,
        )
        text_lines = lines[pid]
        label = labels.get(pid)
        step = 28
        stack = step * len(text_lines) + (LABEL_H - 2 if label else 0)
        y0 = top + (bh - stack) / 2 + step / 2
        for k, t in enumerate(text_lines):
            cv.text((cx, y0 + k * step), t, fill=th["text"], font=f_name)
        if label:
            cv.text((cx, y0 + step * (len(text_lines) - 1) + step / 2 + (LABEL_H - 2) / 2 + 1),
                    label, fill=th["muted"], font=f_small)

    # Сердечки (целые и разбитые), годы и предупреждения
    for a, b, kind, inc, note in all_links:
        if a not in all_box or b not in all_box:
            continue
        color = link_color(kind, inc)
        if _adjacent(blocks, a, b):
            left_id, right_id = sorted((a, b), key=lambda p: all_box[p][0])
            x1 = all_box[left_id][0] + box_w[left_id] / 2
            x2 = all_box[right_id][0] - box_w[right_id] / 2
            y = all_box[left_id][1] + bh / 2
            mx, my = (x1 + x2) / 2, y - 1
            if kind == "x":
                draw_dashed(cv, (x1, y), (x2, y), color, width=3)
            else:
                cv.line([(x1, y), (x2, y)], fill=color, width=3)
        else:
            mx, my = side_geo[(a, b, kind)][1]
        if kind == "x":
            draw_broken_heart(cv, mx, my, 26, color, under)
        else:
            draw_heart(cv, mx, my, 26, color)
        if note:
            cv.text((mx, my - 24), note, fill=th["muted"], font=f_tiny)
        if inc:
            draw_warning(cv, mx, my - (50 if note else 34), 22, f_warn, th["danger"])

    # Легенда
    top_y = img_h - legend_h + 18
    for r, row in enumerate(legend_rows):
        cy = top_y + r * 34
        lx = MARGIN
        for kind, text in row:
            icon_w = LEGEND_ICON_W[kind]
            if kind == "heart":
                draw_heart(cv, lx + 13, cy, 20, th["heart"])
            elif kind == "broken":
                draw_broken_heart(cv, lx + 13, cy, 20, th["ex"], th["bg"])
            elif kind == "warn":
                draw_warning(cv, lx + 13, cy, 18, f_warn, th["danger"])
            elif kind == "solid":
                cv.line([(lx, cy), (lx + 40, cy)], fill=th["edge"], width=3)
            else:
                draw_dashed_path(cv, [(lx, cy), (lx + 40, cy)], th["edge"], width=3)
            cv.text((lx + icon_w + 8, cy), text, fill=th["muted"], font=f_small, anchor="lm")
            lx += icon_w + 8 + int(probe.textlength(text, font=small)) + 34

    longest = max(img_w, img_h)
    limit = max_side or MAX_SIDE
    ratio = limit / longest if longest > limit else 1.0
    final = (max(1, int(img_w * ratio)), max(1, int(img_h * ratio)))
    if img.size != final:
        img = img.resize(final, Image.LANCZOS)

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
