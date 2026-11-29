# -*- coding: utf-8 -*-
"""Заглушки для команд, к которым у участника нет доступа."""

from randomizer import choice as randomizer_choice

DENIAL_PHRASES = [
    "Не для тебя, ягодка росла.",
    "Ты слишком нищий для таких команд.",
    "Отъебись, уебу.",
    "Дальше будешь хулиганить — я найду твоих родителей."
]

DENIED_EVENTS = set()


async def send_denial(event):
    """Отправляет заглушку один раз для каждого запрещённого сообщения."""
    event_key = (event.chat_id, event.id)

    if event_key in DENIED_EVENTS:
        return

    DENIED_EVENTS.add(event_key)

    if len(DENIED_EVENTS) > 2000:
        DENIED_EVENTS.clear()
        DENIED_EVENTS.add(event_key)

    phrase = randomizer_choice(
        "access.denial_phrases",
        DENIAL_PHRASES,
        event.chat_id
    )

    await event.reply(phrase)
