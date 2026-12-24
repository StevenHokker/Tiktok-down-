# -*- coding: utf-8 -*-
"""Топы чата картинкой: /стата (сообщения) и /слова (слова).

Без слова после команды: за последние 24 часа, вертикальные колонки с аватарками.
«/стата неделя», «/стата месяц», «/стата вся» и так же для «/слова»: отдельные картинки
с горизонтальными полосами за 7 дней, 30 дней и за всё время сбора.

Хранятся только счётчики, текст сообщений не сохраняется. Счётчики не удаляются по возрасту;
стираются только данные чата, убранного из белого списка (forget_chat).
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
from datetime import datetime, timezone
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger
from fun_commands.stats import activity, avatars
from fun_commands.sud.court_data import ALIASES as COURT_COMMANDS
from internals import blocked_users, word_ban

log = get_logger("chat_stats")

DB_FILE = Path(__file__).resolve().parent.parent.parent / "internals" / "chat_stats.sqlite3"

WINDOW_HOURS = 24
PERIOD_HOURS = {"неделя": 7 * 24, "месяц": 30 * 24}
MONTH_HOURS = PERIOD_HOURS["месяц"]
RECENT_HOURS = 48               # окно, где дочитанное сверяется с уже посчитанным
TOP_N = 10
FLUSH_EVERY = 30
BACKFILL_LIMIT = None           # без лимита: стоп на первом сообщении старше нужного срока
BACKFILL_PAUSE_EVERY = 500
PROGRESS_EVERY = 1000
COMMAND_COOLDOWN = 10           # секунд до повтора той же команды в чате
WARN_EVERY = 5                  # не чаще одного предупреждения о паузе в чате за столько секунд
MIN_WORD_LEN = 4
EXTRA_MONTH_CHATS = (-1002081650924,)   # разово дочитать ещё месяц вглубь («Дурак онлайн»)
CHECKPOINT_EVERY = 2000         # как часто разовое дочитывание сохраняет место, где остановилось

from internals import glyphs
from internals import repeat_guard

_WORD_RE = re.compile(r"[а-яёa-z]+(?:-[а-яёa-z]+)*", re.IGNORECASE)
_URL_RE = re.compile(r"(?:https?://|www\.)\S+|@\w+|/\w+", re.IGNORECASE)

# Сообщения владельца (аккаунта бота) про древо, усыновление, брак и угощения в статистику не идут:
# и его команды, и ответы бота, отправленные с того же аккаунта. Других участников это не касается.
_FAMILY_RE = re.compile(
    r"^(?:/(?:древо|родословная|брак|браки|мойбрак|усыновить|угостить|форсбрак|форсусыновить|разусыновить)"
    r"(?:@\w+)?(?=\s|$)"
    r"|🌳 |🌱 |📖 РЕЕСТР БРАКОВ|💍 |🎊 Объявляю|👶 |🧩 |📄 .*усыновлять"
    r"|🎁 .*(?:тебя уго|Как угостить)"
    r"|💔 .*(?:отказал|усыновление)"
    r"|😈 .*Родство"
    r"|🚫 .*(?:Брак не зарегистрирован|[Уу]сыновлен|Предложение отменено|Родство между вами)"
    r"|🏠 .*усынов|⌛ .*(?:Предложение|[Уу]сыновлен)|⏳ .*следующее предложение)",
    re.DOTALL)


# То же для суда, предсказаний (/судьба), проклятий и апокалипсиса.
_COURT_WORDS = "|".join(sorted(map(re.escape, set(COURT_COMMANDS) - {"да", "нет"}), key=len, reverse=True))
_GAMES_RE = re.compile(
    rf"^(?:/(?:суд|судьба|апокалипсис|проклятие|{_COURT_WORDS})(?:@\w+)?(?=\s|$)"
    r"|🔮 ПРЕДСКАЗАНИЕ|☄\ufe0f? АПОКАЛИПСИС|💀 ПРОКЛЯТИЕ|❌ Не удалось создать предсказание"
    r"|⚖|🧑\u200d⚖|🟥🟥🟥|🟦🟦🟦|🟨🟨🟨|🎙 Перекр|🏛 |🗳 |👤 Присяжный|🔬 |🧪 Эксперт"
    r"|📎 (?:Протокол заседания|Вес экспертиз)|🛑 Заседание|🏁 (?:Раунд|Заседание)"
    r"|(?:⏳|⏱|❌|⛔|⚠|✅|🙅|⌛|➖|➕|✔|🚪|🏃|🟢|🔴|🔵|🟡|🙋|🔔|✋|📂|📨|📖|🔁|👥|🧭|🎭|❓|🗣)"
    r".*(?:\b[Сс]уд(?:а|у|е|ья)?\b|[Пп]рисяжн|[Пп]рокурор|[Аа]двокат|[Пп]одсудим|[Сс]видетел|[Ээ]ксперт"
    r"|[Зз]аседани|[Лл]идер|[Кк]оллеги|[Вв]озраж|[Пп]ротиворечи))",
    re.DOTALL)
_EXCLUDED = {"family": _FAMILY_RE, "games": _GAMES_RE}


def _excluded(text, groups=_EXCLUDED):
    """Сообщение владельца, которое не идёт в статистику."""
    text = (text or "").lstrip()
    return any(_EXCLUDED[g].match(text) for g in groups)


# «Внучка Маджимы»: чистим именно этот аккаунт, на каком бы аккаунте сейчас ни работал бот.
CLEAN_USER_ID = 1974036427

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
_state = {"task": None, "me": None}
_epoch = Counter()             # chat -> сколько раз его данные стирали: начатое до этого не записывается
_schema_ready = set()          # базы, где таблицы уже проверены в этом процессе
_schema_lock = threading.Lock()
_sent_recent = {}              # (чат, id) -> когда бот отправил: последние минуты, ещё до записи в базу
_sent_unsaved = []             # (чат, id, время), которые ждут записи в базу вместе с очередным сбросом
SENT_GRACE = 120               # сколько секунд держим отправленное в памяти, пока оно уже и в базе


def _connect():
    """Подключение к базе. Таблицы и индексы проверяются один раз на процесс, дальше это лёгкий connect."""
    key = str(DB_FILE)
    if key in _schema_ready:
        conn = sqlite3.connect(key, timeout=10)
        activity.register(conn)
        return conn
    with _schema_lock:
        DB_FILE.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(key, timeout=10)
        try:
            activity.register(conn)
            _init_schema(conn)
        except BaseException:
            conn.close()
            raise
        _schema_ready.add(key)
        return conn


_COUNTERS = {
    "msgs": """CREATE TABLE IF NOT EXISTS msgs (
        chat_id INTEGER NOT NULL, hour INTEGER NOT NULL, user_id INTEGER NOT NULL,
        cnt INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, hour, user_id)) WITHOUT ROWID""",
    "words": """CREATE TABLE IF NOT EXISTS words (
        chat_id INTEGER NOT NULL, hour INTEGER NOT NULL, user_id INTEGER NOT NULL, word_id INTEGER NOT NULL,
        cnt INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, hour, user_id, word_id)) WITHOUT ROWID""",
    "all_msgs": """CREATE TABLE IF NOT EXISTS all_msgs (
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, cnt INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (chat_id, user_id)) WITHOUT ROWID""",
    "all_words": """CREATE TABLE IF NOT EXISTS all_words (
        chat_id INTEGER NOT NULL, word_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
        cnt INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, word_id, user_id)) WITHOUT ROWID""",
}


def _init_counters(conn):
    """Создаёт таблицы счётчиков и один раз переводит старые в компактный вид без потери данных."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        have = dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table'").fetchall())
        old = [t for t in _COUNTERS if t in have and "WITHOUT ROWID" not in have[t]]
        for index in ("all_words_word", "words_chat_hour"):
            conn.execute(f"DROP INDEX IF EXISTS {index}")
        for t in old:
            conn.execute(f"ALTER TABLE {t} RENAME TO {t}_old")
        conn.execute("CREATE TABLE IF NOT EXISTS dict (id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE)")
        for table, sql in _COUNTERS.items():
            if not ("activity" in have and table in ("msgs", "words")):
                conn.execute(sql)
        conn.execute("CREATE TABLE IF NOT EXISTS all_since (chat_id INTEGER PRIMARY KEY, since INTEGER NOT NULL)")
        for t in old:
            if t in ("words", "all_words"):
                conn.execute(f"INSERT OR IGNORE INTO dict (word) SELECT DISTINCT word FROM {t}_old")
                hour = "o.hour, " if t == "words" else ""
                names = "hour, " if t == "words" else ""
                conn.execute(f"INSERT INTO {t} (chat_id, {names}user_id, word_id, cnt) "
                             f"SELECT o.chat_id, {hour}o.user_id, d.id, o.cnt FROM {t}_old o "
                             f"JOIN dict d ON d.word = o.word")
            else:
                cols = "chat_id, hour, user_id, cnt" if t == "msgs" else "chat_id, user_id, cnt"
                conn.execute(f"INSERT INTO {t} ({cols}) SELECT {cols} FROM {t}_old")
            conn.execute(f"DROP TABLE {t}_old")
        if "all_msgs" not in have and "msgs" in have:   # совсем старая база: заводим общие счётчики
            conn.execute("INSERT INTO all_msgs SELECT chat_id, user_id, SUM(cnt) FROM msgs "
                         "GROUP BY chat_id, user_id")
            conn.execute("INSERT INTO all_words SELECT chat_id, word_id, user_id, SUM(cnt) FROM words "
                         "GROUP BY chat_id, word_id, user_id")
            conn.execute("INSERT INTO all_since SELECT chat_id, MIN(hour) FROM msgs GROUP BY chat_id")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    if old:
        try:
            conn.execute("VACUUM")
        except sqlite3.OperationalError:
            log.warning("База статистики не сжата: занята", exc_info=True)


def _init_schema(conn):
    _init_counters(conn)
    activity.migrate(conn, DB_FILE, log)
    conn.execute("""CREATE TABLE IF NOT EXISTS names (
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL,
        PRIMARY KEY (chat_id, user_id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v REAL NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS chat_meta (
        chat_id INTEGER PRIMARY KEY, first_live_ts INTEGER NOT NULL, backfilled INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("CREATE TABLE IF NOT EXISTS month_done (chat_id INTEGER PRIMARY KEY)")
    with conn:
        # Что бот отправил сам (его сообщения в статистику не идут);
        # у уже накопленных записей время ставим «сейчас».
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
    for w in _WORD_RE.findall(glyphs.plain(text).lower()):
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


_WORD_ID = "(SELECT id FROM dict WHERE word=?)"


def _add_words(conn, words):
    conn.executemany("INSERT OR IGNORE INTO dict (word) VALUES (?)", [(w,) for w in words])


def _add_hourly(conn, msgs, words):
    """Прибавляет счётчики к почасовым строкам. Слова уже должны быть в dict."""
    rows = {(c, h, u): [n, {}] for (c, u, h), n in msgs.items()}
    ids = {}
    for (c, u, h, w), n in words.items():
        if w not in ids:
            ids[w] = conn.execute("SELECT id FROM dict WHERE word=?", (w,)).fetchone()[0]
        rows.setdefault((c, h, u), [0, {}])[1][ids[w]] = n
    for (c, h, u), (n, per_word) in rows.items():
        activity.add(conn, c, h, u, n, per_word)


def _write(conn, msgs, words, names):
    """Добавляет счётчики в почасовые таблицы и в таблицы за всё время."""
    _add_words(conn, {k[3] for k in words})
    _add_hourly(conn, msgs, words)
    conn.executemany(
        "INSERT INTO names (chat_id,user_id,name) VALUES (?,?,?) "
        "ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name",
        [(c, u, n) for (c, u), n in names.items()])
    conn.executemany(
        "INSERT INTO all_msgs (chat_id,user_id,cnt) VALUES (?,?,?) "
        "ON CONFLICT(chat_id,user_id) DO UPDATE SET cnt=cnt+excluded.cnt",
        _sum_by(msgs, (0, 1)))
    conn.executemany(
        f"INSERT INTO all_words (chat_id,user_id,word_id,cnt) VALUES (?,?,{_WORD_ID},?) "
        "ON CONFLICT(chat_id,user_id,word_id) DO UPDATE SET cnt=cnt+excluded.cnt",
        _sum_by(words, (0, 1, 3)))
    first = {}
    for (c, _u, h) in msgs:
        first[c] = min(h, first.get(c, h))
    conn.executemany(
        "INSERT INTO all_since (chat_id, since) VALUES (?, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET since=MIN(since, excluded.since)", list(first.items()))


def _flush_sync(msgs, words, names, heartbeat=None, sent=()):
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
    try:
        await asyncio.get_running_loop().run_in_executor(
            None, _flush_sync, msgs, words, names, beat, sent)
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


async def _read_history(client, chat_id, min_ts, max_id=0, older=None, checkpoint=None):
    """Читает историю чата не старше min_ts (и с id меньше max_id). Возвращает (msgs, words, names).
    older: параметры iter_messages, с какого места идти вглубь. checkpoint: получает накопленное
    порциями вместе с id последнего учтённого сообщения, после чего счётчики обнуляются."""
    hidden = blocked_users.blocked_ids(chat_id)
    msgs, words, names, bots = Counter(), Counter(), {}, set()
    sent = None                 # id сообщений бота в этом чате: читаем из базы один раз и только если понадобится
    kwargs = {"limit": BACKFILL_LIMIT}
    if max_id:
        kwargs["max_id"] = max_id
    kwargs.update(older or {})
    seen, last_id = 0, 0
    async for m in client.iter_messages(chat_id, **kwargs):
        ts = m.date.timestamp() if m.date else 0
        if ts < min_ts:
            break
        if checkpoint and seen and seen % CHECKPOINT_EVERY == 0:
            await checkpoint((msgs, words, names), last_id)
            msgs, words, names = Counter(), Counter(), {}
        seen, last_id = seen + 1, getattr(m, "id", 0)
        if seen % BACKFILL_PAUSE_EVERY == 0:
            await asyncio.sleep(1)
        if seen % PROGRESS_EVERY == 0:
            log.info("Статистика: %s, прочитано %s, дошёл до %s",
                     _titles.get(chat_id, f"чат {chat_id}"), seen, time.strftime("%d.%m %H:%M", time.localtime(ts)))
        if getattr(m, "sender_id", None) == CLEAN_USER_ID and _excluded(m.raw_text):
            continue
        if getattr(m, "out", False):
            if _excluded(m.raw_text):
                continue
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
        for w in tokenize(word_ban.clean(chat_id, uid, m.raw_text)):
            words[(chat_id, uid, h, w)] += 1
    return msgs, words, names


async def _collect(client, chat_id, min_ts, max_id=0):
    epoch = _epoch[chat_id]
    msgs, words, names = await _read_history(client, chat_id, min_ts, max_id)
    async with _db_lock():
        if epoch == _epoch[chat_id]:
            await asyncio.get_running_loop().run_in_executor(None, _flush_sync, msgs, words, names)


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
                "SELECT chat_id,user_id,hour,d.word,cnt FROM words JOIN dict d ON d.id=word_id "
                "WHERE chat_id=? AND hour>=?", (chat_id, start))}

            def missing(new, old):
                out = Counter()
                for key, n in new.items():
                    if since is None or key[2] < since:
                        out[key] = n
                    elif key[2] >= recent and n > old.get(key, 0):
                        out[key] = n - old.get(key, 0)
                return out

            add_msgs, add_words = missing(new_msgs, old_msgs), missing(new_words, old_words)
            _add_words(conn, {k[3] for k in add_words})
            conn.executemany(
                "INSERT INTO all_msgs (chat_id,user_id,cnt) VALUES (?,?,?) "
                "ON CONFLICT(chat_id,user_id) DO UPDATE SET cnt=cnt+excluded.cnt", _sum_by(add_msgs, (0, 1)))
            conn.executemany(
                f"INSERT INTO all_words (chat_id,user_id,word_id,cnt) VALUES (?,?,{_WORD_ID},?) "
                "ON CONFLICT(chat_id,user_id,word_id) DO UPDATE SET cnt=cnt+excluded.cnt",
                _sum_by(add_words, (0, 1, 3)))
            if new_msgs:
                conn.execute(
                    "INSERT INTO all_since (chat_id, since) VALUES (?, ?) "
                    "ON CONFLICT(chat_id) DO UPDATE SET since=MIN(since, excluded.since)",
                    (chat_id, min(k[2] for k in new_msgs)))
            conn.execute("DELETE FROM activity WHERE chat_id=? AND hour>=?", (chat_id, start))
            _add_words(conn, {k[3] for k in new_words})
            _add_hourly(conn, new_msgs, new_words)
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
        epoch = _epoch[chat_id]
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
            if epoch != _epoch[chat_id]:
                return          # пока читали, чат убрали из белого списка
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


def _extra_plan_sync(chat_id):
    """(с какого времени, до какого часа, на каком сообщении остановились) или None, если уже сделано."""
    conn = _connect()
    try:
        with conn:
            def get(name):
                row = conn.execute("SELECT v FROM kv WHERE k=?", (f"extra_{name}:{chat_id}",)).fetchone()
                return int(row[0]) if row else None
            if get("done"):
                return None
            top = get("top")
            if top is None:
                row = conn.execute("SELECT since FROM all_since WHERE chat_id=?", (chat_id,)).fetchone()
                if not row:
                    return None
                top = row[0]        # самый ранний уже посчитанный час: читаем строго раньше него
                conn.execute("INSERT INTO kv (k, v) VALUES (?, ?)", (f"extra_top:{chat_id}", top))
            return (top - MONTH_HOURS) * 3600, top * 3600, get("pos") or 0
    finally:
        conn.close()


def _extra_save_sync(chat_id, history, key, value):
    """Порция счётчиков и отметка о месте одной транзакцией: после обрыва ничего не задвоится."""
    conn = _connect()
    try:
        with conn:
            _write(conn, *history)
            conn.execute("INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                         (f"extra_{key}:{chat_id}", value))
    finally:
        conn.close()


async def extra_month(client, chat_id):
    """Разово добавляет месяц перед самыми ранними данными чата. Имеющееся не трогает и не перечитывает."""
    async with _backfill_locks.setdefault(f"extra{chat_id}", asyncio.Lock()):
        loop = asyncio.get_running_loop()
        epoch = _epoch[chat_id]
        plan = await loop.run_in_executor(None, _extra_plan_sync, chat_id)
        if plan is None:
            return
        start, top, pos = plan
        total = [0]

        async def save(history, key, value):
            async with _db_lock():
                if epoch != _epoch[chat_id]:
                    raise asyncio.InvalidStateError("чат убран из белого списка")
                await loop.run_in_executor(None, _extra_save_sync, chat_id, history, key, value)
            total[0] += sum(history[0].values())

        async def checkpoint(history, last_id):
            await save(history, "pos", last_id)

        older = {"offset_id": pos} if pos else {"offset_date": datetime.fromtimestamp(top, timezone.utc)}
        title = await _title(client, chat_id)
        log.info("Статистика: %s, дочитываю ещё месяц: с %s по %s", title, _stamp(start), _stamp(top))
        rest = await _read_history(client, chat_id, start, older=older, checkpoint=checkpoint)
        await save(rest, "done", 1)
        log.info("Статистика: %s, дополнительный месяц готов, добавлено сообщений: %s", title, total[0])


def _cleanup_plan_sync(chat_id):
    """(что ещё не вычищено, с какого времени, после какого id) или None, если всё сделано."""
    conn = _connect()
    try:
        def get(key):
            row = conn.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
            return int(row[0]) if row else None
        groups = [g for g in _EXCLUDED if not get(f"{g}_done4:{chat_id}")]
        row = conn.execute("SELECT since FROM all_since WHERE chat_id=?", (chat_id,)).fetchone()
        if not groups or not row:
            return None
        # недочитанный дополнительный месяц: всё, что старше места остановки, ещё не считалось
        pos = 0 if get(f"extra_done:{chat_id}") else get(f"extra_pos:{chat_id}") or 0
        return groups, row[0] * 3600, pos, get(f"clean4_pos:{chat_id}") or 0
    finally:
        conn.close()


def _subtract(conn, table, key, n):
    where = " AND ".join(f"{column}=?" for column in key)
    conn.execute(f"UPDATE {table} SET cnt=cnt-? WHERE {where}", (n, *key.values()))
    conn.execute(f"DELETE FROM {table} WHERE {where} AND cnt<=0", tuple(key.values()))


def _cleanup_apply_sync(chat_id, found, groups, position=0):
    """Вычитает найденные сообщения из всех счётчиков. Отправленное ботом из bot_sent не считалось."""
    conn = _connect()
    try:
        removed = 0
        with conn:
            sent = {r[0] for r in conn.execute("SELECT msg_id FROM bot_sent WHERE chat_id=?", (chat_id,))}
            for msg_id, user_id, hour, words in found:
                if msg_id in sent:
                    continue
                removed += 1
                who = {"chat_id": chat_id, "user_id": user_id}
                activity.add(conn, chat_id, hour, user_id, -1)
                _subtract(conn, "all_msgs", who, 1)
                for word, n in Counter(words).items():
                    row = conn.execute("SELECT id FROM dict WHERE word=?", (word,)).fetchone()
                    if row:
                        activity.add(conn, chat_id, hour, user_id, words={row[0]: -n})
                        _subtract(conn, "all_words", dict(who, word_id=row[0]), n)
            if position:        # порция: запоминаем место той же транзакцией, после обрыва не задвоится
                conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (f"clean4_pos:{chat_id}", position))
            else:
                conn.execute("DELETE FROM kv WHERE k=?", (f"clean4_pos:{chat_id}",))
                conn.executemany("INSERT OR REPLACE INTO kv (k, v) VALUES (?, 1)",
                                 [(f"{g}_done4:{chat_id}",) for g in groups])
        return removed
    finally:
        conn.close()


async def cleanup_history(client, chat_id, until):
    """Разово убирает из уже посчитанного лишние сообщения владельца. until: {группа: до какого времени}."""
    loop = asyncio.get_running_loop()
    epoch = _epoch[chat_id]
    plan = await loop.run_in_executor(None, _cleanup_plan_sync, chat_id)
    if plan is None:
        return
    groups, since, min_id, position = plan
    title = await _title(client, chat_id)
    log.info("Статистика: %s, убираю лишние сообщения: читаю всю историю до %s", title, _stamp(since))
    found, seen, last_id, removed = [], 0, 0, 0

    async def apply(position):
        nonlocal removed
        async with _db_lock():
            if epoch != _epoch[chat_id]:
                return False
            removed += await loop.run_in_executor(None, _cleanup_apply_sync, chat_id, found, groups, position)
        found.clear()
        return True

    # Поиск по автору в Telegram отдаёт не все сообщения, поэтому читаем историю подряд.
    kwargs = {"limit": None}
    if position:
        kwargs["offset_id"] = position
    if min_id:
        kwargs["min_id"] = min_id - 1
    async for m in client.iter_messages(chat_id, **kwargs):
        ts = m.date.timestamp()
        if ts < since:
            break
        if seen and seen % CHECKPOINT_EVERY == 0:
            if not await apply(last_id):
                return
        seen, last_id = seen + 1, m.id
        if seen % BACKFILL_PAUSE_EVERY == 0:
            await asyncio.sleep(1)
        if seen % (PROGRESS_EVERY * 5) == 0:
            log.info("Статистика: %s, чистка: прочитано %s, дошёл до %s, убрано %s",
                     title, seen, _stamp(ts), removed)
        if m.sender_id == CLEAN_USER_ID and _excluded(m.raw_text, [g for g in groups if ts < until[g]]):
            found.append((m.id, m.sender_id, _hour(ts), tokenize(m.raw_text)))
    if await apply(0):
        log.info("Статистика: %s, чистка закончена: прочитано %s, убрано из статистики: %s", title, seen, removed)


def _cleanup_until_sync(down_from):
    """Границы чистки: когда в последний раз работал бот без фильтра. Запоминаются один раз на группу."""
    conn = _connect()
    try:
        with conn:
            until = {}
            for g in _EXCLUDED:
                conn.execute("INSERT OR IGNORE INTO kv (k, v) VALUES (?, ?)", (f"{g}_until", down_from or time.time()))
                until[g] = conn.execute("SELECT v FROM kv WHERE k=?", (f"{g}_until",)).fetchone()[0]
            return until
    finally:
        conn.close()


def _forget_sync(chat_id):
    conn = _connect()
    try:
        with conn:
            for table in ("activity", "all_msgs", "all_words", "all_since", "names",
                          "chat_meta", "month_done", "bot_sent"):
                conn.execute(f"DELETE FROM {table} WHERE chat_id=?", (chat_id,))
            conn.execute("DELETE FROM kv WHERE k IN (?, ?)", (f"extra_top:{chat_id}", f"extra_pos:{chat_id}"))
            if chat_id in EXTRA_MONTH_CHATS:        # разовое задание после удаления не повторяем
                conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, 1)", (f"extra_done:{chat_id}",))
            conn.execute("DELETE FROM dict WHERE id NOT IN (SELECT word_id FROM words "
                         "UNION SELECT word_id FROM all_words)")
        try:
            conn.execute("VACUUM")          # чтобы файл базы действительно уменьшился
        except sqlite3.OperationalError:
            log.warning("База статистики не сжата: занята", exc_info=True)
    finally:
        conn.close()


async def forget_chat(chat_id):
    """Стирает всю статистику чата (вызывается при удалении из белого списка)."""
    _epoch[chat_id] += 1
    async with _db_lock():
        for counter in (_buf_msgs, _buf_words, _live_msgs, _live_words):
            _take(counter, chat_id)
        for store in (_names, _dirty_names, _sent_recent):
            for key in [k for k in store if k[0] == chat_id]:
                del store[key]
        _sent_unsaved[:] = [x for x in _sent_unsaved if x[0] != chat_id]
        _bots.difference_update([k for k in _bots if k[0] == chat_id])
        for store in (_first_live_id, _catch_upper, _titles):
            store.pop(chat_id, None)
        _known_chats.discard(chat_id)
        _month_done.discard(chat_id)
        await asyncio.get_running_loop().run_in_executor(None, _forget_sync, chat_id)


def _allowed_chats_sync():
    """Группы из белого списка бота; None, если список прочитать не удалось."""
    path = Path(__file__).resolve().parent.parent.parent / "whitelist.db"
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
            allowed = await loop.run_in_executor(None, _allowed_chats_sync)
            if allowed is not None and chat_id not in allowed:
                continue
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
        until = await loop.run_in_executor(None, _cleanup_until_sync, down_from)
        for chat_id in order:
            allowed = await loop.run_in_executor(None, _allowed_chats_sync)
            if (allowed is not None and chat_id not in allowed) or chat_id not in _month_done:
                continue
            try:
                await cleanup_history(client, chat_id, until)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("Чистка статистики не закончена, повторю при следующем запуске", exc_info=True)
        for chat_id in EXTRA_MONTH_CHATS:
            allowed = await loop.run_in_executor(None, _allowed_chats_sync)
            if chat_id not in (chats if allowed is None else allowed) or chat_id not in _month_done:
                continue
            try:
                await extra_month(client, chat_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("Дополнительный месяц не дочитан, продолжу при следующем запуске", exc_info=True)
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
                "SELECT d.word, user_id, SUM(cnt) FROM words JOIN dict d ON d.id=word_id "
                "WHERE chat_id=? AND hour>=? GROUP BY word_id, user_id",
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
    table, args = "all_words", (chat_id,)
    time_cond = ""
    if hours:
        table, time_cond = "words", " AND hour>=?"
        args += (int(_window_start(hours=hours)),)
    sql = (f"SELECT d.word, user_id, SUM(cnt) FROM {table} JOIN dict d ON d.id=word_id "
           f"WHERE chat_id=?{time_cond} AND word_id IN (SELECT id FROM dict WHERE word IN ({marks})) "
           "GROUP BY word_id, user_id")
    args += tuple(out)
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


def _word_totals(rows):
    """Из пар (слово, сколько раз) за один проход: всего слов, разных слов и топ TOP_N (чаще, затем по алфавиту)."""
    stats = [0, 0]

    def feed():
        for w, c in rows:
            stats[0] += c
            stats[1] += 1
            yield -c, w
    top = heapq.nsmallest(TOP_N, feed())
    return stats[0], stats[1], [(w, -c) for c, w in top]


def _top_all_sync(chat_id, hidden, hours=None, with_words=True):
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
            word_total, word_unique, top = _word_totals(conn.execute(
                f"SELECT d.word, t.n FROM (SELECT word_id, SUM(cnt) AS n FROM {words_table} "
                f"WHERE chat_id=?{cond} GROUP BY word_id) t JOIN dict d ON d.id=t.word_id", args))
            leaders = _leaders(conn, chat_id, [w for w, _ in top], hid, hours)
            for w, c in top:
                first = leaders[w][0] if leaders[w] else (0, "Пользователь", 0)
                words.append((w, first[0], first[1], c))
        return {
            "total": total, "participants": len(people), "since": since,
            "word_total": word_total, "word_unique": word_unique,
            "people": [(u, names.get(u, "Пользователь"), n) for u, n in people[:TOP_N]],
            "words": words, "leaders": leaders,
        }
    finally:
        conn.close()


# ───────────────────────── отрисовка ─────────────────────────

W = 1080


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
    from internals import glyphs
    return glyphs.clean(text)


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


def render(title, subtitle, columns, photos, extra="", stats=None):
    """Картинка топа за 24 часа (/стата и /слова). columns: [{uid, name, value, label, sub, others}].
    stats: плитки с итогами [(значение, подпись)]. Рисует fun_commands/stats/stat_cards.py."""
    from fun_commands.stats import stat_cards as sk
    if columns and "others" in columns[0]:
        rows = [{"word": c["label"], "total": c["value"], "leaders": c.get("others", [])} for c in columns]
        return sk.words_card(title, subtitle, stats or [], rows, photos,
                             "Слова и кто чаще всех их говорит", extra)
    rows = [{"uid": c["uid"], "name": c["name"], "value": c["value"], "sub": c.get("sub", "")}
            for c in columns]
    return sk.people_card(title, subtitle, stats or [], rows, photos, note=extra)


def _num(n):
    return f"{int(n):,}".replace(",", " ")


def render_all(data, photos, kind="msgs", title="Статистика сообщений"):
    """Картинка за период (неделя, месяц, всё время). kind: msgs или words. Рисует stat_cards.py."""
    from fun_commands.stats import stat_cards as sk
    days = max(1, int((time.time() - data["since"]) // 86400) + 1)
    note = sk.days_text(days)
    if kind == "words":
        items = [(_num(data["word_total"]), "слов"), (_num(data["word_unique"]), "разных слов"),
                 (_num(round(data["word_total"] / days)), "слов в сутки")]
        rows = [{"word": w, "total": c, "leaders": data["leaders"].get(w, [])}
                for w, _uid, _name, c in data["words"]]
        return sk.words_card(title, _period(data["since"]), items, rows, photos,
                             "Слова и кто чаще всех их говорит", note)
    items = [(_num(data["total"]), "сообщений"), (_num(data["participants"]), "участников"),
             (_num(round(data["total"] / days)), "сообщений в сутки")]
    rows = [{"uid": u, "name": n, "value": c, "sub": f"{round(c * 100 / data['total'])}%"}
            for u, n, c in data["people"]]
    return sk.people_card(title, _period(data["since"]), items, rows, photos, note=note)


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
    """Аватарки только из кеша: ответ не ждёт скачивания. Чего нет или что устарело, докачается в фоне."""
    ids = list(dict.fromkeys(ids))
    loop = asyncio.get_running_loop()
    photos = await loop.run_in_executor(None, _photos, ids)
    _avatars_in_background(client, ids)        # что свежее, refresh_users пропустит сам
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
            repeat_guard.refund()
            await _warn(event, "Подожди, в этом чате ещё готовится предыдущая команда.")
            return
        left = COMMAND_COOLDOWN - (time.time() - _last_run.get(key, 0))
        if left > 0:
            repeat_guard.refund()
            await _warn(event, f"Не так быстро: эту команду можно повторить через {int(left) + 1} сек.")
            return
        lock = _backfill_locks.get(chat_id)
        if chat_id not in _month_done and lock is not None and lock.locked():
            repeat_guard.refund()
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


async def _send_png(event, png, name="top.png"):
    bio = io.BytesIO(png)
    bio.name = name
    from internals.phrases import random_phrase
    from internals.bot_settings import phrases_on
    try:
        await event.client.send_file(
            event.chat_id, bio, reply_to=event.id, caption=random_phrase() if phrases_on(event.chat_id) else "")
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
        epoch = _epoch[chat_id]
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
            if epoch != _epoch[chat_id]:
                return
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

        if uid == CLEAN_USER_ID and _excluded(event.raw_text):
            return
        if getattr(event, "out", False):
            if _excluded(event.raw_text):
                return
            await asyncio.sleep(5)
            if await _bot_sent(chat_id, event.id):
                return
        if epoch != _epoch[chat_id]:
            return

        h = _hour(time.time())
        _buf_msgs[(chat_id, uid, h)] += 1
        for w in tokenize(word_ban.clean(chat_id, uid, event.raw_text)):
            _buf_words[(chat_id, uid, h, w)] += 1
        if chat_id not in _month_done:
            _live_msgs[(chat_id, uid, h)] += 1
            for w in tokenize(word_ban.clean(chat_id, uid, event.raw_text)):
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
                repeat_guard.refund()
                await event.client.send_human_message(
                    event.chat_id, "Пока нет сообщений за последние 24 часа.", reply_to=event.id)
                return
            photos = await _with_avatars(event.client, [u for u, _, _ in rows])
            png = await loop.run_in_executor(
                None, render, "Топ по сообщениям", _window_period(),
                render_messages(rows, total), photos, "за 24 часа",
                [(_num(total), "сообщений за 24 часа")])
            await _send_png(event, png)
        except ImportError:
            repeat_guard.refund()
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужны Pillow и NumPy: pkg install python-pillow python-numpy", reply_to=event.id)
        except Exception:
            repeat_guard.refund()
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
                None, _top_all_sync, event.chat_id, hidden, PERIOD_HOURS.get(period), kind == "words")
            rows = data and data["words" if kind == "words" else "people"]
            if not rows:
                repeat_guard.refund()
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
            png = await loop.run_in_executor(None, render_all, data, photos, kind, title)
            await _send_png(event, png)
        except ImportError:
            repeat_guard.refund()
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужны Pillow и NumPy: pkg install python-pillow python-numpy", reply_to=event.id)
        except Exception:
            repeat_guard.refund()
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
                repeat_guard.refund()
                await event.client.send_human_message(
                    event.chat_id, "Пока нет слов за последние 24 часа.", reply_to=event.id)
                return
            leaders = await loop.run_in_executor(
                None, _word_leaders_sync, event.chat_id, [r[0] for r in rows], hidden, WINDOW_HOURS)
            photos = await _with_avatars(event.client, [u for top in leaders.values() for u, _, _ in top])
            png = await loop.run_in_executor(
                None, render, "Топ слов", _window_period(),
                render_words(rows, leaders), photos, "за 24 часа")
            await _send_png(event, png)
        except ImportError:
            repeat_guard.refund()
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужны Pillow и NumPy: pkg install python-pillow python-numpy", reply_to=event.id)
        except Exception:
            repeat_guard.refund()
            log.warning("Ошибка /слова", exc_info=True)
