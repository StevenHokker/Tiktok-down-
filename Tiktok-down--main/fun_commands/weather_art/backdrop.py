"""Реквизит неба: звёзды и искры (светятся), птицы, облака-массовка, осадки."""
import math

from .characters import draw_cloud, draw_drops, draw_flakes, spark_d
from .landscape import W_
from .svgkit import INK, WHITE, Frame, Pen, blob, lerp

CLOUD_BASE = {
    "clear": ((255, 255, 255), (200, 226, 250)), "partly": ((255, 255, 255), (196, 216, 244)),
    "cloudy": ((214, 222, 238), (160, 172, 200)), "fog": ((232, 237, 244), (176, 186, 204)),
    "rain": ((146, 162, 202), (102, 118, 164)), "snow": ((240, 246, 255), (184, 204, 236)),
    "thunder": ((116, 96, 156), (78, 62, 120)),
}
CLOUD_COUNT = {"clear": 3, "partly": 5, "cloudy": 8, "fog": 3, "rain": 8, "snow": 5, "thunder": 8}


def draw_glow_props(glow, rnd, cat, night, acc):
    """Звёзды и искры — источники света для bloom."""
    if night and cat in ("clear", "partly", "cloudy", "snow", "fog"):
        stars = {(255, 255, 240): [], (200, 220, 255): []}                      # звёзды одного цвета — одним <path>
        for _ in range(90 if cat in ("clear", "partly") else 40):
            x, y, r = rnd.randint(0, W_), rnd.randint(0, 880), rnd.choice((2, 2, 3, 4))
            stars[rnd.choice(list(stars))].append(blob(x, y, r, r, pts=6))
        for colr, ds in stars.items():
            if ds:
                glow.path("".join(ds), fill=colr)
        for _ in range(7):
            x, y, r = rnd.randint(40, W_ - 40), rnd.randint(300, 820), rnd.randint(14, 24)
            glow.path(spark_d(x, y, r), fill=rnd.choice(((255, 240, 150), WHITE, acc)), stroke=INK, sw=3)
    elif cat in ("clear", "partly"):
        for _ in range(7):
            x, y, r = rnd.randint(40, W_ - 40), rnd.randint(300, 820), rnd.randint(12, 22)
            glow.path(spark_d(x, y, r), fill=rnd.choice(((255, 240, 120), WHITE, acc)), stroke=INK, sw=3)


def draw_far_props(far, rnd, cat, night):
    """Дальний план неба: птицы, облака-массовка; осадки рисуются отдельным вызовом поверх."""
    if cat in ("clear", "partly") and not night:
        for _ in range(3):
            x, y = rnd.randint(660, 1000), rnd.randint(150, 440)
            far.path(Pen().m(x - 32, y).q(x - 18, y - 22, x, y).q(x + 18, y - 22, x + 32, y).d(), stroke=INK, sw=5)
    fill, shade = CLOUD_BASE[cat]
    if night:
        fill, shade = lerp(fill, (30, 30, 90), 0.5), lerp(shade, (20, 20, 70), 0.5)
    light = lerp(fill, WHITE, 0.5)
    for _ in range(CLOUD_COUNT[cat]):
        wd = rnd.randint(190, 400)
        draw_cloud(far, Frame(rnd.randint(-20, W_ + 20), rnd.randint(70, 470), wd / 0.72), 0, 0, 1.0,
                   fill, shade, light, rnd, o=5, jit=0.012)


def draw_precip(far, rnd, cat):
    """Капли и снежинки: на дальнем слое, под размытием глубины резкости, получается мягкий боке."""
    ident = Frame()
    if cat in ("rain", "thunder"):
        n_ = 30 if cat == "rain" else 12
        draw_drops(far, ident, [(rnd.randint(0, W_), rnd.randint(30, 940), rnd.randint(8, 14)) for _ in range(n_)], 3)
    elif cat == "snow":
        flakes, dots = [], []
        for _ in range(40):
            x, y, r = rnd.randint(0, W_), rnd.randint(30, 940), rnd.randint(7, 20)
            (flakes if r > 13 else dots).append((x, y, r))
        if flakes:
            draw_flakes(far, ident, flakes, 2.4)
        if dots:
            far.path("".join(blob(x, y, r * 0.6, r * 0.6, pts=6) for x, y, r in dots), fill=WHITE, stroke=INK, sw=3)
