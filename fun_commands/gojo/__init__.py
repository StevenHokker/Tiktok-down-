"""Личный питомец Годжо для @ktaya18 в чате «Дурак онлайн»."""
import asyncio
import io
import json
import random
import time
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger

log = get_logger("gojo")

CHAT = -1002081650924
HOST = "ktaya18"
DIR = Path(__file__).parent
STATE = DIR / "state.json"
HOUR = 3600

# действие: (пауза в секундах, сытость, настроение, привязанность, фразы)
ACTIONS = {
    "покормить": (2 * HOUR, 30, 5, 2, ("Моти? Вот это я понимаю, уважение.", "Сладкое принято. Сильнейший доволен.")),
    "погладить": (HOUR, 0, 15, 3, ("Только тебе и можно. Бесконечность отключил.", "Причёску не помни... ладно, мни.")),
    "поиграть": (HOUR, -10, 25, 4, ("Играем! Поддаваться не буду.", "В дурака? Я и с повязкой всё вижу.")),
}
RANKS = ((0, "Новый знакомый"), (30, "Приятель"), (100, "Любимый ученик"), (250, "Самый близкий человек"))
RULES = (
    "📜 Правила Годжо\n\n"
    "1. Слушаюсь только @ktaya18.\n"
    "2. «/годжо» — как у меня дела.\n"
    "3. «/годжо покормить» — раз в 2 часа, только сладкое.\n"
    "4. «/годжо погладить» и «/годжо поиграть» — раз в час.\n"
    "5. Голодный или скучающий, я дуюсь и не играю.\n"
    "6. Я сильнейший, поэтому не умираю. Но обижаться умею."
)
_refused = 0.0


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
    """Ответ питомца хозяйке/хозяину; состояние сохраняется в state.json."""
    if word == "правила":
        return RULES
    s = load(now)
    if word in ACTIONS:
        pause, food, mood, bond, lines = ACTIONS[word]
        left = s["last"].get(word, 0) + pause - now
        if left > 0:
            text = f"Не части. Приходи через {int(left // 60) + 1} мин."
        elif word == "поиграть" and (s["food"] < 25 or s["mood"] < 15):
            text = "Не буду. Сначала сладкое и внимание."
        else:
            s["last"][word] = now
            s["food"] = min(100, max(0, s["food"] + food))
            s["mood"] = min(100, s["mood"] + mood)
            s["bond"] += bond
            text = random.choice(lines)
    else:
        if s["food"] < 25:
            text = "Где мои сладости?.."
        elif s["mood"] < 25:
            text = "Про меня забыли. Дуюсь."
        else:
            text = "Йо! Сильнейший на месте."
    s.setdefault("born", now)
    STATE.write_text(json.dumps(s), encoding="utf-8")
    rank = [name for need, name in RANKS if s["bond"] >= need][-1]
    return (f"🕶 Годжо: {text}\n\n🍡 Сытость: {int(s['food'])}/100\n"
            f"✨ Настроение: {int(s['mood'])}/100\n🤝 {rank} ({s['bond']})")


def card(now, action=None):
    """Комната Годжо с его сытостью, настроением и привязанностью."""
    from fun_commands.tamagotchi import engine
    from .panel import draw
    s = load(now)
    born = json.loads(STATE.read_text(encoding="utf-8")).get("born", now)
    hp = max(15, int((s["food"] + s["mood"]) / 2))
    view = {"id": 1, "chat_id": CHAT, "name": "Годжо", "look": "gojo", "hp": hp, "xp": s["bond"],
            "level": engine.level_for_xp(s["bond"]), "stage": "adult", "state": engine.state_for_hp(hp),
            "born_at": born, "age": max(0, now - born), "died_at": None}
    rank = [name for need, name in RANKS if s["bond"] >= need][-1]
    next_need = next((need for need, _ in RANKS if need > s["bond"]), max(1, s["bond"]))
    bio = io.BytesIO(draw(view, s["food"], s["mood"], s["bond"], rank, next_need, action))
    bio.name = "gojo.png"
    return bio


def register_gojo(client):
    @client.on(events.NewMessage(chats=CHAT, pattern=r"(?i)^/годжо(?:@\w+)?(?:\s+(покормить|погладить|поиграть|правила))?\s*$"))
    async def gojo(event):
        global _refused
        sender = await event.get_sender()
        now = time.time()
        if (getattr(sender, "username", None) or "").lower() != HOST:
            if now - _refused > 600:
                _refused = now
                await event.reply("🕶 Годжо: Не-а. Я признаю только @ktaya18.")
            return
        word = (event.pattern_match.group(1) or "").lower()
        before = load(now)["last"].get(word) if word in ACTIONS else None
        text = act(word, now)
        done = word in ACTIONS and load(now)["last"].get(word) != before
        if not word or done:
            action = {"покормить": "feed", "погладить": "pet", "поиграть": "play"}.get(word)
            try:
                picture = await asyncio.get_running_loop().run_in_executor(None, card, now, action)
                await client.send_file(event.chat_id, picture, caption=text, reply_to=event.id)
                return
            except Exception:
                log.warning("Карточка Годжо не отправлена", exc_info=True)
        await event.reply(text)
