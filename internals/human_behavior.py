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

# Пауза между сообщениями в одном чате случайная, а не ровно секунда.
MIN_GAP_PER_CHAT = 0
GAP_JITTER = (1.0, 2.2)     # во сколько раз пауза может вырасти
# Не больше стольких сообщений в минуту на чат (лимит Telegram ~20/мин): без FloodWait.
MAX_PER_MINUTE = 15
# И не больше стольких на весь аккаунт, во всех чатах вместе.
GLOBAL_PER_MINUTE = 25
GLOBAL_GAP = (0.4, 1.3)     # минимальная пауза между любыми двумя отправками (сек)

# Пометить сообщение прочитанным перед ответом. По умолчанию выключено: у владельца аккаунта
# в чате пропадут непрочитанные.
READ_BEFORE_REPLY = True
READ_DELAY = (0.3, 1.4)     # пауза «открыл чат» перед отметкой «прочитано»

# Пауза перед внутренними командами владельца (/cmdlog, /botlog): их отчёт
# уходит в «Избранное», где обычная задержка отправки не действует.
INTERNAL_DELAY = (1.0, 1.0)

# Время набора считается от длины текста: у каждого сообщения своя скорость (знаков в секунду).
TYPING_CPS = (4.5, 9.0)
TYPING_LIMITS = (0.9, 8.0)  # короче и дольше индикатор «печатает» не бывает (сек)
LONG_TEXT = 120             # текст длиннее набирается в два захода с паузой между ними
# «Прочитал и подумал» перед началом набора: чаще около 1,3 с, иногда заметно дольше.
THINK_MEDIAN, THINK_SIGMA, THINK_LIMITS = 1.3, 0.45, (0.5, 6.0)
SLOW_CHANCE, SLOW_EXTRA = 0.03, (4.0, 12.0)   # редко «отвлёкся» ещё на несколько секунд
# Сразу после запуска ответы растягиваются, чтобы накопившиеся команды не вылетели пачкой.
COLD_START_SEC, COLD_START_SPREAD = 90, 12.0
# Серия быстрых ответов в одном чате: после BURST_FREE сообщений за BURST_WINDOW секунд
# перед следующим добавляется пауза.
BURST_WINDOW, BURST_FREE, BURST_EXTRA = 20, 3, (2.0, 6.0)

# Общий множитель всех пауз. В config.py: HUMAN_PROFILE = "быстрый" | "обычный" | "осторожный"
PROFILES = {"быстрый": 0.6, "обычный": 1.0, "осторожный": 1.6}

_LOCKS_LIMIT = 500
_VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
_PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp", ".heic")


def action_kind(file):
    """Какой индикатор показывать при отправке файла: video / photo / document."""
    first = file[0] if isinstance(file, (list, tuple)) and file else file
    name = str(getattr(first, "name", first) or "").lower()
    if name.endswith(_VIDEO_EXT):
        return "video"
    if name.endswith(_PHOTO_EXT):
        return "photo"
    return "document"


_BG = set()


def _fire(coro):
    task = asyncio.ensure_future(coro)
    _BG.add(task)
    task.add_done_callback(_BG.discard)


def speed_factor():
    """Множитель пауз из config.py (HUMAN_PROFILE или число HUMAN_SPEED); по умолчанию 1."""
    try:
        import config
    except Exception:
        return 1.0
    value = getattr(config, "HUMAN_SPEED", None)
    if isinstance(value, (int, float)) and 0.2 <= value <= 5:
        return float(value)
    return PROFILES.get(str(getattr(config, "HUMAN_PROFILE", "обычный")).lower(), 1.0)


def _lognorm(median, sigma, limits, rng=random):
    return min(limits[1], max(limits[0], rng.lognormvariate(math.log(median), sigma)))


def typing_duration(text, rng=random):
    """Сколько держать индикатор «печатает»: зависит от длины текста и скорости «набора»."""
    n = len((text or "").strip())
    seconds = 0.4 + n / rng.uniform(*TYPING_CPS)
    seconds = min(TYPING_LIMITS[1], max(TYPING_LIMITS[0], seconds))
    return seconds * speed_factor()


def think_delay(rng=random):
    """Пауза между «увидел сообщение» и началом набора."""
    delay = _lognorm(THINK_MEDIAN, THINK_SIGMA, THINK_LIMITS, rng)
    if rng.random() < SLOW_CHANCE:
        delay += rng.uniform(*SLOW_EXTRA)
    return delay * speed_factor()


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
    global_log = []        # времена отправок по всем чатам (общий лимит аккаунта)
    started = time.monotonic()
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
        """Пауза между сообщениями чата (случайная), лимит в минуту и пауза после серии ответов."""
        now = time.monotonic()
        k = speed_factor()
        gap = MIN_GAP_PER_CHAT * random.uniform(*GAP_JITTER) if MIN_GAP_PER_CHAT else 0
        wait = gap - (now - last_sent[key]) if key in last_sent else 0
        stamps = [t for t in sent_log.get(key, ()) if now - t < 60]
        sent_log[key] = stamps
        if MAX_PER_MINUTE and len(stamps) >= MAX_PER_MINUTE:
            wait = max(wait, 60 - (now - stamps[0]) + random.uniform(0.2, 1.0))
        if BURST_FREE and sum(1 for t in stamps if now - t < BURST_WINDOW) >= BURST_FREE:
            wait += random.uniform(*BURST_EXTRA) * k
        if wait > 0:
            await asyncio.sleep(wait)

    async def pace_global():
        """Общий темп аккаунта: пауза между любыми отправками и лимит в минуту на все чаты."""
        now = time.monotonic()
        global_log[:] = [t for t in global_log if now - t < 60]
        wait = 0
        if GLOBAL_PER_MINUTE and len(global_log) >= GLOBAL_PER_MINUTE:
            wait = 60 - (now - global_log[0]) + random.uniform(0.2, 1.0)
        if global_log and GLOBAL_GAP:
            gap = random.uniform(*GLOBAL_GAP) * speed_factor()
            wait = max(wait, gap - (now - global_log[-1]))
        if wait > 0:
            await asyncio.sleep(wait)

    def mark_sent(key):
        now = time.monotonic()
        last_sent[key] = now
        sent_log.setdefault(key, []).append(now)
        global_log.append(now)

    def think():
        delay = think_delay()
        if time.monotonic() - started < COLD_START_SEC:
            delay += random.uniform(0, COLD_START_SPREAD) * speed_factor()
        return delay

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
        await asyncio.sleep(random.uniform(*READ_DELAY) * speed_factor())
        try:
            await client.send_read_acknowledge(entity, max_id=reply_to)
        except Exception:
            pass

    async def type_text(entity, text):
        """Индикатор «печатает» на время, пропорциональное тексту. Длинный текст: два захода."""
        total = typing_duration(text)
        parts = [total] if len(text) <= LONG_TEXT else [total * 0.6, total * 0.4]
        for i, duration in enumerate(parts):
            try:
                async with client.action(entity, "typing"):
                    await asyncio.sleep(duration)
            except Exception:
                await asyncio.sleep(duration)
            if i < len(parts) - 1:
                await asyncio.sleep(random.uniform(0.5, 2.0) * speed_factor())

    async def human_send_message(*args, **kwargs):
        # Параметры прежних версий принимаем, но Telethon их не получает.
        kwargs.pop("fast", None)
        kwargs.pop("human_delay", None)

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

        key = chat_key(entity, entity_id)

        # Одно сообщение в чат за раз: ответы не вылетают пачкой.
        async with get_lock(key):
            await pace(key)
            await pace_global()
            await maybe_read(entity, key, kwargs)
            await asyncio.sleep(think())
            await type_text(entity, text)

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
            await pace_global()
            await maybe_read(entity, key, kwargs)
            await asyncio.sleep(think() + random.uniform(0.3, 1.2) * speed_factor())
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
        "Human Behavior активен: набор %.1f–%.1f сек по длине текста, пауза «подумать» ~%.1f сек, "
        "не больше %d сообщений в минуту на чат и %d на весь аккаунт, файлы с индикатором загрузки, "
        "множитель пауз %.1f",
        TYPING_LIMITS[0], TYPING_LIMITS[1], THINK_MEDIAN, MAX_PER_MINUTE, GLOBAL_PER_MINUTE, speed_factor(),
    )
