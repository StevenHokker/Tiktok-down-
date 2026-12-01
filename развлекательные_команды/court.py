import re
import html
import unicodedata
import json
import os
import asyncio
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from telethon import events
from telethon.utils import get_display_name
from внутренняя_кухня.randomizer import choice as no_repeat_choice, sample as randomizer_sample


CATALOG_URL = "https://infocodex.ru/kodeksy/code.php?c=uk-rf"
BASE_URL = "https://infocodex.ru/"
CACHE = Path(__file__).with_name("criminal_code_cache.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Android 14; Mobile) Chrome/120 Safari/537.36"
}


def load_cache():
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("articles", [])
            data.setdefault("texts", {})
            return data
    except Exception:
        pass

    return {"articles": [], "texts": {}}


def save_cache(data):
    temp = CACHE.with_suffix(CACHE.suffix + ".tmp")
    try:
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        os.replace(temp, CACHE)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def get_soup(url):
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or "utf-8"
    return BeautifulSoup(response.text, "html.parser")


def load_catalog():
    data = load_cache()

    if data["articles"]:
        return data

    soup = get_soup(CATALOG_URL)
    articles = {}

    for link in soup.find_all("a", href=True):
        title = link.get_text(" ", strip=True)
        match = re.search(r"Статья\s+(\d+(?:\.\d+)?)", title, re.I)

        if not match:
            continue

        url = urljoin(BASE_URL, link["href"])

        if "article" not in url.lower():
            continue

        number = match.group(1)
        articles[number] = {
            "number": number,
            "title": title,
            "url": url
        }

    if not articles:
        raise RuntimeError("Не удалось загрузить каталог УК РФ.")

    data["articles"] = list(articles.values())
    save_cache(data)
    return data


def is_criminal_article(article):
    try:
        number = float(article["number"])
    except Exception:
        return False

    return (
        105 <= number <= 361
        and "утратила силу" not in article["title"].lower()
    )


def get_article_text(article, data):
    url = article["url"]

    if url in data["texts"]:
        return data["texts"][url]

    soup = get_soup(url)
    main = soup.find("article") or soup.find("main") or soup.body or soup

    for node in main.select("script,style,nav,footer,header,form"):
        node.decompose()

    text = re.sub(r"\s+", " ", main.get_text(" ", strip=True)).strip()

    if not text:
        raise RuntimeError("Текст статьи не найден.")

    data["texts"][url] = text[:12000]
    save_cache(data)
    return text


def random_article(data, chat_id=0):
    articles = [a for a in data["articles"] if is_criminal_article(a)]

    if not articles:
        raise RuntimeError("Не найдены статьи УК РФ.")

    return no_repeat_choice("court.articles", articles, chat_id)


def mention(user):
    raw = (
        getattr(user, "first_name", None)
        or getattr(user, "title", None)
        or getattr(user, "username", None)
        or ""
    )
    raw = "".join(
        ch for ch in str(raw)
        if unicodedata.category(ch) not in ("Cf", "Cc", "Cs")
    )
    raw = " ".join(raw.split()).strip()
    if not raw:
        raw = getattr(user, "username", None) or "Безымянный"
    return f'<a href="tg://user?id={user.id}">{html.escape(raw)}</a>'



def get_speeches(guilty, chat_id=0):
    cases = [
        (
            "Свидетель утверждает, что видел подсудимого возле места преступления незадолго до происшествия. Обвинение считает это важным доказательством.",
            "Свидетель не смог точно установить личность человека. Находиться рядом с местом происшествия не значит совершить преступление."
        ),
        (
            "Между подсудимым и потерпевшим произошёл серьёзный конфликт. После ссоры потерпевшему был причинён ущерб.",
            "Конфликт действительно имел место, однако никаких доказательств того, что именно мой подзащитный причинил этот ущерб, не представлено."
        ),
        (
            "Камеры наблюдения зафиксировали человека, внешне похожего на подсудимого. Обвинение считает это подтверждением своей версии.",
            "Лицо на записи невозможно достоверно идентифицировать. Обвинение предлагает суду поверить предположению."
        ),
        (
            "После происшествия подсудимый поспешно покинул место событий. Это поведение вызывает обоснованные вопросы.",
            "Мой подзащитный имел право покинуть это место. Само по себе такое поведение не свидетельствует о виновности."
        ),
        (
            "В телефоне подсудимого обнаружена переписка, содержание которой может указывать на подготовку преступления.",
            "Переписка представлена без полного контекста. Обвинение намеренно трактует неоднозначные сообщения против подсудимого."
        ),
        (
            "Потерпевший прямо указал на подсудимого и подробно описал обстоятельства произошедшего.",
            "Показания потерпевшего противоречивы. Кроме того, независимого подтверждения его слов не представлено."
        ),
        (
            "На месте происшествия обнаружены предметы, которые, согласно версии следствия, принадлежат подсудимому.",
            "Принадлежность предметов и обстоятельства их обнаружения требуют дополнительной проверки. Связь с преступлением не доказана."
        ),
        (
            "Обвинение установило, что подсудимый мог получить выгоду от произошедшего. Это указывает на возможный мотив.",
            "Предполагаемая выгода не доказывает совершение преступления. Мотив и виновность — совершенно разные обстоятельства."
        ),
        (
            "Несколько свидетелей сообщили о подозрительных действиях подсудимого в день происшествия.",
            "Свидетели путаются в деталях и времени событий. Их показания нельзя считать бесспорными."
        ),
        (
            "Характер повреждений и последовательность событий соответствуют версии обвинения.",
            "Экспертиза не устанавливает личность виновного. Обвинение пытается выдать совпадение за доказательство."
        ),
        (
            "Подсудимый дал показания, которые впоследствии изменил. Обвинение считает это попыткой скрыть правду.",
            "Изменение показаний не означает признания вины. Человек вправе уточнять обстоятельства и исправлять ошибки."
        ),
        (
            "Следствие обнаружило следы предварительной подготовки. Обвинение считает, что произошедшее не было случайностью.",
            "Никакой достоверной связи между найденными материалами и действиями подсудимого не установлено."
        )
    ]

    prosecutor, lawyer = no_repeat_choice("court.speeches", cases, chat_id)

    if guilty:
        verdict = (
            "🔴 <b>ОБВИНИТЕЛЬНЫЙ ПРИГОВОР</b>\n"
            "Суд принимает версию обвинения. Подсудимый признан виновным в рамках игровой истории."
        )
    else:
        verdict = (
            "🟢 <b>ОПРАВДАТЕЛЬНЫЙ ПРИГОВОР</b>\n"
            "Суд признаёт представленные доказательства недостаточными. Подсудимый оправдан в рамках игровой истории."
        )

    return prosecutor, lawyer, verdict

def register_court(client):

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^/суд(?:@\w+)?(?:\s+(@[A-Za-z0-9_]{5,32}))?\s*$"
    ))
    async def court_handler(event):
        if not event.is_group:
            return

        username = event.pattern_match.group(1)

        try:
            if username:
                accused = await client.get_entity(username)
            else:
                reply = await event.get_reply_message()

                if not reply:
                    await event.client.send_human_message(event.chat_id,
                        "⚖️ Ответь на сообщение участника командой /суд "
                        "или используй /суд @username."
                    )
                    return

                accused = await reply.get_sender()

            if (
                not accused
                or getattr(accused, "bot", False)
                or getattr(accused, "deleted", False)
            ):
                await event.client.send_human_message(event.chat_id, "❌ Не удалось определить подсудимого.")
                return

            participants = await client.get_participants(
                event.chat_id,
                limit=500
            )

            participants = [
                p for p in participants
                if not p.bot
                and not p.deleted
                and p.id != accused.id
            ]

            if len(participants) < 2:
                await event.client.send_human_message(event.chat_id, "⚖️ Недостаточно участников для суда.")
                return

            prosecutor_user, lawyer_user = randomizer_sample("court.participants", participants, 2, event.chat_id)

            def load_case():
                data = load_catalog()
                return random_article(data, event.chat_id)

            article = await asyncio.to_thread(load_case)

            guilty = no_repeat_choice("court.verdict", [True, False], event.chat_id)
            prosecutor, lawyer, verdict = get_speeches(guilty, event.chat_id)

            title = re.sub(
                r"^Статья\s+\d+(?:\.\d+)?\s*УК РФ[. ]*",
                "",
                article["title"],
                flags=re.I
            ).strip()

            # Убираем повтор номера и лишние элементы каталога
            title = re.sub(
                r"^Статья\s+\d+(?:\.\d+)?\s*[. ]*",
                "",
                title,
                flags=re.I
            )

            result = (
                "⚖️ <b>СУД ЧАТА</b>\n"
                "━━━━━━━━━━━━━━━━\n"
                f"👤 Подсудимый: {mention(accused)}\n"
                f"🔴 Обвинение: {html.escape(get_display_name(prosecutor_user) or chr(8212))}\n"
                f"🔵 Защита: {html.escape(get_display_name(lawyer_user) or chr(8212))}\n"
                "━━━━━━━━━━━━━━━━\n"
                f"📖 Ст. {article['number']} — {html.escape(title)}\n"
                "━━━━━━━━━━━━━━━━\n"
                f"🔴 <b>Прокурор:</b>\n{html.escape(prosecutor)}\n\n"
                f"🔵 <b>Адвокат:</b>\n{html.escape(lawyer)}\n"
                "━━━━━━━━━━━━━━━━\n"
                "⚖️ <b>ПРИГОВОР</b>\n"
                f"{verdict}\n"
                "━━━━━━━━━━━━━━━━"
            )

            await event.client.send_human_message(event.chat_id,
                result,
                parse_mode="html",
                link_preview=False
            )

        except Exception as error:
            print(f"[COURT] {error}")
            await event.client.send_human_message(event.chat_id,
                "❌ Ошибка суда. Подробности в консоли."
            )
