# -*- coding: utf-8 -*-
"""Автоматическая система самотестирования проекта."""

import ast
import asyncio
import datetime
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

from telethon import events


BACKUP_RE = re.compile(
    r"(^|[._-])(backup|backups|bak|before|old)([._-]|$)",
    re.I
)

SKIP_DIRS = {
    ".git", "__pycache__", ".venv", "venv",
    "node_modules", "downloads", "download",
    ".pytest_cache", "cache"
}


def excluded(path, root):
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True

    for part in relative.parts:
        if part.startswith(".") or part.lower() in SKIP_DIRS:
            return True

        if BACKUP_RE.search(part.lower()):
            return True

    name = path.name.lower()

    return (
        name.endswith((".bak", ".old", ".backup", ".swp", "~"))
        or ".before_" in name
    )


def collect_files(root):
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


def run_tests(root=None, client=None):
    root = Path(root).resolve() if root else PROJECT_ROOT

    results = []

    def test(name, fn):
        started = time.monotonic()

        try:
            details = fn()

            results.append({
                "name": name,
                "status": "ok",
                "details": details or "",
                "duration": time.monotonic() - started
            })

        except Exception as exc:
            results.append({
                "name": name,
                "status": "error",
                "details": f"{type(exc).__name__}: {exc}",
                "duration": time.monotonic() - started
            })

    def warning(name, details):
        results.append({
            "name": name,
            "status": "warning",
            "details": details,
            "duration": 0
        })

    def skip(name, details):
        results.append({
            "name": name,
            "status": "skip",
            "details": details,
            "duration": 0
        })

    files = collect_files(root)

    python_files = [
        f for f in files if f.suffix == ".py"
    ]

    json_files = [
        f for f in files if f.suffix.lower() == ".json"
    ]

    databases = [
        f for f in files
        if f.suffix.lower() in {".db", ".sqlite", ".sqlite3"}
    ]

    # =====================================
    # 1. PROJECT STRUCTURE
    # =====================================

    def structure():
        required = [
            "main.py",
            "config.py",
            "администрирование",
            "права_и_доступы",
            "внутренняя_кухня",
            "рабочие_команды",
            "развлекательные_команды"
        ]

        missing = [
            name for name in required
            if not (root / name).exists()
        ]

        if missing:
            raise AssertionError(
                "Отсутствуют: " + ", ".join(missing)
            )

        return (
            f"Файлов: {len(files)} · "
            f"Python: {len(python_files)} · "
            f"JSON: {len(json_files)} · "
            f"SQLite: {len(databases)}"
        )

    test("Структура проекта", structure)

    # =====================================
    # 2. PYTHON SYNTAX
    # =====================================

    syntax_errors = []

    def syntax():
        for path in python_files:
            try:
                source = path.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(path))
                compile(tree, str(path), "exec")

            except Exception as exc:
                syntax_errors.append(
                    f"{path.relative_to(root)}: "
                    f"{type(exc).__name__}: {exc}"
                )

        if syntax_errors:
            raise AssertionError(
                f"Ошибок: {len(syntax_errors)}; "
                + " | ".join(syntax_errors[:5])
            )

        return f"Проверено файлов: {len(python_files)}"

    test("Python: синтаксис и компиляция", syntax)

    # =====================================
    # 3. JSON
    # =====================================

    def json_check():
        errors = []

        for path in json_files:
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(
                    f"{path.relative_to(root)}: {type(exc).__name__}"
                )

        if errors:
            raise AssertionError("; ".join(errors[:8]))

        return f"Корректных JSON: {len(json_files)}"

    test("JSON: целостность", json_check)

    # =====================================
    # 4. SQLITE
    # =====================================

    def sqlite_check():
        if not databases:
            return "Базы данных проекта не обнаружены"

        errors = []
        checked = 0

        for path in databases:
            try:
                uri = path.resolve().as_uri() + "?mode=ro"

                with sqlite3.connect(
                    uri,
                    uri=True,
                    timeout=3
                ) as db:

                    db.execute("PRAGMA query_only=ON")

                    result = db.execute(
                        "PRAGMA quick_check"
                    ).fetchone()

                    if not result or result[0] != "ok":
                        raise RuntimeError(
                            str(result)
                        )

                checked += 1

            except Exception as exc:
                errors.append(
                    f"{path.name}: {type(exc).__name__}"
                )

        if errors:
            raise AssertionError("; ".join(errors[:8]))

        return f"Проверено баз: {checked}"

    test("SQLite: целостность", sqlite_check)

    # =====================================
    # 5. MODULE CONTRACTS
    # =====================================

    contracts = {
        "внутренняя_кухня.randomizer": [
            "choice", "sample", "remaining"
        ],
        "рабочие_команды.tiktok.downloader": [
            "download_video", "download_photos"
        ],
        "рабочие_команды.youtube": [
            "download_youtube"
        ],
        "развлекательные_команды.predictions": [
            "get_level"
        ],
        "развлекательные_команды.court": [
            "is_criminal_article", "random_article"
        ],
        "развлекательные_команды.pidor": [
            "claim_pidor_day", "register_pidor"
        ],
        "развлекательные_команды.reputation": [
            "get_rank", "get_overall_rank", "get_stats"
        ],
        "развлекательные_команды.treat": [
            "register_treat"
        ]
    }

    def check_contract(module_name, functions):
        module = sys.modules.get(module_name)

        if module is None:
            raise LookupError("Модуль не импортирован")

        missing = [
            name for name in functions
            if not callable(getattr(module, name, None))
        ]

        if missing:
            raise AssertionError(
                "Отсутствуют функции: " + ", ".join(missing)
            )

        return "Функции доступны: " + ", ".join(functions)

    for module_name, functions in contracts.items():
        test(
            "Контракт: " + module_name,
            lambda m=module_name, f=functions:
                check_contract(m, f)
        )

    # =====================================
    # 6. REPUTATION LOGIC
    # =====================================

    def reputation_test():
        module = sys.modules.get(
            "развлекательные_команды.reputation"
        )

        if module is None:
            raise LookupError("Reputation не загружен")

        get_rank = module.get_rank
        get_overall_rank = module.get_overall_rank

        assert get_rank(100) == module.RANKS[0][1]
        assert get_rank(0) == module.RANKS[6][1]
        assert get_rank(-1000) == module.RANKS[-1][1]

        assert get_overall_rank(10, 3) == get_rank(7)
        assert get_overall_rank(3, 10) == get_rank(-7)

        return "Проверены пороги рангов и общий баланс"

    test("Reputation: логика рангов", reputation_test)

    # =====================================
    # 7. COURT LOGIC
    # =====================================

    def court_test():
        module = sys.modules.get(
            "развлекательные_команды.court"
        )

        if module is None:
            raise LookupError("Court не загружен")

        check = module.is_criminal_article

        assert check({
            "number": 105,
            "title": "Проверочная статья"
        }) is True

        assert check({
            "number": 104,
            "title": "Проверочная статья"
        }) is False

        assert check({
            "number": 362,
            "title": "Проверочная статья"
        }) is False

        assert check({
            "number": 105,
            "title": "Статья утратила силу"
        }) is False

        assert check({
            "number": "не число",
            "title": "Проверка"
        }) is False

        return "Проверены границы и исключения"

    test("Court: классификация статей", court_test)

    # =====================================
    # 8. RANDOMIZER PURE LOGIC
    # =====================================

    def randomizer_test():
        module = sys.modules.get(
            "внутренняя_кухня.randomizer"
        )

        if module is None:
            raise LookupError("Randomizer не загружен")

        key = module._key

        first = key({"test": 1}, 0)
        second = key({"test": 1}, 0)
        third = key({"test": 1}, 1)

        assert first == second
        assert first != third

        return "Ключи детерминированы и индекс учитывается"

    test("Randomizer: внутренние ключи", randomizer_test)

    # =====================================
    # 9. TELETHON
    # =====================================

    def telegram_test():
        if client is None:
            raise RuntimeError("Telegram client недоступен")

        if not client.is_connected():
            raise ConnectionError("Telegram не подключён")

        handlers = client.list_event_handlers()

        return f"Соединение активно · обработчиков: {len(handlers)}"

    # Клиент передаётся при вызове команды.
    # Не выполняем сетевые запросы и не меняем обработчики.
    if client is not None:
        test("Telethon: соединение и обработчики", telegram_test)
    else:
        skip("Telethon", "Клиент не передан")

    # =====================================
    # 10. ASYNCIO
    # =====================================

    def asyncio_test():
        loop = asyncio.get_running_loop()
        current = asyncio.current_task()

        tasks = [
            task for task in asyncio.all_tasks(loop)
            if task is not current and not task.done()
        ]

        return f"Активных фоновых задач: {len(tasks)}"

    try:
        test("Asyncio: фоновые задачи", asyncio_test)
    except Exception:
        skip("Asyncio", "Цикл событий недоступен")

    # =====================================
    # 11. OWNER ACCESS
    # =====================================

    def owner_test():
        owner = _MAIN_NAMESPACE.get("OWNER_ID")

        if owner is None:
            raise RuntimeError("OWNER_ID пока не определён")

        return f"OWNER_ID определён: {owner}"

    test("Безопасность: OWNER_ID", owner_test)

    # =====================================
    # REPORT
    # =====================================

    counts = {
        status: sum(
            item["status"] == status
            for item in results
        )
        for status in ("ok", "warning", "error", "skip")
    }

    lines = [
        "╭━━━ 🧪 SELFTEST V2 ━━━╮",
        datetime.datetime.now().astimezone().strftime(
            "📅 %d.%m.%Y %H:%M:%S"
        ),
        "",
        "┏ 📋 РЕЗУЛЬТАТЫ"
    ]

    for item in results:
        icons = {
            "ok": "🟢",
            "warning": "🟡",
            "error": "🔴",
            "skip": "⚪"
        }

        lines.append(
            f"{icons[item['status']]} {item['name']}"
        )

        if item["details"]:
            lines.append("   " + item["details"][:350])

    lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        f"Всего проверок: {len(results)}",
        f"🟢 Успешно: {counts['ok']}",
        f"🟡 Предупреждений: {counts['warning']}",
        f"🔴 Ошибок: {counts['error']}",
        f"⚪ Пропущено: {counts['skip']}",
        "",
        (
            "🟢 SELFTEST ПРОЙДЕН"
            if counts["error"] == 0
            else "🔴 SELFTEST ОБНАРУЖИЛ ОШИБКИ"
        ),
        "━━━━━━━━━━━━━━━━━━━━",
        "ℹ️ Тесты не выполняют сетевые загрузки.",
        "ℹ️ Базы данных открываются только для чтения.",
        "ℹ️ Резервные копии исключены из проверки."
    ])

    return "\n".join(lines)


async def selftest_command(event):
    if not is_owner_event(event):
        return

    report = run_tests(client=event.client)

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
        await event.client.send_human_message(
            event.chat_id,
            chunk,
            reply_to=event.id if chunk == chunks[0] else None
        )


def register_selftest(add_handler, owner_check, main_namespace):
    globals().update(main_namespace)
    globals()["is_owner_event"] = owner_check
    globals()["_MAIN_NAMESPACE"] = main_namespace

    add_handler(
        selftest_command,
        events.NewMessage(
            incoming=True,
            outgoing=True,
            pattern=r"^/selftest(?:@\w+)?$"
        )
    )
