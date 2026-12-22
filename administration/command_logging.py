# -*- coding: utf-8 -*-
"""Журнал команд: кто, где, когда вызвал команду и чем это закончилось.

Что пишется на каждую команду:
  время, чат (с названием), пользователь, команда, текст сообщения,
  статус (ok / denied / ignored / error / interrupted), время выполнения
  и текст ошибки, если она была.

Просмотр (только владелец):
  /cmdlog                 текущий чат за 24 часа
  /cmdlog 7d              период: 12h, 24h, 7d, 30d, 2w, today, all
  /cmdlog errors          только ошибки (ещё: denied, ignored, ok)
  /cmdlog @user           только один пользователь
  /cmdlog /pidor          только одна команда
  /cmdlog stats 7d        статистика: топ команд, пользователей, статусы
  /cmdlog 7d 100          лимит строк (по умолчанию 300)
  Фильтры можно сочетать: /cmdlog 7d errors @user

В «Избранном» команда показывает журнал всех чатов, в остальных — только этого чата.
"""

import asyncio
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from telethon import events

from administration.bot_logging import chunk_text, get_logger

log = get_logger("cmd")

DB_PATH = Path(__file__).with_name("command_audit.db")

RUN = "run"
OK = "ok"
DENIED = "denied"
IGNORED = "ignored"
ERROR = "error"
INTERRUPTED = "interrupted"
UNKNOWN = "unknown"  # записи старого формата, где статус не сохранялся

STATUS_ICONS = {
    OK: "✅",
    DENIED: "🚫",
    IGNORED: "🔇",
    ERROR: "❌",
    INTERRUPTED: "⚠️",
    RUN: "⏳",
    UNKNOWN: "▫️",
}

STATUS_NAMES = {
    OK: "выполнено",
    DENIED: "отказано в доступе",
    IGNORED: "чат не в белом списке",
    ERROR: "ошибка",
    INTERRUPTED: "прервано",
    RUN: "выполняется",
    UNKNOWN: "без статуса",
}

STATUS_FILTERS = {
    "ok": {OK},
    "error": {ERROR, INTERRUPTED},
    "errors": {ERROR, INTERRUPTED},
    "err": {ERROR, INTERRUPTED},
    "ошибки": {ERROR, INTERRUPTED},
    "denied": {DENIED},
    "deny": {DENIED},
    "отказы": {DENIED},
    "ignored": {IGNORED},
    "ignore": {IGNORED},
    "игнор": {IGNORED},
}

STATS_WORDS = {"stats", "stat", "top", "стат", "статистика"}

DEFAULT_LIMIT = 300
MAX_LIMIT = 1000

_NEW_COLUMNS = {
    "chat_title": "TEXT",
    "status": "TEXT",
    "duration_ms": "INTEGER",
    "error": "TEXT",
}

# (chat_id, message_id) -> уже записано; защита от двойной записи,
# если одно сообщение обработали несколько обработчиков.
_SEEN = set()
# id записи -> короткое описание для строки лога при завершении
_PENDING = {}
_PERIOD_RE = re.compile(r"^(\d{1,4})([hdw])$")


# ══════════════════════════════════════════════
# БАЗА ДАННЫХ
# ══════════════════════════════════════════════

@contextmanager
def _db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout=10000")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Создаёт таблицу и дописывает новые колонки в старую базу."""
    with _db() as db:
        db.execute("PRAGMA journal_mode=WAL")

        table_existed = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='command_log'"
        ).fetchone() is not None

        db.execute("""
            CREATE TABLE IF NOT EXISTS command_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp INTEGER NOT NULL,
                chat_id INTEGER,
                chat_title TEXT,
                user_id INTEGER,
                username TEXT,
                display_name TEXT,
                command TEXT NOT NULL,
                message TEXT,
                status TEXT,
                duration_ms INTEGER,
                error TEXT
            )
        """)

        # База старого формата: дописываем новые колонки.
        existing = {row[1] for row in db.execute("PRAGMA table_info(command_log)")}
        migrated = False

        for name, kind in _NEW_COLUMNS.items():
            if name not in existing:
                db.execute(f"ALTER TABLE command_log ADD COLUMN {name} {kind}")
                migrated = True

        if migrated:
            db.execute(
                "UPDATE command_log SET status=? WHERE status IS NULL",
                (UNKNOWN,),
            )

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_command_log_timestamp
            ON command_log(timestamp)
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_command_log_chat
            ON command_log(chat_id, timestamp)
        """)

        # Процесс только что стартовал: всё, что «выполнялось», оборвалось.
        stale = db.execute(
            "UPDATE command_log SET status=? WHERE status=?",
            (INTERRUPTED, RUN),
        ).rowcount

    if migrated and table_existed:
        log.info("Журнал команд обновлён до нового формата")

    if stale:
        log.warning("Команд, прерванных остановкой бота: %d", stale)


# ══════════════════════════════════════════════
# ЗАПИСЬ
# ══════════════════════════════════════════════

def fmt_duration(ms):
    if ms is None:
        return ""
    if ms < 1000:
        return f"{ms} мс"
    seconds = ms / 1000
    if seconds < 60:
        return f"{seconds:.1f} с"
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} мин {rest} с"


async def _safe(awaitable, timeout=5):
    try:
        return await asyncio.wait_for(awaitable, timeout)
    except Exception:
        return None


def _entity_title(entity):
    if entity is None:
        return None

    title = getattr(entity, "title", None)
    if title:
        return title

    name = " ".join(filter(None, [
        getattr(entity, "first_name", None),
        getattr(entity, "last_name", None),
    ]))

    return name or getattr(entity, "username", None) or None


def _who(username, display_name):
    return "@" + username if username else (display_name or "Без имени")


def _emit(status, command, who, chat, duration_ms=None, error=None):
    """Строка в обычном логе бота (logs/bot.log)."""
    parts = [f"{STATUS_ICONS.get(status, '•')} {command}", who, f"«{chat}»"]

    if duration_ms is not None:
        parts.append(fmt_duration(duration_ms))

    if status in (DENIED, IGNORED):
        parts.append(STATUS_NAMES[status])

    if error:
        parts.append(error)

    line = " · ".join(parts)

    if status == IGNORED:
        log.debug("%s", line)
    elif status in (ERROR, INTERRUPTED):
        log.warning("%s", line)
    else:
        log.info("%s", line)


async def log_command(event, text, command, status=RUN):
    """Записывает команду и возвращает id записи.

    status=RUN — команда ещё выполняется, итог нужно передать в finish_command().
    Любой другой статус считается итоговым (denied, ignored).
    Ошибки записи журнала никогда не мешают самой команде.
    """
    try:
        message_id = getattr(event, "id", None)
        chat_id = getattr(event, "chat_id", None)
        key = (chat_id, message_id)

        if message_id is not None and key in _SEEN:
            return None

        sender = await _safe(event.get_sender())

        if sender is not None and getattr(sender, "bot", False):
            return None

        chat = await _safe(event.get_chat())

        user_id = getattr(sender, "id", None) or getattr(event, "sender_id", None)
        username = getattr(sender, "username", None)
        first = getattr(sender, "first_name", None) or ""
        last = getattr(sender, "last_name", None) or ""
        display_name = (first + " " + last).strip()

        if not display_name:
            display_name = f"ID {user_id}" if user_id else "Без имени"

        chat_title = _entity_title(chat) or f"Чат {chat_id}"

        with _db() as db:
            cursor = db.execute("""
                INSERT INTO command_log
                (timestamp, chat_id, chat_title, user_id, username,
                 display_name, command, message, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                int(time.time()),
                chat_id,
                chat_title,
                user_id,
                username,
                display_name,
                command,
                (text or "")[:500],
                status,
            ))
            row_id = cursor.lastrowid

        if message_id is not None:
            if len(_SEEN) > 10000:
                _SEEN.clear()
            _SEEN.add(key)

        who = _who(username, display_name)

        if status == RUN:
            _PENDING[row_id] = (command, who, chat_title)

            if len(_PENDING) > 1000:
                _PENDING.clear()
        else:
            _emit(status, command, who, chat_title)

        return row_id

    except Exception:
        log.warning("Не удалось записать команду %s в журнал", command, exc_info=True)
        return None


def finish_command(row_id, status, duration_ms=None, error=None):
    """Фиксирует итог команды, начатой через log_command(status=RUN)."""
    if row_id is None:
        return

    error = (error or "").strip()[:300] or None

    try:
        with _db() as db:
            db.execute(
                "UPDATE command_log SET status=?, duration_ms=?, error=? WHERE id=?",
                (status, duration_ms, error, row_id),
            )
    except Exception:
        log.warning("Не удалось обновить запись журнала #%s", row_id, exc_info=True)

    context = _PENDING.pop(row_id, None)

    if context:
        command, who, chat = context
        _emit(status, command, who, chat, duration_ms, error)


# ══════════════════════════════════════════════
# РАЗБОР АРГУМЕНТОВ /cmdlog
# ══════════════════════════════════════════════

def _plural(n, one, few, many):
    n = abs(n) % 100
    if 11 <= n <= 14:
        return many
    last = n % 10
    if last == 1:
        return one
    if 2 <= last <= 4:
        return few
    return many


def _period_title(count, unit):
    names = {
        "h": ("час", "часа", "часов", "последний"),
        "d": ("день", "дня", "дней", "последний"),
        "w": ("неделю", "недели", "недель", "последнюю"),
    }
    one, few, many, last = names[unit]

    if count == 1:
        return f"за {last} {one}"

    return f"за последние {count} {_plural(count, one, few, many)}"


def usage_text():
    return (
        "📋 ЖУРНАЛ КОМАНД\n"
        "\n"
        "/cmdlog — этот чат, 24 часа\n"
        "/cmdlog 7d — период: 12h, 7d, 30d, 2w, today, all\n"
        "/cmdlog errors — только ошибки (ещё: denied, ignored, ok)\n"
        "/cmdlog @user — один пользователь\n"
        "/cmdlog /pidor — одна команда\n"
        "/cmdlog stats 7d — статистика\n"
        "/cmdlog 7d 100 — не больше 100 строк\n"
        "\n"
        "Фильтры сочетаются: /cmdlog 7d errors @user\n"
        "В «Избранном» — журнал всех чатов."
    )


def parse_args(text):
    """Разбирает аргументы /cmdlog. Возвращает (параметры, непонятные слова)."""
    now = int(time.time())
    query = {
        "since": now - 86400,
        "title": "за последние 24 часа",
        "stats": False,
        "statuses": None,
        "status_label": None,
        "user": None,
        "command": None,
        "limit": DEFAULT_LIMIT,
    }
    unknown = []

    for raw in (text or "").split()[1:]:
        token = raw.lower()
        match = _PERIOD_RE.match(token)

        if token in ("all", "все"):
            query["since"] = 0
            query["title"] = "за всё время"
        elif token in ("today", "сегодня"):
            midnight = datetime.now().replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            query["since"] = int(midnight.timestamp())
            query["title"] = "за сегодня"
        elif match:
            count, unit = int(match.group(1)), match.group(2)
            seconds = {"h": 3600, "d": 86400, "w": 7 * 86400}[unit]
            query["since"] = now - count * seconds
            query["title"] = _period_title(count, unit)
        elif token in STATS_WORDS:
            query["stats"] = True
        elif token in STATUS_FILTERS:
            query["statuses"] = STATUS_FILTERS[token]
            query["status_label"] = token
        elif token.startswith("@") and len(token) > 1:
            query["user"] = token[1:]
        elif token.startswith("/") and len(token) > 1:
            query["command"] = "/" + token.lstrip("/").split("@", 1)[0]
        elif token.isdigit():
            query["limit"] = max(1, min(MAX_LIMIT, int(token)))
        else:
            unknown.append(raw)

    return query, unknown


def _where(query, chat_id):
    where = ["timestamp >= ?"]
    params = [query["since"]]

    if chat_id is not None:
        where.append("chat_id = ?")
        params.append(chat_id)

    if query["statuses"]:
        marks = ",".join("?" * len(query["statuses"]))
        where.append(f"COALESCE(status, '{UNKNOWN}') IN ({marks})")
        params.extend(sorted(query["statuses"]))

    if query["user"]:
        where.append(
            "(LOWER(COALESCE(username, '')) = ? "
            "OR LOWER(COALESCE(display_name, '')) LIKE ?)"
        )
        params.extend([query["user"], query["user"] + "%"])

    if query["command"]:
        where.append("LOWER(command) = ?")
        params.append(query["command"])

    return " AND ".join(where), params


def _filters_line(query):
    parts = [query["title"]]

    if query["status_label"]:
        names = sorted(STATUS_NAMES[s] for s in query["statuses"])
        parts.append("статус: " + " / ".join(names))

    if query["user"]:
        parts.append(f"пользователь: {query['user']}")

    if query["command"]:
        parts.append(f"команда: {query['command']}")

    return " · ".join(parts)


# ══════════════════════════════════════════════
# ОТЧЁТЫ
# ══════════════════════════════════════════════

async def _chat_titles(client, rows):
    """Название чата: сохранённое в записи, иначе спрашиваем Telegram."""
    titles = {}

    for row in rows:
        chat_id, title = row["chat_id"], row["chat_title"]

        if title:
            titles.setdefault(chat_id, title)

    for row in rows:
        chat_id = row["chat_id"]

        if chat_id in titles:
            continue

        entity = await _safe(client.get_entity(chat_id))
        titles[chat_id] = _entity_title(entity) or f"Чат ID: {chat_id}"

    return titles


def _row_dicts(cursor):
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _group_rows(rows):
    """Одинаковые команды одного пользователя в одну секунду — одной строкой ×N."""
    grouped = []
    indexes = {}

    for row in rows:
        status = row["status"] or UNKNOWN
        key = (
            row["timestamp"], row["chat_id"], row["user_id"],
            row["command"], status,
        )

        if key in indexes:
            grouped[indexes[key]]["count"] += 1
            continue

        indexes[key] = len(grouped)
        grouped.append({**row, "status": status, "count": 1})

    return grouped


def build_list_report(rows, titles, query, total, is_global, chat_title):
    grouped = _group_rows(rows)

    chats = {}
    for item in grouped:
        chats.setdefault(item["chat_id"], []).append(item)

    days = {
        datetime.fromtimestamp(item["timestamp"]).date() for item in grouped
    }
    multi_day = len(days) > 1

    lines = [
        "📋 ОБЩИЙ ЖУРНАЛ КОМАНД" if is_global
        else f"📋 ЖУРНАЛ КОМАНД · {chat_title}",
        f"📅 {_filters_line(query)}",
        f"📊 Записей: {len(rows)}"
        + (f" из {total}" if total > len(rows) else "")
        + f" · Чатов: {len(chats)}",
    ]

    for chat_id, items in chats.items():
        count = sum(item["count"] for item in items)
        name = titles.get(chat_id, f"Чат ID: {chat_id}")

        lines.extend([
            "",
            "━━━━━━━━━━━━━━━━",
            f"💬 {name} · {count} "
            + _plural(count, "команда", "команды", "команд"),
            "━━━━━━━━━━━━━━━━",
        ])

        current_day = None

        for item in items:
            moment = datetime.fromtimestamp(item["timestamp"])

            if multi_day and moment.date() != current_day:
                current_day = moment.date()
                lines.append(f"📆 {moment.strftime('%d.%m.%Y')}")

            nick = _who(item["username"], item["display_name"])
            icon = STATUS_ICONS.get(item["status"], "•")
            line = f"{moment.strftime('%H:%M:%S')} {icon} {nick} · {item['command']}"

            if item["count"] > 1:
                line += f" ×{item['count']}"

            if item["duration_ms"] is not None and item["duration_ms"] >= 1000:
                line += f" · {fmt_duration(item['duration_ms'])}"

            lines.append(line)

            if item["error"]:
                lines.append(f"   └ {item['error'][:120]}")

    return "\n".join(lines)


def _top_lines(rows, label):
    if not rows:
        return []

    lines = ["", label]

    for index, (name, count, avg_ms) in enumerate(rows, 1):
        line = f"{index}. {name} — {count}"

        if avg_ms is not None and avg_ms >= 1000:
            line += f" (ср. {fmt_duration(int(avg_ms))})"

        lines.append(line)

    return lines


def build_stats_report(db, query, chat_id, is_global, chat_title, titles_lookup):
    where, params = _where(query, chat_id)

    total = db.execute(
        f"SELECT COUNT(*) FROM command_log WHERE {where}", params
    ).fetchone()[0]

    lines = [
        "📊 СТАТИСТИКА КОМАНД" if is_global
        else f"📊 СТАТИСТИКА КОМАНД · {chat_title}",
        f"📅 {_filters_line(query)}",
    ]

    if not total:
        lines.append("")
        lines.append("📭 Записей нет.")
        return "\n".join(lines)

    by_status = db.execute(
        f"SELECT COALESCE(status, '{UNKNOWN}'), COUNT(*) FROM command_log "
        f"WHERE {where} GROUP BY 1 ORDER BY 2 DESC", params
    ).fetchall()

    lines.append("")
    lines.append(f"Всего: {total}")
    lines.append(" · ".join(
        f"{STATUS_ICONS.get(status, '•')} {count}" for status, count in by_status
    ))

    commands = db.execute(
        f"SELECT command, COUNT(*), AVG(duration_ms) FROM command_log "
        f"WHERE {where} GROUP BY command ORDER BY 2 DESC, 1 LIMIT 10", params
    ).fetchall()
    lines.extend(_top_lines(commands, "🔝 Команды"))

    users = db.execute(
        f"SELECT COALESCE('@' || MAX(username), MAX(display_name), 'ID ' || user_id), "
        f"COUNT(*), NULL FROM command_log WHERE {where} "
        f"GROUP BY user_id ORDER BY 2 DESC LIMIT 10", params
    ).fetchall()
    lines.extend(_top_lines(users, "👥 Пользователи"))

    if is_global:
        chats = db.execute(
            f"SELECT chat_id, COUNT(*), NULL FROM command_log "
            f"WHERE {where} GROUP BY chat_id ORDER BY 2 DESC LIMIT 10", params
        ).fetchall()
        named = [(titles_lookup(cid), count, avg) for cid, count, avg in chats]
        lines.extend(_top_lines(named, "💬 Чаты"))

    failed = db.execute(
        f"SELECT command, COUNT(*), NULL FROM command_log "
        f"WHERE {where} AND status IN ('{ERROR}', '{INTERRUPTED}') "
        f"GROUP BY command ORDER BY 2 DESC LIMIT 5", params
    ).fetchall()
    lines.extend(_top_lines(failed, "❌ Чаще всего падают"))

    return "\n".join(lines)


# ══════════════════════════════════════════════
# ОБРАБОТЧИК /cmdlog
# ══════════════════════════════════════════════

async def command_log_handler(event, is_owner_event):
    """Формирует журнал текущего чата или всех чатов и шлёт его в «Избранное»."""
    if not is_owner_event(event):
        return

    client = event.client
    # кто вызвал, тому и отправляем: свои сообщения в Избранное, второму аккаунту в личку
    dest = "me" if getattr(event, "out", True) else event.sender_id
    text = (getattr(event, "raw_text", "") or "").strip()
    query, unknown = parse_args(text)

    async def reply(message):
        await client.send_human_message(event.chat_id, message, reply_to=event.id)

    if unknown:
        await reply(
            "❓ Не понял: " + ", ".join(unknown) + "\n\n" + usage_text()
        )
        return

    if not DB_PATH.exists():
        await reply("📭 Журнал пока пуст.")
        return

    current_chat_id = getattr(event, "chat_id", None)

    try:
        me = await client.get_me()
        is_saved_messages = current_chat_id in (me.id, getattr(event, "sender_id", me.id))
        scope_chat = None if is_saved_messages else current_chat_id
        chat_title = None

        if not is_saved_messages:
            chat_title = _entity_title(await _safe(event.get_chat())) or "Текущий чат"

        with _db() as db:
            where, params = _where(query, scope_chat)

            if query["stats"]:
                titles = {}

                def lookup(cid):
                    return titles.get(cid, f"Чат ID: {cid}")

                if is_saved_messages:
                    for cid, saved in db.execute(
                        "SELECT chat_id, MAX(chat_title) FROM command_log "
                        "GROUP BY chat_id"
                    ):
                        if saved:
                            titles[cid] = saved

                report = build_stats_report(
                    db, query, scope_chat, is_saved_messages, chat_title, lookup
                )
                rows = None
                total = 0
            else:
                total = db.execute(
                    f"SELECT COUNT(*) FROM command_log WHERE {where}", params
                ).fetchone()[0]

                cursor = db.execute(
                    f"SELECT id, timestamp, chat_id, chat_title, user_id, username, "
                    f"display_name, command, message, status, duration_ms, error "
                    f"FROM command_log WHERE {where} "
                    f"ORDER BY timestamp DESC, id DESC LIMIT ?",
                    params + [query["limit"]],
                )
                rows = _row_dicts(cursor)
                report = None

        if rows is not None:
            if not rows:
                await reply(f"📭 Записей нет · {_filters_line(query)}")
                return

            titles = await _chat_titles(client, rows)
            report = build_list_report(
                rows, titles, query, total, is_saved_messages, chat_title
            )

    except Exception as error:
        log.exception("Ошибка чтения журнала команд")
        await reply(f"❌ Ошибка чтения журнала: {type(error).__name__}: {error}")
        return

    try:
        chunks = chunk_text(report)

        for index, chunk in enumerate(chunks, 1):
            prefix = f"Часть {index}/{len(chunks)}\n" if len(chunks) > 1 else ""
            await client.send_human_message(dest, prefix + chunk, parse_mode=None)

        if not is_saved_messages:
            await reply(
                "✅ Отчёт отправлен.\n"
                f"📅 {_filters_line(query)}"
            )
    except Exception as error:
        log.exception("Не удалось отправить отчёт журнала команд")
        await reply(f"❌ Ошибка отправки отчёта: {type(error).__name__}: {error}")


def register_command_logging(client, original_add_event_handler, is_owner_event):
    """Подготавливает базу и регистрирует /cmdlog."""
    init_db()

    async def command_log_entry(event):
        await command_log_handler(event, is_owner_event)

    original_add_event_handler(
        command_log_entry,
        events.NewMessage(
            incoming=True,
            outgoing=True,
            pattern=r"^/cmdlog(?:@\w+)?(?:\s+.*)?$",
        ),
    )
