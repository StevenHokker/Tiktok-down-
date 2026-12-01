import asyncio
import random


def install_human_behavior(client):
    original_send_message = client.send_message

    async def human_send_message(*args, **kwargs):
        fast = kwargs.pop("fast", False)
        custom_delay = kwargs.pop("human_delay", None)

        if fast and custom_delay is None:
            custom_delay = 0.18

        message = kwargs.get("message")
        if message is None and len(args) > 1:
            message = args[1]

        text = str(message) if message is not None else ""
        entity = args[0] if args else kwargs.get("entity")

        if not text.strip() or entity is None:
            return await original_send_message(*args, **kwargs)

        self_id = getattr(client, "_self_id", None)

        is_self = (
            entity == "me"
            or (self_id is not None and entity == self_id)
            or getattr(entity, "user_id", None) == self_id
        )

        if not is_self:
            if custom_delay is None:
                delay = min(1.2, max(0.5, len(text) / 1000))
            else:
                delay = max(0.05, float(custom_delay))
            delay *= random.uniform(0.8, 1.2)

            try:
                async with client.action(entity, "typing"):
                    await asyncio.sleep(delay)
            except Exception:
                await asyncio.sleep(delay)

        return await original_send_message(*args, **kwargs)

    client.send_human_message = human_send_message
    client.send_message = human_send_message

    print("Human Behavior: активен")
    print("Обычные сообщения: 0.5–1.2 сек.")
    print("Быстрые сообщения: без искусственной задержки")
