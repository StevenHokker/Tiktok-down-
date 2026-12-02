from pathlib import Path
from datetime import datetime
import py_compile
import shutil
import sys

path = Path("развлекательные_команды/paradox.py")
source = path.read_text(encoding="utf-8")

backup = path.with_name(
    path.name + ".backup_auto_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

try:
    # 1. Автоматическая передача от Программиста Архиватору.
    marker = 'game["stage"] = "programmer_transfer"'
    start = source.index(marker)
    start = source.rfind("\n", 0, start) + 1

    comment = "# ЭТАП 2: АРХИВАТОР"
    end_pos = source.index(comment, start)
    end = source.rfind("\n", 0, end_pos) + 1

    indent = source[start:source.index("game", start)]
    inner = indent + "    "

    automatic_transfer = (
        f'{indent}game["stage"] = "archivist"\n'
        f'{indent}archivist = get_player(game, "Архиватор")\n'
        f'{indent}await send(\n'
        f'{inner}archivist,\n'
        f'{inner}"📡 <b>ШИФР ПОЛУЧЕН АВТОМАТИЧЕСКИ</b>\\n\\n"\n'
        f'{inner}f"<code>{{game[\'cipher\']}}</code>\\n\\n"\n'
        f'{inner}f"Алфавит: <code>{{ALPHABET}}</code>\\n\\n"\n'
        f'{inner}"Ключ: сдвиг на 3 буквы назад.\\n"\n'
        f'{inner}"Расшифруй слово и отправь его обычным сообщением.\\n"\n'
        f'{inner}"Бот автоматически передаст результат Пилоту."\n'
        f'{indent})\n'
        f'{indent}pilot = get_player(game, "Пилот")\n'
        f'{indent}await send(\n'
        f'{inner}pilot,\n'
        f'{inner}"⏳ <b>ОЖИДАНИЕ</b>\\n\\n"\n'
        f'{inner}"Программист завершил свою часть. "\n'
        f'{inner}"Архиватор сейчас расшифровывает сообщение. "\n'
        f'{inner}"После этого автоматически начнётся твоё испытание."\n'
        f'{indent})\n'
        f'{indent}start_stage_timer(game, 30)\n'
        f'{indent}await send(user_id, "✅ Шифр автоматически отправлен Архиватору.")\n'
        f'{indent}return\n\n'
    )

    source = source[:start] + automatic_transfer + source[end:]
    print("[OK] Автоматическая передача Программист → Архиватор")

    # 2. Архиватор может отправить просто расшифрованное слово.
    lines = source.splitlines(keepends=True)
    found = False

    for i, line in enumerate(lines):
        if line.strip() == 'if not message.startswith("/передать "):':
            indent = line[:len(line) - len(line.lstrip())]
            lines[i:i+3] = [
                indent + 'answer = message.strip().upper()\n',
                indent + 'if answer.startswith("/ПЕРЕДАТЬ "):\n',
                indent + '    answer = answer[len("/ПЕРЕДАТЬ "):].strip()\n',
                indent + 'elif answer.startswith("/ОТВЕТ "):\n',
                indent + '    answer = answer[len("/ОТВЕТ "):].strip()\n',
            ]
            found = True
            break

    if not found:
        raise RuntimeError("Не найден старый обработчик передачи Архиватора")

    source = "".join(lines)
    print("[OK] Архиватор отправляет расшифровку обычным сообщением")

    # 3. Уточняем сообщение об автоматической передаче Пилоту.
    source = source.replace(
        "await send(user_id, \"✅ Инструкция передана Пилоту.\")",
        "await send(user_id, \"✅ Расшифровка принята. Бот автоматически передал её Пилоту.\")"
    )

    path.write_text(source, encoding="utf-8")
    py_compile.compile(str(path), doraise=True)
    print("[OK] Синтаксис Python проверен")
    print("\nУСПЕХ: автоматическая передача настроена.")

except Exception as error:
    shutil.copy2(backup, path)
    print(f"\n[ОШИБКА] {error}")
    print("[ВНИМАНИЕ] Исходный файл восстановлен из резервной копии.")
    sys.exit(1)
