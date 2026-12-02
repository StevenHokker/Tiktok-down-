from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("администрирование/project_core/testing.py")
lines = path.read_text(encoding="utf-8").splitlines(keepends=True)

start = next(
    i for i, line in enumerate(lines)
    if 'with tempfile.TemporaryDirectory(prefix="core_pidor_handler_")' in line
)
end = next(
    i for i, line in enumerate(lines[start:], start)
    if line.startswith("def _test_treat():")
)

part = lines[start:end]

if any("old_handler_file" in line for line in part):
    raise SystemExit("Исправление уже присутствует.")

def find_line(fragment):
    for i, line in enumerate(part):
        if fragment in line:
            return i
    raise SystemExit(f"Не найдена строка: {fragment}")

db_index = find_line('randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"')
sleep_restore = find_line("pidor.asyncio.sleep = old_sleep")

indent = " " * 12

part.insert(db_index, indent + 'pidor.__file__ = str(Path(directory) / "pidor.py")\n')

# Сохраняем исходный путь перед созданием временной папки.
part.insert(0, "    old_handler_file = pidor.__file__\n")

# Восстанавливаем путь в finally.
sleep_restore += 1
part.insert(sleep_restore, "            pidor.__file__ = old_handler_file\n")

backup = path.with_name(
    f"testing.py.before_handler_db_fix_{datetime.now():%Y%m%d_%H%M%S}"
)
shutil.copy2(path, backup)

lines[start:end] = part
path.write_text("".join(lines), encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("Путь cooldown-базы обработчика изолирован.")
print("Резервная копия:", backup)
print("Синтаксис: OK")
