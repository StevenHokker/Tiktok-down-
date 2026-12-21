"""InkPress: слой 2. Растровая доводка гравюры в NumPy + Pillow: типографское зерно, неровная пропечатка,
сухая кисть, растекание краски по краю штриха и микро-царапины. Работает ТОЛЬКО по арт-слою, текст кладётся после."""
import numpy as np


def _noise(h, w, cell, rng, octaves=3):
    """Фрактальный шум 0..1: сетки случайных чисел, растянутые билинейно и сложенные."""
    from PIL import Image
    acc = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        c = max(2, int(cell / (2 ** o)))
        g = rng.random((h // c + 2, w // c + 2)).astype(np.float32)
        im = Image.fromarray((g * 255).astype(np.uint8)).resize(((w // c + 2) * c, (h // c + 2) * c), Image.BILINEAR)
        acc += np.asarray(im, np.float32)[:h, :w] / 255.0 * amp
        tot += amp
        amp *= 0.5
    return acc / tot


def _cmax(a):
    """Максимум по трём каналам: то же, что максимум по последней оси, но в разы быстрее (numpy плохо редуцирует короткую ось)."""
    return np.maximum(np.maximum(a[..., 0], a[..., 1]), a[..., 2])


def press(im, seed=1, strength=1.0):
    """PIL RGB арт-слоя → PIL RGB с печатной фактурой."""
    from PIL import Image, ImageDraw, ImageFilter
    a = np.asarray(im.convert("RGB"), np.float32)
    h, w = a.shape[:2]
    rng = np.random.default_rng(int(seed) % (2 ** 32))
    # 1. растекание: края штрихов чуть гуляют (смещение низкой и высокой частоты), потом лёгкое сглаживание
    dx = (_noise(h, w, 22, rng, 2) - 0.5) * 2.4 * strength + (rng.random((h, w)).astype(np.float32) - 0.5) * 0.9
    dy = (_noise(h, w, 22, rng, 2) - 0.5) * 2.4 * strength + (rng.random((h, w)).astype(np.float32) - 0.5) * 0.9
    yy, xx = np.mgrid[0:h, 0:w]
    sx = np.clip(xx + np.rint(dx).astype(np.int32), 0, w - 1)
    sy = np.clip(yy + np.rint(dy).astype(np.int32), 0, h - 1)
    a = a[sy, sx]
    a = np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.55)), np.float32)
    ink = np.clip((_cmax(a) - 38.0) / 90.0, 0.0, 1.0)            # где краска, а где чёрный лист и дальний фон
    # 2. неровная пропечатка: давление печатного станка плывёт по листу, по вертикали волокнами
    p = _noise(h, w, 90, rng, 3) * 0.7 + _noise(h, w, 7, rng, 1) * 0.3
    fibre = _noise(h, w // 8 + 2, 40, rng, 1)
    fibre = np.asarray(Image.fromarray((fibre * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR), np.float32) / 255.0
    press_k = 0.62 + 0.38 * np.clip((p - 0.28) / 0.4, 0, 1)
    press_k *= 0.9 + 0.1 * fibre
    press_k = 1.0 - (1.0 - press_k) * strength
    a *= (1.0 - ink * (1.0 - press_k))[..., None]
    # 3. сухая кисть: на мелких светлых штрихах краска местами не берётся
    prot = np.clip((_cmax(a) - 170.0) / 50.0, 0.0, 1.0)
    dry = _noise(h, w, 5, rng, 2)
    dry_mask = (dry < 0.34 * (1.15 - p)) & (ink > 0.2)
    a[dry_mask] *= (0.35 + 0.55 * prot[dry_mask])[:, None]
    # 4. зерно краски: проколы и мелкая пыль
    salt = rng.random((h, w)) < (0.010 + 0.016 * (1 - p)) * strength
    salt &= ink > 0.15
    a[salt] *= (0.12 + 0.6 * prot[salt])[:, None]
    blot = (_noise(h, w, 9, rng, 1) > 0.88) & (ink > 0.5)
    a[blot] *= (0.45 + 0.5 * prot[blot])[:, None]
    a *= (1.0 + (rng.random((h, w)).astype(np.float32) - 0.5) * 0.16 * strength)[..., None] * ink[..., None] + (1 - ink)[..., None]
    # 5. микро-царапины: тёмные по краске, едва заметные багровые по чёрному
    scr = Image.new("L", (w, h), 0)
    dr = ImageDraw.Draw(scr)
    for _ in range(int(h / 40 * strength)):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        ang = rng.normal(0.9, 0.45)
        L = rng.uniform(25, 170)
        x1, y1 = x + np.cos(ang) * L, y + np.sin(ang) * L
        dr.line((x, y, (x + x1) / 2 + rng.normal(0, 2), (y + y1) / 2 + rng.normal(0, 2), x1, y1), fill=int(rng.uniform(120, 255)), width=1)
    sm = np.asarray(scr, np.float32) / 255.0
    a *= (1.0 - 0.75 * sm * ink)[..., None]
    a[..., 0] += 26 * sm * (1 - ink)
    a[..., 1] += 4 * sm * (1 - ink)
    a[..., 2] += 4 * sm * (1 - ink)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")
