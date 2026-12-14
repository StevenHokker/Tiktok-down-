# -*- coding: utf-8 -*-
"""Топы чата за последние 24 часа картинкой: /стата (сообщения) и /слова (слова).

Вертикальные колонки, сверху у каждой аватарка участника. В топе слов на колонке стоит аватарка того,
кто сказал слово чаще всех.

/стата вся: общая картинка за всё время сбора (люди и слова вместе), горизонтальные полосы с аватарками.

Хранятся только почасовые счётчики (сообщения и слова по участникам), текст сообщений не сохраняется.
Данные старше двух суток удаляются. Если чат только что подключили, история за сутки один раз
подтягивается из Telegram целиком. После простоя бота пропущенные сообщения дочитываются сами.
"""
import asyncio
import base64
import io
import re
import sqlite3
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
KEEP_HOURS = 48
TOP_N = 10
PER_ROW = 5                    # колонок в одном ряду вертикальной картинки
FLUSH_EVERY = 30
BACKFILL_LIMIT = None           # читаем всё за сутки: стоп на первом сообщении старше 24 часов
BACKFILL_PAUSE_EVERY = 500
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
_state = {"task": None, "last_prune": 0, "me": None}


def _connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_FILE), timeout=10)
    conn.execute("PRAGMA busy_timeout=10000")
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
        conn.execute("""CREATE TABLE IF NOT EXISTS all_since (
            chat_id INTEGER PRIMARY KEY, since INTEGER NOT NULL)""")
        if fresh:       # уже собранное за последние сутки не теряем: переносим в общие счётчики
            conn.execute("INSERT INTO all_msgs SELECT chat_id, user_id, SUM(cnt) FROM msgs GROUP BY chat_id, user_id")
            conn.execute("INSERT INTO all_words SELECT chat_id, user_id, word, SUM(cnt) FROM words "
                         "GROUP BY chat_id, user_id, word")
            conn.execute("INSERT INTO all_since SELECT chat_id, MIN(hour) FROM msgs GROUP BY chat_id")
    return conn


def _hour(ts):
    return int(ts) // 3600


def _window_start(now=None):
    return _hour(now or time.time()) - (WINDOW_HOURS - 1)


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


def _flush_sync(msgs, words, names, prune, heartbeat=None):
    conn = _connect()
    try:
        with conn:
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
            if heartbeat:
                # всё, что пришло до этой отметки, уже в базе; после неё начинается «дыра» при простое
                conn.execute("INSERT INTO kv (k, v) VALUES ('alive', ?) "
                             "ON CONFLICT(k) DO UPDATE SET v=excluded.v", (heartbeat,))
            if prune:
                cutoff = _hour(time.time()) - KEEP_HOURS
                conn.execute("DELETE FROM msgs WHERE hour < ?", (cutoff,))
                conn.execute("DELETE FROM words WHERE hour < ?", (cutoff,))
                # таблица слов за всё время не должна раздуваться: при переполнении убираем разовые слова
                if conn.execute("SELECT COUNT(*) FROM all_words").fetchone()[0] > ALL_WORDS_MAX_ROWS:
                    conn.execute("DELETE FROM all_words WHERE cnt <= 1")
    finally:
        conn.close()


async def flush():
    """Сбрасывает накопленное в базу и отмечает момент, до которого всё сохранено."""
    global _buf_msgs, _buf_words, _dirty_names
    beat = time.time()
    msgs, words, names = _buf_msgs, _buf_words, _dirty_names
    _buf_msgs, _buf_words, _dirty_names = Counter(), Counter(), {}
    prune = beat - _state["last_prune"] > 3600
    if prune:
        _state["last_prune"] = beat
    try:
        await asyncio.get_running_loop().run_in_executor(
            None, _flush_sync, msgs, words, names, prune, beat)
    except Exception:
        log.warning("Не удалось сбросить счётчики в базу", exc_info=True)
        _buf_msgs.update(msgs)
        _buf_words.update(words)
        for k, v in names.items():
            _dirty_names.setdefault(k, v)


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

def _mark_backfilled_sync(chat_id):
    conn = _connect()
    try:
        with conn:
            conn.execute("UPDATE chat_meta SET backfilled=1 WHERE chat_id=?", (chat_id,))
    finally:
        conn.close()


async def _collect(client, chat_id, min_ts, max_ts=None, max_id=0):
    """Читает историю чата и добавляет в базу счётчики сообщений с датой не раньше min_ts
    (и раньше max_ts / с id меньше max_id, если заданы)."""
    loop = asyncio.get_running_loop()
    hidden = blocked_users.blocked_ids(chat_id)
    msgs, words, names, bots = Counter(), Counter(), {}, set()
    kwargs = {"limit": BACKFILL_LIMIT}
    if max_id:
        kwargs["max_id"] = max_id
    seen = 0
    try:
        async for m in client.iter_messages(chat_id, **kwargs):
            ts = m.date.timestamp() if m.date else 0
            if ts < min_ts:
                break
            seen += 1
            if seen % BACKFILL_PAUSE_EVERY == 0:
                await asyncio.sleep(1)
            if max_ts is not None and ts >= max_ts:
                continue            # это уже считает живой счётчик
            uid = m.sender_id
            if uid is None or uid in hidden or uid in bots:
                continue
            sender = m.sender
            if getattr(sender, "bot", False):
                bots.add(uid)
                continue
            h = _hour(ts)
            msgs[(chat_id, uid, h)] += 1
            if uid not in names and sender is not None:
                names[uid] = _display_name(sender)
            for w in tokenize(m.raw_text):
                words[(chat_id, uid, h, w)] += 1
    except asyncio.CancelledError:
        raise
    except Exception:
        log.warning("История чата %s прочиталась не полностью", chat_id, exc_info=True)
    await loop.run_in_executor(
        None, _flush_sync, msgs, words, {(chat_id, u): n for u, n in names.items()}, False)


async def backfill(client, chat_id):
    """Один раз на чат: считает сообщения за последние сутки, которые пришли до начала живого счёта."""
    lock = _backfill_locks.setdefault(chat_id, asyncio.Lock())
    async with lock:                # второй вызов подождёт и увидит, что всё уже посчитано
        loop = asyncio.get_running_loop()
        first_live, done = await loop.run_in_executor(None, _touch_chat_sync, chat_id, time.time())
        if done:
            return
        await _collect(client, chat_id, time.time() - WINDOW_HOURS * 3600, max_ts=first_live)
        await loop.run_in_executor(None, _mark_backfilled_sync, chat_id)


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
        now = time.time()
        if not down_from or now - down_from < 45:
            return
        floor = max(down_from, now - WINDOW_HOURS * 3600)
        loop = asyncio.get_running_loop()
        for chat_id, first_live, done in await loop.run_in_executor(None, _chats_sync):
            # чат, который ещё не подтягивали целиком, считаем только после начала живого счёта
            min_ts = floor if done else max(floor, first_live)
            try:
                await catch_up(client, chat_id, min_ts)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("Не удалось дочитать простой в чате %s", chat_id, exc_info=True)
            await asyncio.sleep(3)
        log.info("Статистика: простой дочитан")
    except asyncio.CancelledError:
        raise
    except Exception:
        log.warning("Сбой дочитывания простоя", exc_info=True)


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


def _top_all_sync(chat_id, hidden):
    """Сводка за всё время сбора: люди, слова, итоги."""
    hid = tuple(hidden)
    cond = f" AND user_id NOT IN ({','.join('?' * len(hid))})" if hid else ""
    args = (chat_id,) + hid
    conn = _connect()
    try:
        people = conn.execute(f"SELECT user_id, cnt FROM all_msgs WHERE chat_id=?{cond}", args).fetchall()
        if not people:
            return None
        people.sort(key=lambda r: (-r[1], r[0]))
        total = sum(n for _, n in people)
        names = dict(conn.execute("SELECT user_id, name FROM names WHERE chat_id=?", (chat_id,)).fetchall())
        row = conn.execute("SELECT since FROM all_since WHERE chat_id=?", (chat_id,)).fetchone()
        since = (row[0] * 3600) if row else time.time()
        words = []
        for w, c in conn.execute(
                f"SELECT word, SUM(cnt) c FROM all_words WHERE chat_id=?{cond} "
                "GROUP BY word ORDER BY c DESC, word LIMIT ?", args + (TOP_N,)).fetchall():
            uid = conn.execute(
                f"SELECT user_id FROM all_words WHERE chat_id=? AND word=?{cond} "
                "ORDER BY cnt DESC, user_id LIMIT 1", (chat_id, w) + hid).fetchone()[0]
            words.append((w, uid, names.get(uid, "Пользователь"), c))
        return {
            "total": total, "participants": len(people), "since": since,
            "people": [(u, names.get(u, "Пользователь"), n) for u, n in people[:TOP_N]],
            "words": words,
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

    def bar_h(c):
        return int(MIN_BAR + (MAX_BAR - MIN_BAR) * (c["value"] / biggest))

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
    bar_w = min(150, int(slot * 0.72))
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
            d.rounded_rectangle((x0 + bar_w * 0.62, top, x1, base), radius=30, fill=shade,
                                corners=(False, True, False, False))

            vf = _fit(d, str(c["value"]), bar_w - 10, 44, 24, True)
            _center(d, cx, top + 22, vf[0], vf[1], (30, 24, 50))

            av = _avatar_image(photos.get(c["uid"]), c["name"], c["uid"], AVATAR_D)
            ay = top - AVATAR_D - 14
            d.ellipse((cx - AVATAR_D / 2 - 6, ay - 6, cx + AVATAR_D / 2 + 6, ay + AVATAR_D + 6), fill=color)
            im.alpha_composite(av, (int(cx - AVATAR_D / 2), int(ay)))

            r = 24
            bx, by = cx + AVATAR_D / 2 - 8, ay + 8
            d.ellipse((bx - r, by - r, bx + r, by + r), fill=(30, 24, 50), outline=color, width=4)
            _center(d, bx, by - 17, str(rank + 1), _font(28 if rank < 9 else 24, True), TEXT)

            t, f = _fit(d, c["label"], slot - 12, 34, 20, True)
            _center(d, cx, base + 22, t, f, TEXT)
            if c.get("sub"):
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


def render_all(data, photos):
    """Общая картинка за всё время: плитки с итогами, люди и слова горизонтальными полосами."""
    from PIL import ImageDraw
    people, words = data["people"], data["words"]
    PAD, ROW, AV = 54, 104, 76
    head_h, tiles_h, sec_h = 244, 170, 84
    H2 = (head_h + tiles_h + sec_h + ROW * len(people)
          + ((sec_h + 20 + ROW * len(words)) if words else 0) + 70)
    im = _gradient(W, H2, A_BG_TOP, A_BG_BOTTOM).convert("RGBA")
    d = ImageDraw.Draw(im)

    days = max(1, int((time.time() - data["since"]) // 86400) + 1)
    t, f = _fit(d, "Вся статистика чата", W - 2 * PAD, 68, 38, True)
    d.text((PAD, 62), t, font=f, fill=TEXT)
    t, f = _fit(d, _period(data["since"]), W - 2 * PAD, 32, 20)
    d.text((PAD, 146), t, font=f, fill=MUTED)
    d.text((PAD, 190), f"дней в сборе: {days}", font=_font(26), fill=MUTED)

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
    section(y, "Кто пишет")
    y += sec_h
    peak = people[0][2] or 1
    for i, (uid, name, n) in enumerate(people):
        share = f"{round(n * 100 / data['total'])}%"
        row(y, i, uid, name, name, n, peak, share)
        y += ROW
    if words:
        y += 20
        section(y, "Топ слов и кто их чаще говорит")
        y += sec_h
        peak = words[0][3] or 1
        for i, (w, uid, name, n) in enumerate(words):
            row(y, i, uid, name, w, n, peak, "", who=True)
            y += ROW
    return _to_png(im.convert("RGB"))


def _to_png(im):
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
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


def render_words(rows):
    return [{"uid": u, "name": n, "value": c, "label": w, "sub": n} for w, u, n, c in rows]


# ───────────────────────── команды ─────────────────────────

async def _with_avatars(client, ids):
    ids = list(dict.fromkeys(ids))
    try:
        await asyncio.wait_for(avatars.refresh_users(client, ids, limit=len(ids)), timeout=min(90, 15 + 3 * len(ids)))
    except Exception:
        log.info("Аватарки для топа докачались не все", exc_info=True)
    return await asyncio.get_running_loop().run_in_executor(None, _photos, ids)


async def _send_png(event, png):
    bio = io.BytesIO(png)
    bio.name = "top.png"
    await event.client.send_file(event.chat_id, bio, reply_to=event.id)


def register_chat_stats(client):
    down_from = None
    try:
        down_from = _heartbeat_sync()
    except Exception:
        log.warning("Не прочитана отметка последней работы", exc_info=True)
    client.loop.create_task(_startup(client, down_from))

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

        h = _hour(time.time())
        _buf_msgs[(chat_id, uid, h)] += 1
        for w in tokenize(event.raw_text):
            _buf_words[(chat_id, uid, h, w)] += 1

    async def _prepare(event):
        await flush()
        await backfill(event.client, event.chat_id)
        return blocked_users.blocked_ids(event.chat_id)

    @client.on(events.NewMessage(pattern=r"^/стата(?:@\w+)?\s*$"))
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

    @client.on(events.NewMessage(pattern=r"^/стата(?:@\w+)?\s+вся\s*$"))
    async def chat_stats_all(event):
        if not event.is_group:
            return
        try:
            hidden = await _prepare(event)
            loop = asyncio.get_running_loop()
            data = await loop.run_in_executor(None, _top_all_sync, event.chat_id, hidden)
            if not data:
                await event.client.send_human_message(
                    event.chat_id, "Пока нет данных для общей статистики.", reply_to=event.id)
                return
            ids = [u for u, _, _ in data["people"]] + [u for _, u, _, _ in data["words"]]
            photos = await _with_avatars(event.client, ids)
            png = await loop.run_in_executor(None, render_all, data, photos)
            await _send_png(event, png)
        except ImportError:
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /стата вся", exc_info=True)

    @client.on(events.NewMessage(pattern=r"^/слова(?:@\w+)?\s*$"))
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
            photos = await _with_avatars(event.client, [u for _, u, _, _ in rows])
            png = await loop.run_in_executor(
                None, render, "Топ слов", _window_period(),
                render_words(rows), photos, "за 24 часа · на колонке тот, кто сказал слово чаще всех")
            await _send_png(event, png)
        except ImportError:
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /слова", exc_info=True)
