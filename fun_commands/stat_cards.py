"""Оформление всех картинок статистики чата: единый стиль «перехват / досье».

Чёрная плёнка с зерном, один красный акцент, плакатный заголовок со ступенчатым вырезом,
моноширинные подписи. Красный всегда значит одно: лидер или пик. Всё остальное спокойное,
чтобы цифры читались с первого взгляда. Красная «проводка» идёт только по полю справа
и никогда не лезет через текст.

Модуль ничего не знает про базу и Telegram: ему отдают готовые данные, он возвращает PNG-байты.
"""
import io
import random
import re
import time
from pathlib import Path

W = 1080
PAD = 52
GRAIN_PX, GRAIN_SIGMA, GRAIN_STEP = 2, 7, 5
DAY_PARTS = [("ночь", 0, 6), ("утро", 6, 12), ("день", 12, 18), ("вечер", 18, 24)]
PART_FILLS = [(4, 4, 6), (36, 35, 40)]
WIRE_X = W - 26                 # поле справа, где идёт красная проводка

BG = (10, 10, 12)
PANEL = (27, 27, 30)
TRACK = (58, 57, 60)
LINE = (112, 110, 108)
INK = (250, 248, 242)
SILVER = (222, 218, 210)
DIM = (184, 180, 172)
FAINT = (138, 136, 132)
RED = (255, 42, 46)
RED_HOT = (255, 104, 84)
RED_DEEP = (112, 14, 18)
BLACK = (12, 10, 10)

# ───────────────────────── шрифты ─────────────────────────

_DIR = Path(__file__).resolve().parent / "fonts"
_FILES = {
    "black": "FiraSans-Black.ttf", "bold": "FiraSans-Bold.ttf", "med": "FiraSans-Medium.ttf",
    "mono": "AnonymousPro-Regular.ttf", "monob": "AnonymousPro-Bold.ttf",
}
_FALLBACK = {
    "black": ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf"],
    "bold": ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf"],
    "med": ["DejaVuSans.ttf", "NotoSans-Regular.ttf", "Roboto-Regular.ttf"],
    "mono": ["DejaVuSansMono.ttf", "DejaVuSans.ttf"],
    "monob": ["DejaVuSansMono-Bold.ttf", "DejaVuSans-Bold.ttf"],
}
_FALLBACK_DIRS = [
    "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/",
    "/data/data/com.termux/files/usr/share/fonts/TTF/",
    "/data/data/com.termux/files/usr/share/fonts/dejavu/",
    "/data/data/com.termux/files/usr/share/fonts/",
    "/usr/share/fonts/truetype/noto/", "/system/fonts/",
]
_fonts = {}
_EMOJI_RE = re.compile("[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f\u200d]")


def font(role, size):
    from PIL import ImageFont
    key = (role, int(size))
    if key in _fonts:
        return _fonts[key]
    candidates = [_DIR / _FILES[role]]
    candidates += [Path(d) / n for d in _FALLBACK_DIRS for n in _FALLBACK[role]]
    found = None
    for p in candidates:
        if p.exists():
            try:
                found = ImageFont.truetype(str(p), int(size))
                break
            except Exception:
                found = None
    if found is None:
        try:
            found = ImageFont.load_default(int(size))
        except TypeError:
            found = ImageFont.load_default()
    _fonts[key] = found
    return found


def clean(text):
    return _EMOJI_RE.sub("", text or "").strip()


def num(n):
    return f"{int(n):,}".replace(",", " ")


def fit(d, text, max_w, size, min_size, role="bold", upper=False):
    """Подбирает размер под ширину, а если совсем не влезает, режет с «…»."""
    text = clean(text) or "?"
    if upper:
        text = text.upper()
    s = int(size)
    while s > min_size and d.textlength(text, font=font(role, s)) > max_w:
        s -= 2
    f = font(role, s)
    if d.textlength(text, font=f) > max_w:
        while len(text) > 1 and d.textlength(text + "…", font=f) > max_w:
            text = text[:-1]
        text += "…"
    return text, f


def put(d, x, base, text, fnt, fill, align="l"):
    """Текст по базовой линии: так вёрстка не зависит от высоты шрифта."""
    d.text((x, base), text, font=fnt, fill=fill, anchor={"l": "ls", "r": "rs", "m": "ms"}[align])


# ───────────────────────── холст ─────────────────────────

def base(h):
    """Тёмный холст с еле заметными перекрестиями, царапинами и пылью."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, h), BG).convert("RGBA")
    ov = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    rnd = random.Random(11)
    for gx in range(108, W, 216):
        for gy in range(250, h, 216):
            od.line([(gx - 9, gy), (gx + 9, gy)], fill=(255, 255, 255, 38), width=1)
            od.line([(gx, gy - 9), (gx, gy + 9)], fill=(255, 255, 255, 38), width=1)
    for _ in range(16):
        x, y = rnd.randint(0, W), rnd.randint(0, h)
        ln, dx = rnd.randint(160, 620), rnd.uniform(-0.35, 0.35)
        od.line([(x, y), (x + ln * dx, y + ln)], fill=(255, 255, 255, rnd.randint(9, 20)), width=1)
    for _ in range(int(h / 6)):
        x, y = rnd.randint(0, W), rnd.randint(0, h)
        r = rnd.choice((1, 1, 1, 2))
        od.ellipse((x, y, x + r, y + r), fill=(255, 255, 255, rnd.randint(22, 60)))
    return Image.alpha_composite(im, ov).convert("RGB")


def finish(im, h):
    """Обрезка по высоте, уголки кадра, плёночное зерно поверх всего, PNG."""
    from PIL import ImageChops, ImageDraw, Image
    im = im.crop((0, 0, W, h))
    d = ImageDraw.Draw(im)
    m, ln = 18, 30
    for x, y, sx, sy in ((m, m, 1, 1), (W - m, m, -1, 1), (m, h - m, 1, -1), (W - m, h - m, -1, -1)):
        d.line([(x, y), (x + sx * ln, y)], fill=FAINT, width=2)
        d.line([(x, y), (x, y + sy * ln)], fill=FAINT, width=2)
    # зерно крупнее пикселя и в несколько уровней: выглядит как плёнка, а PNG остаётся лёгким
    gw, gh = W // GRAIN_PX + 1, h // GRAIN_PX + 1
    noise = Image.effect_noise((gw, gh), GRAIN_SIGMA)
    noise = noise.point(lambda v: 128 + int(round((v - 128) / GRAIN_STEP)) * GRAIN_STEP)
    noise = noise.resize((gw * GRAIN_PX, gh * GRAIN_PX), Image.NEAREST).crop((0, 0, W, h))
    im = ImageChops.add(im, Image.merge("RGB", (noise, noise, noise)), 1.0, -128)
    buf = io.BytesIO()
    im.save(buf, "PNG", compress_level=6)
    return buf.getvalue()


# ───────────────────────── детали ─────────────────────────

def band(d, text, size=86):
    """Красная плашка-заголовок со ступенчатым вырезом справа. Возвращает её нижнюю границу."""
    top, bot = 66, 66 + 150
    d.rectangle((0, top, W, bot), fill=RED)
    for x0, x1, y0 in ((W - 330, W - 262, top - 20), (W - 226, W - 150, top - 38), (W - 118, W - 78, top - 14)):
        d.rectangle((x0, y0, x1, top), fill=RED)
    d.rectangle((W - 214, bot - 22, W, bot), fill=BG)
    d.rectangle((W - 112, bot - 46, W, bot - 22), fill=BG)
    d.rectangle((WIRE_X - 8, bot + 18, WIRE_X + 8, bot + 34), fill=RED)       # начало проводки
    t, f = fit(d, text, W - 2 * PAD - 70, size, 40, "black", upper=True)
    put(d, PAD + 5, bot - 46 + 5, t, f, RED_DEEP)
    put(d, PAD, bot - 46, t, f, BLACK)
    return bot


def header(d, kicker, title, period="", note=""):
    put(d, PAD, 44, kicker.upper(), font("monob", 26), RED)
    put(d, W - PAD, 44, time.strftime("%H:%M"), font("monob", 26), DIM, "r")
    bot = band(d, title)
    y = bot + 60
    if period:
        t, f = fit(d, period, W - 2 * PAD - 60, 28, 18, "mono")
        put(d, PAD, y, t, f, INK)
        y += 40
    if note:
        t, f = fit(d, note, W - 2 * PAD - 60, 28, 18, "monob")
        put(d, PAD, y, t, f, RED)
        y += 40
    return bot, y + 10


def tiles(d, y, items, h=118, red_first=True):
    """Полоса из плиток «значение + подпись». Первая плитка красная."""
    n = len(items)
    total = W - 2 * PAD
    d.rectangle((PAD, y, W - PAD, y + h), outline=LINE, width=2)
    for i, (val, label) in enumerate(items):
        x0, x1 = PAD + total * i / n, PAD + total * (i + 1) / n
        hot = red_first and i == 0
        if hot:
            d.rectangle((x0, y, x1, y + h), fill=RED)
        elif i:
            d.line([(x0, y), (x0, y + h)], fill=LINE, width=2)
        ink = BLACK if hot else INK
        cap = (52, 8, 10) if hot else DIM
        if n == 1:
            t, f = fit(d, str(val), (x1 - x0) * 0.5, 76, 36, "black")
            put(d, x0 + 26, y + 84, t, f, ink)
            t, f = fit(d, label, (x1 - x0) * 0.42, 28, 18, "monob", upper=True)
            put(d, x1 - 26, y + 76, t, f, cap, "r")
        else:
            big = h >= 118
            t, f = fit(d, str(val), x1 - x0 - 40, 58 if big else 46, 26, "black")
            put(d, x0 + 22, y + (66 if big else 52), t, f, ink)
            t, f = fit(d, label, x1 - x0 - 40, 26 if big else 24, 18, "monob", upper=True)
            put(d, x0 + 22, y + h - (20 if big else 16), t, f, cap)
    return y + h


def section(d, y, title, note="", x0=PAD, x1=W - PAD):
    d.rectangle((x0, y + 3, x0 + 16, y + 19), fill=RED)
    nw = 0
    if note:
        nt, nf = fit(d, note, (x1 - x0) * 0.4, 26, 16, "monob", upper=True)
        put(d, x1, y + 20, nt, nf, RED, "r")
        nw = d.textlength(nt, font=nf) + 20
    t, f = fit(d, title, x1 - x0 - 36 - nw, 30, 18, "bold", upper=True)
    put(d, x0 + 32, y + 21, t, f, INK)
    d.line([(x0, y + 40), (x1, y + 40)], fill=LINE, width=2)
    return y + 64


def bar(d, x0, x1, y, h, frac, hot=False):
    d.rectangle((x0, y, x1, y + h), fill=TRACK)
    w = max(h, int((x1 - x0) * max(0.0, min(1.0, frac))))
    d.rectangle((x0, y, x0 + w, y + h), fill=RED if hot else SILVER)
    d.rectangle((x0 + w - 3, y - 4, x0 + w, y + h + 4), fill=RED_HOT if hot else INK)


def avatar(photo, name, uid, size, hot=False):
    """Квадрат со срезанным углом: фото чёрно-белое (у лидера красное), без фото инициал на штриховке."""
    from PIL import Image, ImageDraw, ImageOps
    S = int(size)
    img = None
    if photo:
        try:
            src = Image.open(io.BytesIO(photo)).convert("L")
            w, h = src.size
            m = min(w, h)
            src = src.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m))
            src = ImageOps.autocontrast(src.resize((S, S), Image.LANCZOS), cutoff=2)
            if hot:
                img = ImageOps.colorize(src, (10, 0, 2), (255, 238, 228), mid=RED, midpoint=105)
            else:
                img = ImageOps.colorize(src, (10, 10, 10), (240, 236, 228))
        except Exception:
            img = None
    if img is None:
        img = Image.new("RGB", (S, S), PANEL)
        dd = ImageDraw.Draw(img)
        for k in range(-S, S * 2, 9):
            dd.line([(k, S), (k + S, 0)], fill=TRACK, width=2)
        letter = (clean(name) or "?")[0].upper()
        dd.text((S / 2, S * 0.7), letter, font=font("black", int(S * 0.6)),
                fill=RED if hot else INK, anchor="ms")
    if S >= 100:
        sc = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sc)
        for yy in range(0, S, 4):
            sd.line([(0, yy), (S, yy)], fill=(0, 0, 0, 60))
        img = Image.alpha_composite(img.convert("RGBA"), sc).convert("RGB")
    mask = Image.new("L", (S, S), 0)
    c = max(6, int(S * 0.2))
    ImageDraw.Draw(mask).polygon([(0, 0), (S - c, 0), (S, c), (S, S), (0, S)], fill=255)
    img = img.convert("RGBA")
    img.putalpha(mask)
    return img


def paste(im, av, x, y):
    im.paste(av.convert("RGB"), (int(x), int(y)), av.split()[3])


def brackets(d, x, y, s, pad=10, ln=22, color=RED):
    """Прицельные уголки вокруг квадрата."""
    for cx, cy, sx, sy in ((x - pad, y - pad, 1, 1), (x + s + pad, y - pad, -1, 1),
                           (x - pad, y + s + pad, 1, -1), (x + s + pad, y + s + pad, -1, -1)):
        d.line([(cx, cy), (cx + sx * ln, cy)], fill=color, width=3)
        d.line([(cx, cy), (cx, cy + sy * ln)], fill=color, width=3)


def wire(d, y_from, y_to):
    """Красная проводка вдоль правого поля от заголовка к лидеру."""
    if y_to <= y_from:
        return
    d.line([(WIRE_X, y_from), (WIRE_X, y_to)], fill=RED, width=2)
    d.rectangle((WIRE_X - 6, y_to - 6, WIRE_X + 6, y_to + 6), fill=RED)


def footer(d, y, left="Чат·стата"):
    d.line([(PAD, y), (W - PAD, y)], fill=LINE, width=2)
    put(d, PAD, y + 36, left.upper(), font("monob", 22), FAINT)
    put(d, W - PAD, y + 36, time.strftime("%d.%m.%Y %H:%M"), font("monob", 22), FAINT, "r")
    return y + 64


def columns(d, x0, y0, w, h, values, labels, label_every=1, hot=None, all_values=False,
            day_parts=False, label_size=26, val_size=28, from_end=False):
    """Столбики от общей базовой линии. hot: индекс красного, по умолчанию самый высокий."""
    n = len(values)
    pitch = w / n
    bw = pitch - (6 if n > 12 else 18)
    top = max(values) or 1
    peak = values.index(max(values)) if hot is None else hot
    base_y = y0 + h
    if n == 24 and day_parts:
        for k, (label, a, b) in enumerate(DAY_PARTS):
            d.rectangle((x0 + pitch * a, y0 - 6, x0 + pitch * b, base_y + 44),
                        fill=PART_FILLS[k % 2])
            if k:
                d.line([(x0 + pitch * a, y0 - 6), (x0 + pitch * a, base_y + 44)], fill=LINE, width=1)
            put(d, x0 + pitch * a + 12, y0 + 24, label.upper(), font("monob", 32), SILVER)
    for i, v in enumerate(values):
        bx = x0 + i * pitch + (pitch - bw) / 2
        bh = max(5, int((h - 38) * v / top)) if v else 5
        col = RED if (i == peak and v) else (SILVER if v else TRACK)
        d.rectangle((bx, base_y - bh, bx + bw, base_y), fill=col)
        if (all_values and v) or (i == peak and v):
            put(d, bx + bw / 2, base_y - bh - 10, num(v), font("black", val_size),
                RED if i == peak else INK, "m")
    d.line([(x0, base_y + 1), (x0 + w, base_y + 1)], fill=INK, width=2)
    for i, lab in enumerate(labels):
        if label_every == 1 or ((n - 1 - i) if from_end else i) % label_every == 0:
            put(d, x0 + i * pitch + pitch / 2, base_y + 34, lab, font("monob", label_size),
                RED if i == peak else DIM, "m")
    return base_y + 44


def _est(h):
    return int(h) + 200


# ───────────────────────── карточки ─────────────────────────

def people_card(title, period, items, rows, photos, note="", kicker="Чат·стата"):
    """Топ участников. rows: [{uid, name, value, sub}], первая строка лидер."""
    from PIL import ImageDraw
    RH = 90
    im = base(_est(520 + 270 + RH * len(rows) + (130 if items else 0)))
    d = ImageDraw.Draw(im)
    bot, y = header(d, kicker, title, period, note)
    if items:
        y = tiles(d, y, items) + 44
    peak = rows[0]["value"] or 1

    AV = 178
    hero = y
    paste(im, avatar(photos.get(rows[0]["uid"]), rows[0]["name"], rows[0]["uid"], AV, hot=True), PAD, hero)
    brackets(d, PAD, hero, AV)
    x0 = PAD + AV + 40
    put(d, x0, hero + 28, "01", font("monob", 32), RED)
    t, f = fit(d, rows[0]["name"], W - PAD - x0, 64, 30, "black")
    put(d, x0, hero + 96, t, f, INK)
    big = num(rows[0]["value"])
    bf = font("black", 88)
    put(d, x0, hero + 178, big, bf, RED)
    if rows[0].get("sub"):
        put(d, W - PAD, hero + 178, rows[0]["sub"], font("black", 52), DIM, "r")
    bar(d, PAD, W - PAD, hero + AV + 30, 14, 1.0, hot=True)
    wire(d, bot + 26, hero + 90)
    y = hero + AV + 76

    for i, r in enumerate(rows[1:], 2):
        ry = y + (i - 2) * RH
        d.line([(PAD, ry), (W - PAD, ry)], fill=LINE, width=1)
        put(d, PAD, ry + 52, f"{i:02d}", font("monob", 30), DIM)
        paste(im, avatar(photos.get(r["uid"]), r["name"], r["uid"], 66), PAD + 62, ry + 12)
        nx = PAD + 62 + 66 + 24
        right_w = 150
        t, f = fit(d, r["name"], W - PAD - right_w - nx - 10, 34, 20, "bold")
        put(d, nx, ry + 40, t, f, INK)
        put(d, W - PAD, ry + 42, num(r["value"]), font("black", 38), INK, "r")
        if r.get("sub"):
            put(d, W - PAD, ry + 72, r["sub"], font("monob", 24), DIM, "r")
        bar(d, nx, W - PAD - right_w - 10, ry + 56, 8, r["value"] / peak)
    end = y + RH * (len(rows) - 1) + 18
    end = footer(d, end)
    return finish(im, end)


def words_card(title, period, items, rows, photos, section_title="", note="", kicker="Чат·стата"):
    """Топ слов. rows: [{word, total, leaders: [(uid, name, n)]}]."""
    from PIL import ImageDraw
    RH = 168
    im = base(_est(560 + 100 + RH * len(rows) + (130 if items else 0)))
    d = ImageDraw.Draw(im)
    bot, y = header(d, kicker, title, period, note)
    if items:
        y = tiles(d, y, items) + 44
    if section_title:
        y = section(d, y, section_title)
    peak = rows[0]["total"] or 1
    x0, right = PAD + 66, W - PAD
    chip_w = (right - x0) / 3
    first_y = y
    for i, r in enumerate(rows, 1):
        ry = y + (i - 1) * RH
        hot = i == 1
        if i > 1:
            d.line([(PAD, ry), (W - PAD, ry)], fill=LINE, width=1)
        put(d, PAD, ry + 56, f"{i:02d}", font("monob", 30), RED if hot else DIM)
        cnt = num(r["total"])
        cf = font("black", 50)
        put(d, right, ry + 58, cnt, cf, RED if hot else INK, "r")
        t, f = fit(d, r["word"], right - x0 - d.textlength(cnt, font=cf) - 30, 52, 26, "black")
        put(d, x0, ry + 58, t, f, INK)
        bar(d, x0, right, ry + 72, 9, r["total"] / peak, hot)
        for j, (uid, name, n) in enumerate(r.get("leaders", ())[:3]):
            cx, cy = x0 + chip_w * j, ry + 92
            paste(im, avatar(photos.get(uid), name, uid, 56), cx, cy)
            d.rectangle((cx, cy + 59, cx + 56, cy + 64), fill=(RED, SILVER, FAINT)[j])
            t, f = fit(d, name, chip_w - 78, 27, 20, "bold")
            put(d, cx + 68, cy + 24, t, f, INK)
            put(d, cx + 68, cy + 54, num(n), font("monob", 30), DIM)
    wire(d, bot + 26, first_y + 40)
    end = footer(d, y + RH * len(rows) + 10)
    return finish(im, end)


def hours_card(data, period, days, day_names, day_full):
    """Когда чат живёт: тепловая карта «день недели × час», столбики по часам и по дням недели."""
    from PIL import ImageDraw
    im = base(_est(2000))
    d = ImageDraw.Draw(im)
    by_hour, by_day, grid = data["by_hour"], data["by_day"], data["grid"]
    peak_h = by_hour.index(max(by_hour))
    peak_d = by_day.index(max(by_day))
    night = round(data["night"] * 100 / data["total"])
    bot, y = header(d, "Чат·стата", "Когда чат живёт", period, f"дней в сборе: {days}")
    y = tiles(d, y, [(f"{peak_h:02d}:00", "самый живой час"), (day_full[peak_d], "самый живой день"),
                     (f"{night}%", "ночью (00–06)")]) + 46

    y = section(d, y, "День недели × час", "ярче = больше писали")
    gx0 = PAD + 70
    px, py = (W - PAD - gx0) / 24, 46
    biggest = max(max(r) for r in grid) or 1
    best = max(((grid[w][h], w, h) for w in range(7) for h in range(24)))

    def heat(t):
        if t < 0.5:
            k = t / 0.5
            a, b = (118, 22, 28), (255, 42, 46)
        else:
            k = (t - 0.5) / 0.5
            a, b = (255, 42, 46), (255, 236, 214)
        return tuple(int(u + (v - u) * k) for u, v in zip(a, b))

    for k, (label, a, b) in enumerate(DAY_PARTS):                 # подписи времён суток над таблицей
        put(d, gx0 + a * px + 4, y + 20, label.upper(), font("monob", 24), DIM)
        if k:
            d.line([(gx0 + a * px, y + 30), (gx0 + a * px, y + 38 + 7 * py)], fill=LINE, width=2)
    ty = y + 40
    for w in range(7):
        cy = ty + w * py
        put(d, PAD, cy + py / 2 + 10, day_names[w], font("monob", 32), RED if w == peak_d else SILVER)
        for h in range(24):
            n = grid[w][h]
            col = heat((n / biggest) ** 0.5) if n else (30, 30, 34)
            d.rectangle((gx0 + h * px + 2, cy + 2, gx0 + (h + 1) * px - 2, cy + py - 2), fill=col)
    _, bw, bh = best
    bx, by = gx0 + bh * px, ty + bw * py
    d.rectangle((bx, by, bx + px, by + py), outline=INK, width=4)
    for h in range(0, 24, 3):
        put(d, gx0 + h * px + px / 2, ty + 7 * py + 32, f"{h:02d}", font("monob", 26),
            RED if h == peak_h else DIM, "m")
    # шкала: от пустой ячейки к самой яркой
    lw = 330
    lx = W - PAD - lw
    ly = ty + 7 * py + 56
    for k in range(lw):
        d.line([(lx + k, ly), (lx + k, ly + 14)], fill=heat(k / (lw - 1)))
    put(d, lx, ly + 42, "меньше", font("monob", 24), DIM)
    put(d, W - PAD, ly + 42, "больше", font("monob", 24), DIM, "r")
    put(d, gx0, ly + 14, f"макс. в ячейке: {num(biggest)}", font("monob", 24), DIM)
    wire(d, bot + 26, by + py / 2)
    y = ly + 96

    y = section(d, y, "Сообщения по часам", f"пик {peak_h:02d}:00")
    y = columns(d, PAD, y + 36, W - 2 * PAD, 180, by_hour, [f"{h:02d}" for h in range(24)], 3,
                day_parts=True) + 36

    y = section(d, y, "Сообщения по дням недели", day_full[peak_d])
    y = columns(d, PAD, y + 40, W - 2 * PAD, 200, by_day, day_names, 1, all_values=True,
                label_size=30, val_size=34) + 40
    end = footer(d, y)
    return finish(im, end)


def me_card(data, photo, uid, day_labels):
    """Личная карточка участника."""
    from PIL import ImageDraw
    words, own = data["words"], data.get("own") or []
    im = base(_est(2300))
    d = ImageDraw.Draw(im)
    put(d, PAD, 44, "ЧАТ·СТАТА / ДОСЬЕ", font("monob", 26), RED)
    put(d, W - PAD, 44, time.strftime("%H:%M"), font("monob", 26), DIM, "r")
    bot = band(d, data["name"], 84)
    y = bot + 54

    AV = 226
    paste(im, avatar(photo, data["name"], uid, AV, hot=True), PAD, y)
    brackets(d, PAD, y, AV)
    x0 = PAD + AV + 40
    place = f"{data['rank30']} место из {data['of30']} за месяц" if data["rank30"] else "за месяц не писал(а)"
    t, f = fit(d, place, W - PAD - x0, 38, 22, "bold")
    put(d, x0, y + 38, t, f, INK)
    sub = f"{data['share']}% сообщений чата" if data["d30"] else ""
    if data["kind"]:
        sub = (sub + " · " if sub else "") + data["kind"]
    if sub:
        t, f = fit(d, sub, W - PAD - x0, 28, 16, "monob")
        put(d, x0, y + 80, t, f, RED)
    n = num
    # тройка «сутки, неделя, месяц» встроена в блок с аватаркой
    trio = [(n(data["d1"]), "за сутки"), (n(data["d7"]), "за неделю"), (n(data["d30"]), "за месяц")]
    tw = (W - PAD - x0) / 3
    ty = y + AV - 112
    d.rectangle((x0, ty, W - PAD, ty + 112), outline=LINE, width=2)
    for i, (val, lab) in enumerate(trio):
        a0 = x0 + tw * i
        if i == 0:
            d.rectangle((a0, ty, a0 + tw, ty + 112), fill=RED)
        else:
            d.line([(a0, ty), (a0, ty + 112)], fill=LINE, width=2)
        t, f = fit(d, val, tw - 34, 54, 24, "black")
        put(d, a0 + 18, ty + 62, t, f, BLACK if i == 0 else INK)
        t, f = fit(d, lab, tw - 34, 24, 16, "monob", upper=True)
        put(d, a0 + 18, ty + 98, t, f, (52, 8, 10) if i == 0 else DIM)
    wire(d, bot + 26, y + 100)
    y += AV + 44

    rank_all = f"{data['rank_all']} из {data['of_all']}" if data["rank_all"] else "нет"
    wk = f"{data['week_rank']} из {data['week_of']}" if data["week_rank"] else "не писал(а)"
    wk_label = "место за неделю" + (f", было {data['week_prev']}" if data["week_prev"] else "")
    y = tiles(d, y, [(n(data["total"]), "всего"), (rank_all, "место за всё время"),
                     (n(data["streak"]), "дней подряд")], 104, red_first=False) + 14
    y = tiles(d, y, [(data["trend"], "к прошлой неделе"), (data["wpm"], "слов на сообщение"),
                     (wk, wk_label)], 104, red_first=False) + 46

    y = section(d, y, "Сообщения по дням", "последние 28 дней")
    y = columns(d, PAD, y + 36, W - 2 * PAD, 170, data["daily"], day_labels, 3, label_size=24, from_end=True) + 36

    peak_h = data["hours"].index(max(data["hours"])) if data["d30"] else 0
    y = section(d, y, "Когда пишет", f"пик в {peak_h:02d}:00")
    y = columns(d, PAD, y + 36, W - 2 * PAD, 170, data["hours"], [f"{h:02d}" for h in range(24)], 3,
                day_parts=True) + 36

    if words or own:
        half = own and words
        cw = (W - 2 * PAD - 44) / 2 if half else W - 2 * PAD
        top = y
        lx0, lx1 = PAD, PAD + cw
        ends = []
        if words:
            yy = section(d, top, "Любимые слова", x0=lx0, x1=lx1)
            peak = words[0][1] or 1
            for i, (w, c) in enumerate(words):
                ry = yy + i * 70
                vt = n(c)
                put(d, lx1, ry + 30, vt, font("monob", 28), DIM, "r")
                t, f = fit(d, w, cw - d.textlength(vt, font=font("monob", 28)) - 24, 32, 18, "bold")
                put(d, lx0, ry + 30, t, f, INK)
                bar(d, lx0, lx1, ry + 42, 8, c / peak, i == 0)
            ends.append(yy + 70 * len(words))
        if own:
            ox0 = PAD + cw + 44 if half else PAD
            ox1 = W - PAD
            yy = section(d, top, "Фирменные слова", x0=ox0, x1=ox1)
            for i, (w, c, pct) in enumerate(own):
                ry = yy + i * 70
                vt = f"{n(c)} · {pct}% от чата"
                vf = font("monob", 24)
                put(d, ox1, ry + 30, vt, vf, DIM, "r")
                t, f = fit(d, w, (ox1 - ox0) - d.textlength(vt, font=vf) - 24, 32, 18, "bold")
                put(d, ox0, ry + 30, t, f, INK)
                bar(d, ox0, ox1, ry + 42, 8, pct / 100, i == 0)
            ends.append(yy + 70 * len(own))
        y = max(ends) + 8
    end = footer(d, y)
    return finish(im, end)
