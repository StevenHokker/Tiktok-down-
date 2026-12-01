import asyncio
import math
import random

NORMAL_MIN_DELAY = 0.7
NORMAL_MAX_DELAY = 1.5
NORMAL_CHARS_PER_SECOND = 800
FAST_DELAY = 0.3
DELAY_JITTER = (0.9, 1.1)


def install_human_behavior(client):
    if getattr(client, "_human_behavior_installed", False):
        print("Human Behavior: уже активен")
        return

    original_send_message = client.send_message

    async def human_send_message(*args, **kwargs):
        fast = kwargs.pop("fast", False)
        custom_delay = kwargs.pop("human_delay", None)

        message = kwargs.get("message")
        if message is None and len(args) > 1:
            message = args[1]

        text = str(message) if message is not None else ""
        entity = args[0] if args else kwargs.get("entity")

        if not text.strip() or entity is None:
            return await original_send_message(*args, **kwargs)

        self_id = getattr(client, "_self_id", None)

        entity_id = getattr(entity, "user_id", None)
        if entity_id is None:
            entity_id = getattr(entity, "id", None)

        is_self = (
            entity == "me"
            or (
                self_id is not None
                and (
                    entity == self_id
                    or entity_id == self_id
                )
            )
        )

        if not is_self:
            default_delay = (
                FAST_DELAY if fast else
                min(
                    NORMAL_MAX_DELAY,
                    max(
                        NORMAL_MIN_DELAY,
                        len(text) / NORMAL_CHARS_PER_SECOND
                    )
                )
            )

            if custom_delay is not None:
                try:
                    value = float(custom_delay)
                    if math.isfinite(value):
                        delay = min(60.0, max(0.05, value))
                    else:
                        delay = default_delay
                except (TypeError, ValueError, OverflowError):
                    delay = default_delay
            else:
                delay = default_delay

            delay *= random.uniform(*DELAY_JITTER)

            try:
                async with client.action(entity, "typing"):
                    await asyncio.sleep(delay)
            except Exception:
                await asyncio.sleep(delay)

        return await original_send_message(*args, **kwargs)

    client.send_human_message = human_send_message
    client.send_message = human_send_message
    client._human_behavior_installed = True

    print("Human Behavior: активен")
    print("Обычные сообщения: 0.7–1.5 сек.")
    print("Быстрые сообщения: 0.3 сек.")
    print("Защита от повторной установки: активна")
