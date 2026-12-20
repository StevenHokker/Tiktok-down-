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
from fun_commands import chat_stats as cs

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
            "SELECT word, SUM(cnt) c FROM words WHERE chat_id=? AND user_id=? AND hour>=? "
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
            "SELECT word, SUM(cnt) c FROM words WHERE chat_id=? AND user_id=? AND hour>=? "
            "GROUP BY word HAVING c>=4 ORDER BY c DESC LIMIT 150", (chat_id, user_id, start)).fetchall()
        chat_words = {}
        if mine_words:
            hid = tuple(hidden)
            hcond = f" AND user_id NOT IN ({','.join('?' * len(hid))})" if hid else ""
            marks = ",".join("?" * len(mine_words))
            for w, c in conn.execute(
                    f"SELECT word, SUM(cnt) FROM words WHERE chat_id=? AND hour>=?{hcond} "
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

def _heat_color(t):
    """0..1 → от фона плитки к бирюзовому, жёлтому и оранжевому."""
    stops = [(0.0, (30, 74, 84)), (0.35, (120, 220, 190)), (0.7, (255, 184, 77)), (1.0, (255, 122, 89))]
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if t <= b:
            k = (t - a) / (b - a)
            return tuple(int(x + (y - x) * k) for x, y in zip(ca, cb))
    return stops[-1][1]


def _bars(d, x0, y0, w, h, values, color, peak_color, labels, label_every=1, size=22):
    """Столбики с подписями; самый высокий выделяется цветом."""
    n = len(values)
    gap = 6
    bw = (w - gap * (n - 1)) / n
    biggest = max(values) or 1
    peak = values.index(max(values))
    d.rounded_rectangle((x0 - 14, y0 - 14, x0 + w + 14, y0 + h + 62), radius=26, fill=cs.A_TILE)
    for i, v in enumerate(values):
        bh = max(6, int((h - 10) * v / biggest)) if v else 6
        x = x0 + i * (bw + gap)
        fill = peak_color if i == peak and v else (color if v else cs.A_TRACK)
        d.rounded_rectangle((x, y0 + h - bh, x + bw, y0 + h), radius=min(8, bw / 2), fill=fill)
        if labels and i % label_every == 0:
            cs._center(d, x + bw / 2, y0 + h + 14, labels[i], cs._font(size), cs.MUTED)


def _header(im, d, title, subtitle, note, pad=54):
    t, f = cs._fit(d, title, cs.W - 2 * pad, 68, 38, True)
    d.text((pad, 62), t, font=f, fill=cs.TEXT)
    t, f = cs._fit(d, subtitle, cs.W - 2 * pad, 32, 20)
    d.text((pad, 146), t, font=f, fill=cs.MUTED)
    if note:
        d.text((pad, 190), note, font=cs._font(26), fill=cs.MUTED)


def _tiles(d, y, tiles, pad=54):
    gap = 24
    tw = (cs.W - 2 * pad - gap * (len(tiles) - 1)) / len(tiles)
    for i, (label, value) in enumerate(tiles):
        x0 = pad + i * (tw + gap)
        d.rounded_rectangle((x0, y, x0 + tw, y + 130), radius=28, fill=cs.A_TILE)
        vt, vf = cs._fit(d, value, tw - 30, 56, 24, True)
        d.text((x0 + 22, y + 14), vt, font=vf, fill=cs.TEXT)
        lt, lf = cs._fit(d, label, tw - 30, 26, 16)
        d.text((x0 + 22, y + 88), lt, font=lf, fill=cs.MUTED)


def _section(d, y, title, pad=54):
    d.text((pad, y + 14), title, font=cs._font(42, True), fill=cs.TEXT)
    d.line([(pad, y + 74), (cs.W - pad, y + 74)], fill=(255, 255, 255, 50), width=2)


def render_hours(data):
    """Картинка /часы: тепловая карта «день недели × час», столбики по часам и по дням недели."""
    from PIL import ImageDraw
    PAD = 54
    cell_h, label_w = 56, 64
    grid_w = cs.W - 2 * PAD - label_w
    cell_w = grid_w / 24
    heat_h = cell_h * 7 + 54
    H2 = 244 + 170 + 84 + heat_h + 30 + 84 + 270 + 30 + 84 + 7 * 78 + 60
    im = cs._gradient(cs.W, H2, cs.A_BG_TOP, cs.A_BG_BOTTOM).convert("RGBA")
    d = ImageDraw.Draw(im)
    days = max(1, min(30, int((time.time() - data["since"]) // 86400) + 1))
    by_hour, by_day = data["by_hour"], data["by_day"]
    peak_h = by_hour.index(max(by_hour))
    night = round(data["night"] * 100 / data["total"])
    _header(im, d, "Когда чат живёт", cs._period(data["since"]), f"дней в сборе: {days}")
    _tiles(d, 244, [("самый живой час", f"{peak_h:02d}:00"),
                    ("самый живой день", DAY_FULL[by_day.index(max(by_day))]),
                    ("ночью (00–06)", f"{night}%")])

    y = 244 + 170
    _section(d, y, "День недели × час")
    y += 84 + 6
    biggest = max(max(r) for r in data["grid"]) or 1
    for wd in range(7):
        ry = y + wd * cell_h
        d.text((PAD, ry + 12), DAY_NAMES[wd], font=cs._font(28, True), fill=cs.MUTED)
        for hr in range(24):
            n = data["grid"][wd][hr]
            color = _heat_color((n / biggest) ** 0.6) if n else cs.A_TRACK
            x = PAD + label_w + hr * cell_w
            d.rounded_rectangle((x + 2, ry + 2, x + cell_w - 2, ry + cell_h - 2), radius=8, fill=color)
    for hr in range(0, 24, 3):
        cs._center(d, PAD + label_w + hr * cell_w + cell_w / 2, y + 7 * cell_h + 8, f"{hr:02d}",
                   cs._font(24), cs.MUTED)
    y += heat_h + 30

    _section(d, y, "Сообщения по часам")
    y += 84 + 14
    _bars(d, PAD + 14, y, cs.W - 2 * PAD - 28, 190, by_hour, cs.A_ACCENT[3], cs.A_ACCENT[0],
          [f"{h:02d}" for h in range(24)], label_every=3)
    y += 270 + 30 - 14

    _section(d, y, "Сообщения по дням недели")
    y += 84
    top = max(by_day) or 1
    for wd in range(7):
        ry = y + wd * 78
        color = cs.A_ACCENT[wd % len(cs.A_ACCENT)]
        d.text((PAD, ry + 8), DAY_NAMES[wd], font=cs._font(34, True), fill=cs.TEXT)
        x0, right = PAD + 86, cs.W - PAD
        vt = cs._num(by_day[wd])
        cs._right(d, right, ry + 8, vt, cs._font(30, True), cs.MUTED)
        room = right - x0 - d.textlength(vt, font=cs._font(30, True)) - 24
        d.rounded_rectangle((x0, ry + 14, x0 + room, ry + 40), radius=13, fill=cs.A_TRACK)
        d.rounded_rectangle((x0, ry + 14, x0 + max(26, int(room * by_day[wd] / top)), ry + 40), radius=13,
                            fill=color)
    return cs._to_png(im.convert("RGB"))


def render_me(data, photo, uid):
    """Карточка /я: аватарка, итоги, график по дням, график по часам, любимые слова."""
    from PIL import ImageDraw
    PAD, AV = 54, 170
    words = data["words"]
    H2 = (300 + 3 * 154 + 84 + 270 + 30 + 84 + 270 + 30 + (84 + 84 * len(words) if words else 0)
          + (84 + 84 * len(data["own"]) if data.get("own") else 0) + 40)
    im = cs._gradient(cs.W, H2, cs.A_BG_TOP, cs.A_BG_BOTTOM).convert("RGBA")
    d = ImageDraw.Draw(im)

    d.ellipse((PAD - 6, 56 - 6, PAD + AV + 6, 56 + AV + 6), fill=cs.RANK_COLORS[0])
    im.alpha_composite(cs._avatar_image(photo, data["name"], uid, AV), (PAD, 56))
    x0 = PAD + AV + 36
    t, f = cs._fit(d, data["name"], cs.W - x0 - PAD, 62, 32, True)
    d.text((x0, 66), t, font=f, fill=cs.TEXT)
    place = f"{data['rank30']} место из {data['of30']} за месяц" if data["rank30"] else "за месяц не писал(а)"
    t, f = cs._fit(d, place, cs.W - x0 - PAD, 34, 20)
    d.text((x0, 142), t, font=f, fill=cs.MUTED)
    sub = f"{data['share']}% сообщений чата" if data["d30"] else ""
    if data["kind"]:
        sub = (sub + " · " if sub else "") + data["kind"]
    t, f = cs._fit(d, sub, cs.W - x0 - PAD, 30, 18)
    d.text((x0, 192), t, font=f, fill=cs.A_ACCENT[1])

    cs_num = cs._num
    _tiles(d, 270, [("за сутки", cs_num(data["d1"])), ("за неделю", cs_num(data["d7"])),
                    ("за месяц", cs_num(data["d30"]))])
    alltime = f"{cs_num(data['total'])}"
    rank_all = f"{data['rank_all']} из {data['of_all']}" if data["rank_all"] else "нет"
    _tiles(d, 270 + 154, [("всего", alltime), ("место за всё время", rank_all),
                          ("дней подряд", cs_num(data["streak"]))])
    wk = f"{data['week_rank']} из {data['week_of']}" if data["week_rank"] else "не писал(а)"
    wk_label = "место за неделю" + (f", было {data['week_prev']}" if data["week_prev"] else "")
    _tiles(d, 270 + 2 * 154, [("к прошлой неделе", data["trend"]), ("слов на сообщение", data["wpm"]),
                              (wk_label, wk)])

    y = 300 + 3 * 154 - 30
    _section(d, y, "Сообщения по дням")
    y += 84 + 14
    today = datetime.date.today()
    labels = [(today - datetime.timedelta(days=DAILY_DAYS - 1 - i)).strftime("%d") for i in range(DAILY_DAYS)]
    _bars(d, PAD + 14, y, cs.W - 2 * PAD - 28, 190, data["daily"], cs.A_ACCENT[2], cs.A_ACCENT[0],
          labels, label_every=3, size=20)
    y += 270 + 30 - 14

    peak_h = data["hours"].index(max(data["hours"])) if data["d30"] else 0
    _section(d, y, f"Когда пишет · пик в {peak_h:02d}:00")
    y += 84 + 14
    _bars(d, PAD + 14, y, cs.W - 2 * PAD - 28, 190, data["hours"], cs.A_ACCENT[3], cs.A_ACCENT[0],
          [f"{h:02d}" for h in range(24)], label_every=3)
    y += 270 + 30 - 14

    if words:
        _section(d, y, "Любимые слова")
        y += 84
        top = words[0][1] or 1
        for i, (w, n) in enumerate(words):
            ry = y + i * 84
            color = cs.A_ACCENT[i % len(cs.A_ACCENT)]
            vt = cs_num(n)
            cs._right(d, cs.W - PAD, ry + 6, vt, cs._font(30, True), cs.MUTED)
            room = cs.W - 2 * PAD - d.textlength(vt, font=cs._font(30, True)) - 24
            t, f = cs._fit(d, w, room, 36, 22, True)
            d.text((PAD, ry + 2), t, font=f, fill=cs.TEXT)
            d.rounded_rectangle((PAD, ry + 50, cs.W - PAD, ry + 70), radius=10, fill=cs.A_TRACK)
            d.rounded_rectangle((PAD, ry + 50, PAD + max(26, int((cs.W - 2 * PAD) * n / top)), ry + 70),
                                radius=10, fill=color)
        y += 84 * len(words)
    if data.get("own"):
        _section(d, y, "Фирменные слова")
        y += 84
        for i, (w, n, pct) in enumerate(data["own"]):
            ry = y + i * 84
            color = cs.A_ACCENT[(i + 2) % len(cs.A_ACCENT)]
            vt = f"{cs_num(n)} · {pct}% от чата"
            cs._right(d, cs.W - PAD, ry + 6, vt, cs._font(30, True), cs.MUTED)
            room = cs.W - 2 * PAD - d.textlength(vt, font=cs._font(30, True)) - 24
            t, f = cs._fit(d, w, room, 36, 22, True)
            d.text((PAD, ry + 2), t, font=f, fill=cs.TEXT)
            d.rounded_rectangle((PAD, ry + 50, cs.W - PAD, ry + 70), radius=10, fill=cs.A_TRACK)
            d.rounded_rectangle((PAD, ry + 50, PAD + max(26, int((cs.W - 2 * PAD) * pct / 100)), ry + 70),
                                radius=10, fill=color)
    return cs._to_png(im.convert("RGB"))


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
                await event.client.send_human_message(event.chat_id, "Пока нет данных.", reply_to=event.id)
                return
            await cs._send_png(event, await loop.run_in_executor(None, render_hours, data))
        except ImportError:
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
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
                await event.client.send_human_message(
                    event.chat_id, "Про этого участника пока нет данных.", reply_to=event.id)
                return
            photos = await cs._with_avatars(event.client, [uid])
            png = await loop.run_in_executor(None, render_me, data, photos.get(uid), uid)
            await cs._send_png(event, png)
        except ImportError:
            await event.client.send_human_message(
                event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /я", exc_info=True)
