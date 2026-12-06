import asyncio
import contextvars
import math
import random
import time

from administration.bot_logging import get_logger
from internals import homoglyphs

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

# «Заметил сообщение»: пауза до появления «печатает…» (индикатора ещё нет).
THINK_DELAY = (0.25, 0.9)
THINK_LONG_CHANCE = 0.1     # изредка человек отвлёкся и отвечает позже
THINK_LONG_EXTRA = (0.8, 1.8)
FAST_THINK = (0.05, 0.2)

# Пауза между сообщениями в одном чате случайная, а не ровно секунда.
MIN_GAP_PER_CHAT = 1.0
GAP_JITTER = (1.0, 2.2)     # во сколько раз пауза может вырасти
# Не больше стольких сообщений в минуту на чат (лимит Telegram ~20/мин): без FloodWait.
MAX_PER_MINUTE = 15

# Пометить сообщение прочитанным перед ответом. По умолчанию выключено: у владельца аккаунта
# в чате пропадут непрочитанные.
READ_BEFORE_REPLY = False

# Пауза перед внутренними командами владельца (/cmdlog, /botlog): их отчёт
# уходит в «Избранное», где обычная задержка отправки не действует.
INTERNAL_DELAY = (1.0, 2.5)

_LOCKS_LIMIT = 500
_VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
_PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic")


def think_seconds(fast=False, rng=random):
    """Сколько «замечать» сообщение до начала печати."""
    if fast:
        return rng.uniform(*FAST_THINK)
    t = rng.uniform(*THINK_DELAY)
    if rng.random() < THINK_LONG_CHANCE:
        t += rng.uniform(*THINK_LONG_EXTRA)
    return t


def typing_seconds(n_chars, fast=False, rng=random):
    """Сколько «печатает…»: зависит от длины, с лог-нормальным разбросом (редко очень долго/быстро)."""
    if fast:
        base = FAST_DELAY
    else:
        base = min(MAX_DELAY, max(MIN_DELAY, BASE_DELAY + n_chars * DELAY_PER_CHAR))
    return base * min(DELAY_JITTER[1] * 1.1, max(DELAY_JITTER[0], rng.lognormvariate(0, 0.22)))


def action_kind(file):
    """Какой индикатор показывать при отправке файла: video / photo / document."""
    first = file[0] if isinstance(file, (list, tuple)) and file else file
    name = str(getattr(first, "name", first) or "").lower()
    if name.endswith(_VIDEO_EXT):
        return "video"
    if name.endswith(_PHOTO_EXT):
        return "photo"
    return "document"


async def internal_pause():
    """Случайная пауза перед выполнением внутренней команды."""
    await asyncio.sleep(random.uniform(*INTERNAL_DELAY))


def install_human_behavior(client):
    if getattr(client, "_human_behavior_installed", False):
        log.debug("Human Behavior уже активен")
        return

    original_send_message = client.send_message
    original_send_file = getattr(client, "send_file", None)
    chat_locks = {}
    last_sent = {}
    sent_log = {}          # key -> времена последних отправок (для лимита в минуту)
    read_done = set()      # (key, msg_id), которые уже помечены прочитанными

    def chat_key(entity, entity_id):
        return entity_id if entity_id is not None else str(entity)

    def get_lock(key):
        lock = chat_locks.get(key)
        if lock is None:
            if len(chat_locks) > _LOCKS_LIMIT:
                for k in [k for k, v in chat_locks.items() if not v.locked()]:
                    chat_locks.pop(k, None)
                    last_sent.pop(k, None)
                    sent_log.pop(k, None)
            lock = chat_locks[key] = asyncio.Lock()
        return lock

    def is_self_target(entity, entity_id):
        self_id = getattr(client, "_self_id", None)
        return entity == "me" or (
            self_id is not None and (entity == self_id or entity_id == self_id))

    def entity_ids(entity):
        entity_id = getattr(entity, "user_id", None)
        if entity_id is None:
            entity_id = getattr(entity, "id", None)
        if entity_id is None and isinstance(entity, int):
            entity_id = entity
        return entity_id

    def apply_default_reply(args, kwargs):
        """Ответ на сообщение с командой, если reply_to не задан явно."""
        default_reply = DEFAULT_REPLY.get()
        if default_reply is not None and kwargs.get("reply_to") is None \
                and "reply_to" not in kwargs:
            target_entity = args[0] if args else kwargs.get("entity")
            if target_entity is not None \
                    and _peer_id(target_entity) == default_reply[0]:
                kwargs["reply_to"] = default_reply[1]

    async def pace(key):
        """Пауза между сообщениями чата (случайная) и лимит сообщений в минуту."""
        now = time.monotonic()
        gap = MIN_GAP_PER_CHAT * random.uniform(*GAP_JITTER) if MIN_GAP_PER_CHAT else 0
        wait = gap - (now - last_sent[key]) if key in last_sent else 0
        stamps = [t for t in sent_log.get(key, ()) if now - t < 60]
        sent_log[key] = stamps
        if MAX_PER_MINUTE and len(stamps) >= MAX_PER_MINUTE:
            wait = max(wait, 60 - (now - stamps[0]) + random.uniform(0.2, 1.0))
        if wait > 0:
            await asyncio.sleep(wait)

    def mark_sent(key):
        now = time.monotonic()
        last_sent[key] = now
        sent_log.setdefault(key, []).append(now)

    async def maybe_read(entity, key, kwargs):
        reply_to = kwargs.get("reply_to")
        if not READ_BEFORE_REPLY or not isinstance(reply_to, int):
            return
        mark = (key, reply_to)
        if mark in read_done:
            return
        if len(read_done) > 2000:
            read_done.clear()
        read_done.add(mark)
        try:
            await client.send_read_acknowledge(entity, max_id=reply_to)
        except Exception:
            pass

    async def human_send_message(*args, **kwargs):
        fast = kwargs.pop("fast", False)
        custom_delay = kwargs.pop("human_delay", None)

        apply_default_reply(args, kwargs)

        message = kwargs.get("message")
        if message is None and len(args) > 1:
            message = args[1]

        text = str(message) if message is not None else ""
        entity = args[0] if args else kwargs.get("entity")

        if not text.strip() or entity is None:
            return await original_send_message(*args, **kwargs)

        entity_id = entity_ids(entity)
        if is_self_target(entity, entity_id):
            return await original_send_message(*args, **kwargs)

        # Подмена пары случайных символов на похожие (только для строк).
        if isinstance(message, str):
            swapped = homoglyphs.apply(message)
            if swapped != message:
                if "message" in kwargs:
                    kwargs["message"] = swapped
                else:
                    args = (args[0], swapped) + tuple(args[2:])

        delay = typing_seconds(len(text), fast=fast)
        if custom_delay is not None:
            try:
                value = float(custom_delay)
                if math.isfinite(value):
                    delay = min(60.0, max(0.05, value)) * random.uniform(*DELAY_JITTER)
            except (TypeError, ValueError, OverflowError):
                pass

        key = chat_key(entity, entity_id)

        # Одно сообщение в чат за раз: ответы не вылетают пачкой.
        async with get_lock(key):
            await pace(key)
            await maybe_read(entity, key, kwargs)
            await asyncio.sleep(think_seconds(fast=fast))      # заметил, ещё не печатает

            try:
                async with client.action(entity, "typing"):
                    await asyncio.sleep(delay)
            except Exception:
                await asyncio.sleep(delay)

            try:
                return await original_send_message(*args, **kwargs)
            finally:
                mark_sent(key)

    async def human_send_file(*args, **kwargs):
        """Файлы и видео: пауза, затем индикатор «отправляет видео/фото/файл» на время загрузки."""
        apply_default_reply(args, kwargs)
        entity = args[0] if args else kwargs.get("entity")
        file = args[1] if len(args) > 1 else kwargs.get("file")
        if entity is None:
            return await original_send_file(*args, **kwargs)

        entity_id = entity_ids(entity)
        if is_self_target(entity, entity_id):
            return await original_send_file(*args, **kwargs)

        key = chat_key(entity, entity_id)
        async with get_lock(key):
            await pace(key)
            await maybe_read(entity, key, kwargs)
            await asyncio.sleep(think_seconds())
            cm = None
            try:                                   # индикатор не получился — шлём без него
                cm = client.action(entity, action_kind(file))
                await cm.__aenter__()
            except Exception:
                cm = None
            try:
                return await original_send_file(*args, **kwargs)
            finally:
                if cm is not None:
                    try:
                        await cm.__aexit__(None, None, None)
                    except Exception:
                        pass
                mark_sent(key)

    client.send_human_message = human_send_message
    client.send_message = human_send_message
    if original_send_file is not None:
        client.send_file = human_send_file
    client._human_behavior_installed = True

    log.info(
        "Human Behavior активен: печать %.1f–%.1f сек (зависит от длины), пауза перед печатью "
        "%.2f–%.2f сек, быстрые %.1f сек, пауза между сообщениями в чате %.1f–%.1f сек, "
        "не больше %d сообщений в минуту на чат, файлы с индикатором загрузки",
        MIN_DELAY, MAX_DELAY, THINK_DELAY[0], THINK_DELAY[1], FAST_DELAY,
        MIN_GAP_PER_CHAT * GAP_JITTER[0], MIN_GAP_PER_CHAT * GAP_JITTER[1], MAX_PER_MINUTE,
    )
