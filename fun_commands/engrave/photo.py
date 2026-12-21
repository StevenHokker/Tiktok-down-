"""Гравюрные портреты: фото превращается в линейный растр (штрихи толще на свету, нет штрихов в тени),
в красно-костяной гамме карточки. Всё в NumPy; без фото получается резная плита с буквой."""
import io
import math

import numpy as np

from fun_commands.engrave.core import BLACK, BONE, CARMINE, CRIMSON, ASH

_STOPS = [(0.0, BLACK), (0.28, CARMINE), (0.6, CRIMSON), (0.85, ASH), (1.0, BONE)]


def _ramp(t):
    out = np.zeros(t.shape + (3,), np.float32)
    xs = [s[0] for s in _STOPS]
    for c in range(3):
        out[..., c] = np.interp(t, xs, [s[1][c] for s in _STOPS])
    return out


def _lum(photo, w, h, ss):
    """Серое фото нужного размера, обрезанное по центру выше середины (лица обычно сверху), с контрастом."""
    from PIL import Image, ImageOps
    src = Image.open(io.BytesIO(photo)).convert("L")
    sw, sh = src.size
    aspect = w / h
    cw, ch = (sw, int(sw / aspect)) if sw / sh < aspect else (int(sh * aspect), sh)
    x0, y0 = (sw - cw) // 2, int((sh - ch) * 0.25)
    src = src.crop((x0, y0, x0 + cw, y0 + ch)).resize((w * ss, h * ss), Image.LANCZOS)
    src = ImageOps.autocontrast(src, cutoff=2)
    return np.asarray(src, np.float32) / 255.0


def engrave(photo, w, h, name="?", hot=False, period=None):
    """RGB-картинка w×h: гравюрный портрет. period: шаг линий растра в пикселях (по размеру портрета)."""
    from PIL import Image, ImageDraw
    w, h = int(w), int(h)
    ss = 2
    period = period or max(3.0, min(w, h) / 46.0)
    if photo:
        try:
            lum = _lum(photo, w, h, ss)
        except Exception:
            lum = None
    else:
        lum = None
    yy, xx = np.mgrid[0:h * ss, 0:w * ss].astype(np.float32)
    rng = np.random.default_rng(w * 131 + h * 17 + len(name))
    if lum is None:
        # плита с резным узором и буквой: вертикальный растр с трещинами
        lum = 0.25 + 0.2 * (0.5 + 0.5 * np.sin(xx / (w * ss) * 9.0)) * (0.6 + 0.4 * (yy / (h * ss)))
        lum += rng.normal(0, 0.05, lum.shape).astype(np.float32)
    lum = np.clip(lum, 0, 1) ** 1.05
    vig = np.sqrt(((xx / ss - w / 2) / (w / 2)) ** 2 + ((yy / ss - h * 0.46) / (h * 0.62)) ** 2)
    lum *= 1.0 - 0.5 * np.clip(vig - 0.55, 0, 1) ** 1.4
    lum = np.clip(lum + rng.normal(0, 0.03, lum.shape).astype(np.float32), 0, 1)
    p = period * ss

    def screen(angle, per):
        a = math.radians(angle)
        c = (xx * math.cos(a) + yy * math.sin(a)) / per
        return np.abs((c - np.floor(c)) * 2 - 1)            # треугольная волна 0..1
    tri = screen(38, p)
    ink = tri < np.clip(lum * 1.05 - 0.04, 0, 1) * 0.95       # линия толще там, где светлее
    tri2 = screen(-52, p * 1.1)
    ink |= (tri2 < np.clip((lum - 0.62) * 2.6, 0, 1))          # во вторых светах добавляется перекрёстный штрих
    col = _ramp(np.clip(lum * 1.1, 0, 1))
    col = np.where(ink[..., None], col + 14, 0.0)
    img = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8), "RGB").resize((w, h), Image.LANCZOS)
    if photo is None or lum is None:
        pass
    return img


def _hue_rgb(name, shade=1.0):
    """Свой цвет для каждого имени: насыщенный, но тёмный, чтобы ложился в красно-чёрную гамму."""
    import colorsys
    h = (sum(ord(c) * (i + 3) for i, c in enumerate(name or "?")) * 47 % 360) / 360.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.62, 0.62 * shade)
    return int(r * 255), int(g * 255), int(b * 255)


def colour(photo, w, h, name="?", hot=False, period=None):
    """Цветной портрет: настоящие цвета фото, поверх тонкий гравюрный штрих и виньетка в тон карточки.
    Без фото: цветная плита (цвет по имени) с тем же штрихом."""
    from PIL import Image, ImageEnhance, ImageOps
    w, h = int(w), int(h)
    img = None
    if photo:
        try:
            src = Image.open(io.BytesIO(photo)).convert("RGB")
            sw, sh = src.size
            aspect = w / h
            cw, ch = (sw, int(sw / aspect)) if sw / sh < aspect else (int(sh * aspect), sh)
            x0, y0 = (sw - cw) // 2, int((sh - ch) * 0.25)
            src = src.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.LANCZOS)
            src = ImageOps.autocontrast(src, cutoff=1)
            img = ImageEnhance.Color(src).enhance(1.25)
        except Exception:
            img = None
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if img is None:
        base = np.array(_hue_rgb(name), np.float32)
        grad = 0.75 + 0.45 * (1.0 - yy / h)
        arr = base[None, None, :] * grad[..., None]
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    arr = np.asarray(img, np.float32)
    period = period or max(3.0, min(w, h) / 40.0)
    a = math.radians(38)
    c = (xx * math.cos(a) + yy * math.sin(a)) / period
    line = np.abs((c - np.floor(c)) * 2 - 1)                    # 0..1 треугольная волна
    arr *= (0.80 + 0.20 * np.clip(line * 1.6, 0, 1))[..., None]   # лёгкий штрих: фото остаётся узнаваемым
    vig = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h * 0.46) / (h * 0.62)) ** 2)
    arr *= (1.0 - 0.45 * np.clip(vig - 0.6, 0, 1) ** 1.4)[..., None]
    arr *= np.array([1.0, 0.94, 0.94], np.float32)               # тёплый, чуть красный оттенок
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def placeholder_letter(img, name, font_):
    """Буква на плите, если фото нет."""
    from PIL import ImageDraw
    from internals import glyphs
    d = glyphs.draw_on(img)
    ch = next((c for c in name or "" if c.isalnum()), "?").upper()
    d.text((img.width / 2, img.height / 2), ch, font=font_, fill=BONE, anchor="mm", stroke_width=2, stroke_fill=BLACK)
    return img


def masked(img, mask):
    """RGB + маска L → RGBA."""
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def circle_mask(S, inset=0):
    from PIL import Image, ImageDraw
    k = 4
    m = Image.new("L", (S * k, S * k), 0)
    ImageDraw.Draw(m).ellipse((inset * k, inset * k, (S - inset) * k - 1, (S - inset) * k - 1), fill=255)
    return m.resize((S, S), Image.LANCZOS)


def poly_mask(size, pts, origin=(0, 0)):
    from PIL import Image, ImageDraw
    k = 3
    m = Image.new("L", (size[0] * k, size[1] * k), 0)
    ImageDraw.Draw(m).polygon([((x - origin[0]) * k, (y - origin[1]) * k) for x, y in pts], fill=255)
    return m.resize(size, Image.LANCZOS)
