# -*- coding: utf-8 -*-
"""Просмотр лога бота из Telegram (только владелец).

  /botlog              последние 30 записей bot.log
  /botlog 100          последние 100 (максимум 300)
  /botlog errors       последние предупреждения и ошибки с трейсбеками
  /botlog file         прислать файлы логов в «Избранное»

Отчёт приходит в «Избранное», в чат с командой — короткое подтверждение.
"""

from datetime import date

from telethon import events

from administration.bot_logging import (
    ERROR_LOG,
    MAIN_LOG,
    chunk_text,
    describe_logs,
    get_logger,
    read_entries,
)

log = get_logger("botlog")

DEFAULT_LIMIT = 30
MAX_LIMIT = 300
MAX_TRACE_LINES = 8

LEVEL_ICONS = {
    "DEBUG": "🔹",
    "INFO": "ℹ️",
    "WARN": "⚠️",
    "ERROR": "❌",
    "CRIT": "🔥",
}

ERROR_WORDS = {"errors", "error", "err", "ошибки"}
FILE_WORDS = {"file", "files", "файл"}


def usage_text():
    return (
        "📜 ЖУРНАЛ БОТА\n"
        "\n"
        "/botlog — последние 30 записей\n"
        "/botlog 100 — последние 100 (максимум 300)\n"
        "/botlog errors — предупреждения и ошибки\n"
        "/botlog file — файлы логов в Избранное"
    )


def _size(num):
    value = float(num)
    for unit in ("Б", "КБ", "МБ"):
        if value < 1024 or unit == "МБ":
            return f"{value:.0f} {unit}" if unit == "Б" else f"{value:.1f} {unit}"
        value /= 1024


def _shorten_trace(text):
    """Длинный трейсбек сокращается до начала записи и последних строк."""
    lines = text.split("\n")

    if len(lines) <= MAX_TRACE_LINES + 2:
        return text

    return "\n".join(
        [lines[0], "   …"] + lines[-MAX_TRACE_LINES:]
    )


def render_entry(entry):
    day, clock, level, name, text = entry
    today = date.today().isoformat()
    stamp = clock if day == today else f"{day[8:10]}.{day[5:7]} {clock}"
    icon = LEVEL_ICONS.get(level, "•")

    return f"{stamp} {icon} {name} │ {_shorten_trace(text)}"


async def bot_log_handler(event, is_owner_event):
    if not is_owner_event(event):
        return

    client = event.client
    # кто вызвал, тому и отправляем: свои сообщения в Избранное, второму аккаунту в личку
    dest = "me" if getattr(event, "out", True) else event.sender_id
    args = (getattr(event, "raw_text", "") or "").strip().split()[1:]

    only_errors = False
    as_file = False
    limit = DEFAULT_LIMIT
    unknown = []

    for raw in args:
        token = raw.lower()

        if token in ERROR_WORDS:
            only_errors = True
        elif token in FILE_WORDS:
            as_file = True
        elif token.isdigit():
            limit = max(1, min(MAX_LIMIT, int(token)))
        else:
            unknown.append(raw)

    async def reply(message):
        await client.send_human_message(event.chat_id, message, reply_to=event.id)

    if unknown:
        await reply("❓ Не понял: " + ", ".join(unknown) + "\n\n" + usage_text())
        return

    me = await client.get_me()
    is_saved_messages = event.chat_id in (me.id, getattr(event, "sender_id", me.id))

    try:
        if as_file:
            files = [p for p in (MAIN_LOG, ERROR_LOG) if p.exists() and p.stat().st_size]

            if not files:
                await reply("📭 Файлов логов пока нет.")
                return

            for path in files:
                await client.send_file(dest, str(path), caption=f"📜 {path.name}")

            if not is_saved_messages:
                await reply("✅ Файлы логов отправлены.")
            return

        source = ERROR_LOG if only_errors else MAIN_LOG
        entries = read_entries(source, limit)

        if not entries:
            await reply(
                "✅ Ошибок и предупреждений нет." if only_errors
                else "📭 Журнал бота пока пуст."
            )
            return

        title = "ПРЕДУПРЕЖДЕНИЯ И ОШИБКИ" if only_errors else "ЖУРНАЛ БОТА"
        sizes = " · ".join(f"{name} {_size(size)}" for name, size in describe_logs())

        report = "\n".join(
            [f"📜 {title} · {len(entries)} записей", f"📁 {sizes}", ""]
            + [render_entry(entry) for entry in entries]
        )

        chunks = chunk_text(report)

        for index, chunk in enumerate(chunks, 1):
            prefix = f"Часть {index}/{len(chunks)}\n" if len(chunks) > 1 else ""
            await client.send_human_message(dest, prefix + chunk, parse_mode=None)

        if not is_saved_messages:
            await reply(f"✅ Отправил: {len(entries)} записей.")

    except Exception as error:
        log.exception("Ошибка команды /botlog")
        await reply(f"❌ Не удалось показать лог: {type(error).__name__}: {error}")


def register_log_viewer(client, original_add_event_handler, is_owner_event):
    """Регистрирует /botlog."""

    async def bot_log_entry(event):
        await bot_log_handler(event, is_owner_event)

    original_add_event_handler(
        bot_log_entry,
        events.NewMessage(
            incoming=True,
            outgoing=True,
            pattern=r"^/botlog(?:@\w+)?(?:\s+.*)?$",
        ),
    )
