# -*- coding: utf-8 -*-
"""Антиспам для команд участников (настраивается для каждого чата).

Два уровня защиты:
  1. личный лимит: слишком частые команды одного участника -> предупреждение
     и пауза 60 -> 300 -> 900 сек (по умолчанию);
  2. общий лимит чата: если команды сыплются от многих людей сразу, лишние
     молча игнорируются (одно сообщение «слишком много команд» за окно).

Паузы и число нарушений хранятся в базе и переживают перезапуск бота.
Устаревшие записи периодически чистятся.
"""
import sqlite3
import time
from collections import OrderedDict, deque
from contextlib import contextmanager
from pathlib import Path

DB_FILE = Path(__file__).resolve().parent.parent / "command_rights.db"

MAX_COMMANDS = 5
WINDOW_SECONDS = 10
BLOCK_STEPS = (60, 300, 900)
# Ровный спам (команда раз в 2-3 сек) не превышает короткий лимит, поэтому
# есть второй: не больше LONG_FACTOR коротких лимитов за LONG_WINDOW секунд.
LONG_WINDOW = 60
# Длинные окна: (секунд, во сколько раз больше короткого лимита).
# При стандартных 5 командах это 10 за минуту, 30 за 10 минут, 60 за час.
TIERS = ((LONG_WINDOW, 2), (600, 6), (3600, 12))
FORGIVE_AFTER = 1800
CHAT_MAX = 20          # команд на весь чат
CHAT_WINDOW = 30       # за столько секунд (0 команд = лимит выключен)
CLEANUP_EVERY = 300

OK, WARN, BLOCKED, BUSY = "ok", "warn", "blocked", "busy"

_cfg = {}
_hits = {}
_since = {}           # (участник, окно) -> с какого момента это окно считает заново
_blocked = {}
_strikes = {}
_verdicts = OrderedDict()
_chat_hits = {}
_busy_until = {}
_names = {}
_persist = False       # включается в init(): тесты базу не трогают
_last_cleanup = None


# ── база ─────────────────────────────────────────────────────────────

def _connect():
    conn = sqlite3.connect(str(DB_FILE), timeout=10)
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


@contextmanager
def _db():
    """Соединение с коммитом и обязательным закрытием."""
    conn = _connect()
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    global _persist, _last_cleanup
    with _db() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS antispam_settings ("
            "chat_id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL, "
            "max_cmds INTEGER NOT NULL, window INTEGER NOT NULL, "
            "steps TEXT NOT NULL)"
        )
        cols = {r[1] for r in db.execute("PRAGMA table_info(antispam_settings)")}
        if "chat_max" not in cols:
            db.execute(
                "ALTER TABLE antispam_settings "
                f"ADD COLUMN chat_max INTEGER NOT NULL DEFAULT {CHAT_MAX}"
            )
        if "chat_window" not in cols:
            db.execute(
                "ALTER TABLE antispam_settings "
                f"ADD COLUMN chat_window INTEGER NOT NULL DEFAULT {CHAT_WINDOW}"
            )
        db.execute(
            "CREATE TABLE IF NOT EXISTS antispam_blocks ("
            "chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
            "until REAL NOT NULL, strikes INTEGER NOT NULL, "
            "last_strike REAL NOT NULL, name TEXT NOT NULL DEFAULT '', "
            "PRIMARY KEY (chat_id, user_id))"
        )
        settings = db.execute(
            "SELECT chat_id, enabled, max_cmds, window, steps, "
            "chat_max, chat_window FROM antispam_settings"
        ).fetchall()
        blocks = db.execute(
            "SELECT chat_id, user_id, until, strikes, last_strike, name "
            "FROM antispam_blocks"
        ).fetchall()

    _cfg.clear()
    for chat_id, en, mx, win, steps, cmx, cwin in settings:
        _cfg[chat_id] = {
            "enabled": bool(en), "max": mx, "window": win,
            "steps": tuple(int(x) for x in steps.split(",")),
            "chat_max": cmx, "chat_window": cwin,
        }

    # Паузы и нарушения восстанавливаются: часы базы (время суток)
    # пересчитываются в monotonic-часы текущего запуска.
    for d in (_hits, _since, _blocked, _strikes, _chat_hits, _busy_until, _names):
        d.clear()
    wall, mono = time.time(), time.monotonic()
    for chat_id, user_id, until, count, last, name in blocks:
        key = (chat_id, user_id)
        if until <= wall and wall - last > FORGIVE_AFTER * count:
            continue  # устарело, почистится при ближайшей очистке
        if until > wall:
            _blocked[key] = mono + (until - wall)
        _strikes[key] = (count, mono + (last - wall))
        if name:
            _names[key] = name

    _persist = True
    _last_cleanup = None


def _store(key, now):
    """Сохраняет паузу и нарушения участника. Сбой базы команде не мешает."""
    if not _persist:
        return
    wall = time.time()
    until = _blocked.get(key)
    count, last = _strikes.get(key, (0, now))
    try:
        with _db() as db:
            db.execute(
                "INSERT OR REPLACE INTO antispam_blocks "
                "(chat_id, user_id, until, strikes, last_strike, name) "
                "VALUES (?,?,?,?,?,?)",
                (key[0], key[1],
                 wall + (until - now) if until else 0.0,
                 count, wall + (last - now), _names.get(key, "")),
            )
    except sqlite3.Error:
        pass


def _forget_db(key):
    if not _persist:
        return
    try:
        with _db() as db:
            db.execute(
                "DELETE FROM antispam_blocks WHERE chat_id=? AND user_id=?", key
            )
    except sqlite3.Error:
        pass


# ── настройки ────────────────────────────────────────────────────────

def get(chat_id):
    return _cfg.get(chat_id) or {
        "enabled": True, "max": MAX_COMMANDS,
        "window": WINDOW_SECONDS, "steps": tuple(BLOCK_STEPS),
        "chat_max": CHAT_MAX, "chat_window": CHAT_WINDOW,
    }


def _save(chat_id, cfg):
    _cfg[chat_id] = cfg
    with _db() as db:
        db.execute(
            "INSERT OR REPLACE INTO antispam_settings "
            "(chat_id, enabled, max_cmds, window, steps, chat_max, chat_window) "
            "VALUES (?,?,?,?,?,?,?)",
            (chat_id, int(cfg["enabled"]), cfg["max"], cfg["window"],
             ",".join(map(str, cfg["steps"])),
             cfg["chat_max"], cfg["chat_window"]),
        )


# ── проверка ─────────────────────────────────────────────────────────

def check(chat_id, user_id, msg_id=None, now=None):
    """Учитывает команду, возвращает OK, WARN, BLOCKED или BUSY."""
    if user_id is None or not get(chat_id)["enabled"]:
        return OK
    now = time.monotonic() if now is None else now
    if msg_id is not None:
        cached = _verdicts.get((chat_id, msg_id))
        if cached is not None:
            return BLOCKED if cached == WARN else cached
    _maybe_cleanup(now)
    verdict = _evaluate(chat_id, (chat_id, user_id), now)
    if verdict == OK:
        verdict = _chat_gate(chat_id, now)
    if msg_id is not None:
        _verdicts[(chat_id, msg_id)] = verdict
        while len(_verdicts) > 300:
            _verdicts.popitem(last=False)
    return verdict


def windows(chat_id):
    """Все личные лимиты чата: [(команд, секунд)], от короткого к длинному."""
    cfg = get(chat_id)
    return [(cfg["max"], cfg["window"])] + [
        (cfg["max"] * factor, window) for window, factor in TIERS
        if window > cfg["window"]]


def _evaluate(chat_id, key, now):
    cfg = get(chat_id)
    until = _blocked.get(key)
    if until is not None:
        if now < until:
            return BLOCKED
        _blocked.pop(key, None)
    hits = _hits.setdefault(key, deque())
    limits = windows(chat_id)
    longest = max(window for _, window in limits)
    while hits and now - hits[0] >= longest:
        hits.popleft()
    hits.append(now)
    broken = [window for limit, window in limits
              if sum(1 for t in hits
                     if now - t < window
                     and t > _since.get((key, window), float("-inf"))) > limit]
    if not broken:
        return OK
    # Сработавшее окно и более короткие начинают заново. Более длинные помнят
    # и команды до паузы.
    for _, window in limits:
        if window <= max(broken):
            _since[(key, window)] = now
    count, last = _strikes.get(key, (0, now))
    # Каждые полчаса спокойствия после паузы снимают одно нарушение.
    count = max(0, count - int(max(0, now - last) // FORGIVE_AFTER)) + 1
    steps = cfg["steps"]
    pause = steps[min(count, len(steps)) - 1]
    _strikes[key] = (count, now + pause)
    _blocked[key] = now + pause
    _store(key, now)
    return WARN


def _chat_gate(chat_id, now):
    """Общий лимит чата. В счёт идут только принятые команды."""
    cfg = get(chat_id)
    limit, window = cfg["chat_max"], cfg["chat_window"]
    if not limit:
        return OK
    hits = _chat_hits.setdefault(chat_id, deque())
    while hits and now - hits[0] > window:
        hits.popleft()
    if len(hits) >= limit:
        return BUSY
    hits.append(now)
    return OK


def busy_notice(chat_id, now=None):
    """True один раз за окно: пора сказать, что команд слишком много."""
    now = time.monotonic() if now is None else now
    until = _busy_until.get(chat_id)
    if until is not None and now < until:
        return False
    _busy_until[chat_id] = now + get(chat_id)["chat_window"]
    return True


def busy_text():
    return "⏳ Слишком много команд сразу. Подожди немного и повтори."


# ── сведения о нарушителях ───────────────────────────────────────────

def block_seconds(chat_id, user_id, now=None):
    now = time.monotonic() if now is None else now
    until = _blocked.get((chat_id, user_id))
    return max(0, int(until - now + 0.999)) if until else 0


def strikes(chat_id, user_id):
    return _strikes.get((chat_id, user_id), (0, 0))[0]


def is_final_step(chat_id, user_id):
    """True, если участник дошёл до самой длинной паузы."""
    return strikes(chat_id, user_id) >= len(get(chat_id)["steps"])


def remember_name(chat_id, user_id, name, now=None):
    key = (chat_id, user_id)
    _names[key] = str(name)[:64]
    _store(key, time.monotonic() if now is None else now)


def free(chat_id, user_id):
    """Снимает паузу и нарушения. True, если пауза была."""
    key = (chat_id, user_id)
    had = key in _blocked
    for d in (_blocked, _hits, _strikes):
        d.pop(key, None)
    for mark in [m for m in _since if m[0] == key]:
        del _since[mark]
    _forget_db(key)
    return had


def list_text(chat_id, now=None):
    """Кто сейчас в паузе в этом чате."""
    now = time.monotonic() if now is None else now
    rows = sorted(
        ((key, until) for key, until in _blocked.items()
         if key[0] == chat_id and until > now),
        key=lambda r: r[1],
    )
    if not rows:
        return "✅ Сейчас никто не в паузе."
    lines = ["⏸ В ПАУЗЕ СЕЙЧАС", ""]
    for i, ((_, user_id), until) in enumerate(rows):
        branch = "└" if i == len(rows) - 1 else "├"
        name = _names.get((chat_id, user_id))
        label = f"{name} ({user_id})" if name else str(user_id)
        left = int(until - now + 0.999)
        lines.append(
            f"{branch} {label}: ещё {format_duration(left)}, "
            f"нарушений: {strikes(chat_id, user_id)}"
        )
    return "\n".join(lines)


# ── очистка памяти ───────────────────────────────────────────────────

def _maybe_cleanup(now):
    global _last_cleanup
    if _last_cleanup is None or now < _last_cleanup:
        _last_cleanup = now
        return
    if now - _last_cleanup >= CLEANUP_EVERY:
        _last_cleanup = now
        cleanup(now)


def cleanup(now=None):
    """Удаляет из памяти и базы всё, что уже не влияет на решения."""
    now = time.monotonic() if now is None else now

    for key, until in list(_blocked.items()):
        if until <= now:
            _blocked.pop(key, None)

    for key, (count, last) in list(_strikes.items()):
        if key not in _blocked and now - last > FORGIVE_AFTER * count:
            _strikes.pop(key, None)
            _names.pop(key, None)

    for key, hits in list(_hits.items()):
        window = max(w for _, w in windows(key[0]))
        while hits and now - hits[0] >= window:
            hits.popleft()
        if not hits and key not in _blocked:
            _hits.pop(key, None)

    for mark in [m for m in _since if m[0] not in _hits]:
        del _since[mark]

    for chat_id, hits in list(_chat_hits.items()):
        window = get(chat_id)["chat_window"]
        while hits and now - hits[0] > window:
            hits.popleft()
        if not hits:
            _chat_hits.pop(chat_id, None)

    for chat_id, until in list(_busy_until.items()):
        if until <= now:
            _busy_until.pop(chat_id, None)

    if _persist:
        wall = time.time()
        try:
            with _db() as db:
                db.execute(
                    "DELETE FROM antispam_blocks "
                    "WHERE until <= ? AND last_strike + ? * strikes < ?",
                    (wall, FORGIVE_AFTER, wall),
                )
        except sqlite3.Error:
            pass


# ── тексты и настройка ───────────────────────────────────────────────

def format_duration(s):
    if s >= 60 and s % 60 == 0:
        return f"{s // 60} мин"
    if s > 60:
        return f"{s // 60} мин {s % 60} сек"
    return f"{s} сек"


def warning_text(name, chat_id, user_id):
    left = block_seconds(chat_id, user_id)
    return (f"⚠️ {name}, не спамь командами. "
            f"Все твои команды отключены на {format_duration(left)}.")


USAGE = (
    "/antispam on | off\n"
    "/antispam limit 5 10  (команд за секунд, на человека)\n"
    "/antispam chat 20 30  (команд за секунд, на весь чат)\n"
    "/antispam chat off  (выключить общий лимит)\n"
    "/antispam block 60 300 900  (паузы по нарушениям)\n"
    "/antispam list  (кто сейчас в паузе)\n"
    "/antispam reset  (вернуть стандарт)\n"
    "/antispam free  (ответом на сообщение или ID: снять паузу)"
)


def status(chat_id):
    c = get(chat_id)
    steps = " → ".join(format_duration(x) for x in c["steps"])
    chat_line = (
        f"Общий лимит чата: {c['chat_max']} команд за {c['chat_window']} сек"
        if c["chat_max"] else "Общий лимит чата: выключен"
    )
    long_line = "".join(
        f"И не больше {limit} команд за {format_duration(window)}\n"
        for limit, window in windows(chat_id)[1:])
    return (
        f"🛡 Антиспам в этом чате: {'включён' if c['enabled'] else 'выключен'}\n"
        f"Лимит: {c['max']} команд за {c['window']} сек\n"
        f"{long_line}"
        f"{chat_line}\n"
        f"Паузы: {steps}\n\n{USAGE}"
    )


def _ints(args, lo, hi):
    try:
        vals = [int(x) for x in args]
    except ValueError:
        return None
    return vals if all(lo <= v <= hi for v in vals) else None


def configure(chat_id, args):
    """Разбирает /antispam <аргументы> и возвращает текст ответа."""
    if not args or args[0].lower() in ("status", "статус"):
        return status(chat_id)
    sub, rest = args[0].lower(), args[1:]
    cfg = dict(get(chat_id))
    if sub == "list":
        return list_text(chat_id)
    if sub == "on":
        cfg["enabled"] = True
        _save(chat_id, cfg)
        return "✅ Антиспам включён."
    if sub == "off":
        cfg["enabled"] = False
        _save(chat_id, cfg)
        return "⏸ Антиспам выключен в этом чате."
    if sub == "limit":
        vals = _ints(rest, 1, 300) if len(rest) == 2 else None
        if not vals or vals[0] > 50:
            return "❌ Формат: /antispam limit 5 10 (команд 1–50, секунд 1–300)."
        cfg["max"], cfg["window"] = vals
        _save(chat_id, cfg)
        return f"✅ Лимит: {vals[0]} команд за {vals[1]} сек."
    if sub == "chat":
        if len(rest) == 1 and rest[0].lower() in ("off", "0"):
            cfg["chat_max"] = 0
            _save(chat_id, cfg)
            return "⏸ Общий лимит чата выключен."
        vals = _ints(rest, 1, 600) if len(rest) == 2 else None
        if not vals or vals[0] > 500 or vals[1] < 5:
            return ("❌ Формат: /antispam chat 20 30 "
                    "(команд 1–500, секунд 5–600) или /antispam chat off.")
        cfg["chat_max"], cfg["chat_window"] = vals
        _save(chat_id, cfg)
        return f"✅ Общий лимит чата: {vals[0]} команд за {vals[1]} сек."
    if sub == "block":
        vals = _ints(rest, 5, 86400) if 1 <= len(rest) <= 5 else None
        if not vals:
            return "❌ Формат: /antispam block 60 300 900 (1–5 значений, 5–86400 сек)."
        cfg["steps"] = tuple(vals)
        _save(chat_id, cfg)
        return "✅ Паузы: " + " → ".join(format_duration(x) for x in vals)
    if sub == "reset":
        _cfg.pop(chat_id, None)
        with _db() as db:
            db.execute("DELETE FROM antispam_settings WHERE chat_id=?", (chat_id,))
        return "♻️ Настройки антиспама чата сброшены на стандартные."
    return "❌ Неизвестная настройка.\n\n" + USAGE


def reset():
    """Очистка памяти (для тестов). База и режим сохранения не затрагиваются."""
    global _last_cleanup
    for d in (_cfg, _hits, _since, _blocked, _strikes, _verdicts,
              _chat_hits, _busy_until, _names):
        d.clear()
    _last_cleanup = None
