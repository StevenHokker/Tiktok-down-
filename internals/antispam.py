# -*- coding: utf-8 -*-
"""Антиспам для команд участников (настраивается для каждого чата)."""
import sqlite3
import time
from collections import OrderedDict, deque
from pathlib import Path

DB_FILE = Path(__file__).resolve().parent.parent / "command_rights.db"

MAX_COMMANDS = 5
WINDOW_SECONDS = 10
BLOCK_STEPS = (60, 300, 900)
FORGIVE_AFTER = 1800

OK, WARN, BLOCKED = "ok", "warn", "blocked"

_cfg = {}
_hits = {}
_blocked = {}
_strikes = {}
_verdicts = OrderedDict()


def _connect():
    conn = sqlite3.connect(str(DB_FILE), timeout=10)
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def init():
    with _connect() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS antispam_settings ("
            "chat_id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL, "
            "max_cmds INTEGER NOT NULL, window INTEGER NOT NULL, "
            "steps TEXT NOT NULL)"
        )
        rows = db.execute("SELECT * FROM antispam_settings").fetchall()
    _cfg.clear()
    for chat_id, en, mx, win, steps in rows:
        _cfg[chat_id] = {
            "enabled": bool(en), "max": mx, "window": win,
            "steps": tuple(int(x) for x in steps.split(",")),
        }


def get(chat_id):
    return _cfg.get(chat_id) or {
        "enabled": True, "max": MAX_COMMANDS,
        "window": WINDOW_SECONDS, "steps": tuple(BLOCK_STEPS),
    }


def _save(chat_id, cfg):
    _cfg[chat_id] = cfg
    with _connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO antispam_settings VALUES (?,?,?,?,?)",
            (chat_id, int(cfg["enabled"]), cfg["max"], cfg["window"],
             ",".join(map(str, cfg["steps"]))),
        )


def check(chat_id, user_id, msg_id=None, now=None):
    """Учитывает команду, возвращает OK, WARN или BLOCKED."""
    if user_id is None or not get(chat_id)["enabled"]:
        return OK
    now = time.monotonic() if now is None else now
    if msg_id is not None:
        cached = _verdicts.get((chat_id, msg_id))
        if cached is not None:
            return BLOCKED if cached == WARN else cached
    verdict = _evaluate(chat_id, (chat_id, user_id), now)
    if msg_id is not None:
        _verdicts[(chat_id, msg_id)] = verdict
        while len(_verdicts) > 300:
            _verdicts.popitem(last=False)
    return verdict


def _evaluate(chat_id, key, now):
    cfg = get(chat_id)
    until = _blocked.get(key)
    if until is not None:
        if now < until:
            return BLOCKED
        _blocked.pop(key, None)
        _hits.pop(key, None)
    hits = _hits.setdefault(key, deque())
    while hits and now - hits[0] > cfg["window"]:
        hits.popleft()
    hits.append(now)
    if len(hits) <= cfg["max"]:
        return OK
    count, last = _strikes.get(key, (0, now))
    count = 1 if now - last > FORGIVE_AFTER else count + 1
    _strikes[key] = (count, now)
    steps = cfg["steps"]
    _blocked[key] = now + steps[min(count, len(steps)) - 1]
    hits.clear()
    return WARN


def block_seconds(chat_id, user_id, now=None):
    now = time.monotonic() if now is None else now
    until = _blocked.get((chat_id, user_id))
    return max(0, int(until - now + 0.999)) if until else 0


def free(chat_id, user_id):
    """Снимает паузу и нарушения. True, если пауза была."""
    key = (chat_id, user_id)
    had = key in _blocked
    for d in (_blocked, _hits, _strikes):
        d.pop(key, None)
    return had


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
    "/antispam limit 5 10  (команд за секунд)\n"
    "/antispam block 60 300 900  (паузы по нарушениям)\n"
    "/antispam reset  (вернуть стандарт)\n"
    "/antispam free  (ответом на сообщение или ID: снять паузу)"
)


def status(chat_id):
    c = get(chat_id)
    steps = " → ".join(format_duration(x) for x in c["steps"])
    return (
        f"🛡 Антиспам в этом чате: {'включён' if c['enabled'] else 'выключен'}\n"
        f"Лимит: {c['max']} команд за {c['window']} сек\n"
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
    if sub == "block":
        vals = _ints(rest, 5, 86400) if 1 <= len(rest) <= 5 else None
        if not vals:
            return "❌ Формат: /antispam block 60 300 900 (1–5 значений, 5–86400 сек)."
        cfg["steps"] = tuple(vals)
        _save(chat_id, cfg)
        return "✅ Паузы: " + " → ".join(format_duration(x) for x in vals)
    if sub == "reset":
        _cfg.pop(chat_id, None)
        with _connect() as db:
            db.execute("DELETE FROM antispam_settings WHERE chat_id=?", (chat_id,))
        return "♻️ Настройки антиспама чата сброшены на стандартные."
    return "❌ Неизвестная настройка.\n\n" + USAGE


def reset():
    """Очистка памяти (для тестов)."""
    for d in (_cfg, _hits, _blocked, _strikes, _verdicts):
        d.clear()
