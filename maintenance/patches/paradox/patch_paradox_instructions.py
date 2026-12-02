from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("развлекательные_команды/paradox.py")
text = path.read_text(encoding="utf-8")

start = '            if len(ready) == 3:\n'
end = '            return\n\n        if message == "/статус":'

if text.count(start) != 1 or text.count(end) != 1:
    raise RuntimeError("Не удалось однозначно найти блок готовности. Файл не изменён.")

backup = path.with_name(
    path.name + ".backup_instructions_" +
    datetime.now().strftime("%Y%m%d_%H%M%S")
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

new_block = '''            if len(ready) == 3:
                game["stage"] = "programmer"

                instructions = {
                    "Программист": (
                        "💻 <b>ТВОЁ ИСПЫТАНИЕ: ПРОГРАММИСТ</b>\\\\n\\\\n"
                        "Реши пять математических примеров.\\\\n"
                        "Отправляй каждый ответ отдельным сообщением.\\\\n\\\\n"
                        "Формат: <code>/ответ 25</code>\\\\n"
                        "После /ответ укажи только число.\\\\n"
                        "На выполнение — 30 секунд."
                    ),
                    "Архиватор": (
                        "📚 <b>ТВОЁ ИСПЫТАНИЕ: АРХИВАТОР</b>\\\\n\\\\n"
                        "Ты получишь зашифрованное слово и алфавит.\\\\n"
                        "Ключ: сдвиг на 3 буквы назад.\\\\n\\\\n"
                        "Передай расшифрованное слово командой:\\\\n"
                        "<code>/передать ОРБИТА</code>\\\\n"
                        "Вместо ОРБИТА введи найденное слово.\\\\n"
                        "На расшифровку — 20 секунд."
                    ),
                    "Пилот": (
                        "🚀 <b>ТВОЁ ИСПЫТАНИЕ: ПИЛОТ</b>\\\\n\\\\n"
                        "Тебе покажут последовательность из четырёх цветов.\\\\n"
                        "Запомни порядок и введи все четыре цвета.\\\\n\\\\n"
                        "Формат: <code>/цвета красный синий зелёный жёлтый</code>\\\\n"
                        "Цвета вводи через пробел, без запятых.\\\\n"
                        "Используй названия: красный, синий, зелёный, жёлтый.\\\\n"
                        "На ответ — 20 секунд."
                    ),
                }

                for player_id, player_role in game["players"].items():
                    sent = await send(
                        player_id,
                        "🚀 <b>МИССИЯ НАЧАЛАСЬ!</b>\\\\n\\\\n"
                        "Все три участника подтвердили готовность.\\\\n"
                        "Твоё испытание начинается сейчас.\\\\n\\\\n"
                        + instructions[player_role]
                    )
                    if not sent:
                        await finish(
                            game,
                            False,
                            "Не удалось отправить инструкцию одному из игроков."
                        )
                        return

                programmer = get_player(game, "Программист")
                sent = await send(
                    programmer,
                    "💻 <b>ПЕРВОЕ ИСПЫТАНИЕ</b>\\\\n\\\\n"
                    + "\\\\n".join(
                        f"{i}) {task[0]}"
                        for i, task in enumerate(game["math_tasks"], 1)
                    )
                    + "\\\\n\\\\nНа решение пяти примеров — 30 секунд.\\\\n"
                    "Отправляй ответы по одному командой /ответ число."
                )

                if not sent:
                    await finish(
                        game, False,
                        "Не удалось отправить первое задание Программисту."
                    )
                    return

                start_stage_timer(game, 30)
'''

new_text = text.replace(start, new_block, 1)
new_text = new_text.replace(end, '            return\n\n        if message == "/статус":', 1)

path.write_text(new_text, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("[OK] Личное уведомление о начале игры")
print("[OK] Инструкция Программисту")
print("[OK] Инструкция Архиватору")
print("[OK] Инструкция Пилоту")
print("[OK] Синтаксис проверен")
print("Патч успешно применён.")
