"""Математический фон на NumPy: градиентное небо, лучи-sunburst, динамический halftone, шум, зерно бумаги.

Всё считается векторно (np.meshgrid), без циклов по пикселям: на телефоне это десятки миллисекунд.
Функции возвращают массивы uint8; в PIL их превращает слой сборки.
"""
import numpy as np


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def generate_noise_numpy(width, height, cells=6, octaves=3, seed=1, scale=4):
    """Процедурный шум (fBm из значений на сетке с гладкой интерполяцией). float32 (H, W) в 0..1.

    Низкочастотный шум считается в 1/scale разрешении и растягивается bicubic-ом: на глаз то же самое,
    а работы в десятки раз меньше."""
    from PIL import Image
    rng = np.random.default_rng(seed)
    lw, lh = max(2, width // scale), max(2, height // scale)
    ys, xs = np.arange(lh, dtype=np.float32), np.arange(lw, dtype=np.float32)
    total = np.zeros((lh, lw), np.float32)
    amp, norm = 1.0, 0.0
    for o in range(octaves):
        gx, gy = cells * 2 ** o, max(2, int(cells * 2 ** o * height / width))
        grid = rng.random((gy + 2, gx + 2), dtype=np.float32)
        fy, fx = ys / lh * gy, xs / lw * gx
        y0, x0 = fy.astype(np.int32), fx.astype(np.int32)
        ty, tx = _smoothstep(0, 1, fy - y0)[:, None], _smoothstep(0, 1, fx - x0)[None, :]
        a_ = grid[y0[:, None], x0[None, :]]
        b_ = grid[y0[:, None], x0[None, :] + 1]
        c_ = grid[y0[:, None] + 1, x0[None, :]]
        d_ = grid[y0[:, None] + 1, x0[None, :] + 1]
        total += amp * ((a_ * (1 - tx) + b_ * tx) * (1 - ty) + (c_ * (1 - tx) + d_ * tx) * ty)
        norm += amp
        amp *= 0.5
    small = Image.fromarray(total / norm, "F")
    return np.asarray(small.resize((width, height), Image.BICUBIC), dtype=np.float32).clip(0.0, 1.0)


def _halftone_mask(xx, yy, step, radius, angle_deg=45.0):
    """Маска полутоновых точек на повёрнутой сетке; radius — массив радиусов (пиксели) для каждого пикселя.
    Края точек сглажены на ~1 px, поэтому растр не «лесенкой»."""
    a = np.deg2rad(angle_deg)
    u = (xx * np.cos(a) + yy * np.sin(a)) / step
    v = (-xx * np.sin(a) + yy * np.cos(a)) / step
    dist = np.hypot(u - np.round(u), v - np.round(v)) * step
    return np.clip(radius - dist + 0.5, 0.0, 1.0)


_STATIC = {}


def _sky_static(width, height, center, ray_count, dot_step, dot_rmax, dot_alpha):
    """Всё, что не зависит от цвета неба и города, считается один раз и кэшируется (uint8, ~7 МБ):
    полосы градиента, клинья лучей, белый и тёмный halftone."""
    key = (width, height, tuple(center), ray_count, dot_step, dot_rmax, dot_alpha)
    hit = _STATIC.get(key)
    if hit is not None:
        return hit
    if len(_STATIC) > 2:
        _STATIC.clear()
    yy, xx = np.meshgrid(np.arange(height, dtype=np.float32), np.arange(width, dtype=np.float32), indexing="ij")
    t = np.clip(yy / (height * 0.65), 0.0, 1.0)
    wavy = np.clip(t + 0.016 * np.sin(xx / 95.0 + yy / 160.0 * 3.0), 0.0, 1.0)
    steps = 9
    banded = np.floor(wavy * (steps - 1) + 0.5) / (steps - 1)
    mix = (0.6 * banded + 0.4 * t)

    cx, cy = center
    dx, dy = xx - cx, yy - cy
    dist = np.hypot(dx, dy)
    ang0 = np.arctan2(dy, dx)
    ang = ang0 + 0.05 * np.sin(ang0 * 7.0)
    wedge = (np.floor(ang / (2 * np.pi) * ray_count * 2) % 2).astype(np.float32)
    rays = wedge / (1.0 + dist / 1100.0)

    dmax = float(np.hypot(max(cx, width - cx), max(cy, height - cy)))
    radius = dot_rmax * np.clip(1.0 - dist / dmax, 0.0, 1.0) ** 1.15
    white = _halftone_mask(xx, yy, dot_step, radius, 45.0) * dot_alpha
    top_t = np.clip(1.0 - yy / 320.0, 0.0, 1.0)
    ink = _halftone_mask(xx, yy, dot_step * 0.92, dot_rmax * 0.95 * top_t ** 1.1, 15.0) * 0.26
    hit = {"mix": (mix * 255 + 0.5).astype(np.uint8), "rays": (rays * 255 + 0.5).astype(np.uint8),
           "white": (white * 255 + 0.5).astype(np.uint8), "ink": (ink * 255 + 0.5).astype(np.uint8)}
    _STATIC[key] = hit
    return hit


def generate_sky_numpy(width, height, top=(48, 168, 255), bot=(150, 226, 255), center=(376, 542),
                       ray_strength=0.14, ray_count=18, dot_step=26.0, dot_rmax=9.5, dot_alpha=0.2,
                       ink=(14, 10, 26), seed=3):
    """Небо: волнистые комикс-полосы поверх плавного градиента, лучи, halftone, шум. Возвращает uint8 (H, W, 3).

    * градиент + 9 волнистых «ступеней» — плоский комиксный цвет, но с атмосферной глубиной;
    * лучи из точки center: чередующиеся клинья, затухают с расстоянием;
    * halftone: точки крупнее у центра и мельче к краям (радиус падает с расстоянием до center);
    * тёмные точки у верхнего края — «печатная» виньетка (растут к верху);
    * fBm-шум слегка мнёт яркость, чтобы небо не было стерильным.
    Тяжёлые статические маски кэшируются, поэтому повторный вызов с теми же размерами в разы быстрее.
    """
    st = _sky_static(width, height, center, ray_count, dot_step, dot_rmax, dot_alpha)
    mix = st["mix"].astype(np.float32) * (1.0 / 255.0)
    nf = 0.955 + 0.09 * generate_noise_numpy(width, height, cells=4, octaves=3, seed=seed)
    a_white = st["rays"].astype(np.float32) * (ray_strength / 255.0)                 # лучи
    w2 = st["white"].astype(np.float32) * (1.0 / 255.0)
    a_white = a_white + w2 - a_white * w2                                            # лучи + белые точки одним слоем
    a_ink = st["ink"].astype(np.float32) * (1.0 / 255.0)
    out = np.empty((height, width, 3), np.uint8)
    for c in range(3):                                                               # по каналам: меньше временных 3D-массивов
        ch = (float(top[c]) + (float(bot[c]) - float(top[c])) * mix) * nf
        ch += (255.0 - ch) * a_white
        ch += (float(ink[c]) - ch) * a_ink
        out[..., c] = np.clip(ch, 0, 255)
    return out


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
