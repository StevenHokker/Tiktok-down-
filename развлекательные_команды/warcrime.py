import json
import html
from pathlib import Path

from telethon import events
from telethon.utils import get_display_name
from внутренняя_кухня.randomizer import choice_grouped
from администрирование.bot_logging import get_logger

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

            accused = (
                f"@{html.escape(username)}"
                if username else html.escape(get_display_name(target) or "Неизвестный участник")
            )


            def compact(value, limit):
                text = " ".join(str(value).split())

                if len(text) <= limit:
                    return text

                shortened = text[:limit - 1].rsplit(" ", 1)[0]
                if not shortened:
                    shortened = text[:limit - 1]

                return shortened.rstrip(" ,.;:") + "…"


            result = "\n".join([
                "⚖️ <b>МЕЖДУНАРОДНЫЙ ТРИБУНАЛ</b>",
                "━━━━━━━━━━━━━━━━━━",
                "",
                "<b>ДЕЛО № 0042/ICT</b>",
                "",
                "<b>ОБВИНЯЕМЫЙ</b>",
                f"<b>{mention}</b>",
                "",
                "📜 <b>ПРЕДЪЯВЛЕННОЕ ОБВИНЕНИЕ</b>",
                f"<b>{html.escape(case['title'])}</b>",
                "",
                f"📅 {html.escape(case['date'])}",
                f"📍 {html.escape(case['place'])}",
                "",
                "⚖️ <b>СУТЬ ОБВИНЕНИЯ</b>",
                html.escape(compact(case['details'], 220)),
                "",
                "🩸 <b>ПОСТРАДАВШИЕ</b>",
                html.escape(compact(case['victims'], 120)),
                "",
                html.escape(compact(case['scale'], 120)),
                "",
                "🏛 <b>СУДЕБНОЕ РЕШЕНИЕ</b>",
                f"В отношении {accused}: обвинение предъявлено.",
                "",
                "⚖️ <b>ЮРИДИЧЕСКАЯ КВАЛИФИКАЦИЯ</b>",
                html.escape(compact(case['qualification'], 180)),
                "",
                "📜 <b>СУДЕБНОЕ ОСНОВАНИЕ</b>",
                html.escape(compact(case['verdict'], 150)),
                "",
                "━━━━━━━━━━━━━━━━━━",
                "⚖️ <b>ОБВИНЕНИЕ СФОРМИРОВАНО</b>",
            ])
            await event.client.send_human_message(
                event.chat_id,
                result,
                parse_mode="html",
                link_preview=False,
                reply_to=event.id,

            )

        except Exception as error:
            log.exception("Ошибка /warcrime")
            await event.client.send_human_message(event.chat_id,
                "❌ Не удалось сформировать карточку исторического дела."
            )
