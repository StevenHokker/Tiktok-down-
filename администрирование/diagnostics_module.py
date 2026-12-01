# -*- coding: utf-8 -*-
"""Автоматическая read-only диагностика проекта."""

import ast
import asyncio
import datetime
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from telethon import events

_STARTED_AT = time.monotonic()

_SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv",
    "node_modules", "downloads", "download",
    "cache", ".pytest_cache",
}

_BACKUP_RE = re.compile(
    r"(^|[._-])(backup|backups|bak|before|old)([._-]|$)",
    re.I
)


def _is_excluded(path, root):
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True

    for part in relative.parts:
        low = part.lower()

        if (
            part.startswith(".")
            or low in _SKIP_DIRS
            or _BACKUP_RE.search(low)
        ):
            return True

    name = path.name.lower()

    return (
        name.endswith((".bak", ".old", ".backup", ".swp", "~"))
        or ".before_" in name
    )


def _project_files(root):
    found = []

    for current, dirs, names in os.walk(root):
        base = Path(current)

        dirs[:] = [
            d for d in dirs
            if not _is_excluded(base / d, root)
        ]

        for name in names:
            path = base / name

            if not _is_excluded(path, root) and path.is_file():
                found.append(path)

    return sorted(found)


def _local_import_exists(root, name):
    parts = name.split(".")
    candidate = root.joinpath(*parts)

    return (
        candidate.with_suffix(".py").is_file()
        or (candidate / "__init__.py").is_file()
    )


def _size(value):
    value = float(value)

    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return (
                f"{value:.1f} {unit}"
                if unit != "B"
                else f"{int(value)} B"
            )

        value /= 1024


async def diagnostics_command(event):
    if not is_owner_event(event):
        return

    root = Path(__file__).resolve().parents[1]

    sections = []
    counts = {"ok": 0, "warn": 0, "err": 0}

    def section(title):
        sections.append(["", title])

    def result(state, message):
        counts[state] += 1

        icon = {
            "ok": "🟢",
            "warn": "🟡",
            "err": "🔴",
        }[state]

        sections[-1].append(f"{icon} {message}")

    def info(message):
        sections[-1].append(message)

    # PROCESS

    section("┏ ⚙️ ПРОЦЕСС")

    result("ok", f"PID: {os.getpid()}")
    result(
        "ok",
        f"Python: {platform.python_version()} "
        f"({platform.python_implementation()})"
    )
    result(
        "ok",
        f"Платформа: {platform.system()} "
        f"{platform.release()} · {platform.machine()}"
    )

    result(
        "ok" if sys.version_info >= (3, 10) else "warn",
        "Требование Python ≥ 3.10"
    )

    try:
        version = importlib.metadata.version("Telethon")
        result("ok", f"Telethon: {version}")
    except importlib.metadata.PackageNotFoundError:
        result("warn", "Версия Telethon не найдена")

    elapsed = max(0, int(time.monotonic() - _STARTED_AT))
    days, rem = divmod(elapsed, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)

    info(
        f"Аптайм процесса с импорта диагностики: "
        f"{days}д {hours}ч {minutes}м {seconds}с"
    )

    # TELEGRAM

    section("┏ 📡 TELEGRAM")

    try:
        connected = bool(event.client.is_connected())

        result(
            "ok" if connected else "err",
            "Соединение с Telegram"
            if connected else "Нет соединения с Telegram"
        )

    except Exception as exc:
        result("warn", f"Статус соединения: {type(exc).__name__}")

    try:
        me = await event.client.get_me()

        namespace = globals().get(
            "_diagnostics_main_namespace", {}
        )
        owner_id = namespace.get("OWNER_ID")

        result(
            "ok",
            f"Авторизован: {me.first_name or 'без имени'} · ID {me.id}"
        )

        if owner_id is not None:
            result(
                "ok" if me.id == owner_id else "err",
                "ID аккаунта совпадает с владельцем"
                if me.id == owner_id
                else "ID аккаунта не совпадает с владельцем"
            )
        else:
            result("warn", "ID владельца пока не определён")

    except Exception as exc:
        result("err", f"Проверка авторизации: {type(exc).__name__}")

    try:
        handlers = event.client.list_event_handlers()

        result(
            "ok",
            f"Зарегистрировано обработчиков Telethon: {len(handlers)}"
        )

    except Exception as exc:
        result("warn", f"Список обработчиков: {type(exc).__name__}")

    # PROJECT INVENTORY

    files = _project_files(root)

    py_files = [p for p in files if p.suffix == ".py"]
    json_files = [p for p in files if p.suffix.lower() == ".json"]

    db_files = [
        p for p in files
        if p.suffix.lower() in {".db", ".sqlite", ".sqlite3"}
    ]

    section("┏ 📦 ИНВЕНТАРИЗАЦИЯ")

    result(
        "ok",
        f"Файлов: {len(files)} · Python: {len(py_files)} · "
        f"JSON: {len(json_files)} · SQLite: {len(db_files)}"
    )

    try:
        total_bytes = sum(p.stat().st_size for p in files)

        result(
            "ok",
            f"Размер индексируемых файлов: {_size(total_bytes)}"
        )

    except OSError as exc:
        result("warn", f"Размер файлов: {type(exc).__name__}")

    # MODULE INVENTORY

    loaded = []
    not_loaded = []

    for path in py_files:
        relative = path.relative_to(root)

        if path.name == "__init__.py":
            parts = relative.parent.parts
        else:
            parts = relative.with_suffix("").parts

        if not parts:
            continue

        module = ".".join(parts)

        if module in sys.modules:
            loaded.append(module)
        else:
            not_loaded.append(module)

    result(
        "ok",
        f"Импортировано обнаруженных модулей: {len(loaded)}"
    )

    info(
        f"Не импортировано: {len(not_loaded)} "
        f"(само по себе не является ошибкой)"
    )

    for module in loaded[:12]:
        info(f"  • {module}")

    if len(loaded) > 12:
        info(f"  • И ещё {len(loaded) - 12}")

    # PYTHON ANALYSIS

    section("┏ 🧩 PYTHON")

    syntax_errors = []
    missing_imports = set()
    parsed = 0

    for path in py_files:
        try:
            source = path.read_text(encoding="utf-8")

            tree = ast.parse(
                source,
                filename=str(path)
            )

            compile(tree, str(path), "exec")
            parsed += 1

            for node in ast.walk(tree):

                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]

                elif (
                    isinstance(node, ast.ImportFrom)
                    and node.level == 0
                    and node.module
                ):
                    names = [node.module]

                else:
                    continue

                for full_name in names:
                    top = full_name.split(".", 1)[0]

                    if (
                        _local_import_exists(root, full_name)
                        or _local_import_exists(root, top)
                    ):
                        continue

                    if top in getattr(
                        sys, "stdlib_module_names", set()
                    ):
                        continue

                    try:
                        spec = importlib.util.find_spec(top)

                    except (
                        ImportError,
                        ValueError,
                        ModuleNotFoundError
                    ):
                        spec = None

                    if spec is None:
                        missing_imports.add(
                            f"{path.relative_to(root)} → {full_name}"
                        )

        except Exception as exc:
            syntax_errors.append(
                f"{path.relative_to(root)}: "
                f"{type(exc).__name__}: {exc}"
            )

    result(
        "ok" if not syntax_errors else "err",
        f"Синтаксис: {parsed}/{len(py_files)} Python-файлов"
    )

    for item in syntax_errors[:10]:
        info("  🔴 " + item[:240])

    if len(syntax_errors) > 10:
        info(f"  И ещё ошибок: {len(syntax_errors) - 10}")

    result(
        "ok" if not missing_imports else "warn",
        "Внешние импорты разрешаются"
        if not missing_imports
        else f"Потенциально отсутствующих зависимостей: {len(missing_imports)}"
    )

    for item in sorted(missing_imports)[:12]:
        info("  🟡 " + item[:220])

    if len(missing_imports) > 12:
        info(f"  И ещё: {len(missing_imports) - 12}")

    info(
        "Статический анализ не запускает незагруженные модули."
    )

    # JSON

    section("┏ 🧾 JSON")

    bad_json = []

    for path in json_files:
        try:
            json.loads(path.read_text(encoding="utf-8"))

        except Exception as exc:
            bad_json.append(
                f"{path.relative_to(root)}: {type(exc).__name__}"
            )

    result(
        "ok" if not bad_json else "err",
        f"Корректность JSON: "
        f"{len(json_files) - len(bad_json)}/{len(json_files)}"
    )

    for item in bad_json[:10]:
        info("  🔴 " + item)

    # SQLITE

    section("┏ 💾 SQLITE")

    db_errors = []

    for path in db_files:
        try:
            uri = path.resolve().as_uri() + "?mode=ro"

            with sqlite3.connect(
                uri,
                uri=True,
                timeout=2
            ) as db:

                db.execute("PRAGMA query_only=ON")

                check = db.execute(
                    "PRAGMA quick_check"
                ).fetchone()

                tables = db.execute("""
                    SELECT COUNT(*)
                    FROM sqlite_master
                    WHERE type='table'
                """).fetchone()[0]

            if not check or check[0] != "ok":
                db_errors.append(
                    f"{path.relative_to(root)}: "
                    f"{check[0] if check else 'нет результата'}"
                )
            else:
                info(
                    f"🟢 {path.relative_to(root)} · "
                    f"таблиц: {tables}"
                )

        except Exception as exc:
            db_errors.append(
                f"{path.relative_to(root)}: {type(exc).__name__}"
            )

    result(
        "ok" if not db_errors else "warn",
        f"Проверка SQLite: "
        f"{len(db_files) - len(db_errors)}/{len(db_files)} баз"
    )

    for item in db_errors[:10]:
        info("  🟡 " + item)

    info("Базы открываются только для чтения.")

    # ASYNCIO

    section("┏ 🔄 ФОНОВЫЕ ЗАДАЧИ")

    try:
        current = asyncio.current_task()

        tasks = [
            task
            for task in asyncio.all_tasks()
            if task is not current and not task.done()
        ]

        result(
            "ok",
            f"Активных фоновых asyncio-задач: {len(tasks)}"
        )

        for task in tasks[:8]:
            info("  • " + str(task.get_name())[:100])

    except Exception as exc:
        result("warn", f"Asyncio: {type(exc).__name__}")

    # DEVICE RESOURCES

    section("┏ 📱 РЕСУРСЫ")

    try:
        usage = shutil.disk_usage(root)

        percent = (
            usage.used * 100 / usage.total
            if usage.total else 0
        )

        result(
            "ok" if usage.free > 100 * 1024 * 1024 else "warn",
            f"Диск: {percent:.1f}% занято · "
            f"свободно {_size(usage.free)}"
        )

    except Exception as exc:
        result("warn", f"Диск: {type(exc).__name__}")

    try:
        status = Path("/proc/self/status").read_text(
            encoding="utf-8"
        )

        rss = next(
            (
                line.split(":", 1)[1].strip()
                for line in status.splitlines()
                if line.startswith("VmRSS:")
            ),
            None
        )

        result(
            "ok",
            f"Память процесса: {rss or 'данные недоступны'}"
        )

    except Exception:
        result("warn", "Память процесса недоступна")

    # FINAL REPORT

    lines = [
        "╭━━━ 🔬 DIAGNOSTICS ━━━╮",
        datetime.datetime.now().astimezone().strftime(
            "📅 %d.%m.%Y %H:%M:%S"
        ),
    ]

    for group in sections:
        lines.extend(group)

    total = sum(counts.values())

    lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📊 Проверок: {total}",
        f"🟢 Успешно: {counts['ok']}",
        f"🟡 Предупреждений: {counts['warn']}",
        f"🔴 Ошибок: {counts['err']}",
        "",
        (
            "🟢 КРИТИЧЕСКИХ ПРОБЛЕМ НЕ ОБНАРУЖЕНО"
            if not counts["err"]
            else "🔴 ОБНАРУЖЕНЫ ОШИБКИ"
        ),
        "━━━━━━━━━━━━━━━━━━━━",
        "ℹ️ Диагностика не изменяет файлы и базы данных.",
        "ℹ️ Незагруженные модули не считаются ошибками.",
    ])

    report = "\n".join(lines)

    # Отправка частями в Избранное

    chunks = []

    while report:
        if len(report) <= 3500:
            chunks.append(report)
            break

        cut = report.rfind("\n", 0, 3500)

        if cut <= 0:
            cut = 3500

        chunks.append(report[:cut])
        report = report[cut:].lstrip("\n")

    for chunk in chunks:
        await event.client.send_human_message("me", chunk)

    await event.client.send_human_message(
        event.chat_id,
        "Отчёт диагностики отправлен в Избранное.",
        reply_to=event.id
    )


def register_diagnostics(
    client,
    add_handler,
    owner_check,
    main_namespace
):
    globals()["is_owner_event"] = owner_check

    # Сохраняем сам словарь, а не копию OWNER_ID:
    # после авторизации значение будет актуальным.
    globals()["_diagnostics_main_namespace"] = main_namespace

    add_handler(
        diagnostics_command,
        events.NewMessage(
            incoming=True,
            outgoing=True,
            pattern=r"^/diagnostics(?:@\w+)?$"
        )
    )
