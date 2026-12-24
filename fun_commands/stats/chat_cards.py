"""Картинки-карточки по статистике чата: /часы (когда чат живёт) и /я (личная карточка участника).

Данные берутся из тех же счётчиков, что и у /стата, поэтому ничего отдельно не собирается.
Время везде по часам устройства, на котором работает бот.
"""
import asyncio
import datetime
import time

from telethon import events

from administration.bot_logging import get_logger
from internals import blocked_users
from fun_commands.stats import chat_stats as cs
from internals import repeat_guard

log = get_logger("chat_cards")

DAY_NAMES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
DAY_FULL = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
DAILY_DAYS = 28                 # столбиков в графике «по дням»: все дни целиком
TOP_WORDS = 6
PARTS = [("Сова", 0, 6), ("Жаворонок", 6, 12), ("Дневной житель", 12, 18), ("Вечерний человек", 18, 24)]


# ───────────────────────── данные ─────────────────────────

def _local(hour):
    return time.localtime(hour * 3600)


def _heat_sync(chat_id, hidden):
    """Сообщения чата за 30 дней по дням недели и часам суток (локальное время)."""
    start = cs._window_start(hours=cs.MONTH_HOURS)
    hid = tuple(hidden)
    cond = f" AND user_id NOT IN ({','.join('?' * len(hid))})" if hid else ""
    conn = cs._connect()
    try:
        rows = conn.execute(
            f"SELECT hour, SUM(cnt) FROM msgs WHERE chat_id=? AND hour>=?{cond} GROUP BY hour",
            (chat_id, start) + hid).fetchall()
    finally:
        conn.close()
    grid = [[0] * 24 for _ in range(7)]
    for h, n in rows:
        lt = _local(h)
        grid[lt.tm_wday][lt.tm_hour] += n
    total = sum(sum(r) for r in grid)
    if not total:
        return None
    by_hour = [sum(grid[d][h] for d in range(7)) for h in range(24)]
    by_day = [sum(r) for r in grid]
    since = min(h for h, _ in rows) * 3600
    return {"grid": grid, "by_hour": by_hour, "by_day": by_day, "total": total, "since": since,
            "night": sum(by_hour[0:6])}


def _me_sync(chat_id, user_id, hidden):
    """Личная карточка: итоги, место в чате, графики по дням и часам, любимые слова."""
    if user_id in hidden:
        return None
    start = cs._window_start(hours=cs.MONTH_HOURS)
    conn = cs._connect()
    try:
        mine = conn.execute("SELECT hour, cnt FROM msgs WHERE chat_id=? AND user_id=? AND hour>=?",
                            (chat_id, user_id, start)).fetchall()
        month_people = [(u, n) for u, n in conn.execute(
            "SELECT user_id, SUM(cnt) FROM msgs WHERE chat_id=? AND hour>=? GROUP BY user_id",
            (chat_id, start)) if u not in hidden]
        all_people = [(u, n) for u, n in conn.execute(
            "SELECT user_id, cnt FROM all_msgs WHERE chat_id=?", (chat_id,)) if u not in hidden]
        words = conn.execute(
            "SELECT word, SUM(cnt) c FROM words JOIN dict ON dict.id=word_id WHERE chat_id=? AND user_id=? AND hour>=? "
            "GROUP BY word ORDER BY c DESC, word LIMIT ?", (chat_id, user_id, start, TOP_WORDS)).fetchall()
        word_total = conn.execute(
            "SELECT COALESCE(SUM(cnt), 0) FROM words WHERE chat_id=? AND user_id=? AND hour>=?",
            (chat_id, user_id, start)).fetchone()[0]
        name = conn.execute("SELECT name FROM names WHERE chat_id=? AND user_id=?",
                            (chat_id, user_id)).fetchone()
        total_all = conn.execute("SELECT cnt FROM all_msgs WHERE chat_id=? AND user_id=?",
                                 (chat_id, user_id)).fetchone()
        w7 = int(cs._window_start(hours=7 * 24))
        w14 = int(cs._window_start(hours=14 * 24))
        week_now = conn.execute(
            "SELECT user_id, SUM(cnt) FROM msgs WHERE chat_id=? AND hour>=? GROUP BY user_id",
            (chat_id, w7)).fetchall()
        week_prev = conn.execute(
            "SELECT user_id, SUM(cnt) FROM msgs WHERE chat_id=? AND hour>=? AND hour<? GROUP BY user_id",
            (chat_id, w14, w7)).fetchall()
        mine_words = conn.execute(
            "SELECT word, SUM(cnt) c FROM words JOIN dict ON dict.id=word_id WHERE chat_id=? AND user_id=? AND hour>=? "
            "GROUP BY word HAVING c>=4 ORDER BY c DESC LIMIT 150", (chat_id, user_id, start)).fetchall()
        chat_words = {}
        if mine_words:
            hid = tuple(hidden)
            hcond = f" AND user_id NOT IN ({','.join('?' * len(hid))})" if hid else ""
            marks = ",".join("?" * len(mine_words))
            for w, c in conn.execute(
                    f"SELECT word, SUM(cnt) FROM words JOIN dict ON dict.id=word_id WHERE chat_id=? AND hour>=?{hcond} "
                    f"AND word IN ({marks}) GROUP BY word",
                    (chat_id, start) + hid + tuple(w for w, _ in mine_words)):
                chat_words[w] = c
    finally:
        conn.close()
    total_all = total_all[0] if total_all else 0
    if not mine and not total_all:
        return None

    now_h = cs._hour(time.time())
    d1 = sum(n for h, n in mine if h >= cs._window_start())
    d7 = sum(n for h, n in mine if h >= cs._window_start(hours=7 * 24))
    d30 = sum(n for _, n in mine)

    today = datetime.date.today().toordinal()
    per_day = {}
    hours = [0] * 24
    for h, n in mine:
        lt = _local(h)
        day = datetime.date(lt.tm_year, lt.tm_mon, lt.tm_mday).toordinal()
        per_day[day] = per_day.get(day, 0) + n
        hours[lt.tm_hour] += n
    daily = [per_day.get(today - i, 0) for i in range(DAILY_DAYS - 1, -1, -1)]

    streak = 0
    day = today if per_day.get(today) else today - 1     # сегодня ещё может быть не писал
    while per_day.get(day):
        streak += 1
        day -= 1

    month_people.sort(key=lambda r: -r[1])
    all_people.sort(key=lambda r: -r[1])
    rank30 = next((i for i, (u, _) in enumerate(month_people, 1) if u == user_id), None)
    rank_all = next((i for i, (u, _) in enumerate(all_people, 1) if u == user_id), None)
    chat_month = sum(n for _, n in month_people)
    parts = [sum(hours[a:b]) for _, a, b in PARTS]
    kind = PARTS[parts.index(max(parts))][0] if d30 else None
    first = min((h for h, _ in mine), default=now_h) * 3600
    active_days = max(1, min(30, int((time.time() - first) // 86400) + 1))
    prev7 = sum(n for h, n in mine if cs._window_start(hours=14 * 24) <= h < cs._window_start(hours=7 * 24))
    if prev7:
        pct = round((d7 - prev7) * 100 / prev7)
        trend = f"{pct:+d}%" if pct else "0%"
    else:
        trend = "новое" if d7 else "нет"
    wpm = f"{word_total / d30:.1f}".replace(".", ",") if d30 else "нет"

    def _rank(rows):
        rows = sorted(((u, n) for u, n in rows if u not in hidden), key=lambda r: (-r[1], r[0]))
        pos = next((i for i, (u, _) in enumerate(rows, 1) if u == user_id), None)
        return pos, len(rows)
    week_rank, week_of = _rank(week_now)
    week_prev_rank, _ = _rank(week_prev)

    own = []
    msg_share = d30 / chat_month if chat_month else 0
    for w, u in mine_words:
        share = u / max(chat_words.get(w, u), u)
        if msg_share and share / msg_share >= 1.5 and share >= 0.25:
            own.append((w, u, round(share * 100)))
    own.sort(key=lambda r: -(r[1] * r[2]))
    return {
        "trend": trend, "wpm": wpm, "week_rank": week_rank, "week_of": week_of,
        "week_prev": week_prev_rank, "own": own[:5],
        "name": name[0] if name else "Участник", "d1": d1, "d7": d7, "d30": d30, "total": total_all,
        "rank30": rank30, "of30": len(month_people), "rank_all": rank_all, "of_all": len(all_people),
        "share": round(d30 * 100 / chat_month) if chat_month else 0, "daily": daily, "hours": hours,
        "words": words, "word_total": word_total, "streak": streak, "kind": kind,
        "per_day": round(d30 / active_days, 1), "since": first,
    }


# ───────────────────────── отрисовка ─────────────────────────

def render_hours(data):
    """Картинка /часы: тепловая карта «день недели × час», столбики по часам и по дням недели."""
    days = max(1, min(30, int((time.time() - data["since"]) // 86400) + 1))
    from fun_commands.stats import stat_cards as sk   # тянет numpy: грузим при первой картинке
    return sk.hours_card(data, cs._period(data["since"]), days, DAY_NAMES, DAY_FULL)


def render_me(data, photo, uid):
    """Карточка /я: аватарка, итоги, график по дням, график по часам, любимые слова."""
    today = datetime.date.today()
    labels = [(today - datetime.timedelta(days=DAILY_DAYS - 1 - i)).strftime("%d") for i in range(DAILY_DAYS)]
    from fun_commands.stats import stat_cards as sk
    return sk.me_card(data, photo, uid, labels)


# ───────────────────────── команды ─────────────────────────

async def _prepare(event):
    if event.chat_id not in cs._month_done:
        await event.client.send_human_message(
            event.chat_id, "Собираю статистику за месяц, это может занять несколько минут.", reply_to=event.id)
        try:
            await cs.month_backfill(event.client, event.chat_id)
        except Exception:
            log.warning("Месяц чата %s не собрался", event.chat_id, exc_info=True)
    await cs.flush()
    return blocked_users.blocked_ids(event.chat_id)


def register_chat_cards(client):
    @client.on(events.NewMessage(pattern=r"(?i)^/часы(?:@\w+)?\s*$"))
    @cs.one_at_a_time
    async def chat_hours(event):
        if not event.is_group:
            return
        try:
            hidden = await _prepare(event)
            loop = asyncio.get_running_loop()
            data = await loop.run_in_executor(None, _heat_sync, event.chat_id, hidden)
            if not data:
                repeat_guard.refund()
                await event.client.send_human_message(event.chat_id, "Пока нет данных.", reply_to=event.id)
                return
            await cs._send_png(event, await loop.run_in_executor(None, render_hours, data))
        except ImportError:
            repeat_guard.refund()
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужны Pillow и NumPy: pkg install python-pillow python-numpy", reply_to=event.id)
        except Exception:
            repeat_guard.refund()
            log.warning("Ошибка /часы", exc_info=True)

    @client.on(events.NewMessage(pattern=r"(?i)^/я(?:@\w+)?\s*$"))
    @cs.one_at_a_time
    async def chat_me(event):
        if not event.is_group:
            return
        try:
            uid = event.sender_id
            if event.is_reply:                      # ответом на сообщение: карточка того, кому ответили
                reply = await event.get_reply_message()
                if reply is not None and reply.sender_id:
                    uid = reply.sender_id
            if uid is None:
                return
            hidden = await _prepare(event)
            loop = asyncio.get_running_loop()
            data = await loop.run_in_executor(None, _me_sync, event.chat_id, uid, hidden)
            if not data:
                repeat_guard.refund()
                await event.client.send_human_message(
                    event.chat_id, "Про этого участника пока нет данных.", reply_to=event.id)
                return
            photos = await cs._with_avatars(event.client, [uid])
            png = await loop.run_in_executor(None, render_me, data, photos.get(uid), uid)
            await cs._send_png(event, png)
        except ImportError:
            repeat_guard.refund()
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужны Pillow и NumPy: pkg install python-pillow python-numpy", reply_to=event.id)
        except Exception:
            repeat_guard.refund()
            log.warning("Ошибка /я", exc_info=True)
