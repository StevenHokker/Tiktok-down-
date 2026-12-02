from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("развлекательные_команды/paradox.py")
text = path.read_text(encoding="utf-8")

replacements = {
    'start_stage_timer(game, 30)': 'start_stage_timer(game, 45)',
    'start_stage_timer(game, 7)': 'start_stage_timer(game, 10)',
    'start_stage_timer(game, 20)': 'start_stage_timer(game, 30)',

    'На испытание — 30 секунд.': 'На испытание — 45 секунд.',
    'На выполнение — 30 секунд.': 'На выполнение — 45 секунд.',
    'На решение пяти примеров — 30 секунд.': 'На решение пяти примеров — 45 секунд.',
    'На расшифровку — 20 секунд.': 'На расшифровку — 30 секунд.',
    'На ответ будет 20 секунд.': 'На ответ будет 30 секунд.',
    'На ответ — 20 секунд.': 'На ответ — 30 секунд.',
    'У тебя 20 секунд. Введи цвета по порядку:': 'У тебя 30 секунд. Введи цвета по порядку:',
    'У тебя ещё 7 секунд': 'У тебя ещё 10 секунд',
}

for old in replacements:
    count = text.count(old)
    if count == 0:
        raise RuntimeError(f"Не найден фрагмент: {old}")

backup = path.with_name(
    path.name + ".backup_timers_" +
    datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

for old, new in replacements.items():
    text = text.replace(old, new)
    print(f"[OK] {old} -> {new}")

path.write_text(text, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("\nУСПЕХ: таймеры и инструкции обновлены.")
