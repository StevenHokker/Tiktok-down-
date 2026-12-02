from pathlib import Path
import shutil
import time
import py_compile

path = Path("развлекательные_команды/paradox.py")
text = path.read_text(encoding="utf-8")

def replace_once(old, new, label):
    global text
    count = text.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: найдено совпадений {count}, ожидалось 1. "
            "Исходный файл не изменён."
        )
    text = text.replace(old, new, 1)
    print(f"[OK] {label}")

# Резервная копия
backup = path.with_name(
    f"paradox.py.backup_{time.strftime('%Y%m%d_%H%M%S')}"
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

# Случайные слова
replace_once(
    'ROLES = ("Программист", "Архиватор", "Пилот")',
    'ROLES = ("Программист", "Архиватор", "Пилот")\n'
    'CIPHER_WORDS = ["ЗАПУСК", "ОРБИТА", "СИГНАЛ", "КОСМОС", "РАКЕТА", "ХРОНОС"]',
    "Список слов"
)

# Ожидание готовности
replace_once(
    '"stage": "programmer",',
    '"stage": "ready",\n                "ready_players": set(),',
    "Этап готовности"
)

replace_once(
    "На всё испытание — 15 секунд.",
    "На всё испытание — 30 секунд.",
    "Описание таймера математики"
)
replace_once(
    "На ответ будет 10 секунд.",
    "На ответ будет 20 секунд.",
    "Описание таймера Пилота"
)

replace_once(
    "                if not await send(user_id, text):",
    '                text += "\\n\\nКогда будешь готов, отправь: <code>/готов</code>"\n'
    "                if not await send(user_id, text):",
    "Инструкция готовности"
)

# Убираем немедленный запуск после /парадокс старт
start = text.index("            del LOBBIES[event.chat_id]")
end_marker = "            return\n\n        if event.chat_id in LOBBIES:"
end = text.index(end_marker, start) + len("            return")

text = (
    text[:start]
    + '            del LOBBIES[event.chat_id]\n\n'
      '            await send(\n'
      '                event.chat_id,\n'
      '                "🕒 <b>УЧАСТНИКИ СОБРАНЫ</b>\\n\\n"\n'
      '                "Каждый игрок должен подтвердить готовность командой /готов в личных сообщениях."\n'
      '            )\n'
      '            return'
    + text[end:]
)
print("[OK] Ожидание готовности вместо немедленного старта")

# Обработка /готов
replace_once(
    '        stage = game["stage"]\n',
    '''        stage = game["stage"]

        if message == "/готов" and stage == "ready":
            ready = game["ready_players"]

            if user_id in ready:
                await send(user_id, "✅ Ты уже подтвердил готовность.")
                return

            ready.add(user_id)
            await send(user_id, f"✅ Готовность подтверждена: {len(ready)}/3.")

            if len(ready) == 3:
                game["stage"] = "programmer"
                await send(
                    game["chat_id"],
                    "⚡ <b>ПАРАДОКС ЗАПУЩЕН!</b>\\n\\n"
                    "Все трое подтвердили готовность. Миссия начинается!"
                )

                programmer = get_player(game, "Программист")
                sent = await send(
                    programmer,
                    "💻 <b>ПЕРВОЕ ИСПЫТАНИЕ</b>\\n\\n"
                    + "\\n".join(
                        f"{i}) {task[0]}"
                        for i, task in enumerate(game["math_tasks"], 1)
                    )
                    + "\\n\\nНа решение пяти примеров — 30 секунд.\\n"
                    "Отправляй ответы по одному."
                )

                if not sent:
                    await finish(
                        game, False,
                        "Не удалось отправить первое задание Программисту."
                    )
                    return

                start_stage_timer(game, 30)

            return
''',
    "Обработчик /готов"
)

# Исправление списка математических заданий
replace_once(
    'if game["math_index"] < len(MATH_TASKS):',
    'if game["math_index"] < len(game["math_tasks"]):',
    "Проверка математических заданий"
)

# Случайное зашифрованное слово
replace_once(
    '            cipher = shift_text("ЗАПУСК", 3)\n            game["cipher"] = cipher',
    '            word = random.choice(CIPHER_WORDS)\n'
    '            game["cipher_word"] = word\n'
    '            cipher = shift_text(word, 3)\n'
    '            game["cipher"] = cipher',
    "Генерация случайного шифра"
)

# Время передачи шифра
replace_once(
    "У тебя ещё 5 секунд, чтобы передать его Архиватору:",
    "У тебя ещё 7 секунд, чтобы передать его Архиватору:",
    "Текст таймера передачи"
)
replace_once(
    "            start_stage_timer(game, 5)",
    "            start_stage_timer(game, 7)",
    "Таймер передачи"
)

# Алфавит для Архиватора
replace_once(
    '                f"<code>{game[\'cipher\']}</code>\\n\\n"\n'
    '                "Ключ: сдвиг на 3 буквы назад.\\n"',
    '                f"<code>{game[\'cipher\']}</code>\\n\\n"\n'
    '                f"Алфавит: <code>{ALPHABET}</code>\\n\\n"\n'
    '                "Ключ: сдвиг на 3 буквы назад.\\n"',
    "Полный алфавит"
)

# Проверка расшифровки
replace_once(
    '            if answer != "ЗАПУСК":',
    '            if answer != game["cipher_word"]:',
    "Проверка случайного слова"
)

# Передача инструкции Пилоту
replace_once(
    '"Архиватор передал команду: <b>ЗАПУСК</b>.\\n"',
    'f"Архиватор передал команду: <b>{game[\'cipher_word\']}</b>.\\n"',
    "Инструкция Пилоту"
)

# Таймер Пилота
replace_once(
    "У тебя 10 секунд. Введи цвета по порядку:",
    "У тебя 20 секунд. Введи цвета по порядку:",
    "Текст таймера Пилота"
)
replace_once(
    "        start_stage_timer(game, 10)",
    "        start_stage_timer(game, 20)",
    "Таймер Пилота"
)

# Сохраняем изменения только после всех успешных замен
path.write_text(text, encoding="utf-8")

# Проверяем синтаксис
py_compile.compile(str(path), doraise=True)

print("\nУСПЕХ: патч применён, синтаксис проверен.")
print(f"Резервная копия: {backup}")
