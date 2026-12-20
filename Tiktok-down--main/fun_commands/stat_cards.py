"""Оформление всех картинок статистики чата: язык «глитч-матрица».

Чёрная плёнка с синей дымкой, красное только для главного (лидер, пик, место), остальное в родных
цветах аватарок и на тепловой шкале «синий → фиолетовый → красный → бледный». Рамок, плашек и таблиц нет.
Приёмы, у каждого своя работа:

1. Знаковая матрица. Аватарка раскладывается на мелкие моноширинные знаки (цифры и пунктуация),
   плотность знака = яркость, цвет знака = родной цвет фото, под знаком тёмная пиксельная клетка.
   Часть клеток вспыхивает синим и красным, как битые пиксели. Из тех же знаков строятся и крупные цифры.
2. Корона. Тонкие лучи из одной точки за головой лидера (векторный слой CairoSVG, складывается как свет).
3. Часовой циферблат. 24 луча из цифр, длина = число сообщений, цвет по тепловой шкале, подписаны
   часы, пики и доли суток. Центр циферблата занимает пиковый час, набранный знаками.
4. Стена цифр. Тепловая карта «день × час» набрана цифрами 0..9: цифра и есть жар ячейки.
5. Цифровые столбцы. Столбец собран из цифр самого значения.
6. Битая плёнка. Поверх готовой картинки (NumPy): сдвинутые полосы строк, свечение, расхождение цветов,
   строчная развёртка. Полосы ложатся только в пустые строки, надписи и графики не трогаются.
7. Вес шрифта = вес данных. Размер имени, слова, дня недели растёт вместе с числом.

Модуль ничего не знает про базу и Telegram: ему отдают готовые данные, он возвращает PNG-байты.
Весь текст проходит через Sheet.t(): так видны его рамки, и тесты ловят налезание подписей.
"""
import colorsys
import io
import math
import random
import re
import time
from pathlib import Path

import numpy as np

from fun_commands import stat_fx as fx

W = 1080
PAD = 56
CAP = 0.71                     # высота заглавной Fira Sans относительно кегля

BG = fx.BG
TRACK = (50, 49, 52)
FAINT = (122, 120, 116)
DIM = (164, 160, 154)
SILVER = (214, 210, 202)
INK = (250, 248, 242)
RED = (255, 42, 46)
RED_HOT = (255, 98, 80)
RED_MID = (196, 28, 34)
RED_DEEP = (122, 16, 20)
PALE = (255, 226, 212)
BLACK = (12, 10, 10)
ICE, BLUE, VIOLET, AMBER = fx.ICE, fx.BLUE, fx.VIOLET, fx.AMBER

HOT_TONES = [None, RED_DEEP, RED_DEEP, RED_MID, RED, RED, RED_HOT, RED_HOT, PALE]
COLD_TONES = [None, TRACK, TRACK, FAINT, FAINT, DIM, DIM, SILVER, INK]
SPECKS = [ICE, ICE, BLUE, VIOLET, RED, AMBER]       # цвета «битых пикселей» в матрице
DAY_PARTS = [("ночь", 0, 6), ("утро", 6, 12), ("день", 12, 18), ("вечер", 18, 24)]
PART_COLORS = {"ночь": VIOLET, "утро": ICE, "день": AMBER, "вечер": RED}

last_boxes = []                # рамки текста последней картинки: тесты проверяют, что надписи не налезают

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
    """Подбирает кегль под ширину, а если совсем не влезает, режет с «…»."""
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


def wrap(d, text, max_w, size, min_size, role="black", max_lines=2, upper=False):
    """Переносит текст по словам. Сначала уменьшает кегль, потом режет последнюю строку «…».
    Возвращает (строки, шрифт, кегль)."""
    text = clean(text) or "?"
    if upper:
        text = text.upper()
    words = text.split()
    s = int(size)
    while True:
        f = font(role, s)
        lines, cur = [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if not cur or d.textlength(trial, font=f) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        fits = len(lines) <= max_lines and all(d.textlength(x, font=f) <= max_w for x in lines)
        if fits or s <= min_size:
            break
        s -= 2
    lines = lines[:max_lines] if len(lines) > max_lines else lines
    if len(" ".join(words)) > len(" ".join(lines)):
        lines[-1] += "…"
    for i, ln in enumerate(lines):
        while len(ln) > 1 and d.textlength(ln, font=f) > max_w:
            ln = ln[:-2] + "…" if ln.endswith("…") else ln[:-1] + "…"
        lines[i] = ln
    return lines, f, s


# ───────────────────────── холст ─────────────────────────

class Sheet:
    """Холст с запоминанием рамок текста: из них видно, не налезли ли подписи друг на друга.
    guard — прямоугольники графиков: глитч-полосы в них не ложатся."""

    def __init__(self, h, seed=1):
        from PIL import ImageDraw
        self.h = int(h)
        self.seed = int(seed) % 100000
        self.im = fx.background(W, self.h, self.seed)
        self.d = ImageDraw.Draw(self.im)
        self.boxes = []
        self.guard = []

    def tw(self, s, f):
        return self.d.textlength(s, font=f)

    def t(self, x, y, s, f, fill, align="l"):
        """Текст по базовой линии: вёрстка не зависит от высоты шрифта. Возвращает рамку текста."""
        anchor = {"l": "ls", "r": "rs", "m": "ms"}[align]
        self.d.text((x, y), s, font=f, fill=fill, anchor=anchor)
        bb = self.d.textbbox((x, y), s, font=f, anchor=anchor)
        self.boxes.append(bb)
        return bb

    def free(self, bb, gap=6):
        """Свободно ли место: рамка не задевает ни один уже поставленный текст."""
        x0, y0, x1, y1 = bb
        for a, b, c, e in self.boxes:
            if x0 - gap < c and x1 + gap > a and y0 - gap < e and y1 + gap > b:
                return False
        return True

    def paste(self, img, x, y):
        self.im.paste(img.convert("RGB"), (int(x), int(y)), img.split()[3])

    def light(self, vec):
        """Векторный слой ложится как свет (screen): тонкие лучи светятся на чёрном."""
        from PIL import ImageChops
        layer = vec.render()
        box = (vec.x0, vec.y0, vec.x0 + vec.w, vec.y0 + vec.h)
        region = self.im.crop(box)
        self.im.paste(ImageChops.screen(region, layer), (vec.x0, vec.y0))

    def keep(self, y0, y1):
        """Строки y0..y1 заняты графиком: глитч-полосы сюда не попадут."""
        self.guard.append((0, int(y0), W, int(y1)))


def finish(sh, h):
    """Обрезка по высоте, битая плёнка (NumPy), PNG."""
    global last_boxes
    last_boxes = list(sh.boxes)
    im = sh.im.crop((0, 0, W, int(h)))
    im = fx.post(im, list(sh.boxes) + list(sh.guard), seed=sh.seed)
    buf = io.BytesIO()
    im.save(buf, "PNG", compress_level=6)
    return buf.getvalue()


# ───────────────────────── знаковая матрица ─────────────────────────

_ramps = {}
_GLYPHS = "0123456789.:;,-+=*/\\|()<>#%&@$?!~^"
_LEVELS = 9


def _ramp(fs):
    """Знаки, отсортированные по плотности чернил, разложенные на 9 ступеней яркости."""
    if fs in _ramps:
        return _ramps[fs]
    from PIL import Image, ImageDraw, ImageStat
    f = font("monob", fs)
    scored = []
    for ch in _GLYPHS:
        tile = Image.new("L", (fs * 2, fs * 2), 0)
        ImageDraw.Draw(tile).text((fs // 2, int(fs * 1.4)), ch, font=f, fill=255, anchor="ls")
        scored.append((ImageStat.Stat(tile).mean[0], ch))
    scored.sort()
    bins = [[] for _ in range(_LEVELS - 1)]
    for i, (_, ch) in enumerate(scored):
        bins[i * (_LEVELS - 1) // len(scored)].append(ch)
    _ramps[fs] = [[" "]] + bins
    return _ramps[fs]


_BAYER = [[0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26],
          [12, 44, 4, 36, 14, 46, 6, 38], [60, 28, 52, 20, 62, 30, 54, 22],
          [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
          [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21]]


def _cells(photo, name, cols, rows, aspect):
    """Клетки аватарки: (яркость, цвет). Цвет берётся из фото и подкручен по насыщенности, без фото цвета нет (None)."""
    from PIL import Image, ImageDraw, ImageOps
    if photo:
        try:
            src = Image.open(io.BytesIO(photo)).convert("RGB")
            w, h = src.size
            cw_, ch_ = (w, int(w / aspect)) if w / h < aspect else (int(h * aspect), h)
            x0, y0 = (w - cw_) // 2, int((h - ch_) * 0.3)
            src = src.crop((x0, y0, x0 + cw_, y0 + ch_)).resize((cols, rows), Image.LANCZOS)
            src = ImageOps.autocontrast(src, cutoff=1)
            arr = np.asarray(src, np.float32)                           # насыщенность +45%: цветов больше
            gray = arr.mean(axis=2, keepdims=True)
            src = Image.fromarray(np.clip(gray + (arr - gray) * 1.45, 0, 255).astype(np.uint8))
            lum = src.convert("L").point(lambda v: int(255 * (v / 255) ** 0.72))
            return lum, src
        except Exception:
            pass
    k = 6
    big = Image.new("L", (cols * k, rows * k), 26)
    dd = ImageDraw.Draw(big)
    for s_ in range(-rows * k, cols * k, 5 * k):
        dd.line([(s_, rows * k), (s_ + rows * k, 0)], fill=52, width=k)
    letter = (clean(name) or "?")[0].upper()
    lf = font("black", int(min(cols * k * 1.1, rows * k * 0.92)))
    dd.text((cols * k / 2, rows * k * 0.8), letter, font=lf, fill=236, anchor="ms")
    return big.resize((cols, rows), Image.BOX), None


def _lit(rgb, floor=150):
    """Родной цвет клетки, подтянутый по яркости, чтобы знак не тонул в чёрном."""
    m = max(rgb)
    if m <= 0:
        return (floor, floor, floor)
    g = max(1.0, floor / m)
    return tuple(min(255, int(v * g)) for v in rgb)


def _paint(lum, rgb, cols, rows, cw, chh, fs, tones, fade, seed, specks=0.05):
    """Рисует клетки знаками. Под ярким знаком тёмная клетка того же цвета (пиксельная сетка),
    часть клеток вспыхивает синим и красным. fade = (слева, сверху, справа, снизу): доля размера, где клетки рассыпаются."""
    from PIL import Image, ImageDraw
    f = font("monob", fs)
    px = lum.load()
    cpx = rgb.load() if rgb is not None else None
    ramp = _ramp(fs)
    out = Image.new("RGBA", (cols * cw, rows * chh), (0, 0, 0, 0))
    od = ImageDraw.Draw(out)
    rnd = random.Random(seed)
    fl, ft, fr, fb = fade
    for j in range(rows):
        v = j / max(1, rows - 1)
        for i in range(cols):
            u = i / max(1, cols - 1)
            keep = 1.0
            if fl:
                keep = min(keep, u / fl)
            if fr:
                keep = min(keep, (1 - u) / fr)
            if ft:
                keep = min(keep, v / ft)
            if fb:
                keep = min(keep, (1 - v) / fb)
            if keep < 1 and keep <= (_BAYER[j % 8][i % 8] + 0.5) / 64:
                continue
            t = px[i, j] / 255
            lvl = int(t * (_LEVELS - 1) + 0.5)
            if t < 0.05 or lvl < 1:
                continue
            ch = ramp[lvl][rnd.randrange(len(ramp[lvl]))]
            col = _lit(cpx[i, j]) if cpx is not None else tones[lvl]
            if lvl >= 2 and rnd.random() < specks:
                col = SPECKS[rnd.randrange(len(SPECKS))]
                ch = "0123456789"[rnd.randrange(10)]
            x, y = i * cw, j * chh
            if lvl >= 2:
                od.rectangle((x, y, x + cw - 2, y + chh - 2), fill=fx.scale(col, 0.15 + 0.12 * t) + (255,))
            od.text((x, y + chh * 0.84), ch, font=f, fill=col, anchor="ls")
    return out


def matrix(photo, name, w, h, fs, hot=False, fade=(0, 0, 0, 0), seed=0):
    """Портрет из знаков в родных цветах фото (без фото тона по яркости). fade = (слева, сверху, справа, снизу).
    Возвращает RGBA-картинку примерно w×h."""
    f = font("monob", fs)
    cw = max(4, int(math.ceil(f.getlength("0"))))
    chh = int(fs * 0.92)
    cols, rows = max(2, w // cw), max(2, h // chh)
    lum, rgb = _cells(photo, name, cols, rows, (cols * cw) / (rows * chh))
    return _paint(lum, rgb, cols, rows, cw, chh, fs, HOT_TONES if hot else COLD_TONES, fade, seed,
                  specks=0.05 if rgb is not None else 0.07)


def text_matrix(text, w, h, fs=9, seed=0, dark=1.0, ghost=False):
    """Крупный текст (цифры), набранный теми же знаками. dark < 1 притемняет, ghost=True: только тёмно-красные тона,
    чтобы текст лёг фоном и не спорил с настоящим."""
    from PIL import Image, ImageDraw
    f = font("monob", fs)
    cw = max(3, int(math.ceil(f.getlength("0"))))
    chh = int(fs * 0.92)
    cols, rows = max(2, w // cw), max(2, h // chh)
    k = 4
    big = Image.new("L", (cols * k, rows * k), 0)
    d = ImageDraw.Draw(big)
    size = int(rows * k * 1.3)
    while size > 12:
        bf = font("black", size)
        if d.textlength(text, font=bf) <= cols * k * 0.97:
            break
        size -= 4
    bf = font("black", size)
    bb = d.textbbox((0, 0), text, font=bf, anchor="ls")
    d.text((cols * k / 2, rows * k / 2 - (bb[1] + bb[3]) / 2), text, font=bf, fill=255, anchor="ms")
    lum = big.resize((cols, rows), Image.BOX)
    if ghost:
        tones = [None, (60, 10, 14), (74, 12, 16), (92, 14, 20), (108, 16, 22), (122, 18, 26), (136, 20, 28), (150, 22, 32), (170, 30, 40)]
    else:
        tones = [None] + [fx.scale(c, dark) for c in HOT_TONES[1:]]
    return _paint(lum, None, cols, rows, cw, chh, fs, tones, (0, 0, 0, 0), seed, specks=0.03 if ghost else 0.06)


def dominant(photo, uid=0):
    """Главный цвет человека: из аватарки, а без фото по номеру. Цвет яркий, чтобы читался на чёрном."""
    from PIL import Image
    if photo:
        try:
            im = Image.open(io.BytesIO(photo)).convert("RGB").resize((20, 20))
            a = np.asarray(im, np.float32).reshape(-1, 3)
            wgt = (a.max(1) - a.min(1)) * 0.7 + a.max(1) * 0.3 + 1.0
            c = (a * wgt[:, None]).sum(0) / wgt.sum() / 255.0
            h, s, v = colorsys.rgb_to_hsv(*c)
            r, g, b = colorsys.hsv_to_rgb(h, min(1.0, s * 1.4), max(v, 0.9))
            return int(r * 255), int(g * 255), int(b * 255)
        except Exception:
            pass
    try:
        seed = int(uid)
    except (TypeError, ValueError):
        seed = sum(map(ord, str(uid)))
    r, g, b = colorsys.hsv_to_rgb((seed * 0.6180339887) % 1.0, 0.72, 1.0)
    return int(r * 255), int(g * 255), int(b * 255)


def mosaic(photo, name, S, hot=False):
    """Маленькая аватарка: плотные цветные квадраты разного размера по яркости. Без фото: буква на тёмном."""
    from PIL import Image, ImageDraw
    S = int(S)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(out)
    if not photo:
        od.rectangle((0, 0, S - 1, S - 1), fill=(30, 30, 33, 255))
        letter = (clean(name) or "?")[0].upper()
        od.text((S / 2, S * 0.76), letter, font=font("black", int(S * 0.62)),
                fill=RED if hot else INK, anchor="ms")
        return out
    n = max(12, S // 3)
    lum, rgb = _cells(photo, name, n, n, 1.0)
    px = lum.load()
    cpx = rgb.load() if rgb is not None else None
    step = S / n
    tones = HOT_TONES if hot else COLD_TONES
    rnd = random.Random(S + n)
    for j in range(n):
        for i in range(n):
            t = px[i, j] / 255
            lvl = int(t * (_LEVELS - 1) + 0.5)
            if lvl < 1:
                continue
            side = step * (0.5 + 0.55 * t)
            cx, cy = (i + 0.5) * step, (j + 0.5) * step
            col = _lit(cpx[i, j], 120) if cpx is not None else tones[lvl]
            if lvl >= 3 and rnd.random() < 0.035:
                col = SPECKS[rnd.randrange(len(SPECKS))]
            od.rectangle((cx - side / 2, cy - side / 2, cx + side / 2 - 1, cy + side / 2 - 1),
                         fill=col + (255,))
    return out


def strip(sh, x, base, length, seed, fs=20, color=DIM, tail=4, flip=False):
    """Полоса из цифр: длина = значение. Конец рваный: последние знаки тускнеют.
    flip=True: полоса растёт справа налево, x это её правый край."""
    f = font("monob", fs)
    cw = f.getlength("0")
    n = int(length // cw)
    if n < 1:
        return
    seed = re.sub(r"\D", "", str(seed)) or "0"
    s = (seed * (n // len(seed) + 2))[:n]
    cut = max(0, n - tail)
    dimc = fx.scale(color, 0.45)
    if flip:
        x0 = x - n * cw
        sh.d.text((x0, base), s[:tail], font=f, fill=dimc, anchor="ls")
        sh.d.text((x0 + tail * cw, base), s[tail:], font=f, fill=color, anchor="ls")
    else:
        sh.d.text((x, base), s[:cut], font=f, fill=color, anchor="ls")
        sh.d.text((x + cut * cw, base), s[cut:], font=f, fill=dimc, anchor="ls")


def data_blocks(sh, x0, y0, x1, y1, seed, strings=(), fs=18, density=0.62, bright=1.0):
    """Россыпь цифр в красных и синих тонах, как рваные таблицы на референсе. Тусклая, лежит под основным
    текстом и не записывается в рамки. strings: реальные числа карточки, их подмешивают в строки."""
    rnd = random.Random(seed)
    f = font("monob", fs)
    cw = f.getlength("0")
    lh = int(fs * 1.28)
    tones = [fx.scale(RED_DEEP, bright), fx.scale(RED_MID, bright * 0.8), fx.scale(RED, bright * 0.7),
             fx.scale(BLUE, bright * 0.55)]
    maxc = int((x1 - x0) // cw)
    if maxc < 3:
        return
    for r in range(int((y1 - y0) // lh)):
        if rnd.random() > density:
            continue
        n = rnd.randint(3, maxc)
        start = x0 + rnd.randint(0, maxc - n) * cw
        s = "".join(rnd.choice("0123456789") for _ in range(n))
        if strings and rnd.random() < 0.3:
            s = (str(rnd.choice(strings)).replace(" ", "") + s)[:n]
        for part in range(0, n, 6):                     # кусками по 6 знаков: цвет меняется внутри строки
            col = tones[rnd.randrange(len(tones))] if rnd.random() < 0.5 else tones[1]
            sh.d.text((start + part * cw, y0 + r * lh), s[part:part + 6], font=f, fill=col, anchor="ls")


# ───────────────────────── цифровые столбцы и циферблат ─────────────────────────

def digit_bars(sh, x0, y0, w, h, values, labels, label_every=1, from_end=False, fs=30,
               all_values=False, label_size=24, subs=None, guide=None):
    """Столбцы из цифр значения, цвет по тепловой шкале (выше = жарче). Пик красный и подписан.
    subs: вторая строка под подписью (например, доля). guide: значение пунктирной линии (среднее).
    Возвращает нижнюю границу вместе с подписями."""
    n = len(values)
    pitch = w / n
    top = max(values) or 1
    peak = values.index(max(values)) if max(values) else -1
    f = font("monob", fs)
    step = int(fs * 0.8)
    base = y0 + h
    rows_max = max(2, (h - 46) // step)
    sh.guard.append((0, int(y0), W, int(base + 50)))
    sh.d.line([(x0, base + 12), (x0 + w, base + 12)], fill=(70, 66, 74), width=2)      # основание столбцов
    if guide:                                                      # пунктир среднего
        gy = base - (max(1, int(math.ceil(rows_max * guide / top))) - 1) * step - int(fs * 0.3)
        for gx in range(int(x0), int(x0 + w), 14):
            sh.d.line([(gx, gy), (gx + 6, gy)], fill=fx.scale(ICE, 0.7), width=2)
    for i, v in enumerate(values):
        cx = x0 + (i + 0.5) * pitch
        hot = i == peak
        if not v:
            sh.d.text((cx, base), "·", font=f, fill=TRACK, anchor="ms")
            continue
        rows = max(1, int(math.ceil(rows_max * v / top)))
        s = (str(v) * (rows // len(str(v)) + 1))[:rows]
        for k, ch in enumerate(s):
            y = base - (rows - 1 - k) * step
            tone = fx.thermal(0.15 + 0.7 * (k + 1) / rows * v / top)
            col = (PALE if hot else INK) if k == 0 else (RED if hot else tone)
            sh.d.text((cx, y), ch, font=f, fill=col, anchor="ms")
        top_y = base - (rows - 1) * step - int(fs * 0.7)
        if hot or all_values:
            lf = font("black", 36 if hot else 28)
            txt = num(v)
            lx = min(max(cx, x0 + sh.tw(txt, lf) / 2), x0 + w - sh.tw(txt, lf) / 2)
            sh.t(lx, top_y - 12, txt, lf, RED if hot else SILVER, "m")
    ly = base + 36
    for i, lab in enumerate(labels):
        if label_every == 1 or ((n - 1 - i) if from_end else i) % label_every == 0:
            sh.t(x0 + (i + 0.5) * pitch, ly, lab, font("monob", label_size), RED if i == peak else DIM, "m")
    if subs:
        for i, sub in enumerate(subs):
            sh.t(x0 + (i + 0.5) * pitch, ly + 30, sub, font("mono", 22), RED if i == peak else FAINT, "m")
        ly += 30
    return ly + 12


def _rot_glyph(sh, ch, f, cx, cy, deg, fill):
    """Знак, повёрнутый «макушкой» по лучу."""
    from PIL import Image, ImageDraw
    S = int(getattr(f, "size", 30) * 2)
    tile = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((S / 2, S / 2), ch, font=f, fill=fill, anchor="mm")
    if deg % 360:
        tile = tile.rotate(-deg, resample=Image.BICUBIC)
    sh.im.paste(tile.convert("RGB"), (int(cx - S / 2), int(cy - S / 2)), tile.split()[3])


def dial(sh, cx, cy, r0, r1, values, hour_font=22, label_every=1, parts=False, center=None,
         center_caption=None, glyph_center=False, top_n=3, seed=1, fs=26):
    """Сутки циферблатом: 00 сверху, дальше по часовой. 24 луча из цифр, длина = число сообщений, цвет по
    тепловой шкале. За лучами тонкая корона, на концах трёх самых высоких лучей их значения.
    parts=True: снаружи четыре дуги ночь/утро/день/вечер с долей сообщений. Возвращает внешний радиус."""
    top = max(values) or 1
    total = sum(values) or 1
    peak = values.index(max(values)) if max(values) else -1
    rnd = random.Random(seed)
    R = int(r1 + (170 if parts else 92))
    vec = fx.Vec(0, cy - R, W, 2 * R) if parts else fx.Vec(cx - R, cy - R, 2 * R, 2 * R)
    if parts:                                                        # корона уходит за кольцо до краёв карточки
        for _ in range(120):
            a = math.radians(rnd.uniform(0, 360))
            rin = r1 + 120 + rnd.uniform(0, 40)
            rout = rin + rnd.uniform(30, 330) * rnd.random() ** 0.8
            vec.line(cx + math.sin(a) * rin, cy - math.cos(a) * rin, cx + math.sin(a) * rout, cy - math.cos(a) * rout,
                     ICE if rnd.random() < 0.08 else RED, rnd.choice((1.0, 1.0, 1.5)), rnd.uniform(0.18, 0.6))

    # тонкая корона внутри кольца: рельсы часов и случайные лучи
    for h in range(24):
        a = math.radians(h * 15)
        vec.line(cx + math.sin(a) * (r0 + 4), cy - math.cos(a) * (r0 + 4),
                 cx + math.sin(a) * (r1 + 8), cy - math.cos(a) * (r1 + 8), (70, 70, 84), 1.2, 0.8)
    for _ in range(46):
        a = math.radians(rnd.uniform(0, 360))
        rin = r0 + rnd.uniform(2, 20)
        rout = r1 + rnd.uniform(-10, 46)
        vec.line(cx + math.sin(a) * rin, cy - math.cos(a) * rin, cx + math.sin(a) * rout,
                 cy - math.cos(a) * rout, ICE if rnd.random() < 0.12 else RED_MID, 1.0, rnd.uniform(0.18, 0.45))
    vec.arc(cx, cy, r0, 0, 360, RED, 1.6, 0.9)
    vec.arc(cx, cy, r0 + (r1 - r0) * 0.5, 0, 360, (150, 150, 170), 1.0, 0.35, step=6)   # половина максимума
    vec.arc(cx, cy, r1, 0, 360, (150, 150, 170), 1.2, 0.5)                              # максимум

    kmax = max(2, int((r1 - r0 - 20) // int(fs * 0.86)))
    step = int(fs * 0.86)
    for h in range(24):
        v = values[h]
        if not v:
            continue
        a = math.radians(h * 15)
        sx, sy = math.sin(a), -math.cos(a)
        tone = RED if h == peak else fx.thermal(0.12 + 0.88 * v / top)
        length = (r1 - r0) * v / top
        px_, py_ = -sy, sx
        bw = 7.0
        vec.poly([(cx + sx * r0 + px_ * bw, cy + sy * r0 + py_ * bw), (cx + sx * (r0 + length), cy + sy * (r0 + length)),
                  (cx + sx * r0 - px_ * bw, cy + sy * r0 - py_ * bw)], tone, 0.28)
        vec.line(cx + sx * r0, cy + sy * r0, cx + sx * (r0 + length), cy + sy * (r0 + length), tone, 1.8, 0.95)
        vec.dot(cx + sx * (r0 + length), cy + sy * (r0 + length), 3.4, PALE if h == peak else tone, 1.0)

    arcs_r = r1 + 112
    if parts:
        for name, a0, b0 in DAY_PARTS:
            vec.arc(cx, cy, arcs_r, a0 * 15 + 3, b0 * 15 - 3, PART_COLORS[name], 9.0, 0.95)
    sh.light(vec)
    sh.guard.append((0, int(cy - R), W, int(cy + R)))

    f = font("monob", fs)
    lanes = 2 if r0 >= 100 else 1
    for h in range(24):                                              # цифры на лучах
        v = values[h]
        if not v:
            continue
        a = math.radians(h * 15)
        sx, sy = math.sin(a), -math.cos(a)
        cnt = max(1, int(round(kmax * v / top)))
        sv = str(v)
        for lane in range(lanes):
            digs = ((sv if lane == 0 else sv[::-1]) * (cnt // len(sv) + 1))[:cnt]
            off = (lane - (lanes - 1) / 2) * 17
            for k, ch in enumerate(digs):
                r = r0 + 16 + k * step
                col = (PALE if h == peak else INK) if k == cnt - 1 else (RED if h == peak else fx.thermal(0.2 + 0.8 * v / top))
                _rot_glyph(sh, ch, f, cx + sx * r - sy * off, cy + sy * r + sx * off, h * 15, col)

    lf = font("monob", hour_font)                                    # часы по кругу
    lab_r = r1 + 32
    for h in range(24):
        if h % label_every:
            continue
        a = math.radians(h * 15)
        sh.t(cx + math.sin(a) * lab_r, cy - math.cos(a) * lab_r + hour_font * 0.36, f"{h:02d}", lf,
             RED if h == peak else DIM, "m")

    order = sorted((h for h in range(24) if values[h]), key=lambda h: -values[h])[:top_n]
    vf = font("black", 32)
    for h in order:                                                  # значения самых высоких лучей
        a = math.radians(h * 15)
        sx = math.sin(a)
        txt = num(values[h])
        for extra in (r1 + 64, r1 + 78, r1 + 92):
            px_, py_ = cx + sx * extra, cy - math.cos(a) * extra + 11
            al = "l" if sx > 0.5 else ("r" if sx < -0.5 else "m")
            tw = sh.tw(txt, vf)
            x0_ = px_ if al == "l" else (px_ - tw if al == "r" else px_ - tw / 2)
            bb = sh.d.textbbox((px_, py_), txt, font=vf, anchor={"l": "ls", "r": "rs", "m": "ms"}[al])
            if sh.free(bb, 6) and x0_ >= 8 and x0_ + tw <= W - 8:
                sh.t(px_, py_, txt, vf, RED if h == peak else SILVER, al)
                break

    if parts:                                                        # доли суток на дугах
        for name, a0, b0 in DAY_PARTS:
            share = round(sum(values[a0:b0]) * 100 / total)
            am = math.radians((a0 + b0) / 2 * 15)
            lx, ly = cx + math.sin(am) * (arcs_r + 46), cy - math.cos(am) * (arcs_r + 46)
            col = PART_COLORS[name]
            sh.t(lx, ly - 2, f"{share}%", font("black", 40), col, "m")
            sh.t(lx, ly + 26, name.upper(), font("monob", 22), DIM, "m")
    if glyph_center and center:
        art = text_matrix(center, int(r0 * 1.7), int(r0 * 1.05), fs=9, seed=seed)
        sh.paste(art, cx - art.width / 2, cy - r0 * 0.62)
    elif center:
        sh.t(cx, cy + 14, center, font("black", 58), RED, "m")
    if center_caption:
        for k, line in enumerate(center_caption):
            sh.t(cx, cy + int(r0 * 0.62) + 6 + 26 * k, line, font("monob", 19 if glyph_center else 21),
                 DIM if k else SILVER, "m")
    return R
# ───────────────────────── общие детали ─────────────────────────

def header(sh, kicker, title, period="", note=""):
    """Мелкая строка, крупный заголовок без плашки, период. Возвращает y, с которого можно рисовать."""
    sh.t(PAD, 50, kicker.upper(), font("monob", 24), DIM)
    sh.t(W - PAD, 50, time.strftime("%H:%M"), font("monob", 24), DIM, "r")
    one = sh.d.textlength(clean(title).upper() or "?", font=font("black", 84)) <= W - 2 * PAD
    lines, f, s = wrap(sh.d, title, W - 2 * PAD, 96 if not one else 84, 64, "black", 2, upper=True)
    y = 50 + 44 + int(s * CAP)
    for i, ln in enumerate(lines):
        sh.t(PAD, y, ln, f, INK)
        if i < len(lines) - 1:
            y += int(s * 1.2)
    y += 52
    pf, nf = font("mono", 27), font("monob", 27)
    pw = sh.tw(period, pf) if period else 0
    nw = sh.tw(note, nf) if note else 0
    if period and note and pw + nw + 48 <= W - 2 * PAD:
        sh.t(PAD, y, period, pf, SILVER)
        sh.t(W - PAD, y, note, nf, DIM, "r")
    else:
        if period:
            t, f2 = fit(sh.d, period, W - 2 * PAD, 27, 18, "mono")
            sh.t(PAD, y, t, f2, SILVER)
            if note:
                y += 38
        if note:
            sh.t(PAD, y, note, nf, DIM)
    return y + 70


def caption(sh, x, y, title, right="", x1=W - PAD):
    """Название раздела: обычный жирный текст и серая пометка справа. Ни линий, ни значков."""
    rt = ""
    if right:
        rt, rf = fit(sh.d, right, (x1 - x) * 0.4, 25, 16, "mono")
        sh.t(x1, y, rt, rf, DIM, "r")
    nw = sh.tw(rt, font("mono", 25)) + 24 if rt else 0
    t, f = fit(sh.d, title, x1 - x - nw, 36, 22, "bold")
    sh.t(x, y, t, f, INK)
    return y + 30


def footer(sh, y, left="Чат·стата"):
    sh.t(PAD, y + 28, left.upper(), font("monob", 22), FAINT)
    sh.t(W - PAD, y + 28, time.strftime("%d.%m.%Y %H:%M"), font("monob", 22), FAINT, "r")
    return y + 76


def facts(sh, x, y, items, big=64, small=None, gap=64, max_w=None):
    """Числа без рамок: значение крупно, подпись мелко под ним. Блоки идут в ряд по ширине содержимого.
    Если не влезают, кегль чуть падает. Возвращает нижнюю границу."""
    max_w = max_w or (W - PAD - x)
    cap = font("monob", 24)
    size = big
    while True:
        f = font("black", size)
        widths = [max(sh.tw(str(v), f), sh.tw(lab.upper(), cap)) for v, lab in items]
        if sum(widths) + gap * (len(items) - 1) <= max_w or size <= 36:
            break
        size -= 4
    cx = x
    for (v, lab), w in zip(items, widths):
        sh.t(cx, y + int(size * CAP), str(v), f, INK)
        sh.t(cx, y + int(size * CAP) + 34, lab.upper(), cap, DIM)
        cx += w + gap
    return y + int(size * CAP) + 44




# ───────────────────────── карточки ─────────────────────────

def _lead_zone(sh, y, lead, photos, items, PW=640, PH=700):
    """Лидер: корона лучей за головой, портрет из знаков уходит за правый край, слева цифры, внизу имя и число."""
    seed = lead["uid"] if isinstance(lead["uid"], int) else 1
    px0 = W - PW + 90
    ph = int(PH)
    vec = fx.Vec(0, max(0, y - 150), W, ph + 190)
    fx.crown(vec, px0 + PW * 0.5, y + 130, 46, 360, random.Random(seed), count=150, up_only=True)
    sh.light(vec)
    portrait = matrix(photos.get(lead["uid"]), lead["name"], PW, ph, 10, hot=True,
                      fade=(0.42, 0.04, 0, 0.14), seed=seed)
    sh.paste(portrait, px0, y - 10)

    ys = y + 6
    for k, (val, lab) in enumerate(items[:3]):
        if k == 0:
            vt, vf = fit(sh.d, str(val), 430, 92, 48, "black")
            sh.t(PAD, ys + int(vf.size * CAP), vt, vf, INK)
            ys += int(vf.size * CAP) + 38
            sh.t(PAD, ys, lab.upper(), font("monob", 24), DIM)
            ys += 56
        else:
            vf = font("black", 52)
            vt = str(val)
            sh.t(PAD, ys + int(52 * CAP), vt, vf, fx.thermal(0.35 + 0.25 * k))
            sh.t(PAD + sh.tw(vt, vf) + 18, ys + int(52 * CAP), lab.upper(), font("monob", 24), DIM)
            ys += 52 + 24
    facts_end = ys

    nlines, nf, ns = wrap(sh.d, lead["name"], 560, 66, 36, "black", 2)
    vt, vf = fit(sh.d, num(lead["value"]), 560, 150, 70, "black")
    val_base = y - 10 + ph - 46
    if lead.get("sub"):
        sh.t(PAD + sh.tw(vt, vf) + 26, val_base, lead["sub"], font("black", 54), DIM)
    vbb = sh.t(PAD, val_base, vt, vf, RED)
    name_base = vbb[1] - 30
    for ln in reversed(nlines):
        sh.t(PAD, name_base, ln, nf, INK)
        name_base -= int(ns * 1.16)
    name_top = name_base - int(ns * 0.7)
    sh.t(PAD, name_base + 4, "01", font("monob", 30), RED)
    gap_top, gap_bot = facts_end + 14, name_top - 30
    if gap_bot - gap_top > 70:                                     # свободное место между цифрами и именем
        data_blocks(sh, PAD, gap_top, 470, gap_bot, seed, [lead["value"], lead.get("sub", "")], 17, 0.6)
    return y - 10 + ph + 30


def people_card(title, period, items, rows, photos, note="", kicker="Чат·стата"):
    """Топ участников. rows: [{uid, name, value, sub}], первая строка лидер.
    Остальные идут зигзагом: аватарка то слева, то справа, полоса растёт от аватарки к числу на другом краю."""
    n = len(rows)
    sh = Sheet(1150 + 150 * n, seed=n * 7 + 1)
    y = header(sh, kicker, title, period, note)
    peak = rows[0]["value"] or 1
    y = _lead_zone(sh, y, rows[0], photos, items)
    sh.keep(y - 60, y)

    for i, r in enumerate(rows[1:], 2):
        frac = r["value"] / peak
        s = int(30 + 36 * frac ** 1.3)
        av = max(58, s + 18)
        left = i % 2 == 0
        base_ = y + int(s * 0.78)
        col = dominant(photos.get(r["uid"]), r["uid"])
        vf = font("black", int(s * 0.92))
        vt = num(r["value"])
        vw = sh.tw(vt, vf)
        rank = f"{i:02d}"
        rf = font("monob", 28)
        rw = sh.tw(rank, rf)
        ax = PAD if left else W - PAD - av
        # огромная блеклая цифра места за аватаркой
        gf = font("black", int(av * 1.9))
        sh.d.text((PAD - 8 if left else W - PAD + 8, y + av * 0.92), rank, font=gf, fill=fx.scale(col, 0.17),
                  anchor="ls" if left else "rs")
        if i <= 3:                                                   # у первой тройки за аватаркой свои лучи
            vec = fx.Vec(ax - av, y - av // 2, av * 3, av * 2)
            fx.crown(vec, ax + av / 2, y + av / 2, av * 0.45, av * 1.25, random.Random(i), count=34, color=col, op=0.85)
            sh.light(vec)
        sh.paste(mosaic(photos.get(r["uid"]), r["name"], av), ax, y)
        sb = base_ + 38
        if left:
            xn = ax + av + 22
            sh.t(xn, base_ - 2, rank, rf, DIM)
            t, f = fit(sh.d, r["name"], W - PAD - vw - 28 - (xn + rw + 14), s, 22, "black" if s >= 46 else "bold")
            sh.t(xn + rw + 14, base_, t, f, INK)
            sh.t(W - PAD, base_, vt, vf, INK, "r")
            if r.get("sub"):
                sh.t(W - PAD, sb, r["sub"], font("monob", 24), DIM, "r")
            strip(sh, xn, sb, max(0.0, W - PAD - max(vw, 70) - 28 - xn) * frac, r["value"], 20, col)
        else:
            xr = ax - 22
            sh.t(xr, base_ - 2, rank, rf, DIM, "r")
            t, f = fit(sh.d, r["name"], xr - rw - 14 - (PAD + vw + 28), s, 22, "black" if s >= 46 else "bold")
            sh.t(xr - rw - 14, base_, t, f, INK, "r")
            sh.t(PAD, base_, vt, vf, INK)
            if r.get("sub"):
                sh.t(PAD, sb, r["sub"], font("monob", 24), DIM)
            strip(sh, xr, sb, max(0.0, xr - (PAD + max(vw, 70) + 28)) * frac, r["value"], 20, col, flip=True)
        y += max(av, base_ - y + 50) + 30
    end = footer(sh, y)
    return finish(sh, end)


def words_card(title, period, items, rows, photos, section_title="", note="", kicker="Чат·стата"):
    """Топ слов. rows: [{word, total, leaders: [(uid, name, n)]}]. Размер слова зависит от числа,
    за главным словом то же слово огромной тенью из знаков."""
    n = len(rows)
    sh = Sheet(1000 + 330 * n, seed=n * 5 + 2)
    y = header(sh, kicker, title, period, note)
    if items:
        y = facts(sh, PAD, y - 20, items[:3], big=58, gap=64) + 40
    if section_title:
        sh.t(PAD, y, section_title.upper(), font("monob", 24), DIM)
        y += 56
    peak = rows[0]["total"] or 1
    inner = W - 2 * PAD
    for i, r in enumerate(rows, 1):
        frac = r["total"] / peak
        hot = i == 1
        if i == 1:
            size, av = 190, 92
        elif i == 2:
            size, av = 108, 64
        elif i == 3:
            size, av = 88, 56
        else:
            size, av = int(44 + 16 * frac), 44
        leaders = r.get("leaders", ())[:3]
        tone = dominant(photos.get(leaders[0][0]), leaders[0][0]) if leaders else DIM
        if hot:
            ghost = text_matrix(clean(r["word"]).upper() or "?", inner, 300, fs=9, seed=1, ghost=True)
            sh.paste(ghost, PAD + (inner - ghost.width) // 2, y - 30)
        cnt = num(r["total"])
        csize = 84 if hot else max(40, int(size * 0.5))
        cf = font("black", csize)
        cw_ = sh.tw(cnt, cf)
        t, f = fit(sh.d, r["word"], inner - cw_ - 44, size, 30, "black")
        wb = y + int(f.size * 0.74)
        sh.t(PAD, wb, t, f, RED if hot else INK)
        sh.t(W - PAD, wb, cnt, cf, RED if hot else SILVER, "r")
        sb = wb + int(f.size * 0.24) + 30
        strip(sh, PAD + 56, sb, (inner - 56) * frac, r["total"], 24 if hot else 20,
              RED if hot else tone)
        sh.t(PAD, sb, f"{i:02d}", font("monob", 26), RED if hot else DIM)
        ly = sb + 26
        chip = inner / 3
        for j, (uid, name, cnt_n) in enumerate(leaders):
            cx = PAD + chip * j
            sh.paste(mosaic(photos.get(uid), name, av, hot=hot and j == 0), cx, ly)
            tx = cx + av + 16
            if av >= 56:
                t, f2 = fit(sh.d, name, chip - av - 36, 30 if av >= 80 else 26, 18, "bold")
                sh.t(tx, ly + int(av * 0.46), t, f2, INK)
                sh.t(tx, ly + int(av * 0.9), num(cnt_n), font("monob", 28 if av >= 80 else 25), DIM)
            else:
                nums = num(cnt_n)
                nfont = font("monob", 24)
                t, f2 = fit(sh.d, name, chip - av - 36 - sh.tw(nums, nfont) - 8, 26, 16, "bold")
                sh.t(tx, ly + int(av * 0.72), t, f2, INK)
                sh.t(tx + sh.tw(t, f2) + 10, ly + int(av * 0.72), nums, nfont, DIM)
        y = ly + (av if leaders else 0) + (50 if i < 3 else 36)
    end = footer(sh, y)
    return finish(sh, end)


def hours_card(data, period, days, day_names, day_full):
    """Когда чат живёт: циферблат-корона на сутки, стена цифр «день × час», дни недели столбцами из цифр."""
    sh = Sheet(3300, seed=11)
    by_hour, by_day, grid = data["by_hour"], data["by_day"], data["grid"]
    total = data["total"] or 1
    peak_h = by_hour.index(max(by_hour))
    peak_d = by_day.index(max(by_day))
    night = round(data["night"] * 100 / total)
    y = header(sh, "Чат·стата", "Когда чат живёт", period, f"дней в сборе: {days}")

    R0, R1 = 130, 300
    cy = y - 40 + 440
    dial(sh, W / 2, cy, R0, R1, by_hour, hour_font=22, label_every=1, parts=True,
         center=f"{peak_h:02d}", center_caption=["самый живой час", f"{num(by_hour[peak_h])} сообщ."],
         glyph_center=True, seed=5)
    y = cy + 440 + 8
    sh.t(W / 2, y, f"луч = сообщений за час · внешнее кольцо = {num(max(by_hour))}, среднее = половина",
         font("mono", 22), DIM, "m")
    y += 76

    y = facts(sh, PAD, y, [(day_full[peak_d], "самый живой день"), (f"{night}%", "ночью (00–06)"),
                           (num(data["total"]), "сообщений за период")], big=60, gap=56) + 40

    # стена цифр: цифра 0..9 = жар ячейки
    y = caption(sh, PAD, y, "День недели × час", "цифра = жар: 0 тихо, 9 пик") + 36
    gx0 = PAD + 70
    px, py = (W - PAD - gx0) / 24, 50
    biggest = max(max(r) for r in grid) or 1
    best = max(((grid[w][h], w, h) for w in range(7) for h in range(24)))
    mf = font("monob", 34)
    sh.guard.append((0, int(y - 14), W, int(y + 7 * py + 64)))

    def level(n_):
        return 0 if not n_ else max(1, min(9, int(math.ceil((n_ / biggest) ** 0.6 * 9))))

    for w in range(7):
        cy_ = y + w * py
        sh.t(PAD, cy_ + 36, day_names[w], font("monob", 32), RED if w == peak_d else SILVER)
        for h in range(24):
            n_ = grid[w][h]
            lv = level(n_)
            x_ = gx0 + (h + 0.5) * px
            if not lv:
                sh.d.text((x_, cy_ + 36), "·", font=mf, fill=TRACK, anchor="ms")
                continue
            col = fx.thermal((lv - 1) / 8)
            if (n_, w, h) == best:
                sh.d.rectangle((gx0 + h * px + 2, cy_ + 2, gx0 + (h + 1) * px - 2, cy_ + py - 4), fill=RED)
                sh.d.text((x_, cy_ + 36), str(lv), font=mf, fill=BLACK, anchor="ms")
            else:
                if lv >= 3:                                          # жаркие ячейки светятся тёмной подложкой
                    sh.d.rectangle((gx0 + h * px + 2, cy_ + 4, gx0 + (h + 1) * px - 2, cy_ + py - 6),
                                   fill=fx.scale(col, 0.08 + 0.025 * lv))
                sh.d.text((x_, cy_ + 36), str(lv), font=mf, fill=col, anchor="ms")
    ty = y + 7 * py
    for h in range(0, 24, 3):
        sh.t(gx0 + (h + 0.5) * px, ty + 34, f"{h:02d}", font("monob", 26), RED if h == peak_h else DIM, "m")
    ly = ty + 92
    sh.t(PAD, ly, "тихо", font("mono", 24), DIM)
    lx = PAD + 82
    for lv in range(1, 10):
        sh.d.text((lx, ly), str(lv), font=font("monob", 32), fill=fx.thermal((lv - 1) / 8), anchor="ls")
        lx += 34
    sh.t(lx + 10, ly, "пик", font("mono", 24), DIM)
    sh.t(W - PAD, ly, f"макс. в ячейке: {num(biggest)}", font("mono", 24), DIM, "r")
    y = ly + 96

    # дни недели: столбцы из цифр, под ними доля
    y = caption(sh, PAD, y, "Сообщения по дням недели", "под днём доля от всех") + 36
    subs = [f"{round(v * 100 / total)}%" for v in by_day]
    y = digit_bars(sh, PAD, y, W - 2 * PAD, 250, by_day, day_names, all_values=True, fs=30,
                   label_size=34, subs=subs) + 40
    end = footer(sh, y)
    return finish(sh, end)


def me_card(data, photo, uid, day_labels):
    """Личная карточка участника, компактная: портрет с короной, цифры, дни, циферблат, слова."""
    sh = Sheet(2700, seed=uid if isinstance(uid, int) else 1)
    words, own = data["words"], data.get("own") or []
    n = num
    sh.t(PAD, 50, "ЧАТ·СТАТА / ДОСЬЕ", font("monob", 24), DIM)
    sh.t(W - PAD, 50, time.strftime("%H:%M"), font("monob", 24), DIM, "r")

    # портрет слева уходит за край, над головой корона, справа имя и место
    PWd, PHt = 640, 620
    top0 = 70
    seed = uid if isinstance(uid, int) else 1
    vec = fx.Vec(0, 0, W, top0 + PHt)
    fx.crown(vec, 250, top0 + 230, 40, 320, random.Random(seed), count=140, up_only=True)
    sh.light(vec)
    portrait = matrix(photo, data["name"], PWd, PHt, 10, hot=True, fade=(0, 0.04, 0.3, 0.14), seed=seed)
    sh.paste(portrait, -70, top0)
    x1 = 470
    lines, nf, ns = wrap(sh.d, data["name"], W - PAD - x1, 66, 40, "black", 3, upper=True)
    ny = top0 + 20 + int(ns * CAP)
    for ln in lines:
        sh.t(x1, ny, ln, nf, INK)
        ny += int(ns * 1.22)
    ny += 4
    if data["rank30"]:
        rt = str(data["rank30"])
        rf = font("black", 230 if sh.tw(rt, font("black", 230)) < 280 else 150)
        by = ny + int(rf.size * CAP) + 30
        bb = sh.t(x1, by, rt, rf, RED)
        sh.t(bb[2] + 26, by - 62, f"место из {data['of30']}", font("bold", 36), INK)
        sh.t(bb[2] + 26, by - 20, "за месяц", font("bold", 36), INK)
        ny = by + 36
    else:
        sh.t(x1, ny + 70, "за месяц не писал(а)", font("bold", 36), INK)
        ny += 110
    sub = f"{data['share']}% сообщений чата" if data["d30"] else ""
    if data["kind"]:
        sub = (sub + " · " if sub else "") + data["kind"]
    if sub:
        t, f = fit(sh.d, sub, W - PAD - x1, 28, 16, "monob")
        sh.t(x1, ny, t, f, SILVER)
    y = top0 + PHt + 10

    trio = [(n(data["d1"]), "за сутки"), (n(data["d7"]), "за неделю"), (n(data["d30"]), "за месяц")]
    y = facts(sh, PAD, y, trio, big=76, gap=70) + 18

    rank_all = f"{data['rank_all']} из {data['of_all']}" if data["rank_all"] else "нет"
    wk = f"{data['week_rank']} из {data['week_of']}" if data["week_rank"] else "не писал(а)"
    wk_label = "место за неделю" + (f", было {data['week_prev']}" if data["week_prev"] else "")
    trend = data["trend"]
    cells = [(n(data["total"]), "всего", INK), (n(data["streak"]), "дней подряд", INK),
             (data["wpm"], "слов на сообщение", INK), (rank_all, "место за всё время", SILVER),
             (trend, "к прошлой неделе", fx.MINT if trend.startswith("+") else (RED if trend.startswith("-") else SILVER)),
             (wk, wk_label, SILVER)]
    colw = (W - 2 * PAD) / 3
    for k, (val, lab, colr) in enumerate(cells):
        cx_, ry = PAD + (k % 3) * colw, y + (k // 3) * 100
        vt, vf = fit(sh.d, str(val), colw - 24, 50, 28, "black")
        sh.t(cx_, ry + int(50 * CAP), vt, vf, colr)
        lt, lf = fit(sh.d, lab.upper(), colw - 24, 21, 14, "monob")
        sh.t(cx_, ry + int(50 * CAP) + 30, lt, lf, DIM)
    y += 2 * 100 + 40

    # сообщения по дням: цифровые столбцы, пунктир = среднее
    avg = round(sum(data["daily"]) / max(1, len(data["daily"])))
    y = caption(sh, PAD, y, "Сообщения по дням", f"28 дней, пунктир = среднее {n(avg)}") + 34
    y = digit_bars(sh, PAD, y, W - 2 * PAD, 210, data["daily"], day_labels, 3, from_end=True, fs=26,
                   label_size=22, guide=avg or None) + 44

    # когда пишет: циферблат слева, любимые слова справа
    peak_h = data["hours"].index(max(data["hours"])) if data["d30"] else 0
    y = caption(sh, PAD, y, "Когда пишет", f"пик в {peak_h:02d}:00") + 20
    r0, r1 = 60, 186
    R = r1 + 92
    cx, cy = PAD + R, y + R + 4
    dial(sh, cx, cy, r0, r1, data["hours"], hour_font=20, label_every=3, center=f"{peak_h:02d}", seed=seed, fs=22, top_n=1)
    wx0 = PAD + 2 * R + 30
    wy = y + 8
    if words:
        sh.t(wx0, wy + 20, "Любимые слова", font("bold", 30), INK)
        wy += 62
        peak = words[0][1] or 1
        for i, (w_, c_) in enumerate(words):
            s = int(26 + 22 * (c_ / peak) ** 1.2)
            cnt = n(c_)
            cf = font("monob", 26)
            t, f = fit(sh.d, w_, W - PAD - wx0 - sh.tw(cnt, cf) - 16, s, 20, "black" if i == 0 else "bold")
            sh.t(wx0, wy + int(f.size * 0.74), t, f, RED if i == 0 else INK)
            sh.t(W - PAD, wy + int(f.size * 0.74), cnt, cf, RED if i == 0 else DIM, "r")
            wy += int(f.size * 0.74) + 22
    if cy + R - wy > 60:                                           # свободный низ колонки: цифры из реальных значений
        data_blocks(sh, wx0, wy + 10, W - PAD, cy + R - 10, seed + 3, [d for d in data["hours"] if d] or ["0"], 17, 0.55)
    y = max(cy + R + 24, wy + 20)

    if own:
        y = caption(sh, PAD, y, "Фирменные слова", "раз · доля от всех таких слов в чате") + 26
        peak = max(p for _, _, p in own) or 1
        x, line_h = PAD, 0
        for i, (w_, c_, pct) in enumerate(own):
            s = int(34 + 20 * (pct / peak) ** 1.2)
            meta = f"{n(c_)}·{pct}%"
            mf_ = font("monob", 22)
            t, f = fit(sh.d, w_, W - 2 * PAD - sh.tw(meta, mf_) - 20, s, 24, "black" if i == 0 else "bold")
            need = sh.tw(t, f) + 10 + sh.tw(meta, mf_) + 36
            if x > PAD and x + need > W - PAD:
                x, y = PAD, y + line_h + 16
                line_h = 0
            base = y + int(f.size * 0.74)
            sh.t(x, base, t, f, RED if i == 0 else INK)
            sh.t(x + sh.tw(t, f) + 10, base, meta, mf_, fx.thermal(0.3 + 0.7 * pct / 100))
            x += need
            line_h = max(line_h, int(f.size * 0.74) + 10)
        y += line_h + 20
    end = footer(sh, y + 6)
    return finish(sh, end)
