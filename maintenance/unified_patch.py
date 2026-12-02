from pathlib import Path
import ast
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent

TARGETS = {
    "Paradox": (
        "развлекательные_команды/paradox.py",
        [
            "ready_players",
            "CIPHER_WORDS",
            "cipher_word",
            'game["stage"] = "archivist"',
        ],
    ),
    "Security": (
        "администрирование/project_core/security.py",
        [
            "def _runtime_command_map(client):",
            "Dynamic command map",
            "runtime_commands",
        ],
    ),
    "Testing": (
        "администрирование/project_core/testing.py",
        [
            "def _run_async_isolated(coro):",
            "def _test_pidor():",
            "def _test_treat():",
            "def _test_core():",
            "def _test_models():",
            "def _test_bootstrap():",
        ],
    ),
}

def check_module(name, relative, markers):
    path = ROOT / relative

    if not path.is_file():
        print(f"[ОШИБКА] {name}: файл не найден")
        return False

    source = path.read_text(encoding="utf-8")

    try:
        compile(source, str(path), "exec")
    except SyntaxError as error:
        print(f"[ОШИБКА] {name}: синтаксис: {error}")
        return False

    missing = [m for m in markers if m not in source]

    if missing:
        print(f"[ПРОВЕРИТЬ] {name}: отсутствуют маркеры:")
        for marker in missing:
            print("  -", marker)
        return False

    print(f"[OK] {name}: все контрольные признаки присутствуют")
    return True


def check_patches():
    directory = ROOT / "maintenance/patches"
    patches = sorted(directory.rglob("*.py"))

    print(f"\nНайдено файлов патчей: {len(patches)}")

    valid = True

    for path in patches:
        try:
            ast.parse(path.read_text(encoding="utf-8"))
            print(f"[OK] {path.relative_to(ROOT)}")
        except Exception as error:
            print(f"[ОШИБКА] {path.name}: {error}")
            valid = False

    return valid


def main():
    print("=" * 50)
    print("ЕДИНАЯ СИСТЕМА ПРОВЕРКИ ПАТЧЕЙ")
    print("=" * 50)

    results = []

    for name, (relative, markers) in TARGETS.items():
        results.append(
            check_module(name, relative, markers)
        )

    patches_ok = check_patches()

    success = all(results) and patches_ok

    report = ROOT / "maintenance/unified_patch_report.txt"

    report.write_text(
        "ЕДИНЫЙ АУДИТ ПАТЧЕЙ\n"
        f"Дата: {datetime.now().isoformat()}\n"
        f"Модули: {sum(results)}/{len(results)}\n"
        f"Синтаксис патчей: {'OK' if patches_ok else 'ERROR'}\n"
        f"Итог: {'OK' if success else 'REVIEW REQUIRED'}\n"
        "\nИсходники автоматически не изменялись.\n"
        "Старые патчи автоматически не запускались.\n",
        encoding="utf-8",
    )

    print("\n" + "=" * 50)
    print("ИТОГ:", "ПРОВЕРКА ПРОЙДЕНА" if success else "ТРЕБУЕТСЯ ПРОВЕРКА")
    print("Отчёт:", report)
    print("Исходники не изменены.")
    print("=" * 50)


if __name__ == "__main__":
    main()
