"""Команды /фразы и /human. Только для создателя: права проверяет диспетчер в main.py."""
from telethon import events

from internals import bot_settings, human_behavior as hb

MODES = {"быстрый": 0.6, "обычный": 1.0, "осторожный": 1.6, "выкл": 0}
ON_OFF = {"вкл": True, "выкл": False}


def phrases_command(chat_id, arg):
    arg = (arg or "").lower()
    if arg in ON_OFF:
        bot_settings.set_phrases(chat_id, ON_OFF[arg])
    state = "включены" if bot_settings.phrases_on(chat_id) else "выключены"
    return f"🎲 Случайные фразы в этом чате {state}.\n/фразы вкл · /фразы выкл"


def human_status():
    speed = hb.speed_factor()
    name = next((n for n, v in MODES.items() if v == speed), f"множитель {speed:g}")
    return (
        f"🧍 Паузы «как у человека»: {name}\n"
        f"👀 Отметка «прочитано»: {'вкл' if hb.read_before_reply() else 'выкл'}\n\n"
        "/human быстрый · обычный · осторожный · выкл\n"
        "/human читать вкл · выкл\n"
        "/human сброс: как в config.py"
    )


def human_command(arg):
    words = (arg or "").lower().split()
    if not words:
        return human_status()
    if len(words) == 1 and words[0] in MODES:
        bot_settings.save("human_speed", MODES[words[0]])
    elif len(words) == 2 and words[0] == "читать" and words[1] in ON_OFF:
        bot_settings.save("human_read", ON_OFF[words[1]])
    elif words == ["сброс"]:
        bot_settings.save("human_speed", None)
        bot_settings.save("human_read", None)
    else:
        return "❌ Не понял.\n\n" + human_status()
    return "✅ Готово.\n\n" + human_status()


def register_bot_controls(client):
    @client.on(events.NewMessage(pattern=r"(?i)^/фразы(?:@\w+)?(?:\s+(\S+))?\s*$"))
    async def phrases_toggle(event):
        await event.reply(phrases_command(event.chat_id, event.pattern_match.group(1)))

    @client.on(events.NewMessage(pattern=r"(?i)^/human(?:@\w+)?(?:\s+(.+?))?\s*$"))
    async def human_settings(event):
        await event.reply(human_command(event.pattern_match.group(1)))
