"""Карточка питомца: мультяшная комната (Pillow).

Комната рисуется в room.py, питомцы-персонажи в creatures.py, общий мультяшный
инструментарий в gfx.py. Картинки от автора (assets/<вариант>/) вклеиваются в комнату как
наклейки с белой каймой. Нет файла: рисуется персонаж по имени. Нет Pillow: ImportError
(обработчик пришлёт текст).
"""
import io
import math

from . import aging, assets, creatures, engine, gfx, room, settings, style, texts
from .gfx import OUT, WHITE, Canvas, dark, light, mix

W, H = 900, 1200
TILE = 460                                   # сторона квадрата с питомцем
ROOM_X, ROOM_Y = 40, 150                     # где комната на карточке
FEET = (410, 565)                            # где стоят ноги питомца (в координатах комнаты)
INK = (62, 46, 84)
WOOD = (196, 140, 92)
STATE_COLORS = {
    "healthy": (84, 200, 110), "sad": (160, 206, 72), "weak": (244, 196, 56),
    "sick": (244, 146, 60), "dying": (230, 66, 70), "dead": (150, 150, 160),
}
STAGE_SCALE = creatures.STAGE_SCALE
STATE_TINT = {   # (насыщенность, яркость) для картинок без своего состояния
    "healthy": (1.0, 1.0), "sad": (0.8, 0.96), "weak": (0.6, 0.9),
    "sick": (0.45, 0.85), "dying": (0.25, 0.7), "dead": (0.0, 0.55),
}


def _font(size, bold=True):
    return gfx.font(size)


def _fit(draw, text, max_w, size, min_size=22):
    while size > min_size and draw.textlength(text, font=_font(size)) > max_w:
        size -= 2
    font = _font(size)
    if draw.textlength(text, font=font) > max_w:
        while len(text) > 1 and draw.textlength(text + "…", font=font) > max_w:
            text = text[:-1]
        text += "…"
    return text, font


# ───────────── картинка из файла: наклейка ─────────────

def _blur_grow(mask, r):
    from PIL import ImageFilter
    return mask.filter(ImageFilter.GaussianBlur(r / 2.0)).point(gfx._LUT)


def _sticker(found, size, stage, state):
    from PIL import Image, ImageEnhance, ImageOps, ImageDraw
    img = Image.open(found.path)
    img.load()
    img = img.convert("RGBA")
    alpha = img.getchannel("A")
    bbox = alpha.getbbox()
    transparent = alpha.getextrema()[0] < 250 and bbox is not None
    box = int(size * 0.74)
    if max(img.size) < box:                          # маленькая картинка (пиксель-арт): сперва целое число раз без размытия
        k = -(-box // max(img.size))
        img = img.resize((img.size[0] * k, img.size[1] * k), Image.NEAREST)
        alpha = img.getchannel("A")
        bbox = alpha.getbbox()
    if transparent:
        img = ImageOps.contain(img.crop(bbox), (box, box), Image.LANCZOS)
    else:
        img = ImageOps.fit(img, (box, box), Image.LANCZOS, centering=(0.5, 0.35))
        m = Image.new("L", img.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, img.size[0] - 1, img.size[1] - 1), int(box * 0.12), fill=255)
        img.putalpha(m)
    if found.tint_state:
        sat, bright = STATE_TINT[state]
        rgb, a = img.convert("RGB"), img.getchannel("A")
        rgb = ImageEnhance.Brightness(ImageEnhance.Color(rgb).enhance(sat)).enhance(bright)
        if state == "sick":
            rgb = Image.blend(rgb, Image.new("RGB", rgb.size, (140, 190, 110)), 0.18)
        img = rgb.convert("RGBA")
        img.putalpha(a)
    if found.scale_stage and stage in STAGE_SCALE and STAGE_SCALE[stage] < 1.0:
        k = STAGE_SCALE[stage]
        img = img.resize((max(1, int(img.size[0] * k)), max(1, int(img.size[1] * k))), Image.LANCZOS)
    pad = 22
    w, h = img.size[0] + pad * 2, img.size[1] + pad * 2
    a = Image.new("L", (w, h), 0)
    a.paste(img.getchannel("A"), (pad, pad))
    white = _blur_grow(a, 12)
    outline = _blur_grow(a, 17)
    st = Image.new("RGBA", (w + 10, h + 12), OUT + (0,))
    st.paste((34, 20, 56, 120), (10, 12), outline)                   # жёсткая тень наклейки, как у плашек погоды
    st.paste(OUT + (255,), (0, 0), outline)
    st.paste((255, 255, 255, 255), (0, 0), white)
    st.alpha_composite(img, (pad, pad))
    st = st.rotate(-4, resample=Image.BICUBIC, expand=True)
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    tile.alpha_composite(st, ((size - st.size[0]) // 2, int(size * 0.90) - st.size[1]))
    return tile, int(size * 0.90) - st.size[1]


def _sticker_fx(tile, size, stage, state, top_px):
    """Нимб, пот и пузыри над наклейкой, как у нарисованных питомцев."""
    if state not in ("weak", "sick", "dying", "dead"):
        return
    c = Canvas(100, 100, size * 2 / 100)
    g = creatures.G(c, stage, state, None)
    g.top = (50, max(12.0, top_px / size * 100 + 4))
    creatures.fx(g)
    tile.alpha_composite(c.result(size, size))


# ───────────── питомец ─────────────

def make_tile(view, action=None, size=TILE):
    """Квадрат с питомцем под текущую стадию, состояние и действие. Поверх рисуется старение."""
    look, stage, state = view["look"], view["stage"], view["state"]
    found = assets.find_image(look, stage, state, action)
    mood = "happy" if action and state not in ("dying", "dead") else None
    tile = None
    from_file = False
    if not found.procedural:
        try:
            tile, top = _sticker(found, size, stage, state)
            _sticker_fx(tile, size, stage, state, top)
            from_file = True
        except Exception:
            tile = None
    if tile is None:
        tile = creatures.make_creature(look, assets.look_color(look), size, stage, state, mood)
    try:
        tile = aging.apply(tile, stage, float(view.get("age") or 0), seed=int(view.get("id") or 0), extras=from_file)
    except Exception:
        pass                                         # старение это украшение: без него тоже работаем
    return tile


def _soft_shadow(img, cx, cy, rx, ry, alpha=90):
    from PIL import Image, ImageDraw, ImageFilter
    layer = Image.new("L", img.size, 0)
    ImageDraw.Draw(layer).ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=alpha)
    layer = layer.filter(ImageFilter.GaussianBlur(max(2, ry * 0.45)))
    img.paste((34, 20, 56, 255), (0, 0), layer)


# ───────────── действия: еда, сердечки, мяч ─────────────

def _apple(c, x, y, r):
    c.part(lambda p: (p.ell(x - r * 0.35, y, r * 0.72, r * 0.82), p.ell(x + r * 0.35, y, r * 0.72, r * 0.82)), (236, 66, 70), ow=1.8, shade=r * 0.18, hl=1.0)
    c.part(lambda p: p.curve([(x, y - r * 0.6), (x + r * 0.1, y - r * 1.2)], 5), (110, 70, 40), ow=1.2, shade=0, hl=0)
    c.part(lambda p: p.poly([(x + r * 0.15, y - r * 0.95), (x + r * 0.9, y - r * 1.3), (x + r * 0.6, y - r * 0.65)]), (90, 200, 96), ow=1.2, shade=0, hl=0)
    c.glint(x - r * 0.6, y - r * 0.3, r * 0.14, r * 0.22)


def _cookie(c, x, y, r):
    ck = c.part(lambda p: p.ell(x, y, r), (232, 178, 100), ow=1.8, shade=r * 0.16, hl=1.0)
    for dx, dy in ((-0.4, -0.3), (0.3, -0.45), (0.45, 0.2), (-0.2, 0.4), (0.0, 0.0)):
        c.pen((104, 62, 52)).ell(x + dx * r, y + dy * r, r * 0.14, r * 0.12)


def _beach_ball(c, x, y, r):
    b = c.part(lambda p: p.ell(x, y, r), (90, 160, 240), ow=1.8, shade=r * 0.18, hl=1.0)
    c.clip(b, lambda p: p.poly([(x - r, y - r * 0.2), (x + r, y - r * 0.6), (x + r, y - r * 0.15), (x - r, y + r * 0.25)]), (255, 255, 255))
    c.clip(b, lambda p: p.poly([(x - r * 0.2, y - r), (x + r * 0.3, y - r), (x + r * 0.2, y + r), (x - r * 0.3, y + r)]), (255, 214, 90))
    c.glint(x - r * 0.4, y - r * 0.45, r * 0.16, r * 0.24)


def _action_layer(action):
    c = Canvas(room.RW, room.RH, 2)
    if action == "feed":
        _apple(c, 572, 500, 36)
        _cookie(c, 640, 548, 26)
        creatures.star4(c, 540, 420, 12)
        creatures.star4(c, 676, 470, 9, (255, 255, 255))
    elif action == "pet":
        creatures.heart(c, 540, 250, 34)
        creatures.heart(c, 612, 336, 22, (255, 132, 170))
        creatures.heart(c, 300, 270, 26, (255, 132, 170))
        creatures.heart(c, 470, 176, 18)
        creatures.star4(c, 352, 360, 10, (255, 255, 255))
    elif action == "play":
        for a0, a1 in ((200, 250), (292, 330)):
            c.pen((255, 255, 255)).line(gfx.arc_pts(590, 520, 66, 66, a0, a1, 8), 4)
        _beach_ball(c, 590, 520, 36)
        creatures.star4(c, 300, 270, 14)
        creatures.star4(c, 560, 290, 10, (255, 255, 255))
        creatures.star4(c, 690, 420, 12)
        for i, (x, y, col) in enumerate(((250, 330, (255, 120, 150)), (520, 220, (110, 210, 240)), (640, 330, (255, 220, 90)), (340, 200, (160, 230, 130)))):
            a = i * 0.8
            c.part(lambda p, x=x, y=y, a=a: p.poly([(x + 9 * math.cos(a + k * math.pi / 2), y + 5 * math.sin(a + k * math.pi / 2)) for k in range(4)]),
                   col, ow=1.0, shade=0, hl=0)
    return c.result(room.RW, room.RH)


def _blood_layer():
    """Мультяшные красные брызги и подтёки поверх комнаты (для убитого командой питомца)."""
    c = Canvas(room.RW, room.RH, 2)
    red, dk = (196, 24, 44), (140, 14, 32)
    splats = ((410, 575, 74, 20), (300, 520, 34, 11), (540, 540, 40, 12), (250, 610, 26, 8), (600, 600, 30, 9))
    for x, y, rx, ry in splats:
        c.part(lambda p, x=x, y=y, rx=rx, ry=ry: (p.ell(x, y, rx, ry), p.ell(x - rx * 0.5, y - ry * 0.4, rx * 0.4, ry * 0.7),
                                                   p.ell(x + rx * 0.6, y + ry * 0.2, rx * 0.35, ry * 0.6)), red, ow=1.4, shade=2.0, hl=1.0, shade_col=dk)
    for x, y, h in ((330, 300, 120), (470, 260, 150), (560, 330, 90), (240, 360, 70)):      # подтёки на стене
        c.part(lambda p, x=x, y=y, h=h: (p.rrect(x - 5, y, x + 5, y + h, 5), p.ell(x, y + h, 8, 10), p.ell(x, y, 16, 10)),
               red, ow=1.2, shade=1.4, hl=0.8, shade_col=dk)
    for x, y, r in ((350, 440, 5), (455, 420, 4), (520, 470, 6), (380, 500, 4), (300, 470, 5)):
        c.part(lambda p, x=x, y=y, r=r: p.ell(x, y, r), red, ow=1.0, shade=0.8, hl=0.5, shade_col=dk)
    return c.result(room.RW, room.RH)


# ───────────── оформление ─────────────

def _background(pal, state):
    top = light(pal["wall"], 0.55)
    bot = light(pal["rug"], 0.5)
    if state in ("dying", "dead"):
        top, bot = mix(top, (120, 120, 150), 0.45), mix(bot, (90, 90, 120), 0.45)
    return style.background(top, bot, mix(top, WHITE, 0.55), (W, H))


def _icon(c, kind, cx, cy, r):
    if kind == "feed":
        _apple(c, cx, cy + r * 0.12, r * 0.66)
    elif kind == "pet":
        creatures.heart(c, cx, cy, r * 0.62, ow=1.5)
    else:
        _beach_ball(c, cx, cy, r * 0.62)


def _rr_fill(c, x0, y0, x1, y1, r, color, ow=1.6, shade=2.0, hl=0.8):
    r = max(1, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    return c.part(lambda p: p.rrect(x0, y0, x1, y1, r), color, ow=ow, shade=shade, hl=hl)


def _level_progress(xp, level):
    if level >= settings.MAX_LEVEL:
        return 1.0, "MAX"
    lo = settings.LEVEL_XP_STEP * (level - 1) ** 2
    hi = settings.LEVEL_XP_STEP * level ** 2
    return max(0.0, min(1.0, (xp - lo) / max(1, hi - lo))), f"{xp}/{hi}"


def _put_text(img, xy, text, font, fill, anchor="mm", stroke_width=0, stroke_fill=None):
    """Текст на прозрачный слой без тёмной каймы по краям (обычный draw.text на RGBA красит края в чёрный)."""
    from PIL import Image, ImageDraw
    probe = ImageDraw.Draw(img)
    l, t, r, b = probe.textbbox(xy, text, font=font, anchor=anchor, stroke_width=stroke_width)
    pad = 3
    l, t = max(0, int(l) - pad), max(0, int(t) - pad)
    r, b = min(img.size[0], int(r) + pad), min(img.size[1], int(b) + pad)
    if r <= l or b <= t:
        return
    base = tuple(stroke_fill if (stroke_width and stroke_fill) else fill)[:3]
    layer = Image.new("RGBA", (r - l, b - t), base + (0,))
    ImageDraw.Draw(layer).text((xy[0] - l, xy[1] - t), text, font=font, fill=tuple(fill)[:3] + (255,), anchor=anchor,
                               stroke_width=stroke_width, stroke_fill=(tuple(stroke_fill)[:3] + (255,)) if stroke_fill else None)
    img.alpha_composite(layer, (l, t))


def _layers(view, action=None, with_pet=True):
    """Слои карточки: фон, комната, маска комнаты, оформление поверх и тайл питомца.

    with_pet=False: комната пустая (без питомца, тени и эффектов), её анимирует anim.py.
    """
    from PIL import Image, ImageDraw
    look, stage, state = view["look"], view["stage"], view["state"]
    pal = room.palette_for(look, assets.look_color(look))
    acc = pal["acc"] if state != "dead" else (150, 150, 162)
    img = _background(pal, state)

    # ── комната + питомец ──
    scene = room.draw_room(look, assets.look_color(look), stage, state)
    sc = STAGE_SCALE.get(stage, 1.0)
    found = assets.find_image(look, stage, state, action)
    scale_shadow = sc if found.procedural or found.scale_stage else 1.0
    tile = make_tile(view, action)
    if with_pet:
        _soft_shadow(scene, FEET[0], FEET[1] - 4, 104 * (0.5 + 0.5 * scale_shadow), 19 * (0.5 + 0.5 * scale_shadow))
        hop = 14 if action and state not in ("dying", "dead") else 0
        scene.alpha_composite(tile, (FEET[0] - TILE // 2, FEET[1] - int(TILE * 0.94) - hop))
        if view.get("killed"):
            scene.alpha_composite(_blood_layer())
        if action:
            scene.alpha_composite(_action_layer(action))
    mask = Image.new("L", scene.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, scene.size[0] - 1, scene.size[1] - 1), 38, fill=255)

    # ── надписи, которые нужно измерить ──
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    name, name_font = _fit(probe, view["name"], 560, 52)
    name_w = probe.textlength(name, font=name_font)
    badge = f"{texts.STAGE_NAMES[stage]} · ур. {view['level']}"
    badge_w = probe.textlength(badge, font=_font(28))
    action_text = texts.ACTION_TITLES[action] if action else ("R.I.P." if state == "dead" else None)
    action_w = probe.textlength(action_text, font=_font(32)) if action_text else 0

    # ── оформление поверх ──
    c = Canvas(W, H, 2)
    bw = max(360, min(820, name_w + 150))
    bx0, bx1 = 450 - bw / 2, 450 + bw / 2

    # рамка комнаты: жёсткая тень, дерево, заклёпки
    fx0, fy0, fx1, fy1 = ROOM_X - 16, ROOM_Y - 16, ROOM_X + room.RW + 16, ROOM_Y + room.RH + 16
    style.hard_shadow(c, fx0, fy0, fx1, fy1, 54, 12, 14)
    c.pen(OUT + (0,)).rrect(ROOM_X, ROOM_Y, ROOM_X + room.RW, ROOM_Y + room.RH, 38)      # окно комнаты остаётся прозрачным
    c.part(lambda p: (p.rrect(fx0, fy0, fx1, fy1, 54), p.rrect(ROOM_X, ROOM_Y, ROOM_X + room.RW, ROOM_Y + room.RH, 38, fill=0)),
           mix(WOOD, (120, 120, 130), 0.55) if state == "dead" else WOOD, ow=2.4, shade=3.2, hl=1.6)
    for rx in (ROOM_X + 74, ROOM_X + room.RW - 74):
        for ry in (ROOM_Y - 8, ROOM_Y + room.RH + 8):
            style.rivet(c, rx, ry, 4.6)

    # бейдж стадии и плашка действия
    bdw = badge_w + 74
    style.hard_shadow(c, ROOM_X + 22, ROOM_Y + 20, ROOM_X + 22 + bdw, ROOM_Y + 72, 26, 5, 6)
    _rr_fill(c, ROOM_X + 22, ROOM_Y + 20, ROOM_X + 22 + bdw, ROOM_Y + 72, 26, (255, 255, 255), ow=2.0, shade=2.0, hl=0)
    creatures.star4(c, ROOM_X + 50, ROOM_Y + 46, 11, (255, 206, 70), ow=1.0)
    if action_text:
        aw = action_w + 60
        col = (255, 214, 90) if action else (74, 70, 96)
        style.hard_shadow(c, 450 - aw / 2, ROOM_Y + room.RH - 68, 450 + aw / 2, ROOM_Y + room.RH - 18, 25, 5, 6)
        _rr_fill(c, 450 - aw / 2, ROOM_Y + room.RH - 68, 450 + aw / 2, ROOM_Y + room.RH - 18, 25, col, ow=2.0, shade=2.0, hl=0.8)

    # панель
    px0, py0, px1, py1 = 40, 822, 860, 1024
    style.hard_shadow(c, px0, py0, px1, py1, 36, 10, 12)
    _rr_fill(c, px0, py0, px1, py1, 36, (255, 252, 247), ow=2.4, shade=3.0, hl=0)
    for rx in (px0 + 16, px1 - 16):
        style.rivet(c, rx, py1 - 14, 4.4)
    color = STATE_COLORS[state]
    hp = max(0, min(settings.MAX_HP, int(view["hp"])))
    creatures.heart(c, 86, 880, 23, color if state != "dead" else (170, 170, 180), ow=1.4)
    tx0, tx1, ty0, ty1 = 126, 690, 860, 902
    _rr_fill(c, tx0, ty0, tx1, ty1, 21, (228, 220, 238), ow=1.8, shade=0, hl=0)
    if hp > 0:
        fx1 = tx0 + (tx1 - tx0) * hp / settings.MAX_HP
        fill = _rr_fill(c, tx0, ty0, fx1, ty1, 21, color, ow=0, shade=3.0, hl=1.2)
        c.clip(fill, lambda p: [p.line([(tx0 + (tx1 - tx0) * i / 10, ty0), (tx0 + (tx1 - tx0) * i / 10, ty1)], 1.6, caps=False) for i in range(1, 10)],
               dark(color, 0.14))
        c.clip(fill, lambda p: p.rrect(tx0 + 8, ty0 + 5, fx1 - 8, ty0 + 12, 3), light(color, 0.5))
        c.pen(WHITE).ell(tx0 + 16, ty0 + 9, 2.6)                                   # блик на начале полоски
    # опыт
    prog, xp_text = _level_progress(int(view["xp"]), int(view["level"]))
    ex0, ex1, ey0, ey1 = 126, 690, 926, 946
    _rr_fill(c, ex0, ey0, ex1, ey1, 10, (228, 220, 238), ow=1.4, shade=0, hl=0)
    if prog > 0.01:
        _rr_fill(c, ex0, ey0, ex0 + (ex1 - ex0) * prog, ey1, 10, (110, 168, 250), ow=0, shade=2.0, hl=0.8)
    creatures.star4(c, 86, 936, 15, (255, 206, 70), ow=1.2)
    # состояние
    state_label = texts.STATE_LABELS[state]
    sw = probe.textlength(state_label, font=_font(30)) + 60
    style.hard_shadow(c, 66, 966, 66 + sw, 1010, 22, 4, 5)
    _rr_fill(c, 66, 966, 66 + sw, 1010, 22, color, ow=2.0, shade=2.0, hl=0.8)

    # кнопки
    buttons = (("feed", 300, (255, 216, 130), "покормить"), ("pet", 450, (255, 196, 216), "погладить"), ("play", 600, (166, 212, 255), "поиграть"))
    for kind, cx, bcol, _ in buttons:
        style.hard_shadow_ell(c, cx, 1096, 48, 6, 8)
        c.part(lambda p, cx=cx: p.ell(cx, 1096, 48), bcol, ow=2.2, shade=3.4, hl=1.4)
        _icon(c, kind, cx, 1096, 48)
        creatures.star4(c, cx - 33, 1066, 8, (255, 255, 255), ow=0.8)
    overlay = c.result(W, H)

    # ── лента с именем: чуть наклонена, жёсткая тень, надпись с объёмом ──
    rb = Canvas(W, 170, 2)
    for s_ in (-1, 1):
        x = bx0 if s_ < 0 else bx1
        rb.pen(OUT).poly([(x + s_ * 6 + 5, 46 + 8), (x - s_ * 52 + 5, 46 + 8), (x - s_ * 30 + 5, 76 + 8), (x - s_ * 52 + 5, 106 + 8), (x + s_ * 6 + 5, 106 + 8)])
    style.hard_shadow(rb, bx0, 30, bx1, 112, 30, 6, 9)
    for s_ in (-1, 1):
        x = bx0 if s_ < 0 else bx1
        rb.part(lambda p, s_=s_, x=x: p.poly([(x + s_ * 6, 46), (x - s_ * 52, 46), (x - s_ * 30, 76), (x - s_ * 52, 106), (x + s_ * 6, 106)]),
                dark(acc, 0.2), ow=1.8, shade=0, hl=0)
    _rr_fill(rb, bx0, 30, bx1, 112, 30, acc, ow=2.2, shade=3.0, hl=1.2)
    rb.pen(mix(acc, WHITE, 0.3)).rrect(bx0 + 22, 40, bx1 - 22, 46, 3)
    creatures.star4(rb, bx0 + 28, 70, 10, (255, 240, 150))
    creatures.star4(rb, bx1 - 28, 70, 10, (255, 240, 150))
    ribbon = rb.result(W, 170)
    _put_text(ribbon, (454, 76), name, name_font, dark(acc, 0.5), "mm", 5, dark(acc, 0.5))
    _put_text(ribbon, (450, 71), name, name_font, WHITE, "mm", 5, OUT)
    overlay.alpha_composite(ribbon.rotate(-1.4, resample=Image.BICUBIC, center=(450, 71)))

    # ── текст ──
    _put_text(overlay, (ROOM_X + 22 + 66, ROOM_Y + 46), badge, _font(28), INK, "lm")
    if action_text:
        _put_text(overlay, (450, ROOM_Y + room.RH - 43), action_text, _font(32), INK if action else WHITE, "mm")
    _put_text(overlay, (850 - 28, 881), f"{hp}/{settings.MAX_HP}", _font(30), INK, "rm")
    _put_text(overlay, (850 - 28, 936), xp_text, _font(22), (110, 100, 130), "rm")
    _put_text(overlay, (66 + sw / 2, 988), state_label, _font(30), WHITE, "mm", 2, dark(color, 0.45))
    _put_text(overlay, (840, 988), f"Возраст: {engine.format_age(view['age'])}", _font(26), INK, "rm")
    for _, cx, _, title in buttons:
        _put_text(overlay, (cx, 1166), title, _font(24), INK, "mm", 4, WHITE)

    # ── скотч и ленты по краям ──
    for tx, ty, ang in ((ROOM_X - 10, ROOM_Y - 10, 38), (ROOM_X + room.RW + 10, ROOM_Y - 10, -38),
                        (px0 + 16, py0 + 6, 38), (px1 - 16, py0 + 6, -38)):
        style.stick_tape(overlay, tx, ty, ang, 84, 30)
    overlay.alpha_composite(style.hazard(W, 14), (0, 0))
    overlay.alpha_composite(style.hazard(W, 14), (0, H - 14))

    return {"bg": img, "scene": scene, "mask": mask, "overlay": overlay, "tile": tile,
            "shadow_scale": scale_shadow}


def finish_static(img):
    """Цвет, зерно и сдвиг краски для готового кадра карточки. То же самое делает анимация."""
    return style.finish(img, style.grain(img.size))


def render_card(view, action=None, fmt="PNG"):
    """Карточка (байты): PNG по умолчанию или JPEG q95. Бросает ImportError, если нет Pillow."""
    L = _layers(view, action, with_pet=True)
    img = L["bg"]
    img.paste(L["scene"].convert("RGB"), (ROOM_X, ROOM_Y), L["mask"])
    img.alpha_composite(L["overlay"])
    img = finish_static(img.convert("RGB"))
    out = io.BytesIO()
    if fmt == "JPEG":
        img.save(out, "JPEG", quality=95, subsampling=0)
    else:
        img.save(out, "PNG", compress_level=1)
    return out.getvalue()
