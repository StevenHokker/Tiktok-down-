# -*- coding: utf-8 -*-
"""Компактное хранение почасовой статистики: одна строка на чат, час и участника.

Слова за час лежат в одном BLOB: пары varint (word_id, сколько раз).
msgs и words остаются как представления (VIEW), поэтому читающие запросы не меняются.
"""
import json
import sqlite3
from pathlib import Path


def pack(words):
    out = bytearray()
    for pair in sorted(words.items()):
        for n in pair:
            if n < 0:
                raise ValueError("отрицательное значение в статистике")
            while n > 127:
                out.append(n & 127 | 128)
                n >>= 7
            out.append(n)
    return bytes(out)


def unpack(blob):
    nums, n, shift = [], 0, 0
    for b in blob:
        n |= (b & 127) << shift
        if b & 128:
            shift += 7
        else:
            nums.append(n)
            n, shift = 0, 0
    return dict(zip(nums[::2], nums[1::2]))


def register(conn):
    """Нужно на каждом подключении, которое читает words."""
    conn.create_function("stat_words", 1, lambda b: json.dumps(unpack(b)), deterministic=True)


def add(conn, chat, hour, user, cnt=0, words=None):
    """Прибавляет (или вычитает) счётчики одной строки. Нулевые значения удаляются."""
    key = (chat, hour, user)
    row = conn.execute("SELECT cnt, words FROM activity WHERE chat_id=? AND hour=? AND user_id=?", key).fetchone()
    total, have = (row[0], unpack(row[1])) if row else (0, {})
    total = max(0, total + cnt)
    for w, n in (words or {}).items():
        have[w] = have.get(w, 0) + n
        if have[w] <= 0:
            del have[w]
    if total or have:
        conn.execute("INSERT OR REPLACE INTO activity (chat_id, hour, user_id, cnt, words) VALUES (?,?,?,?,?)",
                     key + (total, pack(have)))
    elif row:
        conn.execute("DELETE FROM activity WHERE chat_id=? AND hour=? AND user_id=?", key)


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS activity (
        chat_id INTEGER NOT NULL, hour INTEGER NOT NULL, user_id INTEGER NOT NULL,
        cnt INTEGER NOT NULL, words BLOB NOT NULL,
        PRIMARY KEY (chat_id, hour, user_id)) WITHOUT ROWID""")


def _views(conn):
    conn.execute("CREATE VIEW IF NOT EXISTS msgs AS "
                 "SELECT chat_id, hour, user_id, cnt FROM activity WHERE cnt > 0")
    conn.execute("CREATE VIEW IF NOT EXISTS words AS "
                 "SELECT a.chat_id AS chat_id, a.hour AS hour, a.user_id AS user_id, "
                 "CAST(j.key AS INTEGER) AS word_id, j.value AS cnt "
                 "FROM activity a, json_each(stat_words(a.words)) j")


def _backup(conn, path):
    """Копия базы до переделки. Уже существующую копию не перезаписывает."""
    if path.exists():
        return
    tmp = path.with_name(path.name + ".part")
    tmp.unlink(missing_ok=True)
    dst = sqlite3.connect(str(tmp))
    try:
        conn.backup(dst)
    finally:
        dst.close()
    tmp.replace(path)


def migrate(conn, db_file, log):
    """Переносит msgs и words в activity. Старые таблицы удаляются только после построчной сверки;
    при любом расхождении всё откатывается."""
    old = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name IN ('msgs','words')").fetchone()
    if not old:
        with conn:
            _schema(conn)
            _views(conn)
        return
    db_file = Path(db_file)
    had_data = conn.execute("SELECT EXISTS(SELECT 1 FROM msgs) OR EXISTS(SELECT 1 FROM words)").fetchone()[0]
    if had_data:
        _backup(conn, db_file.with_name(db_file.stem + "_before_pack.sqlite3"))
        log.info("Статистика: переделываю базу, копия сохранена")
    conn.execute("BEGIN IMMEDIATE")
    try:
        _schema(conn)
        conn.execute("ALTER TABLE msgs RENAME TO msgs_old")
        conn.execute("ALTER TABLE words RENAME TO words_old")
        rows = {(c, h, u): [n, {}] for c, h, u, n in
                conn.execute("SELECT chat_id, hour, user_id, cnt FROM msgs_old")}
        for c, h, u, w, n in conn.execute("SELECT chat_id, hour, user_id, word_id, cnt FROM words_old"):
            rows.setdefault((c, h, u), [0, {}])[1][w] = n
        conn.executemany("INSERT INTO activity (chat_id, hour, user_id, cnt, words) VALUES (?,?,?,?,?)",
                         (k + (n, pack(w)) for k, (n, w) in rows.items()))
        _views(conn)
        for name, cols in (("msgs", "chat_id, hour, user_id, cnt"),
                           ("words", "chat_id, hour, user_id, word_id, cnt")):
            for a, b in ((name, name + "_old"), (name + "_old", name)):
                if conn.execute(f"SELECT {cols} FROM {a} EXCEPT SELECT {cols} FROM {b} LIMIT 1").fetchone():
                    raise RuntimeError(f"сверка {name} не сошлась, база не изменена")
        conn.execute("DROP TABLE msgs_old")
        conn.execute("DROP TABLE words_old")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    try:
        conn.execute("VACUUM")
    except sqlite3.OperationalError:
        log.warning("База статистики не сжата: занята", exc_info=True)
