# -*- coding: utf-8 -*-
"""Отдельный модуль журналирования команд Telegram."""

import sqlite3
import time
import re
from pathlib import Path
from datetime import datetime

from telethon import events

DB_PATH = Path(__file__).with_name("command_audit.db")
_SEEN_MESSAGE_KEYS = set()


def init_db():
    with sqlite3.connect(DB_PATH, timeout=10) as db:
        db.execute("PRAGMA busy_timeout=10000")
        db.execute("""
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
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_command_log_timestamp
            ON command_log(timestamp)
        """)


def log_command(event, text, command):
    """Записывает команду, не прерывая основной обработчик при ошибке."""
    try:
        message_id = getattr(event, "id", None)
        chat_id = getattr(event, "chat_id", None)

        # Одно сообщение Telegram учитывается только один раз.
        dedup_key = (chat_id, message_id)

        if message_id is not None and dedup_key in _SEEN_MESSAGE_KEYS:
            return

        sender = getattr(event, "sender", None)
        if sender is None:
            return

        if getattr(sender, "bot", False):
            return

        username = getattr(sender, "username", None)
        first = getattr(sender, "first_name", None) or ""
        last = getattr(sender, "last_name", None) or ""
        display_name = (first + " " + last).strip() or "Без имени"


        with sqlite3.connect(DB_PATH, timeout=10) as db:
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("""
                INSERT INTO command_log
                (timestamp, chat_id, user_id, username,
                 display_name, command, message)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                int(time.time()),
                getattr(event, "chat_id", None),
                getattr(event, "sender_id", None),
                username,
                display_name,
                command,
                (text or "")[:500]
            ))

        if message_id is not None:
            _SEEN_MESSAGE_KEYS.add(dedup_key)

            if len(_SEEN_MESSAGE_KEYS) > 10000:
                _SEEN_MESSAGE_KEYS.clear()
                _SEEN_MESSAGE_KEYS.add(dedup_key)

    except Exception as exc:
        print(f"[CMDLOG] Ошибка записи: {exc}")


async def command_log_handler(event, is_owner_event):
    """Формирует журнал текущего диалога или всех чатов."""
    if not is_owner_event(event):
        return

    args = (getattr(event, "raw_text", "") or "").strip().split()
    period = args[1].lower() if len(args) > 1 else "24h"

    periods = {
        "24h": 86400,
        "7d": 7 * 86400,
        "30d": 30 * 86400,
    }

    if period == "all":
        since = 0
        title = "за всё время"
    elif period in periods:
        since = int(time.time()) - periods[period]
        title = {
            "24h": "за последние 24 часа",
            "7d": "за последние 7 дней",
            "30d": "за последние 30 дней",
        }[period]
    else:
        await event.client.send_human_message(event.chat_id,
            "📋 Использование:\n"
            "/cmdlog 24h\n"
            "/cmdlog 7d\n"
            "/cmdlog 30d\n"
            "/cmdlog all"
        , reply_to=event.id)
        return

    if not DB_PATH.exists():
        await event.client.send_human_message(event.chat_id, "📭 Журнал пока пуст.", reply_to=event.id)
        return

    current_chat_id = getattr(event, "chat_id", None)

    try:
        me = await event.client.get_me()
        is_saved_messages = current_chat_id == me.id

        with sqlite3.connect(DB_PATH, timeout=10) as db:
            db.execute("PRAGMA busy_timeout=10000")

            if is_saved_messages:
                rows = db.execute("""
                    SELECT timestamp, chat_id, user_id, username,
                           display_name, command, message
                    FROM command_log
                    WHERE timestamp >= ?
                    ORDER BY timestamp DESC, id DESC
                    LIMIT 500
                """, (since,)).fetchall()
            else:
                rows = db.execute("""
                    SELECT timestamp, chat_id, user_id, username,
                           display_name, command, message
                    FROM command_log
                    WHERE timestamp >= ? AND chat_id = ?
                    ORDER BY timestamp DESC, id DESC
                    LIMIT 500
                """, (since, current_chat_id)).fetchall()

    except Exception as exc:
        await event.client.send_human_message(event.chat_id, f"❌ Ошибка чтения журнала: {exc}", reply_to=event.id)
        return

    if not rows:
        await event.client.send_human_message(event.chat_id, f"📭 Записей {title} нет.", reply_to=event.id)
        return

    # Объединяем одинаковые команды одного пользователя в пределах секунды.
    grouped = []
    indexes = {}

    for row in rows:
        ts, chat_id, user_id, username, display_name, command, message = row
        key = (ts, chat_id, user_id, command)

        if key in indexes:
            grouped[indexes[key]]["count"] += 1
            continue

        indexes[key] = len(grouped)
        grouped.append({
            "ts": ts,
            "chat_id": chat_id,
            "user_id": user_id,
            "username": username,
            "name": display_name or "Без имени",
            "command": command,
            "count": 1,
        })

    # Получаем названия чатов. Если Telegram не отдаёт название,
    # показываем ID, чтобы не потерять записи.
    chat_titles = {}

    for item in grouped:
        cid = item["chat_id"]

        if cid in chat_titles:
            continue

        try:
            entity = await event.client.get_entity(cid)
            name = (
                getattr(entity, "title", None)
                or " ".join(filter(None, [
                    getattr(entity, "first_name", None),
                    getattr(entity, "last_name", None),
                ]))
                or getattr(entity, "username", None)
            )
            chat_titles[cid] = name or f"Чат ID: {cid}"
        except Exception:
            chat_titles[cid] = f"Чат ID: {cid}"

    # Сохраняем порядок по последней активности каждого чата.
    chats = {}
    for item in grouped:
        chats.setdefault(item["chat_id"], []).append(item)

    lines = [
        "📋 ОБЩИЙ ЖУРНАЛ КОМАНД" if is_saved_messages
        else f"📋 ЖУРНАЛ КОМАНД · {chat_titles.get(current_chat_id, 'Текущий чат')}",
        f"📅 {title}",
        f"📊 Записей: {len(rows)} · Чатов: {len(chats)}",
        "",
    ]

    for cid, items in chats.items():
        chat_name = chat_titles.get(cid, f"Чат ID: {cid}")
        lines.extend([
            "━━━━━━━━━━━━━━━━",
            f"💬 {chat_name} · {sum(x['count'] for x in items)} команд",
            "━━━━━━━━━━━━━━━━",
        ])

        for item in items:
            dt = datetime.fromtimestamp(item["ts"]).strftime("%H:%M:%S")
            nick = (
                "@" + item["username"]
                if item["username"]
                else item["name"]
            )
            line = f"{dt} │ {nick} │ {item['command']}"

            if item["count"] > 1:
                line += f" ×{item['count']}"

            lines.append(line)

        lines.append("")

    report = "\n".join(lines)
    chunks = []
    current = ""

    for line in report.splitlines():
        if len(current) + len(line) + 1 > 3500:
            if current:
                chunks.append(current)
            current = ""

        current += line + "\n"

    if current:
        chunks.append(current)

    try:
        for i, chunk in enumerate(chunks, 1):
            prefix = f"Часть {i}/{len(chunks)}\n" if len(chunks) > 1 else ""
            await event.client.send_human_message("me", prefix + chunk)

        await event.client.send_human_message(event.chat_id,
            "✅ Отчёт отправлен в Избранное.\n"
            f"📊 Записей: {len(rows)} · Чатов: {len(chats)}\n"
            f"📅 {title}"
        , reply_to=event.id)
    except Exception as exc:
        await event.client.send_human_message(event.chat_id, f"❌ Ошибка отправки отчёта: {exc}", reply_to=event.id)

def register_command_logging(client, original_add_event_handler, is_owner_event):
    """Регистрирует обработчик журнала."""
    init_db()

    async def handler(event):
        await command_log_handler(event, is_owner_event)

    original_add_event_handler(
        handler,
        events.NewMessage(
            incoming=True,
            outgoing=True,
            pattern=r"^/cmdlog(?:@\w+)?(?:\s+.*)?$"
        )
    )


# COMMAND_AUDIT_CAPTURE_V2
async def register_command_audit_capture(client, original_add_event_handler):
    """Записывает входящие и исходящие команды независимо от обработчиков бота."""
    import asyncio

    init_db()

    async def audit_handler(event):
        try:
            text = (getattr(event, "raw_text", None) or "").strip()
            if not text.startswith("/"):
                return

            # Не записываем запросы самого журнала, чтобы не засорять отчёт.
            first_token = text.split(maxsplit=1)[0]
            command = first_token.split("@", 1)[0].lower()
            if command == "/cmdlog":
                return

            # Записываем только сообщения, похожие на команды.
            if not re.match(r"^/[A-Za-zА-Яа-яЁё0-9_]+(?:@\w+)?(?:\s|$)", text):
                return

            sender = await event.get_sender()
            if sender is None or getattr(sender, "bot", False):
                return

            username = getattr(sender, "username", None)
            first = getattr(sender, "first_name", None) or ""
            last = getattr(sender, "last_name", None) or ""
            display_name = (first + " " + last).strip() or "Без имени"

            chat_id = getattr(event, "chat_id", None)
            user_id = getattr(sender, "id", None)
            if user_id is None:
                user_id = getattr(event, "sender_id", None)

            with sqlite3.connect(DB_PATH, timeout=10) as db:
                db.execute("PRAGMA busy_timeout=10000")
                db.execute("""
                    INSERT INTO command_log
                    (timestamp, chat_id, user_id, username, display_name, command, message)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    int(time.time()),
                    chat_id,
                    user_id,
                    username,
                    display_name,
                    first_token,
                    text[:500],
                ))

            print(
                f"[CMDLOG] Записана команда {first_token!r}; "
                f"user_id={user_id}; chat_id={chat_id}"
            )
        except Exception as exc:
            print(f"[CMDLOG] Ошибка обработчика аудита: {exc}")

    # Без incoming/outgoing-фильтров: направление проверяется самим Telethon.
    original_add_event_handler(audit_handler, events.NewMessage())

