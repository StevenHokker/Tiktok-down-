import asyncio
import random
import time
from telethon import events


def install_human_behavior(client):
    original_send_message = client.send_message
    original_send_file = client.send_file

    async def human_send_message(*args, **kwargs):
        message = kwargs.get("message")

        if message is None and len(args) > 1:
            message = args[1]

        text = str(message) if message is not None else ""

        entity = args[0] if args else kwargs.get("entity")

        if not text.strip() or entity is None:
            return await original_send_message(*args, **kwargs)

        # Не задерживаем служебные сообщения в Избранном.
        try:
            peer = await client.get_input_entity(entity)
            is_self = getattr(peer, "user_id", None) == (await client.get_me()).id
        except Exception:
            is_self = False

        if is_self:
            return await original_send_message(*args, **kwargs)

        delay = min(5.0, max(0.7, len(text) / 35))
        delay *= random.uniform(0.8, 1.2)

        try:
            async with client.action(entity, "typing"):
                await asyncio.sleep(delay)
        except Exception:
            pass

        return await original_send_message(*args, **kwargs)

    client.send_message = human_send_message

    async def read_private_messages(event):
        if not event.is_private or event.out:
            return

        await asyncio.sleep(random.uniform(2, 5))

        try:
            await client.send_read_acknowledge(event.chat_id)
        except Exception:
            pass

    client.add_event_handler(
        read_private_messages,
        events.NewMessage(incoming=True)
    )

    print("👁 Human behavior: активирован")
    print("✍️ Имитация печати: включена")
    print("📖 Авточтение личных сообщений: включено")
