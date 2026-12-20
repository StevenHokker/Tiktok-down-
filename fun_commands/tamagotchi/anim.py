"""Анимация действий (/покормить, /погладить, /поиграть) поверх обычной карточки.

Карточка (фон, рамка, панель HP, надписи) считается один раз слоями из render._layers. Дальше на
каждый кадр рисуется только комната: лучи, тень, питомец с «резиной» (сжатие и растяжение, прыжки,
переворот), летающие предметы, сердечки, конфетти, всплывающие слова со взрывом-наклейкой и плавающие
«+1». Спрайты рисуются один раз и кэшируются, на кадр остаются дешёвые вставки.

Формат один: видео H.264 (MP4) через ffmpeg. Кадры идут в ffmpeg по мере рисования, так что
кодирование идёт параллельно с отрисовкой. Цвет, зерно и сдвиг краски (style.finish) считаются
для неподвижной части один раз, а для комнаты на каждый кадр: это три быстрых операции.
"""
import io
import math
import os
import random
import shutil
import subprocess
import tempfile

from . import creatures, gfx, render, room, settings, style
from .gfx import OUT, WHITE, Canvas, mix

RW, RH = room.RW, room.RH
CX = render.FEET[0]
BOTTOM = render.FEET[1] - int(render.TILE * 0.94) + render.TILE      # низ тайла питомца в координатах комнаты
MOUTH = (CX, 400)

WORDS = {
    "feed": ["НЯМ!", "ЧАВК!", "ХРУМ!", "ОЙ ВСЁ!"],
    "pet": ["МУР~", "ЕЩЁ!", "ТАЕТ~", "ЛАСКА!"],
    "play": ["УРА!", "ВЖУХ!", "ЛОВИ!", "ГОЛ!"],
}
RAYS = {"feed": (255, 214, 90), "pet": (255, 150, 190), "play": (120, 205, 255)}
CONFETTI = [(255, 120, 150), (110, 210, 240), (255, 220, 90), (160, 230, 130), (190, 150, 250), (255, 160, 80)]

_S = {}          # спрайты
_T = {}          # спрайты с текстом


# ───────────── спрайты ─────────────

def _mk(w, h, fn):
    c = Canvas(w, h, 3)
    fn(c)
    return c.result(w, h)


def _fish(c):
    c.part(lambda p: p.poly([(66, 32), (92, 12), (92, 52)]), (90, 160, 230), ow=1.6, shade=1.2, hl=0.6)
    c.part(lambda p: p.poly([(34, 18), (50, 4), (60, 20)]), (90, 160, 230), ow=1.6, shade=1.0, hl=0.5)
    c.part(lambda p: p.ell(44, 32, 30, 18), (120, 200, 245), ow=1.8, shade=2.0, hl=1.0)
    c.pen(WHITE).ell(27, 28, 6)
    c.pen(OUT).ell(26, 28, 3)
    c.pen((255, 150, 170)).ell(38, 38, 4, 3)


def _cupcake(c):
    c.part(lambda p: p.poly([(18, 46), (62, 46), (55, 78), (25, 78)]), (240, 170, 100), ow=1.8, shade=1.6, hl=0.6)
    for x in (30, 40, 50):
        c.pen((200, 120, 70)).line([(x, 50), (x - 1, 74)], 1.6)
    c.part(lambda p: p.ell(40, 42, 25, 13), (255, 150, 190), ow=1.8, shade=1.6, hl=0.8)
    c.part(lambda p: p.ell(40, 30, 18, 11), (255, 170, 205), ow=1.8, shade=1.4, hl=0.8)
    c.part(lambda p: p.ell(40, 20, 10, 9), (255, 190, 220), ow=1.6, shade=1.0, hl=0.7)
    c.part(lambda p: p.ell(40, 10, 6), (230, 50, 70), ow=1.4, shade=1.0, hl=0.6)


def _note(c):
    c.part(lambda p: p.curve([(26, 56), (26, 10)], 4.5), (70, 60, 120), ow=1.2, shade=0, hl=0)
    c.part(lambda p: p.curve([(26, 10), (42, 18), (40, 34)], 5.5), (70, 60, 120), ow=1.2, shade=0, hl=0)
    c.part(lambda p: p.ell(16, 58, 12, 9), (90, 78, 150), ow=1.6, shade=1.2, hl=0.6)


def _glove(c):
    """Мультяшная перчатка пальцами вверх: потом её разворачивают вниз."""
    white, edge = (255, 255, 255), (206, 210, 232)
    for x, top in ((38, 42), (54, 30), (70, 28), (86, 38)):
        c.part(lambda p, x=x, top=top: p.rrect(x - 8, top, x + 8, 96, 8), white, ow=2.0, shade=2.0, hl=0.8, shade_col=edge)
    c.part(lambda p: p.ell(104, 92, 11, 21), white, ow=2.0, shade=2.0, hl=0.8, shade_col=edge)
    c.part(lambda p: p.ell(62, 104, 38, 30), white, ow=2.2, shade=3.0, hl=1.0, shade_col=edge)
    c.part(lambda p: p.rrect(28, 124, 98, 150, 10), (230, 70, 84), ow=2.0, shade=2.0, hl=1.0)


def _burst(c):
    """Белый взрыв-наклейка за всплывающим словом."""
    pts = []
    for i in range(32):
        a = math.pi * i / 16
        rr = 1.0 if i % 2 == 0 else 0.80
        pts.append((150 + 138 * rr * math.cos(a), 90 + 80 * rr * math.sin(a)))
    c.part(lambda p: p.poly(pts), (255, 255, 255), ow=2.4, shade=3.0, hl=0.0, shade_col=(206, 210, 232))


def _crumb(c):
    c.part(lambda p: p.ell(10, 10, 6), (226, 178, 110), ow=1.2, shade=0.8, hl=0.4)


def sprites():
    if _S:
        return _S
    _S["heart"] = _mk(72, 72, lambda c: creatures.heart(c, 36, 34, 27))
    _S["heart_pink"] = _mk(72, 72, lambda c: creatures.heart(c, 36, 34, 27, (255, 132, 170)))
    _S["star"] = _mk(64, 64, lambda c: creatures.star4(c, 32, 32, 28))
    _S["star_w"] = _mk(64, 64, lambda c: creatures.star4(c, 32, 32, 28, (255, 255, 255)))
    _S["apple"] = _mk(84, 84, lambda c: render._apple(c, 42, 46, 27))
    _S["cookie"] = _mk(70, 70, lambda c: render._cookie(c, 35, 35, 27))
    _S["fish"] = _mk(100, 64, _fish)
    _S["cupcake"] = _mk(80, 84, _cupcake)
    _S["ball"] = _mk(90, 90, lambda c: render._beach_ball(c, 45, 45, 38))
    _S["note"] = _mk(48, 72, _note)
    _S["glove"] = _mk(130, 152, _glove)
    _S["crumb"] = _mk(20, 20, _crumb)
    _S["burst"] = _mk(300, 180, _burst)
    return _S


def _text(txt, size, fill, stroke=OUT):
    key = (txt, size, fill, stroke)
    if key in _T:
        return _T[key]
    from PIL import Image, ImageDraw
    font = gfx.font(size)
    sw = max(3, size // 8)
    dep = max(3, size // 14)                                         # объём: жёсткая тень буквы, как у заголовка погоды
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    l, t, r, b = probe.textbbox((0, 0), txt, font=font, stroke_width=sw)
    pad = 4
    layer = Image.new("RGBA", (r - l + pad * 2 + dep, b - t + pad * 2 + dep), tuple(stroke) + (0,))
    d = ImageDraw.Draw(layer)
    d.text((pad - l + dep, pad - t + dep), txt, font=font, fill=tuple(mix(fill, stroke, 0.55)) + (255,),
           stroke_width=sw, stroke_fill=tuple(stroke) + (255,))
    d.text((pad - l, pad - t), txt, font=font, fill=tuple(fill) + (255,), stroke_width=sw, stroke_fill=tuple(stroke) + (255,))
    _T[key] = layer
    return layer


# ───────────── примитивы кадра ─────────────

def _clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def _out_back(u):
    u = _clamp(u)
    return 1 + 2.70158 * (u - 1) ** 3 + 1.70158 * (u - 1) ** 2


def _blit(img, spr, cx, cy, s=1.0, rot=0.0, a=1.0):
    from PIL import Image
    if a <= 0.02 or s <= 0.02:
        return
    if abs(s - 1.0) > 0.01:
        spr = spr.resize((max(1, int(spr.width * s + 0.5)), max(1, int(spr.height * s + 0.5))), Image.BILINEAR)
    if rot:
        spr = spr.rotate(rot, resample=Image.BILINEAR, expand=True)
    mask = spr.getchannel("A")
    if a < 0.99:
        mask = mask.point(lambda v, a=a: int(v * a))
    img.paste(spr.convert("RGB"), (int(cx - spr.width / 2), int(cy - spr.height / 2)), mask)


def _tint_mask(img, mask, color):
    img.paste(color, (0, 0), mask)


def _rays(img, t, color, strength):
    from PIL import Image, ImageDraw
    if strength <= 0.02:
        return
    mask = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(mask)
    cx, cy = CX, 370
    spin = t * 50.0
    for i in range(0, 16, 2):
        a0 = math.radians(spin + i * 22.5)
        a1 = math.radians(spin + i * 22.5 + 11.5)
        d.polygon([(cx, cy), (cx + 900 * math.cos(a0), cy + 900 * math.sin(a0)),
                   (cx + 900 * math.cos(a1), cy + 900 * math.sin(a1))], fill=int(255 * strength))
    _tint_mask(img, mask, color)


def _ring(img, cx, cy, r, color, a, width=9):
    from PIL import Image, ImageDraw
    if a <= 0.02 or r < 4:
        return
    side = int(r * 2 + width * 2 + 4)
    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).ellipse((width, width, side - width, side - width), outline=int(255 * a), width=width)
    img.paste(color, (int(cx - side / 2), int(cy - side / 2)), mask)


def _shadow(img, rx, ry, a=0.36):
    from PIL import Image, ImageDraw, ImageFilter
    pad = 14
    w, h = int(rx * 2 + pad * 2), int(ry * 2 + pad * 2)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((pad, pad, w - pad, h - pad), fill=int(255 * a))
    mask = mask.filter(ImageFilter.GaussianBlur(max(2, ry * 0.45)))
    img.paste((34, 20, 56), (int(render.FEET[0] - w / 2), int(render.FEET[1] - 4 - h / 2)), mask)


def _pet(img, tile, dx=0.0, dy=0.0, sx=1.0, sy=1.0, rot=0.0):
    from PIL import Image
    spr = tile.resize((max(1, int(tile.width * sx)), max(1, int(tile.height * sy))), Image.BILINEAR)
    _blit(img, spr, CX + dx, BOTTOM + dy - spr.height / 2.0, 1.0, rot)


def _flash(img, t):
    from PIL import Image
    if t >= 0.14:
        return
    a = 0.5 * math.sin(math.pi * t / 0.14)
    if a > 0.02:
        img.paste((255, 255, 255), (0, 0), Image.new("L", img.size, int(255 * a)))


def _twinkles(img, t, k):
    sp = sprites()
    spots = ((120, 210), (690, 190), (160, 430), (700, 420), (300, 120), (560, 110))
    for i, (x, y) in enumerate(spots):
        ph = t * 9 + i * 1.7 + k
        s = 0.35 + 0.35 * (0.5 + 0.5 * math.sin(ph))
        _blit(img, sp["star" if i % 2 == 0 else "star_w"], x, y, s, rot=t * 90 + i * 30, a=0.9)


def _word(img, t, t0, word, pos, rot, color):
    u = (t - t0) / 0.16
    if u <= 0:
        return
    spr = _text(word, 66 if len(word) <= 5 else 54, color)
    pulse = 1.0 + 0.04 * math.sin(t * 22)
    k = _out_back(u)
    wob = rot + 3 * math.sin(t * 18)
    burst = sprites()["burst"]
    _blit(img, burst, pos[0], pos[1] + 3, k * pulse * max(0.85, (spr.width + 70) / 300.0), wob * 0.6)
    _blit(img, spr, pos[0], pos[1] + 3 * math.sin(t * 24), k, wob)


def _labels(img, t, gains):
    """Плавающие «+1»: поднимаются и остаются на последнем кадре."""
    u = (t - 0.62) / 0.26
    if u <= 0:
        return
    rise = _clamp(u)
    hp_gain, xp_gain = gains
    items = []
    if hp_gain:
        items.append(("+%d HP" % hp_gain, (255, 120, 150), CX - 170))
    if xp_gain:
        items.append(("+%d XP" % xp_gain, (110, 190, 255), CX + 170))
    for txt, color, x in items:
        spr = _text(txt, 40, color)
        _blit(img, spr, x, 250 - 55 * (1 - (1 - rise) ** 2), 0.7 + 0.3 * _out_back(u), a=_clamp(u * 3))


# ───────────── сценарии ─────────────

def _feed(img, tile, t, ctx):
    sp = sprites()
    _rays(img, t, RAYS["feed"], 0.17 * _clamp(1 - abs(t - 0.5) * 1.2))
    items = (("apple", -230, 0.30), ("cookie", 210, 0.46), ("fish", -60, 0.62), ("cupcake", 120, 0.78))
    sy = sx = 1.0
    dy = -2 * math.sin(t * 22)
    for _, _, ta in items:
        if t >= ta:
            k = math.exp(-(t - ta) * 16) * math.sin((t - ta) * 62)
            sy -= 0.10 * k
            sx += 0.08 * k
            dy -= abs(k) * 12
    _shadow(img, 104 * (0.5 + 0.5 * ctx["shadow"]) * sx, 19 * (0.5 + 0.5 * ctx["shadow"]))
    _pet(img, tile, dy=dy, sx=sx, sy=sy)
    for name, xo, ta in items:
        t0 = ta - 0.28
        if t0 <= t < ta:
            u = (t - t0) / (ta - t0)
            _blit(img, sp[name], MOUTH[0] + xo * (1 - u), -50 + (MOUTH[1] + 50) * u * u, 1.35 + 0.2 * u,
                  rot=(1 if xo > 0 else -1) * 420 * u)
        elif t >= ta:                                             # крошки и искры после проглатывания
            u = (t - ta) / 0.22
            if u < 1:
                for j in range(8):
                    ang = j * math.pi / 4 + ta * 9
                    dist = 110 * (1 - (1 - u) ** 2)
                    x, y = MOUTH[0] + dist * math.cos(ang), MOUTH[1] + dist * math.sin(ang) + 70 * u * u
                    _blit(img, sp["star" if j % 2 else "crumb"], x, y, 0.55 if j % 2 else 1.2, rot=u * 200, a=1 - u)
    _twinkles(img, t, 0.3)
    _word(img, t, 0.46, ctx["word"], (655, 330), -10, (255, 214, 90))
    _labels(img, t, ctx["gains"])


def _pet_scene(img, tile, t, ctx):
    sp = sprites()
    rng = random.Random(ctx["seed"])
    _rays(img, t, RAYS["pet"], 0.17 * _clamp(1 - abs(t - 0.5) * 1.2))
    on = 0.18 <= t <= 0.80
    ph = (t - 0.18) / 0.62
    sy, sx, rot = 1.0, 1.0, 0.0
    if on:
        sy = 0.955 + 0.018 * math.sin(ph * 2 * math.pi * 5)
        sx = 1.0 + 0.04 * (1 - sy) / 0.045
        rot = 2.2 * math.sin(ph * 2 * math.pi * 2.5)
    _shadow(img, 104 * (0.5 + 0.5 * ctx["shadow"]) * sx, 19 * (0.5 + 0.5 * ctx["shadow"]))
    _pet(img, tile, sx=sx, sy=sy, rot=rot)
    for ring_t in (0.22, 0.50):
        u = (t - ring_t) / 0.30
        if 0 <= u <= 1:
            _ring(img, CX, 360, 40 + 210 * u, RAYS["pet"], 0.65 * (1 - u))
    for k in range(16):                                           # сердечки веером
        ts = 0.12 + 0.042 * k
        u = (t - ts) / 0.36
        if 0 <= u <= 1:
            x0 = CX + rng.uniform(-100, 100)
            x = x0 + 26 * math.sin(u * 2 * math.pi * 1.4 + k)
            y = 260 - 230 * u
            s = (0.45 + 0.65 * _out_back(u / 0.35)) * (0.8 if k % 3 == 0 else 1.0)
            _blit(img, sp["heart" if k % 2 else "heart_pink"], x, y, s, rot=12 * math.sin(u * 9 + k), a=_clamp((1 - u) * 3.5))
    if t < 0.88:                                                  # рука
        if t < 0.18:
            u = t / 0.18
            hx, hy, hr = CX + 220 * (1 - u), -90 + 285 * _out_back(u) , 180
        elif t <= 0.80:
            hx = CX + 85 * math.sin(ph * 2 * math.pi * 2.5)
            hy = 195 + 9 * math.sin(ph * 2 * math.pi * 5)
            hr = 180 - 15 * math.cos(ph * 2 * math.pi * 2.5)
        else:
            u = (t - 0.80) / 0.08
            hx, hy, hr = CX + 100 * u, 195 - 330 * u * u, 180
        _blit(img, sp["glove"], hx, hy, 1.25, hr)
    _twinkles(img, t, 1.1)
    _word(img, t, 0.42, ctx["word"], (185, 330), 8, (255, 150, 185))
    _labels(img, t, ctx["gains"])


def _jump(t, t0, t1, h):
    if t0 <= t <= t1:
        u = (t - t0) / (t1 - t0)
        return 4 * u * (1 - u) * h, u
    return 0.0, None


def _play(img, tile, t, ctx):
    sp = sprites()
    rng = random.Random(ctx["seed"] + 7)
    _rays(img, t, RAYS["play"], 0.17 * _clamp(1 - abs(t - 0.5) * 1.2))
    dy, flip = 0.0, 0.0
    sx = sy = 1.0
    top = 1.0
    for t0, t1, h, spin in ((0.12, 0.40, 105, False), (0.50, 0.82, 135, True)):
        jump, u = _jump(t, t0, t1, h)
        if u is not None:
            dy = -jump
            top = h
            sy, sx = 1.05, 0.97
            if spin:
                flip = 360 * (u ** 0.85)
        if t0 - 0.05 <= t < t0:
            k = (t - (t0 - 0.05)) / 0.05
            sy, sx = 1 - 0.12 * k, 1 + 0.10 * k
        if t1 <= t < t1 + 0.07:
            k = 1 - (t - t1) / 0.07
            sy, sx = 1 - 0.14 * k, 1 + 0.12 * k
    lift = _clamp(-dy / max(1.0, top))
    _shadow(img, 104 * (0.5 + 0.5 * ctx["shadow"]) * (1 - 0.3 * lift), 19 * (0.5 + 0.5 * ctx["shadow"]) * (1 - 0.3 * lift), 0.36 * (1 - 0.4 * lift))
    _pet(img, tile, dy=dy, sx=sx, sy=sy, rot=flip)

    def ball_at(tt):
        return 60 + 700 * tt, 540 - 300 * abs(math.sin(2.5 * math.pi * tt))
    for k, a in ((3, 0.18), (2, 0.30), (1, 0.45)):                 # хвост мяча
        bx, by = ball_at(max(0.0, t - 0.028 * k))
        _blit(img, sp["ball"], bx, by, 0.85, rot=720 * t, a=a)
    bx, by = ball_at(t)
    _blit(img, sp["ball"], bx, by, 1.0, rot=720 * t)

    pieces = ctx.setdefault("confetti", [
        (rng.uniform(20, 800), rng.uniform(0, 0.40), rng.uniform(560, 860), rng.uniform(12, 42), rng.uniform(300, 900),
         rng.choice(CONFETTI), rng.uniform(10, 17), rng.uniform(5, 9)) for _ in range(42)])
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    for x0, ts, vy, amp, spin, col, cw, ch in pieces:
        if t < ts:
            continue
        u = t - ts
        x, y = x0 + amp * math.sin(u * 11 + x0), -20 + vy * u
        if y > RH + 20:
            continue
        a = math.radians(spin * u)
        pts = [(x + math.cos(a) * px - math.sin(a) * py, y + math.sin(a) * px + math.cos(a) * py)
               for px, py in ((-cw / 2, -ch / 2), (cw / 2, -ch / 2), (cw / 2, ch / 2), (-cw / 2, ch / 2))]
        d.polygon(pts, fill=col)
    for k, ts in enumerate((0.50, 0.62, 0.74)):                    # ноты
        u = (t - ts) / 0.34
        if 0 <= u <= 1:
            _blit(img, sp["note"], CX + (-150 + 150 * k) + 20 * math.sin(u * 8 + k), 230 - 170 * u,
                  0.7 + 0.5 * _out_back(u / 0.3), rot=10 * math.sin(u * 6), a=_clamp((1 - u) * 3))
    _twinkles(img, t, 2.0)
    _word(img, t, 0.28, ctx["word"], (185, 330), 8, (120, 210, 255))
    _labels(img, t, ctx["gains"])


SCENES = {"feed": _feed, "pet": _pet_scene, "play": _play}


# ───────────── кадры ─────────────

def _frames(view, action, gains, seed, scale, n):
    """Генератор готовых RGB-кадров карточки (PIL.Image). Первым делом отдаёт (ширина, высота)."""
    from PIL import Image
    layers = render._layers(view, action, with_pet=False)
    base_scene = layers["scene"].convert("RGB")
    tile = layers["tile"]
    S = float(scale)
    full = (render.W, render.H) if S == 1.0 else (round(render.W * S), round(render.H * S))
    full = (full[0] // 2 * 2, full[1] // 2 * 2)                     # H.264 любит чётные размеры
    room_size = (round(RW * S), round(RH * S))
    pos = (round(render.ROOM_X * S), round(render.ROOM_Y * S))
    bg = layers["bg"].convert("RGB")
    mask, overlay = layers["mask"], layers["overlay"]
    if S != 1.0 or full != (render.W, render.H):
        bg = bg.resize(full, Image.LANCZOS)
        mask = mask.resize(room_size, Image.LANCZOS)
        overlay = overlay.resize(full, Image.LANCZOS)
    # Всё неподвижное склеиваем один раз: фон + оформление. На кадр остаётся только комната.
    static = bg.convert("RGBA")
    static.alpha_composite(overlay)
    grain_full = style.grain(full)
    static = style.finish(static.convert("RGB"), grain_full)
    grain_room = grain_full.crop((pos[0], pos[1], pos[0] + room_size[0], pos[1] + room_size[1]))
    over_room = overlay.crop((pos[0], pos[1], pos[0] + room_size[0], pos[1] + room_size[1]))   # бейдж и плашка внутри комнаты
    over_rgb, over_alpha = over_room.convert("RGB"), over_room.getchannel("A")

    seed = int(seed if seed is not None else view.get("id", 0) * 31 + len(view.get("name", "")))
    rng = random.Random(seed + sum(ord(ch) for ch in action))
    ctx = {"word": rng.choice(WORDS[action]), "gains": gains, "seed": seed, "shadow": layers["shadow_scale"]}
    sprites()
    scene_fn = SCENES[action]
    yield full
    for i in range(n):
        t = i / (n - 1.0)
        scene = base_scene.copy()
        scene_fn(scene, tile, t, ctx)
        _flash(scene, t)
        if room_size != scene.size:
            scene = scene.resize(room_size, Image.BILINEAR)
        scene.paste(over_rgb, (0, 0), over_alpha)
        scene = style.finish(scene, grain_room)
        frame = static.copy()
        frame.paste(scene, pos, mask)
        yield frame



# ───────────── GIF ─────────────

def render_action_gif(view, action, gains=(0, 1), seed=None):
    """Рендерит GIF из тех же кадров, что используются для MP4."""
    from PIL import Image

    if action not in SCENES:
        raise ValueError("Неизвестное действие: %s" % action)

    scale = float(settings.ANIM_SCALE)
    n = max(8, int(settings.ANIM_FRAMES))
    gen = _frames(view, action, gains, seed, scale, n)
    next(gen)  # размеры кадров

    frames = list(gen)
    if len(frames) != n:
        raise RuntimeError("Неверное количество кадров GIF")

    palette = frames[0].convert(
        "P", palette=Image.ADAPTIVE, colors=128
    )
    converted = [palette]
    converted.extend(
        frame.quantize(palette=palette, dither=Image.Dither.NONE)
        for frame in frames[1:]
    )

    durations = [int(settings.ANIM_FRAME_MS)] * n
    durations[-1] = int(settings.ANIM_END_HOLD_MS)

    out = io.BytesIO()
    converted[0].save(
        out,
        format="GIF",
        save_all=True,
        append_images=converted[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )
    return out.getvalue()

# ───────────── видео ─────────────

LIGHT_SCALE = 0.75           # во сколько раз уменьшаем кадр при повторной (лёгкой) попытке

_encoders_cache = {}


def ffmpeg_path():
    return shutil.which("ffmpeg")


def _encoder_args(name, preset=None):
    """Параметры кодека. libx264 основной, остальные нужны, если у ffmpeg собран без x264."""
    if name == "libx264":
        return ["-c:v", "libx264", "-preset", str(preset or settings.VIDEO_PRESET), "-tune", "animation",
                "-crf", str(settings.VIDEO_CRF), "-profile:v", "main", "-pix_fmt", "yuv420p"]
    if name == "libopenh264":
        return ["-c:v", "libopenh264", "-b:v", "1400k", "-pix_fmt", "yuv420p"]
    return ["-c:v", "mpeg4", "-q:v", "4", "-pix_fmt", "yuv420p"]


def available_encoders(exe=None):
    """Какие из кодеков (в порядке предпочтения) есть в ffmpeg. Список запрашиваем один раз."""
    exe = exe or ffmpeg_path()
    if not exe:
        return []
    if exe not in _encoders_cache:
        try:
            out = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, timeout=20).stdout.decode("utf-8", "replace")
        except Exception:
            out = ""
        found = [name for name in ("libx264", "libopenh264", "mpeg4") if (" " + name + " ") in out]
        _encoders_cache[exe] = found or ["libx264"]          # список не получили: пробуем основной
    return list(_encoders_cache[exe])


def _encode(exe, codec, view, action, gains, seed, scale, preset=None):
    n = max(8, int(settings.VIDEO_FRAMES))
    fps = int(settings.VIDEO_FPS)
    hold = float(settings.VIDEO_HOLD_SEC)
    gen = _frames(view, action, gains, seed, scale, n)
    width, height = next(gen)

    fd, out_path = tempfile.mkstemp(suffix=".mp4", prefix="pet_")
    os.close(fd)
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-framerate", str(fps), "-i", "-",
           "-an", "-vf", f"tpad=stop_mode=clone:stop_duration={hold}"] + _encoder_args(codec, preset) + \
          ["-r", str(fps), "-movflags", "+faststart", "-f", "mp4", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    thumb = None
    try:
        for i, frame in enumerate(gen):
            if i == n - 1:
                thumb = _thumbnail(frame)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read()
        if proc.wait(timeout=60) != 0:
            raise RuntimeError("ffmpeg (%s): %s" % (codec, err.decode("utf-8", "replace")[-300:]))
        with open(out_path, "rb") as fh:
            data = fh.read()
        if data[4:8] != b"ftyp":
            raise RuntimeError("ffmpeg (%s) вернул не MP4" % codec)
    except Exception:
        proc.kill()
        raise
    finally:
        for stream in (proc.stdin, proc.stderr):
            if stream is not None and not stream.closed:
                stream.close()
        try:
            os.remove(out_path)
        except OSError:
            pass
    return data, thumb, width, height, n / float(fps) + hold


def render_action_video(view, action, gains=(0, 1), seed=None, light=False):
    """MP4 (байты, миниатюра JPEG, ширина, высота, длительность в секундах).

    Пробует кодеки по очереди (libx264, затем запасные), чтобы видео получалось на любом ffmpeg.
    light=True: кадр меньше в LIGHT_SCALE раз и самый быстрый режим, для повторной попытки.
    Бросает исключение, только если видео не вышло ни с одним кодеком.
    """
    exe = ffmpeg_path()
    if not exe:
        raise RuntimeError("ffmpeg не найден")
    scale = float(settings.VIDEO_SCALE) * (LIGHT_SCALE if light else 1.0)
    preset = "ultrafast" if light else None
    last = None
    for codec in available_encoders(exe):
        try:
            return _encode(exe, codec, view, action, gains, seed, scale, preset)
        except Exception as err:                             # этот кодек не вышел: следующий
            last = err
    raise last or RuntimeError("нет подходящего видеокодека")


def _thumbnail(frame, width=320):
    from PIL import Image
    small = frame.resize((width, round(frame.size[1] * width / frame.size[0])), Image.BILINEAR)
    out = io.BytesIO()
    small.save(out, "JPEG", quality=80)
    return out.getvalue()
