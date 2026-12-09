"""Команды /тема и /темасписок. Только для создателя (владельца) бота."""
from telethon import events

from internals.theme import THEMES, get_theme, set_theme


def theme_list():
    current = get_theme()
    rows = ["%d — %s%s" % (n, name, " ✅" if n == current else "") for n, name in THEMES.items()]
    return "\n".join(["🎨 Темы древа:", *rows, "", "Сменить: " + " · ".join("/тема %d" % n for n in THEMES)])


def run_command(text):
    parts = text.split()
    if parts[0].split("@")[0].lower() == "/темасписок" or len(parts) == 1:
        return theme_list()
    choice = parts[1]
    if len(parts) != 2 or choice not in [str(n) for n in THEMES]:
        return "❌ Нет такой темы.\n\n" + theme_list()
    set_theme(int(choice))
    return ("✅ Тема: %s.\nНовые древа будут в этом оформлении, опубликованные страницы "
            "обновятся сами за несколько минут." % THEMES[int(choice)])


def register_themes(client, original_add_event_handler, is_owner_event):
    async def theme_entry(event):
        # чужим отвечает owner_guard в main.py
        if is_owner_event(event):
            await event.reply(run_command(event.raw_text))

    original_add_event_handler(
        theme_entry,
        events.NewMessage(
            incoming=True, outgoing=True,
            pattern=r"(?i)^/(?:темасписок(?:@\w+)?\s*|тема(?:@\w+)?(?:\s+.*)?)$",
        ),
    )
