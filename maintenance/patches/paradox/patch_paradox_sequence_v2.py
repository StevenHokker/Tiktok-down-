from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("развлекательные_команды/paradox.py")
source = path.read_text(encoding="utf-8")
lines = source.splitlines(keepends=True)

# Находим блок инструкций и начало задания Программиста.
starts = [
    i for i, line in enumerate(lines)
    if line.strip() == "instructions = {"
]
ends = [
    i for i, line in enumerate(lines)
    if line.strip() == 'programmer = get_player(game, "Программист")'
]

if len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]:
    raise RuntimeError("Границы блока не найдены однозначно. Файл не изменён.")

# Находим переход к этапу Архиватора.
transitions = [
    i for i, line in enumerate(lines)
    if line.strip() == 'game["stage"] = "archivist"'
]

if len(transitions) != 1:
    raise RuntimeError("Переход к Архиватору не найден однозначно. Файл не изменён.")

backup = path.with_name(
    path.name + ".backup_sequence_v2_" +
    datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

# Убираем общие инструкции и рассылку всем игрокам.
indent = " " * 16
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

start = starts[0]
end = ends[0]
lines[start:end] = replacement

# После передачи шифра уведомляем Пилота.
transition = next(
    i for i, line in enumerate(lines)
    if line.strip() == 'game["stage"] = "archivist"'
)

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

lines[transition:transition] = pilot_notice

updated = "".join(lines)
path.write_text(updated, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("[OK] Убрана преждевременная рассылка заданий.")
print("[OK] Архиватор уведомляется о первом испытании.")
print("[OK] Пилот уведомляется о расшифровке.")
print("[OK] Проверка синтаксиса пройдена.")
print("Патч успешно применён.")
