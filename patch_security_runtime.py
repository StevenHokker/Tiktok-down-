from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("администрирование/project_core/security.py")
source = path.read_text(encoding="utf-8")

if "def _runtime_command_map(client):" in source:
    raise SystemExit("Динамический анализатор уже установлен")

marker = "\ndef _extract_access_source_sets():"

runtime_function = r'''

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

    return commands, inspected, errors

'''

if marker not in source:
    raise SystemExit("Не найдено место для установки runtime-анализатора")

source = source.replace(
    marker,
    runtime_function + marker,
    1,
)

old_block = '''    static_commands, scan_errors = _static_command_map()

    _add(
        result, "Static command map",
        "warning" if scan_errors else "ok",
        f"Найдено команд: {len(static_commands)}; "
        f"ошибок чтения: {len(scan_errors)}",
        {"commands": sorted(static_commands), "errors": scan_errors[:20]},
    )

    registered = known | static_commands
'''

new_block = '''    static_commands, scan_errors = _static_command_map()

    _add(
        result, "Static command map",
        "warning" if scan_errors else "ok",
        f"Найдено команд: {len(static_commands)}; "
        f"ошибок чтения: {len(scan_errors)}",
        {"commands": sorted(static_commands), "errors": scan_errors[:20]},
    )

    client = (
        namespace.get("client")
        or _get(main_namespace, "client")
        or _get(context, "client")
    )

    runtime_commands, inspected_builders, runtime_errors = (
        _runtime_command_map(client)
    )

    if runtime_commands is None:
        _add(
            result,
            "Dynamic command map",
            "unavailable",
            "; ".join(runtime_errors),
        )
        runtime_commands = set()
    else:
        _add(
            result,
            "Dynamic command map",
            "warning" if runtime_errors else "ok",
            f"Обработчиков просмотрено: {inspected_builders}; "
            f"команд обнаружено: {len(runtime_commands)}; "
            f"ошибок: {len(runtime_errors)}",
            {
                "commands": sorted(runtime_commands),
                "errors": runtime_errors[:20],
            },
        )

    registered = known | static_commands | runtime_commands
'''

if old_block not in source:
    raise SystemExit(
        "Не найден ожидаемый блок Static command map. "
        "Файл не изменён."
    )

source = source.replace(old_block, new_block, 1)

backup = path.with_name(
    path.name + ".bak_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)

shutil.copy2(path, backup)
path.write_text(source, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("RUNTIME SECURITY PATCH INSTALLED")
print("Резервная копия:", backup)
print("Синтаксис: OK")
