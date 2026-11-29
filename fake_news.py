from telethon import events
from randomizer import choice as randomizer_choice


TOPICS = [
    "Наука", "Климат", "Технологии", "Медицина", "Финансы",
    "Законы", "Корпорации", "Знаменитости", "Политика",
    "Культура", "Иммиграция", "История"
]

PARTIES = [
    "Дети", "Студенты", "Мужчины", "Женщины", "Пожилые",
    "Иностранцы", "Офисные работники", "Рабочие",
    "Технологические компании", "Крупный бизнес",
    "Журналисты", "Знаменитости", "Учёные", "Политики",
    "Элита", "Мировой лидер", "Фашисты", "Коммунисты",
    "Расисты", "Лоббисты", "Искусственный интеллект",
    "Животные", "Котята", "Пришельцы", "Иллюминаты"
]

MOTIVES = [
    "Политическая выгода", "Слава", "Месть",
    "Финансовая выгода", "Подрыв демократии",
    "Хаос", "Издевательство (троллинг)", "Скука"
]


async def generate_fake_news(event):
    chat_id = event.chat_id or 0

    topic = randomizer_choice("fake_news_topic", TOPICS, chat_id)
    party = randomizer_choice("fake_news_party", PARTIES, chat_id)
    motive = randomizer_choice("fake_news_motive", MOTIVES, chat_id)
    suspects = randomizer_choice("fake_news_suspects", PARTIES, chat_id)

    message = (
        "🚨 BREAKING NEWS\n"
        f"**{topic}: новые обстоятельства**\n\n"
        f"• **Затронутая сторона:** {party}\n"
        f"• **Возможный мотив:** {motive}\n"
        f"• **Упоминаемые участники:** {suspects}\n\n"
        "_Сведения требуют независимого подтверждения._"
    )

    await event.reply(message, parse_mode="md")


def register_fake_news(client):
    client.add_event_handler(
        generate_fake_news,
        events.NewMessage(
            pattern=r"(?i)^/(?:fakenews|фейкньюс)(?:@\w+)?$"
        )
    )
