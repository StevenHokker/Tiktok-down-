"""PROJECT CORE 3.0 — карта регистраций Telegram-обработчиков.

Модуль анализирует статический и динамический Python-код через AST.
Исходный код проекта не исполняется.
"""

import ast
import time
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT
from .inventory import scan_files
from .models import CheckResult, ComponentResult


HANDLER_METHODS = {
    "add_handler",
    "add_event_handler",
    "original_add_event_handler",
    "_original_add_event_handler",
}

SOURCE_NAMES = {"SOURCE"}


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    return ""


def _text(node: ast.AST | None) -> str:
    if node is None:
        return ""

    try:
        return ast.unparse(node)
    except Exception:
        return "<не удалось представить выражение>"


def _is_client_on(node: ast.Call) -> bool:
    name = _call_name(node.func)
    return name.endswith(".on") and (
        name.startswith("client.") or name == "client.on"
    )


def _is_handler_registration(node: ast.Call) -> bool:
    name = _call_name(node.func)
    return name.rsplit(".", 1)[-1] in HANDLER_METHODS


def _callback_name(node: ast.AST | None) -> str:
    if node is None:
        return "<неизвестен>"

    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        return _text(node)

    if isinstance(node, ast.Lambda):
        return "<lambda>"

    return _text(node) or "<неизвестен>"


def _event_expression(
    call: ast.Call,
    mechanism: str,
) -> str:
    if mechanism == "client.on":
        if call.args:
            return _text(call.args[0])
        return ""

    if len(call.args) >= 2:
        return _text(call.args[1])

    return ""


def _parent_functions(tree: ast.AST) -> dict[int, str]:
    result = {}

    def walk(node, current=""):
        for child in ast.iter_child_nodes(node):
            name = current

            if isinstance(
                child,
                (ast.FunctionDef, ast.AsyncFunctionDef),
            ):
                name = child.name

            result[id(child)] = name
            walk(child, name)

    walk(tree)
    return result


def _source_assignments(tree: ast.AST):
    """Находит строковые переменные SOURCE без исполнения кода."""

    for node in ast.walk(tree):
        value = None
        targets = []

        if isinstance(node, ast.Assign):
            value = node.value
            targets = node.targets

        elif isinstance(node, ast.AnnAssign):
            value = node.value
            targets = [node.target]

        names = {
            target.id
            for target in targets
            if isinstance(target, ast.Name)
        }

        if not names.intersection(SOURCE_NAMES):
            continue

        try:
            source = ast.literal_eval(value)
        except Exception:
            continue

        if isinstance(source, str):
            yield node, source


def _analyze_tree(
    tree: ast.AST,
    relative: str,
    source_kind: str,
    source_variable: str = "",
    host_line: int | None = None,
):
    registrations = []
    errors = []

    parents = _parent_functions(tree)
    decorator_calls = set()

    # Сначала определяем client.on в декораторах.
    for node in ast.walk(tree):
        if not isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            continue

        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue

            if not _is_client_on(decorator):
                continue

            decorator_calls.add(id(decorator))

            registrations.append({
                "file": relative,
                "line": decorator.lineno,
                "callback": node.name,
                "mechanism": "client.on",
                "event": _event_expression(
                    decorator,
                    "client.on",
                ),
                "source_kind": source_kind,
                "source_variable": source_variable,
                "host_line": host_line,
                "scope": parents.get(id(node), ""),
                "registration_type": "decorator",
            })

    # Затем прямые вызовы регистрации.
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        if id(node) in decorator_calls:
            continue

        if _is_client_on(node):
            registrations.append({
                "file": relative,
                "line": node.lineno,
                "callback": "<декоратор или динамический вызов>",
                "mechanism": "client.on",
                "event": _event_expression(node, "client.on"),
                "source_kind": source_kind,
                "source_variable": source_variable,
                "host_line": host_line,
                "scope": parents.get(id(node), ""),
                "registration_type": "call",
            })

        elif _is_handler_registration(node):
            callback = (
                _callback_name(node.args[0])
                if node.args else "<неизвестен>"
            )

            mechanism = _call_name(node.func)

            registrations.append({
                "file": relative,
                "line": node.lineno,
                "callback": callback,
                "mechanism": mechanism,
                "event": _event_expression(
                    node,
                    "add_event_handler",
                ),
                "source_kind": source_kind,
                "source_variable": source_variable,
                "host_line": host_line,
                "scope": parents.get(id(node), ""),
                "registration_type": "direct_call",
            })

    return registrations, errors


def scan_registration_map(
    root: Path | str = PROJECT_ROOT,
) -> dict[str, Any]:
    """Строит статическую карту регистраций проекта."""

    root = Path(root).resolve()

    result = {
        "root": str(root),
        "registrations": [],
        "dynamic_sources": [],
        "errors": [],
        "counts": {},
    }

    if not root.is_dir():
        result["errors"].append(
            f"Каталог проекта недоступен: {root}"
        )
        return result

    files = scan_files(root)

    for path in files:
        if path.suffix.lower() != ".py":
            continue

        relative = _relative(path, root)

        try:
            source = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                source = path.read_text(encoding="utf-8-sig")
            except Exception as exc:
                result["errors"].append(
                    f"{relative}: ошибка чтения: {type(exc).__name__}"
                )
                continue
        except OSError as exc:
            result["errors"].append(
                f"{relative}: ошибка чтения: {type(exc).__name__}"
            )
            continue

        try:
            tree = ast.parse(source, filename=relative)
        except SyntaxError as exc:
            result["errors"].append(
                f"{relative}: синтаксическая ошибка, строка {exc.lineno}"
            )
            continue

        found, _ = _analyze_tree(
            tree,
            relative,
            "static",
        )
        result["registrations"].extend(found)

        for assignment, dynamic_source in _source_assignments(tree):
            source_name = f"{relative}:SOURCE"

            result["dynamic_sources"].append({
                "file": relative,
                "line": assignment.lineno,
                "name": source_name,
                "characters": len(dynamic_source),
            })

            try:
                dynamic_tree = ast.parse(
                    dynamic_source,
                    filename=source_name,
                )
            except SyntaxError as exc:
                result["errors"].append(
                    f"{source_name}: ошибка разбора "
                    f"динамического кода, строка {exc.lineno}"
                )
                continue

            dynamic_found, _ = _analyze_tree(
                dynamic_tree,
                relative,
                "dynamic",
                source_variable="SOURCE",
                host_line=assignment.lineno,
            )

            result["registrations"].extend(dynamic_found)

    all_points = result["registrations"]

    # Вызов внутри _protected_add_event_handler —
    # передача защищённой обёртки, а не отдельное объявление.
    wrapper_forwardings = [
        item for item in all_points
        if (
            item["scope"] == "_protected_add_event_handler"
            and item["callback"] == "protected"
            and item["mechanism"] in {
                "_original_add_event_handler",
                "original_add_event_handler",
            }
        )
    ]

    forwarding_ids = {id(item) for item in wrapper_forwardings}
    registrations = [
        item for item in all_points
        if id(item) not in forwarding_ids
    ]

    result["registrations"] = registrations
    result["wrapper_forwardings"] = wrapper_forwardings

    result["counts"] = {
        "python_files_scanned": sum(
            1 for path in files
            if path.suffix.lower() == ".py"
        ),
        "registrations": len(registrations),
        "static": sum(
            item["source_kind"] == "static"
            for item in registrations
        ),
        "dynamic": sum(
            item["source_kind"] == "dynamic"
            for item in registrations
        ),
        "wrapper_forwarding": len(wrapper_forwardings),
        "all_points": len(all_points),
        "dynamic_sources": len(result["dynamic_sources"]),
        "errors": len(result["errors"]),
    }

    return result


def run_registration_map(
    context=None,
) -> ComponentResult:
    """Компонент карты регистраций PROJECT CORE."""

    started = time.monotonic()

    context = context or {}
    root = context.get("root", PROJECT_ROOT)

    data = scan_registration_map(root)
    counts = data["counts"]

    errors = list(data["errors"])

    checks = [
        CheckResult(
            name="Сканирование Python-файлов",
            status=(
                "ok"
                if counts["python_files_scanned"]
                else "warning"
            ),
            details=(
                f"Проверено файлов: "
                f"{counts['python_files_scanned']}"
            ),
        ),
        CheckResult(
            name="Обнаружение регистраций",
            status="ok" if counts["registrations"] else "warning",
            details=(
                f"Всего: {counts['registrations']}; "
                f"статических: {counts['static']}; "
                f"динамических: {counts['dynamic']}"
            ),
        ),
        CheckResult(
            name="Динамические SOURCE",
            status=(
                "ok"
                if counts["dynamic_sources"]
                else "warning"
            ),
            details=(
                f"Обнаружено SOURCE: "
                f"{counts['dynamic_sources']}"
            ),
        ),
        CheckResult(
            name="Ошибки анализа",
            status="warning" if errors else "ok",
            details=f"Ошибок: {len(errors)}",
        ),
    ]

    warnings = []

    if not counts["dynamic_sources"]:
        warnings.append(
            "Динамические SOURCE не обнаружены."
        )

    if errors:
        warnings.append(
            "Часть файлов не удалось полностью проанализировать."
        )

    return ComponentResult(
        component="registration_map",
        status="warning" if errors else "ok",
        duration=time.monotonic() - started,
        checks=checks,
        errors=errors,
        warnings=warnings,
        metadata={
            "registration_map": data,
        },
    )
