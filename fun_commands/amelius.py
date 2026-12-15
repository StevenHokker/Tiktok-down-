import re
from datetime import datetime, timedelta, timezone

from telethon import events

DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]


def _nth_sunday(year, month, n):
    day = datetime(year, month, 1)
    day += timedelta(days=(6 - day.weekday()) % 7 + 7 * (n - 1))
    return day


def california_now(now_utc=None):
    """Время в Калифорнии без базы часовых поясов: летнее с 2-го воскресенья марта по 1-е воскресенье ноября."""
    now_utc = now_utc or datetime.now(timezone.utc)
    naive = now_utc.replace(tzinfo=None)
    start = _nth_sunday(naive.year, 3, 2).replace(hour=10)   # 02:00 PST = 10:00 UTC
    end = _nth_sunday(naive.year, 11, 1).replace(hour=9)     # 02:00 PDT = 09:00 UTC
    summer = start <= naive < end
    offset = -7 if summer else -8
    return naive + timedelta(hours=offset), ("PDT" if summer else "PST"), offset


def california_text(now_utc=None):
    local, zone, offset = california_now(now_utc)
    return (f"🌴 В Калифорнии сейчас {local:%H:%M}\n"
            f"{DAYS[local.weekday()]}, {local.day} {MONTHS[local.month - 1]} · {zone} (UTC−{-offset})")


def register_amelius(client):
    @client.on(events.NewMessage(pattern=r"(?i)^/амелиус(?:@\w+)?\s*$"))
    async def amelius(event):
        await event.client.send_human_message(event.chat_id, california_text(), reply_to=event.id)
