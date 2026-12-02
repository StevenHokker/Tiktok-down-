from pathlib import Path
import shutil
import time
import py_compile

path = Path("развлекательные_команды/paradox.py")
text = path.read_text(encoding="utf-8")

backup = path.with_name(
    f"paradox.py.backup_lobby_{time.strftime('%Y%m%d_%H%M%S')}"
)
shutil.copy2(path, backup)
print(f"[BACKUP] {backup}")

# Находим старый обработчик управления игрой
start_marker = '    @client.on(events.NewMessage(\n        outgoing=True,'
join_marker = (
    '    @client.on(events.NewMessage(\n'
    '        incoming=True,\n'
    '        pattern=r"^/войти$"'
)

start = text.index(start_marker)
end = text.index(join_marker, start)

new_control = '''    async def prepare_game(chat_id, lobby):
        old_game = GAMES.get(chat_id)

        if old_game and old_game["active"]:
            await send(chat_id, "❌ В этом чате уже идёт игра.")
            LOBBIES.pop(chat_id, None)
            return

        roles = list(ROLES)
        random.shuffle(roles)

        game = {
            "chat_id": chat_id,
            "players": {},
            "active": True,
            "stage": "ready",
            "ready_players": set(),
            "math_index": 0,
            "math_tasks": generate_math_tasks(),
            "timer_token": 0,
            "timer_task": None,
            "deadline": 0,
        }

        for player, role in zip(lobby["players"], roles):
            game["players"][player["id"]] = role

        GAMES[chat_id] = game

        for user_id, role in game["players"].items():
            if role == "Программист":
                role_text = (
                    "💻 <b>ТВОЯ РОЛЬ: ПРОГРАММИСТ</b>\\n\\n"
                    "Реши 5 математических примеров.\\n"
                    "На испытание — 30 секунд.\\n"
                    "Ответы отправляй командой:\\n"
                    "<code>/ответ число</code>"
                )
            elif role == "Архиватор":
                role_text = (
                    "📚 <b>ТВОЯ РОЛЬ: АРХИВАТОР</b>\\n\\n"
                    "Ожидай зашифрованное сообщение.\\n"
                    "Ключ: сдвиг на 3 буквы назад.\\n"
                    "На расшифровку — 20 секунд.\\n"
                    "Ответ: <code>/передать текст</code>"
                )
            else:
                role_text = (
                    "🚀 <b>ТВОЯ РОЛЬ: ПИЛОТ</b>\\n\\n"
                    "Ожидай инструкцию от Архиватора.\\n"
                    "Затем запомни последовательность цветов.\\n"
                    "На ответ будет 20 секунд."
                )

            role_text += (
                "\\n\\nКогда будешь готов, отправь: "
                "<code>/готов</code>"
            )

            if not await send(user_id, role_text):
                await finish(
                    game,
                    False,
                    "Не удалось связаться с одним из игроков."
                )
                LOBBIES.pop(chat_id, None)
                return

        LOBBIES.pop(chat_id, None)

        await send(
            chat_id,
            "🕒 <b>КОМАНДА СОБРАНА!</b>\\n\\n"
            "Роли распределены. Проверь личные сообщения.\\n"
            "Теперь каждый должен отправить /готов.\\n"
            "Игра начнётся после трёх подтверждений."
        )

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^/парадокс(?:@\\w+)?(?:\\s+(старт|стоп))?\\s*$"
    ))
    async def paradox_control(event):
        if not event.is_group:
            return

        command = event.pattern_match.group(1)

        if command == "стоп":
            LOBBIES.pop(event.chat_id, None)

            game = GAMES.get(event.chat_id)
            if game and game["active"]:
                await finish(
                    game, False,
                    "Организатор остановил игру."
                )

            await send(event.chat_id, "⏹ Игра остановлена.")
            return

        if command == "старт":
            old_game = GAMES.get(event.chat_id)

            if old_game and old_game["active"]:
                await send(event.chat_id, "❌ Игра уже идёт.")
                return

            if event.chat_id in LOBBIES:
                await send(event.chat_id, "❌ Набор уже открыт.")
                return

            LOBBIES[event.chat_id] = {
                "creator": event.sender_id,
                "players": []
            }

            await send(
                event.chat_id,
                "⏳ <b>НАБОР НА МИССИЮ «ПАРАДОКС» ОТКРЫТ!</b>\\n\\n"
                "Миссия: Станция Хронос.\\n"
                "Необходимы ровно 3 участника.\\n\\n"
                "Для участия отправь: <code>/войти</code>\\n"
                "Для отмены: <code>/парадокс стоп</code>"
            )
            return

        await send(
            event.chat_id,
            "Чтобы открыть набор участников, организатор должен написать "
            "<code>/парадокс старт</code>."
        )

'''

text = text[:start] + new_control + text[end:]

# После вступления третьего игрока автоматически распределяем роли
private_marker = (
    '    @client.on(events.NewMessage(\n'
    '        incoming=True,\n'
    '        func=lambda e: e.is_private'
)

if text.count(private_marker) != 1:
    raise RuntimeError("Не найден обработчик личных сообщений.")

idx = text.index(private_marker)

join_code = (
    '        if len(lobby["players"]) == 3:\n'
    '            await send(\n'
    '                event.chat_id,\n'
    '                "✅ Все три места заняты. Распределяю роли..."\n'
    '            )\n'
    '            await prepare_game(event.chat_id, lobby)\n\n'
)

text = text[:idx] + join_code + text[idx:]
print("[OK] Автоматический переход после третьего участника")

# Записываем файл и проверяем синтаксис
path.write_text(text, encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("[OK] /парадокс старт теперь открывает набор.")
print("[OK] Третий /войти запускает распределение ролей.")
print("[OK] После этого ожидаются три команды /готов.")
print("[OK] Синтаксис проверен.")
print(f"[BACKUP] {backup}")
