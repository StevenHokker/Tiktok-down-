from __future__ import annotations

import ast
import importlib.util
import json
import sqlite3
import sys
import time

from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT
from .models import CheckResult, ComponentResult
from .inventory import scan_files


REQUIRED_FILES = (
    "main.py",
    "администрирование/project_core/__init__.py",
    "администрирование/project_core/config.py",
    "администрирование/project_core/models.py",
    "администрирование/project_core/core.py",
    "администрирование/project_core/inventory.py",
    "администрирование/project_core/registration_map.py",
    "администрирование/project_core/integrity.py",
    "администрирование/project_core/bootstrap.py",
    "администрирование/project_core/runtime.py",
    "администрирование/project_core/security.py",
    "администрирование/project_core/testing.py",
    "администрирование/project_core/context_bridge.py",
)

REQUIRED_DIRS = (
    "администрирование",
    "администрирование/project_core",
    "развлекательные_команды",
    "рабочие_команды",
    "права_и_доступы",
)

JSON_EXTENSIONS = {".json", ".jsonl"}
SQLITE_EXTENSIONS = {".sqlite", ".sqlite3", ".db"}


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _module_index(files: list[Path], root: Path):
    modules = set()
    packages = set()

    for path in files:
        if path.suffix != ".py":
            continue

        relative = path.relative_to(root)
        parts = list(relative.with_suffix("").parts)

        if parts[-1] == "__init__":
            parts.pop()
            if parts:
                packages.add(".".join(parts))
        elif parts:
            modules.add(".".join(parts))

        for index in range(1, len(parts)):
            packages.add(".".join(parts[:index]))

    return modules, packages


def _is_local_module(name: str, modules: set, packages: set) -> bool:
    if not name:
        return False

    return (
        name in modules
        or name in packages
        or any(
            item.startswith(name + ".")
            for item in modules | packages
        )
    )


def _resolve_relative_import(
    path: Path,
    root: Path,
    node: ast.ImportFrom,
) -> str:
    relative = path.relative_to(root)
    parts = list(relative.with_suffix("").parts)

    if parts and parts[-1] == "__init__":
        parts.pop()
    elif parts:
        parts.pop()

    if node.level:
        keep = len(parts) - node.level + 1

        if keep < 0:
            return ""

        parts = parts[:keep]

    if node.module:
        parts.extend(node.module.split("."))

    return ".".join(parts)


def _check_imports(
    path: Path,
    root: Path,
    tree: ast.AST,
    modules: set,
    packages: set,
    standard_library: set,
):
    local_errors = []
    missing_external = []

    for node in ast.walk(tree):
        names = []

        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]

        elif isinstance(node, ast.ImportFrom):
            if node.level:
                resolved = _resolve_relative_import(path, root, node)

                if resolved and not _is_local_module(
                    resolved, modules, packages
                ):
                    local_errors.append(
                        f"{_relative(path, root)}:{node.lineno}: "
                        f"не найден локальный импорт {resolved}"
                    )

                continue

            if node.module:
                names = [node.module]

        for name in names:
            top = name.split(".", 1)[0]

            if _is_local_module(name, modules, packages):
                continue

            if top in standard_library:
                continue

            try:
                available = importlib.util.find_spec(top) is not None
            except (ImportError, ValueError, ModuleNotFoundError):
                available = False

            if not available:
                missing_external.append({
                    "file": _relative(path, root),
                    "line": node.lineno,
                    "module": top,
                })

    return local_errors, missing_external


def check_python(files: list[Path], root: Path):
    errors = []
    checked = 0
    parsed = {}

    for path in files:
        if path.suffix.lower() != ".py":
            continue

        relative = _relative(path, root)

        try:
            source = _read_text(path)
            compile(source, relative, "exec")
            tree = ast.parse(source, filename=relative)
            parsed[path] = tree
            checked += 1

        except SyntaxError as exc:
            errors.append(
                f"{relative}:{exc.lineno}: синтаксическая ошибка: "
                f"{exc.msg}"
            )

        except (OSError, UnicodeError) as exc:
            errors.append(
                f"{relative}: ошибка чтения: {type(exc).__name__}"
            )

    return {
        "checked": checked,
        "errors": errors,
        "parsed": parsed,
    }


def check_json(files: list[Path], root: Path):
    checked = 0
    errors = []

    for path in files:
        suffix = path.suffix.lower()

        if suffix not in JSON_EXTENSIONS:
            continue

        relative = _relative(path, root)

        try:
            text = _read_text(path)

            if suffix == ".json":
                json.loads(text)
                checked += 1
                continue

            for number, line in enumerate(text.splitlines(), 1):
                if not line.strip():
                    continue

                try:
                    json.loads(line)
                except json.JSONDecodeError as exc:
                    errors.append(
                        f"{relative}:{number}: некорректный JSON: "
                        f"{exc.msg}"
                    )

            checked += 1

        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            errors.append(
                f"{relative}: ошибка JSON: {type(exc).__name__}"
            )

    return {"checked": checked, "errors": errors}


def check_sqlite(files: list[Path], root: Path):
    checked = 0
    errors = []

    for path in files:
        if path.suffix.lower() not in SQLITE_EXTENSIONS:
            continue

        relative = _relative(path, root)
        connection = None

        try:
            uri = path.resolve().as_uri() + "?mode=ro"

            connection = sqlite3.connect(
                uri,
                uri=True,
                timeout=2,
            )

            result = connection.execute(
                "PRAGMA quick_check"
            ).fetchone()

            checked += 1

            if not result or result[0] != "ok":
                errors.append(
                    f"{relative}: SQLite integrity check: {result}"
                )

        except sqlite3.Error as exc:
            errors.append(
                f"{relative}: ошибка SQLite: {exc}"
            )

        except OSError as exc:
            errors.append(
                f"{relative}: ошибка доступа: {type(exc).__name__}"
            )

        finally:
            if connection is not None:
                connection.close()

    return {"checked": checked, "errors": errors}


def check_structure(root: Path):
    missing_files = [
        item for item in REQUIRED_FILES
        if not (root / item).is_file()
    ]

    missing_dirs = [
        item for item in REQUIRED_DIRS
        if not (root / item).is_dir()
    ]

    errors = [
        f"Отсутствует обязательный файл: {item}"
        for item in missing_files
    ]

    errors.extend(
        f"Отсутствует обязательный каталог: {item}"
        for item in missing_dirs
    )

    return {
        "checked_files": len(REQUIRED_FILES),
        "checked_dirs": len(REQUIRED_DIRS),
        "missing_files": missing_files,
        "missing_dirs": missing_dirs,
        "errors": errors,
    }


def check_imports(
    parsed: dict[Path, ast.AST],
    files: list[Path],
    root: Path,
):
    modules, packages = _module_index(files, root)

    standard_library = getattr(
        sys,
        "stdlib_module_names",
        set(),
    )

    local_errors = []
    missing_external = []

    for path, tree in parsed.items():
        local, external = _check_imports(
            path,
            root,
            tree,
            modules,
            packages,
            standard_library,
        )

        local_errors.extend(local)
        missing_external.extend(external)

    return {
        "local_errors": local_errors,
        "missing_external": missing_external,
        "modules": len(modules),
        "packages": len(packages),
    }


def run_integrity(context=None) -> ComponentResult:
    """Диагностическая проверка целостности проекта."""

    started = time.monotonic()
    context = context or {}

    if isinstance(context, dict):
        root = context.get("root", PROJECT_ROOT)
    else:
        root = getattr(context, "root", PROJECT_ROOT)

    root = Path(root).resolve()

    if not root.is_dir():
        return ComponentResult(
            component="integrity",
            status="error",
            duration=time.monotonic() - started,
            errors=[f"Каталог проекта недоступен: {root}"],
        )

    files = scan_files(root)

    python = check_python(files, root)
    json_result = check_json(files, root)
    sqlite_result = check_sqlite(files, root)
    structure = check_structure(root)

    imports = check_imports(
        python["parsed"],
        files,
        root,
    )

    errors = []
    warnings = []

    errors.extend(python["errors"])
    errors.extend(json_result["errors"])
    errors.extend(sqlite_result["errors"])
    errors.extend(structure["errors"])
    errors.extend(imports["local_errors"])

    if imports["missing_external"]:
        warnings.append(
            "Обнаружены недоступные внешние зависимости."
        )

    checks = [
        CheckResult(
            name="Синтаксис Python",
            status="error" if python["errors"] else "ok",
            details=(
                f"Проверено: {python['checked']}; "
                f"ошибок: {len(python['errors'])}"
            ),
        ),
        CheckResult(
            name="JSON",
            status="error" if json_result["errors"] else "ok",
            details=(
                f"Проверено файлов: {json_result['checked']}; "
                f"ошибок: {len(json_result['errors'])}"
            ),
        ),
        CheckResult(
            name="SQLite",
            status="error" if sqlite_result["errors"] else "ok",
            details=(
                f"Проверено баз: {sqlite_result['checked']}; "
                f"ошибок: {len(sqlite_result['errors'])}"
            ),
        ),
        CheckResult(
            name="Структура проекта",
            status="error" if structure["errors"] else "ok",
            details=(
                f"Файлов: {structure['checked_files']}; "
                f"каталогов: {structure['checked_dirs']}"
            ),
        ),
        CheckResult(
            name="Локальные импорты",
            status="error" if imports["local_errors"] else "ok",
            details=(
                f"Модулей: {imports['modules']}; "
                f"пакетов: {imports['packages']}; "
                f"ошибок: {len(imports['local_errors'])}"
            ),
        ),
        CheckResult(
            name="Внешние зависимости",
            status=(
                "warning"
                if imports["missing_external"]
                else "ok"
            ),
            details=(
                f"Недоступных импортов: "
                f"{len(imports['missing_external'])}"
            ),
        ),
    ]

    status = (
        "error" if errors
        else "warning" if warnings
        else "ok"
    )

    return ComponentResult(
        component="integrity",
        status=status,
        duration=time.monotonic() - started,
        checks=checks,
        errors=errors,
        warnings=warnings,
        metadata={
            "python": {
                "checked": python["checked"],
            },
            "json": {
                "checked": json_result["checked"],
            },
            "sqlite": {
                "checked": sqlite_result["checked"],
            },
            "structure": structure,
            "imports": imports,
        },
    )
