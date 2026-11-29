from pathlib import Path
import os
import re
import random
import asyncio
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
}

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


def command_is_denied(chat_id, command):
    with sqlite3.connect(COMMAND_RIGHTS_DB) as db:
        row = db.execute(
            "SELECT mode FROM command_rights "
            "WHERE chat_id=? AND command=?",
            (chat_id, command)
        ).fetchone()

    if row:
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
    text = (getattr(event, "raw_text", "") or "").strip()
    parts = text.split()

    command = parts[0].split("@")[0].lower() if parts else ""

    management = command in {
        "/addchat", "/removechat", "/chats",
        "/cmdrights", "/cmdallow", "/cmddeny", "/cmdreset"
    }

    restricted = command_is_denied(event.chat_id, command)

    if (management or restricted) and event.sender_id != OWNER_ID:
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

    # Скачивание TikTok работает во всех чатах
    if getattr(callback, "__name__", "") != "handle_message":
        if not chat_allowed(event.chat_id):
            return

    result = callback(event)

    if inspect.isawaitable(result):
        await result


def _protected_add_event_handler(self, callback, event=None):
    async def protected(event_obj):
        await _whitelist_dispatch(callback, event_obj)

    protected.__name__ = getattr(
        callback, "__name__", "protected_handler"
    )

    return _original_add_event_handler(protected, event)

client.add_event_handler = MethodType(
    _protected_add_event_handler, client
)

async def whitelist_commands(event):
    # Отказ не отправляем здесь:
    # его централизованно обрабатывает _whitelist_dispatch.
    if event.sender_id != OWNER_ID:
        return

    command = (event.raw_text or "").strip().split("@", 1)[0]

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
        with sqlite3.connect(WHITELIST_DB) as db:
            cursor = db.execute(
                "DELETE FROM allowed_chats WHERE chat_id=?",
                (event.chat_id,)
            )
        ALLOWED_CHATS.discard(event.chat_id)

        if cursor.rowcount:
            await event.reply("🗑 Чат удалён из белого списка.")
        else:
            await event.reply("ℹ️ Чата нет в белом списке.")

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

async def command_rights_commands(event):
    if event.sender_id != OWNER_ID:
        return

    parts = (event.raw_text or "").strip().split(maxsplit=1)
    action = parts[0].split("@")[0].lower()

    if action == "/cmdrights":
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

    target = parts[1].split()[0].lower()
    target = "/" + target.lstrip("/").split("@")[0]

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
        pattern=r"^/(?:addchat|removechat|chats)(?:@\w+)?$"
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



# YOUTUBE_PROGRESS_V2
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
    progress_queue = queue.Queue()
    latest = {}
    started = time.monotonic()
    frames = ["🟩", "🟦", "🟪", "🟧"]

    def render():
        try:
            percent = float(
                str(latest.get("percent", "0%")).replace("%", "").strip()
            )
        except (ValueError, TypeError):
            percent = 0

        percent = max(0, min(100, percent))
        filled = int(percent // 5)
        bar = "🟩" * filled + "⬜" * (20 - filled)
        frame = frames[int(time.monotonic() * 3) % len(frames)]

        return (
            "📥 YOUTUBE DOWNLOADER\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🎬 Качество: {quality}p\n\n"
            f"{bar}\n\n"
            f"📊 Прогресс: {percent:.1f}%\n"
            f"⚡ Скорость: {latest.get('speed', 'расчёт...')}\n"
            f"⏳ Осталось: {latest.get('eta', 'расчёт...')}\n"
            f"📦 Размер: {latest.get('downloaded', '—')} / "
            f"{latest.get('total', '—')}\n\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"{frame} ЗАГРУЗКА В ПРОЦЕССЕ"
        )

    try:
        await event.delete()
        status = await event.respond(render())

        task = asyncio.create_task(asyncio.to_thread(
            download_youtube, url, quality, progress_queue
        ))

        last_edit = 0

        while not task.done():
            changed = False

            while True:
                try:
                    latest.update(progress_queue.get_nowait())
                    changed = True
                except queue.Empty:
                    break

            now = time.monotonic()

            if now - last_edit >= 2:
                try:
                    await status.edit(render())
                except Exception:
                    pass
                last_edit = now

            await asyncio.sleep(0.5)

        directory, filepath = await task

        while True:
            try:
                latest.update(progress_queue.get_nowait())
            except queue.Empty:
                break

        await status.edit(
            "✅ СКАЧИВАНИЕ ЗАВЕРШЕНО\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🎬 Качество: {quality}p\n"
            f"⏱ Время: {int(time.monotonic() - started)} сек.\n"
            "📤 Отправляю видео в Telegram..."
        )

        await client.send_file(
            event.chat_id,
            filepath,
            caption=f"📥 YouTube · {quality}p",
            supports_streaming=True
        )

    except Exception as error:
        message = str(error).replace("<", "").replace(">", "")
        await event.respond(f"❌ Ошибка скачивания:\n{message[:1000]}")

    finally:
        if directory:
            shutil.rmtree(directory, ignore_errors=True)

        if status:
            try:
                await status.delete()
            except Exception:
                pass

# END YOUTUBE_PROGRESS_V2


async def main():
    global OWNER_ID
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
