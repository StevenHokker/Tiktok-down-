import asyncio
import random
import time

from telethon import events


LOBBIES = {}
GAMES = {}

ROLES = ("Программист", "Архиватор", "Пилот")
CIPHER_WORDS = ["ЗАПУСК", "ОРБИТА", "СИГНАЛ", "КОСМОС", "РАКЕТА", "ХРОНОС"]

COLORS = {
    "красный": "🔴",
    "синий": "🔵",
    "зелёный": "🟢",
    "жёлтый": "🟡",
}

def generate_math_tasks():
    tasks = []

    a, b = random.randint(1, 20), random.randint(1, 20)
    tasks.append((f"{a} + {b}", a + b))

    a, b = random.randint(1, 20), random.randint(1, 20)
    tasks.append((f"{max(a, b)} - {min(a, b)}", abs(a - b)))

    a, b = random.randint(1, 5), random.randint(1, 5)
    tasks.append((f"{a} × {b}", a * b))

    divisor = random.randint(2, 5)
    quotient = random.randint(2, 10)
    tasks.append((f"{divisor * quotient} ÷ {divisor}", quotient))

    operation = random.choice(["+", "-", "×"])
    if operation == "+":
        a, b = random.randint(1, 20), random.randint(1, 20)
        tasks.append((f"{a} + {b}", a + b))
    elif operation == "-":
        a, b = random.randint(1, 20), random.randint(1, 20)
        tasks.append((f"{max(a, b)} - {min(a, b)}", abs(a - b)))
    else:
        a, b = random.randint(1, 5), random.randint(1, 5)
        tasks.append((f"{a} × {b}", a * b))

    random.shuffle(tasks)
    return tasks

ALPHABET = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"


def is_active_player(user_id):
    if user_id is None:
        return False

    return any(
        game.get("active") and user_id in game.get("players", {})
        for game in GAMES.values()
    )


def shift_text(text, shift):
    result = ""

    for char in text.upper():
        if char in ALPHABET:
            index = ALPHABET.index(char)
            result += ALPHABET[(index + shift) % len(ALPHABET)]
        else:
            result += char

    return result


def get_player(game, role):
    return next(
        (uid for uid, player_role in game["players"].items()
         if player_role == role),
        None
    )


def register_paradox(client):

    async def send(user_id, text):
        try:
            sender = getattr(client, "send_human_message", client.send_message)
            return await sender(user_id, text, parse_mode="html")
        except Exception as error:
            print(f"[PARADOX] Ошибка отправки {user_id}: {error}")
            return None

    async def broadcast(game, text):
        for user_id in game["players"]:
            await send(user_id, text)

    async def finish(game, success, reason):
        if not game.get("active"):
            return

        game["active"] = False
        game["stage"] = "finished"

        task = game.get("timer_task")
        if task and task is not asyncio.current_task():
            task.cancel()

        if success:
            result = (
                "🏆 <b>ПАРАДОКС ПРЕОДОЛЁН!</b>\n\n"
                "Временная линия стабилизирована.\n"
                "Команда успешно спасла станцию Хронос!"
            )
        else:
            result = (
                "🔴 <b>МИССИЯ ПРОВАЛЕНА</b>\n\n"
                f"{reason}\n"
                "Станция Хронос потеряна."
            )

        await broadcast(game, result)
        await send(game["chat_id"], result)

    async def timer_worker(game, token):
        try:
            while game["active"] and token == game["timer_token"]:
                remaining = game["deadline"] - time.monotonic()

                if remaining <= 0:
                    await finish(
                        game,
                        False,
                        "Время одного из испытаний истекло."
                    )
                    return

                await asyncio.sleep(min(remaining, 0.2))

        except asyncio.CancelledError:
            pass

    def refresh_timer(game):
        old_task = game.get("timer_task")

        if old_task and not old_task.done():
            old_task.cancel()

        game["timer_token"] += 1
        token = game["timer_token"]

        game["timer_task"] = asyncio.create_task(
            timer_worker(game, token)
        )

    def start_stage_timer(game, seconds):
        game["deadline"] = time.monotonic() + seconds
        refresh_timer(game)

    def penalty(game, seconds):
        game["deadline"] -= seconds
        refresh_timer(game)

    async def start_pilot(game):
        game["stage"] = "pilot_preview"

        old_task = game.get("timer_task")
        game["timer_token"] += 1

        if old_task and not old_task.done():
            old_task.cancel()

        game["timer_task"] = None

        game["pilot_sequence"] = [
            random.choice(list(COLORS))
            for _ in range(4)
        ]

        pilot = get_player(game, "Пилот")
        sequence = game["pilot_sequence"]
        visual = " ".join(COLORS[color] for color in sequence)

        message = await send(
            pilot,
            "🚀 <b>ИСПЫТАНИЕ ПИЛОТА</b>\n\n"
            "Запомни последовательность цветов!\n\n"
            f"<b>{visual}</b>\n\n"
            "Через 2 секунды последовательность исчезнет."
        )

        if not message:
            await finish(game, False, "Не удалось показать последовательность Пилоту.")
            return

        await asyncio.sleep(2)

        if not game["active"] or game["stage"] != "pilot_preview":
            return

        deleted = False

        try:
            await client.delete_messages(pilot, [message.id])
            deleted = True
        except Exception as error:
            print(f"[PARADOX] Первая попытка удаления: {error}")

        if not deleted:
            try:
                await message.delete()
                deleted = True
            except Exception as error:
                print(f"[PARADOX] Вторая попытка удаления: {error}")

        if not deleted:
            await finish(
                game,
                False,
                "Не удалось скрыть последовательность цветов."
            )
            return

        if not game["active"]:
            return

        prompt = await send(
            pilot,
            "⏱ <b>ВРЕМЯ ПОШЛО!</b>\n\n"
            "У тебя 30 секунд. Введи цвета по порядку:\n"
            "<code>/цвета красный синий зелёный жёлтый</code>"
        )

        if not prompt:
            await finish(game, False, "Не удалось отправить задание Пилоту.")
            return

        game["stage"] = "pilot"
        start_stage_timer(game, 30)

    async def prepare_game(chat_id, lobby):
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
            "cipher_word": random.choice(CIPHER_WORDS),
            "cipher": None,
            "timer_token": 0,
            "timer_task": None,
            "deadline": 0,
        }

        for player, role in zip(lobby["players"], roles):
            game["players"][player["id"]] = role

        game["cipher"] = shift_text(game["cipher_word"], 3)
        GAMES[chat_id] = game

        for user_id, role in game["players"].items():
            if role == "Программист":
                role_text = (
                    "💻 <b>ТВОЯ РОЛЬ: ПРОГРАММИСТ</b>\n\n"
                    "Реши 5 математических примеров.\n"
                    "На испытание — 45 секунд.\n"
                    "Ответы отправляй командой:\n"
                    "<code>/ответ число</code>"
                )
            elif role == "Архиватор":
                role_text = (
                    "📚 <b>ТВОЯ РОЛЬ: АРХИВАТОР</b>\n\n"
                    "Ожидай зашифрованное сообщение.\n"
                    "Ключ: сдвиг на 3 буквы назад.\n"
                    "На расшифровку — 30 секунд.\n"
                    "Ответ: <code>/передать текст</code>"
                )
            else:
                role_text = (
                    "🚀 <b>ТВОЯ РОЛЬ: ПИЛОТ</b>\n\n"
                    "Ожидай инструкцию от Архиватора.\n"
                    "Затем запомни последовательность цветов.\n"
                    "На ответ будет 30 секунд."
                )

            role_text += (
                "\n\nКогда будешь готов, отправь: "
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
            "🕒 <b>КОМАНДА СОБРАНА!</b>\n\n"
            "Роли распределены. Проверь личные сообщения.\n"
            "Теперь каждый должен отправить /готов.\n"
            "Игра начнётся после трёх подтверждений."
        )

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^/парадокс(?:@\w+)?(?:\s+(старт|стоп))?\s*$"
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
                "⏳ <b>НАБОР НА МИССИЮ «ПАРАДОКС» ОТКРЫТ!</b>\n\n"
                "Миссия: Станция Хронос.\n"
                "Необходимы ровно 3 участника.\n\n"
                "Для участия отправь: <code>/войти</code>\n"
                "Для отмены: <code>/парадокс стоп</code>"
            )
            return

        await send(
            event.chat_id,
            "Чтобы открыть набор участников, организатор должен написать "
            "<code>/парадокс старт</code>."
        )

    @client.on(events.NewMessage(
        incoming=True,
        pattern=r"^/войти$"
    ))
    async def paradox_join(event):

        if not event.is_group:
            return

        lobby = LOBBIES.get(event.chat_id)
        if not lobby:
            return

        user = await event.get_sender()

        if not user or user.bot or user.deleted:
            return

        if any(p["id"] == user.id for p in lobby["players"]):
            return

        if len(lobby["players"]) >= 3:
            return

        lobby["players"].append({
            "id": user.id,
            "name": user.first_name or "Игрок"
        })

        await send(
            event.chat_id,
            f"✅ {user.first_name or 'Игрок'} присоединился.\n"
            f"Участников: {len(lobby['players'])}/3"
        )

        if len(lobby["players"]) == 3:
            await send(
                event.chat_id,
                "✅ Все три места заняты. Распределяю роли..."
            )
            await prepare_game(event.chat_id, lobby)

    @client.on(events.NewMessage(
        incoming=True,
        func=lambda e: e.is_private
    ))
    async def paradox_private(event):

        user_id = event.sender_id
        message = (event.raw_text or "").strip()

        game = next(
            (
                g for g in GAMES.values()
                if g["active"] and user_id in g["players"]
            ),
            None
        )

        if not game:
            return

        role = game["players"][user_id]
        stage = game["stage"]

        if message == "/готов" and stage == "ready":
            ready = game["ready_players"]

            if user_id in ready:
                await send(user_id, "✅ Ты уже подтвердил готовность.")
                return

            ready.add(user_id)
            await send(user_id, f"✅ Готовность подтверждена: {len(ready)}/3.")

            if len(ready) == 3:
                game["stage"] = "programmer"

                archivist = get_player(game, "Архиватор")
                await send(
                    archivist,
                    "⏳ <b>ОЖИДАНИЕ</b>\n\n"
                    "Программист проходит первое испытание. "
                    "После решения примеров ты получишь зашифрованное сообщение."
                )

                programmer = get_player(game, "Программист")
                sent = await send(
                    programmer,
                    "💻 <b>ПЕРВОЕ ИСПЫТАНИЕ</b>\n\n"
                    + "\n".join(
                        f"{i}) {task[0]}"
                        for i, task in enumerate(game["math_tasks"], 1)
                    )
                    + "\n\nНа решение пяти примеров — 45 секунд.\n"
                    "Отправляй ответы по одному командой /ответ число."
                )

                if not sent:
                    await finish(
                        game, False,
                        "Не удалось отправить первое задание Программисту."
                    )
                    return

                start_stage_timer(game, 45)
                game["stage"] = "programmer"
                await send(
                    game["chat_id"],
                    "⚡ <b>ПАРАДОКС ЗАПУЩЕН!</b>\n\n"
                    "Все трое подтвердили готовность. Миссия начинается!"
                )


            return

        if message == "/статус":
            remaining = max(
                0,
                int(game["deadline"] - time.monotonic())
            )

            await send(
                user_id,
                f"Этап: {stage}\n"
                f"Осталось времени: {remaining} сек."
            )
            return

        if message == "/выйти":
            await finish(game, False, "Участник покинул миссию.")
            return

        # ЭТАП 1: ПРОГРАММИСТ

        if role == "Программист" and stage == "programmer":

            if not message.startswith("/ответ "):
                return

            try:
                answer = int(message.split(maxsplit=1)[1])
            except (ValueError, IndexError):
                await send(user_id, "❌ Отправь число.")
                return

            index = game["math_index"]
            expected = game["math_tasks"][index][1]

            if answer != expected:
                penalty(game, 3)
                await send(user_id, "❌ Неверно. Минус 3 секунды.")
                return

            game["math_index"] += 1

            if game["math_index"] < len(game["math_tasks"]):
                await send(
                    user_id,
                    f"✅ Верно! "
                    f"{game['math_index']}/5. Следующий пример."
                )
                return

            game["stage"] = "archivist"
            archivist = get_player(game, "Архиватор")
            await send(
                archivist,
                "📡 <b>ШИФР ПОЛУЧЕН АВТОМАТИЧЕСКИ</b>\n\n"
                f"<code>{game['cipher']}</code>\n\n"
                f"Алфавит: <code>{ALPHABET}</code>\n\n"
                "Ключ: сдвиг на 3 буквы назад.\n"
                "Расшифруй слово и отправь его обычным сообщением.\n"
                "Бот автоматически передаст результат Пилоту."
            )
            pilot = get_player(game, "Пилот")
            await send(
                pilot,
                "⏳ <b>ОЖИДАНИЕ</b>\n\n"
                "Программист завершил свою часть. "
                "Архиватор сейчас расшифровывает сообщение. "
                "После этого автоматически начнётся твоё испытание."
            )
            start_stage_timer(game, 30)
            await send(user_id, "✅ Шифр автоматически отправлен Архиватору.")
            return

        # ЭТАП 2: АРХИВАТОР

        if role == "Архиватор" and stage == "archivist":

            answer = message.strip()

            for prefix in ("/передать", "/ответ"):
                if answer.casefold().startswith(prefix):
                    remainder = answer[len(prefix):]
                    if not remainder or remainder[0].isspace():
                        answer = remainder.strip()
                        break

            answer = answer.upper()

            if answer != game["cipher_word"]:
                penalty(game, 3)
                await send(user_id, "❌ Ошибка расшифровки. Минус 3 секунды.")
                return

            pilot = get_player(game, "Пилот")

            await send(
                pilot,
                "📡 <b>ИНСТРУКЦИЯ ПОЛУЧЕНА</b>\n\n"
                f"Архиватор передал команду: <b>{game['cipher_word']}</b>.\n"
                "Подготовься к последнему испытанию."
            )

            await send(user_id, "✅ Расшифровка принята. Бот автоматически передал её Пилоту.")

            await start_pilot(game)
            return

        # ЭТАП 3: ПИЛОТ

        if role == "Пилот" and stage == "pilot":

            if not message.startswith("/цвета "):
                return

            answer = message[len("/цвета "):].lower().split()

            if answer == game["pilot_sequence"]:
                await finish(game, True, "")
            else:
                penalty(game, 2)
                await send(user_id, "❌ Последовательность неверна. Минус 2 секунды.")

            return

    print("[PARADOX] Новая версия модуля зарегистрирована.")
