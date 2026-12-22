"""Реплаи, стикеры, GIF и реакции для /q: всё, что нужно достать из Telegram до отрисовки."""
import asyncio
import io
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

from administration.bot_logging import get_logger
from fun_commands.stickers import qsticker_extras as extras
from internals import blocked_users

log = get_logger("qsticker")

MAX_DOWNLOAD = 8 * 1024 * 1024          # GIF тяжелее этого берём миниатюрой
MAX_REACTIONS = 8


@dataclass
class Msg:
    text: str = ""
    reply: tuple = None                 # (имя, цвет, текст, картинка или None)
    media: object = None                # PIL.Image
    label: str = ""                     # подпись на кадре: GIF
    reactions: tuple = ()               # ((эмодзи, число), ...)
    rounded: bool = False               # скруглять углы (фото и GIF)


def kind_of(message):
    if getattr(message, "sticker", None):
        return "sticker"
    if getattr(message, "gif", None):
        return "gif"
    # именно присланное фото: превью ссылки тоже есть в message.photo, но это не картинка сообщения
    if type(getattr(message, "media", None)).__name__ == "MessageMediaPhoto" and getattr(message, "photo", None):
        return "photo"
    return ""


def _open(data):
    from PIL import Image
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    image.thumbnail((1024, 1024), Image.LANCZOS)
    return image


def _first_frame(data, mime):
    """Первый кадр видео-стикера или GIF в полном качестве (нужен ffmpeg)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    handle, path = tempfile.mkstemp(suffix=".webm" if mime == "video/webm" else ".mp4")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        # libvpx сохраняет прозрачность видео-стикеров; если его нет, обычный декодер
        for codec in (["-c:v", "libvpx-vp9"], []) if mime == "video/webm" else ([],):
            done = subprocess.run([ffmpeg, "-v", "error", *codec, "-i", path, "-frames:v", "1",
                                   "-f", "image2pipe", "-vcodec", "png", "-"],
                                  capture_output=True, timeout=20)
            if done.returncode == 0 and done.stdout:
                return _open(done.stdout)
        return None
    finally:
        os.unlink(path)


async def media_image(client, message, small=False):
    """Картинка стикера, GIF или фото сообщения -> PIL.Image или None."""
    loop = asyncio.get_running_loop()
    document = getattr(message, "document", None)
    photo = getattr(message, "photo", None)
    try:
        if document is not None and kind_of(message) in ("sticker", "gif"):
            mime = getattr(document, "mime_type", "")
            size = getattr(document, "size", 0) or 0
            if not small and size <= MAX_DOWNLOAD and mime in ("image/webp", "image/gif",
                                                               "video/webm", "video/mp4"):
                data = await client.download_media(document, file=bytes)
                if mime.startswith("image/"):
                    return await loop.run_in_executor(None, _open, data)
                image = await loop.run_in_executor(None, _first_frame, data, mime)
                if image is not None:
                    return image
            thumb = extras.preview(document)         # .tgs и запасной вариант
            if thumb is not None:
                return _open(await client.download_media(document, file=bytes, thumb=thumb))
        elif photo is not None and (small or kind_of(message) == "photo"):
            data = await client.download_media(message, file=bytes, thumb=0 if small else -1)
            return await loop.run_in_executor(None, _open, data)
    except Exception:
        log.debug("Картинка сообщения не получена", exc_info=True)
    return None


def describe(message):
    """Чем подписать сообщение без текста."""
    if getattr(message, "sticker", None):
        alt = getattr(getattr(message, "file", None), "emoji", None)
        return f"Стикер {alt}" if alt else "Стикер"
    for attr, title in (("gif", "GIF"), ("photo", "Фото"), ("video_note", "Кружок"), ("video", "Видео"),
                        ("voice", "Голосовое"), ("audio", "Аудио"), ("poll", "Опрос"), ("document", "Файл")):
        if getattr(message, attr, None):
            return title
    return "Сообщение"


async def reply_of(client, chat_id, message):
    """-> (id автора, имя, текст, сообщение или None) для того, на что отвечали."""
    header = getattr(message, "reply_to", None)
    if header is None or not getattr(header, "reply_to_msg_id", None):
        return None
    # в темах форума у каждого сообщения есть ссылка на начало темы: это не ответ
    if getattr(header, "forum_topic", False) and not getattr(header, "reply_to_top_id", None):
        return None
    quote = getattr(header, "quote_text", None)
    if getattr(header, "reply_to_peer_id", None):    # ответ на сообщение из другого чата
        return (0, "Другой чат", quote, None) if quote else None
    try:
        original = await message.get_reply_message()
        if original is None or blocked_users.is_blocked(chat_id, original.sender_id):
            return None
        sender = await original.get_sender()
    except Exception:
        log.debug("Реплай не получен", exc_info=True)
        return None
    name = " ".join(x for x in (getattr(sender, "first_name", None), getattr(sender, "last_name", None)) if x)
    name = name or getattr(sender, "title", None) or getattr(original, "post_author", None) or "Аноним"
    text = quote or (original.raw_text or "").strip() or describe(original)
    return original.sender_id or 0, name, " ".join(text.split())[:120], original


def reactions_of(message):
    """-> [(эмодзи или id премиум-эмодзи, число)] по убыванию числа."""
    found = []
    for item in getattr(getattr(message, "reactions", None), "results", None) or []:
        reaction = item.reaction
        value = getattr(reaction, "emoticon", None) or getattr(reaction, "document_id", None)
        if not value and type(reaction).__name__ == "ReactionPaid":
            value = "⭐"
        if value:
            found.append((value, item.count))
    return sorted(found, key=lambda pair: -pair[1])[:MAX_REACTIONS]
