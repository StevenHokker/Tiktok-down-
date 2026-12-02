from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("администрирование/project_core/testing.py")
lines = path.read_text(encoding="utf-8").splitlines(keepends=True)

start = next(i for i, line in enumerate(lines) if line.startswith("def _test_pidor():"))
end = next(i for i, line in enumerate(lines) if line.startswith("def _test_treat():"))

part = lines[start:end]

if any('old_file = pidor.__file__' in line for line in part):
    raise SystemExit("Проверка пути уже добавлена. Ничего не меняю.")

# Находим участок тестирования обработчика.
sleep_index = next(
    i for i, line in enumerate(part)
    if line.strip() == "old_sleep = pidor.asyncio.sleep"
)

db_index = next(
    i for i, line in enumerate(part)
    if i > sleep_index and line.strip() == 'randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"'
)

finally_index = next(
    i for i, line in enumerate(part)
    if i > db_index and line.strip() == "pidor.asyncio.sleep = old_sleep"
)

indent = " " * 8

part.insert(sleep_index, indent + "old_file = pidor.__file__\n")
db_index += 1
finally_index += 1

part.insert(
    db_index,
    " " * 12 + 'pidor.__file__ = str(Path(directory) / "pidor.py")\n'
)
finally_index += 1

part.insert(finally_index, indent + "pidor.__file__ = old_file\n")

updated = lines[:start] + part + lines[end:]

backup = path.with_name(
    f"testing.py.before_pidor_path_fix_{datetime.now():%Y%m%d_%H%M%S}"
)
shutil.copy2(path, backup)

path.write_text("".join(updated), encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("Изоляция cooldown-базы Pidor исправлена.")
print("Резервная копия:", backup)
print("Синтаксис: OK")
