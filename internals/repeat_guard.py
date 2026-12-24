# -*- coding: utf-8 -*-
"""Лимит повторов: одна и та же справочная команда от одного участника не чаще
раза в заданное время, потому что ответ за это время почти не меняется.

«Та же самая» = тот же участник, чат, команда, аргументы и адресат:
/погода Москва и /погода Казань, /я на себя и /я на другого считаются разными.

Если команда не дала результата (нет города, ошибка, бот занят), обработчик
вызывает refund(), и попытка не считается.
"""
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar

from internals import antispam

MIN, HOUR = 60, 3600

# Сколько секунд ждать до повтора. Команд не из списка лимит не касается:
# игры, голосования и семейные действия каждый раз что-то меняют.
LIMITS = {
    "/погода": 30 * MIN,
    "/стата": 30 * MIN,
    "/слова": 30 * MIN,
    "/стата неделя": HOUR,
    "/слова неделя": HOUR,
    "/стата месяц": 3 * HOUR,
    "/слова месяц": 3 * HOUR,
    "/стата вся": 3 * HOUR,
    "/слова вся": 3 * HOUR,
    "/часы": HOUR,
    "/я": 30 * MIN,
    "/reptop": 30 * MIN,
    "/rep": 10 * MIN,
    "/repcase": 10 * MIN,
    "/auratop": 30 * MIN,
    "/aura": 5 * MIN,
    "/родословная": HOUR,
    "/браки": 30 * MIN,
    "/мойбрак": 10 * MIN,
    "/приют": 10 * MIN,
    "/кладбище": HOUR,
    "/graveyard": HOUR,
    "/питомец": 5 * MIN,
    "/амелиус": 5 * MIN,
}
# Карточки участников: свой и чужой профиль расходуют общий запас.
PROFILES = {"/я", "/rep", "/repcase", "/мойбрак"}
# Сколько вызовов за период; у остальных один. Три = первый и два повтора.
USES = {name: 3 for name in PROFILES | {"/погода"}}
# С аргументом это уже действие, а не просмотр (/питомец завести).
ONLY_BARE = {"/питомец"}

_used = {}         # ключ -> [когда сгорает каждый вызов, уже предупреждали]
_custom = {}       # (chat_id, команда) -> секунд (0 = без лимита)
_current = ContextVar("repeat_key", default=None)
_persist = False


@contextmanager
def _db():
    conn = sqlite3.connect(str(antispam.DB_FILE), timeout=10)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _write(sql, args=()):
    if not _persist:
        return
    try:
        with _db() as db:
            db.execute(sql, args)
    except sqlite3.Error:
        pass               # сбой базы команде не мешает


def init():
    """Загружает настройки и неистёкшие лимиты: перезапуск их не сбрасывает."""
    global _persist
    with _db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS repeat_uses ("
                   "chat_id INTEGER, user_id INTEGER, what TEXT, until REAL)")
        db.execute("CREATE TABLE IF NOT EXISTS repeat_limits ("
                   "chat_id INTEGER, command TEXT, seconds INTEGER, "
                   "PRIMARY KEY (chat_id, command))")
        db.execute("DELETE FROM repeat_uses WHERE until <= ?", (time.time(),))
        _used.clear()
        _custom.clear()
        for chat, user, what, until in db.execute("SELECT * FROM repeat_uses ORDER BY until"):
            _used.setdefault((chat, user, what), [[], False])[0].append(until)
        for chat, command, seconds in db.execute("SELECT * FROM repeat_limits"):
            _custom[(chat, command)] = seconds
    _persist = True


def _split(text):
    words = text.lower().replace("ё", "е").split()
    return words[0].split("@")[0], words[1:]


def limit_name(text):
    """Под каким именем искать лимит, или None, если команда не ограничена."""
    command, args = _split(text)
    if command in ONLY_BARE and args:
        return None
    full = " ".join([command] + args[:1])
    if full in LIMITS:
        return full
    return command if command in LIMITS else None


def limit_for(chat_id, name):
    if _custom.get((chat_id, "*")) == 0:
        return 0
    return _custom.get((chat_id, name), LIMITS.get(name, 0))


def acquire(chat_id, user_id, text, now=None):
    """Занимает попытку. Возвращает (сколько ждать, надо ли предупредить).

    (0, False) означает, что команду можно выполнять."""
    _current.set(None)
    name = limit_name(text)
    seconds = limit_for(chat_id, name) if name else 0
    if not seconds or user_id is None:
        return 0, False
    now = time.time() if now is None else now
    command, args = _split(text)
    what = command if command in PROFILES else " ".join([command] + args)
    key = (chat_id, user_id, what)
    if len(_used) > 2000:
        for old in [k for k, v in _used.items() if max(v[0], default=0) <= now]:
            del _used[old]
    entry = _used.setdefault(key, [[], False])
    entry[0] = [t for t in entry[0] if t > now]
    if len(entry[0]) >= USES.get(command, 1):
        notify, entry[1] = not entry[1], True
        return int(min(entry[0]) - now + 0.999), notify
    entry[0].append(now + seconds)
    entry[1] = False
    _current.set((key, now + seconds))
    _write("INSERT INTO repeat_uses VALUES (?,?,?,?)", key + (now + seconds,))
    return 0, False


def refund():
    """Текущая команда ничего не показала: этот вызов не считается."""
    current = _current.get()
    if current is None:
        return
    _current.set(None)
    key, until = current
    entry = _used.get(key)
    if entry and until in entry[0]:
        entry[0].remove(until)
    _write("DELETE FROM repeat_uses WHERE chat_id=? AND user_id=? AND what=? AND until=?",
           key + (until,))


def done():
    """Команда отработала: следующие обработчики не должны вернуть её попытку."""
    _current.set(None)


def free(chat_id, user_id):
    """Снимает все лимиты повторов участника. True, если были активные."""
    now = time.time()
    keys = [k for k in _used if k[:2] == (chat_id, user_id)]
    had = False
    for key in keys:
        active = [t for t in _used.pop(key)[0] if t > now]
        had = had or len(active) >= USES.get(key[2].split()[0], 1)
    _write("DELETE FROM repeat_uses WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    return had


def wait_text(left):
    minutes = (left + 59) // 60
    hours, minutes = divmod(minutes, 60)
    when = " ".join(p for p in (hours and f"{hours} ч", minutes and f"{minutes} мин") if p)
    return f"⏳ Ты это уже смотрел, ответ выше. Повторить можно через {when}."


def _set(chat_id, command, seconds):
    _custom[(chat_id, command)] = seconds
    _write("INSERT OR REPLACE INTO repeat_limits VALUES (?,?,?)", (chat_id, command, seconds))


def reset_settings(chat_id):
    for key in [k for k in _custom if k[0] == chat_id]:
        del _custom[key]
    _write("DELETE FROM repeat_limits WHERE chat_id=?", (chat_id,))


USAGE = ("/antispam repeat  (лимиты повторов)\n"
         "/antispam repeat on | off\n"
         "/antispam repeat /погода 60  (минуты, 0 = без лимита)")


def configure(chat_id, args):
    """Разбирает /antispam repeat <args> и возвращает текст ответа."""
    args = [a.lower().replace("ё", "е") for a in args]
    if not args:
        if _custom.get((chat_id, "*")) == 0:
            return "⏸ Лимит повторов выключен.\n\n" + USAGE
        lines = [f"{n}: {limit_for(chat_id, n) // 60} мин" for n in LIMITS]
        return "🔁 Повтор одной и той же команды:\n" + "\n".join(lines) + "\n\n" + USAGE
    if args == ["off"]:
        _set(chat_id, "*", 0)
        return "⏸ Лимит повторов выключен."
    if args == ["on"]:
        _set(chat_id, "*", 1)
        return "✅ Лимит повторов включён."
    name = " ".join(args[:-1])
    if name and not name.startswith("/"):
        name = "/" + name
    if name in LIMITS and args[-1].isdigit() and int(args[-1]) <= 1440:
        _set(chat_id, name, int(args[-1]) * 60)
        return f"✅ {name}: {int(args[-1])} мин."
    return "❌ Не понял.\n\n" + USAGE
