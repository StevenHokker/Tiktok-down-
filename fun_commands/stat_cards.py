"""Оформление всех картинок статистики чата: язык «красная матрица».

Палитра: чёрный фон с дождём из цифр, красный для данных и главного, белый для текста и деталей.
Никакой дымки и размытия, никаких рамок и плашек. Аватарки раскладываются на знаки в красных
(лидеры) и белых (остальные) тонах, тепловая шкала идёт «тёмно-красный → красный → белый».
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
PAD = 48
CAP = 0.71                     # высота заглавной Fira Sans относительно кегля

BG = fx.BG
TRACK = (52, 18, 22)
FAINT = (112, 70, 72)
DIM = (166, 146, 146)
SILVER = (226, 218, 218)
INK = (255, 250, 248)
RED = (255, 34, 40)
RED_HOT = (255, 92, 80)
RED_MID = (190, 24, 30)
RED_DEEP = (112, 14, 18)
PALE = (255, 232, 226)
BLACK = (8, 6, 7)
ICE, BLUE, VIOLET, AMBER = fx.ICE, fx.BLUE, fx.VIOLET, fx.AMBER

HOT_TONES = [None, RED_DEEP, RED_DEEP, RED_MID, RED, RED, RED_HOT, RED_HOT, PALE]
COLD_TONES = [None, (44, 40, 42), (62, 56, 58), (92, 84, 86), (122, 112, 114), (160, 150, 150),
              (196, 188, 188), (232, 226, 226), (255, 252, 250)]       # белая ступенчатая шкала
SPECKS = [RED, RED, RED_HOT, INK, RED_MID]                              # «битые пиксели» в матрице: красный и белый
DAY_PARTS = [("ночь", 0, 6), ("утро", 6, 12), ("день", 12, 18), ("вечер", 18, 24)]
PART_COLORS = {"ночь": RED_DEEP, "утро": SILVER, "день": RED_MID, "вечер": RED}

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

    def rain(self):
        """Матричный дождь: колонки тусклых красных цифр, у каждой «голова» ярче хвоста.
        Лежит под всем остальным и очень тихий, чтобы не мешать тексту."""
        rnd = random.Random(self.seed * 31 + 7)
        f = font("mono", 15)
        cw, lh = 15, 17
        for c in range(W // cw):
            y = rnd.randint(-260, 40)
            x = c * cw + 2
            while y < self.h:
                seg = rnd.randint(5, 30)
                if rnd.random() < 0.5:
                    for k in range(seg):
                        yy = y + k * lh
                        if yy > self.h:
                            break
                        t = (k + 1) / seg
                        col = fx.scale(RED, 0.07 + 0.30 * t * t)
                        if rnd.random() < 0.07:
                            col = fx.scale(INK, 0.10 + 0.16 * t)
                        self.d.text((x, yy), rnd.choice("0123456789"), font=f, fill=col, anchor="ls")
                    self.d.text((x, y + (seg - 1) * lh), rnd.choice("0123456789"), font=f,
                                fill=fx.scale(RED, 0.5), anchor="ls")
                y += seg * lh + rnd.randint(60, 520)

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
    im.save(buf, "PNG", compress_level=2)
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
            od.rectangle((x, y, x + cw - 1, y + chh - 1), fill=fx.scale(col, 0.24 + 0.2 * t) + (255,))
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
    """Цвет человека в красно-белой палитре. Берётся по номеру, чтобы у каждого был свой, но в гамме карточки."""
    try:
        seed = int(uid)
    except (TypeError, ValueError):
        seed = sum(map(ord, str(uid)))
    return [RED, RED_HOT, (232, 40, 48), SILVER, (255, 150, 140), INK][seed % 6]


def mosaic(photo, name, S, hot=False):
    """Маленькая аватарка: плотные цветные квадраты разного размера по яркости. Без фото: буква на тёмном."""
    from PIL import Image, ImageDraw
    S = int(S)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(out)
    if not photo:
        od.rectangle((0, 0, S - 1, S - 1), fill=(34, 10, 12, 255))
        letter = (clean(name) or "?")[0].upper()
        od.text((S / 2, S * 0.76), letter, font=font("black", int(S * 0.62)),
                fill=RED if hot else INK, anchor="ms")
        return out
    n = max(16, S // 2)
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
            side = step * (0.9 + 0.3 * t)
            cx, cy = (i + 0.5) * step, (j + 0.5) * step
            col = _lit(cpx[i, j], 130) if cpx is not None else tones[lvl]
            if lvl >= 3 and rnd.random() < 0.03:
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
    sh.d.line([(x0, base + 12), (x0 + w, base + 12)], fill=(110, 24, 30), width=2)      # основание столбцов
    if guide:                                                      # пунктир среднего
        gy = base - (max(1, int(math.ceil(rows_max * guide / top))) - 1) * step - int(fs * 0.3)
        for gx in range(int(x0), int(x0 + w), 14):
            sh.d.line([(gx, gy), (gx + 6, gy)], fill=fx.scale(INK, 0.6), width=2)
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
         center_caption=None, glyph_center=False, top_n=3, seed=1, fs=26, arcs_gap=100):
    """Сутки циферблатом: 00 сверху, дальше по часовой. 24 луча из цифр, длина = число сообщений, цвет по
    тепловой шкале. Лишних лучей нет: только кольца (центр, половина максимума, максимум) и по одному лучу на час.
    parts=True: снаружи четыре дуги ночь/утро/день/вечер с долей сообщений. Значения трёх самых высоких часов
    стоят за кольцом, ровно на своём луче. Возвращает половину высоты, которую занял циферблат."""
    top = max(values) or 1
    total = sum(values) or 1
    peak = values.index(max(values)) if max(values) else -1
    arcs_r = r1 + arcs_gap
    R = int(arcs_r + 70) if parts else int(r1 + 80)
    vec = fx.Vec(0, cy - R, W, 2 * R) if parts else fx.Vec(cx - R, cy - R, 2 * R, 2 * R)
    vec.arc(cx, cy, r0, 0, 360, RED, 1.6, 0.9)
    vec.arc(cx, cy, r0 + (r1 - r0) * 0.5, 0, 360, (190, 170, 170), 1.0, 0.3, step=6)   # половина максимума
    vec.arc(cx, cy, r1, 0, 360, (190, 170, 170), 1.2, 0.5)                              # максимум
    for h in range(24):                                                                 # один луч на час
        v = values[h]
        if not v:
            continue
        a = math.radians(h * 15)
        sx, sy = math.sin(a), -math.cos(a)
        tone = RED if h == peak else fx.thermal(0.2 + 0.8 * v / top)
        length = (r1 - r0) * v / top
        vec.line(cx + sx * r0, cy + sy * r0, cx + sx * (r0 + length), cy + sy * (r0 + length), tone, 2.0, 0.95)
        vec.dot(cx + sx * (r0 + length), cy + sy * (r0 + length), 3.6, PALE if h == peak else tone, 1.0)
    if parts:
        for name, a0, b0 in DAY_PARTS:
            vec.arc(cx, cy, arcs_r, a0 * 15 + 3, b0 * 15 - 3, PART_COLORS[name], 8.0, 0.95)
    sh.light(vec)
    sh.guard.append((0, int(cy - R), W, int(cy + R)))

    f = font("monob", fs)
    kmax = max(2, int((r1 - r0 - 20) // int(fs * 0.86)))
    step = int(fs * 0.86)
    lanes = 2 if r0 >= 90 else 1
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
            off = (lane - (lanes - 1) / 2) * 16
            for k, ch in enumerate(digs):
                r = r0 + 16 + k * step
                col = (PALE if h == peak else INK) if k == cnt - 1 else (RED if h == peak else fx.thermal(0.2 + 0.8 * v / top))
                _rot_glyph(sh, ch, f, cx + sx * r - sy * off, cy + sy * r + sx * off, h * 15, col)

    lf = font("monob", hour_font)                                    # часы по кругу
    lab_r = r1 + 30
    for h in range(24):
        if h % label_every:
            continue
        a = math.radians(h * 15)
        sh.t(cx + math.sin(a) * lab_r, cy - math.cos(a) * lab_r + hour_font * 0.36, f"{h:02d}", lf,
             RED if h == peak else DIM, "m")

    order = sorted((h for h in range(24) if values[h]), key=lambda h: -values[h])[:top_n]
    vf = font("black", 30)
    base_off = arcs_r + 24 if parts else r1 + 60
    for h in order:                                                  # значения самых высоких лучей, за кольцом
        a = math.radians(h * 15)
        sx = math.sin(a)
        txt = num(values[h])
        for extra in (base_off, base_off + 16, base_off + 32, base_off + 48):
            px_, py_ = cx + sx * extra, cy - math.cos(a) * extra + 11
            al = "l" if sx > 0.5 else ("r" if sx < -0.5 else "m")
            tw = sh.tw(txt, vf)
            x0_ = px_ if al == "l" else (px_ - tw if al == "r" else px_ - tw / 2)
            bb = sh.d.textbbox((px_, py_), txt, font=vf, anchor={"l": "ls", "r": "rs", "m": "ms"}[al])
            if sh.free(bb, 6) and x0_ >= 8 and x0_ + tw <= W - 8 and bb[1] > 4:
                sh.t(px_, py_, txt, vf, RED if h == peak else SILVER, al)
                break

    if parts:                                                        # доли суток на дугах
        for name, a0, b0 in DAY_PARTS:
            share = round(sum(values[a0:b0]) * 100 / total)
            am = math.radians((a0 + b0) / 2 * 15)
            col = PART_COLORS[name]
            col = RED_HOT if col == RED_DEEP else col                # ночная дуга тёмная, подпись ярче
            for off in (46, 96, 140):
                lx, ly = cx + math.sin(am) * (arcs_r + off), cy - math.cos(am) * (arcs_r + off)
                if sh.free((lx - 46, ly - 38, lx + 46, ly + 36), 4) or off == 140:
                    break
            sh.t(lx, ly - 2, f"{share}%", font("black", 38), col, "m")
            sh.t(lx, ly + 24, name.upper(), font("monob", 21), DIM, "m")
    if glyph_center and center:
        art = text_matrix(center, int(r0 * 1.7), int(r0 * 1.05), fs=9, seed=seed)
        sh.paste(art, cx - art.width / 2, cy - r0 * 0.62)
    elif center:
        sh.t(cx, cy + 14, center, font("black", 52), RED, "m")
    if center_caption:
        for k, line in enumerate(center_caption):
            sh.t(cx, cy + int(r0 * 0.62) + 6 + 24 * k, line, font("monob", 18 if glyph_center else 20),
                 DIM if k else SILVER, "m")
    return R


# ───────────────────────── общие детали ─────────────────────────

def divider(sh, y, seed=3, color=RED_DEEP):
    """Разделитель: бегущая строка цифр во всю ширину, вместо линии."""
    strip(sh, PAD, y, W - 2 * PAD, seed, 15, color, tail=6)


def tag(sh, x, y, text, color=DIM, size=22, mark=RED):
    """Мелкая метка с красным квадратом-маркером. Возвращает правый край."""
    f = font("monob", size)
    sh.d.rectangle((x, y - int(size * 0.62), x + int(size * 0.5), y - int(size * 0.12)), fill=mark)
    bb = sh.t(x + int(size * 0.5) + 10, y, text, f, color)
    return bb[2]


def header(sh, kicker, title, period="", note=""):
    """Метка с маркером и время, крупный заголовок с красным курсором, период. Возвращает y для содержимого."""
    tag(sh, PAD, 44, kicker.upper(), DIM, 22)
    sh.t(W - PAD, 44, time.strftime("%H:%M"), font("monob", 22), RED, "r")
    one = sh.d.textlength(clean(title).upper() or "?", font=font("black", 76)) <= W - 2 * PAD - 40
    lines, f, s = wrap(sh.d, title, W - 2 * PAD - 40, 76 if one else 80, 52, "black", 2, upper=True)
    y = 44 + 26 + int(s * CAP)
    bb = None
    for i, ln in enumerate(lines):
        bb = sh.t(PAD, y, ln, f, INK)
        if i < len(lines) - 1:
            y += int(s * 1.16)
    cw_ = int(s * 0.42)                                              # курсор терминала после заголовка
    sh.d.rectangle((bb[2] + 12, y - int(s * 0.12), bb[2] + 12 + cw_, y), fill=RED)
    y += 44
    pf, nf = font("mono", 24), font("monob", 24)
    pw = sh.tw(period, pf) if period else 0
    nw = sh.tw(note, nf) if note else 0
    if period and note and pw + nw + 40 <= W - 2 * PAD:
        sh.t(PAD, y, period, pf, SILVER)
        sh.t(W - PAD, y, note, nf, RED, "r")
    else:
        if period:
            t, f2 = fit(sh.d, period, W - 2 * PAD, 24, 16, "mono")
            sh.t(PAD, y, t, f2, SILVER)
            if note:
                y += 32
        if note:
            sh.t(PAD, y, note, nf, RED)
    divider(sh, y + 30, seed=len(title) + 11)
    return y + 58


def caption(sh, x, y, title, right="", x1=W - PAD):
    """Название раздела: красный маркер, белый жирный текст и серая пометка справа."""
    rt = ""
    if right:
        rt, rf = fit(sh.d, right, (x1 - x) * 0.42, 22, 15, "mono")
        sh.t(x1, y, rt, rf, DIM, "r")
    nw = sh.tw(rt, font("mono", 22)) + 24 if rt else 0
    sh.d.rectangle((x, y - 22, x + 8, y), fill=RED)
    t, f = fit(sh.d, title, x1 - x - nw - 20, 32, 20, "bold")
    sh.t(x + 20, y, t, f, INK)
    return y + 26


def footer(sh, y, left="Чат·стата"):
    divider(sh, y + 6, seed=17)
    sh.t(PAD, y + 38, left.upper(), font("monob", 20), FAINT)
    sh.t(W - PAD, y + 38, time.strftime("%d.%m.%Y %H:%M"), font("monob", 20), FAINT, "r")
    return y + 64


def facts(sh, x, y, items, big=56, small=None, gap=52, max_w=None):
    """Числа без рамок: значение крупно, подпись мелко под ним, между числами красная косая черта.
    Если не влезают, кегль падает. Возвращает нижнюю границу."""
    max_w = max_w or (W - PAD - x)
    cap = font("monob", 21)
    size = big
    while True:
        f = font("black", size)
        widths = [max(sh.tw(str(v), f), sh.tw(lab.upper(), cap)) for v, lab in items]
        if sum(widths) + gap * (len(items) - 1) <= max_w or size <= 34:
            break
        size -= 4
    cx = x
    for k, ((v, lab), w) in enumerate(zip(items, widths)):
        sh.t(cx, y + int(size * CAP), str(v), f, INK)
        sh.t(cx, y + int(size * CAP) + 30, lab.upper(), cap, RED)
        cx += w + gap
        if k < len(items) - 1:
            sh.t(cx - gap / 2, y + int(size * CAP), "/", font("black", int(size * 0.8)), RED_DEEP, "m")
    return y + int(size * CAP) + 38


# ───────────────────────── карточки ─────────────────────────

def _lead_zone(sh, y, lead, photos, PW=600, PH=370):
    """Лидер: портрет из знаков справа (красный), за головой корона лучей, слева внизу номер, имя и число,
    над ними россыпь цифр. Возвращает нижнюю границу."""
    seed = lead["uid"] if isinstance(lead["uid"], int) else 1
    px0 = W - PW + 70
    vec = fx.Vec(0, max(0, y - 40), W, PH + 80)
    fx.crown(vec, px0 + PW * 0.52, y + 150, 36, 230, random.Random(seed), count=90, up_only=True)
    sh.light(vec)
    portrait = matrix(photos.get(lead["uid"]), lead["name"], PW, PH, 8, hot=True,
                      fade=(0.42, 0.04, 0, 0.14), seed=seed)
    sh.paste(portrait, px0, y)

    nlines, nf, ns = wrap(sh.d, lead["name"], 540, 56, 32, "black", 2)
    vt, vf = fit(sh.d, num(lead["value"]), 520, 124, 64, "black")
    val_base = y + PH - 26
    vbb = sh.t(PAD, val_base, vt, vf, RED)
    if lead.get("sub"):
        sh.t(vbb[2] + 20, val_base, lead["sub"], font("black", 44), SILVER)
    name_base = vbb[1] - 24
    for ln in reversed(nlines):
        sh.t(PAD, name_base, ln, nf, INK)
        name_base -= int(ns * 1.14)
    name_top = name_base - int(ns * 0.7)
    sh.t(PAD, name_base + 2, "01", font("monob", 28), RED)
    if name_top - y > 90:
        data_blocks(sh, PAD, y + 8, 470, name_top - 24, seed, [lead["value"], lead.get("sub", "")], 16, 0.62)
    return y + PH + 18


def people_card(title, period, items, rows, photos, note="", kicker="Чат·стата"):
    """Топ участников. rows: [{uid, name, value, sub}], первая строка лидер.
    Остальные идут одним выровненным списком: место, аватарка, имя и полоса из цифр слева, число и доля справа."""
    n = len(rows)
    sh = Sheet(1000 + 125 * n, seed=n * 7 + 1)
    y = header(sh, kicker, title, period, note)
    if items:
        y = facts(sh, PAD, y - 8, items[:3], big=50, gap=56) + 22
    peak = rows[0]["value"] or 1
    y = _lead_zone(sh, y, rows[0], photos)
    sh.keep(y - 40, y)

    for i, r in enumerate(rows[1:], 2):
        frac = r["value"] / peak
        s = int(26 + 26 * frac ** 1.3)
        av = max(52, s + 12)
        col = RED if i <= 3 else fx.thermal(0.32 + 0.4 * frac)
        base_ = y + int(s * 0.78)
        vf = font("black", int(s * 0.9))
        vt = num(r["value"])
        vw = sh.tw(vt, vf)
        rank = f"{i:02d}"
        gf = font("black", int(av * 1.3))                           # огромная блеклая цифра места за значением
        sh.d.text((W - PAD + 6, y + av * 0.92), rank, font=gf, fill=fx.scale(RED, 0.15), anchor="rs")
        ax = PAD + 50
        if i <= 3:
            vec = fx.Vec(ax - av, y - av // 2, av * 3, av * 2)
            fx.crown(vec, ax + av / 2, y + av / 2, av * 0.45, av * 1.1, random.Random(i), count=26, color=RED, op=0.8)
            sh.light(vec)
        sh.t(PAD, base_ - 2, rank, font("monob", 26), RED if i <= 3 else DIM)
        sh.paste(mosaic(photos.get(r["uid"]), r["name"], av), ax, y)
        xn = ax + av + 18
        t, f = fit(sh.d, r["name"], W - PAD - vw - 28 - xn, s, 22, "black" if s >= 44 else "bold")
        sh.t(xn, base_, t, f, INK)
        sh.t(W - PAD, base_, vt, vf, INK, "r")
        sb = base_ + 32
        if r.get("sub"):
            sh.t(W - PAD, sb, r["sub"], font("monob", 22), RED, "r")
        strip(sh, xn, sb, max(0.0, W - PAD - max(vw, 70) - 28 - xn) * frac, r["value"], 18, col)
        y += max(av, sb - y + 10) + 16
    end = footer(sh, y)
    return finish(sh, end)


def words_card(title, period, items, rows, photos, section_title="", note="", kicker="Чат·стата"):
    """Топ слов. rows: [{word, total, leaders: [(uid, name, n)]}]. Размер слова зависит от числа,
    за главным словом то же слово огромной тенью из знаков."""
    n = len(rows)
    sh = Sheet(760 + 230 * n, seed=n * 5 + 2)
    y = header(sh, kicker, title, period, note)
    if items:
        y = facts(sh, PAD, y - 8, items[:3], big=48, gap=52) + 22
    if section_title:
        tag(sh, PAD, y, section_title.upper(), DIM, 21)
        y += 40
    peak = rows[0]["total"] or 1
    inner = W - 2 * PAD
    for i, r in enumerate(rows, 1):
        frac = r["total"] / peak
        hot = i == 1
        if i == 1:
            size, av = 150, 60
        elif i == 2:
            size, av = 88, 46
        elif i == 3:
            size, av = 70, 42
        else:
            size, av = int(40 + 14 * frac), 36
        leaders = r.get("leaders", ())[:3]
        tone = RED if hot else (fx.thermal(0.34 + 0.4 * frac))
        if hot:
            ghost = text_matrix(clean(r["word"]).upper() or "?", inner, 220, fs=9, seed=1, ghost=True)
            sh.paste(ghost, PAD + (inner - ghost.width) // 2, y - 18)
        cnt = num(r["total"])
        csize = 70 if hot else max(34, int(size * 0.5))
        cf = font("black", csize)
        cw_ = sh.tw(cnt, cf)
        t, f = fit(sh.d, r["word"], inner - cw_ - 40, size, 30, "black")
        wb = y + int(f.size * 0.74)
        sh.t(PAD, wb, t, f, RED if hot else INK)
        sh.t(W - PAD, wb, cnt, cf, RED if hot else SILVER, "r")
        sb = wb + int(f.size * 0.24) + 24
        strip(sh, PAD + 50, sb, (inner - 50) * frac, r["total"], 22 if hot else 18, tone)
        sh.t(PAD, sb, f"{i:02d}", font("monob", 24), RED if hot or i <= 3 else DIM)
        ly = sb + 20
        chip = inner / 3
        for j, (uid, name, cnt_n) in enumerate(leaders):
            cx = PAD + chip * j
            sh.paste(mosaic(photos.get(uid), name, av, hot=hot and j == 0), cx, ly)
            tx = cx + av + 14
            if av >= 56:
                t, f2 = fit(sh.d, name, chip - av - 30, 28, 18, "bold")
                sh.t(tx, ly + int(av * 0.46), t, f2, INK)
                sh.t(tx, ly + int(av * 0.92), num(cnt_n), font("monob", 24), RED)
            else:
                nums = num(cnt_n)
                nfont = font("monob", 22)
                t, f2 = fit(sh.d, name, chip - av - 30 - sh.tw(nums, nfont) - 8, 24, 15, "bold")
                sh.t(tx, ly + int(av * 0.7), t, f2, INK)
                sh.t(tx + sh.tw(t, f2) + 8, ly + int(av * 0.7), nums, nfont, RED if hot else DIM)
        y = ly + (av if leaders else 0) + (36 if i < 3 else 26)
    end = footer(sh, y)
    return finish(sh, end)


def hours_card(data, period, days, day_names, day_full):
    """Когда чат живёт: циферблат на сутки, стена цифр «день × час», дни недели столбцами из цифр."""
    sh = Sheet(2600, seed=11)
    by_hour, by_day, grid = data["by_hour"], data["by_day"], data["grid"]
    total = data["total"] or 1
    peak_h = by_hour.index(max(by_hour))
    peak_d = by_day.index(max(by_day))
    night = round(data["night"] * 100 / total)
    y = header(sh, "Чат·стата", "Когда чат живёт", period, f"дней в сборе: {days}")

    R0, R1 = 92, 226
    cy = y + 372
    half = dial(sh, W / 2, cy, R0, R1, by_hour, hour_font=21, label_every=1, parts=True,
                center=f"{peak_h:02d}", center_caption=["самый живой час", f"{num(by_hour[peak_h])} сообщ."],
                glyph_center=True, seed=5, fs=24, arcs_gap=100)
    y = cy + 404
    sh.t(W / 2, y, f"луч = сообщений за час · внешнее кольцо = {num(max(by_hour))}, среднее = половина",
         font("mono", 20), DIM, "m")
    y += 50

    y = facts(sh, PAD, y, [(day_full[peak_d], "самый живой день"), (f"{night}%", "ночью (00–06)"),
                           (num(data["total"]), "сообщений за период")], big=52, gap=50) + 44

    # стена цифр: цифра 0..9 = жар ячейки
    y = caption(sh, PAD, y, "День недели × час", "цифра = жар: 0 тихо, 9 пик") + 26
    gx0 = PAD + 62
    px, py = (W - PAD - gx0) / 24, 42
    biggest = max(max(r) for r in grid) or 1
    best = max(((grid[w][h], w, h) for w in range(7) for h in range(24)))
    mf = font("monob", 30)
    sh.guard.append((0, int(y - 14), W, int(y + 7 * py + 52)))

    def level(n_):
        return 0 if not n_ else max(1, min(9, int(math.ceil((n_ / biggest) ** 0.6 * 9))))

    for w in range(7):
        cy_ = y + w * py
        sh.t(PAD, cy_ + 31, day_names[w], font("monob", 28), RED if w == peak_d else SILVER)
        for h in range(24):
            n_ = grid[w][h]
            lv = level(n_)
            x_ = gx0 + (h + 0.5) * px
            if not lv:
                sh.d.text((x_, cy_ + 31), "·", font=mf, fill=TRACK, anchor="ms")
                continue
            col = fx.thermal((lv - 1) / 8)
            if (n_, w, h) == best:
                sh.d.rectangle((gx0 + h * px + 2, cy_ + 2, gx0 + (h + 1) * px - 2, cy_ + py - 3), fill=RED)
                sh.d.text((x_, cy_ + 31), str(lv), font=mf, fill=BLACK, anchor="ms")
            else:
                if lv >= 3:                                          # жаркие ячейки светятся тёмной подложкой
                    sh.d.rectangle((gx0 + h * px + 2, cy_ + 3, gx0 + (h + 1) * px - 2, cy_ + py - 5),
                                   fill=fx.scale(col, 0.08 + 0.025 * lv))
                sh.d.text((x_, cy_ + 31), str(lv), font=mf, fill=col, anchor="ms")
    ty = y + 7 * py
    for h in range(0, 24, 3):
        sh.t(gx0 + (h + 0.5) * px, ty + 30, f"{h:02d}", font("monob", 23), RED if h == peak_h else DIM, "m")
    ly = ty + 76
    sh.t(PAD, ly, "тихо", font("mono", 22), DIM)
    lx = PAD + 74
    for lv in range(1, 10):
        sh.d.text((lx, ly), str(lv), font=font("monob", 28), fill=fx.thermal((lv - 1) / 8), anchor="ls")
        lx += 31
    sh.t(lx + 8, ly, "пик", font("mono", 22), DIM)
    sh.t(W - PAD, ly, f"макс. в ячейке: {num(biggest)}", font("mono", 22), DIM, "r")
    y = ly + 62

    # дни недели: столбцы из цифр, под ними доля
    y = caption(sh, PAD, y, "Сообщения по дням недели", "под днём доля от всех") + 28
    subs = [f"{round(v * 100 / total)}%" for v in by_day]
    y = digit_bars(sh, PAD, y, W - 2 * PAD, 200, by_day, day_names, all_values=True, fs=27,
                   label_size=30, subs=subs) + 22
    end = footer(sh, y)
    return finish(sh, end)


def me_card(data, photo, uid, day_labels):
    """Личная карточка участника, компактная: портрет с короной, цифры, дни, циферблат, слова."""
    sh = Sheet(2300, seed=uid if isinstance(uid, int) else 1)
    words, own = data["words"], data.get("own") or []
    n = num
    # портрет слева уходит за край, над головой корона, справа имя и место
    PWd, PHt = 600, 500
    top0 = 62
    seed = uid if isinstance(uid, int) else 1
    vec = fx.Vec(0, 0, W, top0 + PHt)
    fx.crown(vec, 240, top0 + 190, 36, 250, random.Random(seed), count=100, up_only=True)
    sh.light(vec)
    portrait = matrix(photo, data["name"], PWd, PHt, 8, hot=True, fade=(0, 0.04, 0.3, 0.14), seed=seed)
    sh.paste(portrait, -70, top0)
    tag(sh, PAD, 44, "ЧАТ·СТАТА / ДОСЬЕ", SILVER, 22)             # метка поверх портрета
    sh.t(W - PAD, 44, time.strftime("%H:%M"), font("monob", 22), RED, "r")
    x1 = 460
    lines, nf, ns = wrap(sh.d, data["name"], W - PAD - x1, 60, 36, "black", 3, upper=True)
    ny = top0 + 14 + int(ns * CAP)
    for ln in lines:
        sh.t(x1, ny, ln, nf, INK)
        ny += int(ns * 1.2)
    ny += 4
    if data["rank30"]:
        rt = str(data["rank30"])
        rf = font("black", 190 if sh.tw(rt, font("black", 190)) < 250 else 130)
        by = ny + int(rf.size * CAP) + 22
        bb = sh.t(x1, by, rt, rf, RED)
        sh.t(bb[2] + 22, by - 54, f"место из {data['of30']}", font("bold", 32), INK)
        sh.t(bb[2] + 22, by - 16, "за месяц", font("bold", 32), INK)
        ny = by + 30
    else:
        sh.t(x1, ny + 60, "за месяц не писал(а)", font("bold", 32), INK)
        ny += 96
    sub = f"{data['share']}% сообщений чата" if data["d30"] else ""
    if data["kind"]:
        sub = (sub + " · " if sub else "") + data["kind"]
    if sub:
        t, f = fit(sh.d, sub, W - PAD - x1, 26, 15, "monob")
        sh.t(x1, ny, t, f, SILVER)
    y = top0 + PHt + 4

    trio = [(n(data["d1"]), "за сутки"), (n(data["d7"]), "за неделю"), (n(data["d30"]), "за месяц")]
    y = facts(sh, PAD, y, trio, big=62, gap=60) + 8

    rank_all = f"{data['rank_all']} из {data['of_all']}" if data["rank_all"] else "нет"
    wk = f"{data['week_rank']} из {data['week_of']}" if data["week_rank"] else "не писал(а)"
    wk_label = "место за неделю" + (f", было {data['week_prev']}" if data["week_prev"] else "")
    trend = data["trend"]
    cells = [(n(data["total"]), "всего", INK), (n(data["streak"]), "дней подряд", INK),
             (data["wpm"], "слов на сообщение", INK), (rank_all, "место за всё время", SILVER),
             (trend, "к прошлой неделе", INK if trend.startswith("+") else (RED if trend.startswith("-") else SILVER)),
             (wk, wk_label, SILVER)]
    colw = (W - 2 * PAD) / 3
    for k, (val, lab, colr) in enumerate(cells):
        cx_, ry = PAD + (k % 3) * colw, y + (k // 3) * 84
        vt, vf = fit(sh.d, str(val), colw - 20, 44, 26, "black")
        sh.t(cx_, ry + int(44 * CAP), vt, vf, colr)
        lt, lf = fit(sh.d, lab.upper(), colw - 20, 19, 13, "monob")
        sh.t(cx_, ry + int(44 * CAP) + 27, lt, lf, RED)
    y += 2 * 84 + 22

    # сообщения по дням: цифровые столбцы, пунктир = среднее
    avg = round(sum(data["daily"]) / max(1, len(data["daily"])))
    y = caption(sh, PAD, y, "Сообщения по дням", f"28 дней, пунктир = среднее {n(avg)}") + 26
    y = digit_bars(sh, PAD, y, W - 2 * PAD, 170, data["daily"], day_labels, 3, from_end=True, fs=24,
                   label_size=20, guide=avg or None) + 28

    # когда пишет: циферблат слева, любимые слова справа
    peak_h = data["hours"].index(max(data["hours"])) if data["d30"] else 0
    y = caption(sh, PAD, y, "Когда пишет", f"пик в {peak_h:02d}:00") + 14
    r0, r1 = 54, 168
    R = r1 + 80
    cx, cy = PAD + R + 26, y + R
    dial(sh, cx, cy, r0, r1, data["hours"], hour_font=19, label_every=3, center=f"{peak_h:02d}", seed=seed,
         fs=21, top_n=1)
    wx0 = cx + r1 + 150
    wy = y + 4
    if words:
        sh.t(wx0, wy + 20, "Любимые слова", font("bold", 28), INK)
        wy += 54
        peak = words[0][1] or 1
        for i, (w_, c_) in enumerate(words):
            s = int(24 + 20 * (c_ / peak) ** 1.2)
            cnt = n(c_)
            cf = font("monob", 24)
            t, f = fit(sh.d, w_, W - PAD - wx0 - sh.tw(cnt, cf) - 14, s, 18, "black" if i == 0 else "bold")
            sh.t(wx0, wy + int(f.size * 0.74), t, f, RED if i == 0 else INK)
            sh.t(W - PAD, wy + int(f.size * 0.74), cnt, cf, RED if i == 0 else DIM, "r")
            wy += int(f.size * 0.74) + 18
    if cy + R - wy > 60:                                           # свободный низ колонки: цифры из реальных значений
        data_blocks(sh, wx0, wy + 10, W - PAD, cy + R - 10, seed + 3, [d for d in data["hours"] if d] or ["0"], 16, 0.55)
    y = max(cy + R + 36, wy + 14)

    if own:
        y = caption(sh, PAD, y, "Фирменные слова", "раз · доля от всех таких слов в чате") + 22
        peak = max(p for _, _, p in own) or 1
        x, line_h = PAD, 0
        for i, (w_, c_, pct) in enumerate(own):
            s = int(30 + 18 * (pct / peak) ** 1.2)
            meta = f"{n(c_)}·{pct}%"
            mf_ = font("monob", 20)
            t, f = fit(sh.d, w_, W - 2 * PAD - sh.tw(meta, mf_) - 20, s, 22, "black" if i == 0 else "bold")
            need = sh.tw(t, f) + 10 + sh.tw(meta, mf_) + 30
            if x > PAD and x + need > W - PAD:
                x, y = PAD, y + line_h + 12
                line_h = 0
            base = y + int(f.size * 0.74)
            sh.t(x, base, t, f, RED if i == 0 else INK)
            sh.t(x + sh.tw(t, f) + 10, base, meta, mf_, fx.thermal(0.3 + 0.7 * pct / 100))
            x += need
            line_h = max(line_h, int(f.size * 0.74) + 8)
        y += line_h + 14
    end = footer(sh, y)
    return finish(sh, end)
