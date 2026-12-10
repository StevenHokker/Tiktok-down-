import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXCLUDED = {
    ".git", "__pycache__", ".venv", "venv",
    "node_modules", "backup", "backups",
    "security_backup", "optimization_backup",
    "treat_backup", "downloads"
}

def is_excluded(path):
    parts = path.relative_to(ROOT).parts
    return any(
        part in EXCLUDED
        or part.startswith("backup_")
        or part.startswith(".human_")
        for part in parts
    )


errors = []

print("\n🐍 ПРОВЕРКА PYTHON")

for path in ROOT.rglob("*.py"):
    if is_excluded(path):
        continue

    try:
        ast.parse(
            path.read_text(encoding="utf-8"),
            filename=str(path)
        )
        print(f"✅ {path.relative_to(ROOT)}")
    except Exception as e:
        errors.append(f"{path}: {e}")
        print(f"❌ {path}: {e}")

print("\n📄 ПРОВЕРКА JSON")

for path in ROOT.rglob("*.json"):
    if is_excluded(path):
        continue

    try:
        json.loads(path.read_text(encoding="utf-8"))
        print(f"✅ {path.relative_to(ROOT)}")
    except Exception as e:
        errors.append(f"{path}: {e}")
        print(f"❌ {path}: {e}")

print("\n🧪 UNIT-ТЕСТЫ")

tests = ROOT / "tests"

if tests.exists():
    import unittest

    suite = unittest.defaultTestLoader.discover(
        str(tests),
        pattern="test_*.py",
        top_level_dir=str(ROOT)
    )

    result = unittest.TextTestRunner(
        verbosity=2
    ).run(suite)

    if not result.wasSuccessful():
        errors.append("Unit-тесты завершились с ошибками.")
else:
    print("⚠️ Папка tests отсутствует.")
    print("Функциональные тесты пока не настроены.")

print("\n" + "=" * 35)

if errors:
    print("🔴 ПРОВЕРКА НЕ ПРОЙДЕНА")
    raise SystemExit(1)

print("🟢 СТАТИЧЕСКИЕ ПРОВЕРКИ ПРОЙДЕНЫ")
