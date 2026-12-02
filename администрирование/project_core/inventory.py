from __future__ import annotations

import ast
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Any

from .config import PROJECT_ROOT, SKIP_DIRS, BACKUP_SUFFIXES
from .models import CheckResult, ComponentResult


PY_EXTENSIONS = {".py"}

DATA_EXTENSIONS = {
    ".json", ".jsonl", ".sqlite", ".sqlite3", ".db",
    ".yaml", ".yml", ".toml", ".ini", ".csv"
}

TELEGRAM_HANDLER_NAMES = {
    "add_event_handler",
    "add_handler",
}

REGISTRATION_PREFIXES = (
    "register_",
    "install_",
)


@dataclass
class InventorySnapshot:
    root: str
    files: list[str] = field(default_factory=list)
    python_files: list[str] = field(default_factory=list)
    data_files: list[str] = field(default_factory=list)
    modules: list[dict[str, Any]] = field(default_factory=list)
    imports: list[dict[str, Any]] = field(default_factory=list)
    registrations: list[dict[str, Any]] = field(default_factory=list)
    main_calls: list[str] = field(default_factory=list)
    database_references: list[dict[str, str]] = field(default_factory=list)
    static_handlers: list[dict[str, Any]] = field(default_factory=list)
    runtime_handlers: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self):
        return {
            "root": self.root,
            "files": self.files,
            "python_files": self.python_files,
            "data_files": self.data_files,
            "modules": self.modules,
            "imports": self.imports,
            "registrations": self.registrations,
            "main_calls": self.main_calls,
            "database_references": self.database_references,
            "static_handlers": self.static_handlers,
            "runtime_handlers": self.runtime_handlers,
            "errors": self.errors,
            "counts": {
                "files": len(self.files),
                "python_files": len(self.python_files),
                "data_files": len(self.data_files),
                "modules": len(self.modules),
                "imports": len(self.imports),
                "registrations": len(self.registrations),
                "main_calls": len(self.main_calls),
                "database_references": len(self.database_references),
                "static_handlers": len(self.static_handlers),
                "runtime_handlers": len(self.runtime_handlers),
            },
        }


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _is_backup_name(name: str) -> bool:
    """Распознаёт резервные каталоги и файлы."""
    value = name.lower()

    if "backup" in value:
        return True

    if "before_" in value or ".before_" in value:
        return True

    if value.startswith("before_"):
        return True

    if value.endswith((".bak", ".swp", ".backup", ".old", ".tmp")):
        return True

    if ".bak_" in value or ".backup_" in value:
        return True

    return False


def _is_excluded(path: Path, root: Path) -> bool:
    relative = _relative(path, root)
    parts = Path(relative).parts

    if any(part in SKIP_DIRS for part in parts):
        return True

    if any(part.startswith(".") and part != "." for part in parts):
        return True

    # Исключаем резервные каталоги на любом уровне.
    if any(_is_backup_name(part) for part in parts[:-1]):
        return True

    # Исключаем резервные файлы.
    if _is_backup_name(path.name):
        return True

    if path.name.endswith(tuple(BACKUP_SUFFIXES)):
        return True

    return False


def scan_files(root: Path) -> list[Path]:
    """Единый обход файлов проекта. Ничего не изменяет."""
    result = []

    for current, dirs, filenames in os.walk(root):
        current_path = Path(current)

        dirs[:] = sorted(
            name for name in dirs
            if not _is_excluded(current_path / name, root)
        )

        for filename in sorted(filenames):
            path = current_path / filename

            if _is_excluded(path, root):
                continue

            if path.is_file():
                result.append(path)

    return sorted(result)


def _module_candidate(path: Path, root: Path, source: str) -> bool:
    if path.name == "__init__.py":
        return False

    relative = _relative(path, root)
    parts = Path(relative).parts

    if len(parts) > 1:
        return True

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False

    return any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        for node in tree.body
    )


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    return ""


def _string_constants(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


def _analyze_python(path: Path, root: Path, snapshot: InventorySnapshot):
    relative = _relative(path, root)

    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            source = path.read_text(encoding="utf-8-sig")
        except Exception as exc:
            snapshot.errors.append(
                f"{relative}: ошибка чтения: {type(exc).__name__}"
            )
            return

    except OSError as exc:
        snapshot.errors.append(
            f"{relative}: ошибка чтения: {type(exc).__name__}"
        )
        return

    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        snapshot.errors.append(
            f"{relative}: синтаксическая ошибка, строка {exc.lineno}"
        )
        return

    definitions = []
    imports = []
    registrations = []
    handlers = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            definitions.append(node.name)

            if node.name.startswith(REGISTRATION_PREFIXES):
                registrations.append({
                    "file": relative,
                    "function": node.name,
                    "line": node.lineno,
                    "async": isinstance(node, ast.AsyncFunctionDef),
                })

        elif isinstance(node, ast.ClassDef):
            definitions.append(node.name)

        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)

        elif isinstance(node, ast.ImportFrom):
            imports.append(node.module or "")

        elif isinstance(node, ast.Call):
            name = _call_name(node.func)
            short_name = name.rsplit(".", 1)[-1]

            if short_name in TELEGRAM_HANDLER_NAMES:
                handlers.append({
                    "file": relative,
                    "call": name,
                    "line": node.lineno,
                })

    snapshot.imports.extend(
        {"file": relative, "module": name}
        for name in sorted(set(filter(None, imports)))
    )

    snapshot.registrations.extend(registrations)
    snapshot.static_handlers.extend(handlers)

    if _module_candidate(path, root, source):
        snapshot.modules.append({
            "file": relative,
            "name": path.stem,
            "definitions": sorted(set(definitions)),
            "imports": sorted(set(filter(None, imports))),
            "registrations": [
                item["function"] for item in registrations
            ],
            "static_handlers": len(handlers),
        })

    if path == root / "main.py":
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = _call_name(node.func)
                short_name = name.rsplit(".", 1)[-1]

                if short_name.startswith(REGISTRATION_PREFIXES):
                    snapshot.main_calls.append(short_name)


def _find_database_references(path: Path, root: Path, snapshot):
    relative = _relative(path, root)

    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative)
    except (OSError, UnicodeDecodeError, SyntaxError):
        return

    extensions = (".sqlite", ".sqlite3", ".db")

    for value in _string_constants(tree):
        normalized = value.replace("\\", "/").lower()

        if normalized.endswith(extensions):
            snapshot.database_references.append({
                "file": relative,
                "reference": value,
            })


def _runtime_handlers(context) -> list[dict[str, Any]]:
    """Считывает зарегистрированные обработчики, если доступен Telegram client."""
    if context is None:
        return []

    client = None

    if isinstance(context, dict):
        client = context.get("client")
    else:
        client = getattr(context, "client", None)

    if client is None:
        return []

    try:
        getter = getattr(client, "list_event_handlers", None)

        if not callable(getter):
            return []

        handlers = getter()
        result = []

        for item in handlers:
            callback = None

            if isinstance(item, tuple) and item:
                callback = item[0]

            if callback is None:
                continue

            result.append({
                "callback": getattr(callback, "__name__", type(callback).__name__),
                "module": getattr(callback, "__module__", None),
            })

        return result

    except Exception:
        return []


def scan_project(root: Path | str = PROJECT_ROOT, context=None):
    """Создаёт полный статический снимок проекта."""
    root = Path(root).resolve()
    snapshot = InventorySnapshot(root=str(root))

    if not root.exists() or not root.is_dir():
        snapshot.errors.append(f"Каталог проекта недоступен: {root}")
        return snapshot

    files = scan_files(root)

    for path in files:
        relative = _relative(path, root)
        snapshot.files.append(relative)

        if path.suffix.lower() == ".py":
            snapshot.python_files.append(relative)
            _analyze_python(path, root, snapshot)
            _find_database_references(path, root, snapshot)

        elif path.suffix.lower() in DATA_EXTENSIONS:
            snapshot.data_files.append(relative)

    snapshot.main_calls = sorted(set(snapshot.main_calls))
    snapshot.runtime_handlers = _runtime_handlers(context)

    return snapshot


def run_inventory(context=None) -> ComponentResult:
    """Компонент Inventory для PROJECT CORE."""
    snapshot = scan_project(context=context)
    data = snapshot.to_dict()

    errors = list(snapshot.errors)

    checks = [
        CheckResult(
            name="Каталог проекта",
            status="ok" if not errors else "error",
            details=data["root"],
        ),
        CheckResult(
            name="Файлы проекта",
            status="ok" if data["counts"]["files"] else "warning",
            details=f"Найдено файлов: {data['counts']['files']}",
        ),
        CheckResult(
            name="Python-модули",
            status="ok" if data["counts"]["modules"] else "warning",
            details=f"Найдено модулей: {data['counts']['modules']}",
        ),
        CheckResult(
            name="Файлы данных",
            status="ok",
            details=f"Найдено файлов данных: {data['counts']['data_files']}",
        ),
        CheckResult(
            name="Регистрации",
            status="ok",
            details=f"Найдено функций регистрации: {data['counts']['registrations']}",
        ),
        CheckResult(
            name="Статические обработчики",
            status="ok",
            details=f"Найдено вызовов регистрации обработчиков: {data['counts']['static_handlers']}",
        ),
        CheckResult(
            name="Runtime handlers",
            status="ok" if data["counts"]["runtime_handlers"] else "unavailable",
            details=f"Обработчиков в работающем клиенте: {data['counts']['runtime_handlers']}",
        ),
    ]

    warnings = []

    if not data["counts"]["runtime_handlers"]:
        warnings.append(
            "Runtime handlers недоступны: контекст не содержит работающий Telegram client."
        )

    if errors:
        status = "warning"
    else:
        status = "ok"

    return ComponentResult(
        component="inventory",
        status=status,
        checks=checks,
        errors=errors,
        warnings=warnings,
        metadata={"inventory": data},
    )
