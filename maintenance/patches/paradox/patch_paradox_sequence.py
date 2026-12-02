from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("развлекательные_команды/paradox.py")
source = path.read_text(encoding="utf-8")

start = '                    instructions = {'
end = '                    programmer = get_player(game, "Программист")'

if source.count(start) != 1 or source.count(end) != 1:
    raise RuntimeError("Не удалось однозначно определить блок инструкций. Файл не изменён.")

backup = path.with_name(
    path.name + ".backup_sequence_" +
    datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

# Убираем общую рассылку заданий и заменяем её уведомлением Архиватору.
left = source.index(start)
right = source.index(end, left)

replacement = '''                    archivist = get_player(game, "Архиватор")
                    await send(
                        archivist,
                        "⏳ <b>ОЖИДАНИЕ</b>\\n\\n"
                        "Программист проходит первое испытание. "
                        "Как только он решит примеры, ты получишь зашифрованное сообщение."
                    )

'''

source = source[:left] + replacement + source[right:]

# Когда Программист передаёт шифр, уведомляем Пилота.
lines = source.splitlines(keepends=True)
stage_index = [
    i for i, line in enumerate(lines)
    if line.strip() == 'game["stage"] = "archivist"'
]

if len(stage_index) != 1:
    raise RuntimeError("Не удалось найти единственный переход к этапу Архиватора.")

i = stage_index[0]
indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]

pilot_notice = [
    indent + 'pilot = get_player(game, "Пилот")\n',
    indent + 'await send(\n',
    indent + '    pilot,\n',
    indent + '    "⏳ <b>ОЖИДАНИЕ</b>\\n\\n"\n',
    indent + '    "Архиватор получил сообщение и сейчас его расшифровывает. "\n',
    indent + '    "Когда он закончит, ты получишь своё испытание."\n',
    indent + ')\n',
    '\n',
]

lines[i:i] = pilot_notice
source = "".join(lines)

path.write_text(source, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("[OK] Убрана преждевременная рассылка заданий.")
print("[OK] Архиватор получает уведомление при старте.")
print("[OK] Пилот получает уведомление во время расшифровки.")
print("[OK] Задания выдаются последовательно.")
print("[OK] Синтаксис Python проверен.")
print("Патч успешно применён.")
