# -*- coding: utf-8 -*-
"""Топы чата картинкой: /стата (сообщения) и /слова (слова).

Без слова после команды: за последние 24 часа, вертикальные колонки с аватарками.
«/стата неделя», «/стата месяц», «/стата вся» и так же для «/слова»: отдельные картинки
с горизонтальными полосами за 7 дней, 30 дней и за всё время сбора.

Хранятся только счётчики, текст сообщений не сохраняется. Почасовые счётчики живут чуть больше месяца.
После обновления (и при подключении нового чата) история за 30 дней один раз читается из Telegram.
После простоя бота пропущенные сообщения дочитываются сами.
"""
import asyncio
import base64
import heapq
import io
import re
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger
from fun_commands import avatars
from internals import blocked_users

log = get_logger("chat_stats")

DB_FILE = Path(__file__).resolve().parent.parent / "internals" / "chat_stats.sqlite3"

WINDOW_HOURS = 24
PERIOD_HOURS = {"неделя": 7 * 24, "месяц": 30 * 24}
MONTH_HOURS = PERIOD_HOURS["месяц"]
KEEP_HOURS = MONTH_HOURS + 24
RECENT_HOURS = 48               # окно, где дочитанное сверяется с уже посчитанным
TOP_N = 10
HEAT_N = 20                    # плиток в тепловой карте «/слова неделя|месяц|вся»
PER_ROW = 5                    # колонок в одном ряду вертикальной картинки
FLUSH_EVERY = 30
BACKFILL_LIMIT = None           # без лимита: стоп на первом сообщении старше нужного срока
BACKFILL_PAUSE_EVERY = 500
PROGRESS_EVERY = 1000
COMMAND_COOLDOWN = 10           # секунд до повтора той же команды в чате
WARN_EVERY = 5                  # не чаще одного предупреждения о паузе в чате за столько секунд
MIN_WORD_LEN = 4
ALL_WORDS_MAX_ROWS = 400000

_WORD_RE = re.compile(r"[а-яёa-z]+(?:-[а-яёa-z]+)*", re.IGNORECASE)
_URL_RE = re.compile(r"(?:https?://|www\.)\S+|@\w+|/\w+", re.IGNORECASE)

STOP_WORDS = set("""
это этот эта эти этого этой этом этим этих тоже также который которая которое которые которых которым
что чтобы чего чем при про для без над под между через после перед около если когда пока тогда потом
там тут здесь вот вон ещё еще уже только даже очень можно нужно надо будет была были было быть есть
нет вообще просто тебя тебе меня мне мной нас нам вас вам вами него ему ими них ним нее неё ней
свой своя свои мой моя мои твой твоя твои наш наша наши ваш ваша ваши его они она оно как так такой
такая такие себя себе кто кому кого чей чья чьё все всё всех всем весь вся ведь либо или хотя
да нет ну ага угу ладно норм типа короче блин пожалуйста спасибо
был хочу хочет хотел хотела могу может мог могла должен тоже тогда
this that with have from they will would there their what about which when
""".split())

# ───────────────────────── база ─────────────────────────

_buf_msgs = Counter()          # (chat, user, hour) -> сообщений
_buf_words = Counter()         # (chat, user, hour, word) -> раз
_names = {}                    # (chat, user) -> имя (кэш процесса)
_bots = set()                  # (chat, user), которых не считаем
_dirty_names = {}
_known_chats = set()
_backfill_locks = {}
_first_live_id = {}            # chat -> id первого сообщения, посчитанного вживую после запуска
_catch_upper = {}              # chat -> до какого id включительно сообщения добирает дочитывание простоя
_month_done = set()            # чаты, где месяц уже собран
_live_msgs = Counter()         # посчитанное вживую, пока месяц чата ещё не собран
_live_words = Counter()
_db_locks = {}                 # loop -> замок записи
_state = {"task": None, "last_prune": 0, "me": None}
_schema_ready = set()          # базы, где таблицы уже проверены в этом процессе
_schema_lock = threading.Lock()
_sent_recent = {}              # (чат, id) -> когда бот отправил: последние минуты, ещё до записи в базу
_sent_unsaved = []             # (чат, id, время), которые ждут записи в базу вместе с очередным сбросом
SENT_GRACE = 120               # сколько секунд держим отправленное в памяти, пока оно уже и в базе


def _connect():
    """Подключение к базе. Таблицы и индексы проверяются один раз на процесс, дальше это лёгкий connect."""
    key = str(DB_FILE)
    if key in _schema_ready:
        return sqlite3.connect(key, timeout=10)
    with _schema_lock:
        DB_FILE.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(key, timeout=10)
        try:
            _init_schema(conn)
        except BaseException:
            conn.close()
            raise
        _schema_ready.add(key)
        return conn


def _init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS msgs (
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, hour INTEGER NOT NULL,
        cnt INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, user_id, hour))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS words (
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, hour INTEGER NOT NULL,
        word TEXT NOT NULL, cnt INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (chat_id, user_id, hour, word))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS names (
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL,
        PRIMARY KEY (chat_id, user_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v REAL NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS chat_meta (
        chat_id INTEGER PRIMARY KEY, first_live_ts INTEGER NOT NULL, backfilled INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE TABLE IF NOT EXISTS month_done (chat_id INTEGER PRIMARY KEY)")
    fresh = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='all_msgs'").fetchone() is None
    with conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS all_msgs (
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, cnt INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS all_words (
            chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, word TEXT NOT NULL,
            cnt INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, user_id, word))""")
        conn.execute("CREATE INDEX IF NOT EXISTS all_words_word ON all_words (chat_id, word)")
        conn.execute("CREATE INDEX IF NOT EXISTS words_chat_hour ON words (chat_id, hour)")
        conn.execute("""CREATE TABLE IF NOT EXISTS all_since (
            chat_id INTEGER PRIMARY KEY, since INTEGER NOT NULL)""")
        if fresh:       # уже собранное за последние сутки не теряем: переносим в общие счётчики
            conn.execute("INSERT INTO all_msgs SELECT chat_id, user_id, SUM(cnt) FROM msgs GROUP BY chat_id, user_id")
            conn.execute("INSERT INTO all_words SELECT chat_id, user_id, word, SUM(cnt) FROM words "
                         "GROUP BY chat_id, user_id, word")
            conn.execute("INSERT INTO all_since SELECT chat_id, MIN(hour) FROM msgs GROUP BY chat_id")
        # Что бот отправил сам (его сообщения в статистику не идут). ts нужен, чтобы старое удалять:
        # раньше таблица росла бесконечно. У уже накопленных записей время ставим «сейчас».
        conn.execute("""CREATE TABLE IF NOT EXISTS bot_sent (
            chat_id INTEGER, msg_id INTEGER, ts INTEGER, PRIMARY KEY (chat_id, msg_id))""")
        if "ts" not in {r[1] for r in conn.execute("PRAGMA table_info(bot_sent)")}:
            conn.execute("ALTER TABLE bot_sent ADD COLUMN ts INTEGER")
            conn.execute("UPDATE bot_sent SET ts=?", (int(time.time()),))


def _hour(ts):
    return int(ts) // 3600


def _window_start(now=None, hours=WINDOW_HOURS):
    return _hour(now or time.time()) - (hours - 1)


def tokenize(text):
    """Слова сообщения: без ссылок, @упоминаний и команд, нижний регистр, ё→е."""
    if not text or text.lstrip().startswith("/"):
        return []
    text = _URL_RE.sub(" ", text)
    out = []
    for w in _WORD_RE.findall(text.lower()):
        w = w.replace("ё", "е")
        if len(w) >= MIN_WORD_LEN and w not in STOP_WORDS:
            out.append(w)
    return out


def _sum_by(counter, idx):
    """Сворачивает счётчик по выбранным частям ключа: [(..., сумма)]."""
    out = Counter()
    for key, n in counter.items():
        out[tuple(key[i] for i in idx)] += n
    return [k + (n,) for k, n in out.items()]


def _write(conn, msgs, words, names):
    """Добавляет счётчики в почасовые таблицы и в таблицы за всё время."""
    conn.executemany(
        "INSERT INTO msgs (chat_id,user_id,hour,cnt) VALUES (?,?,?,?) "
        "ON CONFLICT(chat_id,user_id,hour) DO UPDATE SET cnt=cnt+excluded.cnt",
        [(c, u, h, n) for (c, u, h), n in msgs.items()])
    conn.executemany(
        "INSERT INTO words (chat_id,user_id,hour,word,cnt) VALUES (?,?,?,?,?) "
        "ON CONFLICT(chat_id,user_id,hour,word) DO UPDATE SET cnt=cnt+excluded.cnt",
        [(c, u, h, w, n) for (c, u, h, w), n in words.items()])
    conn.executemany(
        "INSERT INTO names (chat_id,user_id,name) VALUES (?,?,?) "
        "ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name",
        [(c, u, n) for (c, u), n in names.items()])
    conn.executemany(
        "INSERT INTO all_msgs (chat_id,user_id,cnt) VALUES (?,?,?) "
        "ON CONFLICT(chat_id,user_id) DO UPDATE SET cnt=cnt+excluded.cnt",
        _sum_by(msgs, (0, 1)))
    conn.executemany(
        "INSERT INTO all_words (chat_id,user_id,word,cnt) VALUES (?,?,?,?) "
        "ON CONFLICT(chat_id,user_id,word) DO UPDATE SET cnt=cnt+excluded.cnt",
        _sum_by(words, (0, 1, 3)))
    first = {}
    for (c, _u, h) in msgs:
        first[c] = min(h, first.get(c, h))
    conn.executemany(
        "INSERT INTO all_since (chat_id, since) VALUES (?, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET since=MIN(since, excluded.since)", list(first.items()))


def _flush_sync(msgs, words, names, prune, heartbeat=None, sent=()):
    conn = _connect()
    try:
        with conn:
            _write(conn, msgs, words, names)
            if sent:
                conn.executemany("INSERT OR IGNORE INTO bot_sent (chat_id, msg_id, ts) VALUES (?, ?, ?)", sent)
            if heartbeat:
                # всё, что пришло до этой отметки, уже в базе; после неё начинается «дыра» при простое
                conn.execute("INSERT INTO kv (k, v) VALUES ('alive', ?) "
                             "ON CONFLICT(k) DO UPDATE SET v=excluded.v", (heartbeat,))
            if prune:
                cutoff = _hour(time.time()) - KEEP_HOURS
                conn.execute("DELETE FROM msgs WHERE hour < ?", (cutoff,))
                conn.execute("DELETE FROM words WHERE hour < ?", (cutoff,))
                conn.execute("DELETE FROM bot_sent WHERE ts < ?", (cutoff * 3600,))
                # таблица слов за всё время не должна раздуваться: при переполнении убираем разовые слова
                if conn.execute("SELECT COUNT(*) FROM all_words").fetchone()[0] > ALL_WORDS_MAX_ROWS:
                    conn.execute("DELETE FROM all_words WHERE cnt <= 1")
    finally:
        conn.close()


def _db_lock():
    return _db_locks.setdefault(asyncio.get_running_loop(), asyncio.Lock())


async def flush():
    async with _db_lock():
        await _flush_unlocked()


async def _flush_unlocked():
    """Сбрасывает накопленное в базу и отмечает момент, до которого всё сохранено."""
    global _buf_msgs, _buf_words, _dirty_names
    beat = time.time()
    msgs, words, names = _buf_msgs, _buf_words, _dirty_names
    _buf_msgs, _buf_words, _dirty_names = Counter(), Counter(), {}
    sent = _sent_unsaved[:]
    del _sent_unsaved[:]
    for key in [k for k, t in _sent_recent.items() if beat - t > SENT_GRACE]:
        del _sent_recent[key]
    prune = beat - _state["last_prune"] > 3600
    if prune:
        _state["last_prune"] = beat
    try:
        await asyncio.get_running_loop().run_in_executor(
            None, _flush_sync, msgs, words, names, prune, beat, sent)
    except Exception:
        log.warning("Не удалось сбросить счётчики в базу", exc_info=True)
        _buf_msgs.update(msgs)
        _buf_words.update(words)
        for k, v in names.items():
            _dirty_names.setdefault(k, v)
        _sent_unsaved[:0] = sent


async def _flush_loop():
    while True:
        await asyncio.sleep(FLUSH_EVERY)
        try:
            await flush()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Сбой фонового сброса статистики", exc_info=True)


def _ensure_task():
    task = _state["task"]
    if task is None or task.done():
        _state["task"] = asyncio.get_running_loop().create_task(_flush_loop())


def _display_name(user):
    if user is None:
        return "Пользователь"
    first = (getattr(user, "first_name", None) or "").strip()
    last = (getattr(user, "last_name", None) or "").strip()
    name = (first + " " + last).strip() or getattr(user, "username", None) or getattr(user, "title", None)
    return name or "Пользователь"


def _touch_chat_sync(chat_id, now):
    """Запоминает, с какого момента чат считается вживую. Возвращает (first_live_ts, backfilled)."""
    conn = _connect()
    try:
        with conn:
            conn.execute("INSERT OR IGNORE INTO chat_meta (chat_id, first_live_ts) VALUES (?, ?)", (chat_id, int(now)))
        row = conn.execute("SELECT first_live_ts, backfilled FROM chat_meta WHERE chat_id=?", (chat_id,)).fetchone()
        return row
    finally:
        conn.close()


async def _know_chat(chat_id):
    if chat_id in _known_chats:
        return
    await asyncio.get_running_loop().run_in_executor(None, _touch_chat_sync, chat_id, time.time())
    _known_chats.add(chat_id)


# ───────────────────────── подтягивание истории ─────────────────────────

_titles = {}


async def _title(client, chat_id):
    """Название чата для лога; если узнать не вышло, его id."""
    if chat_id not in _titles:
        try:
            entity = await client.get_entity(chat_id)
            _titles[chat_id] = f"«{entity.title}»"
        except Exception:
            return f"чат {chat_id}"
    return _titles[chat_id]


async def _read_history(client, chat_id, min_ts, max_id=0):
    """Читает историю чата не старше min_ts (и с id меньше max_id). Возвращает (msgs, words, names)."""
    hidden = blocked_users.blocked_ids(chat_id)
    msgs, words, names, bots = Counter(), Counter(), {}, set()
    sent = None                 # id сообщений бота в этом чате: читаем из базы один раз и только если понадобится
    kwargs = {"limit": BACKFILL_LIMIT}
    if max_id:
        kwargs["max_id"] = max_id
    seen = 0
    async for m in client.iter_messages(chat_id, **kwargs):
        ts = m.date.timestamp() if m.date else 0
        if ts < min_ts:
            break
        seen += 1
        if seen % BACKFILL_PAUSE_EVERY == 0:
            await asyncio.sleep(1)
        if seen % PROGRESS_EVERY == 0:
            log.info("Статистика: %s, прочитано %s, дошёл до %s",
                     _titles.get(chat_id, f"чат {chat_id}"), seen, time.strftime("%d.%m %H:%M", time.localtime(ts)))
        if getattr(m, "out", False):
            if sent is None:
                sent = await asyncio.get_running_loop().run_in_executor(None, _sent_ids_sync, chat_id)
                sent.update(i for c, i in list(_sent_recent) if c == chat_id)
            if m.id in sent:
                continue
        uid = m.sender_id
        if uid is None or uid in hidden or uid in bots:
            continue
        sender = m.sender
        if getattr(sender, "bot", False):
            bots.add(uid)
            continue
        h = _hour(ts)
        msgs[(chat_id, uid, h)] += 1
        if (chat_id, uid) not in names and sender is not None:
            names[(chat_id, uid)] = _display_name(sender)
        for w in tokenize(m.raw_text):
            words[(chat_id, uid, h, w)] += 1
    return msgs, words, names


async def _collect(client, chat_id, min_ts, max_id=0):
    msgs, words, names = await _read_history(client, chat_id, min_ts, max_id)
    async with _db_lock():
        await asyncio.get_running_loop().run_in_executor(None, _flush_sync, msgs, words, names, False)


def _apply_month_sync(chat_id, start, history, live, pending):
    """Заменяет почасовые счётчики чата с часа start на историю + посчитанное вживую.
    В счётчики за всё время добавляет только то, чего там ещё не было. Всё одной транзакцией."""
    msgs, words, names = history
    new_msgs, new_words = msgs + live[0], words + live[1]
    conn = _connect()
    try:
        with conn:
            _write(conn, *pending)
            row = conn.execute("SELECT since FROM all_since WHERE chat_id=?", (chat_id,)).fetchone()
            since = row[0] if row else None
            recent = _hour(time.time()) - (RECENT_HOURS - 1)
            old_msgs = {(c, u, h): n for c, u, h, n in conn.execute(
                "SELECT chat_id,user_id,hour,cnt FROM msgs WHERE chat_id=? AND hour>=?", (chat_id, start))}
            old_words = {(c, u, h, w): n for c, u, h, w, n in conn.execute(
                "SELECT chat_id,user_id,hour,word,cnt FROM words WHERE chat_id=? AND hour>=?", (chat_id, start))}

            def missing(new, old):
                out = Counter()
                for key, n in new.items():
                    if since is None or key[2] < since:
                        out[key] = n
                    elif key[2] >= recent and n > old.get(key, 0):
                        out[key] = n - old.get(key, 0)
                return out

            add_msgs, add_words = missing(new_msgs, old_msgs), missing(new_words, old_words)
            conn.executemany(
                "INSERT INTO all_msgs (chat_id,user_id,cnt) VALUES (?,?,?) "
                "ON CONFLICT(chat_id,user_id) DO UPDATE SET cnt=cnt+excluded.cnt", _sum_by(add_msgs, (0, 1)))
            conn.executemany(
                "INSERT INTO all_words (chat_id,user_id,word,cnt) VALUES (?,?,?,?) "
                "ON CONFLICT(chat_id,user_id,word) DO UPDATE SET cnt=cnt+excluded.cnt",
                _sum_by(add_words, (0, 1, 3)))
            if new_msgs:
                conn.execute(
                    "INSERT INTO all_since (chat_id, since) VALUES (?, ?) "
                    "ON CONFLICT(chat_id) DO UPDATE SET since=MIN(since, excluded.since)",
                    (chat_id, min(k[2] for k in new_msgs)))
            conn.execute("DELETE FROM msgs WHERE chat_id=? AND hour>=?", (chat_id, start))
            conn.execute("DELETE FROM words WHERE chat_id=? AND hour>=?", (chat_id, start))
            conn.executemany("INSERT INTO msgs (chat_id,user_id,hour,cnt) VALUES (?,?,?,?)",
                             [k + (n,) for k, n in new_msgs.items()])
            conn.executemany("INSERT INTO words (chat_id,user_id,hour,word,cnt) VALUES (?,?,?,?,?)",
                             [k + (n,) for k, n in new_words.items()])
            conn.executemany(
                "INSERT INTO names (chat_id,user_id,name) VALUES (?,?,?) "
                "ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name",
                [(c, u, n) for (c, u), n in names.items()])
            conn.execute("INSERT OR IGNORE INTO month_done (chat_id) VALUES (?)", (chat_id,))
    finally:
        conn.close()


def _month_done_sync():
    conn = _connect()
    try:
        return {r[0] for r in conn.execute("SELECT chat_id FROM month_done")}
    finally:
        conn.close()


def _take(counter, chat_id):
    """Вынимает из счётчика всё, что относится к чату."""
    return Counter({k: counter.pop(k) for k in [k for k in counter if k[0] == chat_id]})


async def month_backfill(client, chat_id):
    """Один раз на чат: собирает статистику за последние 30 дней из истории Telegram.
    Если чтение оборвалось, ничего не меняет, и сбор повторится в следующий раз."""
    lock = _backfill_locks.setdefault(chat_id, asyncio.Lock())
    async with lock:
        if chat_id in _month_done:
            return
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _touch_chat_sync, chat_id, time.time())
        top = await client.get_messages(chat_id, limit=1)
        upper = top[0].id if top else 0
        first_live = _first_live_id.get(chat_id)
        if first_live is not None:
            upper = min(upper, first_live - 1)
        _catch_upper[chat_id] = upper
        start = _window_start(hours=MONTH_HOURS)
        history = (Counter(), Counter(), {})
        title = await _title(client, chat_id)
        log.info("Статистика: сейчас собираю за месяц %s", title)
        if upper > 0:
            history = await _read_history(client, chat_id, start * 3600, max_id=upper + 1)
        async with _db_lock():
            # снимок без await: вживую посчитанное не теряется и не удваивается
            live = (_take(_live_msgs, chat_id), _take(_live_words, chat_id))
            pending = (_take(_buf_msgs, chat_id), _take(_buf_words, chat_id), {})
            try:
                await loop.run_in_executor(None, _apply_month_sync, chat_id, start, history, live, pending)
            except Exception:
                _live_msgs.update(live[0])
                _live_words.update(live[1])
                _buf_msgs.update(pending[0])
                _buf_words.update(pending[1])
                raise
            _month_done.add(chat_id)
            _take(_live_msgs, chat_id)
            _take(_live_words, chat_id)
        log.info("Статистика: %s готов, сообщений за месяц: %s", title, sum(history[0].values()))


def _allowed_chats_sync():
    """Группы из белого списка бота; None, если список прочитать не удалось."""
    path = Path(__file__).resolve().parent.parent / "whitelist.db"
    if not path.exists():
        return None
    try:
        conn = sqlite3.connect(str(path), timeout=10)
        try:
            return {r[0] for r in conn.execute("SELECT chat_id FROM allowed_chats") if r[0] < 0}
        finally:
            conn.close()
    except sqlite3.Error:
        log.warning("Не прочитан белый список чатов", exc_info=True)
        return None


# ───────────────────────── дочитывание после простоя ─────────────────────────

def _heartbeat_sync():
    conn = _connect()
    try:
        row = conn.execute("SELECT v FROM kv WHERE k='alive'").fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def _chats_sync():
    conn = _connect()
    try:
        return conn.execute("SELECT chat_id, first_live_ts, backfilled FROM chat_meta").fetchall()
    finally:
        conn.close()


async def catch_up(client, chat_id, min_ts):
    """Считает сообщения, пришедшие, пока бот был выключен: от min_ts до первого сообщения,
    которое бот уже посчитал вживую после запуска (двойного счёта нет)."""
    top = await client.get_messages(chat_id, limit=1)
    if not top:
        return
    upper = top[0].id
    first_live = _first_live_id.get(chat_id)
    if first_live is not None:
        upper = min(upper, first_live - 1)
    _catch_upper[chat_id] = upper          # дальше живой счётчик пропускает всё, что id <= upper
    if upper > 0:
        await _collect(client, chat_id, min_ts, max_id=upper + 1)


async def _startup(client, down_from):
    """После запуска бота: поднимает фоновый сброс и дочитывает сообщения за время простоя."""
    try:
        for _ in range(240):
            try:
                if client.is_connected() and await client.is_user_authorized():
                    break
            except Exception:
                pass
            await asyncio.sleep(5)
        else:
            return
        await asyncio.sleep(20)            # даём боту спокойно запуститься
        _ensure_task()
        log.info("Статистика: начинаю читать историю")
        loop = asyncio.get_running_loop()
        chats = await loop.run_in_executor(None, _allowed_chats_sync)
        if chats is None:
            chats = {row[0] for row in await loop.run_in_executor(None, _chats_sync)}
        order = sorted(chats)
        titles = [await _title(client, c) for c in order]
        log.info("Статистика: чатов %s: %s", len(order), ", ".join(
            t + (" (уже собран)" if c in _month_done else "") for c, t in zip(order, titles)))
        for number, chat_id in enumerate(order, 1):
            log.info("Статистика: чат %s из %s: %s", number, len(order), titles[number - 1])
            try:
                if chat_id not in _month_done:
                    await month_backfill(client, chat_id)
                elif down_from and time.time() - down_from >= 45:
                    await catch_up(client, chat_id, max(down_from, time.time() - MONTH_HOURS * 3600))
                else:
                    continue
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("Не удалось дочитать историю: %s", titles[number - 1], exc_info=True)
            await asyncio.sleep(3)
        log.info("Статистика: история дочитана")
    except asyncio.CancelledError:
        raise
    except Exception:
        log.warning("Сбой дочитывания истории", exc_info=True)


# ───────────────────────── выборки ─────────────────────────

def _top_messages_sync(chat_id, hidden):
    start = _window_start()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT user_id, SUM(cnt) FROM msgs WHERE chat_id=? AND hour>=? GROUP BY user_id",
            (chat_id, start)).fetchall()
        rows = [(u, n) for u, n in rows if u not in hidden]
        total = sum(n for _, n in rows)
        rows.sort(key=lambda r: -r[1])
        top = rows[:TOP_N]
        names = dict(conn.execute("SELECT user_id, name FROM names WHERE chat_id=?", (chat_id,)).fetchall())
        return [(u, names.get(u, "Пользователь"), n) for u, n in top], total
    finally:
        conn.close()


def _top_words_sync(chat_id, hidden):
    start = _window_start()
    conn = _connect()
    try:
        per_word = defaultdict(Counter)
        for w, u, n in conn.execute(
                "SELECT word, user_id, SUM(cnt) FROM words WHERE chat_id=? AND hour>=? GROUP BY word, user_id",
                (chat_id, start)):
            if u not in hidden:
                per_word[w][u] += n
        ranked = sorted(per_word.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))[:TOP_N]
        names = dict(conn.execute("SELECT user_id, name FROM names WHERE chat_id=?", (chat_id,)).fetchall())
        out = []
        for w, users in ranked:
            uid, _ = max(users.items(), key=lambda kv: (kv[1], -kv[0]))
            out.append((w, uid, names.get(uid, "Пользователь"), sum(users.values())))
        return out
    finally:
        conn.close()


def _leaders(conn, chat_id, words, hidden, hours=None):
    """{слово: [(user_id, имя, сколько раз)]}: три участника, говорившие слово чаще всех.
    Все слова одним запросом (раньше на каждое слово шёл свой)."""
    out = {w: [] for w in words}
    if not out:
        return out
    marks = ",".join("?" * len(out))
    if hours:
        sql = (f"SELECT word, user_id, SUM(cnt) FROM words WHERE chat_id=? AND hour>=? AND word IN ({marks}) "
               "GROUP BY word, user_id")
        args = (chat_id, int(_window_start(hours=hours))) + tuple(out)
    else:       # индекс по (чат, слово) заставляем взять явно: сам SQLite читает весь чат подряд
        sql = (f"SELECT word, user_id, SUM(cnt) FROM all_words INDEXED BY all_words_word "
               f"WHERE chat_id=? AND word IN ({marks}) GROUP BY word, user_id")
        args = (chat_id,) + tuple(out)
    per_word = defaultdict(list)
    for w, u, n in conn.execute(sql, args):
        if u not in hidden:
            per_word[w].append((u, n))
    names = dict(conn.execute("SELECT user_id, name FROM names WHERE chat_id=?", (chat_id,)).fetchall())
    for w, rows in per_word.items():
        rows.sort(key=lambda r: (-r[1], r[0]))
        out[w] = [(u, names.get(u, "Пользователь"), n) for u, n in rows[:3]]
    return out


def _word_leaders_sync(chat_id, words, hidden, hours=None):
    conn = _connect()
    try:
        return _leaders(conn, chat_id, words, hidden, hours)
    finally:
        conn.close()


def _word_totals(rows, top=TOP_N):
    """Из пар (слово, сколько раз) за один проход: всего слов, разных слов и топ `top` (чаще, затем по алфавиту)."""
    stats = [0, 0]

    def feed():
        for w, c in rows:
            stats[0] += c
            stats[1] += 1
            yield -c, w
    top = heapq.nsmallest(top, feed())
    return stats[0], stats[1], [(w, -c) for c, w in top]


def _top_all_sync(chat_id, hidden, hours=None, with_words=True, top=TOP_N):
    """Сводка за всё время (hours=None) или за последние hours часов: люди, слова, итоги.
    with_words=False для «/стата»: слова ей не нужны, а считать их дороже всего остального."""
    hid = tuple(hidden)
    cond = f" AND user_id NOT IN ({','.join('?' * len(hid))})" if hid else ""
    args = (chat_id,) + hid
    if hours:
        start = int(_window_start(hours=hours))
        cond_time = f" AND hour>={start}"
        msgs_table, words_table = "msgs", "words"
    else:
        cond_time = ""
        msgs_table, words_table = "all_msgs", "all_words"
    cond = cond_time + cond
    conn = _connect()
    try:
        people = conn.execute(
            f"SELECT user_id, SUM(cnt) FROM {msgs_table} WHERE chat_id=?{cond} GROUP BY user_id",
            args).fetchall()
        if not people:
            return None
        people.sort(key=lambda r: (-r[1], r[0]))
        total = sum(n for _, n in people)
        names = dict(conn.execute("SELECT user_id, name FROM names WHERE chat_id=?", (chat_id,)).fetchall())
        row = conn.execute("SELECT since FROM all_since WHERE chat_id=?", (chat_id,)).fetchone()
        since = (row[0] * 3600) if row else time.time()
        if hours:
            since = max(since, start * 3600)
        word_total, word_unique, words, leaders = 0, 0, [], {}
        if with_words:
            word_total, word_unique, ranked = _word_totals(conn.execute(
                f"SELECT word, SUM(cnt) FROM {words_table} WHERE chat_id=?{cond} GROUP BY word", args), top)
            leaders = _leaders(conn, chat_id, [w for w, _ in ranked], hid, hours)
            for w, c in ranked:
                first = leaders[w][0] if leaders[w] else (0, "Пользователь", 0)
                words.append((w, first[0], first[1], c))
        return {
            "total": total, "participants": len(people), "since": since,
            "word_total": word_total, "word_unique": word_unique,
            "people": [(u, names.get(u, "Пользователь"), n) for u, n in people[:top]],
            "words": words, "leaders": leaders,
        }
    finally:
        conn.close()


# ───────────────────────── отрисовка ─────────────────────────

W = 1080
TOP_Y = 232
AVATAR_D = 132
MAX_BAR = 620
MIN_BAR = 130
LABEL_H = 150
FOOT_H = 70
BASELINE = TOP_Y + AVATAR_D + 24 + MAX_BAR
H = BASELINE + LABEL_H + FOOT_H

BG_TOP = (24, 20, 54)
BG_BOTTOM = (60, 24, 84)
RANK_COLORS = [(255, 196, 46), (178, 190, 210), (214, 140, 82)]          # золото, серебро, бронза
EXTRA_COLORS = [(92, 156, 255), (126, 214, 160), (186, 150, 255), (255, 140, 170), (110, 220, 230)]


def _rank_color(i):
    return RANK_COLORS[i] if i < len(RANK_COLORS) else EXTRA_COLORS[(i - len(RANK_COLORS)) % len(EXTRA_COLORS)]
TEXT = (245, 246, 255)
MUTED = (170, 176, 205)

_FONT_DIRS = [
    "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/",
    "/data/data/com.termux/files/usr/share/fonts/TTF/",
    "/data/data/com.termux/files/usr/share/fonts/dejavu/",
    "/data/data/com.termux/files/usr/share/fonts/",
    "/usr/share/fonts/truetype/noto/", "/system/fonts/",
]
_FONT_FILES = {
    False: ["DejaVuSans.ttf", "NotoSans-Regular.ttf", "Roboto-Regular.ttf", "DroidSans.ttf"],
    True: ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf", "DroidSans-Bold.ttf"],
}
_font_cache = {}
_EMOJI_RE = re.compile("[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f\u200d]")


def _font(size, bold=False):
    from PIL import ImageFont
    key = (size, bold)
    if key in _font_cache:
        return _font_cache[key]
    font = None
    for d in _FONT_DIRS:
        for f in _FONT_FILES[bold]:
            p = Path(d) / f
            if p.exists():
                try:
                    font = ImageFont.truetype(str(p), size)
                    break
                except Exception:
                    font = None
        if font:
            break
    if font is None:
        try:
            font = ImageFont.load_default(size)
        except TypeError:
            font = ImageFont.load_default()
    _font_cache[key] = font
    return font


def _clean(text):
    return _EMOJI_RE.sub("", text or "").strip()


def _fit(draw, text, max_w, size, min_size, bold=False):
    """Подбирает размер шрифта под ширину, а если не влезает совсем, обрезает с «…»."""
    text = _clean(text) or "?"
    s = size
    while s > min_size and draw.textlength(text, font=_font(s, bold)) > max_w:
        s -= 2
    f = _font(s, bold)
    if draw.textlength(text, font=f) > max_w:
        while len(text) > 1 and draw.textlength(text + "…", font=f) > max_w:
            text = text[:-1]
        text += "…"
    return text, f


def _center(draw, cx, y, text, font, fill):
    w = draw.textlength(text, font=font)
    draw.text((cx - w / 2, y), text, font=font, fill=fill)


def _gradient(w=W, h=H, top=BG_TOP, bottom=BG_BOTTOM):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), top)
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return im


def _avatar_image(photo, name, uid, d):
    """Круглая аватарка: фото из кэша, а если фото нет, цветной круг с инициалом."""
    from PIL import Image, ImageDraw
    S = d * 2
    base = None
    if photo:
        try:
            base = Image.open(io.BytesIO(photo)).convert("RGB").resize((S, S), Image.LANCZOS)
        except Exception:
            base = None
    if base is None:
        hue = (abs(int(uid)) * 47) % 360
        import colorsys
        r, g, b = colorsys.hsv_to_rgb(hue / 360, 0.55, 0.85)
        base = Image.new("RGB", (S, S), (int(r * 255), int(g * 255), int(b * 255)))
        dd = ImageDraw.Draw(base)
        initial = (_clean(name) or "?")[0].upper()
        f = _font(int(S * 0.5), True)
        w = dd.textlength(initial, font=f)
        dd.text(((S - w) / 2, S * 0.2), initial, font=f, fill=(255, 255, 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, S - 1, S - 1), fill=255)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(base, (0, 0), mask)
    return out.resize((d, d), Image.LANCZOS)


def render(title, subtitle, columns, photos, extra=""):
    """columns: [{uid, name, value, label, sub}]. Колонки идут рядами по PER_ROW штук,
    шкала у всех рядов общая. Возвращает PNG-байты."""
    from PIL import ImageDraw

    biggest = max((c["value"] for c in columns), default=1) or 1

    nested = any(c.get("others") for c in columns)      # внутри колонок будут 2 и 3 места
    min_bar = 270 if nested else MIN_BAR

    def bar_h(c):
        return int(min_bar + (MAX_BAR - min_bar) * (c["value"] / biggest))

    blocks = [columns[i:i + PER_ROW] for i in range(0, len(columns), PER_ROW)] or [[]]
    layout, y = [], TOP_Y
    for blk in blocks:
        base = y + AVATAR_D + 24 + max((bar_h(c) for c in blk), default=MIN_BAR)
        layout.append((blk, base))
        y = base + 120
    height = layout[-1][1] + LABEL_H + FOOT_H

    im = _gradient(W, height).convert("RGBA")
    d = ImageDraw.Draw(im)

    t, f = _fit(d, title, W - 120, 64, 36, True)
    _center(d, W / 2, 56, t, f, TEXT)
    t, f = _fit(d, subtitle, W - 120, 30, 20)
    _center(d, W / 2, 130, t, f, MUTED)
    if extra:
        t, f = _fit(d, extra, W - 120, 26, 18)
        _center(d, W / 2, 174, t, f, MUTED)

    slot = (W - 60) / PER_ROW
    bar_w = int(slot * 0.92) if nested else min(150, int(slot * 0.72))
    rank = 0
    for blk, base in layout:
        start_x = (W - slot * len(blk)) / 2
        d.line([(40, base), (W - 40, base)], fill=(255, 255, 255, 60), width=3)
        for j, c in enumerate(blk):
            cx = start_x + slot * j + slot / 2
            color = _rank_color(rank)
            top = base - bar_h(c)
            x0, x1 = int(cx - bar_w / 2), int(cx + bar_w / 2)
            d.rounded_rectangle((x0, top, x1, base), radius=30, fill=color, corners=(True, True, False, False))
            shade = tuple(max(0, v - 38) for v in color)
            if not nested:
                d.rounded_rectangle((x0 + bar_w * 0.62, top, x1, base), radius=30, fill=shade,
                                corners=(False, True, False, False))

            vf = _fit(d, str(c["value"]), bar_w - 10, 44, 24, True)
            _center(d, cx, top + 22, vf[0], vf[1], (30, 24, 50))

            av = _avatar_image(photos.get(c["uid"]), c["name"], c["uid"], AVATAR_D)
            ay = top - AVATAR_D - 14
            d.ellipse((cx - AVATAR_D / 2 - 6, ay - 6, cx + AVATAR_D / 2 + 6, ay + AVATAR_D + 6), fill=color)
            im.alpha_composite(av, (int(cx - AVATAR_D / 2), int(ay)))

            for place, (uid, name, n) in enumerate(c.get("others", ())[:3]):
                sd = 42
                sx, sy = x0 + 9, top + 86 + place * 58
                d.ellipse((sx - 2, sy - 2, sx + sd + 2, sy + sd + 2), fill=(255, 255, 255))
                im.alpha_composite(_avatar_image(photos.get(uid), name, uid, sd), (sx, sy))
                tx = sx + sd + 9
                t, f = _fit(d, name, x1 - 6 - tx, 22, 16, True)
                d.text((tx, sy - 1), t, font=f, fill=(30, 24, 50))
                d.text((tx, sy + 23), _num(n), font=_font(20), fill=(30, 24, 50))

            r = 24
            bx, by = cx + AVATAR_D / 2 - 8, ay + 8
            d.ellipse((bx - r, by - r, bx + r, by + r), fill=(30, 24, 50), outline=color, width=4)
            _center(d, bx, by - 17, str(rank + 1), _font(28 if rank < 9 else 24, True), TEXT)

            t, f = _fit(d, c["label"], slot - 12, 34, 20, True)
            _center(d, cx, base + 22, t, f, TEXT)
            if c.get("sub") and not nested:
                t, f = _fit(d, c["sub"], slot - 12, 26, 16)
                _center(d, cx, base + 22 + 46, t, f, MUTED)
            rank += 1

    return _to_png(im.convert("RGB"))


A_BG_TOP = (8, 30, 40)
A_BG_BOTTOM = (14, 62, 70)
A_TRACK = (30, 74, 84)
A_TILE = (22, 58, 70)
A_ACCENT = [(255, 122, 89), (255, 184, 77), (120, 220, 190), (110, 190, 255), (190, 160, 255)]


def _num(n):
    return f"{int(n):,}".replace(",", " ")


def _right(draw, x, y, text, font, fill):
    draw.text((x - draw.textlength(text, font=font), y), text, font=font, fill=fill)


def _word_blocks(im, d, data, photos, top):
    """Блоки в два столбца: слово, сколько раз сказано и три участника с аватарками."""
    PAD, GAP, BW, BH, AV = 40, 20, 490, 250, 84
    for i, (word, _uid, _name, total) in enumerate(data["words"]):
        x = PAD + (i % 2) * (BW + GAP)
        y = top + (i // 2) * (BH + GAP)
        color = A_ACCENT[i % len(A_ACCENT)]
        d.rounded_rectangle((x, y, x + BW, y + BH), radius=28, fill=A_TILE)
        d.rounded_rectangle((x + 24, y + 62, x + BW - 24, y + 66), radius=2, fill=color)
        count = _num(total)
        room = BW - 48 - d.textlength(count, font=_font(30, True)) - 20
        t, f = _fit(d, f"{i + 1}. {word}", room, 38, 22, True)
        d.text((x + 24, y + 14), t, font=f, fill=TEXT)
        _right(d, x + BW - 24, y + 20, count, _font(30, True), color)
        cell = (BW - 16) / 3
        for place, (uid, name, n) in enumerate(data["leaders"].get(word, [])):
            cx = x + 8 + cell * place + cell / 2
            ay = y + 84
            d.ellipse((cx - AV / 2 - 5, ay - 5, cx + AV / 2 + 5, ay + AV + 5), fill=RANK_COLORS[place])
            av = _avatar_image(photos.get(uid), name, uid, AV)
            im.alpha_composite(av, (int(cx - AV / 2), ay))
            t, f = _fit(d, name, cell - 10, 24, 18)
            _center(d, cx, ay + AV + 14, t, f, TEXT)
            _center(d, cx, ay + AV + 46, _num(n), _font(24, True), MUTED)


def render_all(data, photos, kind="msgs", title="Статистика сообщений"):
    """Картинка за период: плитки с итогами и горизонтальные полосы. kind: msgs или words."""
    from PIL import ImageDraw
    by_words = kind == "words"
    rows = data["words"] if by_words else data["people"]
    PAD, ROW, AV = 54, 104, 76
    head_h, tiles_h, sec_h = 244, 170, 84
    body_h = (len(rows) + 1) // 2 * 270 if by_words else ROW * len(rows)
    H2 = head_h + tiles_h + sec_h + body_h + 70
    im = _gradient(W, H2, A_BG_TOP, A_BG_BOTTOM).convert("RGBA")
    d = ImageDraw.Draw(im)

    days = max(1, int((time.time() - data["since"]) // 86400) + 1)
    t, f = _fit(d, title, W - 2 * PAD, 68, 38, True)
    d.text((PAD, 62), t, font=f, fill=TEXT)
    t, f = _fit(d, _period(data["since"]), W - 2 * PAD, 32, 20)
    d.text((PAD, 146), t, font=f, fill=MUTED)
    d.text((PAD, 190), f"дней в сборе: {days}", font=_font(26), fill=MUTED)

    if by_words:
        tiles = [("слов", _num(data["word_total"])), ("разных слов", _num(data["word_unique"])),
                 ("слов в сутки", _num(round(data["word_total"] / days)))]
    else:
        tiles = [("сообщений", _num(data["total"])), ("участников", _num(data["participants"])),
                 ("в сутки", _num(round(data["total"] / days)))]
    gap = 24
    tw = (W - 2 * PAD - gap * 2) / 3
    for i, (label, value) in enumerate(tiles):
        x0 = PAD + i * (tw + gap)
        d.rounded_rectangle((x0, head_h, x0 + tw, head_h + 130), radius=28, fill=A_TILE)
        vt, vf = _fit(d, value, tw - 30, 56, 28, True)
        d.text((x0 + 22, head_h + 14), vt, font=vf, fill=TEXT)
        d.text((x0 + 22, head_h + 88), label, font=_font(26), fill=MUTED)

    def section(y, title):
        d.text((PAD, y + 14), title, font=_font(42, True), fill=TEXT)
        d.line([(PAD, y + 74), (W - PAD, y + 74)], fill=(255, 255, 255, 50), width=2)

    def row(y, i, uid, name, label, value, peak, sub, who=False):
        color = A_ACCENT[i % len(A_ACCENT)]
        av = _avatar_image(photos.get(uid), name, uid, AV)
        ay = y + (ROW - AV) // 2
        d.ellipse((PAD - 5, ay - 5, PAD + AV + 5, ay + AV + 5), fill=color)
        im.alpha_composite(av, (PAD, ay))
        x0 = PAD + AV + 30
        right = W - PAD
        vtxt = _num(value) + (f"  ·  {sub}" if sub else "")
        vw = d.textlength(vtxt, font=_font(28, True))
        room = right - x0 - vw - 24
        lt, lf = _fit(d, label, room, 38, 22, True)
        d.text((x0, y + 6), lt, font=lf, fill=TEXT)
        if who:                                  # после слова: кто говорит его чаще всех
            lw = d.textlength(lt, font=lf)
            left = room - lw - 16
            if left > 80:
                st, sf = _fit(d, "— " + name, left, 24, 16)
                d.text((x0 + lw + 16, y + 6 + 12), st, font=sf, fill=MUTED)
        _right(d, right, y + 12, vtxt, _font(28, True), MUTED)
        by = y + 6 + 58
        d.rounded_rectangle((x0, by, right, by + 22), radius=11, fill=A_TRACK)
        w = max(30, int((right - x0) * value / peak))
        d.rounded_rectangle((x0, by, x0 + w, by + 22), radius=11, fill=color)

    y = head_h + tiles_h
    section(y, "Топ слов и первая тройка по каждому" if by_words else "Кто пишет")
    y += sec_h
    if by_words:
        _word_blocks(im, d, data, photos, y + 10)
    else:
        for i, (uid, name, n) in enumerate(rows):
            share = f"{round(n * 100 / data['total'])}%"
            row(y, i, uid, name, name, n, rows[0][2] or 1, share)
            y += ROW
    return _to_png(im.convert("RGB"))


def _to_png(im):
    buf = io.BytesIO()
    im.save(buf, "PNG", compress_level=1)
    return buf.getvalue()


def _photos(ids):
    """{user_id: байты JPEG} из кэша аватарок."""
    out = {}
    for uid, uri in avatars.load(ids).items():
        try:
            out[uid] = base64.b64decode(uri.split(",", 1)[1])
        except Exception:
            pass
    return out


def _stamp(ts):
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))


def _period(start_ts, end_ts=None):
    """«с 14.12.2026 21:00 по 15.12.2026 21:15»: начало и конец периода, который показывает картинка."""
    return f"с {_stamp(start_ts)} по {_stamp(end_ts or time.time())}"


def _window_period():
    """Период топов за 24 часа: от начала самого раннего учитываемого часа до сейчас."""
    return _period(_window_start() * 3600)


def render_messages(rows, total):
    return [{"uid": u, "name": n, "value": c, "label": n,
                "sub": f"{round(c * 100 / total)}%" if total else ""} for u, n, c in rows]


def render_words(rows, leaders=None):
    return [{"uid": u, "name": n, "value": c, "label": w, "sub": n,
             "others": (leaders or {}).get(w, [])[:3]} for w, u, n, c in rows]


# ───────────────────────── команды ─────────────────────────

_avatar_bg = {"task": None}      # фоновая докачка аватарок, чтобы не запускать две сразу


def _avatars_in_background(client, ids):
    """Недостающие аватарки докачиваются в фоне: команда их не ждёт, в следующий раз они уже в кеше."""
    task = _avatar_bg["task"]
    if task is not None and not task.done():
        return
    async def run():
        try:
            await avatars.refresh_users(client, ids, limit=len(ids))
        except Exception:
            log.info("Аватарки для топа не докачались", exc_info=True)
    _avatar_bg["task"] = asyncio.get_running_loop().create_task(run())


async def _with_avatars(client, ids):
    """Аватарки только из кеша: ответ не ждёт скачивания. Чего нет, докачается в фоне."""
    ids = list(dict.fromkeys(ids))
    loop = asyncio.get_running_loop()
    photos = await loop.run_in_executor(None, _photos, ids)
    missing = [u for u in ids if u not in photos]
    if missing:
        _avatars_in_background(client, missing)
    return photos


STATS_PER_CHAT = 2              # сколько таких команд одновременно в одном чате
_busy = {}                      # чат -> сколько команд сейчас выполняется
_last_run = {}                  # (chat, команда) -> когда выполнялась


_warned = {}                    # чат -> когда последний раз предупреждали о паузе


async def _warn(event, text):
    """Короткое предупреждение, почему команда пропущена. Не чаще раза в WARN_EVERY секунд на чат."""
    now = time.time()
    if now - _warned.get(event.chat_id, 0) < WARN_EVERY:
        return
    _warned[event.chat_id] = now
    try:
        await event.client.send_human_message(event.chat_id, text, reply_to=event.id)
    except Exception:
        log.info("Предупреждение о паузе не отправлено", exc_info=True)


def one_at_a_time(handler):
    """Без очереди: пока в чате готовится статистика, новые команды пропускаются, повторы тоже.
    О пропуске бот предупреждает коротким сообщением."""
    async def wrapper(event):
        chat_id = event.chat_id
        key = (chat_id, getattr(event, "sender_id", None),
               " ".join(re.sub(r"@\w+", "", event.raw_text.lower()).split()))
        if _busy.get(chat_id, 0) >= STATS_PER_CHAT:
            await _warn(event, "Подожди, в этом чате ещё готовится предыдущая команда.")
            return
        left = COMMAND_COOLDOWN - (time.time() - _last_run.get(key, 0))
        if left > 0:
            await _warn(event, f"Не так быстро: эту команду можно повторить через {int(left) + 1} сек.")
            return
        lock = _backfill_locks.get(chat_id)
        if chat_id not in _month_done and lock is not None and lock.locked():
            await _warn(event, "Бот ещё собирает статистику за месяц, подожди немного.")
            return
        _busy[chat_id] = _busy.get(chat_id, 0) + 1
        try:
            await handler(event)
        finally:
            if _busy.get(chat_id, 0) <= 1:
                _busy.pop(chat_id, None)
            else:
                _busy[chat_id] -= 1
            _last_run[key] = time.time()
    wrapper.__name__ = handler.__name__
    return wrapper


async def _send_png(event, png):
    bio = io.BytesIO(png)
    bio.name = "top.png"
    from internals.phrases import random_phrase
    try:
        await event.client.send_file(
            event.chat_id, bio, reply_to=event.id, caption=random_phrase())
    except Exception as error:
        if type(error).__name__ != "ChatWriteForbiddenError":
            raise
        log.warning("Картинка не отправлена: в чате %s запрещено писать", event.chat_id)


def start_chat_stats(client):
    """Вызывать из работающего main(): задача должна жить в том же цикле, что и бот."""
    _track_sent(client)
    _state["startup"] = asyncio.get_running_loop().create_task(_startup(client, _state.get("down_from")))


def _is_bot_sent(chat_id, msg_id):
    """Есть ли сообщение в базе среди отправленных ботом (вызывать не из цикла событий)."""
    conn = _connect()
    try:
        return conn.execute("SELECT 1 FROM bot_sent WHERE chat_id=? AND msg_id=?", (chat_id, msg_id)).fetchone() is not None
    finally:
        conn.close()


def _sent_ids_sync(chat_id):
    conn = _connect()
    try:
        return {r[0] for r in conn.execute("SELECT msg_id FROM bot_sent WHERE chat_id=?", (chat_id,))}
    finally:
        conn.close()


async def _bot_sent(chat_id, msg_id):
    if (chat_id, msg_id) in _sent_recent:
        return True
    return await asyncio.get_running_loop().run_in_executor(None, _is_bot_sent, chat_id, msg_id)


def _track_sent(client):
    """Запоминает всё, что отправил сам бот, чтобы не считать это в статистике.
    В память пишется сразу, в базу уходит пачкой с очередным сбросом: отправка не ждёт диска."""
    def wrap(original):
        async def send(*args, **kwargs):
            result = await original(*args, **kwargs)
            now = time.time()
            for m in result if isinstance(result, list) else [result]:
                if getattr(m, "id", None) and getattr(m, "chat_id", None):
                    _sent_recent[(m.chat_id, m.id)] = now
                    _sent_unsaved.append((m.chat_id, m.id, int(now)))
            return result
        return send
    for name in ("send_message", "send_human_message", "send_file"):
        if getattr(client, name, None):
            setattr(client, name, wrap(getattr(client, name)))


def register_chat_stats(client):
    down_from = None
    try:
        down_from = _heartbeat_sync()
    except Exception:
        log.warning("Не прочитана отметка последней работы", exc_info=True)
    try:
        _month_done.update(_month_done_sync())
    except Exception:
        log.warning("Не прочитан список собранных чатов", exc_info=True)
    _state["down_from"] = down_from     # сам сбор запускает start_chat_stats из main()

    @client.on(events.NewMessage())
    async def chat_stats_collect(event):
        if not event.is_group:
            return
        chat_id = event.chat_id
        uid = event.sender_id
        if uid is None and getattr(event, "out", False):
            if _state["me"] is None:
                try:
                    _state["me"] = (await client.get_me()).id
                except Exception:
                    return
            uid = _state["me"]
        if uid is None:
            return
        key = (chat_id, uid)
        if key in _bots or blocked_users.is_blocked(chat_id, uid):
            return

        _ensure_task()
        await _know_chat(chat_id)

        if key not in _names:
            sender = None
            try:
                sender = await event.get_sender()
            except Exception:
                pass
            if getattr(sender, "bot", False):
                _bots.add(key)
                return
            _names[key] = _display_name(sender)
            _dirty_names[key] = _names[key]

        upper = _catch_upper.get(chat_id)
        if upper is None:
            _first_live_id.setdefault(chat_id, event.id)
        elif event.id <= upper:
            return                  # это сообщение уже посчитало дочитывание простоя

        if getattr(event, "out", False):
            await asyncio.sleep(5)
            if await _bot_sent(chat_id, event.id):
                return

        h = _hour(time.time())
        _buf_msgs[(chat_id, uid, h)] += 1
        for w in tokenize(event.raw_text):
            _buf_words[(chat_id, uid, h, w)] += 1
        if chat_id not in _month_done:
            _live_msgs[(chat_id, uid, h)] += 1
            for w in tokenize(event.raw_text):
                _live_words[(chat_id, uid, h, w)] += 1

    async def _prepare(event):
        if event.chat_id not in _month_done:
            await event.client.send_human_message(
                event.chat_id, "Собираю статистику за месяц, это может занять несколько минут.",
                reply_to=event.id)
            try:
                await month_backfill(event.client, event.chat_id)
            except Exception:
                log.warning("Месяц чата %s не собрался", event.chat_id, exc_info=True)
        await flush()
        return blocked_users.blocked_ids(event.chat_id)

    @client.on(events.NewMessage(pattern=r"^/стата(?:@\w+)?\s*$"))
    @one_at_a_time
    async def chat_stats_messages(event):
        if not event.is_group:
            return
        try:
            hidden = await _prepare(event)
            loop = asyncio.get_running_loop()
            rows, total = await loop.run_in_executor(None, _top_messages_sync, event.chat_id, hidden)
            if not rows:
                await event.client.send_human_message(
                    event.chat_id, "Пока нет сообщений за последние 24 часа.", reply_to=event.id)
                return
            photos = await _with_avatars(event.client, [u for u, _, _ in rows])
            png = await loop.run_in_executor(
                None, render, "Топ по сообщениям", _window_period(),
                render_messages(rows, total), photos, f"за 24 часа · всего сообщений: {total}")
            await _send_png(event, png)
        except ImportError:
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /стата", exc_info=True)

    @client.on(events.NewMessage(pattern=r"^/(стата|слова)(?:@\w+)?\s+(неделя|месяц|вся)\s*$"))
    @one_at_a_time
    async def chat_stats_period(event):
        if not event.is_group:
            return
        command, period = (g.lower() for g in event.pattern_match.groups())
        kind = "words" if command == "слова" else "msgs"
        try:
            hidden = await _prepare(event)
            loop = asyncio.get_running_loop()
            data = await loop.run_in_executor(
                None, _top_all_sync, event.chat_id, hidden, PERIOD_HOURS.get(period), kind == "words", HEAT_N if kind == "words" else TOP_N)
            rows = data and data["words" if kind == "words" else "people"]
            if not rows:
                await event.client.send_human_message(
                    event.chat_id, "Пока нет данных за этот период.", reply_to=event.id)
                return
            if kind == "words":
                ids = [u for top in data["leaders"].values() for u, _, _ in top]
            else:
                ids = [r[0] for r in rows]
            photos = await _with_avatars(event.client, ids)
            title = ("Слова " if kind == "words" else "Сообщения ") + \
                {"неделя": "за неделю", "месяц": "за месяц", "вся": "за всё время"}[period]
            png = None
            if kind == "words":                 # слова рисуются тепловой картой, сообщения прежними полосами
                try:
                    from fun_commands import heatmap
                    png = await loop.run_in_executor(None, heatmap.render_heat, data, photos, kind, period)
                except ImportError:
                    raise
                except Exception:
                    log.warning("Тепловая карта не нарисовалась, шлю обычную картинку", exc_info=True)
            if png is None:
                png = await loop.run_in_executor(None, render_all, data, photos, kind, title)
            await _send_png(event, png)
        except ImportError:
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /%s %s", command, period, exc_info=True)

    @client.on(events.NewMessage(pattern=r"^/слова(?:@\w+)?\s*$"))
    @one_at_a_time
    async def chat_stats_words(event):
        if not event.is_group:
            return
        try:
            hidden = await _prepare(event)
            loop = asyncio.get_running_loop()
            rows = await loop.run_in_executor(None, _top_words_sync, event.chat_id, hidden)
            if not rows:
                await event.client.send_human_message(
                    event.chat_id, "Пока нет слов за последние 24 часа.", reply_to=event.id)
                return
            leaders = await loop.run_in_executor(
                None, _word_leaders_sync, event.chat_id, [r[0] for r in rows], hidden, WINDOW_HOURS)
            photos = await _with_avatars(event.client, [u for top in leaders.values() for u, _, _ in top])
            png = await loop.run_in_executor(
                None, render, "Топ слов", _window_period(),
                render_words(rows, leaders), photos, "за 24 часа · первая тройка по каждому слову")
            await _send_png(event, png)
        except ImportError:
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /слова", exc_info=True)
