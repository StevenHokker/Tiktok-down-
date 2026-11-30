import json
import html
from pathlib import Path

from telethon import events
from telethon.utils import get_display_name
from randomizer import choice_grouped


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


def register_warcrime(client):

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^/warcrime(?:@\w+)?$"
    ))
    async def warcrime_handler(event):
        if not event.is_group:
            return

        try:
            reply = await event.get_reply_message()

            if reply is None:
                await event.respond(
                    "⚖️ Ответь командой /warcrime на сообщение участника."
                )
                return

            target = await reply.get_sender()

            if (
                target is None
                or getattr(target, "bot", False)
                or getattr(target, "deleted", False)
            ):
                await event.respond("❌ Не удалось определить участника.")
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

            result = (
                "⚖️ <b>ИСТОРИЧЕСКОЕ ДЕЛО</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"👤 Адресат карточки: {mention}\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"📜 <b>{html.escape(case['title'])}</b>\n"
                f"📅 Дата: {html.escape(case['date'])}\n"
                f"📍 Место: {html.escape(case['place'])}\n\n"
                f"🩸 <b>Пострадавшие:</b>\n"
                f"{html.escape(case['victims'])}\n\n"
                f"🔻 <b>Обстоятельства:</b>\n"
                f"{html.escape(case['details'])}\n\n"
                f"⚖️ <b>Юридическая квалификация:</b>\n"
                f"{html.escape(case['qualification'])}\n\n"
                f"📊 <b>Масштаб трагедии:</b>\n"
                f"{html.escape(case['scale'])}\n\n"
                f"🏛 <b>Вердикт трибунала:</b>\n"
                f"{html.escape(case['verdict'])}\n"
                "━━━━━━━━━━━━━━━━━━\n"
                "<i>Вам выпала карточка исторического дела. "
                "Она не является утверждением о вашей причастности.</i>"
            )

            await event.respond(
                result,
                parse_mode="html",
                link_preview=False
            )

        except Exception as error:
            print(f"[WARCRIME] {error}")
            await event.respond(
                "❌ Не удалось сформировать карточку исторического дела."
            )
