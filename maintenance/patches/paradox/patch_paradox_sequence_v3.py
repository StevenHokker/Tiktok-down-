from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("развлекательные_команды/paradox.py")
source = path.read_text(encoding="utf-8")
lines = source.splitlines(keepends=True)

starts = [i for i, x in enumerate(lines) if x.strip() == "instructions = {"]
ends = [i for i, x in enumerate(lines)
        if x.strip() == 'programmer = get_player(game, "Программист")']
transitions = [i for i, x in enumerate(lines)
               if x.strip() == 'game["stage"] = "archivist"']

if len(starts) != 1 or len(ends) != 1 or len(transitions) != 1:
    raise RuntimeError("Структура файла отличается. Ничего не изменено.")

backup = path.with_name(
    path.name + ".backup_sequence_v3_" +
    datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)
print("[BACKUP]", backup)

# Убираем рассылку заданий всем игрокам.
i, j = starts[0], ends[0]
indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]

replacement = [
    indent + 'archivist = get_player(game, "Архиватор")\n',
    indent + 'await send(\n',
    indent + '    archivist,\n',
    indent + '    "⏳ <b>ОЖИДАНИЕ</b>\\n\\n"\n',
    indent + '    "Программист проходит первое испытание. "\n',
    indent + '    "После решения примеров ты получишь зашифрованное сообщение."\n',
    indent + ')\n',
    '\n',
]
lines[i:j] = replacement

# Находим переход после изменения списка строк.
transition = next(
    i for i, x in enumerate(lines)
    if x.strip() == 'game["stage"] = "archivist"'
)
indent = lines[transition][:len(lines[transition]) - len(lines[transition].lstrip())]

pilot_notice = [
    indent + 'pilot = get_player(game, "Пилот")\n',
    indent + 'await send(\n',
    indent + '    pilot,\n',
    indent + '    "⏳ <b>ОЖИДАНИЕ</b>\\n\\n"\n',
    indent + '    "Архиватор получил сообщение и сейчас его расшифровывает. "\n',
    indent + '    "Когда он закончит, начнётся твоё испытание."\n',
    indent + ')\n',
    '\n',
]
lines[transition + 1:transition + 1] = pilot_notice

path.write_text("".join(lines), encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("[OK] Убрана преждевременная рассылка заданий.")
print("[OK] Архиватор получает уведомление при старте.")
print("[OK] Пилот получает уведомление при начале расшифровки.")
print("[OK] Синтаксис проверен.")
