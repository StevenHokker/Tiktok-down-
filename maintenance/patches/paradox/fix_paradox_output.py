from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("развлекательные_команды/paradox.py")
text = path.read_text(encoding="utf-8")
lines = text.splitlines(keepends=True)

headings = [
    i for i, line in enumerate(lines)
    if "ПЕРВОЕ ИСПЫТАНИЕ" in line
]

if len(headings) != 2:
    raise RuntimeError(
        f"Ожидалось два блока задания, найдено: {len(headings)}. Файл не изменён."
    )

second = headings[1]

block_start = next(
    (
        i for i in range(second, -1, -1)
        if 'programmer = get_player(game, "Программист")' in lines[i]
    ),
    None
)

block_end = next(
    (
        i for i in range(second, len(lines))
        if "start_stage_timer(game, 30)" in lines[i]
    ),
    None
)

if block_start is None or block_end is None or block_start >= second:
    raise RuntimeError("Не удалось определить границы второго блока. Файл не изменён.")

backup = path.with_name(
    path.name + ".backup_output_" +
    datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

del lines[block_start:block_end + 1]
text = "".join(lines)

# Исправляем двойное экранирование переносов строк.
escaped_count = text.count(r'\\n')
text = text.replace(r'\\n', r'\n')

path.write_text(text, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("[OK] Удалён второй блок математического задания")
print("[OK] Удалён повторный запуск таймера")
print(f"[OK] Исправлено переносов строк: {escaped_count}")
print("[OK] Синтаксис проверен")
print("ПАТЧ УСПЕШНО ПРИМЕНЁН")
