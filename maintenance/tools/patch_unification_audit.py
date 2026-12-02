from pathlib import Path
import ast
from collections import defaultdict

ROOT = Path(__file__).resolve().parent.parent.parent
PATCH_DIR = ROOT / "maintenance/patches"
REPORT = ROOT / "maintenance/patch_unification_audit.txt"

groups = defaultdict(list)

print("=" * 60)
print("АНАЛИЗ СОВМЕСТИМОСТИ 17 ПАТЧЕЙ")
print("=" * 60)

for patch in sorted(PATCH_DIR.rglob("*.py")):
    try:
        source = patch.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except Exception as e:
        print(f"[ERROR] {patch.name}: {e}")
        continue

    target = None
    replacements = 0
    writes = 0
    guards = 0
    backups = 0

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for value in node.targets:
                if isinstance(value, ast.Name) and value.id == "path":
                    if isinstance(node.value, ast.Call):
                        for arg in node.value.args:
                            if isinstance(arg, ast.Constant):
                                if isinstance(arg.value, str):
                                    target = arg.value

        if isinstance(node, ast.Call):
            func = node.func

            if isinstance(func, ast.Attribute):
                if func.attr == "replace":
                    replacements += 1
                elif func.attr == "write_text":
                    writes += 1
                elif func.attr == "copy2":
                    backups += 1

        if isinstance(node, ast.Compare):
            guards += 1

    if target:
        groups[target].append(patch.name)

    print(f"\n[{patch.name}]")
    print("  Цель:", target or "не определена")
    print("  Замены:", replacements)
    print("  Записи:", writes)
    print("  Проверки условий:", guards)
    print("  Резервирование:", backups)
    print("  Синтаксис: OK")

with REPORT.open("w", encoding="utf-8") as f:
    f.write("ОТЧЁТ СОВМЕСТИМОСТИ ПАТЧЕЙ\n\n")

    for target, patches in sorted(groups.items()):
        f.write(f"\nЦЕЛЕВОЙ МОДУЛЬ: {target}\n")
        for patch in patches:
            f.write(f"  - {patch}\n")

    f.write("\n\nИСХОДНИКИ НЕ ИЗМЕНЯЛИСЬ.\n")

print("\n" + "=" * 60)
print("ГРУППИРОВКА ПО ЦЕЛЕВЫМ МОДУЛЯМ")

for target, patches in sorted(groups.items()):
    print(f"\n{target}: {len(patches)} патчей")
    for patch in patches:
        print("  -", patch)

print("\nОтчёт:", REPORT)
print("Исходники не изменены.")
