"""Оформление всех картинок статистики чата: язык «матрица».

Чёрная плёнка, красный только для главного: лидер, пик, место. Остальное серебристое.
Рамок, плашек и сеток карточек нет. Вместо них четыре собственных приёма:

1. Знаковая матрица. Аватарка раскладывается на моноширинные знаки (цифры и пунктуация),
   плотность знака = яркость пикселя, цвет знака = родной цвет фото. Тени пропадают в чёрном, края рассыпаются.
2. Цифровые столбцы. Столбец графика собран из цифр самого значения, выше значение, выше стопка.
3. Лучи. Сутки как циферблат: 24 луча из цифр, длина луча = число сообщений в этот час.
4. Вес шрифта = вес данных. Размер имени, слова, дня недели растёт вместе с числом.

Модуль ничего не знает про базу и Telegram: ему отдают готовые данные, он возвращает PNG-байты.
Весь текст проходит через Sheet.t(): так видны его рамки, и тесты ловят налезание подписей.
"""
import io
import math
import random
import re
import time
from pathlib import Path

W = 1080
PAD = 56
GRAIN_PX, GRAIN_SIGMA, GRAIN_STEP = 2, 5, 5
CAP = 0.71                     # высота заглавной Fira Sans относительно кегля

BG = (10, 10, 12)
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

HOT_TONES = [None, RED_DEEP, RED_DEEP, RED_MID, RED, RED, RED_HOT, RED_HOT, PALE]
COLD_TONES = [None, TRACK, TRACK, FAINT, FAINT, DIM, DIM, SILVER, INK]
DAY_PARTS = [("ночь", 0, 6), ("утро", 6, 12), ("день", 12, 18), ("вечер", 18, 24)]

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
    """Холст с запоминанием рамок текста: из них видно, не налезли ли подписи друг на друга."""

    def __init__(self, h):
        from PIL import Image, ImageDraw
        self.h = int(h)
        self.im = Image.new("RGB", (W, self.h), BG)
        self.d = ImageDraw.Draw(self.im)
        self.boxes = []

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


def finish(sh, h):
    """Обрезка по высоте, лёгкое плёночное зерно, PNG."""
    from PIL import Image, ImageChops
    global last_boxes
    last_boxes = list(sh.boxes)
    im = sh.im.crop((0, 0, W, int(h)))
    gw, gh = W // GRAIN_PX + 1, int(h) // GRAIN_PX + 1
    noise = Image.effect_noise((gw, gh), GRAIN_SIGMA)
    noise = noise.point(lambda v: 128 + int(round((v - 128) / GRAIN_STEP)) * GRAIN_STEP)
    noise = noise.resize((gw * GRAIN_PX, gh * GRAIN_PX), Image.NEAREST).crop((0, 0, W, int(h)))
    im = ImageChops.add(im, Image.merge("RGB", (noise, noise, noise)), 1.0, -128)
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
    """Клетки аватарки: (яркость, цвет). Цвет берётся из фото, без фото цвета нет (None)."""
    from PIL import Image, ImageDraw, ImageOps
    if photo:
        try:
            src = Image.open(io.BytesIO(photo)).convert("RGB")
            w, h = src.size
            cw_, ch_ = (w, int(w / aspect)) if w / h < aspect else (int(h * aspect), h)
            x0, y0 = (w - cw_) // 2, int((h - ch_) * 0.3)
            src = src.crop((x0, y0, x0 + cw_, y0 + ch_)).resize((cols, rows), Image.LANCZOS)
            src = ImageOps.autocontrast(src, cutoff=1)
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


def matrix(photo, name, w, h, fs, hot=False, fade=(0, 0, 0, 0), seed=0):
    """Портрет из знаков в родных цветах фото (без фото тона по яркости). fade = (слева, сверху, справа, снизу): доля размера, где клетки рассыпаются.
    Возвращает RGBA-картинку примерно w×h."""
    from PIL import Image, ImageDraw
    f = font("monob", fs)
    cw = max(4, int(math.ceil(f.getlength("0"))))
    chh = int(fs * 0.92)
    cols, rows = max(2, w // cw), max(2, h // chh)
    lum, rgb = _cells(photo, name, cols, rows, (cols * cw) / (rows * chh))
    px = lum.load()
    cpx = rgb.load() if rgb is not None else None
    ramp = _ramp(fs)
    tones = HOT_TONES if hot else COLD_TONES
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
            od.text((i * cw, j * chh + chh * 0.84), ch, font=f, fill=col, anchor="ls")
    return out


def mosaic(photo, name, S, hot=False):
    """Маленькая аватарка: цветные квадраты разного размера по яркости. Без фото: буква на тёмном."""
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
    n = max(8, S // 5)
    lum, rgb = _cells(photo, name, n, n, 1.0)
    px = lum.load()
    cpx = rgb.load() if rgb is not None else None
    step = S / n
    tones = HOT_TONES if hot else COLD_TONES
    for j in range(n):
        for i in range(n):
            t = px[i, j] / 255
            lvl = int(t * (_LEVELS - 1) + 0.5)
            if lvl < 1:
                continue
            side = step * (0.45 + 0.55 * t)
            cx, cy = (i + 0.5) * step, (j + 0.5) * step
            col = _lit(cpx[i, j], 120) if cpx is not None else tones[lvl]
            od.rectangle((cx - side / 2, cy - side / 2, cx + side / 2 - 1, cy + side / 2 - 1),
                         fill=col + (255,))
    return out


def strip(sh, x, base, length, seed, fs=20, color=DIM, tail=4):
    """Полоса из цифр: длина = значение. Конец рваный: последние знаки тускнеют."""
    f = font("monob", fs)
    cw = f.getlength("0")
    n = int(length // cw)
    if n < 1:
        return
    seed = re.sub(r"\D", "", str(seed)) or "0"
    s = (seed * (n // len(seed) + 2))[:n]
    cut = max(0, n - tail)
    sh.d.text((x, base), s[:cut], font=f, fill=color, anchor="ls")
    sh.d.text((x + cut * cw, base), s[cut:], font=f, fill=FAINT if color != RED else RED_DEEP, anchor="ls")


# ───────────────────────── цифровые столбцы и лучи ─────────────────────────

def digit_bars(sh, x0, y0, w, h, values, labels, label_every=1, from_end=False, fs=30,
               all_values=False, label_size=24):
    """Столбцы из цифр значения. Пик красный и подписан. Возвращает нижнюю границу вместе с подписями."""
    n = len(values)
    pitch = w / n
    top = max(values) or 1
    peak = values.index(max(values)) if max(values) else -1
    f = font("monob", fs)
    step = int(fs * 0.8)
    base = y0 + h
    rows_max = max(2, (h - 46) // step)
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
            col = (PALE if hot else INK) if k == 0 else (RED if hot else DIM)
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


def burst(sh, cx, cy, r0, r1, values, hour_font=24, parts=True, center=None, caption=None):
    """Сутки лучами: 24 луча из цифр, 00 сверху, дальше по часовой. Пик красный.
    r0 — радиус пустого центра, r1 — длина самого длинного луча. Возвращает радиус подписей."""
    top = max(values) or 1
    peak = values.index(max(values)) if max(values) else -1
    fs = 30
    f = font("monob", fs)
    step = int(fs * 0.86)
    lanes = 2 if r0 >= 120 else 1
    lane_gap = 17
    kmax = max(2, int((r1 - r0 - 20) // step))
    for h in range(24):                                            # рельсы: до куда мог бы дойти луч
        a = math.radians(h * 15)
        sh.d.line([(cx + math.sin(a) * (r0 + 4), cy - math.cos(a) * (r0 + 4)),
                   (cx + math.sin(a) * (r1 + 6), cy - math.cos(a) * (r1 + 6))], fill=(30, 30, 33), width=2)
    for h in range(24):
        a = math.radians(h * 15)
        sx, sy = math.sin(a), -math.cos(a)
        hot = h == peak
        tr = r0 - 14                                              # метка часа на нулевом кольце
        sh.d.rectangle((cx + sx * tr - 2, cy + sy * tr - 2, cx + sx * tr + 2, cy + sy * tr + 2),
                       fill=RED if hot else FAINT)
        v = values[h]
        if not v:
            continue
        cnt = max(1, int(round(kmax * v / top)))
        sv = str(v)
        for lane in range(lanes):                                  # лента из одной или двух дорожек цифр
            digs = ((sv if lane == 0 else sv[::-1]) * (cnt // len(sv) + 1))[:cnt]
            off = (lane - (lanes - 1) / 2) * lane_gap
            for k, ch in enumerate(digs):
                r = r0 + 16 + k * step
                col = (PALE if hot else INK) if k == cnt - 1 else (RED if hot else DIM)
                _rot_glyph(sh, ch, f, cx + sx * r - sy * off, cy + sy * r + sx * off, h * 15, col)
    rr = r1 + 40
    lf = font("monob", hour_font)
    for h in (0, 6, 12, 18):
        a = math.radians(h * 15)
        sh.t(cx + math.sin(a) * rr, cy - math.cos(a) * rr + 8, f"{h:02d}", lf,
             RED if h == peak else DIM, "m")
    if parts:
        for name, a0, b0 in DAY_PARTS:
            a = math.radians((a0 + b0) / 2 * 15)
            sh.t(cx + math.sin(a) * (rr + 6), cy - math.cos(a) * (rr + 6) + 8, name, lf, FAINT, "m")
    if peak >= 0:                                                  # значение пика на конце луча
        a = math.radians(peak * 15)
        tipr = r0 + 16 + (max(1, int(round(kmax))) - 1) * step
        txt = num(values[peak])
        vf = font("black", 34)
        for extra in (46, 70, 94, 118):
            px_, py_ = cx + math.sin(a) * (tipr + extra), cy - math.cos(a) * (tipr + extra)
            bb = sh.d.textbbox((px_, py_ + 12), txt, font=vf, anchor="ms")
            if sh.free(bb, 8):
                sh.t(px_, py_ + 12, txt, vf, RED, "m")
                break
    if center:
        cf = font("black", 58)
        sh.t(cx, cy + 14, center, cf, RED, "m")
        if caption:
            sh.t(cx, cy + 52, caption, font("monob", 21), DIM, "m")
    return rr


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

def people_card(title, period, items, rows, photos, note="", kicker="Чат·стата"):
    """Топ участников. rows: [{uid, name, value, sub}], первая строка лидер."""
    n = len(rows)
    sh = Sheet(1200 + 140 * n + 600)
    y = header(sh, kicker, title, period, note)
    peak = rows[0]["value"] or 1
    lead = rows[0]

    # лидер: портрет из знаков уходит за правый край, слова слева поверх рассыпающихся знаков
    PW, PH = 640, 700
    px0 = W - PW + 90
    ph = int(PH)
    portrait = matrix(photos.get(lead["uid"]), lead["name"], PW, ph, 16, hot=True,
                      fade=(0.46, 0.04, 0, 0.14), seed=lead["uid"] if isinstance(lead["uid"], int) else 1)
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
            sh.t(PAD, ys + int(52 * CAP), vt, vf, SILVER)
            sh.t(PAD + sh.tw(vt, vf) + 18, ys + int(52 * CAP), lab.upper(), font("monob", 24), DIM)
            ys += 52 + 24

    nlines, nf, ns = wrap(sh.d, lead["name"], 560, 66, 36, "black", 2)
    vt, vf = fit(sh.d, num(lead["value"]), 560, 150, 70, "black")
    val_base = y - 10 + ph - 46
    sub_w = 0
    if lead.get("sub"):
        sf = font("black", 54)
        sh.t(PAD + sh.tw(vt, vf) + 26, val_base, lead["sub"], sf, DIM)
        sub_w = 1
    vbb = sh.t(PAD, val_base, vt, vf, RED)
    name_base = vbb[1] - 30
    for ln in reversed(nlines):
        sh.t(PAD, name_base, ln, nf, INK)
        name_base -= int(ns * 1.16)
    sh.t(PAD, name_base + 4, "01", font("monob", 30), RED)
    y = y - 10 + ph + 30

    for i, r in enumerate(rows[1:], 2):
        frac = r["value"] / peak
        s = int(30 + 36 * frac ** 1.3)
        av = max(58, s + 18)
        base_ = y + int(s * 0.78)
        xa = PAD + 62
        xn = xa + av + 24
        vf = font("black", int(s * 0.92))
        vt = num(r["value"])
        vw = sh.tw(vt, vf)
        sh.t(PAD, base_ - 2, f"{i:02d}", font("monob", 28), DIM)
        sh.paste(mosaic(photos.get(r["uid"]), r["name"], av), xa, y)
        sh.t(W - PAD, base_, vt, vf, INK, "r")
        t, f = fit(sh.d, r["name"], W - PAD - vw - 28 - xn, s, 22, "black" if s >= 46 else "bold")
        sh.t(xn, base_, t, f, INK)
        sb = base_ + 38
        if r.get("sub"):
            sh.t(W - PAD, sb, r["sub"], font("monob", 24), DIM, "r")
        strip(sh, xn, sb, max(0.0, (W - PAD - max(vw, 70) - 28 - xn)) * frac, r["value"], 20,
              SILVER if i <= 3 else DIM)
        y += max(av, base_ - y + 50) + 30
    end = footer(sh, y)
    return finish(sh, end)


def words_card(title, period, items, rows, photos, section_title="", note="", kicker="Чат·стата"):
    """Топ слов. rows: [{word, total, leaders: [(uid, name, n)]}]. Размер слова зависит от числа."""
    n = len(rows)
    sh = Sheet(1000 + 330 * n)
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
              RED if hot else SILVER if i <= 3 else DIM)
        sh.t(PAD, sb, f"{i:02d}", font("monob", 26), RED if hot else DIM)
        ly = sb + 26
        leaders = r.get("leaders", ())[:3]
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
    """Когда чат живёт: сутки лучами, матрица «день недели × час», дни недели размером шрифта."""
    sh = Sheet(3400)
    by_hour, by_day, grid = data["by_hour"], data["by_day"], data["grid"]
    peak_h = by_hour.index(max(by_hour))
    peak_d = by_day.index(max(by_day))
    night = round(data["night"] * 100 / data["total"])
    y = header(sh, "Чат·стата", "Когда чат живёт", period, f"дней в сборе: {days}")

    R0, R1 = 136, 370
    rr = R1 + 40
    cy = y - 24 + rr + 20
    burst(sh, W / 2, cy, R0, R1, by_hour, center=f"{peak_h:02d}:00", caption="самый живой час")
    y = cy + rr + 74

    # две цифры по разным краям: пустое место между ними работает как пауза
    fb = font("black", 58)
    dword, dcap = day_full[peak_d], "самый живой день"
    dt, df = fit(sh.d, dword, 520, 58, 34, "black")
    sh.t(PAD, y + int(df.size * CAP), dt, df, INK)
    sh.t(PAD, y + int(df.size * CAP) + 36, dcap.upper(), font("monob", 24), DIM)
    sh.t(W - PAD, y + int(58 * CAP), f"{night}%", fb, INK, "r")
    sh.t(W - PAD, y + int(58 * CAP) + 36, "ночью (00–06)".upper(), font("monob", 24), DIM, "r")
    y += int(58 * CAP) + 36 + 84

    # матрица: знак = количество сообщений в ячейке
    y = caption(sh, PAD, y, "День недели × час", "ярче = больше писали") + 30
    gx0 = PAD + 62
    px, py = (W - PAD - gx0) / 24, 48
    biggest = max(max(r) for r in grid) or 1
    best = max(((grid[w][h], w, h) for w in range(7) for h in range(24)))
    mf = font("monob", 36)
    marks = [("·", TRACK), (".", FAINT), (":", DIM), ("+", SILVER), ("8", RED), ("@", RED)]

    def level(n):
        if not n:
            return 0
        return 1 + min(4, int(((n / biggest) ** 0.6) * 5))

    for w in range(7):
        cy_ = y + w * py
        sh.t(PAD, cy_ + 34, day_names[w], font("monob", 32), RED if w == peak_d else SILVER)
        for h in range(24):
            n_ = grid[w][h]
            ch, col = marks[level(n_)]
            x_ = gx0 + (h + 0.5) * px
            if (n_, w, h) == best:
                sh.d.rectangle((gx0 + h * px + 2, cy_ + 2, gx0 + (h + 1) * px - 2, cy_ + py - 4), fill=RED)
                sh.d.text((x_, cy_ + 36), "@", font=mf, fill=BLACK, anchor="ms")
            else:
                sh.d.text((x_, cy_ + 36), ch, font=mf, fill=col, anchor="ms")
    ty = y + 7 * py
    for h in range(0, 24, 3):
        sh.t(gx0 + (h + 0.5) * px, ty + 34, f"{h:02d}", font("monob", 26), RED if h == peak_h else DIM, "m")
    # легенда: те же знаки, по порядку
    ly = ty + 92
    lf = font("monob", 30)
    sh.t(PAD, ly, "меньше", font("mono", 24), DIM)
    lx = PAD + 112
    for ch, col in marks[1:]:
        sh.d.text((lx, ly), ch, font=lf, fill=col, anchor="ls")
        lx += 40
    sh.t(lx + 8, ly, "больше", font("mono", 24), DIM)
    sh.t(W - PAD, ly, f"макс. в ячейке: {num(biggest)}", font("mono", 24), DIM, "r")
    y = ly + 96

    # дни недели: размер букв = число сообщений
    y = caption(sh, PAD, y, "Сообщения по дням недели") + 34
    top = max(by_day) or 1
    pitch = (W - 2 * PAD) / 7
    base_ = y + 124
    for d_, v in enumerate(by_day):
        size = int(44 + 76 * (v / top) ** 1.2)
        hot = d_ == peak_d
        cx = PAD + (d_ + 0.5) * pitch
        sh.t(cx, base_, day_names[d_], font("black", size), RED if hot else INK, "m")
        sh.t(cx, base_ + 40, num(v), font("monob", 28), RED if hot else DIM, "m")
    y = base_ + 40 + 64
    end = footer(sh, y)
    return finish(sh, end)


def me_card(data, photo, uid, day_labels):
    """Личная карточка участника."""
    sh = Sheet(4200)
    words, own = data["words"], data.get("own") or []
    n = num
    sh.t(PAD, 50, "ЧАТ·СТАТА / ДОСЬЕ", font("monob", 24), DIM)
    sh.t(W - PAD, 50, time.strftime("%H:%M"), font("monob", 24), DIM, "r")

    # портрет слева уходит за край, справа имя и место
    PWd, PHt = 560, 700
    top0 = 80
    portrait = matrix(photo, data["name"], PWd, PHt, 16, hot=True, fade=(0, 0.04, 0.3, 0.14),
                      seed=uid if isinstance(uid, int) else 1)
    sh.paste(portrait, -70, top0)
    x1 = 470
    lines, nf, ns = wrap(sh.d, data["name"], W - PAD - x1, 76, 44, "black", 3, upper=True)
    ny = top0 + 20 + int(ns * CAP)
    for ln in lines:
        sh.t(x1, ny, ln, nf, INK)
        ny += int(ns * 1.22)
    ny += 4
    if data["rank30"]:
        rf = font("black", 270)
        rt = str(data["rank30"])
        rf = font("black", 270 if sh.tw(rt, rf) < 300 else 170)
        by = ny + int(rf.size * CAP) + 40
        bb = sh.t(x1, by, rt, rf, RED)
        cap1 = f"место из {data['of30']}"
        cap2 = "за месяц"
        sh.t(bb[2] + 26, by - 66, cap1, font("bold", 36), INK)
        sh.t(bb[2] + 26, by - 22, cap2, font("bold", 36), INK)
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
    y = top0 + PHt + 36

    # сутки, неделя, месяц: три числа разного веса, без коробок
    trio = [(n(data["d1"]), "за сутки"), (n(data["d7"]), "за неделю"), (n(data["d30"]), "за месяц")]
    y = facts(sh, PAD, y, trio, big=84, gap=70) + 36

    rank_all = f"{data['rank_all']} из {data['of_all']}" if data["rank_all"] else "нет"
    wk = f"{data['week_rank']} из {data['week_of']}" if data["week_rank"] else "не писал(а)"
    wk_label = "место за неделю" + (f", было {data['week_prev']}" if data["week_prev"] else "")
    left = [(n(data["total"]), "всего"), (n(data["streak"]), "дней подряд"), (data["wpm"], "слов на сообщение")]
    right = [(rank_all, "место за всё время"), (data["trend"], "к прошлой неделе"), (wk, wk_label)]
    cap = font("monob", 24)
    for k in range(3):
        for col, (val, lab), x_, off in ((0, left[k], PAD, 0), (1, right[k], 560, 44)):
            vf = font("black", 54)
            vt, vf = fit(sh.d, str(val), 460, 54, 30, "black")
            ry = y + k * 100 + off
            sh.t(x_, ry + int(54 * CAP), vt, vf, INK)
            lt, lf = fit(sh.d, lab.upper(), W - PAD - (x_ + sh.tw(vt, vf) + 20), 24, 16, "monob")
            if x_ + sh.tw(vt, vf) + 20 + sh.tw(lt, lf) <= (520 if col == 0 else W - PAD):
                sh.t(x_ + sh.tw(vt, vf) + 20, ry + int(54 * CAP), lt, lf, DIM)
            else:
                sh.t(x_, ry + int(54 * CAP) + 32, lab.upper(), cap, DIM)
    y += 3 * 100 + 44 + 70

    # сообщения по дням: цифровые столбцы
    y = caption(sh, PAD, y, "Сообщения по дням", "последние 28 дней") + 34
    y = digit_bars(sh, PAD, y, W - 2 * PAD, 230, data["daily"], day_labels, 3, from_end=True, fs=30) + 60

    # когда пишет: циферблат слева, любимые слова справа
    peak_h = data["hours"].index(max(data["hours"])) if data["d30"] else 0
    y = caption(sh, PAD, y, "Когда пишет", f"пик в {peak_h:02d}:00") + 30
    r0, r1 = 84, 246
    rr = r1 + 40
    cx, cy = PAD + rr + 40, y + rr + 18
    burst(sh, cx, cy, r0, r1, data["hours"], hour_font=22, parts=False, center=f"{peak_h:02d}")
    wx0 = cx + rr + 76
    wy = y + 8
    if words:
        sh.t(wx0, wy + 20, "Любимые слова", font("bold", 30), INK)
        wy += 62
        peak = words[0][1] or 1
        for i, (w_, c_) in enumerate(words):
            s = int(28 + 24 * (c_ / peak) ** 1.2)
            cnt = n(c_)
            cf = font("monob", 26)
            t, f = fit(sh.d, w_, W - PAD - wx0 - sh.tw(cnt, cf) - 16, s, 20, "black" if i == 0 else "bold")
            sh.t(wx0, wy + int(f.size * 0.74), t, f, RED if i == 0 else INK)
            sh.t(W - PAD, wy + int(f.size * 0.74), cnt, cf, RED if i == 0 else DIM, "r")
            wy += int(f.size * 0.74) + 24
    y = max(cy + rr + 40, wy + 20)

    if own:
        y = caption(sh, PAD, y, "Фирменные слова") + 24
        peak = max(p for _, _, p in own) or 1
        for i, (w_, c_, pct) in enumerate(own):
            s = int(40 + 26 * (pct / peak) ** 1.2)
            vt = f"{n(c_)} · {pct}% от чата"
            vf = font("monob", 26)
            t, f = fit(sh.d, w_, W - 2 * PAD - sh.tw(vt, vf) - 28, s, 24, "black" if i == 0 else "bold")
            by = y + int(f.size * 0.74)
            sh.t(PAD, by, t, f, RED if i == 0 else INK)
            sh.t(W - PAD, by, vt, vf, DIM, "r")
            strip(sh, PAD, by + 34, (W - 2 * PAD) * pct / 100, c_, 20, RED if i == 0 else DIM)
            y = by + 34 + 36
    end = footer(sh, y + 10)
    return finish(sh, end)
