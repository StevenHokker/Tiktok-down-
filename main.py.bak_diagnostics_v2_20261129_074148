from pathlib import Path
import os
import re
import asyncio
import time
import shutil
import urllib.request
import urllib.parse
import urllib.error

from telethon import TelegramClient, events
from config import API_ID, API_HASH, SESSION_NAME
from downloader import download_video, download_photos
from youtube import download_youtube

client = TelegramClient(SESSION_NAME, API_ID, API_HASH)

# WHITELIST_SYSTEM_V2
import sqlite3
import inspect
from randomizer import choice as randomizer_choice
from types import MethodType

WHITELIST_DB = Path(__file__).with_name("whitelist.db")
OWNER_ID = None
START_TIME = None

def whitelist_init():
    with sqlite3.connect(WHITELIST_DB) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("""
            CREATE TABLE IF NOT EXISTS allowed_chats (
                chat_id INTEGER PRIMARY KEY,
                added_at INTEGER NOT NULL
            )
        """)

def chat_allowed(chat_id):
    return chat_id is not None and chat_id in ALLOWED_CHATS


ALLOWED_CHATS = set()


def refresh_allowed_chats():
    with sqlite3.connect(WHITELIST_DB) as db:
        ALLOWED_CHATS.clear()
        ALLOWED_CHATS.update(
            row[0] for row in
            db.execute("SELECT chat_id FROM allowed_chats")
        )


refresh_allowed_chats()

whitelist_init()

_original_add_event_handler = client.add_event_handler

# Команды, запрещённые обычным пользователям
RESTRICTED_COMMANDS = {
    "/суд",
    "/судьба",
    "/апокалипсис",
    "/проклятие",

    "/download",}

# COMMAND_RIGHTS_SYSTEM_V1

COMMAND_RIGHTS_DB = Path(__file__).with_name("command_rights.db")

KNOWN_COMMANDS = {
    "/pidor",
    "/суд",
    "/судьба",
    "/апокалипсис",
    "/проклятие",
    "/rep",
    "/reptop",
    "/repbottom",
    "/addchat",
    "/removechat",
    "/chats",
    "/download",
}


# AUTO COMMAND DISCOVERY

def discover_event_commands(event):
    """Извлекает все slash-команды из regex обработчика."""

    pattern = getattr(event, "pattern", None)

    if pattern is None:
        return set()

    regex = getattr(pattern, "__self__", None)
    source = getattr(regex, "pattern", None)

    if source is None:
        source = getattr(pattern, "pattern", None)

    if not source:
        return set()

    if isinstance(source, bytes):
        source = source.decode("utf-8", errors="ignore")

    found = set()

    for match in re.finditer("/", source):
        tail = source[match.end():]

        # Группы: /(?:команда1|команда2|команда3)
        if tail.startswith("(?:"):
            closing = tail.find(")")

            if closing == -1:
                continue

            group = tail[3:closing]

            for part in group.split("|"):
                name = re.match(
                    r"^([A-Za-zА-Яа-яЁё0-9_]+)",
                    part
                )

                if name:
                    found.add("/" + name.group(1).lower())

        else:
            name = re.match(
                r"^([A-Za-zА-Яа-яЁё0-9_]+)",
                tail
            )

            if name:
                found.add("/" + name.group(1).lower())

    return found


def update_known_commands(event):
    KNOWN_COMMANDS.update(
        discover_event_commands(event)
    )


def refresh_known_commands():
    return set(KNOWN_COMMANDS)


COMMAND_DESCRIPTIONS = {
    "/pidor": "Выбор главного пидора",
    "/суд": "Суд",
    "/судьба": "Предсказание судьбы",
    "/апокалипсис": "Апокалипсис",
    "/проклятие": "Проклятие",
    "/rep": "Репутация",
    "/reptop": "Топ репутации",
    "/repbottom": "Антитоп репутации",
    "/addchat": "Добавление чата",
    "/removechat": "Удаление чата",
    "/chats": "Белый список",
    "/download": "Скачивание видео YouTube",
}


def command_rights_init():
    with sqlite3.connect(COMMAND_RIGHTS_DB) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS command_rights (
                chat_id INTEGER NOT NULL,
                command TEXT NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('allow','deny')),
                PRIMARY KEY (chat_id, command)
            )
        """)


def normalize_command(command):
    """Приводит команду к единому виду для проверки прав."""
    command = (command or "").strip().split()[0] if command else ""
    return "/" + command.lstrip("/").split("@", 1)[0].lower() if command else ""


def is_owner_event(event):
    # Исходящие сообщения userbot принадлежат владельцу.
    return bool(getattr(event, "out", False)) or event.sender_id == OWNER_ID


def command_is_denied(chat_id, command):
    command = normalize_command(command)
    if not command:
        return False

    with sqlite3.connect(COMMAND_RIGHTS_DB, timeout=10) as db:
        db.execute("PRAGMA busy_timeout=10000")
        row = db.execute(
            "SELECT mode FROM command_rights "
            "WHERE chat_id=? AND command=?",
            (chat_id, command)
        ).fetchone()

    # Явное allow/deny имеет приоритет над стандартными правами.
    if row is not None:
        return row[0] == "deny"

    return command in RESTRICTED_COMMANDS


command_rights_init()

# END COMMAND_RIGHTS_SYSTEM_V1

DENIAL_PHRASES = [
    "Не для тебя, ягодка росла.",
    "Ты слишком нищий для таких команд.",
    "Отъебись, уебу.",
    "Дальше будешь хулиганить — я найду твоих родителей."
]

# Защита от повторных срабатываний на одно сообщение
DENIED_EVENTS = set()


async def _whitelist_dispatch(callback, event):
    callback_name = getattr(callback, "__name__", "")

    # Вне белого списка разрешаем только скачивание TikTok.
    # handle_message — обработчик TikTok.
    if callback_name != "handle_message":
        if not chat_allowed(event.chat_id):
            return

    text = (getattr(event, "raw_text", "") or "").strip()
    parts = text.split()

    command = parts[0].split("@")[0].lower() if parts else ""

    management = command in {
        "/addchat", "/removechat", "/chats",
        "/cmdrights", "/cmdallow", "/cmddeny", "/cmdreset"
    }

    restricted = command_is_denied(event.chat_id, command)

    if (management or restricted) and not is_owner_event(event):
        event_key = (event.chat_id, event.id)

        if event_key not in DENIED_EVENTS:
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

        return

    result = callback(event)

    if inspect.isawaitable(result):
        await result


def _protected_add_event_handler(self, callback, event=None):

    # Автоматически регистрируем команды модуля
    if event is not None:
        update_known_commands(event)

    async def protected(event_obj):
        await _whitelist_dispatch(callback, event_obj)

    protected.__name__ = getattr(
        callback, "__name__", "protected_handler"
    )

    return _original_add_event_handler(protected, event)

client.add_event_handler = MethodType(
    _protected_add_event_handler, client
)

# =====================================


async def whitelist_commands(event):
    # Отказ не отправляем здесь:
    # его централизованно обрабатывает _whitelist_dispatch.
    if not is_owner_event(event):
        return

    command = (event.raw_text or "").strip().split(maxsplit=1)[0].split("@", 1)[0]

    if command == "/addchat":
        with sqlite3.connect(WHITELIST_DB) as db:
            db.execute("""
                INSERT OR IGNORE INTO allowed_chats
                (chat_id, added_at)
                VALUES (?, strftime('%s','now'))
            """, (event.chat_id,))
        ALLOWED_CHATS.add(event.chat_id)

        await event.reply(
            f"✅ Чат добавлен в белый список.\n"
            f"🆔 ID: {event.chat_id}"
        )

    elif command == "/removechat":
        parts = (event.raw_text or "").strip().split(maxsplit=1)

        try:
            target_id = int(parts[1]) if len(parts) > 1 else event.chat_id
        except ValueError:
            await event.reply("❌ Неверный ID чата.")
            return

        with sqlite3.connect(WHITELIST_DB) as db:
            cursor = db.execute(
                "DELETE FROM allowed_chats WHERE chat_id=?",
                (target_id,)
            )

        ALLOWED_CHATS.discard(target_id)

        if cursor.rowcount:
            await event.reply(
                f"🗑 Чат {target_id} удалён из белого списка."
            )
        else:
            await event.reply(
                f"ℹ️ Чат {target_id} не найден в белом списке."
            )

    elif command == "/chats":
        with sqlite3.connect(WHITELIST_DB) as db:
            rows = db.execute("""
                SELECT chat_id FROM allowed_chats
                ORDER BY added_at
            """).fetchall()

        if not rows:
            await event.reply("📭 Белый список пуст.")
            return

        lines = ["🔐 Белый список", ""]

        for i, row in enumerate(rows, 1):
            chat_id = row[0]

            try:
                chat = await client.get_entity(chat_id)
                title = (
                    getattr(chat, "title", None)
                    or getattr(chat, "first_name", None)
                    or "Без названия"
                )
            except Exception:
                title = "Неизвестный чат"

            lines.append(f"{i:02d}. {title}")
            lines.append(f"🆔 {chat_id}")

        await event.reply("\n".join(lines))

# COMMAND_RIGHTS_HANDLERS_V1



def refresh_known_commands():
    """Собирает slash-команды из всех зарегистрированных обработчиков."""
    discovered = set()

    for builder, callback in getattr(client, "_event_builders", []):
        pattern = getattr(builder, "pattern", None)

        if pattern is None:
            continue

        regex = getattr(pattern, "__self__", None)
        source = getattr(regex, "pattern", None)

        if source is None:
            source = getattr(pattern, "pattern", None)

        if not source:
            continue

        if isinstance(source, bytes):
            source = source.decode("utf-8", errors="ignore")

        for name in re.findall(
            r"/([A-Za-zА-Яа-яЁё0-9_]+)",
            source
        ):
            discovered.add("/" + name.lower())

    # Не показываем служебные команды управления правами
    discovered.difference_update({
        "/cmdrights",
        "/cmdallow",
        "/cmddeny",
        "/cmdreset",
    })

    KNOWN_COMMANDS.update(discovered)

    return discovered


async def command_rights_commands(event):

    # Команды управления правами доступны только в белом списке
    if not chat_allowed(event.chat_id):
        return

    if not is_owner_event(event):
        return

    parts = (event.raw_text or "").strip().split(maxsplit=1)
    action = parts[0].split("@")[0].lower()

    if action == "/cmdrights":
        refresh_known_commands()
        groups = {
            "🟢 ДОСТУПНЫ ВСЕМ": [],
            "🔒 ТОЛЬКО СОЗДАТЕЛЬ": [],
            "👑 УПРАВЛЕНИЕ БОТОМ": [
                "/addchat", "/removechat", "/chats"
            ],
        }

        for cmd in sorted(KNOWN_COMMANDS):
            if cmd in groups["👑 УПРАВЛЕНИЕ БОТОМ"]:
                continue

            denied = command_is_denied(event.chat_id, cmd)

            if denied:
                groups["🔒 ТОЛЬКО СОЗДАТЕЛЬ"].append(cmd)
            else:
                groups["🟢 ДОСТУПНЫ ВСЕМ"].append(cmd)

        lines = [
            "⚙️ ПРАВА ДОСТУПА",
            "━━━━━━━━━━━━━━━━━━",
        ]

        for title, commands in groups.items():
            lines.extend(["", title])

            if commands:
                for i, cmd in enumerate(commands):
                    branch = "└" if i == len(commands) - 1 else "├"
                    lines.append(f"{branch} {cmd}")
            else:
                lines.append("└ Нет команд")

        lines.extend([
            "",
            "━━━━━━━━━━━━━━━━━━",
            "⚙️ УПРАВЛЕНИЕ ПРАВАМИ",
            "",
            "/cmdallow /команда",
            "/cmddeny /команда",
            "/cmdreset /команда",
        ])

        await event.reply("\n".join(lines))
        return

    if len(parts) < 2:
        await event.reply(
            "Укажи команду. Например: /cmdallow /суд"
        )
        return

    target = normalize_command(parts[1])
    if target not in KNOWN_COMMANDS:
        await event.reply("❌ Неизвестная команда.")
        return

    if target in {"/addchat", "/removechat", "/chats"}:
        await event.reply(
            "🔒 Команды управления белым списком "
            "нельзя изменять через эту систему."
        )
        return

    if action == "/cmdreset":
        with sqlite3.connect(COMMAND_RIGHTS_DB) as db:
            cursor = db.execute(
                "DELETE FROM command_rights WHERE chat_id=? AND command=?",
                (event.chat_id, target)
            )

        await event.reply(
            "♻️ Стандартные права восстановлены."
            if cursor.rowcount
            else "ℹ️ Для этой команды уже действуют стандартные права."
        )
        return

    mode = "allow" if action == "/cmdallow" else "deny"

    if action not in {"/cmdallow", "/cmddeny"}:
        return

    with sqlite3.connect(COMMAND_RIGHTS_DB) as db:
        db.execute("""
            INSERT INTO command_rights (chat_id, command, mode)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, command)
            DO UPDATE SET mode=excluded.mode
        """, (event.chat_id, target, mode))

    if mode == "allow":
        await event.reply(f"🟢 {target} теперь доступна всем участникам.")
    else:
        await event.reply(f"🔒 {target} теперь доступна только создателю.")


_original_add_event_handler(
    command_rights_commands,
    events.NewMessage(
        pattern=r"^/(?:cmdrights|cmdallow|cmddeny|cmdreset)(?:@\w+)?(?:\s+.*)?$"
    )
)

# END COMMAND_RIGHTS_HANDLERS_V1

_original_add_event_handler(
    whitelist_commands,
    events.NewMessage(
        pattern=r"^/(?:addchat|chats)(?:@\w+)?$|^/removechat(?:@\w+)?(?:\s+-?\d+)?$"
    )
)
# END WHITELIST_SYSTEM_V2

from pidor import register_pidor
register_pidor(client)

from predictions import register_predictions
register_predictions(client)

from court import register_court
register_court(client)

from reputation import register_reputation
register_reputation(client)

from treat import register_treat
register_treat(client)

TIKTOK_REGEX = re.compile(
    r'https?://(?:www\.|vm\.|vt\.)?tiktok\.com/[^\s<>"\']+',
    re.IGNORECASE
)

processing = set()


class TikTokRedirectGuard(urllib.request.HTTPRedirectHandler):
    ALLOWED_DOMAIN = "tiktok.com"

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        host = (parsed.hostname or "").lower()

        allowed = (
            host == self.ALLOWED_DOMAIN
            or host.endswith("." + self.ALLOWED_DOMAIN)
        )

        if parsed.scheme != "https" or not allowed:
            raise urllib.error.HTTPError(
                newurl, code, "Unsafe redirect blocked", headers, fp
            )

        return super().redirect_request(
            req, fp, code, msg, headers, newurl
        )


def resolve_url(url):
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()

        if not (
            host == "tiktok.com"
            or host.endswith(".tiktok.com")
        ):
            return url

        opener = urllib.request.build_opener(TikTokRedirectGuard())
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        with opener.open(request, timeout=20) as response:
            final_url = response.geturl()
            final = urllib.parse.urlsplit(final_url)
            final_host = (final.hostname or "").lower()

            if (
                final.scheme == "https"
                and (
                    final_host == "tiktok.com"
                    or final_host.endswith(".tiktok.com")
                )
            ):
                return final_url

    except Exception:
        pass

    return url


@client.on(events.NewMessage(outgoing=True))
async def handle_message(event):
    text = event.raw_text or ""
    urls = TIKTOK_REGEX.findall(text)

    if not urls:
        return

    try:
        await event.delete()
    except Exception as error:
        print(f"Не удалось удалить исходное сообщение: {error}")

    for url in dict.fromkeys(urls):
        if url in processing:
            continue

        processing.add(url)
        status = None
        temp_dir = None
        filepath = None

        try:
            resolved_url = await asyncio.to_thread(resolve_url, url)

            is_photo = "/photo/" in resolved_url.lower()

            if is_photo:
                status = await event.respond(
                    "⏬ Скачиваю фотографии из TikTok..."
                )

                temp_dir, files = await asyncio.to_thread(
                    download_photos, resolved_url
                )

                for index in range(0, len(files), 10):
                    album = files[index:index + 10]

                    await client.send_file(
                        event.chat_id,
                        album,
                        caption="📥 Фото скачаны!" if index == 0 else None
                    )

            else:
                status = await event.respond(
                    "⏬ Скачиваю видео из TikTok..."
                )

                filepath = await asyncio.to_thread(
                    download_video, url
                )

                await client.send_file(
                    event.chat_id,
                    filepath,
                    caption="📥 Видео скачано!"
                )

        except Exception as error:
            await event.respond(f"❌ Ошибка скачивания: {error}")

        finally:
            if filepath and os.path.exists(filepath):
                os.remove(filepath)

            if temp_dir:
                shutil.rmtree(temp_dir, ignore_errors=True)

            if status:
                try:
                    await status.delete()
                except Exception:
                    pass

            processing.discard(url)



# YOUTUBE_PROGRESS_V3
@client.on(events.NewMessage(
    outgoing=True,
    pattern=r"(?i)^/download(?:@\w+)?(?:\s|$)"
))
async def handle_youtube_download(event):
    import queue
    import time

    parts = (event.raw_text or "").strip().split(maxsplit=2)

    if len(parts) != 3:
        await event.reply(
            "📥 Использование:\n/download 720 ссылка\n\n"
            "Доступно: 360, 480, 720, 1080, 1440, 2160"
        )
        return

    quality, url = parts[1], parts[2]

    if quality not in {"360", "480", "720", "1080", "1440", "2160"}:
        await event.reply("❌ Неподдерживаемое разрешение.")
        return

    status = None
    directory = None
    latest = {}
    progress_queue = queue.Queue()
    download_started = time.monotonic()
    download_finished = None
    upload_started = None
    upload_finished = None
    frames = ["🟩", "🟦", "🟪", "🟧"]

    def make_bar(percent, width=20):
        percent = max(0.0, min(100.0, percent))
        filled = int(percent * width / 100)
        return "🟩" * filled + "⬜" * (width - filled)

    def animate():
        return frames[int(time.monotonic() * 3) % len(frames)]

    def render_download():
        try:
            percent = float(
                str(latest.get("percent", "0%")).replace("%", "").strip()
            )
        except (ValueError, TypeError):
            percent = 0

        percent = max(0, min(100, percent))

        return (
            "📥 YOUTUBE DOWNLOADER\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🎬 Качество: {quality}p\n\n"
            f"{make_bar(percent)}\n\n"
            f"📊 Прогресс: {percent:.1f}%\n"
            f"⚡ Скорость: {latest.get('speed', 'расчёт...')}\n"
            f"⏳ Осталось: {latest.get('eta', 'расчёт...')}\n"
            f"📦 Размер: {latest.get('downloaded', '—')} / "
            f"{latest.get('total', '—')}\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"{animate()} СКАЧИВАЮ ВИДЕО..."
        )

    try:
        await event.delete()
        status = await event.respond(render_download())

        task = asyncio.create_task(asyncio.to_thread(
            download_youtube, url, quality, progress_queue
        ))

        last_edit = 0

        while not task.done():
            while True:
                try:
                    latest.update(progress_queue.get_nowait())
                except queue.Empty:
                    break

            now = time.monotonic()

            if now - last_edit >= 2:
                try:
                    await status.edit(render_download())
                except Exception:
                    pass
                last_edit = now

            await asyncio.sleep(0.5)

        directory, filepath = await task
        download_finished = time.monotonic()

        while True:
            try:
                latest.update(progress_queue.get_nowait())
            except queue.Empty:
                break

        file_size = Path(filepath).stat().st_size
        uploaded = 0
        last_uploaded = 0
        last_speed_time = time.monotonic()
        speed = 0.0
        upload_started = time.monotonic()

        def upload_progress(current, total):
            nonlocal uploaded, last_uploaded, last_speed_time, speed

            now = time.monotonic()
            uploaded = current

            elapsed = now - last_speed_time

            if elapsed >= 1:
                speed = max(0, current - last_uploaded) / elapsed
                last_uploaded = current
                last_speed_time = now

        upload_state = {"done": False, "error": None}

        async def animate_upload():
            last_edit = 0

            while not upload_state["done"]:
                now = time.monotonic()
                percent = uploaded * 100 / file_size if file_size else 0
                speed_mb = speed / (1024 * 1024)

                remaining = (
                    (file_size - uploaded) / speed
                    if speed > 0 else 0
                )

                eta = (
                    time.strftime("%H:%M:%S", time.gmtime(remaining))
                    if speed > 0 else "расчёт..."
                )

                message = (
                    "📤 ОТПРАВКА В TELEGRAM\n"
                    "━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"🎬 YouTube · {quality}p\n\n"
                    f"{make_bar(percent)}\n\n"
                    f"📊 Отправлено: {percent:.1f}%\n"
                    f"⚡ Скорость: {speed_mb:.2f} MB/s\n"
                    f"📦 Передано: {uploaded / 1048576:.1f} / "
                    f"{file_size / 1048576:.1f} MB\n"
                    f"⏳ Осталось: {eta}\n\n"
                    "━━━━━━━━━━━━━━━━━━━━\n"
                    f"{animate()} ПЕРЕДАЮ В TELEGRAM..."
                )

                if now - last_edit >= 2:
                    try:
                        await status.edit(message)
                    except Exception:
                        pass
                    last_edit = now

                await asyncio.sleep(0.5)

        async def send_video():
            try:
                await client.send_file(
                    event.chat_id,
                    filepath,
                    caption=f"📥 YouTube · {quality}p",
                    supports_streaming=True,
                    progress_callback=upload_progress
                )
            except Exception as error:
                upload_state["error"] = error
            finally:
                upload_state["done"] = True

        upload_task = asyncio.create_task(send_video())
        animation_task = asyncio.create_task(animate_upload())

        await upload_task
        upload_finished = time.monotonic()

        animation_task.cancel()
        try:
            await animation_task
        except asyncio.CancelledError:
            pass

        if upload_state["error"]:
            raise upload_state["error"]

        download_time = int(download_finished - download_started)
        upload_time = int(upload_finished - upload_started)

        await status.edit(
            "✅ ВИДЕО УСПЕШНО ОТПРАВЛЕНО\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🎬 YouTube · {quality}p\n"
            f"📦 Размер: {file_size / 1048576:.1f} MB\n"
            f"⏬ Скачивание: {download_time} сек.\n"
            f"📤 Отправка: {upload_time} сек.\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "🟢 ГОТОВО"
        )

    except Exception as error:
        message = str(error).replace("<", "").replace(">", "")
        if status:
            try:
                await status.edit(f"❌ Ошибка:\n{message[:1000]}")
            except Exception:
                await event.respond(f"❌ Ошибка:\n{message[:1000]}")
        else:
            await event.respond(f"❌ Ошибка:\n{message[:1000]}")

    finally:
        if directory:
            shutil.rmtree(directory, ignore_errors=True)

# END YOUTUBE_PROGRESS_V3





# STATUS_MONITOR_V1

import sys
import time
import platform
import shutil
import importlib.metadata

STATUS_STARTED = time.monotonic()

STATUS_MODULES = [
    "main.py",
    "downloader.py",
    "youtube.py",
    "randomizer.py",
    "pidor.py",
    "predictions.py",
    "court.py",
    "reputation.py",
    "treat.py",
]

STATUS_DATABASES = [
    "whitelist.db",
    "command_rights.db",
    "reputation.db",
    "pidor_cooldowns.db",
]

STATUS_JSON = [
    "randomizer_state.json",
    "criminal_code_cache.json",
]

async def status_command(event):
    if not is_owner_event(event):
        return

    root = Path(__file__).parent
    lines = ["⚰️ МОНИТОРИНГ ЮЗЕРБОТА", "━━━━━━━━━━━━━━━━━━"]

    # Аккаунт Telegram
    try:
        me = await client.get_me()
        lines.extend([
            "",
            "👤 АККАУНТ",
            f"Имя: {me.first_name or 'Неизвестно'}",
            f"ID: {me.id}",
            f"Username: @{me.username}" if me.username else "Username: отсутствует",
            f"Telegram: {'🟢 Подключён' if client.is_connected() else '🔴 Отключён'}",
        ])
    except Exception as e:
        lines.append(f"🔴 Аккаунт: {str(e)[:100]}")

    # Время работы
    seconds = int(time.monotonic() - STATUS_STARTED)
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)

    lines.extend([
        "",
        "⏱ РАБОТА",
        f"Время работы: {days}д {hours}ч {minutes}м {seconds}с",
        f"Python: {platform.python_version()}",
        f"Система: {platform.system()} {platform.release()}",
    ])

    # Telethon
    try:
        version = importlib.metadata.version("Telethon")
        lines.append(f"Telethon: {version}")
    except Exception:
        lines.append("Telethon: версия неизвестна")

    # Модули
    lines.extend(["", "📦 МОДУЛИ"])

    for name in STATUS_MODULES:
        path = root / name

        if path.exists():
            size = path.stat().st_size / 1024
            lines.append(f"🟢 {name} ({size:.1f} KB)")
        else:
            lines.append(f"🔴 {name}: отсутствует")

    # Базы данных
    lines.extend(["", "💾 БАЗЫ ДАННЫХ"])

    for name in STATUS_DATABASES:
        path = root / name

        if not path.exists():
            lines.append(f"⚪ {name}: не создана")
            continue

        try:
            with sqlite3.connect(
                f"file:{path}?mode=ro",
                uri=True,
                timeout=3
            ) as db:
                result = db.execute(
                    "PRAGMA quick_check"
                ).fetchone()[0]

            size = path.stat().st_size / 1024

            if result == "ok":
                lines.append(
                    f"🟢 {name}: исправна ({size:.1f} KB)"
                )
            else:
                lines.append(f"🔴 {name}: {result}")

        except Exception as e:
            lines.append(f"🔴 {name}: ошибка проверки")

    # JSON-файлы
    lines.extend(["", "📄 ФАЙЛЫ СОСТОЯНИЯ"])

    for name in STATUS_JSON:
        path = root / name

        if path.exists():
            size = path.stat().st_size / 1024
            lines.append(f"🟢 {name} ({size:.1f} KB)")
        else:
            lines.append(f"⚪ {name}: отсутствует")

    # Randomizer
    try:
        import randomizer

        state_path = getattr(
            randomizer, "STATE_FILE", None
        )

        lines.extend([
            "",
            "🎲 RANDOMIZER",
            "🟢 Модуль импортирован",
            f"Файл состояния: {'найден' if state_path and Path(state_path).exists() else 'не найден'}",
        ])

    except Exception as e:
        lines.extend([
            "",
            "🎲 RANDOMIZER",
            f"🔴 Ошибка: {str(e)[:100]}",
        ])

    # Диск
    try:
        disk = shutil.disk_usage(root)

        total = disk.total / (1024 ** 3)
        free = disk.free / (1024 ** 3)
        used = (disk.used / disk.total) * 100

        lines.extend([
            "",
            "📱 ПАМЯТЬ УСТРОЙСТВА",
            f"Всего: {total:.1f} GB",
            f"Свободно: {free:.1f} GB",
            f"Использовано: {used:.1f}%",
        ])

    except Exception:
        pass

    # Оперативная память Android/Linux
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    memory = int(line.split()[1]) / 1024
                    lines.append(
                        f"ОЗУ процесса: {memory:.1f} MB"
                    )
                    break
    except Exception:
        pass

    lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━",
        "⚰️ Мониторинг завершён."
    ])

    await event.reply("\n".join(lines))


_original_add_event_handler(
    status_command,
    events.NewMessage(
        incoming=True,
        outgoing=True,
        pattern=r"^/status(?:@\w+)?$"
    )
)



# DIAGNOSTICS_V1

async def diagnostics_command(event):
    if not is_owner_event(event):
        return

    import json
    import datetime
    import platform
    import importlib.metadata

    root = Path(__file__).parent
    errors = 0
    warnings = 0
    checks = 0

    lines = [
        "╭━━━ 🔬 DIAGNOSTICS ━━━╮",
        "      ПОЛНАЯ ДИАГНОСТИКА",
        "╰━━━━━━━━━━━━━━━━━━━━╯",
    ]

    def add_check(ok, message, warning=False):
        nonlocal errors, warnings, checks
        checks += 1

        if ok:
            icon = "🟢"
        elif warning:
            icon = "🟡"
            warnings += 1
        else:
            icon = "🔴"
            errors += 1

        lines.append(f"{icon} {message}")

    def size_text(path):
        size = path.stat().st_size
        if size >= 1024**2:
            return f"{size / 1024**2:.2f} MB"
        return f"{size / 1024:.1f} KB"

    # PROCESS
    lines.extend(["", "┏ ⚙️ ПРОЦЕСС"])

    add_check(True, f"PID: {os.getpid()}")
    add_check(True, f"Python: {platform.python_version()}")
    add_check(True, f"Система: {platform.system()} {platform.release()}")
    add_check(True, f"Архитектура: {platform.machine()}")

    uptime = int(time.monotonic() - STATUS_STARTED)
    d, r = divmod(uptime, 86400)
    h, r = divmod(r, 3600)
    m, sec = divmod(r, 60)

    add_check(True, f"Время работы: {d}д {h}ч {m}м {sec}с")

    try:
        version = importlib.metadata.version("Telethon")
        add_check(True, f"Telethon: {version}")
    except Exception:
        add_check(False, "Telethon: версия неизвестна")

    # TELEGRAM
    lines.extend(["", "┏ 📡 TELEGRAM"])

    connected = client.is_connected()
    add_check(connected, "Соединение с Telegram")

    try:
        session = client.session
        add_check(True, f"DC: {getattr(session, 'dc_id', '?')}")
        add_check(True, f"Сервер: {getattr(session, 'server_address', '?')}")
    except Exception:
        add_check(False, "Информация о сервере", True)

    try:
        me = await client.get_me()
        add_check(True, f"Аккаунт: {me.first_name}")
        add_check(me.id == OWNER_ID, "ID владельца совпадает")
    except Exception as e:
        add_check(False, f"Получение аккаунта: {type(e).__name__}")

    # PROJECT
    lines.extend(["", "┏ 📦 ФАЙЛЫ ПРОЕКТА"])

    py_files = sorted(root.glob("*.py"))
    json_files = sorted(root.glob("*.json"))
    db_files = sorted(root.glob("*.db"))

    total_size = sum(f.stat().st_size for f in root.iterdir() if f.is_file())

    add_check(True, f"Python-файлов: {len(py_files)}")
    add_check(True, f"JSON-файлов: {len(json_files)}")
    add_check(True, f"Баз данных: {len(db_files)}")
    add_check(True, f"Размер файлов проекта: {total_size / 1024:.1f} KB")

    for file in py_files:
        add_check(True, f"{file.name}: {size_text(file)}")

    # SQLITE
    lines.extend(["", "┏ 💾 SQLITE"])

    for path in db_files:
        try:
            with sqlite3.connect(
                f"file:{path}?mode=ro",
                uri=True,
                timeout=3
            ) as db:

                result = db.execute("PRAGMA quick_check").fetchone()[0]

                tables = db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()

                records = 0

                for (table,) in tables:
                    safe = table.replace('"', '""')
                    records += db.execute(
                        f'SELECT COUNT(*) FROM "{safe}"'
                    ).fetchone()[0]

            add_check(
                result == "ok",
                f"{path.name}: {result}"
            )

            add_check(
                True,
                f"  Таблиц: {len(tables)}, записей: {records}, размер: {size_text(path)}"
            )

        except Exception as e:
            add_check(False, f"{path.name}: {type(e).__name__}")

    # JSON
    lines.extend(["", "┏ 📄 JSON"])

    for path in json_files:
        try:
            with path.open(encoding="utf-8") as f:
                json.load(f)

            add_check(True, f"{path.name}: корректный JSON ({size_text(path)})")

        except Exception as e:
            add_check(False, f"{path.name}: {type(e).__name__}")

    # RANDOMIZER
    lines.extend(["", "┏ 🎲 RANDOMIZER"])

    try:
        import randomizer

        state = getattr(randomizer, "STATE_FILE", None)

        add_check(True, "Модуль импортирован")
        add_check(
            bool(state and Path(state).is_file()),
            "Файл состояния найден"
        )

    except Exception as e:
        add_check(False, f"Импорт: {type(e).__name__}")

    # MEMORY
    lines.extend(["", "┏ 🧠 ОПЕРАТИВНАЯ ПАМЯТЬ"])

    try:
        with open("/proc/self/status") as f:
            info = {}

            for line in f:
                if ":" in line:
                    key, value = line.split(":", 1)
                    info[key] = value.strip()

        rss = info.get("VmRSS", "?")
        peak = info.get("VmHWM", "?")
        threads = info.get("Threads", "?")

        add_check(True, f"Текущая ОЗУ: {rss}")
        add_check(True, f"Пиковая ОЗУ: {peak}")
        add_check(True, f"Потоки: {threads}")

    except Exception:
        add_check(False, "Не удалось получить информацию об ОЗУ", True)

    # DEVICE MEMORY
    lines.extend(["", "┏ 📱 ПАМЯТЬ УСТРОЙСТВА"])

    try:
        with open("/proc/meminfo") as f:
            mem = {
                line.split(":")[0]: int(line.split()[1])
                for line in f if ":" in line
            }

        total = mem["MemTotal"]
        available = mem.get("MemAvailable", mem.get("MemFree", 0))
        used = 100 * (total - available) / total

        add_check(True, f"Всего: {total / 1024:.0f} MB")
        add_check(True, f"Доступно: {available / 1024:.0f} MB")
        add_check(True, f"Использовано: {used:.1f}%")

    except Exception:
        add_check(False, "Системная память недоступна", True)

    # DISK
    lines.extend(["", "┏ 💽 ХРАНИЛИЩЕ"])

    try:
        disk = shutil.disk_usage(root)

        add_check(True, f"Всего: {disk.total / 1024**3:.2f} GB")
        add_check(True, f"Свободно: {disk.free / 1024**3:.2f} GB")

    except Exception:
        add_check(False, "Информация о диске недоступна", True)

    # BATTERY
    lines.extend(["", "┏ 🔋 БАТАРЕЯ"])

    try:
        battery = Path("/sys/class/power_supply/battery")
        capacity = battery / "capacity"
        status = battery / "status"

        if capacity.exists():
            charge = capacity.read_text().strip()
            state = status.read_text().strip() if status.exists() else "?"

            add_check(True, f"Заряд: {charge}%")
            add_check(True, f"Состояние: {state}")
        else:
            add_check(False, "Информация о батарее недоступна", True)

    except Exception:
        add_check(False, "Ошибка чтения батареи", True)

    # ASYNC
    lines.extend(["", "┏ 🔄 АСИНХРОННОСТЬ"])

    try:
        tasks = asyncio.all_tasks()
        active = sum(not task.done() for task in tasks)

        add_check(True, f"Активных задач: {active}")
        add_check(True, "Event loop работает")

    except Exception:
        add_check(False, "Не удалось проверить задачи", True)

    # HANDLERS
    lines.extend(["", "┏ ⚡ ОБРАБОТЧИКИ"])

    try:
        handlers = client.list_event_handlers()
        add_check(True, f"Зарегистрировано: {len(handlers)}")
    except Exception:
        add_check(False, "Не удалось получить обработчики", True)

    # SECURITY
    lines.extend(["", "┏ 🛡 БЕЗОПАСНОСТЬ"])

    add_check(OWNER_ID is not None, "Владелец определён")
    add_check(True, f"Чатов в белом списке: {len(ALLOWED_CHATS)}")
    add_check(True, f"Команд в реестре: {len(KNOWN_COMMANDS)}")

    # SUMMARY
    lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "📊 ИТОГИ ДИАГНОСТИКИ",
        f"Всего проверок: {checks}",
        f"Ошибок: {errors}",
        f"Предупреждений: {warnings}",
        "",
    ])

    if errors:
        lines.append("🔴 ОБНАРУЖЕНЫ ОШИБКИ")
    elif warnings:
        lines.append("🟡 ЕСТЬ ПРЕДУПРЕЖДЕНИЯ")
    else:
        lines.append("🟢 ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")

    lines.append("━━━━━━━━━━━━━━━━━━━━")

    report = "\n".join(lines)

    # Telegram message limit protection
    chunks = []

    while len(report) > 3500:
        cut = report.rfind("\n", 0, 3500)

        if cut <= 0:
            cut = 3500

        chunks.append(report[:cut])
        report = report[cut:].lstrip("\n")

    chunks.append(report)

    for chunk in chunks:
        await event.reply(chunk)


_original_add_event_handler(
    diagnostics_command,
    events.NewMessage(
        incoming=True,
        outgoing=True,
        pattern=r"^/diagnostics(?:@\w+)?$"
    )
)

# END DIAGNOSTICS_V1


# END STATUS_MONITOR_V1



async def main():
    global OWNER_ID, START_TIME
    START_TIME = time.monotonic()
    await client.start()
    OWNER_ID = (await client.get_me()).id

    me = await client.get_me()

    print("=" * 35)
    print("📥 TIKTOK DOWNLOADER ЗАПУЩЕН")
    print(f"👤 Аккаунт: {me.first_name}")
    print("🔎 Ожидаю ссылки TikTok...")
    print("=" * 35)

    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 БОТ ОСТАНОВЛЕН ПОЛЬЗОВАТЕЛЕМ")
