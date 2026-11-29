import html
from telethon import events
from telethon.tl.types import User
from randomizer import choice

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
    "💩 говно",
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
    "🫔 тамале",
    "🫓 лепёшку",
    "🥨 крендель",
    "🧆 фалафель",
    "🍮 пудинг",
    "🍭 леденец",
    "🍬 конфеты",
    "🍯 мёд",
    "🥧 пирог",
    "🧁 маффин",
    "🍡 данго",
    "🍧 фруктовый лёд",
    "🥤 газировку",
    "🧋 бабл-ти",
    "🫖 чай",
    "🍵 матчу",
    "🥛 молочный коктейль",
    "🍿 попкорн",
    "🥜 арахис",
    "🌰 каштаны",
    "🫒 оливки",
    "🥒 солёный огурец",
    "🌽 кукурузу",
    "🥕 морковку",
    "🥔 запечённую картошку",
    "🍄 грибочки",
    "🧅 луковицу",
    "🧄 чеснок"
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
                await event.reply("❌ Не удалось найти участника.")
                return

        if not isinstance(target, User):
            await event.reply(
                "🎁 Как угостить участника?\n\n"
                "Ответь на его сообщение командой /угостить\n"
                "Или напиши /угостить @username"
            )
            return

        treat = choice(
            "treat.food",
            TREATS,
            event.chat_id
        )

        name = html.escape(
            getattr(target, "first_name", None) or "Участник"
        )

        mention = (
            f'<a href="tg://user?id={target.id}">'
            f'{name}</a>'
        )

        await event.reply(
            f"🎁 {mention} угощают!\n\n"
            f"Тебе достаётся {treat}!\n\n"
            f"Приятного аппетита 😋",
            parse_mode="html"
        )

    print("🎁 Модуль угощений загружен")
