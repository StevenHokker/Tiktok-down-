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


def with_collapsed_quote(head, body, tail=""):
    """Шапка видна сразу, подробности — в сворачиваемой цитате, подвал после неё."""
    head_text, head_entities = tg_html.parse(head)
    body_text, body_entities = tg_html.parse(body)
    start = utf16_len(head_text + "\n")

    for entity in body_entities:
        entity.offset += start

    quote = MessageEntityBlockquote(
        offset=start, length=utf16_len(body_text), collapsed=True
    )

    text = head_text + "\n" + body_text
    entities = head_entities + [quote] + body_entities

    if tail:
        tail_text, tail_entities = tg_html.parse(tail)
        tail_start = utf16_len(text + "\n\n")
        for entity in tail_entities:
            entity.offset += tail_start
        text += "\n\n" + tail_text
        entities += tail_entities

    entities.sort(key=lambda e: e.offset)
    return text, entities


def bullets(value):
    if isinstance(value, (list, tuple)):
        items = [str(v).strip() for v in value]
    else:
        items = [x.strip() for x in str(value or "—").splitlines()]
    items = [x for x in items if x] or ["—"]
    return "\n".join(f"▪️ {html.escape(x)}" for x in items)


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

            line = "━━━━━━━━━━━━━━━━━━━━"

            head = "\n".join([
                "⚖️ <b>МЕЖДУНАРОДНЫЙ ТРИБУНАЛ</b>",
                line,
                "",
                f"📁 <b>ДОСЬЕ № {random.randint(1, 9999):04d}/ICT</b>",
                "",
                "<b>ОБВИНЯЕМЫЙ</b>",
                f"👤 {mention}",
                "",
                "🔴 <b>ПРЕДМЕТ ОБВИНЕНИЯ</b>",
                esc('title'),
                "",
                f"📅 <b>Период:</b> {esc('date')}",
                f"📍 <b>Территория:</b> {esc('place')}",
                "",
                line,
            ])
            body = "\n\n".join([
                f"<b>I. ИСТОРИЧЕСКИЕ ОБСТОЯТЕЛЬСТВА</b>\n{esc('details')}",
                (
                    "<b>II. МАСШТАБ ПРЕСТУПЛЕНИЙ</b>\n"
                    f"📊 <b>Число жертв:</b> {esc('scale')}\n"
                    f"🩸 <b>Пострадавшие:</b> {esc('victims')}"
                ),
                f"<b>III. ЮРИДИЧЕСКАЯ КВАЛИФИКАЦИЯ</b>\n{bullets(case.get('qualification'))}",
                f"<b>IV. РЕШЕНИЕ СУДА</b>\n🏛 {esc('verdict')}",
            ])
            tail = (
                f"{line}\n"
                "📜 <b>ДОСЬЕ СОСТАВЛЕНО НА ОСНОВЕ ИСТОРИЧЕСКИХ СОБЫТИЙ.</b>"
            )

            text, entities = with_collapsed_quote(head, body, tail)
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
