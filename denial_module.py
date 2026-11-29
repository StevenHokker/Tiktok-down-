# -*- coding: utf-8 -*-
"""Заглушки при отказе в доступе."""

DENIAL_PHRASES = [
    "Не для тебя, ягодка росла.",
    "Ты слишком нищий для таких команд.",
    "Отъебись, уебу.",
    "Дальше будешь хулиганить — я найду твоих родителей."
]

DENIED_EVENTS = set()

async def send_denial(event, randomizer_choice):
    key = (event.chat_id, event.id)
    if key in DENIED_EVENTS:
        return

    DENIED_EVENTS.add(key)
    if len(DENIED_EVENTS) > 2000:
        DENIED_EVENTS.clear()
        DENIED_EVENTS.add(key)

    phrase = randomizer_choice(
        "access.denial_phrases",
        DENIAL_PHRASES,
        event.chat_id
    )
    await event.reply(phrase)
