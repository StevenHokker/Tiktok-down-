"""Фон карточки: многослойные печати, гексаграммы, созвездия, руны на полях и трещины цветом #2A0606.
Под блоками с цифрами лежат глухие чёрные подложки (frames.plaque), так что фон виден только между ними."""
import math

from fun_commands.engrave import sigils
from fun_commands.engrave.core import SEAL, Scene
from fun_commands.engrave.engine import EngravingEngine


def make(w, h, seed):
    """Тихий фон: пара больших печатей и несколько трещин. Руны, созвездия и пыль убраны: фон не спорит с цифрами."""
    sc = Scene(w, h)
    eng = EngravingEngine(sc, seed * 3 + 5)
    r = eng.rng
    y = r.uniform(200, 360)
    k = 0
    while y < h + 200:
        R = r.uniform(300, 400)
        x = (0.1 if k % 2 else 0.9) * w + r.j(40)
        sigils.seal(eng, x, y, R, SEAL, 1.0, kind=k)
        y += R * r.uniform(1.9, 2.4)
        k += 1
    for _ in range(max(2, int(h / 700))):
        side = r.random() < 0.5
        eng.crack(0 if side else w, r.uniform(0, h), (0 if side else math.pi) + r.j(0.5), r.uniform(120, 280), SEAL, 2.2, 0.35)
    return sc
