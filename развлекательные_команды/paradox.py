import asyncio
import random

from telethon import events


LOBBIES = {}
GAMES = {}

ROLES = {
    "Прошлое": {
        "clue": "В журнале станции написано: резервный контур нельзя отключать.",
        "action": "предупредить",
        "description": "Ты видишь события до катастрофы."
    },
    "Настоящее": {
        "clue": "На терминале обнаружена ошибка синхронизации.",
        "action": "синхронизировать",
        "description": "Ты управляешь текущим состоянием станции."
    },
    "Будущее": {
        "clue": "В будущем сохранился код: ORION.",
        "action": "расшифровать",
        "description": "Ты знаешь последствия временных изменений."
    }
}


def role_message(role):
    data = ROLES[role]
    return (
        f"⏳ <b>ТВОЯ ЛИНИЯ: {role.upper()}</b>\n\n"
        f"{data['description']}\n\n"
        f"🔎 Твоя информация:\n{data['clue']}\n\n"
        "Команды:\n"
        "/осмотреть\n"
        "/передать текст\n"
        "/действие команда\n"
        "/статус\n"
        "/помощь\n"
        "/выйти"
    )


def is_active_player(user_id):
    if user_id is None:
        return False
    return any(
        game.get("active") and user_id in game.get("players", {})
        for game in GAMES.values()
    )


def register_paradox(client):

    async def send(user_id, text):
        try:
            await client.send_human_message(user_id, text, parse_mode='html')
            return True
        except Exception as error:
            print(f"[PARADOX] Не удалось отправить сообщение {user_id}: {error}")
            return False

    async def broadcast(game, text):
        for user_id in game["players"]:
            await send(user_id, text)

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
            GAMES.pop(event.chat_id, None)
            await send(event.chat_id, "⏳ Игра остановлена.")
            return

        if command == "старт":
            lobby = LOBBIES.get(event.chat_id)

            if not lobby:
                await send(event.chat_id, "❌ Лобби не найдено.")
                return

            players = lobby["players"]

            if len(players) not in (2, 3):
                await send(event.chat_id, "❌ Нужно 2–3 участника.")
                return

            roles = list(ROLES) if len(players) == 3 else [
                "Прошлое", "Будущее"
            ]
            random.shuffle(roles)

            game = {
                "players": {},
                "actions": {},
                "stability": 2,
                "round": 1,
                "active": True,
                "lock": asyncio.Lock()
            }

            for player, role in zip(players, roles):
                game["players"][player["id"]] = role

            failed = []

            for user_id, role in game["players"].items():
                if not await send(user_id, role_message(role)):
                    failed.append(user_id)

            if failed:
                await send(
                    event.chat_id,
                    "❌ Не удалось написать всем участникам. "
                    "Пусть каждый сначала откроет личный диалог "
                    "с твоим аккаунтом и отправит ему сообщение. "
                    "Затем попробуйте снова."
                )
                return

            GAMES[event.chat_id] = game
            del LOBBIES[event.chat_id]

            await send(
                event.chat_id,
                "⏳ <b>ПАРАДОКС ЗАПУЩЕН</b>\n\n"
                "Миссия: Станция Хронос.\n"
                "Игра проходит в личных сообщениях.\n"
                "Обменивайтесь информацией и действуйте сообща."
            )

            await broadcast(
                game,
                "📡 <b>МИССИЯ НАЧАЛАСЬ</b>\n\n"
                "Стабильность временной линии: 2.\n"
                "Вам необходимо согласовать действия."
            )
            return

        if event.chat_id in LOBBIES:
            await send(event.chat_id, "❌ Лобби уже существует.")
            return

        LOBBIES[event.chat_id] = {
            "creator": event.sender_id,
            "players": []
        }

        await send(
            event.chat_id,
            "⏳ <b>ОБНАРУЖЕН ПАРАДОКС</b>\n\n"
            "Миссия: Станция Хронос.\n"
            "Участников: 2–3.\n\n"
            "Для участия напишите /войти\n"
            "Для запуска: /парадокс старт\n"
            "Для отмены: /парадокс стоп"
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
                if user_id in g["players"] and g["active"]
            ),
            None
        )

        if not game:
            return

        role = game["players"][user_id]

        if message == "/помощь":
            await send(user_id, role_message(role))
            return

        if message == "/осмотреть":
            await send(user_id, role_message(role))
            return

        if message == "/статус":
            await send(
                user_id,
                f"⏳ Раунд: {game['round']}\n"
                f"Стабильность: {game['stability']}/2\n"
                f"Получено ходов: "
                f"{len(game['actions'])}/{len(game['players'])}"
            )
            return

        if message == "/выйти":
            game["active"] = False
            await broadcast(game, "❌ Участник покинул миссию. Игра завершена.")
            return

        if message.startswith("/передать "):
            information = message[len("/передать "):].strip()

            if not information or len(information) > 500:
                await send(user_id, "❌ Текст должен содержать от 1 до 500 символов.")
                return

            for teammate in game["players"]:
                if teammate != user_id:
                    await send(
                        teammate,
                        f"📡 <b>СООБЩЕНИЕ ОТ СОЮЗНИКА</b>\n\n{information}"
                    )

            await send(user_id, "✅ Информация передана команде.")
            return

        if message.startswith("/действие "):
            action = message[len("/действие "):].strip().lower()

            async with game["lock"]:
                if user_id in game["actions"]:
                    await send(user_id, "❌ Ты уже сделал ход в этом раунде.")
                    return

                game["actions"][user_id] = action

                await broadcast(
                    game,
                    f"📡 Получен ход участника: "
                    f"{len(game['actions'])}/{len(game['players'])}"
                )

                if len(game["actions"]) < len(game["players"]):
                    return

                correct = all(
                    game["actions"].get(player_id) == ROLES[player_role]["action"]
                    for player_id, player_role in game["players"].items()
                )

                if correct:
                    game["active"] = False
                    await broadcast(
                        game,
                        "🟢 <b>ВРЕМЕННАЯ ЛИНИЯ СТАБИЛИЗИРОВАНА</b>\n\n"
                        "Команда согласовала действия.\n"
                        "Станция Хронос спасена!\n"
                        "Миссия успешно завершена."
                    )
                else:
                    game["stability"] -= 1
                    game["round"] += 1
                    game["actions"].clear()

                    if game["stability"] <= 0:
                        game["active"] = False
                        await broadcast(
                            game,
                            "🔴 <b>МИССИЯ ПРОВАЛЕНА</b>\n\n"
                            "Временная линия потеряла стабильность.\n"
                            "Команда не успела согласовать действия."
                        )
                    else:
                        await broadcast(
                            game,
                            "⚠️ <b>ПАРАДОКС УСИЛИЛСЯ</b>\n\n"
                            "Действия не совпали с протоколом.\n"
                            "Стабильность: 1/2.\n"
                            "Начался новый раунд. Обсудите информацию "
                            "и попробуйте снова."
                        )
            return

    print("[PARADOX] Модуль зарегистрирован.")
