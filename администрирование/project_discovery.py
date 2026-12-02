# -*- coding: utf-8 -*-
"""Project Intelligence 2.0."""

import ast
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from telethon import events


SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv",
    "node_modules", "downloads", "download",
    "cache", ".pytest_cache", "dist", "build"
}

BACKUP_RE = re.compile(
    r"(^|[._-])(backup|backups|bak|before|old)([._-]|$)",
    re.I
)

DATA_EXTENSIONS = {
    ".json", ".db", ".sqlite", ".sqlite3",
    ".yaml", ".yml", ".toml", ".ini", ".cfg"
}

MODULE_ROOTS = {
    "администрирование",
    "развлекательные_команды",
    "рабочие_команды",
    "внутренняя_кухня",
    "права_и_доступы",
    "вспомогательные_инструменты"
}


def excluded(path, root):
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True

    for part in relative.parts:
        low = part.lower()

        if (
            part.startswith(".")
            or low in SKIP_DIRS
            or BACKUP_RE.search(low)
        ):
            return True

    name = path.name.lower()

    return (
        name.endswith((".bak", ".old", ".backup", ".swp", "~"))
        or ".before_" in name
    )


def scan_files(root):
    result = []

    for current, dirs, names in os.walk(root):
        base = Path(current)

        dirs[:] = [
            d for d in dirs
            if not excluded(base / d, root)
        ]

        for name in names:
            path = base / name

            if not excluded(path, root) and path.is_file():
                result.append(path)

    return sorted(result)


def module_name(path, root):
    relative = path.relative_to(root)

    if path.name == "__init__.py":
        parts = relative.parent.parts
    else:
        parts = relative.with_suffix("").parts

    return ".".join(parts)


def is_module_candidate(path, root):
    parts = path.relative_to(root).parts

    if path.name in {
        "__init__.py", "main.py", "config.py"
    }:
        return False

    if path.name.startswith(("patch_", "fix_")):
        return False

    return len(parts) > 1 and parts[0] in MODULE_ROOTS


def resolve_strings(node, constants, depth=0):
    """Безопасно извлекает строковые пути из AST."""

    if node is None or depth > 8:
        return set()

    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return {node.value}
        return set()

    if isinstance(node, ast.Name):
        return resolve_strings(
            constants.get(node.id), constants, depth + 1
        )

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = resolve_strings(node.left, constants, depth + 1)
        right = resolve_strings(node.right, constants, depth + 1)

        return {
            str(Path(a) / b)
            for a in left for b in right
        }

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = resolve_strings(node.left, constants, depth + 1)
        right = resolve_strings(node.right, constants, depth + 1)

        return {
            a + b for a in left for b in right
        }

    if isinstance(node, ast.JoinedStr):
        values = set()
        for part in node.values:
            values.update(
                resolve_strings(part, constants, depth + 1)
            )
        return values

    if isinstance(node, ast.Call):
        func = node.func

        if (
            isinstance(func, ast.Attribute)
            and func.attr in {"with_name", "joinpath"}
            and node.args
        ):
            return resolve_strings(
                node.args[0], constants, depth + 1
            )

    return set()


def analyze_python(path, root, main_calls):
    info = {
        "name": module_name(path, root),
        "path": path.relative_to(root),
        "functions": set(),
        "callback_defs": set(),
        "imports": set(),
        "database_refs": set(),
        "static_handlers": 0,
        "error": None,
        "state": "DISCOVERED"
    }

    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))

        constants = {}

        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                value = (
                    node.value
                    if isinstance(node, ast.Assign)
                    else node.value
                )

                targets = (
                    node.targets
                    if isinstance(node, ast.Assign)
                    else [node.target]
                )

                for target_node in targets:
                    if isinstance(target_node, ast.Name):
                        name = target_node.id.upper()

                        if (
                            name.endswith(("_DB", "_PATH", "_DATABASE"))
                            or name in {"DB_PATH", "DATABASE"}
                        ):
                            constants[target_node.id] = value

        for node in ast.walk(tree):

            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith(("register_", "install_")):
                    info["functions"].add(node.name)

                elif not node.name.startswith("_"):
                    info["callback_defs"].add(node.name)

                # Декораторы @client.on(...)
                for decorator in node.decorator_list:
                    if isinstance(decorator, ast.Call):
                        func = decorator.func

                        if (
                            isinstance(func, ast.Attribute)
                            and func.attr == "on"
                        ):
                            info["static_handlers"] += 1

            elif isinstance(node, ast.Import):
                for alias in node.names:
                    info["imports"].add(alias.name)

            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    info["imports"].add(node.module)

            elif isinstance(node, ast.Call):
                func = node.func

                if isinstance(func, ast.Attribute):
                    if func.attr == "add_event_handler":
                        info["static_handlers"] += 1

                    # Ищем реальные аргументы SQLite.connect
                    if func.attr == "connect" and node.args:
                        info["database_refs"].update(
                            resolve_strings(node.args[0], constants)
                        )

        # Регистрация модуля из main.py
        called = main_calls.get(info["name"], set())

        if info["functions"] & called:
            info["state"] = "REGISTERED"

        # Дополнительная проверка импортов Python
        elif info["name"] in sys.modules:
            info["state"] = "IMPORTED"

    except Exception as exc:
        info["error"] = type(exc).__name__
        info["state"] = "ERROR"

    return info


def analyze_main(root):
    """Сопоставляет вызовы register_*/install_* с модулями."""

    result = {}

    main = root / "main.py"

    if not main.exists():
        return result

    try:
        tree = ast.parse(
            main.read_text(encoding="utf-8")
        )
    except Exception:
        return result

    aliases = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                aliases[alias.asname or alias.name] = (
                    node.module, alias.name
                )

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        if not isinstance(node.func, ast.Name):
            continue

        name = node.func.id

        if name in aliases:
            module, original = aliases[name]

            if (
                original.startswith("register_")
                or original.startswith("install_")
            ):
                result.setdefault(module, set()).add(original)

    return result


def runtime_handlers(client):
    """Получает фактический список обработчиков Telethon."""

    names = set()
    count = 0

    try:
        handlers = client.list_event_handlers()

        for item in handlers:
            count += 1

            if not isinstance(item, tuple):
                continue

            for part in item:
                if callable(part):
                    names.add(
                        getattr(part, "__name__", "")
                    )
                    break

    except Exception:
        pass

    return names, count


def inspect_data(root, paths):
    result = []

    for path in paths:
        status = "Обнаружен"
        tables = None

        try:
            if path.suffix.lower() == ".json":
                json.loads(path.read_text(encoding="utf-8"))
                status = "JSON OK"

            elif path.suffix.lower() in {
                ".db", ".sqlite", ".sqlite3"
            }:
                uri = path.resolve().as_uri() + "?mode=ro"

                with sqlite3.connect(
                    uri, uri=True, timeout=2
                ) as db:
                    db.execute("PRAGMA query_only=ON")

                    check = db.execute(
                        "PRAGMA quick_check"
                    ).fetchone()

                    tables = db.execute(
                        "SELECT COUNT(*) FROM sqlite_master "
                        "WHERE type='table'"
                    ).fetchone()[0]

                if check and check[0] == "ok":
                    status = f"SQLite OK · таблиц: {tables}"
                else:
                    status = "Ошибка целостности"

        except Exception as exc:
            status = f"Ошибка: {type(exc).__name__}"

        result.append({
            "path": path.relative_to(root),
            "basename": path.name,
            "status": status,
            "tables": tables
        })

    return result


def discover(root, client=None):
    files = scan_files(root)

    python_files = [
        p for p in files if p.suffix == ".py"
    ]

    data_files = [
        p for p in files
        if p.suffix.lower() in DATA_EXTENSIONS
    ]

    main_calls = analyze_main(root)

    modules = []

    for path in python_files:
        if is_module_candidate(path, root):
            modules.append(
                analyze_python(path, root, main_calls)
            )

    data = inspect_data(root, data_files)

    runtime_names = set()
    runtime_count = 0

    if client is not None:
        runtime_names, runtime_count = runtime_handlers(client)

    # Сопоставление реальных callback с исходными модулями.
    callback_owners = {}

    for module in modules:
        for name in module["callback_defs"]:
            callback_owners.setdefault(name, []).append(module)

    for name in runtime_names:
        owners = callback_owners.get(name, [])

        if len(owners) == 1:
            owners[0]["state"] = "REGISTERED"
            owners[0].setdefault("runtime_callbacks", set()).add(name)

    # Связи с реально найденными файлами БД.
    for module in modules:
        resolved = set()

        for reference in module["database_refs"]:
            basename = Path(reference).name

            matches = [
                str(item["path"])
                for item in data
                if item["basename"] == basename
            ]

            if matches:
                resolved.update(matches)

        module["resolved_databases"] = resolved

    return {
        "files": files,
        "modules": modules,
        "data": data,
        "runtime_names": runtime_names,
        "runtime_count": runtime_count
    }


def chunks_send(report, event):
    return [
        report[i:i + 3500]
        for i in range(0, len(report), 3500)
    ]


def format_modules(result):
    modules = result["modules"]

    counts = {
        state: sum(m["state"] == state for m in modules)
        for state in (
            "DISCOVERED", "IMPORTED",
            "REGISTERED", "ERROR"
        )
    }

    lines = [
        "╭━━━ 📦 MODULE REGISTRY 2.0 ━━━╮",
        "",
        f"Всего: {len(modules)}",
        f"🟡 DISCOVERED: {counts['DISCOVERED']}",
        f"🔵 IMPORTED: {counts['IMPORTED']}",
        f"🟢 REGISTERED: {counts['REGISTERED']}",
        f"🔴 ERROR: {counts['ERROR']}",
        "",
        f"Обработчиков Telethon: {result['runtime_count']}",
        "",
    ]

    icons = {
        "DISCOVERED": "🟡",
        "IMPORTED": "🔵",
        "REGISTERED": "🟢",
        "ERROR": "🔴"
    }

    for module in modules:
        state = module["state"]

        lines.append(
            f"{icons[state]} {module['name']}"
        )
        lines.append(f"   {state}")

        if module["functions"]:
            lines.append(
                "   Точки входа: "
                + ", ".join(sorted(module["functions"]))
            )

        if module.get("runtime_callbacks"):
            lines.append(
                "   Runtime: "
                + ", ".join(sorted(module["runtime_callbacks"]))
            )

        lines.append(
            f"   Статических точек обработчиков: "
            f"{module['static_handlers']}"
        )

    lines.extend([
        "",
        "ℹ️ REGISTERED подтверждается вызовом функции",
        "регистрации/установки в main.py либо сопоставлением callback.",
        "ℹ️ IMPORTED не означает активную регистрацию."
    ])

    return "\n".join(lines)


def format_map(result):
    modules = result["modules"]
    data = result["data"]

    lines = [
        "╭━━━ 🗺 PROJECT MAP 2.0 ━━━╮",
        ""
    ]

    for module in modules:
        lines.append(f"📦 {module['name']}")

        local_imports = []

        for name in sorted(module["imports"]):
            if any(
                name == other["name"]
                or name.startswith(other["name"] + ".")
                for other in modules
            ):
                local_imports.append(name)

        if local_imports:
            lines.append("   Локальные импорты:")
            for name in local_imports[:10]:
                lines.append(f"   ├ {name}")

        db_refs = sorted(module["resolved_databases"])

        if db_refs:
            lines.append("   Связанные базы:")
            for name in db_refs:
                lines.append(f"   ├ {name}")

        elif module["database_refs"]:
            lines.append(
                "   ⚠ Упоминание БД есть, файл не сопоставлен"
            )

        if not local_imports and not db_refs:
            lines.append("   Явные связи не найдены")

        lines.append("")

    lines.append(
        "ℹ️ Связи получены статическим анализом."
    )

    return "\n".join(lines)


async def discover_command(event):
    if not is_owner_event(event):
        return

    root = Path(__file__).resolve().parents[1]
    result = discover(root, event.client)

    registrations = sum(
        len(m["functions"]) for m in result["modules"]
    )

    lines = [
        "╭━━━ 🔎 PROJECT DISCOVERY 2.0 ━━━╮",
        "",
        f"📦 Модулей: {len(result['modules'])}",
        f"🔧 Функций регистрации: {registrations}",
        f"🗄 Файлов данных: {len(result['data'])}",
        f"📡 Обработчиков Telethon: {result['runtime_count']}",
        f"🔴 Ошибок анализа: "
        f"{sum(m['state'] == 'ERROR' for m in result['modules'])}",
        "",
        "┏ 📦 МОДУЛИ"
    ]

    for module in result["modules"]:
        icon = {
            "DISCOVERED": "🟡",
            "IMPORTED": "🔵",
            "REGISTERED": "🟢",
            "ERROR": "🔴"
        }[module["state"]]

        lines.append(
            f"{icon} {module['name']} · {module['state']}"
        )

    lines.extend(["", "┏ 🗄 ДАННЫЕ"])

    for item in result["data"]:
        lines.append(
            f"• {item['path']}: {item['status']}"
        )

    report = "\n".join(lines)

    for chunk in chunks_send(report, event):
        await event.respond(chunk)


async def modules_command(event):
    if not is_owner_event(event):
        return

    root = Path(__file__).resolve().parents[1]
    report = format_modules(discover(root, event.client))

    for chunk in chunks_send(report, event):
        await event.respond(chunk)


async def map_command(event):
    if not is_owner_event(event):
        return

    root = Path(__file__).resolve().parents[1]
    report = format_map(discover(root, event.client))

    for chunk in chunks_send(report, event):
        await event.respond(chunk)


def register_discovery(client, add_handler, owner_check):
    globals()["is_owner_event"] = owner_check

    builder = events.NewMessage(
        incoming=True,
        outgoing=True,
        pattern=r"^/(?:discover|modules|map)(?:@\w+)?$"
    )

    add_handler(discover_command, builder)
    add_handler(modules_command, builder)
    add_handler(map_command, builder)
