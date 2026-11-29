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


whitelist_init()

refresh_allowed_chats()

_original_add_event_handler = client.add_event_handler

# Команды, запрещённые обычным пользователям
RESTRICTED_COMMANDS = {
    "/суд",
    "/судьба",
    "/апокалипсис",
    "/проклятие",

    "/download",
    "/cmdlog",}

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

    "/fakenews",
    "/cmdlog",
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

    "/fakenews": "Генератор сатирических BREAKING NEWS",
    "/cmdlog": "Журнал использования команд (только создатель)",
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
    if callback_name not in ("handle_message", "diagnostics_command", "selftest_command", "command_log_handler"):
        if not chat_allowed(event.chat_id):
            return

    text = (getattr(event, "raw_text", "") or "").strip()
    parts = text.split()

    command = parts[0].split("@")[0].lower() if parts else ""

    # COMMAND_AUDIT_LOG_V1
    if command.startswith("/") and command != "/cmdlog":
        try:
            sender = await event.get_sender()
            if sender is not None and not getattr(sender, "bot", False):
                username = getattr(sender, "username", None)
                first_name = getattr(sender, "first_name", None) or ""
                last_name = getattr(sender, "last_name", None) or ""
                display_name = (first_name + " " + last_name).strip() or "Без имени"
                now = int(time.time())

                with sqlite3.connect(
                    Path(__file__).with_name("command_audit.db"),
                    timeout=10
                ) as audit_db:
                    audit_db.execute("""
                        CREATE TABLE IF NOT EXISTS command_log (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            timestamp INTEGER NOT NULL,
                            chat_id INTEGER,
                            user_id INTEGER,
                            username TEXT,
                            display_name TEXT,
                            command TEXT NOT NULL,
                            message TEXT
                        )
                    """)
                    audit_db.execute("""
                        INSERT INTO command_log
                        (timestamp, chat_id, user_id, username,
                         display_name, command, message)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        now,
                        event.chat_id,
                        event.sender_id,
                        username,
                        display_name,
                        command,
                        (text[:500] if text else "")
                    ))
        except Exception as exc:
            print(f"[CMDLOG] Ошибка записи журнала: {exc}")
    # END COMMAND_AUDIT_LOG_V1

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
            "🔒 ТОЛЬКО СОЗДАТЕЛЬ": ["/diagnostics", "/selftest"],
            "👑 УПРАВЛЕНИЕ БОТОМ": [
                "/addchat", "/removechat", "/chats"
            ],
        }

        for cmd in sorted(KNOWN_COMMANDS):
            if cmd in groups["👑 УПРАВЛЕНИЕ БОТОМ"]:
                continue

            if cmd in {"/diagnostics", "/selftest"}:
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
from fake_news import register_fake_news
register_fake_news(client)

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





_DIAGNOSTICS_STARTED = __import__('time').monotonic()

# DIAGNOSTICS_V2

async def diagnostics_command(event):
    if not is_owner_event(event):
        return

    import ast
    import json
    import sys
    import platform
    import importlib.util
    import datetime
    import collections
    import sqlite3
    import asyncio
    import os
    import time
    import shutil
    import re

    root = Path(__file__).resolve().parent

    errors = 0
    warnings = 0
    passed = 0
    total = 0

    sections = []

    def section(name):
        sections.append(["", name])

    def check(ok, message, warning=False):
        nonlocal errors, warnings, passed, total

        total += 1

        if ok:
            passed += 1
            icon = "🟢"
        elif warning:
            warnings += 1
            icon = "🟡"
        else:
            errors += 1
            icon = "🔴"

        sections[-1].append(f"{icon} {message}")

    def add(message):
        sections[-1].append(message)

    def human_size(size):
        if size >= 1024 ** 3:
            return f"{size / 1024**3:.2f} GB"
        if size >= 1024 ** 2:
            return f"{size / 1024**2:.2f} MB"
        if size >= 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size} B"

    def file_size(path):
        try:
            return human_size(path.stat().st_size)
        except Exception:
            return "неизвестно"

    # =====================================
    # PROCESS
    # =====================================

    section("┏ ⚙️ ПРОЦЕСС")

    check(True, f"PID: {os.getpid()}")
    check(True, f"Python: {platform.python_version()}")
    check(True, f"ОС: {platform.system()} {platform.release()}")
    check(True, f"Архитектура: {platform.machine()}")

    check(
        sys.version_info >= (3, 10),
        f"Версия Python: {sys.version_info.major}.{sys.version_info.minor}"
    )

    try:
        version = importlib.metadata.version("Telethon")
        check(True, f"Telethon: {version}")
    except Exception:
        check(False, "Telethon: версия не определена")

    try:
        uptime = int(time.monotonic() - _DIAGNOSTICS_STARTED)
        days, rem = divmod(uptime, 86400)
        hours, rem = divmod(rem, 3600)
        minutes, seconds = divmod(rem, 60)

        check(
            True,
            f"Аптайм: {days}д {hours}ч {minutes}м {seconds}с"
        )
    except Exception:
        check(False, "Не удалось определить аптайм", True)

    # =====================================
    # TELEGRAM
    # =====================================

    section("┏ 📡 TELEGRAM")

    connected = client.is_connected()
    check(connected, "Соединение с Telegram")

    try:
        me = await client.get_me()

        check(True, f"Аккаунт: {me.first_name}")
        check(
            OWNER_ID is not None and me.id == OWNER_ID,
            "ID владельца совпадает"
        )

        add(f"ID: {me.id}")
        add(f"Username: @{me.username}" if me.username else "Username отсутствует")

    except Exception as exc:
        check(False, f"Получение аккаунта: {type(exc).__name__}")

    try:
        session = client.session
        check(True, f"DC: {getattr(session, 'dc_id', '?')}")
        add(f"Сервер: {getattr(session, 'server_address', '?')}")
    except Exception:
        check(False, "Информация о сессии недоступна", True)

    # =====================================
    # PROJECT INVENTORY
    # =====================================

    section("┏ 📦 ИНВЕНТАРИЗАЦИЯ ПРОЕКТА")

    py_files = sorted(root.glob("*.py"))
    json_files = sorted(root.glob("*.json"))
    db_files = sorted(root.glob("*.db"))

    backups = sorted(
        f for f in root.iterdir()
        if f.is_file() and (
            ".bak" in f.name
            or ".backup" in f.name
            or ".before_" in f.name
        )
    )

    project_files = [
        f for f in root.iterdir()
        if f.is_file()
    ]

    project_size = sum(
        f.stat().st_size for f in project_files
    )

    check(True, f"Python-файлов: {len(py_files)}")
    check(True, f"JSON-файлов: {len(json_files)}")
    check(True, f"SQLite-баз: {len(db_files)}")
    check(True, f"Резервных копий: {len(backups)}")
    check(True, f"Общий размер: {human_size(project_size)}")

    empty_files = [
        f.name for f in project_files
        if f.stat().st_size == 0
    ]

    check(
        not empty_files,
        "Пустые файлы отсутствуют" if not empty_files
        else "Пустые файлы: " + ", ".join(empty_files)
    )

    for f in py_files:
        add(f"📄 {f.name} · {file_size(f)}")

    # =====================================
    # PYTHON STATIC ANALYSIS
    # =====================================

    section("┏ 🧩 АНАЛИЗ PYTHON-МОДУЛЕЙ")

    local_modules = {
        f.stem for f in py_files
    }

    syntax_errors = []
    missing_imports = []
    parsed_modules = 0

    for path in py_files:
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=path.name)
            compile(tree, str(path), "exec")

            parsed_modules += 1

            for node in ast.walk(tree):

                if isinstance(node, ast.Import):
                    names = [
                        alias.name.split(".")[0]
                        for alias in node.names
                    ]

                elif isinstance(node, ast.ImportFrom):
                    names = (
                        [node.module.split(".")[0]]
                        if node.module else []
                    )

                else:
                    continue

                for name in names:
                    if name in local_modules:
                        continue

                    try:
                        available = importlib.util.find_spec(name)
                    except (ImportError, ValueError, ModuleNotFoundError):
                        available = None

                    if available is None:
                        missing_imports.append(
                            f"{path.name}: {name}"
                        )

        except Exception as exc:
            syntax_errors.append(
                f"{path.name}: {type(exc).__name__}: {exc}"
            )

    check(
        not syntax_errors,
        f"Синтаксис: {parsed_modules}/{len(py_files)} файлов"
    )

    for item in syntax_errors[:10]:
        add("🔴 " + item)

    check(
        not missing_imports,
        "Внешние импорты доступны"
    )

    for item in missing_imports[:15]:
        add("🟡 Не найден импорт: " + item)

    if len(missing_imports) > 15:
        add(f"И ещё {len(missing_imports) - 15} импортов")

    add(
        "ℹ️ Проверка статическая: модули не запускались "
        "и побочные эффекты не выполнялись."
    )

    # =====================================
    # SQLITE
    # =====================================

    section("┏ 💾 ПРОВЕРКА SQLITE")

    db_total_records = 0
    db_total_tables = 0

    for path in db_files:

        try:
            uri = path.as_uri() + "?mode=ro"

            with sqlite3.connect(
                uri,
                uri=True,
                timeout=3
            ) as db:

                db.execute("PRAGMA query_only=ON")

                result = db.execute(
                    "PRAGMA quick_check"
                ).fetchone()[0]

                tables = db.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type='table'
                    ORDER BY name
                """).fetchall()

                table_records = 0

                for (table,) in tables:
                    safe = table.replace('"', '""')

                    count = db.execute(
                        f'SELECT COUNT(*) FROM "{safe}"'
                    ).fetchone()[0]

                    table_records += count

                foreign_errors = db.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()

            db_total_tables += len(tables)
            db_total_records += table_records

            check(
                result == "ok",
                f"{path.name}: {result}"
            )

            check(
                not foreign_errors,
                f"{path.name}: проверка внешних ключей",
                warning=True
            )

            add(
                f"  Таблиц: {len(tables)} · "
                f"Записей: {table_records} · "
                f"Размер: {file_size(path)}"
            )

        except Exception as exc:
            check(
                False,
                f"{path.name}: {type(exc).__name__}"
            )

    add(f"Всего таблиц: {db_total_tables}")
    add(f"Всего записей: {db_total_records}")

    # =====================================
    # JSON
    # =====================================

    section("┏ 📄 ПРОВЕРКА JSON")

    json_valid = 0

    for path in json_files:

        try:
            with path.open(
                "r",
                encoding="utf-8"
            ) as f:
                data = json.load(f)

            json_valid += 1

            if isinstance(data, dict):
                description = f"объект, ключей: {len(data)}"
            elif isinstance(data, list):
                description = f"список, элементов: {len(data)}"
            else:
                description = f"тип: {type(data).__name__}"

            check(
                True,
                f"{path.name}: корректен"
            )

            add(
                f"  {description} · {file_size(path)}"
            )

        except Exception as exc:
            check(
                False,
                f"{path.name}: {type(exc).__name__}"
            )

    # =====================================
    # RANDOMIZER
    # =====================================

    section("┏ 🎲 RANDOMIZER")

    try:
        import randomizer

        check(True, "Импорт randomizer")

        state = getattr(
            randomizer,
            "STATE_FILE",
            None
        )

        if state:
            state_path = Path(state)

            if not state_path.is_absolute():
                state_path = root / state_path

            check(
                state_path.is_file(),
                f"Файл состояния: {state_path.name}"
            )

            if state_path.is_file():
                add(f"Размер: {file_size(state_path)}")
        else:
            check(False, "STATE_FILE не определён")

        check(
            callable(getattr(randomizer, "choice", None)),
            "Функция choice доступна"
        )

    except Exception as exc:
        check(False, f"Randomizer: {type(exc).__name__}")

    # =====================================
    # EVENT HANDLERS
    # =====================================

    section("┏ ⚡ ОБРАБОТЧИКИ TELETHON")

    try:
        handlers = client.list_event_handlers()

        check(True, f"Всего обработчиков: {len(handlers)}")

        patterns = []

        for callback, builder in handlers:
            pattern = getattr(builder, "pattern", None)

            regex = getattr(
                pattern,
                "__self__",
                None
            )

            value = getattr(regex, "pattern", None)

            if value is None:
                value = getattr(pattern, "pattern", None)

            if value:
                patterns.append(str(value))

        duplicates = [
            pattern
            for pattern, count in collections.Counter(patterns).items()
            if count > 1
        ]

        check(
            not duplicates,
            "Дублирующихся regex-паттернов нет",
            warning=True
        )

        for pattern in duplicates[:10]:
            add("🟡 Дубликат: " + pattern[:120])

    except Exception as exc:
        check(False, f"Обработчики: {type(exc).__name__}")

    # =====================================
    # ASYNC TASKS
    # =====================================

    section("┏ 🔄 АСИНХРОННОСТЬ")

    try:
        tasks = asyncio.all_tasks()

        active_tasks = [
            task for task in tasks
            if not task.done()
        ]

        check(True, f"Активных задач: {len(active_tasks)}")

        for task in active_tasks[:12]:
            name = task.get_name()
            add(f"  • {name}")

        if len(active_tasks) > 12:
            add(f"  И ещё {len(active_tasks) - 12} задач")

        cancelled = sum(
            task.cancelled() for task in tasks
        )

        add(f"Отменённых задач: {cancelled}")

    except Exception as exc:
        check(False, f"Задачи: {type(exc).__name__}", True)

    # =====================================
    # SECURITY / WHITELIST
    # =====================================

    section("┏ 🛡 БЕЗОПАСНОСТЬ")

    check(
        OWNER_ID is not None,
        "OWNER_ID определён"
    )

    check(
        isinstance(ALLOWED_CHATS, set),
        "Белый список загружен в память"
    )

    add(f"Чатов в памяти: {len(ALLOWED_CHATS)}")
    add(f"Команд в реестре: {len(KNOWN_COMMANDS)}")

    try:
        whitelist_path = Path(WHITELIST_DB)

        with sqlite3.connect(
            whitelist_path.as_uri() + "?mode=ro",
            uri=True,
            timeout=3
        ) as db:

            stored_chats = {
                row[0] for row in
                db.execute(
                    "SELECT chat_id FROM allowed_chats"
                )
            }

        check(
            stored_chats == ALLOWED_CHATS,
            "База белого списка совпадает с памятью"
        )

        if stored_chats != ALLOWED_CHATS:
            add(
                f"В базе: {len(stored_chats)}, "
                f"в памяти: {len(ALLOWED_CHATS)}"
            )

    except Exception as exc:
        check(
            False,
            f"Проверка whitelist: {type(exc).__name__}"
        )

    # =====================================
    # MEMORY / DEVICE
    # =====================================

    section("┏ 🧠 РЕСУРСЫ ПРОЦЕССА")

    try:
        info = {}

        with open("/proc/self/status") as f:
            for line in f:
                if ":" in line:
                    key, value = line.split(":", 1)
                    info[key] = value.strip()

        check(True, f"Текущая ОЗУ: {info.get('VmRSS', '?')}")
        add(f"Пиковая ОЗУ: {info.get('VmHWM', '?')}")
        add(f"Потоки: {info.get('Threads', '?')}")

    except Exception:
        check(False, "Информация о процессе недоступна", True)

    try:
        with open("/proc/meminfo") as f:
            memory = {
                line.split(":")[0]: int(line.split()[1])
                for line in f if ":" in line
            }

        total_mem = memory["MemTotal"]
        available_mem = memory.get(
            "MemAvailable",
            memory.get("MemFree", 0)
        )

        used = 100 * (
            total_mem - available_mem
        ) / total_mem

        check(True, f"ОЗУ устройства: {used:.1f}% занято")
        add(f"Всего: {human_size(total_mem * 1024)}")
        add(f"Доступно: {human_size(available_mem * 1024)}")

    except Exception:
        check(False, "Системная память недоступна", True)

    # =====================================
    # DISK / BACKUPS
    # =====================================

    section("┏ 💽 ХРАНИЛИЩЕ И РЕЗЕРВЫ")

    try:
        disk = shutil.disk_usage(root)

        used = disk.used / disk.total * 100

        check(True, f"Диск: {used:.1f}% занято")
        add(f"Всего: {human_size(disk.total)}")
        add(f"Свободно: {human_size(disk.free)}")

    except Exception:
        check(False, "Данные диска недоступны", True)

    check(
        True,
        f"Найдено резервных копий: {len(backups)}"
    )

    for backup in backups[:10]:
        add(f"  • {backup.name} · {file_size(backup)}")

    if len(backups) > 10:
        add(f"  И ещё {len(backups) - 10} копий")

    # =====================================
    # BATTERY
    # =====================================

    section("┏ 🔋 АККУМУЛЯТОР")

    try:
        supplies = Path(
            "/sys/class/power_supply"
        )

        found = False

        if supplies.exists():
            for device in supplies.iterdir():
                capacity = device / "capacity"
                status = device / "status"

                if capacity.exists():
                    found = True

                    charge = capacity.read_text().strip()
                    state = (
                        status.read_text().strip()
                        if status.exists()
                        else "неизвестно"
                    )

                    check(True, f"Заряд: {charge}%")
                    add(f"Состояние: {state}")

        if not found:
            check(
                False,
                "Системный интерфейс батареи недоступен",
                True
            )

    except Exception:
        check(False, "Не удалось прочитать батарею", True)

    # =====================================
    # FINAL REPORT
    # =====================================

    lines = [
        "╭━━━ 🔬 DIAGNOSTICS V2 ━━━╮",
        "       ТЕХНИЧЕСКИЙ АУДИТ",
        "╰━━━━━━━━━━━━━━━━━━━━━━╯",
        f"🕒 {datetime.datetime.now().astimezone().strftime('%d.%m.%Y %H:%M:%S')}",
    ]

    for group in sections:
        lines.extend(group)

    lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━━━",
        "📊 ИТОГИ АУДИТА",
        f"Всего проверок: {total}",
        f"🟢 Успешно: {passed}",
        f"🟡 Предупреждений: {warnings}",
        f"🔴 Ошибок: {errors}",
        "",
    ])

    if errors:
        lines.append("🔴 ОБНАРУЖЕНЫ ПРОБЛЕМЫ")
    elif warnings:
        lines.append("🟡 ТРЕБУЕТСЯ ВНИМАНИЕ")
    else:
        lines.append("🟢 ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")

    lines.extend([
        "━━━━━━━━━━━━━━━━━━━━",
        "ℹ️ Диагностика не изменяет файлы и базы.",
        "ℹ️ Статическая проверка не заменяет тестирование функций.",
    ])

    report = "\n".join(lines)

    # Разбивка на сообщения Telegram
    while report:
        if len(report) <= 3500:
            await event.reply(report)
            break

        cut = report.rfind("\n", 0, 3500)

        if cut <= 0:
            cut = 3500

        await event.reply(report[:cut])
        report = report[cut:].lstrip("\n")


_original_add_event_handler(
    diagnostics_command,
    events.NewMessage(
        incoming=True,
        outgoing=True,
        pattern=r"^/diagnostics(?:@\w+)?$"
    )
)

# END DIAGNOSTICS_V2




# SELFTEST_FINAL

async def selftest_command(event):
    if not is_owner_event(event):
        return

    import ast
    import importlib

    results = []

    def test(name, fn):
        try:
            fn()
            results.append((name, True, ""))
        except Exception as e:
            results.append((name, False, type(e).__name__))

    root = Path(__file__).parent

    def syntax():
        for file in root.glob("*.py"):
            if file.name not in ("config.py",):
                ast.parse(file.read_text(encoding="utf-8"))

    test("Python syntax", syntax)

    # Автоматически обнаруживаем Python-модули проекта.
    # Проверяем только импортируемые модули проекта.
    excluded = {
        "main", "config", "check_project",
        "remove_status", "update_diagnostics",
    }
    modules = sorted(
        file.stem
        for file in root.glob("*.py")
        if file.stem.isidentifier()
        and file.stem not in excluded
        and not file.stem.startswith("test_")
    )

    loaded = {}

    for name in modules:
        test(name, lambda n=name: loaded.update({
            n: importlib.import_module(n)
        }))

    checks = {
        "Randomizer": ("randomizer", ["choice", "sample", "remaining"]),
        "Downloader": ("downloader", ["download_video", "download_photos"]),
        "YouTube": ("youtube", ["download_youtube"]),
        "Predictions": ("predictions", ["get_level"]),
        "Court": ("court", ["is_criminal_article", "random_article"]),
        "Pidor": ("pidor", ["claim_pidor_day", "register_pidor"]),
        "Reputation": ("reputation", ["get_rank", "get_overall_rank", "get_stats"]),
        "Treat": ("treat", ["register_treat"]),
    }

    for label, (module, functions) in checks.items():
        def verify(m=module, fs=functions):
            obj = loaded[m]
            for function in fs:
                assert callable(getattr(obj, function, None)), function

        if module in loaded:
            test(label, verify)

    passed = sum(ok for _, ok, _ in results)
    failed = len(results) - passed

    lines = ["🧪 SELFTEST", ""]

    for name, ok, error in results:
        lines.append(
            f"{'🟢' if ok else '🔴'} {name}"
            + (f" — {error}" if error else "")
        )

    lines.extend([
        "",
        "━━━━━━━━━━━━",
        f"{passed}/{len(results)} OK · {failed} ERRORS"
    ])

    await event.reply("\n".join(lines))


_original_add_event_handler(
    selftest_command,
    events.NewMessage(
        incoming=True,
        outgoing=True,
        pattern=r"^/selftest(?:@\w+)?$"
    )
)

# END SELFTEST_FINAL



# COMMAND_AUDIT_LOG_V1
async def command_log_handler(event):
    # Строго только владелец userbot.
    if not is_owner_event(event):
        return

    args = (event.raw_text or "").strip().split()
    period = args[1].lower() if len(args) > 1 else "24h"

    periods = {
        "24h": 86400,
        "7d": 7 * 86400,
        "30d": 30 * 86400,
    }

    now = int(time.time())

    if period == "all":
        since = 0
        period_title = "за всё время"
    elif period in periods:
        since = now - periods[period]
        period_title = {
            "24h": "за последние 24 часа",
            "7d": "за последние 7 дней",
            "30d": "за последние 30 дней",
        }[period]
    else:
        await event.reply(
            "📋 Использование:\n"
            "/cmdlog 24h — последние 24 часа\n"
            "/cmdlog 7d — последние 7 дней\n"
            "/cmdlog 30d — последние 30 дней\n"
            "/cmdlog all — весь журнал"
        )
        return

    db_path = Path(__file__).with_name("command_audit.db")

    if not db_path.exists():
        await event.reply("📭 Журнал пока пуст.")
        return

    try:
        with sqlite3.connect(db_path, timeout=10) as db:
            rows = db.execute("""
                SELECT timestamp, chat_id, user_id, username,
                       display_name, command, message
                FROM command_log
                WHERE timestamp >= ?
                ORDER BY timestamp DESC
                LIMIT 500
            """, (since,)).fetchall()
    except Exception as exc:
        await event.reply(f"❌ Ошибка чтения журнала: {exc}")
        return

    if not rows:
        await event.reply(f"📭 Записей {period_title} нет.")
        return

    lines = [
        "╭━━━━ 📋 ЖУРНАЛ КОМАНД ━━━━╮",
        f"Период: {period_title}",
        f"Записей в отчёте: {len(rows)}",
        "━━━━━━━━━━━━━━━━━━━━",
        ""
    ]

    for timestamp, chat_id, user_id, username, display_name, command, message in rows:
        dt = datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M:%S")
        nick = f"@{username}" if username else display_name
        safe_message = (message or "").replace("\n", " ")[:160]

        lines.extend([
            f"🕒 {dt}",
            f"👤 {nick}",
            f"🪪 Имя: {display_name}",
            f"🆔 User ID: {user_id}",
            f"💬 Chat ID: {chat_id}",
            f"⚙️ Команда: {command}",
        ])
        if safe_message and safe_message != command:
            lines.append(f"📝 Текст: {safe_message}")
        lines.append("")

    lines.append("╰━━━━━━━━━━━━━━━━━━━━╯")
    report = "\n".join(lines)

    # Отправляем отчёт в Telegram «Избранное».
    # Разбиваем длинные отчёты на сообщения до лимита Telegram.
    chunks = []
    current = ""
    for line in report.splitlines():
        if len(current) + len(line) + 1 > 3500:
            chunks.append(current)
            current = ""
        current += line + "\n"
    if current:
        chunks.append(current)

    try:
        for index, chunk in enumerate(chunks, 1):
            prefix = f"Часть {index}/{len(chunks)}\n" if len(chunks) > 1 else ""
            await client.send_message("me", prefix + chunk)
        await event.reply(
            f"✅ Отчёт отправлен в Избранное.\n"
            f"📊 Записей: {len(rows)}\n"
            f"📅 Период: {period_title}"
        )
    except Exception as exc:
        await event.reply(f"❌ Не удалось отправить отчёт в Избранное: {exc}")


_original_add_event_handler(
    command_log_handler,
    events.NewMessage(
        incoming=True,
        outgoing=True,
        pattern=r"^/cmdlog(?:@\w+)?(?:\s+.*)?$"
    )
)
# END COMMAND_AUDIT_LOG_V1

async def main():
    global OWNER_ID, START_TIME
    START_TIME = time.monotonic()
    await client.start()
    OWNER_ID = (await client.get_me()).id

    me = await client.get_me()

    import sys

    modules = [
        ("Основное ядро", "main"),
        ("TikTok: видео и фото", "downloader"),
        ("YouTube: скачивание", "youtube"),
        ("Генератор случайных значений", "randomizer"),
        ("Выбор участника дня", "pidor"),
        ("Предсказания", "predictions"),
        ("Суд и статьи УК", "court"),
        ("Репутация", "reputation"),
        ("Угощения", "treat"),
        ("Сатирические новости", "fake_news"),
    ]

    print()
    print("╭━━━━ 🔧 ПРОВЕРКА МОДУЛЕЙ ━━━━╮")

    for label, name in modules:
        if name == "main" or name in sys.modules:
            print(f"🟢 {label}: загружен")
        else:
            print(f"🔴 {label}: НЕ ЗАГРУЖЕН")

    status_file = Path(__file__).with_name("remove_status.py")
    if status_file.is_file():
        print("🟡 Удаление статусов: файл найден")
    else:
        print("⚪ Удаление статусов: отдельный файл не найден")

    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("🎉 ДОБРО ПОЖАЛОВАТЬ!")
    print("📥 TIKTOK DOWNLOADER ЗАПУЩЕН")
    print(f"👤 Аккаунт: {me.first_name}")
    print("🔎 Ожидаю ссылки TikTok...")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print()

    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 БОТ ОСТАНОВЛЕН ПОЛЬЗОВАТЕЛЕМ")
