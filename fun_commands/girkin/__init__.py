"""Сатирический персонаж «Гиркин-2015» для @Yriy_Pribitko в чате «Дурак онлайн»."""
import asyncio
import io
import json
import random
import time
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger

log = get_logger("girkin")

CHAT = -1002081650924
HOST = "yriy_pribitko"
DIR = Path(__file__).parent
STATE = DIR / "state.json"
HOUR = 3600
REPORT_PAUSE = 25 * 60

# действие: (пауза в секундах, паёк, боевой дух, авторитет, реплики рассказчика)
ACTIONS = {
    "паёк": (2 * HOUR, 30, 5, 2, (
        "Тушёнка принята. Снабжение впервые не подвело, расследуется, кто допустил.",
        "Гречка доставлена. В сводке это названо крупным успехом тыла.")),
    "интервью": (HOUR, 0, 15, 3, (
        "Три часа интервью. Вывод прежний: всё пропало, но есть нюансы, ещё на два часа.",
        "Микрофон включён. Досталось всем начальникам по алфавиту.")),
    "реконструкция": (HOUR, -10, 25, 4, (
        "Мундир выглажен, пуговицы блестят. 1915 год снова понятнее, чем 2015-й.",
        "Манёвры на карте прошли блестяще. Карта не сопротивлялась.")),
}
RANKS = ((0, "Случайный подписчик"), (30, "Репостер сводок"),
         (100, "Диванный начштаба"), (250, "Летописец всепропальщины"))
RULES = (
    "📜 Устав штаба образца 2015 года (пародия)\n\n"
    "1. Командует только @Yriy_Pribitko. Остальным доступен «/гиркин рапорт».\n"
    "2. «/гиркин» — доложить обстановку.\n"
    "3. «/гиркин паёк» — раз в 2 часа. Тушёнка обсуждению не подлежит.\n"
    "4. «/гиркин интервью» — раз в час. Короче двух часов не бывает.\n"
    "5. «/гиркин реконструкция» — манёвры раз в час. Только на карте и в мундире.\n"
    "6. Без пайка и боевого духа реконструкция отменяется.\n"
    "7. Любой прогноз начинается словами «всё плохо».\n"
    "8. Виноваты генералы, чиновники и Wi-Fi. Штаб не виноват никогда."
)
REPORTS = (
    "Рапорт принят и подшит под ножку стола. Стол больше не шатается.",
    "Рапорт рассмотрен. Виновным назначен автор рапорта.",
    "Штаб поставил резолюцию: «Всё плохо». Ваш рапорт ни при чём.",
    "Рапорт потерян при передаче из кухни на диван.",
    "Рапорт засекречен. Даже от того, кто его писал.",
)
_refused = 0.0
_reported = 0.0


def load(now):
    try:
        s = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {"food": 70, "mood": 70, "bond": 0, "last": {}, "tick": now}
    hours = max(0, now - s["tick"]) / HOUR
    s["food"] = max(0, s["food"] - 4 * hours)
    s["mood"] = max(0, s["mood"] - 3 * hours)
    s["tick"] = now
    return s


def act(word, now):
    """Доклад командиру; состояние сохраняется в state.json."""
    if word == "правила":
        return RULES
    s = load(now)
    if word in ACTIONS:
        pause, food, mood, bond, lines = ACTIONS[word]
        left = s["last"].get(word, 0) + pause - now
        if left > 0:
            text = f"Штаб занят составлением прогноза. Через {int(left // 60) + 1} мин."
        elif word == "реконструкция" and (s["food"] < 25 or s["mood"] < 15):
            text = "Реконструкция отменена: нет пайка или боевого духа. Виновные ищутся."
        else:
            s["last"][word] = now
            s["food"] = min(100, max(0, s["food"] + food))
            s["mood"] = min(100, s["mood"] + mood)
            s["bond"] += bond
            text = random.choice(lines)
    else:
        if s["food"] < 25:
            text = "Пайка нет. Составлена гневная сводка о снабжении."
        elif s["mood"] < 25:
            text = "Интервью никто не берёт. Это, несомненно, заговор."
        else:
            text = "Обстановка на диване стабильно тревожная."
    s.setdefault("born", now)
    STATE.write_text(json.dumps(s), encoding="utf-8")
    rank = [name for need, name in RANKS if s["bond"] >= need][-1]
    return (f"🎖 Гиркин-2015 (пародия): {text}\n\n🥫 Паёк: {int(s['food'])}/100\n"
            f"📢 Боевой дух: {int(s['mood'])}/100\n🗺 {rank} ({s['bond']})")


def report(now):
    """Рапорт участника: +1 к авторитету, раз в 25 минут на чат."""
    s = load(now)
    left = s["last"].get("рапорт", 0) + REPORT_PAUSE - now
    if left > 0:
        return f"🎖 Штаб (пародия): приём рапортов закрыт ещё на {int(left // 60) + 1} мин."
    s["last"]["рапорт"] = now
    s["bond"] += 1
    STATE.write_text(json.dumps(s), encoding="utf-8")
    return f"🎖 Штаб (пародия): {random.choice(REPORTS)}\n\n🗺 Авторитет +1 ({s['bond']})"


def card(now, action=None):
    """Карточка штаба: паёк, боевой дух и авторитет."""
    from .panel import draw
    s = load(now)
    rank = [name for need, name in RANKS if s["bond"] >= need][-1]
    next_need = next((need for need, _ in RANKS if need > s["bond"]), max(1, s["bond"]))
    bio = io.BytesIO(draw(s["food"], s["mood"], s["bond"], rank, next_need, action))
    bio.name = "girkin.png"
    return bio


def register_girkin(client):
    @client.on(events.NewMessage(chats=CHAT, pattern=r"(?i)^/гиркин(?:@\w+)?(?:\s+(паёк|паек|интервью|реконструкция|правила|рапорт))?\s*$"))
    async def girkin(event):
        global _refused, _reported
        sender = await event.get_sender()
        now = time.time()
        word = (event.pattern_match.group(1) or "").lower().replace("паек", "паёк")
        if word == "рапорт":
            # Для всех участников; отвечаем не чаще раза в минуту, чтобы не засорять чат.
            if now - _reported >= 60:
                _reported = now
                await event.reply(report(now))
            return
        if (getattr(sender, "username", None) or "").lower() != HOST:
            if now - _refused > 600:
                _refused = now
                await event.reply("🎖 Штаб: посторонним сводки не выдаются. Только @Yriy_Pribitko.")
            return
        before = load(now)["last"].get(word) if word in ACTIONS else None
        text = act(word, now)
        done = word in ACTIONS and load(now)["last"].get(word) != before
        if not word or done:
            action = {"паёк": "feed", "интервью": "pet", "реконструкция": "play"}.get(word)
            try:
                picture = await asyncio.get_running_loop().run_in_executor(None, card, now, action)
                await client.send_file(event.chat_id, picture, caption=text, reply_to=event.id)
                return
            except Exception:
                log.warning("Карточка Гиркина не отправлена", exc_info=True)
        await event.reply(text)
