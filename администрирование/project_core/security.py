import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

from .models import ComponentResult, CheckResult
from .config import PROJECT_ROOT


def _get(source, key, default=None):
    if isinstance(source, dict):
        return source.get(key, default)
    return getattr(source, key, default)


def _add(result, name, status, details="", metadata=None):
    result.checks.append(
        CheckResult(
            name=name,
            status=status,
            details=details,
            metadata=metadata or {},
        )
    )


def _read_only_db(path, table):
    path = Path(path)

    if not path.is_file():
        return False, "Файл базы отсутствует"

    try:
        uri = path.resolve().as_uri() + "?mode=ro"

        with sqlite3.connect(uri, uri=True, timeout=3) as db:
            row = db.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name=?",
                (table,),
            ).fetchone()

        return row is not None, (
            "Таблица найдена" if row else "Таблица отсутствует"
        )

    except Exception as exc:
        return False, type(exc).__name__


def _test_owner_fail_closed(namespace):
    import types

    checker = namespace.get("is_owner_event")

    if not callable(checker):
        return None, "Проверка владельца недоступна"

    try:
        # Создаём отдельное пространство имён функции.
        # Оригинальная функция и её глобальные переменные не меняются.
        isolated_globals = dict(checker.__globals__)
        isolated_globals["OWNER_ID"] = None

        isolated_checker = types.FunctionType(
            checker.__code__,
            isolated_globals,
            name=checker.__name__,
            argdefs=checker.__defaults__,
            closure=checker.__closure__,
        )

        event = SimpleNamespace(
            out=False,
            sender_id=None,
        )

        result = bool(isolated_checker(event))

        if result:
            return False, (
                "Проверка владельца разрешает событие "
                "при неопределённом OWNER_ID"
            )

        return True, "При неопределённом OWNER_ID доступ закрыт"

    except Exception as exc:
        return False, type(exc).__name__

def _check_owner(context, result):
    namespace = _get(context, "main_namespace", {})

    if not isinstance(namespace, dict):
        namespace = {}

    owner_id = _get(context, "OWNER_ID")

    if owner_id is None:
        owner_id = namespace.get("OWNER_ID")

    if owner_id is None:
        _add(
            result,
            "Owner identity",
            "unavailable",
            "OWNER_ID отсутствует",
        )
    elif isinstance(owner_id, int) and owner_id > 0:
        _add(
            result,
            "Owner identity",
            "ok",
            "OWNER_ID определён",
        )
    else:
        _add(
            result,
            "Owner identity",
            "error",
            "OWNER_ID имеет некорректный формат",
        )

    client = _get(context, "client")
    client_id = _get(context, "client_id")

    if client_id is None and client is not None:
        client_id = getattr(client, "_self_id", None)

    if owner_id is not None and client_id is not None:
        matches = owner_id == client_id

        _add(
            result,
            "Owner/account consistency",
            "ok" if matches else "error",
            "ID совпадают" if matches else "ID не совпадают",
        )
    else:
        _add(
            result,
            "Owner/account consistency",
            "unavailable",
            "Недостаточно данных для сравнения ID",
        )

    passed, details = _test_owner_fail_closed(namespace)

    if passed is None:
        status = "unavailable"
    else:
        status = "ok" if passed else "error"

    _add(
        result,
        "Owner fail-closed behavior",
        status,
        details,
    )



def _resolve_db_path(namespace, key, filename):
    value = namespace.get(key)

    if value:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = Path(PROJECT_ROOT) / candidate
        if candidate.is_file():
            return candidate

    return Path(PROJECT_ROOT) / filename


def _db_snapshot(path, table, required_columns):
    path = Path(path)

    if not path.is_file():
        return False, "Файл базы отсутствует", []

    try:
        uri = path.resolve().as_uri() + "?mode=ro"

        with sqlite3.connect(uri, uri=True, timeout=3) as db:
            check = db.execute("PRAGMA quick_check").fetchone()

            if not check or check[0] != "ok":
                return False, "SQLite quick_check не пройден", []

            columns = {
                row[1] for row in db.execute(
                    f"PRAGMA table_info({table})"
                )
            }

            missing = set(required_columns) - columns
            if missing:
                return False, (
                    "Отсутствуют столбцы: " + ", ".join(sorted(missing))
                ), []

            selected = ", ".join(required_columns)
            rows = db.execute(
                f"SELECT {selected} FROM {table}"
            ).fetchall()

        return True, f"Структура корректна; записей: {len(rows)}", rows

    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}", []


def _extract_pattern_commands(pattern):
    import re

    if not isinstance(pattern, str):
        return set()

    return {
        "/" + item.lower()
        for item in re.findall(
            r"(?<![A-Za-zА-Яа-яЁё0-9_])/"
            r"([A-Za-zА-Яа-яЁё0-9_]+)",
            pattern,
        )
    }


def _static_command_map():
    import ast

    root = Path(PROJECT_ROOT)
    found = set()
    errors = []

    excluded = {
        ".git", ".venv", "venv", "__pycache__",
        "backup", "backups",
    }

    for file in root.rglob("*.py"):
        relative = file.relative_to(root)

        if any(part in excluded for part in relative.parts):
            continue

        name = file.name.lower()
        if (
            ".before_" in name
            or ".backup" in name
            or name.startswith(("patch_", "fix_"))
        ):
            continue

        try:
            tree = ast.parse(
                file.read_text(encoding="utf-8"),
                filename=str(file),
            )

            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue

                if not (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "NewMessage"
                ):
                    continue

                for keyword in node.keywords:
                    if (
                        keyword.arg == "pattern"
                        and isinstance(keyword.value, ast.Constant)
                    ):
                        found.update(
                            _extract_pattern_commands(keyword.value.value)
                        )

        except Exception as exc:
            errors.append(f"{relative}: {type(exc).__name__}")

    return found, errors



def _runtime_command_map(client):
    """
    Читает зарегистрированные обработчики Telethon.
    Ничего не регистрирует и не изменяет.
    """
    if client is None:
        return None, 0, ["Telegram client недоступен"]

    builders = getattr(client, "_event_builders", None)

    if builders is None:
        return None, 0, ["У клиента отсутствует _event_builders"]

    commands = set()
    errors = []
    inspected = 0

    try:
        for entry in builders:
            builder = entry

            # В Telethon записи обычно представлены парой:
            # (event_builder, callback).
            if isinstance(entry, (tuple, list)) and entry:
                builder = entry[0]

            inspected += 1

            try:
                pattern = getattr(builder, "pattern", None)

                # Telethon может хранить скомпилированный regex.
                if hasattr(pattern, "pattern"):
                    pattern = pattern.pattern

                commands.update(
                    _extract_pattern_commands(pattern)
                )

            except Exception as exc:
                errors.append(
                    f"{type(builder).__name__}: {type(exc).__name__}"
                )

    except Exception as exc:
        errors.append(
            f"Ошибка обхода обработчиков: {type(exc).__name__}"
        )

    return commands, inspected, errors


def _extract_access_source_sets():
    import ast

    file = (
        Path(PROJECT_ROOT)
        / "права_и_доступы"
        / "access_control.py"
    )

    if not file.is_file():
        return {}, "access_control.py не найден"

    try:
        tree = ast.parse(file.read_text(encoding="utf-8"))
        embedded = None

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id == "SOURCE"
                    ):
                        embedded = ast.literal_eval(node.value)

        if not isinstance(embedded, str):
            return {}, "Встроенный SOURCE не найден"

        inner = ast.parse(embedded)
        result = {}

        for node in ast.walk(inner):
            if not isinstance(node, ast.Assign):
                continue

            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id in (
                        "KNOWN_COMMANDS",
                        "RESTRICTED_COMMANDS",
                    )
                ):
                    value = ast.literal_eval(node.value)
                    if isinstance(value, (set, list, tuple)):
                        result[target.id] = {
                            str(item).lower() for item in value
                        }

        return result, "Встроенный SOURCE прочитан"

    except Exception as exc:
        return {}, f"{type(exc).__name__}: {exc}"



def _resolve_db_path(namespace, key, filename):
    value = namespace.get(key)

    if value:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = Path(PROJECT_ROOT) / candidate
        if candidate.is_file():
            return candidate

    return Path(PROJECT_ROOT) / filename


def _db_snapshot(path, table, required_columns):
    path = Path(path)

    if not path.is_file():
        return False, "Файл базы отсутствует", []

    try:
        uri = path.resolve().as_uri() + "?mode=ro"

        with sqlite3.connect(uri, uri=True, timeout=3) as db:
            check = db.execute("PRAGMA quick_check").fetchone()

            if not check or check[0] != "ok":
                return False, "SQLite quick_check не пройден", []

            columns = {
                row[1] for row in db.execute(
                    f"PRAGMA table_info({table})"
                )
            }

            missing = set(required_columns) - columns
            if missing:
                return False, (
                    "Отсутствуют столбцы: " + ", ".join(sorted(missing))
                ), []

            selected = ", ".join(required_columns)
            rows = db.execute(
                f"SELECT {selected} FROM {table}"
            ).fetchall()

        return True, f"Структура корректна; записей: {len(rows)}", rows

    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}", []


def _extract_pattern_commands(pattern):
    import re

    if not isinstance(pattern, str):
        return set()

    return {
        "/" + item.lower()
        for item in re.findall(
            r"(?<![A-Za-zА-Яа-яЁё0-9_])/"
            r"([A-Za-zА-Яа-яЁё0-9_]+)",
            pattern,
        )
    }


def _static_command_map():
    import ast

    root = Path(PROJECT_ROOT)
    found = set()
    errors = []

    excluded = {
        ".git", ".venv", "venv", "__pycache__",
        "backup", "backups",
    }

    for file in root.rglob("*.py"):
        relative = file.relative_to(root)

        if any(part in excluded for part in relative.parts):
            continue

        name = file.name.lower()
        if (
            ".before_" in name
            or ".backup" in name
            or name.startswith(("patch_", "fix_"))
        ):
            continue

        try:
            tree = ast.parse(
                file.read_text(encoding="utf-8"),
                filename=str(file),
            )

            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue

                if not (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "NewMessage"
                ):
                    continue

                for keyword in node.keywords:
                    if (
                        keyword.arg == "pattern"
                        and isinstance(keyword.value, ast.Constant)
                    ):
                        found.update(
                            _extract_pattern_commands(keyword.value.value)
                        )

        except Exception as exc:
            errors.append(f"{relative}: {type(exc).__name__}")

    return found, errors


def _extract_access_source_sets():
    import ast

    file = (
        Path(PROJECT_ROOT)
        / "права_и_доступы"
        / "access_control.py"
    )

    if not file.is_file():
        return {}, "access_control.py не найден"

    try:
        tree = ast.parse(file.read_text(encoding="utf-8"))
        embedded = None

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id == "SOURCE"
                    ):
                        embedded = ast.literal_eval(node.value)

        if not isinstance(embedded, str):
            return {}, "Встроенный SOURCE не найден"

        inner = ast.parse(embedded)
        result = {}

        for node in ast.walk(inner):
            if not isinstance(node, ast.Assign):
                continue

            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id in (
                        "KNOWN_COMMANDS",
                        "RESTRICTED_COMMANDS",
                    )
                ):
                    value = ast.literal_eval(node.value)
                    if isinstance(value, (set, list, tuple)):
                        result[target.id] = {
                            str(item).lower() for item in value
                        }

        return result, "Встроенный SOURCE прочитан"

    except Exception as exc:
        return {}, f"{type(exc).__name__}: {exc}"


def _check_access_structure(context, result):
    namespace = _get(context, "access_runtime", {})

    if not isinstance(namespace, dict):
        namespace = {}

    main_namespace = _get(context, "main_namespace", {})

    if isinstance(main_namespace, dict):
        for key in (
            "ALLOWED_CHATS", "KNOWN_COMMANDS",
            "RESTRICTED_COMMANDS", "WHITELIST_DB",
            "COMMAND_RIGHTS_DB",
        ):
            if key not in namespace and key in main_namespace:
                namespace[key] = main_namespace[key]

    source_sets, source_details = _extract_access_source_sets()

    restricted = namespace.get(
        "RESTRICTED_COMMANDS",
        source_sets.get("RESTRICTED_COMMANDS"),
    )
    known = namespace.get(
        "KNOWN_COMMANDS",
        source_sets.get("KNOWN_COMMANDS"),
    )
    allowed = namespace.get("ALLOWED_CHATS")

    if isinstance(restricted, (set, list, tuple)):
        _add(result, "Restricted commands", "ok",
             f"Ограниченных команд: {len(restricted)}")
    else:
        _add(result, "Restricted commands", "unavailable",
             "Список ограниченных команд недоступен")

    if isinstance(known, (set, list, tuple)):
        known = {str(item).lower() for item in known}
        _add(result, "Known commands", "ok",
             f"Известных команд: {len(known)}")
    else:
        known = set()
        _add(result, "Known commands", "unavailable",
             "Список команд недоступен")

    if isinstance(allowed, (set, list, tuple)):
        allowed_ids = {int(item) for item in allowed}
        _add(result, "Whitelist memory", "ok",
             f"Разрешённых чатов: {len(allowed_ids)}")
    else:
        allowed_ids = None
        _add(result, "Whitelist memory", "unavailable",
             "Список чатов недоступен в переданном контексте")

    whitelist_path = _resolve_db_path(
        namespace, "WHITELIST_DB", "whitelist.db"
    )
    rights_path = _resolve_db_path(
        namespace, "COMMAND_RIGHTS_DB", "command_rights.db"
    )

    whitelist_ok, details, whitelist_rows = _db_snapshot(
        whitelist_path, "allowed_chats", ("chat_id", "added_at")
    )

    _add(result, "Whitelist database",
         "ok" if whitelist_ok else "error",
         f"{details}; путь: {whitelist_path}")

    if whitelist_ok and allowed_ids is not None:
        db_ids = {int(row[0]) for row in whitelist_rows}

        if db_ids == allowed_ids:
            _add(result, "Whitelist consistency", "ok",
                 "Память и SQLite содержат одинаковые ID чатов")
        else:
            _add(
                result, "Whitelist consistency", "warning",
                f"Только в памяти: {sorted(allowed_ids - db_ids)}; "
                f"только в базе: {sorted(db_ids - allowed_ids)}",
            )

    rights_ok, details, rights_rows = _db_snapshot(
        rights_path, "command_rights",
        ("chat_id", "command", "mode")
    )

    _add(result, "Command rights database",
         "ok" if rights_ok else "error",
         f"{details}; путь: {rights_path}")

    rights_commands = set()

    if rights_ok:
        invalid = []
        duplicates = set()
        seen = set()

        for chat_id, command, mode in rights_rows:
            command = str(command).strip().lower()
            mode = str(mode).strip().lower()
            pair = (int(chat_id), command)

            if not command.startswith("/"):
                invalid.append(f"{chat_id}: некорректная команда {command!r}")

            if mode not in ("allow", "deny"):
                invalid.append(f"{chat_id}: некорректный режим {mode!r}")

            if pair in seen:
                duplicates.add(pair)

            seen.add(pair)
            rights_commands.add(command)

        if invalid or duplicates:
            _add(
                result, "Command rights validation", "warning",
                f"Ошибки: {invalid}; дубликаты: {sorted(duplicates)}",
            )
        else:
            _add(result, "Command rights validation", "ok",
                 f"Проверено записей: {len(rights_rows)}")

    static_commands, scan_errors = _static_command_map()

    _add(
        result, "Static command map",
        "warning" if scan_errors else "ok",
        f"Найдено команд: {len(static_commands)}; "
        f"ошибок чтения: {len(scan_errors)}",
        {"commands": sorted(static_commands), "errors": scan_errors[:20]},
    )

    registered = known | static_commands

    if rights_ok:
        unregistered = rights_commands - registered

        if unregistered:
            _add(
                result, "Rights-to-registration", "warning",
                "Регистрация команд не обнаружена: "
                f"{sorted(unregistered)}",
            )
        else:
            _add(
                result, "Rights-to-registration", "ok",
                "Все команды из базы прав обнаружены",
            )

    _add(
        result, "Access source",
        "ok" if source_sets else "warning",
        source_details,
    )

def _check_secret_reporting(result):
    sensitive_names = {
        "api_hash",
        "bot_token",
        "password",
        "session_string",
        "auth_key",
        "secret",
    }

    report = result.to_dict()

    found = []

    def inspect(value, prefix=""):
        if isinstance(value, dict):
            for key, item in value.items():
                key_text = str(key).lower()

                if any(secret in key_text for secret in sensitive_names):
                    found.append(prefix + str(key))
                else:
                    inspect(item, prefix + str(key) + ".")

        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                inspect(item, prefix + str(index) + ".")

    inspect(report)

    _add(
        result,
        "Secret-safe reporting",
        "error" if found else "ok",
        (
            "Обнаружены чувствительные поля в отчёте"
            if found else
            "Чувствительные поля в отчёте отсутствуют"
        ),
        {"sensitive_fields": found},
    )


def run_security(context=None):
    started = time.monotonic()

    result = ComponentResult(component="security")

    try:
        _check_owner(context or {}, result)
        _check_access_structure(context or {}, result)
        _check_secret_reporting(result)

    except Exception as exc:
        result.errors.append(
            f"{type(exc).__name__}: {exc}"
        )

    statuses = [check.status for check in result.checks]

    if result.errors or "error" in statuses:
        result.status = "error"
    elif "warning" in statuses:
        result.status = "warning"
    elif "unavailable" in statuses:
        result.status = "unavailable"
    else:
        result.status = "ok"

    result.duration = time.monotonic() - started

    return result
