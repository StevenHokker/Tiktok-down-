"""Оформление всех картинок статистики чата: «чёрный собор» в красно-белой гамме, memento mori.

Палитра прежняя: чёрное, красное для данных и главного, белое для текста. Язык другой, вместо цифровой матрицы
гравюра и часовое дело:

1. Портреты. Аватарка стоит в раме: лидер и автор личной карточки в стрельчатом окне с рогатой головой над ним и
   сигилом позади, остальные в круглых камеях с двойным кольцом. Фото тонируются под гамму карточки.
2. Циферблат. Сутки это часы: ободок с минутной дорожкой, часы на ободе, лучи-«дофины» разной длины вместо стрелок,
   пиковый час это стрелка с кольцом Бреге, снаружи глава с четырьмя частями суток. Череп на полуночи, пентаграмма на полудне.
3. Графики. «День × час» ромбами (больше и ярче ромб, больше сообщений), дни недели стрельчатыми столбами,
   доли участников тонким клинком с ромбом на конце.
4. Знаки. Черепа, пентаграммы и рогатые головы стоят только там, где не мешают: в метках, разделителях, рамах и фоне.
   Под надписями и графиками фон приглушается (stat_fx.quiet_mask), читать ничто не мешает.

Модуль ничего не знает про базу и Telegram: ему отдают готовые данные, он возвращает PNG-байты.
Весь текст проходит через Sheet.t(): так видны его рамки, и тесты ловят налезание подписей.
"""
import io
import math
import re
import time
from pathlib import Path

import numpy as np

from fun_commands.stats import stat_fx as fx
from fun_commands.stats import stat_orn as orn

W = 1080
PAD = 48
CAP = 0.71                     # высота заглавной Fira Sans относительно кегля

BG = fx.BG
TRACK = (52, 18, 22)
FAINT = (132, 100, 102)
DIM = (176, 160, 160)
LABEL = (196, 184, 184)         # подписи: светлые, читаются с телефона
SILVER = (226, 218, 218)
INK = (255, 250, 248)
RED = (255, 34, 40)
RED_HOT = (255, 92, 80)
RED_MID = (190, 24, 30)
RED_DEEP = (112, 14, 18)
PALE = (255, 232, 226)
BLACK = (8, 6, 7)
ICE, BLUE, VIOLET, AMBER = fx.ICE, fx.BLUE, fx.VIOLET, fx.AMBER

DAY_PARTS = [("ночь", 0, 6), ("утро", 6, 12), ("день", 12, 18), ("вечер", 18, 24)]
PART_COLORS = {"ночь": RED_DEEP, "утро": SILVER, "день": RED_MID, "вечер": RED}

last_boxes = []                # рамки текста последней картинки: тесты проверяют, что надписи не налезают


def times(n):
    """«раз» или «раза»: 1 раз, 2 раза, 5 раз, 21 раз, 12 раз."""
    n = abs(int(n))
    return "раза" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "раз"


def days_text(n):
    """«за 1 день», «за 3 дня», «за 30 дней»."""
    n = abs(int(n))
    word = "дня" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else (
        "день" if n % 10 == 1 and n % 100 != 11 else "дней")
    return f"за {n} {word}"

# ───────────────────────── шрифты ─────────────────────────

_DIR = Path(__file__).resolve().parent.parent / "fonts"
_FILES = {
    "black": "FiraSans-Black.ttf", "bold": "FiraSans-Bold.ttf", "med": "FiraSans-Medium.ttf",
    "forum": "Forum-Regular.ttf",
}
_FALLBACK = {
    "black": ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf"],
    "bold": ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf"],
    "med": ["DejaVuSans.ttf", "NotoSans-Regular.ttf", "Roboto-Regular.ttf"],
    "forum": ["DejaVuSerif.ttf", "NotoSerif-Regular.ttf", "DejaVuSans.ttf"],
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


_caps = {}


def cap(role):
    """Высота заглавной относительно кегля для шрифта role."""
    if role not in _caps:
        try:
            bb = font(role, 200).getbbox("H", anchor="ls")
            _caps[role] = max(0.5, min(0.9, -bb[1] / 200.0))
        except Exception:
            _caps[role] = CAP
    return _caps[role]


def clean(text):
    from internals import glyphs
    return glyphs.clean(text)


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

def solid(size, color):
    from PIL import Image
    return Image.new("RGB", size, tuple(color[:3]))


class Sheet:
    """Холст с запоминанием рамок текста: из них видно, не налезли ли подписи друг на друга.
    guard: прямоугольники графиков, под ними фон тише.
    quiet: места, где фон тоже гасится (портреты, рамы)."""

    def __init__(self, h, seed=1):
        from PIL import Image, ImageDraw
        self.h = int(h)
        self.seed = int(seed) % 100000
        self.im = Image.new("RGB", (W, self.h), (0, 0, 0))          # фон добавится в finish(): он зависит от рамок текста
        from internals import glyphs
        self.d = glyphs.draw_on(self.im)
        self.boxes = []
        self.guard = []
        self.quiet = []

    def tw(self, s, f):
        return self.d.textlength(s, font=f)

    def t(self, x, y, s, f, fill, align="l", stroke=0):
        """Текст по базовой линии: вёрстка не зависит от высоты шрифта. stroke: чёрная обводка, чтобы буквы
        читались поверх тонких линий графика. Возвращает рамку текста."""
        anchor = {"l": "ls", "r": "rs", "m": "ms"}[align]
        self.d.text((x, y), s, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=(0, 0, 0))
        bb = self.d.textbbox((x, y), s, font=f, anchor=anchor)
        self.boxes.append(bb)
        return bb

    def tracked_w(self, s, f, sp):
        return sum(self.d.textlength(c, font=f) for c in s) + sp * max(0, len(s) - 1)

    def tt(self, x, y, s, f, fill, sp=2.0, align="l"):
        """Текст с разрядкой: так набирают мелкие подписи в гравюре."""
        w = self.tracked_w(s, f, sp)
        x0 = x if align == "l" else (x - w if align == "r" else x - w / 2)
        cx = x0
        for c in s:
            self.d.text((cx, y), c, font=f, fill=fill, anchor="ls")
            cx += self.d.textlength(c, font=f) + sp
        bb = self.d.textbbox((x0, y), s, font=f, anchor="ls")
        bb = (int(bb[0]), int(bb[1]), int(x0 + w) + 1, int(bb[3]))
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
        """RGBA-картинка на лист (обычное наложение)."""
        self.im.paste(img.convert("RGB"), (int(x), int(y)), img.split()[3])

    def stamp(self, mask, cx, cy, color, op=1.0):
        """Маска знака (L) цветом color, центр в (cx, cy)."""
        a = mask if op >= 1.0 else mask.point(lambda v: int(v * op))
        self.im.paste(solid(mask.size, color), (int(cx - mask.width / 2), int(cy - mask.height / 2)), a)

    def light(self, vec):
        """Векторный слой ложится как свет (screen): тонкие линии светятся на чёрном."""
        from PIL import ImageChops
        layer = vec.render()
        box = (vec.x0, vec.y0, vec.x0 + vec.w, vec.y0 + vec.h)
        region = self.im.crop(box)
        self.im.paste(ImageChops.screen(region, layer), (vec.x0, vec.y0))

    def keep(self, y0, y1):
        """Строки y0..y1 заняты графиком: фон под ними тише."""
        self.guard.append((0, int(y0), W, int(y1)))


def finish(sh, h):
    """Обрезка по высоте, фон собора под приглушением, лёгкая плёнка (NumPy), PNG."""
    global last_boxes
    last_boxes = list(sh.boxes)
    h = int(h)
    im = sh.im.crop((0, 0, W, h))
    bg = fx.background(W, h, sh.seed)
    mask = fx.quiet_mask(W, h, sh.boxes, sh.guard, sh.quiet)
    im = fx.under(im, bg, mask)
    im = fx.post(im, seed=sh.seed)
    buf = io.BytesIO()
    im.save(buf, "PNG", compress_level=2)
    return buf.getvalue()


# ───────────────────────── портреты и рамы ─────────────────────────

_HOT_STOPS = [(0.0, (5, 2, 3)), (0.30, (92, 10, 16)), (0.62, (214, 36, 42)), (0.85, (255, 178, 162)), (1.0, (255, 244, 238))]
_COLD_STOPS = [(0.0, (6, 3, 4)), (0.35, (70, 54, 56)), (0.70, (176, 164, 164)), (1.0, (252, 246, 242))]


def _gradient_map(lum, stops):
    """Яркость 0..1 (H×W) → RGB по ступеням. Гравюрная двухтонная печать в гамме карточки."""
    xs = [s[0] for s in stops]
    out = np.empty(lum.shape + (3,), np.float32)
    for c in range(3):
        out[..., c] = np.interp(lum, xs, [s[1][c] for s in stops])
    return out


def _plate(name, w, h, hot):
    """Без фото: тёмная плита с тонкой штриховкой, бледной пентаграммой и буквой имени."""
    from PIL import Image, ImageDraw
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - w / 2) / (w * 0.7)) ** 2 + ((yy - h * 0.4) / (h * 0.7)) ** 2)
    base = np.clip(1.0 - r, 0, 1) ** 1.4
    col = np.array((70, 10, 14) if hot else (46, 36, 38), np.float32)
    arr = np.zeros((h, w, 3), np.float32) + np.array((8, 4, 5), np.float32) + base[..., None] * col
    hatch = ((xx + yy) % 7 < 1).astype(np.float32)[..., None] * np.array((16, 4, 5) if hot else (14, 11, 11), np.float32)
    arr += hatch
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    d = int(min(w, h) * 0.86)
    star = orn.pentagram(d, 1.6, True, True, True)
    im.paste(solid(star.size, RED_DEEP if hot else (74, 62, 64)), (int((w - d) / 2), int(h * 0.5 - d / 2)), star)
    letter = (clean(name) or "?")[0].upper()
    from internals import glyphs
    glyphs.draw_on(im).text((w / 2, h * 0.5 + min(w, h) * 0.26), letter, font=font("forum", int(min(w, h) * 0.78)),
                            fill=PALE if hot else SILVER, anchor="ms")
    return im


def _tone(photo, name, w, h, hot):
    """Фото под рамку: обрезка по лицу, двухтонная гравюра, мягкая виньетка. Без фото плита с буквой."""
    from PIL import Image, ImageOps
    w, h = int(w), int(h)
    if photo:
        try:
            src = Image.open(io.BytesIO(photo)).convert("L")
            sw, sh_ = src.size
            aspect = w / h
            cw_, ch_ = (sw, int(sw / aspect)) if sw / sh_ < aspect else (int(sh_ * aspect), sh_)
            x0, y0 = (sw - cw_) // 2, int((sh_ - ch_) * 0.25)        # лица обычно в верхней части кадра
            src = src.crop((x0, y0, x0 + cw_, y0 + ch_)).resize((w, h), Image.LANCZOS)
            src = ImageOps.autocontrast(src, cutoff=1)
            lum = (np.asarray(src, np.float32) / 255.0) ** 0.9
            lum = np.clip(lum + np.random.default_rng(w * 31 + h).normal(0, 0.035, lum.shape).astype(np.float32), 0, 1)   # зерно оттиска
            rgb = _gradient_map(lum, _HOT_STOPS if hot else _COLD_STOPS)
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h * 0.46) / (h * 0.62)) ** 2)
            rgb *= (1.0 - 0.55 * np.clip(r - 0.55, 0, 1) ** 1.5)[..., None]
            return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
        except Exception:
            pass
    return _plate(name, w, h, hot)


def _disc(S, inset, k=4):
    from PIL import Image, ImageDraw
    big = Image.new("L", (S * k, S * k), 0)
    ImageDraw.Draw(big).ellipse((inset * k, inset * k, (S - inset) * k - 1, (S - inset) * k - 1), fill=255)
    return big.resize((S, S), Image.LANCZOS)


def _solid_rgba(size, color, alpha):
    from PIL import Image
    im = Image.new("RGBA", size, tuple(color[:3]) + (0,))
    im.putalpha(alpha)
    return im


def _stud(out, cx, cy, d, col):
    """Ромб-заклёпка с тёмной подложкой, чтобы он не сливался с кольцом под ним."""
    pad = 3
    back = orn.diamond(d + 2 * pad, BLACK)
    out.alpha_composite(back, (int(cx - d / 2 - pad), int(cy - d / 2 - pad)))
    out.alpha_composite(orn.diamond(d, col), (int(cx - d / 2), int(cy - d / 2)))


def cameo(photo, name, S, hot=False):
    """Маленькая аватарка: круглая камея в двойном кольце, по сторонам света четыре ромба. S×S, RGBA."""
    from PIL import Image
    S = int(S)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ring = max(2, round(S * 0.04))
    col = RED if hot else SILVER
    out.alpha_composite(_solid_rgba((S, S), col, orn.ring_between(_disc(S, 0), _disc(S, ring))))   # внешнее кольцо
    out.alpha_composite(_solid_rgba((S, S), (14, 4, 6), _disc(S, ring)))                           # тёмный зазор
    pin = max(ring + 3, round(S * 0.11))
    ph = _tone(photo, name, S, S, hot).convert("RGBA")
    ph.putalpha(_disc(S, pin))
    out.alpha_composite(ph)
    if S >= 44:                                                                                   # тонкое внутреннее кольцо
        out.alpha_composite(_solid_rgba((S, S), RED_MID, orn.ring_between(_disc(S, pin - 1), _disc(S, pin))))
    dd = max(7, round(S * 0.14))
    half = dd / 2 + 3
    for cx, cy in ((S / 2, half), (S / 2, S - half), (half, S / 2), (S - half, S / 2)):
        _stud(out, cx, cy, dd, col)
    return out


def portrait_frame(photo, name, w, h, hot=True):
    """Портрет в стрельчатой раме: внешняя линия, тёмный зазор, тонкая внутренняя линия, фото, ромбы на стенах,
    у основания череп. Возвращает RGBA w×(h+26): нижние 26 пикселей это выступающий череп."""
    from PIL import Image
    w, h = int(w), int(h)
    pad = 26
    out = Image.new("RGBA", (w, h + pad), (0, 0, 0, 0))
    col = RED if hot else SILVER
    outer, mid_o, mid_i, inner = (orn.lancet(w, h, i) for i in (0, 4, 10, 17))
    out.alpha_composite(_solid_rgba((w, h), (14, 4, 6), outer), (0, 0))
    ph = _tone(photo, name, w, h, hot).convert("RGBA")
    ph.putalpha(inner)
    out.alpha_composite(ph, (0, 0))
    out.alpha_composite(_solid_rgba((w, h), col, orn.ring_between(outer, mid_o)), (0, 0))         # внешняя линия
    out.alpha_composite(_solid_rgba((w, h), RED_MID, orn.ring_between(mid_i, orn.lancet(w, h, 11.5))), (0, 0))
    ya = w * math.sin(math.radians(60))
    for x in (2, w - 2):                                                                          # ромбы на стенах
        for y in (ya + 24, h * 0.80):
            _stud(out, x, y, 14, col)
    cx, cy = w // 2, h
    plate = _disc(52, 0)                                                                          # печать с черепом у основания
    out.alpha_composite(_solid_rgba((52, 52), BLACK, plate), (cx - 26, cy - 26))
    out.alpha_composite(_solid_rgba((52, 52), col, orn.ring_between(plate, _disc(52, 2.5))), (cx - 26, cy - 26))
    sk, _ = orn.skull(28, 1.4)
    out.alpha_composite(_solid_rgba(sk.size, PALE if hot else INK, sk), (cx - 14, cy - 16))
    return out


def crest(sh, cx, y_bottom, w=64, hot=True):
    """Венец над рамой: барочный вензель-корона и в его середине рогатый череп с третьим глазом (кость, чёрные впадины,
    красный глаз). y_bottom это вершина стрельчатой рамы. w это ширина венца. Возвращает верхнюю границу."""
    from PIL import ImageChops
    cr = orn.crown(int(w), 1.7)
    s_ = w / 2.2
    cyc = y_bottom + 0.12 * s_ - cr.height / 2
    sh.stamp(cr, cx, cyc, PALE if hot else SILVER, 0.92)
    sw = int(w * 0.50)
    m = orn.ram_skull(sw, 1.5)
    cyk = y_bottom - m["fill"].height / 2 + 10
    bone = (212, 202, 198) if hot else (200, 196, 196)
    sh.stamp(m["fill"].point(lambda v: 255 if v > 8 else 0), cx, cyk, BLACK)                # подложка: скрывает линии за черепом
    sh.stamp(orn.grit(m["fill"], 0.16, sw, 2), cx, cyk, bone, 0.95)
    sh.stamp(m["cut"], cx, cyk, BLACK)
    sh.stamp(m["detail"], cx, cyk, (14, 6, 7), 0.9)
    sh.stamp(m["outline"], cx, cyk, PALE if hot else INK)
    sh.stamp(m["glow"], cx, cyk, RED)
    return cyc - cr.height / 2


def thorns_and_roses(sh, fx0, top, FW, FH, seed=3):
    """Терновая лоза вдоль стен рамы и по розе в нижних углах: как на референсе с шипастым венцом."""
    vh = int(FH * 0.62)
    for sgn, x in ((-1, fx0 - 14), (1, fx0 + FW + 14)):
        v = orn.thorn_vine(40, vh, seed + (0 if sgn < 0 else 5), 1.5)
        sh.stamp(v, x, top + FH - vh / 2 + 14, SILVER, 0.8)
    for x, d in ((fx0 + 6, 74), (fx0 + FW - 6, 62)):
        rs = orn.rose(d, 1.7)
        sh.stamp(orn.ring_between(_disc(d - 4, 0), _disc(d - 4, 0)), x, top + FH, BLACK)
        sh.im.paste(solid(rs.size, BLACK), (int(x - d / 2), int(top + FH - d / 2 + 4)), _disc(d, 2))
        sh.stamp(rs, x, top + FH + 4, RED_HOT)


def sigil_behind(sh, cx, cy, d, op=0.5, color=RED_MID):
    """Большой круг-сигил за портретом: бледный, чтобы рама читалась поверх него."""
    sh.stamp(orn.sigil(int(d), 1.6), cx, cy, color, op)


# ───────────────────────── знаки и линии ─────────────────────────

def strip(sh, x, base, length, seed=0, fs=18, color=DIM, tail=4, flip=False):
    """Клинок: тонкая линия, расширяющаяся к концу, на конце ромб. Длина = значение.
    flip: растёт справа налево (x это правый край). seed, fs, tail оставлены для совместимости со старым вызовом."""
    length = float(length)
    if length < 8:
        return
    x0 = x - length if flip else x
    dirn = -1 if flip else 1
    vec = fx.Vec(int(x0) - 14, int(base) - 20, int(length) + 28, 28)
    y = base - 7
    tip = x + dirn * length
    vec.poly([(x, y - 0.4), (tip - dirn * 8, y - 1.8), (tip - dirn * 8, y + 1.8), (x, y + 0.4)], color, 0.95)
    vec.poly([(tip, y), (tip - dirn * 8, y - 4.4), (tip - dirn * 15, y), (tip - dirn * 8, y + 4.4)], color, 1.0)
    vec.dot(x, y, 2.0, color, 0.8)
    sh.light(vec)
    sh.quiet.append((x0, base - 18, x0 + length, base + 2))


def spires(sh, x0, y0, w, h, values, labels, label_every=1, from_end=False, all_values=False, label_size=24,
           subs=None, guide=None, fs=None):
    """Столбцы-ланцеты: каждый столб с острой стрельчатой вершиной, высота = значение, цвет по тепловой шкале.
    Пик красный с белым контуром и подписан. subs: вторая строка под подписью (доля). guide: пунктир среднего.
    Возвращает нижнюю границу вместе с подписями."""
    n = len(values)
    pitch = w / n
    top = max(values) or 1
    peak = values.index(max(values)) if max(values) else -1
    bw = min(64.0, pitch * 0.6)
    apex = bw * math.sin(math.radians(60))
    base = y0 + h
    room = h - 46
    sh.guard.append((0, int(y0), W, int(base + 50)))
    vec = fx.Vec(int(x0) - 20, int(y0) - 24, int(w) + 40, int(h) + 80)
    vec.line(x0, base + 12, x0 + w, base + 12, RED_DEEP, 2.0, 1.0)                       # основание
    vec.line(x0, base + 17, x0 + w, base + 17, RED_DEEP, 1.0, 0.7)
    if guide:                                                                           # пунктир среднего
        gy = base - max(apex + 6, room * guide / top)
        for gx in range(int(x0), int(x0 + w), 14):
            vec.line(gx, gy, gx + 6, gy, fx.scale(INK, 0.6), 1.6, 1.0)
    heights = []
    for i, v in enumerate(values):
        cx = x0 + (i + 0.5) * pitch
        hot = i == peak
        if not v:
            vec.poly([(cx, base + 4), (cx + 4, base + 8), (cx, base + 12), (cx - 4, base + 8)], RED_DEEP, 1.0)
            heights.append(None)
            continue
        H = max(apex + 10, room * v / top)
        col = RED if hot else fx.thermal(0.25 + 0.6 * v / top)
        yw = base - H + apex                                                              # пяты арки
        pts = [(cx - bw / 2, base), (cx - bw / 2, yw)]
        pts += [(cx + bw / 2 + bw * math.cos(math.radians(a)), yw - bw * math.sin(math.radians(a)))
                for a in range(180, 119, -6)]                                             # левая дуга
        pts += [(cx - bw / 2 + bw * math.cos(math.radians(a)), yw - bw * math.sin(math.radians(a)))
                for a in range(60, -1, -6)]                                               # правая дуга
        pts += [(cx + bw / 2, yw), (cx + bw / 2, base)]
        vec.poly(pts, col, 0.34 if hot else 0.24)
        vec.path(pts + [pts[0]], PALE if hot else col, 2.2 if hot else 1.8, 1.0)
        vec.line(cx, base - 4, cx, base - H + apex * 0.62, col, 1.0, 0.55)                # средник окна
        heights.append(base - H)
    sh.light(vec)
    for i, v in enumerate(values):
        if heights[i] is None:
            continue
        hot = i == peak
        if hot or all_values:
            cx = x0 + (i + 0.5) * pitch
            lf = font("forum", 40 if hot else 30)
            txt = num(v)
            lx = min(max(cx, x0 + sh.tw(txt, lf) / 2), x0 + w - sh.tw(txt, lf) / 2)
            sh.t(lx, heights[i] - 12, txt, lf, RED if hot else SILVER, "m")
    ly = base + 40
    for i, lab in enumerate(labels):
        if label_every == 1 or ((n - 1 - i) if from_end else i) % label_every == 0:
            sh.t(x0 + (i + 0.5) * pitch, ly, lab, font("forum", label_size + 4), RED if i == peak else LABEL, "m")
    if subs:
        for i, sub in enumerate(subs):
            sh.t(x0 + (i + 0.5) * pitch, ly + 30, sub, font("med", 22), RED if i == peak else DIM, "m")
        ly += 30
    return ly + 12


def lozenge_wall(sh, x0, y0, gx0, px, py, grid, day_names, peak_d, peak_h, biggest):
    """Стена «день × час»: ромбы. Чем больше и ярче ромб, тем больше сообщений. Рекордный час в кольце.
    Возвращает нижнюю границу сетки."""
    vec = fx.Vec(int(x0), int(y0) - 24, int(W - x0), int(7 * py) + 60)
    best = max(((grid[w][h], w, h) for w in range(7) for h in range(24)))
    for w in range(7):
        cy_ = y0 + w * py + py / 2
        for h in range(24):
            n_ = grid[w][h]
            cx_ = gx0 + (h + 0.5) * px
            if not n_:
                vec.dot(cx_, cy_, 1.6, RED_DEEP, 0.9)
                continue
            t = (n_ / biggest) ** 0.42
            hd = 4.0 + (min(px, py) / 2 - 3.0) * t
            col = fx.thermal(0.12 + 0.88 * t)
            shape = [(cx_, cy_ - hd), (cx_ + hd * 0.78, cy_), (cx_, cy_ + hd), (cx_ - hd * 0.78, cy_)]
            vec.poly(shape, col, 0.35 + 0.65 * t)
            if (n_, w, h) == best:
                vec.poly(shape, INK, 1.0)
                vec.arc(cx_, cy_, hd + 7, 0, 360, RED, 2.0, 1.0, step=6)
    sh.light(vec)
    for w in range(7):
        sh.t(PAD, y0 + w * py + py / 2 + 10, day_names[w], font("forum", 30), RED if w == peak_d else SILVER)
    return y0 + 7 * py


# ───────────────────────── циферблат ─────────────────────────

def dial(sh, cx, cy, r0, r1, values, hour_font=26, label_every=3, parts=False, center=None, center_size=52,
         center_caption=None, top_n=3, arcs_gap=112):
    """Сутки часами: 00 сверху, дальше по часовой. Ободок с минутной дорожкой, часы на ободе, один луч-«дофин» на час,
    длина = число сообщений, цвет по тепловой шкале. Самый живой час это стрелка с кольцом Бреге. parts=True: снаружи
    глава из четырёх дуг ночь/утро/день/вечер с долей, череп на полуночи, пентаграмма на полудне.
    center: крупная надпись в центре, center_caption: до двух строк под ней. Возвращает радиус занятого круга."""
    top = max(values) or 1
    total = sum(values) or 1
    peak = values.index(max(values)) if max(values) else -1
    arcs_r = r1 + arcs_gap
    R = int(arcs_r + 70) if parts else int(r1 + 78)
    vec = fx.Vec(0, cy - R, W, 2 * R) if parts else fx.Vec(cx - R, cy - R, 2 * R, 2 * R)
    rim = r1 + 18

    def at(h, r):
        a = math.radians(h * 15)
        return cx + math.sin(a) * r, cy - math.cos(a) * r

    vec.arc(cx, cy, rim, 0, 360, SILVER, 2.2, 0.9)                                       # ободок
    vec.arc(cx, cy, rim + 6, 0, 360, SILVER, 0.9, 0.45)
    for i in range(96):                                                                 # минутная дорожка
        a = math.radians(i * 3.75)
        sx, sy = math.sin(a), -math.cos(a)
        long_ = i % 4 == 0
        r_a, r_b = rim + 6, rim + (20 if long_ else 13)
        vec.line(cx + sx * r_a, cy + sy * r_a, cx + sx * r_b, cy + sy * r_b, SILVER if long_ else (190, 170, 170),
                 1.8 if long_ else 0.9, 0.85 if long_ else 0.5)
    vec.arc(cx, cy, r0, 0, 360, RED, 1.8, 0.95)                                          # ступица
    vec.arc(cx, cy, r0 - 7, 0, 360, (190, 170, 170), 0.8, 0.4)
    for i in range(48):
        a = math.radians(i * 7.5)
        vec.dot(cx + math.sin(a) * (r0 - 14), cy - math.cos(a) * (r0 - 14), 1.1, RED_MID, 0.9)
    vec.arc(cx, cy, r0 + (r1 - r0) * 0.5, 0, 360, (190, 170, 170), 0.9, 0.28, step=6)    # половина максимума
    vec.arc(cx, cy, r1, 0, 360, (190, 170, 170), 1.0, 0.4)                               # максимум

    tips = {}
    for h in range(24):                                                                 # луч-дофин на каждый час
        v = values[h]
        if not v:
            continue
        a = math.radians(h * 15)
        sx, sy = math.sin(a), -math.cos(a)
        nx, ny = -sy, sx                                                                # нормаль к лучу
        L = (r1 - r0 - 8) * v / top
        hot = h == peak
        tone = RED if hot else fx.thermal(0.2 + 0.8 * v / top)
        bw = 5.2 if hot else 3.4
        base_r, tip_r = r0 + 5, r0 + 5 + max(10.0, L)
        mid_r = base_r + (tip_r - base_r) * 0.30
        pts = [(cx + sx * base_r + nx * bw * 0.55, cy + sy * base_r + ny * bw * 0.55),
               (cx + sx * mid_r + nx * bw, cy + sy * mid_r + ny * bw),
               (cx + sx * tip_r, cy + sy * tip_r),
               (cx + sx * mid_r - nx * bw, cy + sy * mid_r - ny * bw),
               (cx + sx * base_r - nx * bw * 0.55, cy + sy * base_r - ny * bw * 0.55)]
        vec.poly(pts, tone, 0.96)
        vec.line(cx + sx * (base_r + 2), cy + sy * (base_r + 2), cx + sx * (tip_r - 3), cy + sy * (tip_r - 3),
                 PALE if hot else INK, 0.9, 0.6)
        tips[h] = tip_r
        if hot:                                                                         # кольцо Бреге на конце стрелки
            rr = 8.5
            vec.arc(cx + sx * (tip_r + rr), cy + sy * (tip_r + rr), rr, 0, 360, PALE, 2.0, 1.0, step=8)
    if parts:
        for name, a0, b0 in DAY_PARTS:                                                  # глава: четыре дуги суток
            vec.arc(cx, cy, arcs_r, a0 * 15 + 3.5, b0 * 15 - 3.5, PART_COLORS[name], 5.5, 0.95)
        vec.arc(cx, cy, arcs_r - 11, 0, 360, SILVER, 0.8, 0.4)
        vec.arc(cx, cy, arcs_r + 11, 0, 360, SILVER, 0.8, 0.4)
        for h in (6, 18):                                                               # ромбы на закате и рассвете
            x_, y_ = at(h, arcs_r)
            vec.poly([(x_, y_ - 7), (x_ + 5, y_), (x_, y_ + 7), (x_ - 5, y_)], INK, 1.0)
    sh.light(vec)
    sh.guard.append((0, int(cy - R), W, int(cy + R)))
    if parts:                                                                           # знаки главы: череп и пентаграмма
        plate = _disc(46, 0)
        for hh in (0, 12):
            x_, y_ = at(hh, arcs_r)
            sh.im.paste(solid((46, 46), BLACK), (int(x_ - 23), int(y_ - 23)), plate)
            sh.stamp(orn.ring_between(plate, _disc(46, 2)), x_, y_, SILVER, 0.9)
            if hh == 0:
                sk, _ = orn.skull(24, 1.3)
                sh.stamp(sk, x_, y_ + 1, PALE)
            else:
                sh.stamp(orn.pentagram(30, 1.5, True, False), x_, y_, RED)

    order = sorted((h for h in range(24) if values[h]), key=lambda h: -values[h])[:top_n]
    lf = font("forum", hour_font)                                                       # часы на ободе
    lab_r = rim + (50 if parts else 42)
    for h in range(24):
        if h % label_every and h != peak and h not in order:
            continue
        x_, y_ = at(h, lab_r)
        sh.t(x_, y_ + hour_font * 0.34, f"{h:02d}", lf, RED if h == peak else SILVER, "m")

    vf = font("forum", 30)
    for h in order:                                                                      # значения самых длинных лучей
        if h == peak and center_caption:
            continue                                                                     # пик уже назван в центре
        a = math.radians(h * 15)
        sx, sy = math.sin(a), -math.cos(a)
        txt = num(values[h])
        tip = tips.get(h, r0)
        cands = ([tip + 40] if tip + 40 < r1 - 6 else []) + [lab_r + 36, lab_r + 62] + ([arcs_r + 40] if parts else [])
        for rad in cands:
            px_, py_ = cx + sx * rad, cy + sy * rad + 10
            al = "l" if sx > 0.55 else ("r" if sx < -0.55 else "m")
            tw = sh.tw(txt, vf)
            x0_ = px_ if al == "l" else (px_ - tw if al == "r" else px_ - tw / 2)
            bb = sh.d.textbbox((px_, py_), txt, font=vf, anchor={"l": "ls", "r": "rs", "m": "ms"}[al])
            if sh.free(bb, 6) and x0_ >= 8 and x0_ + tw <= W - 8 and bb[1] > 4:
                sh.t(px_, py_, txt, vf, RED if h == peak else INK, al, stroke=4)
                break

    if parts:                                                                            # доли суток у дуг
        for name, a0, b0 in DAY_PARTS:
            share = round(sum(values[a0:b0]) * 100 / total)
            am = math.radians((a0 + b0) / 2 * 15)
            col = PART_COLORS[name]
            col = RED_HOT if col == RED_DEEP else col                                    # ночная дуга тёмная, подпись ярче
            for off in (58, 104, 148):
                lx, ly = cx + math.sin(am) * (arcs_r + off), cy - math.cos(am) * (arcs_r + off)
                if sh.free((lx - 46, ly - 38, lx + 46, ly + 36), 4) or off == 148:
                    break
            sh.t(lx, ly - 2, f"{share}%", font("forum", 44), col, "m")
            sh.t(lx, ly + 26, name, font("med", 23), LABEL, "m")
    if center:
        if center_caption:
            sh.t(cx, cy + 6, center, font("forum", center_size), RED, "m")
            for k, line in enumerate(center_caption):
                sh.t(cx, cy + 34 + 26 * k, line, font("med", 19), LABEL if k == 0 else INK, "m")
        else:
            sh.t(cx, cy + int(center_size * 0.34), center, font("forum", center_size), RED, "m")
    return R


# ───────────────────────── общие детали ─────────────────────────

def divider(sh, y, color=RED_DEEP, mark="star"):
    """Разделитель: две тонкие линии во всю ширину и по центру знак: пентаграмма (шапка) или череп (подвал)."""
    mid = W / 2
    gap = 30
    for yy, c, wd in ((y, color, 2), (y + 5, TRACK, 1)):
        sh.d.line([(PAD, yy), (mid - gap, yy)], fill=c, width=wd)
        sh.d.line([(mid + gap, yy), (W - PAD, yy)], fill=c, width=wd)
    sh.d.line([(PAD, y), (PAD + 44, y)], fill=RED, width=3)
    sh.d.line([(W - PAD - 44, y), (W - PAD, y)], fill=RED, width=3)
    if mark == "skull":
        sk, _ = orn.skull(26, 1.3)
        sh.stamp(sk, mid, y + 2, RED_HOT)
    else:
        sh.stamp(orn.pentagram(26, 1.4, True, True), mid, y + 2, RED)


def tag(sh, x, y, text, color=LABEL, size=24, mark=RED):
    """Мелкая метка: перевёрнутая пентаграмма и подпись с разрядкой. Возвращает правый край."""
    f = font("med", size)
    d = int(size * 0.95)
    sh.stamp(orn.pentagram(d, 1.4, True, True), x + d / 2, y - size * 0.34, mark)
    bb = sh.tt(x + d + 10, y, text, f, color, sp=1.4)
    return bb[2]


def header(sh, kicker, title, period="", note=""):
    """Метка-пентаграмма, крупный заголовок, под ним период и пояснение. Возвращает y для содержимого."""
    tag(sh, PAD, 44, kicker, LABEL, 24)
    cp = cap("forum")
    avail = W - 2 * PAD - 64
    one = sh.d.textlength(clean(title).upper() or "?", font=font("forum", 84)) <= avail
    lines, f, s = wrap(sh.d, title, avail, 84 if one else 88, 54, "forum", 2, upper=True)
    y = 44 + 22 + int(s * cp)
    bb = None
    for i, ln in enumerate(lines):
        bb = sh.t(PAD, y, ln, f, INK)
        if i < len(lines) - 1:
            y += int(s * 1.14)
    d = int(s * 0.44)                                                                   # знак после заголовка
    sh.stamp(orn.pentagram(d, 1.6, True, True), bb[2] + 14 + d / 2, y - s * cp / 2, RED)
    y += 46
    pf, nf = font("med", 26), font("bold", 26)
    pw = sh.tw(period, pf) if period else 0
    nw = sh.tw(note, nf) if note else 0
    if period and note and pw + nw + 40 <= W - 2 * PAD:
        sh.t(PAD, y, period, pf, LABEL)
        sh.t(W - PAD, y, note, nf, RED, "r")
    else:
        if period:
            t, f2 = fit(sh.d, period, W - 2 * PAD, 26, 16, "med")
            sh.t(PAD, y, t, f2, LABEL)
            if note:
                y += 34
        if note:
            sh.t(PAD, y, note, nf, RED)
    divider(sh, y + 28)
    return y + 58


def caption(sh, x, y, title, right="", x1=W - PAD):
    """Название раздела: красный ромб, название шрифтом Forum и серая пометка справа."""
    rt = ""
    if right:
        rt, rf = fit(sh.d, right, (x1 - x) * 0.5, 23, 15, "med")
        sh.t(x1, y, rt, rf, LABEL, "r")
    nw = sh.tw(rt, font("med", 23)) + 24 if rt else 0
    sh.stamp(orn.cross(22, 2.0, True), x + 10, y - 12, RED)
    t, f = fit(sh.d, title, x1 - x - nw - 34, 36, 22, "forum")
    sh.t(x + 30, y, t, f, INK)
    return y + 26


def footer(sh, y, left="Статистика чата"):
    divider(sh, y + 6, mark="skull")
    sh.t(PAD, y + 44, left, font("med", 22), DIM)
    sh.t(W - PAD, y + 44, time.strftime("%d.%m.%Y %H:%M"), font("med", 22), DIM, "r")
    return y + 70


def facts(sh, x, y, items, big=56, small=None, gap=52, max_w=None):
    """Числа без рамок: значение крупно, подпись обычными словами под ним, между числами тонкая черта с ромбом.
    Если не влезают, кегль падает. Возвращает нижнюю границу."""
    max_w = max_w or (W - PAD - x)
    capf = font("med", 23)
    cp = cap("forum")
    size = big
    while True:
        f = font("forum", size)
        widths = [max(sh.tw(str(v), f), sh.tw(lab, capf)) for v, lab in items]
        if sum(widths) + gap * (len(items) - 1) <= max_w or size <= 34:
            break
        size -= 4
    cx = x
    for k, ((v, lab), w) in enumerate(zip(items, widths)):
        sh.t(cx, y + int(size * cp), str(v), f, INK)
        sh.t(cx, y + int(size * cp) + 32, lab, capf, LABEL)
        cx += w + gap
        if k < len(items) - 1:
            sh.d.line([(cx - gap / 2, y + 14), (cx - gap / 2, y + int(size * cp) + 26)], fill=RED_DEEP, width=2)
            sh.im.paste(solid((10, 10), RED), (int(cx - gap / 2 - 5), int(y + int(size * cp) / 2 + 9)),
                        orn.diamond(10, RED).split()[3])
    return y + int(size * cp) + 42


# ───────────────────────── карточки ─────────────────────────

def _lead_zone(sh, y, lead, photos, FW=330, FH=372):
    """Лидер: справа портрет в стрельчатой раме с рогатой головой над ней и сигилом позади,
    слева внизу имя и число. Возвращает нижнюю границу."""
    fx0 = W - PAD - FW - 6
    top = y + 150                                                 # над рамой место под венец
    cx = fx0 + FW / 2
    sigil_behind(sh, cx, top + FH * 0.46, 480, 0.55)
    fr = portrait_frame(photos.get(lead["uid"]), lead["name"], FW, FH, hot=True)
    sh.paste(fr, fx0, top)
    thorns_and_roses(sh, fx0, top, FW, FH, seed=lead.get("uid", 1) if isinstance(lead.get("uid"), int) else 1)
    crest(sh, cx, top + 6, 290, True)
    sh.quiet.append((fx0 - 40, y - 10, W, top + FH + 30))

    nlines, nf, ns = wrap(sh.d, lead["name"], 540, 60, 34, "forum", 2)
    vt, vf = fit(sh.d, num(lead["value"]), 520, 132, 68, "forum")
    val_base = top + FH - 20
    vbb = sh.t(PAD, val_base, vt, vf, RED)
    sub = lead.get("sub") or ""
    if sub:
        sub = f"{sub} от всех" if sub.endswith("%") else sub
        sf = font("bold", 32)
        if vbb[2] + 20 + sh.tw(sub, sf) > fx0 - 8:
            sub = lead["sub"]
        sh.t(vbb[2] + 20, val_base, sub, sf, SILVER)
    name_base = vbb[1] - 22
    for ln in reversed(nlines):
        sh.t(PAD, name_base, ln, nf, INK)
        name_base -= int(ns * 1.14)
    sh.tt(PAD, name_base + 2, "1 МЕСТО", font("bold", 26), RED, sp=3.0)
    return top + FH + 40


def people_card(title, period, items, rows, photos, note="", kicker="Статистика чата"):
    """Топ участников. rows: [{uid, name, value, sub}], первая строка лидер.
    Остальные идут одним выровненным списком: место, камея, имя и клинок слева, число и доля справа."""
    n = len(rows)
    sh = Sheet(1300 + 130 * n, seed=n * 7 + 1)
    y = header(sh, kicker, title, period, note)
    if items:
        y = facts(sh, PAD, y - 8, items[:3], big=52, gap=56) + 22
    peak = rows[0]["value"] or 1
    y = _lead_zone(sh, y, rows[0], photos)
    sh.keep(y - 40, y)

    for i, r in enumerate(rows[1:], 2):
        frac = r["value"] / peak
        s = int(26 + 26 * frac ** 1.3)
        av = max(56, s + 14)
        col = RED if i <= 3 else fx.thermal(0.32 + 0.4 * frac)
        base_ = y + int(s * 0.78) + 4
        vf = font("forum", int(s * 1.0))
        vt = num(r["value"])
        vw = sh.tw(vt, vf)
        ax = PAD + 50
        sh.t(PAD, base_ - 2, str(i), font("forum", 32), RED if i <= 3 else DIM)
        sh.paste(cameo(photos.get(r["uid"]), r["name"], av, hot=i <= 3), ax, y)
        xn = ax + av + 20
        t, f = fit(sh.d, r["name"], W - PAD - vw - 28 - xn, s + 2, 24, "forum")
        sh.t(xn, base_, t, f, INK)
        sh.t(W - PAD, base_, vt, vf, INK, "r")
        sb = base_ + 32
        if r.get("sub"):
            sh.t(W - PAD, sb, r["sub"], font("med", 23), LABEL, "r")
        strip(sh, xn, sb, max(0.0, W - PAD - max(vw, 70) - 28 - xn) * frac, color=col)
        y += max(av, sb - y + 10) + 18
    end = footer(sh, y)
    return finish(sh, end)


def words_card(title, period, items, rows, photos, section_title="Слова и кто чаще всех их говорит", note="", kicker="Статистика чата"):
    """Топ слов. rows: [{word, total, leaders: [(uid, name, n)]}]. Размер слова зависит от числа:
    главное слово огромное, дальше меньше. Под каждым словом клинок и трое, кто говорит его чаще всех."""
    n = len(rows)
    sh = Sheet(820 + 250 * n, seed=n * 5 + 2)
    y = header(sh, kicker, title, period, note)
    if items:
        y = facts(sh, PAD, y - 8, items[:3], big=50, gap=52) + 22
    if section_title:
        y += 20
        tag(sh, PAD, y, section_title, LABEL, 24)
        y += 44
    peak = rows[0]["total"] or 1
    inner = W - 2 * PAD
    for i, r in enumerate(rows, 1):
        frac = r["total"] / peak
        hot = i == 1
        if i == 1:
            size, av = 138, 64
        elif i == 2:
            size, av = 92, 50
        elif i == 3:
            size, av = 74, 46
        else:
            size, av = int(44 + 14 * frac), 40
        leaders = r.get("leaders", ())[:3]
        tone = RED if hot else (fx.thermal(0.34 + 0.4 * frac))
        cnt = num(r["total"])
        csize = 74 if hot else max(36, int(size * 0.5))
        cf = font("forum", csize)
        cw_ = sh.tw(cnt, cf)
        t, f = fit(sh.d, r["word"], inner - cw_ - 40, size, 30, "forum")
        wb = y + int(f.size * 0.74)
        sh.t(PAD, wb, t, f, RED if hot else INK)
        sh.t(W - PAD, wb, cnt, cf, RED if hot else SILVER, "r")
        sb = wb + int(f.size * 0.24) + 26
        strip(sh, PAD + 50, sb, (inner - 50) * frac, color=tone)
        sh.t(PAD, sb + 2, str(i), font("forum", 32), RED if hot or i <= 3 else DIM)
        ly = sb + 20
        chip = inner / 3
        for j, (uid, name, cnt_n) in enumerate(leaders):
            cx = PAD + chip * j
            sh.paste(cameo(photos.get(uid), name, av, hot=hot and j == 0), cx, ly)
            tx = cx + av + 14
            nums = f"{num(cnt_n)} {times(cnt_n)}"
            if av >= 56:
                t, f2 = fit(sh.d, name, chip - av - 30, 30, 18, "forum")
                sh.t(tx, ly + int(av * 0.46), t, f2, INK)
                sh.t(tx, ly + int(av * 0.92), nums, font("med", 24), RED)
            else:
                nfont = font("med", 22)
                t, f2 = fit(sh.d, name, chip - av - 30 - sh.tw(nums, nfont) - 8, 26, 15, "forum")
                sh.t(tx, ly + int(av * 0.66), t, f2, INK)
                sh.t(tx + sh.tw(t, f2) + 8, ly + int(av * 0.66), nums, nfont, RED if hot else DIM)
        y = ly + (av if leaders else 0) + (40 if i < 3 else 30)
    end = footer(sh, y)
    return finish(sh, end)


def hours_card(data, period, days, day_names, day_full):
    """Когда чат живёт: часы на сутки, стена ромбов «день × час», дни недели стрельчатыми столбами."""
    sh = Sheet(2900, seed=11)
    by_hour, by_day, grid = data["by_hour"], data["by_day"], data["grid"]
    total = data["total"] or 1
    peak_h = by_hour.index(max(by_hour))
    peak_d = by_day.index(max(by_day))
    night = round(data["night"] * 100 / total)
    y = header(sh, "Статистика чата", "Когда чат живёт", period, days_text(days))

    R0, R1 = 106, 226
    R = int(R1 + 112 + 70)
    cy = y + R - 8
    dial(sh, W / 2, cy, R0, R1, by_hour, hour_font=26, label_every=3, parts=True, center=f"{peak_h:02d}:00",
         center_size=52, center_caption=["самый живой час", f"{num(by_hour[peak_h])} сообщений"], arcs_gap=112)
    y = cy + R + 4
    sh.t(W / 2, y, "Каждый луч — один час суток. Чем длиннее луч, тем больше сообщений.", font("med", 22), LABEL, "m")
    sh.t(W / 2, y + 30, f"Самый длинный — {num(max(by_hour))} сообщений за час.", font("med", 22), LABEL, "m")
    y += 78

    y = facts(sh, PAD, y, [(day_full[peak_d], "самый живой день"), (f"{night}%", "сообщений ночью, с 0 до 6"),
                           (num(data["total"]), "сообщений за период")], big=54, gap=50) + 44

    # стена ромбов: размер и яркость = жар ячейки
    y = caption(sh, PAD, y, "Когда пишут: день недели и час", "чем крупнее ромб, тем больше сообщений") + 30
    gx0 = PAD + 62
    px, py = (W - PAD - gx0) / 24, 44
    biggest = max(max(r) for r in grid) or 1
    sh.guard.append((0, int(y - 14), W, int(y + 7 * py + 52)))
    ty = lozenge_wall(sh, PAD, y, gx0, px, py, grid, day_names, peak_d, peak_h, biggest)
    for h in range(0, 24, 3):
        sh.t(gx0 + (h + 0.5) * px, ty + 32, f"{h:02d}", font("forum", 26), RED if h == peak_h else LABEL, "m")
    ly = ty + 80
    sh.t(PAD, ly, "тихо", font("med", 22), LABEL)
    lx = PAD + 66
    lv = fx.Vec(int(lx) - 8, int(ly) - 34, 220, 44)
    for k in range(5):
        t_ = k / 4
        hd = 3.0 + 12.0 * t_
        xx = lx + 14 + k * 34
        col = fx.thermal(0.12 + 0.88 * t_)
        lv.poly([(xx, ly - 8 - hd), (xx + hd * 0.78, ly - 8), (xx, ly - 8 + hd), (xx - hd * 0.78, ly - 8)], col, 0.35 + 0.65 * t_)
    sh.light(lv)
    sh.t(lx + 14 + 5 * 34 + 4, ly, "пик", font("med", 22), LABEL)
    sh.t(W - PAD, ly, f"максимум за час: {num(biggest)}", font("med", 22), LABEL, "r")
    y = ly + 64

    # дни недели: стрельчатые столбы, под ними доля
    y = caption(sh, PAD, y, "Сообщения по дням недели", "под днём — доля от всех") + 34
    subs = [f"{round(v * 100 / total)}%" for v in by_day]
    y = spires(sh, PAD, y, W - 2 * PAD, 220, by_day, day_names, all_values=True, label_size=30, subs=subs) + 24
    end = footer(sh, y)
    return finish(sh, end)


def me_card(data, photo, uid, day_labels):
    """Личная карточка участника: портрет в раме, цифры, дни, часы, слова."""
    sh = Sheet(2800, seed=uid if isinstance(uid, int) else 1)
    words, own = data["words"], data.get("own") or []
    n = num
    FW, FH = 316, 372
    fx0, top0 = PAD + 22, 196
    cxm = fx0 + FW / 2
    sigil_behind(sh, cxm, top0 + FH * 0.46, 460, 0.5)
    sh.paste(portrait_frame(photo, data["name"], FW, FH, hot=True), fx0, top0)
    thorns_and_roses(sh, fx0, top0, FW, FH, seed=uid if isinstance(uid, int) else 1)
    crest(sh, cxm, top0 + 6, 270, True)
    sh.quiet.append((0, 20, fx0 + FW + 60, top0 + FH + 50))
    x1 = fx0 + FW + 56
    tag(sh, x1, 54, "Статистика участника", SILVER, 24)
    cp = cap("forum")
    lines, nf, ns = wrap(sh.d, data["name"], W - PAD - x1, 64, 36, "forum", 3, upper=True)
    ny = top0 + 40 + int(ns * cp)
    for ln in lines:
        sh.t(x1, ny, ln, nf, INK)
        ny += int(ns * 1.2)
    ny += 4
    if data["rank30"]:
        rt = str(data["rank30"])
        rf = font("forum", 190 if sh.tw(rt, font("forum", 190)) < 200 else 130)
        by = ny + int(rf.size * cp) + 22
        bb = sh.t(x1, by, rt, rf, RED)
        sh.t(bb[2] + 22, by - 54, f"место из {data['of30']}", font("bold", 30), INK)
        sh.t(bb[2] + 22, by - 18, "по сообщениям за месяц", font("bold", 26), INK)
        ny = by + 30
    else:
        sh.t(x1, ny + 60, "за месяц не писал(а)", font("bold", 32), INK)
        ny += 96
    sub = f"{data['share']}% всех сообщений чата" if data["d30"] else ""
    if data["kind"]:
        sub = (sub + ", " if sub else "") + data["kind"]
    if sub:
        t, f = fit(sh.d, sub, W - PAD - x1, 28, 16, "med")
        sh.t(x1, ny, t, f, SILVER)
    y = top0 + FH + 90

    trio = [(n(data["d1"]), "сообщений за сутки"), (n(data["d7"]), "за неделю"), (n(data["d30"]), "за месяц")]
    y = facts(sh, PAD, y, trio, big=64, gap=60) + 30

    rank_all = f"{data['rank_all']} из {data['of_all']}" if data["rank_all"] else "нет"
    wk = f"{data['week_rank']} из {data['week_of']}" if data["week_rank"] else "не писал(а)"
    wk_label = "место за неделю" + (f" (раньше {data['week_prev']})" if data["week_prev"] else "")
    trend = data["trend"]
    cells = [(n(data["total"]), "сообщений всего", INK), (n(data["streak"]), "дней подряд пишет", INK),
             (data["wpm"], "слов в сообщении", INK), (rank_all, "место за всё время", SILVER),
             (trend, "к прошлой неделе", INK if trend.startswith("+") else (RED if trend.startswith("-") else SILVER)),
             (wk, wk_label, SILVER)]
    colw = (W - 2 * PAD) / 3
    for k, (val, lab, colr) in enumerate(cells):
        cx_, ry = PAD + (k % 3) * colw, y + (k // 3) * 90
        vt, vf = fit(sh.d, str(val), colw - 20, 46, 26, "forum")
        sh.t(cx_, ry + int(46 * cp), vt, vf, colr)
        lt, lf = fit(sh.d, lab, colw - 20, 22, 14, "med")
        sh.t(cx_, ry + int(46 * cp) + 30, lt, lf, LABEL)
    y += 2 * 90 + 26

    # сообщения по дням: стрельчатые столбики, пунктир = среднее
    avg = round(sum(data["daily"]) / max(1, len(data["daily"])))
    y = caption(sh, PAD, y, "Сообщения по дням", f"последние 28 дней, пунктир — в среднем {n(avg)}") + 34
    y = spires(sh, PAD, y, W - 2 * PAD, 190, data["daily"], day_labels, 3, from_end=True, label_size=22,
               guide=avg or None) + 54

    # когда пишет: часы слева, любимые слова справа
    peak_h = data["hours"].index(max(data["hours"])) if data["d30"] else 0
    y = caption(sh, PAD, y, "Когда пишет", f"больше всего в {peak_h:02d}:00") + 14
    r0, r1 = 56, 168
    R = r1 + 78
    cx, cy = PAD + R + 14, y + R
    dial(sh, cx, cy, r0, r1, data["hours"], hour_font=22, label_every=3, center=f"{peak_h:02d}", center_size=44,
         top_n=1)
    wx0 = cx + R + 30
    wy = y + 4
    if words:
        sh.t(wx0, wy + 24, "Любимые слова", font("forum", 36), INK)
        wy += 62
        peak = words[0][1] or 1
        for i, (w_, c_) in enumerate(words):
            s = int(28 + 20 * (c_ / peak) ** 1.2)
            cnt = n(c_)
            cf = font("med", 24)
            t, f = fit(sh.d, w_, W - PAD - wx0 - sh.tw(cnt, cf) - 14, s, 20, "forum")
            sh.t(wx0, wy + int(f.size * 0.74), t, f, RED if i == 0 else INK)
            sh.t(W - PAD, wy + int(f.size * 0.74), cnt, cf, RED if i == 0 else LABEL, "r")
            wy += int(f.size * 0.74) + 18
    y = max(cy + R + 52, wy + 24)

    if own:
        y = caption(sh, PAD, y, "Фирменные слова", "сколько раз и какая доля всех таких слов в чате") + 24
        peak = max(p for _, _, p in own) or 1
        x, line_h = PAD, 0
        for i, (w_, c_, pct) in enumerate(own):
            s = int(34 + 18 * (pct / peak) ** 1.2)
            meta = f"{n(c_)} {times(c_)}, {pct}%"
            mf_ = font("med", 22)
            t, f = fit(sh.d, w_, W - 2 * PAD - sh.tw(meta, mf_) - 20, s, 24, "forum")
            need = sh.tw(t, f) + 10 + sh.tw(meta, mf_) + 30
            if x > PAD and x + need > W - PAD:
                x, y = PAD, y + line_h + 12
                line_h = 0
            base = y + int(f.size * 0.74)
            sh.t(x, base, t, f, RED if i == 0 else INK)
            sh.t(x + sh.tw(t, f) + 10, base, meta, mf_, fx.thermal(0.3 + 0.7 * pct / 100))
            x += need
            line_h = max(line_h, int(f.size * 0.74) + 8)
        y += line_h + 44
    end = footer(sh, y)
    return finish(sh, end)


# ───────────────────────── гравюра ─────────────────────────
# Все четыре карточки по умолчанию рисует fun_commands/engrave: чёрно-красная линогравюра (CairoSVG + NumPy + Pillow).
# Если что-то пошло не так, карточка рисуется прежним «чёрным собором» выше. ENGRAVED = False выключает гравюру.
ENGRAVED = True

_classic = {"people_card": people_card, "words_card": words_card, "hours_card": hours_card, "me_card": me_card}


def _engraved(name):
    def run(*args, **kwargs):
        global last_boxes
        if ENGRAVED:
            try:
                from fun_commands.engrave import cards
                png = getattr(cards, name)(*args, **kwargs)
                last_boxes = list(cards.last_boxes)
                return png
            except Exception as e:                       # гравюра не должна ронять команду
                import logging
                logging.getLogger("stat_cards").error("гравюра не вышла (%s): %r, рисую классическую карточку", name, e, exc_info=True)
        return _classic[name](*args, **kwargs)
    run.__name__ = name
    run.__doc__ = _classic[name].__doc__
    return run


people_card = _engraved("people_card")
words_card = _engraved("words_card")
hours_card = _engraved("hours_card")
me_card = _engraved("me_card")
