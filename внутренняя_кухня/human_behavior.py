import asyncio
import random


def install_human_behavior(client):
    original_send_message = client.send_message

    async def human_send_message(*args, **kwargs):
        message = kwargs.get("message")

        if message is None and len(args) > 1:
            message = args[1]

        text = str(message) if message is not None else ""
        entity = args[0] if args else kwargs.get("entity")

        if not text.strip() or entity is None:
            return await original_send_message(*args, **kwargs)

        try:
            peer = await client.get_input_entity(entity)
            me = await client.get_me()

            is_self = (
                getattr(peer, "user_id", None) == me.id
            )
        except Exception:
            is_self = False

        if is_self:
            return await original_send_message(*args, **kwargs)

        delay = min(2.0, max(0.3, len(text) / 100))
        delay *= random.uniform(0.9, 1.1)

        try:
            async with client.action(entity, "typing"):
                await asyncio.sleep(delay)
        except Exception:
            await asyncio.sleep(delay)

        return await original_send_message(*args, **kwargs)

    # Общий механизм отправки с имитацией поведения.
    client.send_human_message = human_send_message
    client.send_message = human_send_message

    print("✍️ Имитация печати: включена")
    print("👁 Авточтение личных сообщений: отключено")
    print("⚡ Задержка: 0.3–2 секунды")
