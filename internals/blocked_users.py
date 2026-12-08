# -*- coding: utf-8 -*-
"""Заблокированные участники чатов.

Бот не воспринимает их совсем: не отвечает, не пишет отказов, не качает их
ссылки, не считает их голоса, не выбирает их в списках и не принимает их
в качестве цели команд. Единственное исключение — владелец бота, который
управляет блокировкой (/cmdblock, /cmdunblock, /cmdblocked).
"""

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

# Та же база, что и у прав на команды (command_rights.db в корне проекта).
DB_FILE = Path(__file__).resolve().parent.parent / "command_rights.db"

BLOCKED_USERS = set()   # {(chat_id, user_id)}: копия таблицы в памяти


@contextmanager
def _connect():
    conn = sqlite3.connect(str(DB_FILE), timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout=10000")
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with _connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS blocked_users (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                since INTEGER NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        rows = db.execute("SELECT chat_id, user_id FROM blocked_users").fetchall()
    BLOCKED_USERS.clear()
    BLOCKED_USERS.update((chat_id, user_id) for chat_id, user_id in rows)


def is_blocked(chat_id, user_id):
    return user_id is not None and (chat_id, user_id) in BLOCKED_USERS


def has_blocked(chat_id):
    """Есть ли в чате хоть один заблокированный (быстрая проверка)."""
    return any(c == chat_id for c, _ in BLOCKED_USERS)


def blocked_ids(chat_id):
    return {u for c, u in BLOCKED_USERS if c == chat_id}


def block(chat_id, user_id, name=""):
    with _connect() as db:
        db.execute(
            "INSERT INTO blocked_users (chat_id, user_id, name, since) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET name=excluded.name",
            (chat_id, user_id, name, int(time.time())),
        )
    BLOCKED_USERS.add((chat_id, user_id))


def unblock(chat_id, user_id):
    """True, если участник был заблокирован."""
    with _connect() as db:
        cursor = db.execute(
            "DELETE FROM blocked_users WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
    BLOCKED_USERS.discard((chat_id, user_id))
    return bool(cursor.rowcount)


def list_blocked(chat_id):
    with _connect() as db:
        return db.execute(
            "SELECT user_id, name FROM blocked_users WHERE chat_id=? ORDER BY since",
            (chat_id,),
        ).fetchall()


def filter_users(chat_id, users):
    """Убирает заблокированных из списка пользователей (объекты с .id)."""
    hidden = blocked_ids(chat_id)
    if not hidden:
        return users
    return [u for u in users if getattr(u, "id", None) not in hidden]
