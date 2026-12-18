"""Картинки питомцев: варианты внешности и подбор файла под стадию, состояние и действие.

Структура: assets/<вариант>/<файлы>. Имя файла состоит из слов через «_»:
  стадия:    egg baby teen adult elder
  состояние: healthy sad weak sick dying dead
  действие:  feed pet play
Примеры: base.png (на всё), adult.png, baby_sick.png, dead.png, feed.png, elder_play.png.
Нет точного файла: берётся ближайший. Нет файлов вообще: рисуется встроенная заглушка.
"""
import json

from . import settings

STAGES = settings.STAGES
STATES = [state for _, state in settings.STATE_BANDS]
ACTIONS = ["feed", "pet", "play"]
EXTS = (".png", ".jpg", ".jpeg", ".webp")
GENERIC = {"base", "default", "any"}

# Встроенные внешности-заглушки (рисуются кодом, файлов не нужно).
BUILTIN_LOOKS = {
    "blob_mint": (118, 212, 168),
    "blob_peach": (255, 168, 138),
    "blob_lilac": (188, 158, 234),
    "blob_sky": (120, 188, 240),
    "blob_lemon": (240, 214, 100),
}


class Found:
    """Результат подбора: файл (или None = рисовать заглушку) и что нужно дорисовать."""

    def __init__(self, path=None, scale_stage=False, tint_state=False, procedural=False):
        self.path = path
        self.scale_stage = scale_stage      # у файла нет стадии: размер зависит от взросления
        self.tint_state = tint_state        # у файла нет состояния: цвет зависит от здоровья
        self.procedural = procedural


def _parse(path):
    stage = state = action = None
    for token in path.stem.lower().split("_"):
        if token in STAGES:
            stage = token
        elif token in STATES:
            state = token
        elif token in ACTIONS:
            action = token
        elif token in GENERIC:
            continue
        else:
            return None            # незнакомое слово: файл не наш, пропускаем
    return stage, state, action


def _files(variant):
    folder = settings.ASSETS_DIR / variant
    out = []
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() in EXTS and path.is_file():
                parsed = _parse(path)
                if parsed is not None:
                    out.append((path,) + parsed)
    return out


def _meta(variant):
    try:
        data = json.loads((settings.ASSETS_DIR / variant / "variant.json").read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def list_variants():
    """Варианты с файлами: {имя: мета}. Пустые папки и README не считаются."""
    found = {}
    if settings.ASSETS_DIR.is_dir():
        for folder in sorted(settings.ASSETS_DIR.iterdir()):
            if folder.is_dir() and _files(folder.name):
                found[folder.name] = _meta(folder.name)
    return found


def random_pool():
    """Из чего выбирается внешность для имён без закреплённой картинки."""
    pool = [name for name, meta in list_variants().items() if not meta.get("exclusive")]
    return pool + list(BUILTIN_LOOKS)


def is_known(look):
    return look in BUILTIN_LOOKS or look in list_variants()


def find_image(look, stage, state, action=None):
    if look in BUILTIN_LOOKS:
        return Found(procedural=True)
    files = _files(look)
    if not files:
        return Found(procedural=True)
    has_egg_file = any(f[1] == "egg" for f in files)
    if stage == "egg" and not has_egg_file:
        return Found(procedural=True)       # пока яйцо не нарисовано, показываем заглушку-яйцо

    s_idx = STAGES.index(stage)
    t_idx = STATES.index(state)

    def pick(want_action):
        best = None
        for path, f_stage, f_state, f_action in files:
            if f_action != want_action:
                continue
            cost_stage = 3 if f_stage is None else abs(STAGES.index(f_stage) - s_idx) * 4
            cost_state = 3 if f_state is None else abs(STATES.index(f_state) - t_idx) * 4
            key = (cost_stage + cost_state, path.name)
            if best is None or key < best[0]:
                best = (key, path, f_stage, f_state)
        return best

    best = pick(action) if action else None
    if best is None:
        best = pick(None)
    if best is None:
        return Found(procedural=True)
    _, path, f_stage, f_state = best
    return Found(path=path, scale_stage=f_stage is None, tint_state=f_state is None)
