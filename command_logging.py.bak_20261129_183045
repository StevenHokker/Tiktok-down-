# -*- coding: utf-8 -*-
"""Отдельный модуль журналирования команд Telegram."""

import sqlite3
import time
from pathlib import Path
from datetime import datetime

from telethon import events

DB_PATH = Path(__file__).with_name("command_audit.db")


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
        sender = getattr(event, "sender", None)
        if sender is None:
            return

        if getattr(sender, "bot", False):
            return

        username = getattr(sender, "username", None)
        first = getattr(sender, "first_name", None) or ""
        last = getattr(sender, "last_name", None) or ""
        display_name = (first + " " + last).strip() or "Без имени"

        init_db()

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
    except Exception as exc:
        print(f"[CMDLOG] Ошибка записи: {exc}")


async def command_log_handler(event, is_owner_event):
    """Отчёт доступен исключительно создателю userbot."""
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
        await event.reply(
            "📋 Использование:\n"
            "/cmdlog 24h\n/cmdlog 7d\n"
            "/cmdlog 30d\n/cmdlog all"
        )
        return

    if not DB_PATH.exists():
        await event.reply("📭 Журнал пока пуст.")
        return

    try:
        with sqlite3.connect(DB_PATH, timeout=10) as db:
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
        await event.reply(f"📭 Записей {title} нет.")
        return

    lines = [
        "📋 ЖУРНАЛ КОМАНД",
        f"Период: {title}",
        f"Записей: {len(rows)}",
        ""
    ]

    for ts, chat_id, user_id, username, name, command, message in rows:
        dt = datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M:%S")
        nick = f"@{username}" if username else name

        lines.extend([
            f"🕒 {dt}",
            f"👤 {nick}",
            f"🪪 {name}",
            f"🆔 User ID: {user_id}",
            f"💬 Chat ID: {chat_id}",
            f"⚙️ {command}",
        ])

        if message and message.strip() != command:
            lines.append(f"📝 {message[:160]}")

        lines.append("")

    report = "\n".join(lines)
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
        for i, chunk in enumerate(chunks, 1):
            prefix = f"Часть {i}/{len(chunks)}\n" if len(chunks) > 1 else ""
            await event.client.send_message("me", prefix + chunk)

        await event.reply(
            f"✅ Отчёт отправлен в Избранное.\n"
            f"📊 Записей: {len(rows)}\n📅 {title}"
        )
    except Exception as exc:
        await event.reply(f"❌ Ошибка отправки отчёта: {exc}")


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
