"""Математический фон на NumPy: градиентное небо, лучи-sunburst, динамический halftone, шум, зерно бумаги.

Всё считается векторно (np.meshgrid), без циклов по пикселям: на телефоне это десятки миллисекунд.
Функции возвращают массивы uint8; в PIL их превращает слой сборки.
"""
import numpy as np


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def generate_noise_numpy(width, height, cells=6, octaves=3, seed=1):
    """Процедурный шум (fBm из значений на сетке с гладкой интерполяцией). Возвращает float32 (H, W) в 0..1."""
    rng = np.random.default_rng(seed)
    ys, xs = np.arange(height, dtype=np.float32), np.arange(width, dtype=np.float32)
    total = np.zeros((height, width), np.float32)
    amp, norm = 1.0, 0.0
    for o in range(octaves):
        gx, gy = cells * 2 ** o, max(2, int(cells * 2 ** o * height / width))
        grid = rng.random((gy + 2, gx + 2), dtype=np.float32)
        fy, fx = ys / height * gy, xs / width * gx
        y0, x0 = fy.astype(np.int32), fx.astype(np.int32)
        ty, tx = _smoothstep(0, 1, fy - y0)[:, None], _smoothstep(0, 1, fx - x0)[None, :]
        a = grid[y0[:, None], x0[None, :]]
        b = grid[y0[:, None], x0[None, :] + 1]
        c = grid[y0[:, None] + 1, x0[None, :]]
        d = grid[y0[:, None] + 1, x0[None, :] + 1]
        total += amp * ((a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty)
        norm += amp
        amp *= 0.5
    return total / norm


def _halftone_mask(xx, yy, step, radius, angle_deg=45.0):
    """Маска полутоновых точек на повёрнутой сетке; radius — массив радиусов (пиксели) для каждого пикселя.
    Края точек сглажены на ~1 px, поэтому растр не «лесенкой»."""
    a = np.deg2rad(angle_deg)
    u = (xx * np.cos(a) + yy * np.sin(a)) / step
    v = (-xx * np.sin(a) + yy * np.cos(a)) / step
    dist = np.hypot(u - np.round(u), v - np.round(v)) * step
    return np.clip(radius - dist + 0.5, 0.0, 1.0)


def generate_sky_numpy(width, height, top=(48, 168, 255), bot=(150, 226, 255), center=(376, 542),
                       ray_strength=0.14, ray_count=18, dot_step=26.0, dot_rmax=9.5, dot_alpha=0.2,
                       ink=(14, 10, 26), seed=3):
    """Небо: волнистые комикс-полосы поверх плавного градиента, лучи, halftone, шум. Возвращает uint8 (H, W, 3).

    * градиент + 9 волнистых «ступеней» — плоский комиксный цвет, но с атмосферной глубиной;
    * лучи из точки center: чередующиеся клинья, затухают с расстоянием;
    * halftone: точки крупнее у центра и мельче к краям (радиус падает с расстоянием до center);
    * тёмные точки у верхнего края — «печатная» виньетка (растут к верху);
    * fBm-шум слегка мнёт яркость, чтобы небо не было стерильным.
    """
    yy, xx = np.meshgrid(np.arange(height, dtype=np.float32), np.arange(width, dtype=np.float32), indexing="ij")
    top, bot = np.array(top, np.float32), np.array(bot, np.float32)
    ink = np.array(ink, np.float32)

    t = np.clip(yy / (height * 0.65), 0.0, 1.0)
    steps = 9
    wavy = np.clip(t + 0.016 * np.sin(xx / 95.0 + yy / 160.0 * 3.0), 0.0, 1.0)
    banded = np.floor(wavy * (steps - 1) + 0.5) / (steps - 1)
    mix = (0.6 * banded + 0.4 * t)[..., None]
    img = top + (bot - top) * mix

    noise = generate_noise_numpy(width, height, cells=4, octaves=3, seed=seed)
    img *= (0.955 + 0.09 * noise)[..., None]

    cx, cy = center
    dx, dy = xx - cx, yy - cy
    dist = np.hypot(dx, dy)
    ang = np.arctan2(dy, dx) + 0.05 * np.sin(np.arctan2(dy, dx) * 7.0)
    wedge = (np.floor(ang / (2 * np.pi) * ray_count * 2) % 2).astype(np.float32)
    fade = 1.0 / (1.0 + dist / 1100.0)
    img += (255.0 - img) * (wedge * fade * ray_strength)[..., None]

    dmax = float(np.hypot(max(cx, width - cx), max(cy, height - cy)))
    radius = dot_rmax * np.clip(1.0 - dist / dmax, 0.0, 1.0) ** 1.15
    white_dots = _halftone_mask(xx, yy, dot_step, radius, 45.0) * dot_alpha
    img += (255.0 - img) * white_dots[..., None]

    top_t = np.clip(1.0 - yy / 320.0, 0.0, 1.0)
    ink_dots = _halftone_mask(xx, yy, dot_step * 0.92, dot_rmax * 0.95 * top_t ** 1.1, 15.0) * 0.26
    img += (ink - img) * ink_dots[..., None]
    return np.clip(img, 0, 255).astype(np.uint8)


def generate_paper_grain_numpy(width, height, seed=7, strength=1.0):
    """Зерно бумаги для наложения через multiply: uint8 (H, W), светлые значения около 240 с крапинками.

    Складывается из мелкого гауссова зерна, горизонтальных «волокон» и редких тёмных вкраплений.
    """
    rng = np.random.default_rng(seed)
    fine = rng.normal(0.0, 1.0, (height, width)).astype(np.float32)
    fibers = rng.normal(0.0, 1.0, (height, width)).astype(np.float32)
    k = 9
    csum = np.cumsum(np.pad(fibers, ((0, 0), (k, 0))), axis=1)            # скользящее среднее по строке
    fibers = (csum[:, k:] - csum[:, :-k]) / k * 3.0
    speck = (rng.random((height, width)) > 0.9985).astype(np.float32) * rng.random((height, width), dtype=np.float32)
    grain = 243.0 + strength * (4.2 * fine + 3.2 * fibers - 26.0 * speck)
    return np.clip(grain, 196, 255).astype(np.uint8)
