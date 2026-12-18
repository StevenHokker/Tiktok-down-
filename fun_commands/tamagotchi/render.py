"""Карточка питомца через Pillow в стиле карманного тамагочи.

Картинки берутся из assets.py. Нет файла: рисуется заглушка. Нет Pillow: ImportError
(обработчик пришлёт текст). Графику можно менять, не трогая логику.
"""
import io
import math
from pathlib import Path

from . import assets, engine, texts

W, H = 900, 1200
TILE = 400                                  # сторона квадрата с питомцем на экранчике

LCD = (199, 212, 160)
LCD_DARK = (52, 62, 38)
INK = (60, 52, 70)
SHELLS = [(255, 205, 222), (200, 232, 214), (214, 204, 244), (200, 224, 250), (255, 226, 190)]
STATE_COLORS = {
    "healthy": (84, 190, 104), "sad": (165, 200, 80), "weak": (232, 190, 58),
    "sick": (236, 140, 58), "dying": (222, 62, 62), "dead": (130, 130, 130),
}
STAGE_SCALE = {"baby": 0.55, "teen": 0.7, "adult": 0.85, "elder": 1.0}
STATE_TINT = {   # (насыщенность, яркость)
    "healthy": (1.0, 1.0), "sad": (0.8, 0.96), "weak": (0.6, 0.9),
    "sick": (0.45, 0.85), "dying": (0.25, 0.7), "dead": (0.0, 0.55),
}

_FONT_DIRS = [
    "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/",
    "/data/data/com.termux/files/usr/share/fonts/TTF/",
    "/data/data/com.termux/files/usr/share/fonts/dejavu/",
    "/data/data/com.termux/files/usr/share/fonts/",
    "/usr/share/fonts/truetype/noto/", "/system/fonts/",
]
_FONT_FILES = {
    False: ["DejaVuSans.ttf", "NotoSans-Regular.ttf", "Roboto-Regular.ttf", "DroidSans.ttf"],
    True: ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf", "DroidSans-Bold.ttf"],
}
_fonts = {}


def _font(size, bold=False):
    from PIL import ImageFont
    key = (size, bold)
    if key in _fonts:
        return _fonts[key]
    font = None
    for folder in _FONT_DIRS:
        for name in _FONT_FILES[bold]:
            path = Path(folder) / name
            if path.exists():
                try:
                    font = ImageFont.truetype(str(path), size)
                    break
                except Exception:
                    font = None
        if font:
            break
    if font is None:
        try:
            font = ImageFont.load_default(size)
        except TypeError:
            font = ImageFont.load_default()
    _fonts[key] = font
    return font


def _fit(draw, text, max_w, size, bold=True, min_size=18):
    while size > min_size and draw.textlength(text, font=_font(size, bold)) > max_w:
        size -= 2
    font = _font(size, bold)
    if draw.textlength(text, font=font) > max_w:           # совсем длинное: обрезаем
        while len(text) > 1 and draw.textlength(text + "…", font=font) > max_w:
            text = text[:-1]
        text += "…"
    return text, font


def _center(draw, cx, y, text, font, fill):
    draw.text((cx - draw.textlength(text, font=font) / 2, y), text, font=font, fill=fill)


# ───────────── корпус: яйцо ─────────────

def _egg_points(cx, cy, a, b, steps=240):
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        pts.append((cx + a * math.sin(t) * (1 - 0.18 * math.cos(t)), cy - b * math.cos(t)))
    return pts


def _shell_color(look):
    return SHELLS[sum(ord(c) for c in look) % len(SHELLS)]


def _background(look):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), (250, 240, 246))
    d = ImageDraw.Draw(img)
    top, bottom = (252, 232, 240), (214, 224, 250)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(top, bottom)))
    shell = _shell_color(look)
    ss = 2                                                   # корпус рисуем крупнее: гладкие края
    mask = Image.new("L", (W * ss, H * ss), 0)
    ImageDraw.Draw(mask).polygon([(x * ss, y * ss) for x, y in _egg_points(450, 605, 420, 570)], fill=255)
    mask = mask.resize((W, H), Image.LANCZOS)
    shadow = Image.new("RGB", (W, H), (150, 140, 175))
    img.paste(shadow, (10, 14), mask)
    body = Image.new("RGB", (W, H), shell)
    img.paste(body, (0, 0), mask)
    d = ImageDraw.Draw(img)
    inner = tuple(max(0, c - 22) for c in shell)
    mask2 = Image.new("L", (W * ss, H * ss), 0)
    ImageDraw.Draw(mask2).polygon([(x * ss, y * ss) for x, y in _egg_points(450, 605, 400, 548)], fill=255)
    mask2 = mask2.resize((W, H), Image.LANCZOS)
    hi = Image.new("RGB", (W, H), tuple(min(255, c + 14) for c in shell))
    img.paste(hi, (0, 0), mask2)
    d.arc((60, 150, 420, 520), 200, 260, fill=(255, 255, 255), width=10)       # блик
    return img, inner


# ───────────── заглушка-питомец ─────────────

def _dark(color, k=0.55):
    return tuple(int(c * k) for c in color)


def _creature(size, color, stage, state, mood):
    """Рисует встроенного питомца (яйцо или существо) на прозрачном квадрате."""
    from PIL import Image, ImageDraw
    s = size * 2
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = max(4, s // 90)

    def P(x, y):
        return (x * s, y * s)

    def box(cx, cy, rx, ry):
        return (P(cx - rx, cy - ry), P(cx + rx, cy + ry))

    gray = state == "dead"
    base = (170, 170, 170) if gray else color
    if state == "sick":
        base = tuple(int(c * 0.6 + g * 0.4) for c, g in zip(base, (150, 205, 110)))
    outline = _dark(base, 0.45)

    if stage == "egg":
        shell = (236, 232, 222) if not gray else (190, 190, 190)
        pts = [(cx * 1, cy * 1) for cx, cy in _egg_points(0.5 * s, 0.56 * s, 0.27 * s, 0.36 * s)]
        d.polygon(pts, fill=shell, outline=outline)
        d.line(pts + [pts[0]], fill=outline, width=lw)
        for dx, dy, r in ((-0.1, -0.1, 0.05), (0.09, -0.02, 0.04), (-0.04, 0.12, 0.045), (0.1, 0.17, 0.03)):
            d.ellipse(box(0.5 + dx, 0.56 + dy, r, r), fill=base)
        if state in ("sick", "dying", "dead"):
            zig = [P(0.40, 0.36), P(0.46, 0.42), P(0.42, 0.47), P(0.5, 0.53), P(0.46, 0.58)]
            d.line(zig, fill=outline, width=lw)
        return im.resize((size, size), Image.LANCZOS)

    r = {"baby": 0.28, "teen": 0.33, "adult": 0.37, "elder": 0.39}[stage]
    cx, cy = 0.5, 0.56
    if stage in ("adult", "elder"):
        for fx in (-0.17, 0.17):
            d.ellipse(box(cx + fx, cy + r * 0.88, 0.09, 0.05), fill=base, outline=outline, width=lw)
    if stage != "baby":
        for fx in (-1, 1):
            tri = [P(cx + fx * r * 0.35, cy - r * 0.8), P(cx + fx * r * 0.95, cy - r * 1.25),
                   P(cx + fx * r * 0.85, cy - r * 0.45)]
            d.polygon(tri, fill=base, outline=outline)
            d.line(tri + [tri[0]], fill=outline, width=lw)
    d.ellipse(box(cx, cy, r, r * 0.92), fill=base, outline=outline, width=lw)
    belly = tuple(min(255, int(c * 1.15 + 25)) for c in base)
    d.ellipse(box(cx, cy + r * 0.28, r * 0.6, r * 0.5), fill=belly)

    ex, ey, er = r * 0.42, cy - r * 0.12, r * 0.13
    happy = mood == "happy"
    for sx in (-1, 1):
        x = cx + sx * ex
        if happy:
            d.arc(box(x, ey, er * 1.1, er * 1.1), 200, 340, fill=outline, width=lw + 2)
        elif state == "dead":
            d.line([P(x - er, ey - er), P(x + er, ey + er)], fill=outline, width=lw + 2)
            d.line([P(x - er, ey + er), P(x + er, ey - er)], fill=outline, width=lw + 2)
        elif state == "dying":
            d.arc(box(x, ey, er, er), 20, 160, fill=outline, width=lw + 2)
        elif state == "weak":
            d.line([P(x - er, ey), P(x + er, ey)], fill=outline, width=lw + 2)
        elif state == "sick":
            d.ellipse(box(x, ey, er * 1.1, er * 1.1), fill=(255, 255, 255), outline=outline, width=lw)
            d.ellipse(box(x + sx * er * 0.2, ey, er * 0.4, er * 0.4), fill=outline)
        else:
            d.ellipse(box(x, ey, er, er * 1.15), fill=outline)
            d.ellipse(box(x - er * 0.3, ey - er * 0.35, er * 0.3, er * 0.3), fill=(255, 255, 255))
        if state == "sad" and not happy:
            d.ellipse(box(x + sx * er * 0.6, ey + er * 2.1, er * 0.28, er * 0.45), fill=(120, 190, 255))
    if happy:
        for sx in (-1, 1):
            d.ellipse(box(cx + sx * r * 0.62, cy + r * 0.12, r * 0.12, r * 0.07), fill=(255, 140, 150))

    my = cy + r * 0.3
    if happy:
        d.arc(box(cx, my - r * 0.12, r * 0.28, r * 0.2), 20, 160, fill=outline, width=lw + 2)
    elif state == "healthy":
        d.arc(box(cx, my - r * 0.1, r * 0.22, r * 0.16), 20, 160, fill=outline, width=lw + 2)
    elif state in ("sad",):
        d.arc(box(cx, my + r * 0.12, r * 0.2, r * 0.14), 200, 340, fill=outline, width=lw + 2)
    elif state in ("weak", "dead"):
        d.line([P(cx - r * 0.15, my), P(cx + r * 0.15, my)], fill=outline, width=lw + 2)
    elif state == "sick":
        zig = [P(cx - r * 0.24 + i * r * 0.12, my + (r * 0.05 if i % 2 else -r * 0.05)) for i in range(5)]
        d.line(zig, fill=outline, width=lw + 2)
    else:
        d.ellipse(box(cx, my, r * 0.07, r * 0.1), fill=outline)

    if stage == "elder":
        for sx in (-1, 1):
            d.line([P(cx + sx * ex * 0.4, ey - er * 1.9), P(cx + sx * ex * 1.5, ey - er * 2.6)],
                   fill=(245, 245, 245), width=lw + 3)
            for k in (-1, 0, 1):
                d.line([P(cx + sx * r * 0.45, my + r * 0.02), P(cx + sx * r * 0.95, my + k * r * 0.12)],
                       fill=outline, width=max(2, lw - 1))
    return im.resize((size, size), Image.LANCZOS)


# ───────────── картинка из файла ─────────────

def _photo_tile(found, size, stage, state):
    from PIL import Image, ImageDraw, ImageEnhance, ImageOps
    img = Image.open(found.path)
    img.load()
    img = img.convert("RGBA")
    alpha = img.getchannel("A")
    bbox = alpha.getbbox()
    transparent = alpha.getextrema()[0] < 250 and bbox is not None
    if transparent:
        img = img.crop(bbox)
        img = ImageOps.contain(img, (size, size), Image.LANCZOS)
    else:
        img = ImageOps.fit(img, (size, size), Image.LANCZOS, centering=(0.5, 0.35))
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.size[0] - 1, img.size[1] - 1), 28, fill=255)
        img.putalpha(mask)

    if found.tint_state:
        sat, bright = STATE_TINT[state]
        rgb, a = img.convert("RGB"), img.getchannel("A")
        rgb = ImageEnhance.Color(rgb).enhance(sat)
        rgb = ImageEnhance.Brightness(rgb).enhance(bright)
        if state == "sick":
            rgb = Image.blend(rgb, Image.new("RGB", rgb.size, (140, 190, 110)), 0.18)
        img = rgb.convert("RGBA")
        img.putalpha(a)

    if found.scale_stage and stage in STAGE_SCALE and STAGE_SCALE[stage] < 1.0:
        k = STAGE_SCALE[stage]
        small = img.resize((max(1, int(img.size[0] * k)), max(1, int(img.size[1] * k))), Image.LANCZOS)
        img = small
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    tile.alpha_composite(img, ((size - img.size[0]) // 2, size - img.size[1]))
    return tile


# ───────────── значки действий ─────────────

def _heart(d, cx, cy, r, fill):
    d.ellipse((cx - r, cy - r, cx, cy), fill=fill)
    d.ellipse((cx, cy - r, cx + r, cy), fill=fill)
    d.polygon([(cx - r, cy - r * 0.35), (cx + r, cy - r * 0.35), (cx, cy + r * 1.05)], fill=fill)


def _star(d, cx, cy, r, fill):
    d.polygon([(cx, cy - r), (cx + r * 0.25, cy - r * 0.25), (cx + r, cy), (cx + r * 0.25, cy + r * 0.25),
               (cx, cy + r), (cx - r * 0.25, cy + r * 0.25), (cx - r, cy), (cx - r * 0.25, cy - r * 0.25)], fill=fill)


def _icon(d, kind, cx, cy, r):
    """Значок действия: яблоко, сердце или мячик."""
    if kind == "feed":
        d.ellipse((cx - r, cy - r * 0.8, cx + r, cy + r), fill=(226, 66, 62))
        d.ellipse((cx - r * 0.6, cy - r * 0.55, cx - r * 0.2, cy - r * 0.15), fill=(255, 170, 160))
        d.line([(cx, cy - r * 0.8), (cx + r * 0.1, cy - r * 1.3)], fill=(90, 60, 30), width=max(2, int(r // 6)))
        d.ellipse((cx + r * 0.1, cy - r * 1.4, cx + r * 0.7, cy - r * 0.95), fill=(90, 190, 90))
    elif kind == "pet":
        _heart(d, cx, cy, r * 0.8, (236, 84, 120))
    else:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(80, 150, 230))
        d.arc((cx - r, cy - r, cx + r, cy + r), 200, 340, fill=(255, 255, 255), width=max(2, int(r // 5)))
        d.arc((cx - r, cy - r, cx + r, cy + r), 20, 160, fill=(255, 255, 255), width=max(2, int(r // 5)))


def _action_overlay(size, kind):
    from PIL import Image, ImageDraw
    s = size * 2
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == "feed":
        _icon(d, "feed", s * 0.16, s * 0.80, s * 0.09)
        _icon(d, "feed", s * 0.84, s * 0.88, s * 0.06)
    elif kind == "pet":
        _heart(d, s * 0.82, s * 0.16, s * 0.07, (236, 84, 120))
        _heart(d, s * 0.70, s * 0.07, s * 0.045, (255, 130, 160))
        _heart(d, s * 0.92, s * 0.32, s * 0.04, (255, 130, 160))
        _heart(d, s * 0.14, s * 0.2, s * 0.05, (255, 130, 160))
    elif kind == "play":
        _icon(d, "play", s * 0.84, s * 0.84, s * 0.09)
        _star(d, s * 0.14, s * 0.18, s * 0.06, (255, 214, 70))
        _star(d, s * 0.86, s * 0.2, s * 0.045, (255, 214, 70))
        _star(d, s * 0.24, s * 0.5, s * 0.03, (255, 255, 255))
    return im.resize((size, size), Image.LANCZOS)


def make_tile(view, action=None, size=TILE):
    """Квадрат с питомцем под текущую стадию, состояние и действие."""
    from PIL import Image
    look, stage, state = view["look"], view["stage"], view["state"]
    found = assets.find_image(look, stage, state, action)
    mood = "happy" if action and state not in ("dying", "dead") else None
    tile = None
    if not found.procedural:
        try:
            tile = _photo_tile(found, size, stage, state)
        except Exception:
            tile = None
    if tile is None:
        color = assets.BUILTIN_LOOKS.get(look) or _fallback_color(look)
        tile = _creature(size, color, stage, state, mood)
    if action:
        tile.alpha_composite(_action_overlay(size, action))
    return tile


def _fallback_color(look):
    colors = list(assets.BUILTIN_LOOKS.values())
    return colors[sum(ord(c) for c in look) % len(colors)]


# ───────────── карточка ─────────────

def _hp_bar(d, x, y, w, h, hp, state):
    segs = 20
    gap = 4
    sw = (w - gap * (segs - 1)) / segs
    filled = math.ceil(hp / 5)
    color = STATE_COLORS[state]
    for i in range(segs):
        x0 = x + i * (sw + gap)
        d.rounded_rectangle((x0, y, x0 + sw, y + h), 4, fill=color if i < filled else (214, 208, 222))


def render_card(view, action=None):
    """PNG-карточка (байты). Бросает ImportError, если нет Pillow."""
    from PIL import Image, ImageDraw
    img, inner = _background(view["look"])
    d = ImageDraw.Draw(img)
    state, stage = view["state"], view["stage"]

    # имя
    name, font = _fit(d, view["name"], 470, 54)
    _center(d, 450, 112, name, font, INK)
    sub = f"{texts.STAGE_NAMES[stage]} · ур. {view['level']}"
    _center(d, 450, 182, sub, _font(28), tuple(max(0, c - 30) for c in INK))

    # экранчик
    sx0, sy0, sx1, sy1 = 190, 245, 710, 725
    d.rounded_rectangle((sx0 - 14, sy0 - 14, sx1 + 14, sy1 + 14), 38, fill=(74, 68, 92))
    d.rounded_rectangle((sx0, sy0, sx1, sy1), 26, fill=LCD if state != "dead" else (170, 174, 160))
    screen = Image.new("RGBA", (sx1 - sx0, sy1 - sy0), (0, 0, 0, 0))
    tile = make_tile(view, action)
    screen.alpha_composite(tile, ((screen.size[0] - TILE) // 2, 12))
    sd = ImageDraw.Draw(screen)
    for y in range(0, screen.size[1], 4):                                 # линии ЖК
        sd.line([(0, y), (screen.size[0], y)], fill=(40, 50, 30, 16))
    if state == "dead":
        _center(sd, screen.size[0] / 2, 10, "R.I.P.", _font(30, True), (60, 60, 60, 255))
    foot = texts.ACTION_TITLES[action] if action else texts.STATE_LABELS[state]
    foot_text, foot_font = _fit(sd, foot, screen.size[0] - 30, 30)
    _center(sd, screen.size[0] / 2, screen.size[1] - 58, foot_text, foot_font, LCD_DARK + (255,))
    mask = Image.new("L", screen.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, screen.size[0] - 1, screen.size[1] - 1), 26, fill=255)
    base = img.crop((sx0, sy0, sx1, sy1)).convert("RGBA")
    base.alpha_composite(screen)
    img.paste(base.convert("RGB"), (sx0, sy0), mask)
    d = ImageDraw.Draw(img)

    # HP
    d.text((190, 755), "HP", font=_font(30, True), fill=INK)
    hp_text = f"{view['hp']}/100"
    d.text((710 - d.textlength(hp_text, font=_font(30, True)), 755), hp_text, font=_font(30, True), fill=INK)
    _hp_bar(d, 190, 800, 520, 38, view["hp"], state)

    # строки
    label = texts.STATE_LABELS[state]
    _center(d, 450, 862, label, _font(36, True), tuple(int(c * 0.8) for c in STATE_COLORS[state]))
    _center(d, 450, 914, f"Возраст: {engine.format_age(view['age'])}", _font(28), INK)

    # кнопки
    for cx, kind, title in ((300, "feed", "покормить"), (450, "pet", "погладить"), (600, "play", "поиграть")):
        d.ellipse((cx - 44, 984, cx + 44, 1072), fill=(255, 255, 255), outline=(150, 140, 170), width=4)
        _icon(d, kind, cx, 1030, 24)
        _center(d, cx, 1082, title, _font(21), INK)

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
