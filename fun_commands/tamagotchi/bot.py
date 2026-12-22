"""Telegram-часть тамагочи: команды, сбор активности, планировщик (расчёт раз в 20 минут)."""
import sys
import asyncio
import io
import threading
import time

from telethon import events

from administration.bot_logging import get_logger

from . import engine, settings, texts

log = get_logger("tamagotchi")

ACTION_COMMANDS = {"покормить": "feed", "погладить": "pet", "поиграть": "play"}
CREATE_WORDS = {"завести", "создать", "создай", "новый"}

_bots = set()           # (чат, человек): это бот, его сообщения не считаем
_humans = set()
_MAX_CACHE = 5000
_task = None
_attempts = {}
_create_locks = {}
_owner_id = None
_gif_lock = threading.Lock()      # GIF рисуем по одному: на телефоне это самая тяжёлая операция


def _blocked(chat_id, user_id):
    try:
        from internals import blocked_users
        return blocked_users.is_blocked(chat_id, user_id)
    except Exception:
        return False


async def _run(func, *args):
    return await asyncio.get_running_loop().run_in_executor(None, func, *args)


async def _send_card(client, chat_id, view, caption, reply_to=None, action=None):
    """Карточка картинкой. Любая проблема с графикой: уходит обычный текст."""
    try:
        from . import render
        data = await _run(render.render_card, view, action)
        bio = io.BytesIO(data)
        bio.name = "pet.png"
        return await client.send_file(chat_id, bio, caption=caption, reply_to=reply_to)
    except Exception:
        log.warning("Карточка питомца не нарисована, отправляю текст", exc_info=True)
        return await client.send_message(chat_id, caption, reply_to=reply_to)


def _gif_job(view, action, gains):
    from . import anim
    with _gif_lock:
        return anim.render_action_gif(view, action, gains)


def _video_job(view, action, gains):
    from . import anim
    with _gif_lock:
        return anim.render_action_video(view, action, gains)


_video_checked = None


def _video_ready():
    """Есть ли ffmpeg. Если нет, один раз пишем в лог."""
    global _video_checked
    if _video_checked is None:
        from . import anim
        _video_checked = bool(anim.ffmpeg_path())
        if not _video_checked:
            log.warning("ffmpeg не найден: видео питомца не получится, пойдёт обычная картинка. В Termux: pkg install ffmpeg")
    return _video_checked


class _NoAction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _upload_action(client, chat_id):
    """Пока готовим видео, в чате висит «отправляет видео». Клиенты без .action работают и так."""
    maker = getattr(client, "action", None)
    try:
        return maker(chat_id, "video") if callable(maker) else _NoAction()
    except Exception:
        return _NoAction()


async def _send_video(client, chat_id, caption, reply_to, packed):
    """Настоящее видео: с кнопкой воспроизведения и длительностью, а не «GIF».

    Telegram показывает файл как GIF, если у него есть атрибут DocumentAttributeAnimated. Поэтому по
    умолчанию (settings.VIDEO_AS_GIF = False) его нет: это обычное видео H.264, сжатое и чёткое.
    """
    data, thumb, width, height, duration = packed
    bio = io.BytesIO(data)
    bio.name = "pet.mp4"
    extra = {"supports_streaming": True, "force_document": False, "nosound_video": True}
    try:
        from telethon.tl.types import DocumentAttributeAnimated, DocumentAttributeVideo
        attrs = [DocumentAttributeVideo(duration=int(round(duration)), w=width, h=height, supports_streaming=True)]
        if getattr(settings, "VIDEO_AS_GIF", False):
            attrs.append(DocumentAttributeAnimated())                          # старое поведение: клиент считает это GIF
        extra["attributes"] = attrs
    except Exception:
        pass
    if thumb:
        pic = io.BytesIO(thumb)
        pic.name = "thumb.jpg"
        extra["thumb"] = pic                                                  # превью видно сразу, пока видео догружается
    return await client.send_file(chat_id, bio, caption=caption, reply_to=reply_to, **extra)


async def _send_gif(client, chat_id, caption, reply_to, data):
    bio = io.BytesIO(data)
    bio.name = "pet.gif"
    extra = {}
    try:
        from telethon.tl.types import DocumentAttributeAnimated
        extra["attributes"] = [DocumentAttributeAnimated()]
    except Exception:
        pass
    return await client.send_file(chat_id, bio, caption=caption, reply_to=reply_to, **extra)


async def _send_action(client, chat_id, view, caption, reply_to, action, gains):
    """Действие: видео. GIF только если его явно просят (ANIM_FORMAT = "gif") или разрешён запасной
    вариант (ANIM_GIF_FALLBACK). Не вышло совсем: обычная картинка."""
    if settings.ANIM_ENABLED:
        async with _upload_action(client, chat_id):
            want_gif = settings.ANIM_FORMAT == "gif"
            if not want_gif and _video_ready():
                try:
                    packed = await _run(_video_job, view, action, gains)
                    return await _send_video(client, chat_id, caption, reply_to, packed)
                except Exception:
                    log.warning("Видео действия не вышло", exc_info=True)
            if want_gif or getattr(settings, "ANIM_GIF_FALLBACK", False):
                try:
                    data = await _run(_gif_job, view, action, gains)
                    return await _send_gif(client, chat_id, caption, reply_to, data)
                except Exception:
                    log.warning("Анимация действия не вышла, отправляю картинку", exc_info=True)
    return await _send_card(client, chat_id, view, caption, reply_to, action)


def _view(row):
    return engine.pet_view(row, time.time())


async def _is_owner(client, event):
    """Создатель: аккаунт, под которым работает бот. main.py тоже закрывает /killpet от чужих."""
    global _owner_id
    if getattr(event, "out", False):
        return True
    for name in ("__main__", "main"):               # участники с правами создателя
        if event.sender_id in getattr(sys.modules.get(name), "CO_OWNER_IDS", ()):
            return True
    if _owner_id is None:
        _owner_id = (await client.get_me()).id
    return event.sender_id == _owner_id


# ───────────── сбор активности ─────────────

async def _is_bot_message(chat_id, msg_id):
    """Исходящее сообщение отправил сам юзербот (ответ на команду и т. п.)?"""
    try:
        from fun_commands.stats import chat_stats
        return await chat_stats._bot_sent(chat_id, msg_id)
    except Exception:
        return True      # не можем отличить: безопаснее не считать


async def _record_later(chat_id, msg_id, args):
    await asyncio.sleep(5)       # ждём, пока отправка запишется в журнал бота
    try:
        if not await _is_bot_message(chat_id, msg_id):
            await _run(engine.record_message, *args)
    except Exception:
        log.warning("Не удалось записать сообщение владельца", exc_info=True)


def _media_id(msg):
    media = getattr(msg, "media", None)
    if media is None:
        return None
    for attr in ("document", "photo"):
        obj = getattr(media, attr, None)
        if obj is not None and getattr(obj, "id", None) is not None:
            return obj.id
    return "media"


async def _collect(event):
    if not event.is_group or not engine.chat_has_pet(event.chat_id):
        return
    msg = event.message
    if getattr(msg, "action", None) is not None:       # служебные события Telegram
        return
    if getattr(msg, "via_bot_id", None):
        return
    user_id = event.sender_id
    if user_id is None or _blocked(event.chat_id, user_id):
        return
    text = event.raw_text or ""
    if text.strip() in ("+", "-"):                     # голоса репутации
        return
    key = (event.chat_id, user_id)
    if key in _bots:
        return
    if key not in _humans:
        sender = await event.get_sender()
        if getattr(sender, "bot", False):
            _bots.add(key)
            return
        if len(_humans) > _MAX_CACHE:
            _humans.clear()
        _humans.add(key)

    ts = msg.date.timestamp() if getattr(msg, "date", None) else time.time()
    args = (event.chat_id, user_id, ts, text, _media_id(msg), bool(getattr(msg, "fwd_from", None)))
    if event.out:
        asyncio.ensure_future(_record_later(event.chat_id, msg.id, args))
        return
    await _run(engine.record_message, *args)


# ───────────── команды ─────────────

async def _create(client, event):
    lock = _create_locks.setdefault(event.chat_id, asyncio.Lock())
    async with lock:
        row = await _run(engine.create_pet, event.chat_id)
    if row is None:
        await client.send_message(event.chat_id, texts.ALREADY_HAS, reply_to=event.id)
        return
    view = _view(row)
    log.info("Новый питомец в чате %s: %s (%s)", event.chat_id, view["name"], view["look"])
    await _send_card(client, event.chat_id, view, texts.BORN.format(name=view["name"]), event.id)


async def _pet_command(client, event):
    if not event.is_group:
        return
    sub = (event.pattern_match.group(1) or "").lower()
    row = await _run(engine.current_pet, event.chat_id)
    if row is None:
        if sub in CREATE_WORDS:
            await _create(client, event)
            return
        text = texts.NO_PET
        from . import store
        with store.db() as conn:
            dead = store.last_dead(conn, event.chat_id)
        if dead is not None:
            text = texts.LAST_DEAD.format(
                name=dead["name"], age=engine.format_age(dead["died_at"] - dead["born_at"]),
                level=dead["level"]) + text
        await client.send_message(event.chat_id, text, reply_to=event.id)
        return
    if sub in CREATE_WORDS:
        await client.send_message(event.chat_id, texts.ALREADY_HAS, reply_to=event.id)
        return
    view = _view(row)
    await _send_card(client, event.chat_id, view, texts.caption(view), event.id)


async def _interact(client, event):
    """/покормить, /погладить, /поиграть: смешной бонус к HP и опыту, кулдаун, анимация."""
    if not event.is_group:
        return
    action = ACTION_COMMANDS[event.pattern_match.group(1).lower()]
    res = await _run(engine.interact, event.chat_id, event.sender_id or 0, action)
    if res["status"] == "no_pet":
        await client.send_message(event.chat_id, texts.NEEDS_PET, reply_to=event.id)
        return
    view = _view(res["row"])
    if res["status"] == "cooldown":
        await client.send_message(event.chat_id, texts.cooldown_text(action, view["name"], res["wait"]), reply_to=event.id)
        return
    caption = texts.interaction_text(action, view["state"], view["name"], res["xp_gain"])
    await _send_action(client, event.chat_id, view, caption, event.id, action, (0, res["xp_gain"]))


async def _kill_command(client, event):
    """/killpet: досрочно убивает питомца чата. Только создатель."""
    if not event.is_group or not await _is_owner(client, event):
        return
    view = await _run(engine.kill_pet, event.chat_id)
    if view is None:
        await client.send_message(event.chat_id, texts.NO_PET_TO_KILL, reply_to=event.id)
        return
    log.info("Питомец %s в чате %s убит командой /killpet", view["name"], event.chat_id)
    await _send_card(client, event.chat_id, view, texts.kill_report(view), event.id)


# ───────────── планировщик ─────────────

async def _notify_deaths(client):
    from . import render, store
    for dead in await _run(engine.pending_deaths):
        view = engine.pet_view(
            {"id": dead["id"], "chat_id": dead["chat_id"], "name": dead["name"], "look": dead["look"],
             "xp": dead["xp"], "born_at": dead["born_at"], "hp": 0},
            died_at=dead["died_at"])
        caption = texts.DEATH.format(
            name=dead["name"], age=engine.format_age(view["age"]), level=dead["level"],
            stage=texts.STAGE_NAMES.get(dead["stage"], dead["stage"]))
        try:
            try:
                data = await _run(render.render_card, view, None)
                bio = io.BytesIO(data)
                bio.name = "pet_dead.png"
                sent = await client.send_file(dead["chat_id"], bio, caption=caption)
            except ImportError:
                sent = await client.send_message(dead["chat_id"], caption)
            done = True
            if sent is None:
                log.info("Уведомление о смерти %s не отправлено: чат закрыт для бота", dead["name"])
        except Exception:
            _attempts[dead["id"]] = _attempts.get(dead["id"], 0) + 1
            done = _attempts[dead["id"]] >= settings.NOTIFY_MAX_ATTEMPTS
            log.warning("Уведомление о смерти не ушло (попытка %s)", _attempts[dead["id"]], exc_info=True)
        if done:
            await _run(engine.mark_notified, dead["id"])
            _attempts.pop(dead["id"], None)


async def _notify_evolutions(client):
    """«Вылупился» и «вырос»: сообщение в чат с карточкой. Очередь хранится в базе, потерь при перезапуске нет."""
    for evo in await _run(engine.pending_evolutions):
        key = ("evo", evo["id"])
        try:
            row = await _run(engine.current_pet, evo["chat_id"])
            if row is not None and row["id"] == evo["pet_id"]:
                view = _view(row)
                view["stage"] = evo["stage"]
                await _send_card(client, evo["chat_id"], view, texts.evolution_text(view["name"], evo["stage"], view["age"]))
            done = True
        except Exception:
            _attempts[key] = _attempts.get(key, 0) + 1
            done = _attempts[key] >= settings.NOTIFY_MAX_ATTEMPTS
            log.warning("Сообщение о взрослении не ушло (попытка %s)", _attempts[key], exc_info=True)
        if done:
            await _run(engine.mark_evolution_notified, evo["id"])
            _attempts.pop(key, None)


async def _send_notices(client, results):
    """Редкие короткие сообщения о самочувствии: только текст, без картинок, чтобы не засорять чат."""
    for res in results:
        notice = res.get("notice")
        if not notice or res["died"]:
            continue
        try:
            row = await _run(engine.current_pet, res["chat_id"])
            if row is None:
                continue
            await client.send_message(res["chat_id"], texts.notice_text(notice, row["name"]))
        except Exception:
            log.warning("Уведомление о самочувствии не ушло", exc_info=True)


async def _graveyard_command(client, event):
    if not event.is_group:
        return
    rows = await _run(engine.graveyard_rows, event.chat_id)
    await client.send_message(event.chat_id, texts.graveyard_text(rows), reply_to=event.id)


async def _loop(client):
    while True:
        try:
            now = time.time()
            results = await _run(engine.tick, now)
            for res in results:
                if res["died"]:
                    log.info("Питомец %s в чате %s умер", res["pet_id"], res["chat_id"])
            await _run(engine.heartbeat, now)
            await _send_notices(client, results)
            await _notify_evolutions(client)
            await _notify_deaths(client)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Ошибка в цикле тамагочи", exc_info=True)
        await asyncio.sleep(settings.LOOP_SECONDS)


def start_tamagotchi(client):
    """Запускает расчёт раз в 20 минут. Вызывать из работающего main()."""
    global _task
    if _task is not None and not _task.done():
        return
    engine.init()
    engine.mark_startup()
    _task = asyncio.get_running_loop().create_task(_loop(client))
    log.info("Тамагочи чата запущен")


def register_tamagotchi(client):
    engine.init()

    @client.on(events.NewMessage(pattern=r"(?i)^/питомец(?:@\w+)?(?:\s+(\S+))?\s*$"))
    async def pet_command(event):
        await _pet_command(client, event)

    @client.on(events.NewMessage(pattern=r"(?i)^/(покормить|погладить|поиграть)(?:@\w+)?\s*$"))
    async def pet_interact(event):
        await _interact(client, event)

    @client.on(events.NewMessage(pattern=r"(?i)^/killpet(?:@\w+)?\s*$"))
    async def pet_kill(event):
        await _kill_command(client, event)

    @client.on(events.NewMessage(pattern=r"(?i)^/(?:кладбище|graveyard)(?:@\w+)?\s*$"))
    async def pet_graveyard(event):
        await _graveyard_command(client, event)

    # Всё, что не команда: считается активностью чата. Команды сюда не попадают.
    @client.on(events.NewMessage(pattern=r"^(?!/)"))
    async def pet_collect(event):
        try:
            await _collect(event)
        except Exception:
            log.warning("Ошибка сбора активности", exc_info=True)
