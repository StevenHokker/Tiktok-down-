import json
import html
import random
from pathlib import Path

from telethon import events
from telethon.extensions import html as tg_html
from telethon.tl.types import MessageEntityBlockquote
from telethon.utils import get_display_name
from internals.randomizer import choice_grouped
from administration.bot_logging import get_logger

log = get_logger("warcrime")



CASES_FILE = Path(__file__).with_name("warcrime_cases.json")


def load_warcrime_cases():
    data = json.loads(CASES_FILE.read_text(encoding="utf-8"))

    if not isinstance(data, list) or not data:
        raise ValueError("База исторических дел пуста или повреждена.")

    required = {
        "id", "title", "date", "place", "victims",
        "details", "scale", "qualification", "verdict",
        "country", "conflict"
    }

    for case in data:
        if not isinstance(case, dict) or not required.issubset(case):
            raise ValueError("Некорректная запись в базе исторических дел.")

    return data


def utf16_len(text):
    # Telegram считает позиции форматирования в единицах UTF-16.
    return len(text.encode("utf-16-le")) // 2


def with_collapsed_quote(head, body):
    """Шапка видна сразу, подробности — в сворачиваемой цитате."""
    head_text, head_entities = tg_html.parse(head)
    body_text, body_entities = tg_html.parse(body)
    start = utf16_len(head_text + "\n\n")

    for entity in body_entities:
        entity.offset += start

    quote = MessageEntityBlockquote(
        offset=start, length=utf16_len(body_text), collapsed=True
    )
    return (
        head_text + "\n\n" + body_text,
        head_entities + [quote] + body_entities,
    )


def register_warcrime(client):

    @client.on(events.NewMessage(
        pattern=r"^/warcrime(?:@\w+)?$"
    ))
    async def warcrime_handler(event):
        if not event.is_group:
            return

        try:
            reply = await event.get_reply_message()

            if reply is None:
                await event.client.send_human_message(event.chat_id,
                    "⚖️ Ответь командой /warcrime на сообщение участника."
                )
                return

            target = await reply.get_sender()

            if (
                target is None
                or getattr(target, "bot", False)
                or getattr(target, "deleted", False)
            ):
                await event.client.send_human_message(event.chat_id, "❌ Не удалось определить участника.")
                return

            cases = load_warcrime_cases()
            case = choice_grouped(
                "warcrime.cases",
                cases,
                "country",
                "conflict",
                event.chat_id
            )

            name = html.escape(
                get_display_name(target) or "Неизвестный участник"
            )

            username = getattr(target, "username", None)
            mention = (
                f'<a href="tg://user?id={target.id}">{name}</a>'
            )

            if username:
                mention += f" (@{html.escape(username)})"



            esc = lambda key: html.escape(str(case.get(key) or "—"))

            head = "\n".join([
                "⚖️ <b>МЕЖДУНАРОДНЫЙ ТРИБУНАЛ</b>",
                "━━━━━━━━━━━━━━━━━━",
                f"<b>ДЕЛО № {random.randint(1, 9999):04d}/ICT</b>",
                "",
                f"<b>ОБВИНЯЕМЫЙ:</b> {mention}",
                f"📜 <b>{esc('title')}</b>",
                f"📅 {esc('date')}",
                f"📍 {esc('place')}",
                "",
                f"⚔️ <b>Конфликт:</b> {esc('war')}",
                f"🎖 <b>Исполнители в реальном деле:</b> {esc('perpetrator')}",
                f"📊 <b>Число жертв:</b> {esc('scale')}",
                f"🩸 <b>Пострадавшие:</b> {esc('victims')}",
            ])
            body = "\n\n".join([
                f"⚖️ <b>СУТЬ ОБВИНЕНИЯ</b>\n{esc('details')}",
                f"⚖️ <b>КВАЛИФИКАЦИЯ</b>\n{esc('qualification')}",
                f"🏛 <b>РЕШЕНИЕ ПО РЕАЛЬНОМУ ДЕЛУ</b>\n{esc('verdict')}",
            ])

            text, entities = with_collapsed_quote(head, body)
            await event.client.send_human_message(
                event.chat_id,
                text,
                formatting_entities=entities,
                link_preview=False,
                reply_to=reply.id,
            )

        except Exception as error:
            log.exception("Ошибка /warcrime")
            await event.client.send_human_message(event.chat_id,
                "❌ Не удалось сформировать карточку исторического дела."
            )
