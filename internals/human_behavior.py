import asyncio
import contextvars
import math
import random
import time

from administration.bot_logging import get_logger

log = get_logger("human")

# Куда отвечать по умолчанию на время обработки команды:
# (chat_id, message_id) — ответ на это сообщение; None — без реплая.
# Явно переданный reply_to всегда важнее.
DEFAULT_REPLY = contextvars.ContextVar("default_reply", default=None)


def _peer_id(entity):
    if isinstance(entity, int):
        return entity
    try:
        from telethon import utils
        return utils.get_peer_id(entity)
    except Exception:
        return getattr(entity, "id", None)

# Баланс «бот / человек»: быстро, но не мгновенно и не одинаково.
BASE_DELAY = 0.35          # минимальная пауза перед печатью
DELAY_PER_CHAR = 0.012     # +1.2 сек на каждые 100 символов
MIN_DELAY = 0.5
MAX_DELAY = 2.2
NORMAL_MIN_DELAY = MIN_DELAY  # для самотеста
NORMAL_MAX_DELAY = MAX_DELAY
FAST_DELAY = 0.3
DELAY_JITTER = (0.75, 1.35)  # разброс, чтобы паузы не повторялись

# Пауза перед внутренними командами владельца (/cmdlog, /botlog): их отчёт
# уходит в «Избранное», где обычная задержка отправки не действует.
INTERNAL_DELAY = (1.0, 2.5)

# Очередь на чат: сообщения в один чат идут по одному, с паузой между ними.
MIN_GAP_PER_CHAT = 1.0
_LOCKS_LIMIT = 500


async def internal_pause():
    """Случайная пауза перед выполнением внутренней команды."""
    await asyncio.sleep(random.uniform(*INTERNAL_DELAY))


def install_human_behavior(client):
    if getattr(client, "_human_behavior_installed", False):
        log.debug("Human Behavior уже активен")
        return

    original_send_message = client.send_message
    chat_locks = {}
    last_sent = {}

    def chat_key(entity, entity_id):
        return entity_id if entity_id is not None else str(entity)

    def get_lock(key):
        lock = chat_locks.get(key)
        if lock is None:
            if len(chat_locks) > _LOCKS_LIMIT:
                for k in [k for k, v in chat_locks.items() if not v.locked()]:
                    chat_locks.pop(k, None)
                    last_sent.pop(k, None)
            lock = chat_locks[key] = asyncio.Lock()
        return lock

    async def human_send_message(*args, **kwargs):
        fast = kwargs.pop("fast", False)
        custom_delay = kwargs.pop("human_delay", None)

        # Ответ на сообщение с командой, если reply_to не задан явно.
        default_reply = DEFAULT_REPLY.get()
        if default_reply is not None and kwargs.get("reply_to") is None \
                and "reply_to" not in kwargs:
            target_entity = args[0] if args else kwargs.get("entity")
            if target_entity is not None \
                    and _peer_id(target_entity) == default_reply[0]:
                kwargs["reply_to"] = default_reply[1]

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
        if entity_id is None and isinstance(entity, int):
            entity_id = entity

        is_self = (
            entity == "me"
            or (
                self_id is not None
                and (entity == self_id or entity_id == self_id)
            )
        )

        if is_self:
            return await original_send_message(*args, **kwargs)

        if fast:
            default_delay = FAST_DELAY
        else:
            default_delay = min(
                MAX_DELAY,
                max(MIN_DELAY, BASE_DELAY + len(text) * DELAY_PER_CHAR),
            )

        delay = default_delay
        if custom_delay is not None:
            try:
                value = float(custom_delay)
                if math.isfinite(value):
                    delay = min(60.0, max(0.05, value))
            except (TypeError, ValueError, OverflowError):
                pass

        delay *= random.uniform(*DELAY_JITTER)

        key = chat_key(entity, entity_id)

        # Одно сообщение в чат за раз: ответы не вылетают пачкой.
        async with get_lock(key):
            wait = MIN_GAP_PER_CHAT - (time.monotonic() - last_sent.get(key, 0))
            if wait > 0:
                await asyncio.sleep(wait)

            try:
                async with client.action(entity, "typing"):
                    await asyncio.sleep(delay)
            except Exception:
                await asyncio.sleep(delay)

            try:
                return await original_send_message(*args, **kwargs)
            finally:
                last_sent[key] = time.monotonic()

    client.send_human_message = human_send_message
    client.send_message = human_send_message
    client._human_behavior_installed = True

    log.info(
        "Human Behavior активен: задержка %.1f–%.1f сек (зависит от длины), "
        "быстрые %.1f сек, пауза между сообщениями в чате %.1f сек",
        MIN_DELAY, MAX_DELAY, FAST_DELAY, MIN_GAP_PER_CHAT,
    )
