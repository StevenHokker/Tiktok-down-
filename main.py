import asyncio
import inspect
import re
import sqlite3
import time
from pathlib import Path
from types import MethodType

from telethon import TelegramClient, events
from config import API_ID, API_HASH, SESSION_NAME
from внутренняя_кухня.randomizer import choice as randomizer_choice
from права_и_доступы.denial_module import send_denial
from рабочие_команды.tiktok.downloader import download_video, download_photos
from рабочие_команды.youtube import download_youtube

OWNER_ID = None
START_TIME = None

client = TelegramClient(
    SESSION_NAME,
    API_ID,
    API_HASH,
    device_model="Xiaomi Poco F6",
    system_version="Android 16",
    app_version="Telethon 1.46.0",
    lang_code="ru",
    system_lang_code="ru-RU"
)


# ═══════════ ДОСТУП: белый список, права команд, владелец ═══════════

WHITELIST_DB = Path(__file__).with_name("whitelist.db")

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
    "/апокалипсис",

    "/download",
    "/cmdlog",
    "/fakenews",
    "/warcrime",
}

# COMMAND_RIGHTS_SYSTEM_V1

DIAGNOSTIC_COMMANDS = (
    "/diagnostics", "/selftest", "/discover",
    "/modules", "/map", "/cmdlog",
)

COMMAND_RIGHTS_DB = Path(__file__).with_name("command_rights.db")

KNOWN_COMMANDS = {
    "/pidor",
    "/суд",
    "/судьба",
    "/апокалипсис",
    "/проклятие",
    "/rep",
    "/repvote",
    "/reptop",
    "/addchat",
    "/removechat",
    "/chats",
    "/download",

    "/fakenews",
    "/cmdlog",
    "/warcrime",
    "/diagnostics",
    "/selftest",
    "/discover",
    "/modules",
    "/map",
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

        # AUTO_DISCOVERY_V2
        # Группы: /(?:команда1|команда2) и /(команда1|команда2)
        if tail.startswith("(?:"):
            offset = 3
        elif tail.startswith("(") and not tail.startswith("(?"):
            offset = 1
        else:
            offset = None

        if offset is not None:
            closing = tail.find(")")

            if closing == -1:
                continue

            group = tail[offset:closing]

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
    if command.lstrip("/") in ("+", "-"):
        return "/repvote"
    return "/" + command.lstrip("/").split("@", 1)[0].lower() if command else ""


def is_owner_event(event):
    # Пока ID владельца не определён, никого не считаем владельцем.
    if OWNER_ID is None:
        return False

    # Исходящие сообщения userbot принадлежат владельцу.
    return bool(getattr(event, "out", False)) or event.sender_id == OWNER_ID



def command_is_denied(chat_id, command):
    command = normalize_command(command)
    if not command:
        return False

    if command in DIAGNOSTIC_COMMANDS:
        return True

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



async def _whitelist_dispatch(callback, event):
    callback_name = getattr(callback, "__name__", "")


    text = (getattr(event, "raw_text", "") or "").strip()
    parts = text.split()

    command = parts[0].split("@")[0].lower() if parts else ""

    # COMMAND_AUDIT_LOG_V2: только известные команды
    if command in KNOWN_COMMANDS and command != "/cmdlog":
        from администрирование.command_logging import log_command
        log_command(event, text, command)

    management = command in {
        "/addchat", "/removechat", "/chats",
        "/cmdrights", "/cmdallow", "/cmddeny", "/cmdreset"
    }

    # Репутационное голосование не вызывает заглушки.
    is_reputation_vote = (
        event.is_group and text in {"+", "-"}
    )

    restricted = command_is_denied(event.chat_id, command)

    if (management or restricted or command in DIAGNOSTIC_COMMANDS) and not is_owner_event(event):
        if not is_reputation_vote:
            await send_denial(event, randomizer_choice, client=client)
        return


    # Проверка белого списка после проверки прав.
    if (
        callback_name not in (
            "handle_message",
            "handle_youtube_download",
            "diagnostics_command",
            "selftest_command",
            "command_log_handler",
            "discover_command",
            "modules_command",
            "map_command"
        )
        and not chat_allowed(event.chat_id)
        and not (management and is_owner_event(event))
    ):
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

    for builder, callback in getattr(client, "_event_builders", []):
        discovered.update(discover_event_commands(builder))

    # Не показываем служебные команды управления правами
    discovered.difference_update({
        "/cmdrights",
        "/cmdallow",
        "/cmddeny",
        "/cmdreset",
    })

    discovered.discard("/repbottom")
    KNOWN_COMMANDS.discard("/repbottom")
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
            "🩺 ДИАГНОСТИКА (всегда только создатель)": list(
                DIAGNOSTIC_COMMANDS
            ),
        }

        for cmd in sorted(KNOWN_COMMANDS):
            if cmd in groups["👑 УПРАВЛЕНИЕ БОТОМ"]:
                continue

            if cmd in DIAGNOSTIC_COMMANDS:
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
                    label = (
                        "+ / - — Голосование репутации"
                        if cmd == "/repvote" else cmd
                    )
                    lines.append(f"{branch} {label}")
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

    if target in DIAGNOSTIC_COMMANDS:
        await event.reply(
            "🩺 Диагностические команды всегда доступны "
            "только создателю и не настраиваются."
        )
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
        label = "+ / - (голосование репутации)" if target == "/repvote" else target
        await event.reply(f"🟢 {label} теперь доступна всем участникам.")
    else:
        label = "+ / - (голосование репутации)" if target == "/repvote" else target
        await event.reply(f"🔒 {label} теперь доступна только создателю.")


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


# Для диагностики (Project Core и /selftest) — живой словарь доступов.
_access_runtime = globals()


# ═══════════ РЕГИСТРАЦИЯ МОДУЛЕЙ ═══════════

from развлекательные_команды.pidor import register_pidor
from развлекательные_команды.predictions import register_predictions
from развлекательные_команды.court import register_court
from развлекательные_команды.warcrime import register_warcrime
from развлекательные_команды.reputation import register_reputation
from развлекательные_команды.treat import register_treat
from развлекательные_команды.fake_news import register_fake_news

register_pidor(client)
register_predictions(client)
register_court(client)
register_warcrime(client)
register_reputation(client)
register_treat(client)
register_fake_news(client)

from рабочие_команды.tiktok.handler import install_tiktok_handler
from рабочие_команды.youtube import install_youtube_handler

install_tiktok_handler(client, download_video, download_photos)
install_youtube_handler(client, download_youtube)

# Диагностика, самотест, журнал команд, обнаружение модулей.
from администрирование.diagnostics_module import register_diagnostics
from администрирование.selftest_module import register_selftest
from администрирование.command_logging import register_command_logging
from администрирование.message_diagnostics import install_message_diagnostics
from администрирование.project_discovery import register_discovery

register_diagnostics(client, _original_add_event_handler, is_owner_event, globals())
register_selftest(_original_add_event_handler, is_owner_event, globals())
register_command_logging(client, _original_add_event_handler, is_owner_event)

from внутренняя_кухня.human_behavior import install_human_behavior
install_human_behavior(client)

install_message_diagnostics(client)
register_discovery(client, _original_add_event_handler, is_owner_event)


async def main():
    global OWNER_ID, START_TIME
    START_TIME = time.monotonic()
    await client.start()

    from внутренняя_кухня.members_cache import start_members_refresher
    start_members_refresher(client)

    me = await client.get_me()
    OWNER_ID = me.id

    # Чистим права на команды, которых больше нет в коде.
    try:
        from права_и_доступы.rights_cleanup import prune_stale_rights
        removed = prune_stale_rights(
            COMMAND_RIGHTS_DB,
            set(refresh_known_commands()) | set(KNOWN_COMMANDS),
        )
        for chat_id, cmd in removed:
            print(f"🧹 Удалено устаревшее право: {cmd} (чат {chat_id})")
    except Exception as error:
        print(f"⚠️ Очистка прав пропущена: {error}")

    print()
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("🎉 ДОБРО ПОЖАЛОВАТЬ!")
    print("📥 TIKTOK DOWNLOADER ЗАПУЩЕН")
    print(f"👤 Аккаунт: {me.first_name}")
    print("🔎 Ожидаю ссылки TikTok...")
    print("🔧 Полная диагностика: /diagnostics")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print()

    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 БОТ ОСТАНОВЛЕН ПОЛЬЗОВАТЕЛЕМ")
