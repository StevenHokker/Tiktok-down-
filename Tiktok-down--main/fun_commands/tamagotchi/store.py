"""SQLite-хранилище тамагочи: живые питомцы, архив умерших, статистика, взаимодействия.

Все данные привязаны к ID группового чата. Соединения короткие, записи идут в
транзакциях (BEGIN IMMEDIATE), так что перезапуск в любой момент не ломает базу.
"""
import sqlite3
import threading
from contextlib import contextmanager

from . import settings

_schema_lock = threading.Lock()
_schema_ready = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS pets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL UNIQUE,
    name TEXT NOT NULL,
    look TEXT NOT NULL,
    born_at INTEGER NOT NULL,
    hp INTEGER NOT NULL CHECK(hp BETWEEN 0 AND 100),
    xp INTEGER NOT NULL DEFAULT 0 CHECK(xp >= 0),
    last_tick INTEGER NOT NULL,
    last_level TEXT,
    last_delta INTEGER
);
CREATE TABLE IF NOT EXISTS graveyard (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    look TEXT NOT NULL,
    born_at INTEGER NOT NULL,
    died_at INTEGER NOT NULL,
    xp INTEGER NOT NULL,
    level INTEGER NOT NULL,
    stage TEXT NOT NULL,
    notified INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS graveyard_chat ON graveyard(chat_id, died_at);
CREATE TABLE IF NOT EXISTS activity (
    chat_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    ts INTEGER NOT NULL,
    weight REAL NOT NULL,
    sig TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS activity_chat_ts ON activity(chat_id, ts);
CREATE INDEX IF NOT EXISTS activity_sig ON activity(chat_id, user_id, sig, ts);
CREATE TABLE IF NOT EXISTS activity_stats (
    pet_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    interval_start INTEGER NOT NULL,
    interval_end INTEGER NOT NULL,
    messages INTEGER NOT NULL,
    weight REAL NOT NULL,
    users INTEGER NOT NULL,
    score REAL NOT NULL,
    level TEXT NOT NULL,
    hp_before INTEGER NOT NULL,
    hp_delta INTEGER NOT NULL,
    xp_gain INTEGER NOT NULL,
    skipped INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (pet_id, interval_start)
);
CREATE INDEX IF NOT EXISTS activity_stats_chat ON activity_stats(chat_id, interval_start);
CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    pet_id INTEGER NOT NULL,
    user_id INTEGER,
    kind TEXT NOT NULL,
    ts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS interactions_pet ON interactions(pet_id, ts);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evolutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pet_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    ts INTEGER NOT NULL,
    notified INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS downtime (
    start_ts INTEGER NOT NULL,
    end_ts INTEGER NOT NULL
);
"""


def connect():
    """Соединение в режиме автокоммита: транзакции открываются явно через tx()."""
    key = str(settings.DB_FILE)
    if key not in _schema_ready:
        with _schema_lock:
            if key not in _schema_ready:
                settings.DB_FILE.parent.mkdir(parents=True, exist_ok=True)
                boot = sqlite3.connect(key, timeout=15)
                try:
                    boot.execute("PRAGMA journal_mode=WAL")
                    boot.execute("PRAGMA synchronous=NORMAL")
                    boot.executescript(SCHEMA)
                    boot.commit()
                finally:
                    boot.close()
                _schema_ready.add(key)
    conn = sqlite3.connect(key, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


@contextmanager
def tx(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


# ───────────── питомцы ─────────────

def get_pet(conn, chat_id):
    return conn.execute("SELECT * FROM pets WHERE chat_id=?", (chat_id,)).fetchone()


def all_pets(conn):
    return conn.execute("SELECT * FROM pets ORDER BY id").fetchall()


def living_names(conn):
    return {r["name"] for r in conn.execute("SELECT name FROM pets")}


def insert_pet(conn, chat_id, name, look, now):
    """Новый питомец. None, если в чате уже есть живой."""
    try:
        with tx(conn):
            cur = conn.execute(
                "INSERT INTO pets (chat_id, name, look, born_at, hp, xp, last_tick) "
                "VALUES (?,?,?,?,?,0,?)",
                (chat_id, name, look, now, settings.START_HP, now),
            )
            pet_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return None
    return conn.execute("SELECT * FROM pets WHERE id=?", (pet_id,)).fetchone()


def last_dead(conn, chat_id):
    return conn.execute(
        "SELECT * FROM graveyard WHERE chat_id=? ORDER BY died_at DESC, id DESC LIMIT 1",
        (chat_id,),
    ).fetchone()


def graveyard(conn, chat_id):
    return conn.execute(
        "SELECT * FROM graveyard WHERE chat_id=? ORDER BY died_at DESC, id DESC", (chat_id,)
    ).fetchall()


def unnotified_deaths(conn):
    return conn.execute("SELECT * FROM graveyard WHERE notified=0 ORDER BY died_at").fetchall()


def mark_notified(conn, pet_id):
    conn.execute("UPDATE graveyard SET notified=1 WHERE id=?", (pet_id,))


# ───────────── взросление: очередь уведомлений ─────────────

def add_evolution(conn, pet_id, chat_id, stage, ts):
    conn.execute("INSERT INTO evolutions (pet_id, chat_id, stage, ts) VALUES (?,?,?,?)", (pet_id, chat_id, stage, ts))


def unnotified_evolutions(conn):
    return conn.execute("SELECT * FROM evolutions WHERE notified=0 ORDER BY ts, id").fetchall()


def mark_evolution_notified(conn, evo_id):
    conn.execute("UPDATE evolutions SET notified=1 WHERE id=?", (evo_id,))


# ───────────── активность ─────────────

def seen_recently(conn, chat_id, user_id, sig, since):
    return conn.execute(
        "SELECT 1 FROM activity WHERE chat_id=? AND user_id=? AND sig=? AND ts>=? LIMIT 1",
        (chat_id, user_id, sig, since),
    ).fetchone() is not None


def add_activity(conn, chat_id, user_id, ts, weight, sig):
    conn.execute(
        "INSERT INTO activity (chat_id, user_id, ts, weight, sig) VALUES (?,?,?,?,?)",
        (chat_id, user_id, ts, weight, sig),
    )


def activity_between(conn, chat_id, start, end):
    """Вес по участникам и число сырых сообщений за (start, end]."""
    rows = conn.execute(
        "SELECT user_id, SUM(weight) AS w, COUNT(*) AS n FROM activity "
        "WHERE chat_id=? AND ts>? AND ts<=? GROUP BY user_id",
        (chat_id, start, end),
    ).fetchall()
    return {r["user_id"]: r["w"] for r in rows}, sum(r["n"] for r in rows)


def prune(conn, now):
    conn.execute("DELETE FROM activity WHERE ts<?", (now - settings.ACTIVITY_KEEP,))
    conn.execute("DELETE FROM activity_stats WHERE interval_end<?", (now - settings.STATS_KEEP,))
    conn.execute("DELETE FROM downtime WHERE end_ts<?", (now - settings.STATS_KEEP,))
    conn.execute("DELETE FROM evolutions WHERE notified=1 AND ts<?", (now - settings.STATS_KEEP,))
    conn.execute("DELETE FROM interactions WHERE ts<?", (now - settings.STATS_KEEP,))


# ───────────── взаимодействия ─────────────

def add_interaction(conn, chat_id, pet_id, user_id, kind, now):
    conn.execute(
        "INSERT INTO interactions (chat_id, pet_id, user_id, kind, ts) VALUES (?,?,?,?,?)",
        (chat_id, pet_id, user_id, kind, now),
    )


def last_interaction_ts(conn, pet_id, kind, user_id=None):
    """Время последнего действия kind над питомцем (только этого участника, если user_id задан)."""
    if user_id is None:
        row = conn.execute("SELECT MAX(ts) AS t FROM interactions WHERE pet_id=? AND kind=?", (pet_id, kind)).fetchone()
    else:
        row = conn.execute("SELECT MAX(ts) AS t FROM interactions WHERE pet_id=? AND kind=? AND user_id=?",
                           (pet_id, kind, user_id)).fetchone()
    return row["t"] if row else None


# ───────────── служебное ─────────────

def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn, key, value):
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


def del_meta(conn, key):
    conn.execute("DELETE FROM meta WHERE key=?", (key,))


def add_gap(conn, start, end):
    conn.execute("INSERT INTO downtime (start_ts, end_ts) VALUES (?,?)", (start, end))


def gaps(conn):
    return [(r["start_ts"], r["end_ts"]) for r in conn.execute("SELECT * FROM downtime")]
