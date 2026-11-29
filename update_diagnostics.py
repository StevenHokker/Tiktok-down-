from pathlib import Path

p = Path("main.py")
s = p.read_text()

start_marker = "# DIAGNOSTICS_V1"
end_marker = "# END DIAGNOSTICS_V1"

start = s.find(start_marker)
end = s.find(end_marker, start)

if start == -1 or end == -1:
    raise SystemExit(
        "ОШИБКА: Не найден старый блок диагностики. "
        "Файл не изменён."
    )

end += len(end_marker)

new_block = r'''
# DIAGNOSTICS_V2

async def diagnostics_command(event):
    if not is_owner_event(event):
        return

    import ast
    import json
    import sys
    import platform
    import importlib.util
    import datetime
    import collections
    import sqlite3
    import asyncio
    import os
    import time
    import shutil
    import re

    root = Path(__file__).resolve().parent

    errors = 0
    warnings = 0
    passed = 0
    total = 0

    sections = []

    def section(name):
        sections.append(["", name])

    def check(ok, message, warning=False):
        nonlocal errors, warnings, passed, total

        total += 1

        if ok:
            passed += 1
            icon = "🟢"
        elif warning:
            warnings += 1
            icon = "🟡"
        else:
            errors += 1
            icon = "🔴"

        sections[-1].append(f"{icon} {message}")

    def add(message):
        sections[-1].append(message)

    def human_size(size):
        if size >= 1024 ** 3:
            return f"{size / 1024**3:.2f} GB"
        if size >= 1024 ** 2:
            return f"{size / 1024**2:.2f} MB"
        if size >= 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size} B"

    def file_size(path):
        try:
            return human_size(path.stat().st_size)
        except Exception:
            return "неизвестно"

    # =====================================
    # PROCESS
    # =====================================

    section("┏ ⚙️ ПРОЦЕСС")

    check(True, f"PID: {os.getpid()}")
    check(True, f"Python: {platform.python_version()}")
    check(True, f"ОС: {platform.system()} {platform.release()}")
    check(True, f"Архитектура: {platform.machine()}")

    check(
        sys.version_info >= (3, 10),
        f"Версия Python: {sys.version_info.major}.{sys.version_info.minor}"
    )

    try:
        version = importlib.metadata.version("Telethon")
        check(True, f"Telethon: {version}")
    except Exception:
        check(False, "Telethon: версия не определена")

    try:
        uptime = int(time.monotonic() - STATUS_STARTED)
        days, rem = divmod(uptime, 86400)
        hours, rem = divmod(rem, 3600)
        minutes, seconds = divmod(rem, 60)

        check(
            True,
            f"Аптайм: {days}д {hours}ч {minutes}м {seconds}с"
        )
    except Exception:
        check(False, "Не удалось определить аптайм", True)

    # =====================================
    # TELEGRAM
    # =====================================

    section("┏ 📡 TELEGRAM")

    connected = client.is_connected()
    check(connected, "Соединение с Telegram")

    try:
        me = await client.get_me()

        check(True, f"Аккаунт: {me.first_name}")
        check(
            OWNER_ID is not None and me.id == OWNER_ID,
            "ID владельца совпадает"
        )

        add(f"ID: {me.id}")
        add(f"Username: @{me.username}" if me.username else "Username отсутствует")

    except Exception as exc:
        check(False, f"Получение аккаунта: {type(exc).__name__}")

    try:
        session = client.session
        check(True, f"DC: {getattr(session, 'dc_id', '?')}")
        add(f"Сервер: {getattr(session, 'server_address', '?')}")
    except Exception:
        check(False, "Информация о сессии недоступна", True)

    # =====================================
    # PROJECT INVENTORY
    # =====================================

    section("┏ 📦 ИНВЕНТАРИЗАЦИЯ ПРОЕКТА")

    py_files = sorted(root.glob("*.py"))
    json_files = sorted(root.glob("*.json"))
    db_files = sorted(root.glob("*.db"))

    backups = sorted(
        f for f in root.iterdir()
        if f.is_file() and (
            ".bak" in f.name
            or ".backup" in f.name
            or ".before_" in f.name
        )
    )

    project_files = [
        f for f in root.iterdir()
        if f.is_file()
    ]

    project_size = sum(
        f.stat().st_size for f in project_files
    )

    check(True, f"Python-файлов: {len(py_files)}")
    check(True, f"JSON-файлов: {len(json_files)}")
    check(True, f"SQLite-баз: {len(db_files)}")
    check(True, f"Резервных копий: {len(backups)}")
    check(True, f"Общий размер: {human_size(project_size)}")

    empty_files = [
        f.name for f in project_files
        if f.stat().st_size == 0
    ]

    check(
        not empty_files,
        "Пустые файлы отсутствуют" if not empty_files
        else "Пустые файлы: " + ", ".join(empty_files)
    )

    for f in py_files:
        add(f"📄 {f.name} · {file_size(f)}")

    # =====================================
    # PYTHON STATIC ANALYSIS
    # =====================================

    section("┏ 🧩 АНАЛИЗ PYTHON-МОДУЛЕЙ")

    local_modules = {
        f.stem for f in py_files
    }

    syntax_errors = []
    missing_imports = []
    parsed_modules = 0

    for path in py_files:
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=path.name)
            compile(tree, str(path), "exec")

            parsed_modules += 1

            for node in ast.walk(tree):

                if isinstance(node, ast.Import):
                    names = [
                        alias.name.split(".")[0]
                        for alias in node.names
                    ]

                elif isinstance(node, ast.ImportFrom):
                    names = (
                        [node.module.split(".")[0]]
                        if node.module else []
                    )

                else:
                    continue

                for name in names:
                    if name in local_modules:
                        continue

                    try:
                        available = importlib.util.find_spec(name)
                    except (ImportError, ValueError, ModuleNotFoundError):
                        available = None

                    if available is None:
                        missing_imports.append(
                            f"{path.name}: {name}"
                        )

        except Exception as exc:
            syntax_errors.append(
                f"{path.name}: {type(exc).__name__}: {exc}"
            )

    check(
        not syntax_errors,
        f"Синтаксис: {parsed_modules}/{len(py_files)} файлов"
    )

    for item in syntax_errors[:10]:
        add("🔴 " + item)

    check(
        not missing_imports,
        "Внешние импорты доступны"
    )

    for item in missing_imports[:15]:
        add("🟡 Не найден импорт: " + item)

    if len(missing_imports) > 15:
        add(f"И ещё {len(missing_imports) - 15} импортов")

    add(
        "ℹ️ Проверка статическая: модули не запускались "
        "и побочные эффекты не выполнялись."
    )

    # =====================================
    # SQLITE
    # =====================================

    section("┏ 💾 ПРОВЕРКА SQLITE")

    db_total_records = 0
    db_total_tables = 0

    for path in db_files:

        try:
            uri = path.as_uri() + "?mode=ro"

            with sqlite3.connect(
                uri,
                uri=True,
                timeout=3
            ) as db:

                db.execute("PRAGMA query_only=ON")

                result = db.execute(
                    "PRAGMA quick_check"
                ).fetchone()[0]

                tables = db.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type='table'
                    ORDER BY name
                """).fetchall()

                table_records = 0

                for (table,) in tables:
                    safe = table.replace('"', '""')

                    count = db.execute(
                        f'SELECT COUNT(*) FROM "{safe}"'
                    ).fetchone()[0]

                    table_records += count

                foreign_errors = db.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()

            db_total_tables += len(tables)
            db_total_records += table_records

            check(
                result == "ok",
                f"{path.name}: {result}"
            )

            check(
                not foreign_errors,
                f"{path.name}: проверка внешних ключей",
                warning=True
            )

            add(
                f"  Таблиц: {len(tables)} · "
                f"Записей: {table_records} · "
                f"Размер: {file_size(path)}"
            )

        except Exception as exc:
            check(
                False,
                f"{path.name}: {type(exc).__name__}"
            )

    add(f"Всего таблиц: {db_total_tables}")
    add(f"Всего записей: {db_total_records}")

    # =====================================
    # JSON
    # =====================================

    section("┏ 📄 ПРОВЕРКА JSON")

    json_valid = 0

    for path in json_files:

        try:
            with path.open(
                "r",
                encoding="utf-8"
            ) as f:
                data = json.load(f)

            json_valid += 1

            if isinstance(data, dict):
                description = f"объект, ключей: {len(data)}"
            elif isinstance(data, list):
                description = f"список, элементов: {len(data)}"
            else:
                description = f"тип: {type(data).__name__}"

            check(
                True,
                f"{path.name}: корректен"
            )

            add(
                f"  {description} · {file_size(path)}"
            )

        except Exception as exc:
            check(
                False,
                f"{path.name}: {type(exc).__name__}"
            )

    # =====================================
    # RANDOMIZER
    # =====================================

    section("┏ 🎲 RANDOMIZER")

    try:
        import randomizer

        check(True, "Импорт randomizer")

        state = getattr(
            randomizer,
            "STATE_FILE",
            None
        )

        if state:
            state_path = Path(state)

            if not state_path.is_absolute():
                state_path = root / state_path

            check(
                state_path.is_file(),
                f"Файл состояния: {state_path.name}"
            )

            if state_path.is_file():
                add(f"Размер: {file_size(state_path)}")
        else:
            check(False, "STATE_FILE не определён")

        check(
            callable(getattr(randomizer, "choice", None)),
            "Функция choice доступна"
        )

    except Exception as exc:
        check(False, f"Randomizer: {type(exc).__name__}")

    # =====================================
    # EVENT HANDLERS
    # =====================================

    section("┏ ⚡ ОБРАБОТЧИКИ TELETHON")

    try:
        handlers = client.list_event_handlers()

        check(True, f"Всего обработчиков: {len(handlers)}")

        patterns = []

        for callback, builder in handlers:
            pattern = getattr(builder, "pattern", None)

            regex = getattr(
                pattern,
                "__self__",
                None
            )

            value = getattr(regex, "pattern", None)

            if value is None:
                value = getattr(pattern, "pattern", None)

            if value:
                patterns.append(str(value))

        duplicates = [
            pattern
            for pattern, count in collections.Counter(patterns).items()
            if count > 1
        ]

        check(
            not duplicates,
            "Дублирующихся regex-паттернов нет",
            warning=True
        )

        for pattern in duplicates[:10]:
            add("🟡 Дубликат: " + pattern[:120])

    except Exception as exc:
        check(False, f"Обработчики: {type(exc).__name__}")

    # =====================================
    # ASYNC TASKS
    # =====================================

    section("┏ 🔄 АСИНХРОННОСТЬ")

    try:
        tasks = asyncio.all_tasks()

        active_tasks = [
            task for task in tasks
            if not task.done()
        ]

        check(True, f"Активных задач: {len(active_tasks)}")

        for task in active_tasks[:12]:
            name = task.get_name()
            add(f"  • {name}")

        if len(active_tasks) > 12:
            add(f"  И ещё {len(active_tasks) - 12} задач")

        cancelled = sum(
            task.cancelled() for task in tasks
        )

        add(f"Отменённых задач: {cancelled}")

    except Exception as exc:
        check(False, f"Задачи: {type(exc).__name__}", True)

    # =====================================
    # SECURITY / WHITELIST
    # =====================================

    section("┏ 🛡 БЕЗОПАСНОСТЬ")

    check(
        OWNER_ID is not None,
        "OWNER_ID определён"
    )

    check(
        isinstance(ALLOWED_CHATS, set),
        "Белый список загружен в память"
    )

    add(f"Чатов в памяти: {len(ALLOWED_CHATS)}")
    add(f"Команд в реестре: {len(KNOWN_COMMANDS)}")

    try:
        whitelist_path = Path(WHITELIST_DB)

        with sqlite3.connect(
            whitelist_path.as_uri() + "?mode=ro",
            uri=True,
            timeout=3
        ) as db:

            stored_chats = {
                row[0] for row in
                db.execute(
                    "SELECT chat_id FROM allowed_chats"
                )
            }

        check(
            stored_chats == ALLOWED_CHATS,
            "База белого списка совпадает с памятью"
        )

        if stored_chats != ALLOWED_CHATS:
            add(
                f"В базе: {len(stored_chats)}, "
                f"в памяти: {len(ALLOWED_CHATS)}"
            )

    except Exception as exc:
        check(
            False,
            f"Проверка whitelist: {type(exc).__name__}"
        )

    # =====================================
    # MEMORY / DEVICE
    # =====================================

    section("┏ 🧠 РЕСУРСЫ ПРОЦЕССА")

    try:
        info = {}

        with open("/proc/self/status") as f:
            for line in f:
                if ":" in line:
                    key, value = line.split(":", 1)
                    info[key] = value.strip()

        check(True, f"Текущая ОЗУ: {info.get('VmRSS', '?')}")
        add(f"Пиковая ОЗУ: {info.get('VmHWM', '?')}")
        add(f"Потоки: {info.get('Threads', '?')}")

    except Exception:
        check(False, "Информация о процессе недоступна", True)

    try:
        with open("/proc/meminfo") as f:
            memory = {
                line.split(":")[0]: int(line.split()[1])
                for line in f if ":" in line
            }

        total_mem = memory["MemTotal"]
        available_mem = memory.get(
            "MemAvailable",
            memory.get("MemFree", 0)
        )

        used = 100 * (
            total_mem - available_mem
        ) / total_mem

        check(True, f"ОЗУ устройства: {used:.1f}% занято")
        add(f"Всего: {human_size(total_mem * 1024)}")
        add(f"Доступно: {human_size(available_mem * 1024)}")

    except Exception:
        check(False, "Системная память недоступна", True)

    # =====================================
    # DISK / BACKUPS
    # =====================================

    section("┏ 💽 ХРАНИЛИЩЕ И РЕЗЕРВЫ")

    try:
        disk = shutil.disk_usage(root)

        used = disk.used / disk.total * 100

        check(True, f"Диск: {used:.1f}% занято")
        add(f"Всего: {human_size(disk.total)}")
        add(f"Свободно: {human_size(disk.free)}")

    except Exception:
        check(False, "Данные диска недоступны", True)

    check(
        True,
        f"Найдено резервных копий: {len(backups)}"
    )

    for backup in backups[:10]:
        add(f"  • {backup.name} · {file_size(backup)}")

    if len(backups) > 10:
        add(f"  И ещё {len(backups) - 10} копий")

    # =====================================
    # BATTERY
    # =====================================

    section("┏ 🔋 АККУМУЛЯТОР")

    try:
        supplies = Path(
            "/sys/class/power_supply"
        )

        found = False

        if supplies.exists():
            for device in supplies.iterdir():
                capacity = device / "capacity"
                status = device / "status"

                if capacity.exists():
                    found = True

                    charge = capacity.read_text().strip()
                    state = (
                        status.read_text().strip()
                        if status.exists()
                        else "неизвестно"
                    )

                    check(True, f"Заряд: {charge}%")
                    add(f"Состояние: {state}")

        if not found:
            check(
                False,
                "Системный интерфейс батареи недоступен",
                True
            )

    except Exception:
        check(False, "Не удалось прочитать батарею", True)

    # =====================================
    # FINAL REPORT
    # =====================================

    lines = [
        "╭━━━ 🔬 DIAGNOSTICS V2 ━━━╮",
        "       ТЕХНИЧЕСКИЙ АУДИТ",
        "╰━━━━━━━━━━━━━━━━━━━━━━╯",
        f"🕒 {datetime.datetime.now().astimezone().strftime('%d.%m.%Y %H:%M:%S')}",
    ]

    for group in sections:
        lines.extend(group)

    lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "📊 ИТОГИ АУДИТА",
        f"Всего проверок: {total}",
        f"🟢 Успешно: {passed}",
        f"🟡 Предупреждений: {warnings}",
        f"🔴 Ошибок: {errors}",
        "",
    ])

    if errors:
        lines.append("🔴 ОБНАРУЖЕНЫ ПРОБЛЕМЫ")
    elif warnings:
        lines.append("🟡 ТРЕБУЕТСЯ ВНИМАНИЕ")
    else:
        lines.append("🟢 ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")

    lines.extend([
        "━━━━━━━━━━━━━━━━━━━━",
        "ℹ️ Диагностика не изменяет файлы и базы.",
        "ℹ️ Статическая проверка не заменяет тестирование функций.",
    ])

    report = "\n".join(lines)

    # Разбивка на сообщения Telegram
    while report:
        if len(report) <= 3500:
            await event.reply(report)
            break

        cut = report.rfind("\n", 0, 3500)

        if cut <= 0:
            cut = 3500

        await event.reply(report[:cut])
        report = report[cut:].lstrip("\n")


_original_add_event_handler(
    diagnostics_command,
    events.NewMessage(
        incoming=True,
        outgoing=True,
        pattern=r"^/diagnostics(?:@\w+)?$"
    )
)

# END DIAGNOSTICS_V2
'''

s = s[:start] + new_block + s[end:]

p.write_text(s)

print("✅ DIAGNOSTICS V2 установлена")
print("✅ Старая диагностика заменена")
print("✅ Добавлен статический анализ Python")
print("✅ Добавлена проверка импортов")
print("✅ Добавлена расширенная проверка SQLite")
print("✅ Добавлена проверка JSON")
print("✅ Добавлена проверка обработчиков")
print("✅ Добавлена проверка белого списка")
print("✅ Добавлена инвентаризация резервных копий")
print("✅ Добавлена диагностика ресурсов")
