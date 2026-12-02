from pathlib import Path
import tempfile
import shutil
import subprocess
import sys
import difflib
import py_compile

ROOT = Path.cwd()

CANDIDATES = {
    "patch_security.py": "администрирование/project_core/security.py",
    "fix_randomizer_test_db.py": "администрирование/project_core/testing.py",
}

PATCH_DIRS = [
    ROOT / "maintenance/patches/security",
    ROOT / "maintenance/patches/tests",
]

REPORT_DIR = ROOT / "maintenance/reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

summary = []

print("=" * 60)
print("ПРЕДПРОСМОТР ИЗМЕНЕНИЙ ПАТЧЕЙ")
print("Рабочие исходники не изменяются.")
print("=" * 60)

with tempfile.TemporaryDirectory(prefix="patch_preview_") as temp:
    temp = Path(temp)

    for name, relative in CANDIDATES.items():
        patch = next(
            (d / name for d in PATCH_DIRS if (d / name).exists()),
            None
        )

        if patch is None:
            summary.append((name, "NOT FOUND", 0))
            continue

        original = ROOT / relative
        sandbox = temp / patch.stem
        sandbox.mkdir()

        target = sandbox / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, target)

        before = target.read_text(encoding="utf-8")

        result = subprocess.run(
            [sys.executable, str(patch)],
            cwd=sandbox,
            capture_output=True,
            text=True,
            timeout=60
        )

        after = target.read_text(encoding="utf-8")

        changed = before != after
        status = "CHANGED" if result.returncode == 0 and changed else (
            "NO CHANGE" if result.returncode == 0 else "REJECTED"
        )

        try:
            compile(after, str(target), "exec")
            syntax = "OK"
        except SyntaxError as error:
            syntax = f"ERROR: {error}"

        diff = list(difflib.unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile=f"original/{relative}",
            tofile=f"preview/{relative}",
        ))

        report = REPORT_DIR / f"{patch.stem}.diff.txt"
        report.write_text(
            "".join(diff) if diff else "Изменений нет.\n",
            encoding="utf-8"
        )

        summary.append((name, status, len(diff)))

        print(f"\n[{status}] {name}")
        print("Синтаксис:", syntax)
        print("Строк diff:", len(diff))
        print("Отчёт:", report)

        if result.stderr.strip():
            print("Сообщение:", result.stderr.strip().splitlines()[-1])

print("\n" + "=" * 60)
print("ИТОГ")
print("=" * 60)

for name, status, lines in summary:
    print(f"{status:12} {name:40} {lines}")

print("\nВсе сравнения выполнены в изолированных копиях.")
print("Исходники проекта не изменялись.")
