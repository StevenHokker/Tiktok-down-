from pathlib import Path
import tempfile
import shutil
import subprocess
import sys

ROOT = Path.cwd()

GROUPS = {
    "paradox": (
        "развлекательные_команды/paradox.py",
        ROOT / "maintenance/patches/paradox"
    ),
    "security": (
        "администрирование/project_core/security.py",
        ROOT / "maintenance/patches/security"
    ),
    "testing": (
        "администрирование/project_core/testing.py",
        ROOT / "maintenance/patches/pidor"
    ),
}

GROUPS["testing"] = (
    GROUPS["testing"][0],
    ROOT / "maintenance/patches/pidor"
)

patch_dirs = [
    ROOT / "maintenance/patches/paradox",
    ROOT / "maintenance/patches/security",
    ROOT / "maintenance/patches/pidor",
    ROOT / "maintenance/patches/tests",
]

results = []

print("=" * 65)
print("ИЗОЛИРОВАННАЯ ПРОВЕРКА ПРИМЕНИМОСТИ ПАТЧЕЙ")
print("=" * 65)

with tempfile.TemporaryDirectory(prefix="patch_matrix_") as temp:
    temp = Path(temp)

    for patch_dir in patch_dirs:
        for patch in sorted(patch_dir.glob("*.py")):

            if patch.name.startswith("add_"):
                target = "администрирование/project_core/testing.py"
            elif "paradox" in patch.name:
                target = "развлекательные_команды/paradox.py"
            elif "security" in patch.name:
                target = "администрирование/project_core/security.py"
            else:
                target = "администрирование/project_core/testing.py"

            sandbox = temp / patch.stem
            sandbox.mkdir()

            destination = sandbox / target
            destination.parent.mkdir(parents=True, exist_ok=True)

            shutil.copy2(ROOT / target, destination)

            result = subprocess.run(
                [sys.executable, str(patch)],
                cwd=sandbox,
                capture_output=True,
                text=True,
                timeout=60
            )

            status = "APPLICABLE" if result.returncode == 0 else "REJECTED"

            results.append((patch.name, status))

            print(f"\n[{status}] {patch.name}")

            output = (result.stdout + result.stderr).strip()

            if output:
                for line in output.splitlines()[-5:]:
                    print(" ", line)

print("\n" + "=" * 65)
print("ИТОГОВАЯ ТАБЛИЦА")
print("=" * 65)

for name, status in results:
    print(f"{status:12} {name}")

report = ROOT / "maintenance/patch_matrix_report.txt"

report.write_text(
    "\n".join(f"{status:12} {name}" for name, status in results),
    encoding="utf-8"
)

print("\nОтчёт:", report)
print("Основные исходники не изменялись.")
