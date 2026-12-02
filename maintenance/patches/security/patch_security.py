from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("администрирование/project_core/security.py")
source = path.read_text(encoding="utf-8")

start = source.find("def _check_access_structure(context, result):")
end = source.find("\ndef _check_secret_reporting", start)

if start < 0 or end < 0:
    raise SystemExit("ОШИБКА: границы функции не найдены")

helpers = r'''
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
'''

backup = path.with_name(
    path.name + ".bak_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)

shutil.copy2(path, backup)

updated = source[:start] + helpers + source[end:]
path.write_text(updated, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("SECURITY PATCH INSTALLED")
print("Backup:", backup)
print("File size:", path.stat().st_size)
print("Syntax: OK")
