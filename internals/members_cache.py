# -*- coding: utf-8 -*-
"""Кэш полного списка участников чатов в SQLite.

Список читается целиком (не первые 500) и обновляется раз в 12 часов:
лениво при вызове команды и фоновой задачей start_members_refresher().
"""

import asyncio
import sqlite3
import time
from pathlib import Path

from telethon.tl.types import User

from administration.bot_logging import get_logger
from internals import blocked_users

log = get_logger("members")

DB_FILE = Path(__file__).with_name("chat_members.sqlite3")

REFRESH_SECONDS = 12 * 60 * 60     # как часто обновлять список
CHECK_INTERVAL = 10 * 60           # как часто фон проверяет, что пора
CHAT_PAUSE = 15                    # пауза между чатами в фоне
IDLE_DAYS = 14                     # чаты без команд фон не обновляет
FALLBACK_LIMIT = 500               # старое поведение, если чтение не удалось

_locks = {}
_refresher_task = None


def _connect():
    conn = sqlite3.connect(str(DB_FILE), timeout=10)
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS chat_members (
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            first_name TEXT,
            last_name TEXT,
            username TEXT,
            is_bot INTEGER NOT NULL DEFAULT 0,
            is_deleted INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS chat_sync (
            chat_id INTEGER PRIMARY KEY,
            synced_at INTEGER NOT NULL DEFAULT 0,
            attempted_at INTEGER NOT NULL DEFAULT 0,
            last_used INTEGER NOT NULL DEFAULT 0,
            member_count INTEGER NOT NULL DEFAULT 0
        )
    """)
    return conn


def _touch_and_get_synced(chat_id):
    """Помечает чат как используемый и возвращает время последней синхронизации."""
    now = int(time.time())
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO chat_sync (chat_id) VALUES (?)",
                (chat_id,),
            )
            conn.execute(
                "UPDATE chat_sync SET last_used=? WHERE chat_id=?",
                (now, chat_id),
            )
        row = conn.execute(
            "SELECT synced_at FROM chat_sync WHERE chat_id=?", (chat_id,)
        ).fetchone()
        return row[0] if row else 0
    finally:
        conn.close()


def _mark_attempt(chat_id):
    conn = _connect()
    try:
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO chat_sync (chat_id) VALUES (?)",
                (chat_id,),
            )
            conn.execute(
                "UPDATE chat_sync SET attempted_at=? WHERE chat_id=?",
                (int(time.time()), chat_id),
            )
    finally:
        conn.close()


def _load(chat_id):
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT user_id, first_name, last_name, username, is_bot, is_deleted "
            "FROM chat_members WHERE chat_id=?",
            (chat_id,),
        ).fetchall()
    finally:
        conn.close()

    return [
        User(
            id=r[0],
            first_name=r[1],
            last_name=r[2],
            username=r[3],
            bot=bool(r[4]),
            deleted=bool(r[5]),
        )
        for r in rows
    ]


def _save(chat_id, users):
    rows = []
    seen = set()
    for u in users:
        uid = getattr(u, "id", None)
        if uid is None or uid in seen:
            continue
        seen.add(uid)
        rows.append((
            chat_id,
            uid,
            getattr(u, "first_name", None),
            getattr(u, "last_name", None),
            getattr(u, "username", None),
            int(bool(getattr(u, "bot", False))),
            int(bool(getattr(u, "deleted", False))),
        ))

    now = int(time.time())
    conn = _connect()
    try:
        with conn:
            # Список заменяется целиком: вышедшие участники пропадают.
            conn.execute("DELETE FROM chat_members WHERE chat_id=?", (chat_id,))
            conn.executemany(
                "INSERT INTO chat_members "
                "(chat_id, user_id, first_name, last_name, username, "
                " is_bot, is_deleted) VALUES (?,?,?,?,?,?,?)",
                rows,
            )
            conn.execute(
                "INSERT INTO chat_sync "
                "(chat_id, synced_at, attempted_at, member_count) "
                "VALUES (?,?,?,?) "
                "ON CONFLICT(chat_id) DO UPDATE SET "
                "synced_at=excluded.synced_at, "
                "attempted_at=excluded.attempted_at, "
                "member_count=excluded.member_count",
                (chat_id, now, now, len(rows)),
            )
    finally:
        conn.close()


def _due_chats():
    now = int(time.time())
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT chat_id FROM chat_sync "
            "WHERE last_used > ? AND synced_at < ? AND attempted_at < ?",
            (
                now - IDLE_DAYS * 86400,
                now - REFRESH_SECONDS,
                now - REFRESH_SECONDS,
            ),
        ).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


async def _fetch_all(client, chat_id):
    users = await client.get_participants(chat_id, limit=None)
    total = getattr(users, "total", None)

    # В больших супергруппах обычное чтение может вернуть не всех.
    if total and len(users) < total * 0.95:
        try:
            more = await client.get_participants(
                chat_id, limit=None, aggressive=True
            )
            if len(more) > len(users):
                users = more
        except Exception as error:
            log.warning("Чат %s: расширенное чтение участников не удалось: %s", chat_id, error)

    return list(users)


def _lock_for(chat_id):
    key = (id(asyncio.get_running_loop()), chat_id)
    lock = _locks.get(key)
    if lock is None:
        lock = _locks[key] = asyncio.Lock()
    return lock


async def get_chat_members(client, chat_id, force=False):
    """Участники чата без заблокированных (бот их не воспринимает)."""
    users = await _get_all_members(client, chat_id, force)
    return blocked_users.filter_users(chat_id, list(users))


async def _get_all_members(client, chat_id, force=False):
    """Возвращает всех участников чата из кэша; обновляет, если прошло 12 часов."""
    synced = await asyncio.to_thread(_touch_and_get_synced, chat_id)

    if not force and synced and time.time() - synced < REFRESH_SECONDS:
        cached = await asyncio.to_thread(_load, chat_id)
        if cached:
            return cached

    async with _lock_for(chat_id):
        # Пока ждали замок, другой запрос мог уже всё обновить.
        synced = await asyncio.to_thread(_touch_and_get_synced, chat_id)
        if not force and synced and time.time() - synced < REFRESH_SECONDS:
            cached = await asyncio.to_thread(_load, chat_id)
            if cached:
                return cached

        await asyncio.to_thread(_mark_attempt, chat_id)

        try:
            users = await _fetch_all(client, chat_id)
            if not users:
                raise RuntimeError("пустой список участников")
            await asyncio.to_thread(_save, chat_id, users)
            log.info("Чат %s: обновлено участников: %d", chat_id, len(users))
            return await asyncio.to_thread(_load, chat_id)
        except Exception as error:
            log.warning("Чат %s: обновление участников не удалось: %s", chat_id, error)

            cached = await asyncio.to_thread(_load, chat_id)
            if cached:
                return cached  # старый список лучше, чем ничего

            # Кэша ещё нет и прочитать всех не вышло: старое поведение.
            return await client.get_participants(chat_id, limit=FALLBACK_LIMIT)


async def _refresher(client):
    while True:
        await asyncio.sleep(CHECK_INTERVAL)
        try:
            due = await asyncio.to_thread(_due_chats)
        except Exception as error:
            log.exception("Ошибка проверки списков участников")
            continue

        for chat_id in due:
            try:
                await get_chat_members(client, chat_id, force=True)
            except Exception as error:
                log.warning("Фоновое обновление чата %s не удалось: %s", chat_id, error)
            await asyncio.sleep(CHAT_PAUSE)


def start_members_refresher(client):
    """Запускает фоновое обновление списков раз в 12 часов (один раз)."""
    global _refresher_task
    if _refresher_task is not None and not _refresher_task.done():
        return
    _refresher_task = asyncio.ensure_future(_refresher(client))
    log.info("Кэш участников: фоновое обновление раз в 12 часов включено")


def forget_chat(chat_id):
    """Удаляет кэш участников чата. Возвращает число удалённых записей."""
    conn = _connect()
    try:
        with conn:
            removed = conn.execute(
                "DELETE FROM chat_members WHERE chat_id=?", (chat_id,)
            ).rowcount
            conn.execute("DELETE FROM chat_sync WHERE chat_id=?", (chat_id,))
        return removed
    finally:
        conn.close()
