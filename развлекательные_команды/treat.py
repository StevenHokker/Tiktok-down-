import html
from telethon import events
from telethon.tl.types import User
from внутренняя_кухня.randomizer import choice
from администрирование.bot_logging import get_logger

log = get_logger("treat")


TREATS = [
    "🍕 пиццу",
    "🍔 бургер",
    "🌮 тако",
    "🍟 картошку фри",
    "🍰 кусочек торта",
    "🍩 пончик",
    "🍫 шоколадку",
    "🍣 суши",
    "🥟 пельмени",
    "🍉 арбуз",
    "🍦 мороженое",
    "☕ кофе",
    "🧁 кекс",
    "🍪 печенье",
    "🥪 бутерброд",
    "🥞 панкейки",
    "🧇 вафли",
    "🍓 клубнику",
    "🍒 черешню",
    "🍇 виноград",
    "🍍 ананас",
    "🥝 киви",
    "🥑 авокадо",
    "🥐 круассан",
    "🥯 бублик",
    "🍞 хлеб",
    "🧀 сыр",
    "🥓 бекон",
    "🌭 хот-дог",
    "🍗 куриную ножку",
    "🍖 шашлык",
    "🥩 стейк",
    "🍤 креветки",
    "🦀 краба",
    "🐟 рыбу",
    "🍜 рамен",
    "🍝 пасту",
    "🍛 карри",
    "🍚 рис",
    "🍙 онигири",
    "🍱 бенто",
    "🥗 салат",
    "🥙 шаурму",
    "🌯 буррито",
    "🥨 крендель",
    "🧆 фалафель",
    "🍮 пудинг",
    "🍭 леденец",
    "🍬 конфеты",
    "🍯 мёд",
    "🥧 пирог",
    "🍡 данго",
    "🍧 фруктовый лёд",
    "🥤 газировку",
    "🧋 бабл-ти",
    "🫖 чай",
    "🍵 матча",
    "🥛 молочный коктейль",
    "🍿 попкорн",
    "🥜 арахис",
    "🌽 кукурузу",
    "🥕 морковку",
    "🥔 запечённую картошку",
    "🍄 грибочки",
    "💩 кусок говна"
]


def register_treat(client):

    @client.on(events.NewMessage(
        pattern=r"^/угостить(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def treat_handler(event):

        if not event.is_group:
            return

        target = None

        # Сначала проверяем ответ на сообщение
        reply = await event.get_reply_message()

        if reply:
            target = await reply.get_sender()

        # Если указан username
        elif event.pattern_match.group(1):
            username = event.pattern_match.group(1)

            try:
                target = await client.get_entity(username)
            except Exception:
                await event.client.send_human_message(event.chat_id, "❌ Не удалось найти участника.", reply_to=event.id)
                return

        if not isinstance(target, User):
            await event.client.send_human_message(event.chat_id,
                "🎁 Как угостить участника?\n\n"
                "Ответь на его сообщение командой /угостить\n"
                "Или напиши /угостить @username"
            , reply_to=event.id)
            return

        treat = choice(
            "treat.food",
            TREATS,
            event.chat_id
        )

        try:
            target = await client.get_entity(target.id)
        except Exception:
            pass

        name = (
            getattr(target, "first_name", None)
            or getattr(target, "username", None)
            or "Участник"
        )

        name = html.escape(str(name))

        mention = (
            f'<a href="tg://user?id={target.id}">'
            f'{name}</a>'
        )

        async def send_treat(message):
            if reply:
                await client.send_human_message(
                    event.chat_id,
                    message,
                    reply_to=reply.id,
                    parse_mode="html"
                )
            else:
                await event.client.send_human_message(event.chat_id, message, parse_mode="html", reply_to=event.id)

        if treat == "💩 кусок говна":
            await send_treat(
                f"🎁 {mention}, тебя угостили!\n\n"
                "Лови кусок говна 💩\n\n"
                "Ну ты и лох ебаный, конечно 😂"
            )
        else:
            await send_treat(
                f"🎁 {mention}, тебя угощают!\n\n"
                f"Лови {treat}!\n\n"
                "Приятного аппетита! 😋"
            )

    log.info("Модуль угощений загружен")
