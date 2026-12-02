from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("администрирование/project_core/testing.py")
lines = path.read_text(encoding="utf-8").splitlines(keepends=True)

backup = path.with_name(
    f"testing.py.before_db_init_{datetime.now():%Y%m%d_%H%M%S}"
)

result = []
current_test = None
inserted = 0

for line in lines:
    stripped = line.strip()

    if stripped.startswith("def _test_pidor("):
        current_test = "pidor"
    elif stripped.startswith("def _test_treat("):
        current_test = "treat"
    elif stripped.startswith("async def run_testing("):
        current_test = None

    result.append(line)

    if (
        current_test in ("pidor", "treat")
        and "randomizer.DB_FILE = Path(directory) / \"randomizer.sqlite3\"" in line
    ):
        indent = line[:len(line) - len(line.lstrip())]
        result.append(indent + "randomizer._init()\n")
        inserted += 1

if inserted != 3:
    raise SystemExit(
        f"Ожидалось 3 места для инициализации, найдено {inserted}. "
        "Файл не изменён."
    )

shutil.copy2(path, backup)
path.write_text("".join(result), encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("Добавлена инициализация SQLite:", inserted)
print("Резервная копия:", backup)
print("Синтаксис: OK")
