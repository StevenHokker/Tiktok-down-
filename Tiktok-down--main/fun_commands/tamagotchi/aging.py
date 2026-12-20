"""Визуальное старение: накладывается поверх ГОТОВОЙ картинки питомца, ничего не перерисовывая.

Работает одинаково для PNG-наклеек от автора и для персонажей, нарисованных кодом. Берётся только
рамка питомца по альфа-каналу, дальше поверх рисуются признаки возраста:

  взрослый     лёгкая потёртость цвета, пара седых прядей на макушке
  старейшина   седина гуще, выцветшие краски, возрастные пятна, морщины на лбу,
               очки с белыми бровями и трость (у нарисованных кодом старейшин очки и трость
               уже есть в creatures.py, их не дублируем)

Набор признаков задаёт стадия, а сила эффекта растёт с реальным возрастом питомца
(settings.AGING_FULL_DAYS): чем дольше он держится, тем хуже выглядит.
"""
import random

from . import settings
from .gfx import OUT, Canvas, arc_pts

HAIR = (238, 238, 246)
WOOD = (150, 100, 60)


def age_t(age):
    """0.0 у новорождённого, 1.0 в возрасте settings.AGING_FULL_DAYS суток и старше. age в секундах."""
    return max(0.0, min(1.0, age / (settings.AGING_FULL_DAYS * 86400.0)))


def _top_at(mask, x, default):
    """Самая верхняя непрозрачная точка питомца в полосе вокруг x."""
    x = int(x)
    box = mask.crop((max(0, x - 4), 0, min(mask.size[0], x + 5), mask.size[1])).getbbox()
    return box[1] if box else default


def apply(tile, stage, age, seed=0, extras=True):
    """Возвращает тайл с признаками возраста.

    tile    RGBA-квадрат питомца (как делает render.make_tile)
    stage   стадия питомца
    age     возраст в секундах: от него зависит сила старения
    seed    число для повторяемого узора пятен (id питомца)
    extras  True для картинок из файлов: рисуем очки и трость. False для встроенных персонажей.
    """
    from PIL import Image, ImageChops, ImageEnhance

    if stage not in ("adult", "elder"):
        return tile                                  # у яйца, малыша и подростка возраста на лице нет
    t = age_t(age)
    elder = stage == "elder"
    alpha = tile.getchannel("A")
    solid = alpha.point(lambda v: 255 if v > 40 else 0)
    box = solid.getbbox()
    if not box:
        return tile
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    cx = (x0 + x1) / 2.0
    size = tile.size[0]
    rng = random.Random(seed * 7919 + 13)

    # ── выцветание красок ──
    rgb = ImageEnhance.Color(tile.convert("RGB")).enhance(1.0 - 0.5 * t)
    rgb = Image.blend(rgb, Image.new("RGB", rgb.size, (212, 198, 168)), 0.12 * t)
    out = rgb.convert("RGBA")
    out.putalpha(alpha)

    # ── то, что лежит на самом питомце: пятна и морщины (обрезается по его силуэту) ──
    if elder:
        deco = Canvas(size, size, 2)
        for _ in range(3 + int(9 * t)):
            sx = rng.uniform(x0 + 0.15 * w, x1 - 0.15 * w)
            sy = rng.uniform(y0 + 0.15 * h, y1 - 0.2 * h)
            r = rng.uniform(2.5, 5.5)
            deco.pen((150, 108, 76, 130)).ell(sx, sy, r, r * rng.uniform(0.7, 1.0))
        if extras:
            for i in range(2 + int(3 * t)):
                hw = 0.17 * w * (1 - 0.1 * i)
                yy = y0 + (0.20 + 0.045 * i) * h
                deco.pen(OUT + (120,)).line(arc_pts(cx, yy + hw * 0.2, hw, hw * 0.22, 205, 335, 14), 2.4)
        layer = deco.result(size, size)
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), alpha))
        out.alpha_composite(layer)

    # ── то, что надето и приклеено поверх: седина, очки, трость ──
    acc = Canvas(size, size, 2)
    wisps = 0 if t < 0.08 else 2 + int(4 * t)
    for _ in range(wisps):
        bx = cx + rng.uniform(-0.14, 0.14) * w
        by = _top_at(solid, bx, y0) + 0.03 * h
        length = rng.uniform(0.13, 0.22) * h
        dx = rng.uniform(-0.10, 0.10) * w
        pts = [(bx, by), (bx + dx * 0.25, by - length * 0.55), (bx + dx * 0.8, by - length), (bx + dx, by - length * 0.85)]
        acc.part(lambda p, pts=pts: p.curve(pts, 4.6), HAIR, ow=1.1, shade=0, hl=0)

    if elder and extras:
        ey = y0 + 0.36 * h
        gap = 0.30 * w
        r = max(14.0, 0.095 * w)
        for s in (-1, 1):
            ex = cx + s * gap / 2
            acc.pen((255, 255, 255, 70)).ell(ex, ey, r, r * 1.05)
            acc.pen(OUT).line(arc_pts(ex, ey, r, r * 1.05, 0, 360, 40), 3.2)
            acc.pen((255, 255, 255, 220)).line(arc_pts(ex, ey, r * 0.78, r * 0.83, 215, 252, 6), 2.0)
            acc.part(lambda p, ex=ex, s=s: p.curve([(ex - s * r * 0.5, ey - r * 1.35), (ex + s * r * 0.2, ey - r * 1.75),
                                                     (ex + s * r * 1.3, ey - r * 1.3)], r * 0.5),
                     HAIR, ow=1.0, shade=0.4, hl=0)
            acc.pen(OUT).line([(ex + s * r, ey), (ex + s * (r + 0.05 * w), ey - 0.02 * h)], 2.6)
        acc.pen(OUT).line([(cx - gap / 2 + r, ey), (cx + gap / 2 - r, ey)], 3.0)

        px = min(size - 30.0, x1 + 0.01 * w)
        top, bottom = y0 + 0.55 * h, y1 - 0.02 * h
        acc.part(lambda p: p.rrect(px - 5, top, px + 5, bottom, 5), WOOD, ow=1.3, shade=0.8, hl=0.5)
        acc.part(lambda p: p.curve([(px, top + 4), (px, top - 6), (px - 10, top - 16), (px - 24, top - 10), (px - 26, top + 2)], 9),
                 WOOD, ow=1.3, shade=0.8, hl=0.5)
    out.alpha_composite(acc.result(size, size))
    return out
