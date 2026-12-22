"""Данные для /q, за которыми надо идти в Telegram: префиксы, эмодзи-статусы, премиум-эмодзи."""
import io
from pathlib import Path

from administration.bot_logging import get_logger
from internals import glyphs

log = get_logger("qsticker")

# картинки Google Noto Emoji лежат рядом: сеть не нужна, и от шрифта телефона ничего не зависит
EMOJI_DIR = Path(__file__).resolve().parent.parent / "emoji_png"


def _role(participant):
    kind = type(participant).__name__
    if kind.endswith("Creator"):
        return "owner"
    if kind.endswith("Admin"):
        return "admin"
    return "member"


async def _participant(client, event, user_id):
    """Участник чата с ролью и префиксом или None."""
    peer = await event.get_input_chat()
    kind = type(peer).__name__
    if kind == "InputPeerChannel":
        from telethon.tl.functions.channels import GetParticipantRequest
        result = await client(GetParticipantRequest(peer, await client.get_input_entity(user_id)))
        return result.participant
    if kind == "InputPeerChat":                      # обычная (не супер) группа
        from telethon.tl.functions.messages import GetFullChatRequest
        full = await client(GetFullChatRequest(peer.chat_id))
        found = getattr(full.full_chat.participants, "participants", [])
        return next((p for p in found if p.user_id == user_id), None)
    return None


async def author_tag(client, event, message, author_id):
    """-> (префикс, роль) или None."""
    forwarded = getattr(message, "forward", None) is not None
    if author_id == event.chat_id:                   # анонимный админ пишет от имени чата
        title = getattr(message, "post_author", None)
        return (title, "admin") if title and not forwarded else None
    # from_rank относится к отправителю, а на стикере у пересланных настоящий автор
    tag = None if forwarded else getattr(message, "from_rank", None)
    role = "member"
    if author_id and author_id > 0:
        try:
            participant = await _participant(client, event, author_id)
            if participant is not None:
                role = _role(participant)
                tag = tag or getattr(participant, "rank", None)
        except Exception:
            log.debug("Участник не получен", exc_info=True)
    if not tag:
        tag = {"owner": "владелец", "admin": "админ"}.get(role)
    return (tag, role) if tag else None


def _preview(document):
    """Самая крупная обычная миниатюра: есть и у анимированных, и у видео-эмодзи."""
    sizes = [t for t in (getattr(document, "thumbs", None) or [])
             if type(t).__name__ in ("PhotoSize", "PhotoCachedSize", "PhotoSizeProgressive")]
    return max(sizes, key=lambda t: t.w * t.h) if sizes else None


async def _image(client, document):
    from PIL import Image
    attempts = []
    if getattr(document, "mime_type", "") == "image/webp":
        attempts.append(None)                        # статичный: берём оригинал
    if _preview(document) is not None:
        attempts.append(_preview(document))
    for thumb in attempts:
        try:
            data = await client.download_media(document, file=bytes, thumb=thumb)
            image = Image.open(io.BytesIO(data)).convert("RGBA")
            return image.crop(image.getbbox()) if image.getbbox() else None
        except Exception:
            log.debug("Эмодзи не скачалось", exc_info=True)
    return None


async def load_custom(client, document_ids):
    """Скачивает премиум-эмодзи -> {document_id: знак-заместитель для отрисовки}."""
    ready = {i: glyphs.custom_char(i) for i in document_ids if glyphs.custom_char(i)}
    missing = [i for i in dict.fromkeys(document_ids) if i not in ready]
    if not missing:
        return ready
    try:
        from telethon.tl.functions.messages import GetCustomEmojiDocumentsRequest
        documents = await client(GetCustomEmojiDocumentsRequest(document_id=missing))
    except Exception:
        log.warning("Премиум-эмодзи не получены", exc_info=True)
        return ready
    for document in documents:
        image = await _image(client, document)
        if image is not None:
            tint = any(getattr(a, "text_color", False) for a in getattr(document, "attributes", []))
            ready[document.id] = glyphs.add_custom(document.id, image, tint)
    return ready


def custom_entities(message):
    return [e for e in (getattr(message, "entities", None) or [])
            if type(e).__name__ == "MessageEntityCustomEmoji"]


def replace_custom(message, chars):
    """Текст сообщения, где премиум-эмодзи заменены знаками-заместителями."""
    raw = (message.raw_text or "").encode("utf-16-le")       # смещения Telegram считаются в UTF-16
    out, done = b"", 0
    for entity in sorted(custom_entities(message), key=lambda e: e.offset):
        char = chars.get(entity.document_id)
        start, end = entity.offset * 2, (entity.offset + entity.length) * 2
        if char and start >= done:
            out += raw[done:start] + char.encode("utf-16-le")
            done = end
    return (out + raw[done:]).decode("utf-16-le", errors="ignore")


def emoji_file(token):
    return EMOJI_DIR / ("_".join(f"{ord(c):04x}" for c in token if c != "\ufe0f") + ".png")


def load_emoji(texts):
    """Берёт картинки всех эмодзи из текстов, имён и префиксов."""
    from PIL import Image
    for text in texts:
        for token, emoji in glyphs.tokens(text):
            if not emoji or glyphs.has_picture(token):
                continue
            path = emoji_file(token)
            if path.is_file():
                glyphs.add_emoji(token, Image.open(path).convert("RGBA"))
