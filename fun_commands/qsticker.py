"""/q: сообщение в стикер-цитату. /qq: тот же стикер в личный набор участника.

/q3: несколько сообщений подряд (от того, на которое ответили, вниз; без ответа: последние перед командой).
/qq отвечают на стикер, сделанный через /q: он попадает в общий набор чата.
Чьё сообщение было на стикере, не важно.
Наборы создаются на аккаунте, под которым работает бот (так устроен Telegram для обычных аккаунтов).
"""
import asyncio
import colorsys
import io
import sqlite3
import time
import unicodedata
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger
from internals import blocked_users

log = get_logger("qsticker")

DB_FILE = Path(__file__).resolve().parent.parent / "internals" / "qsticker.sqlite3"
FONTS = Path(__file__).resolve().parent / "fonts"
EMOJI_FONTS = (
    "/system/fonts/NotoColorEmoji.ttf",                       # Android / Termux
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
)
PALETTE = ((255, 92, 122), (255, 159, 67), (254, 211, 48), (46, 213, 115), (0, 210, 211),
           (72, 156, 255), (146, 112, 255), (232, 98, 255), (163, 230, 53), (255, 121, 198))
MAX_CHARS = 700
MAX_MESSAGES = 10
SET_LIMIT = 120          # столько статичных стикеров вмещает набор
STICKER_EMOJI = "💬"


# ───────────────────────── база: цвета и наборы ─────────────────────────

def _connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS colors (user_id INTEGER PRIMARY KEY, idx INTEGER UNIQUE NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS packs (owner_id INTEGER, user_id INTEGER, n INTEGER, "
                 "short_name TEXT NOT NULL, PRIMARY KEY (owner_id, user_id))")
    conn.execute("CREATE TABLE IF NOT EXISTS made (chat_id INTEGER, msg_id INTEGER, PRIMARY KEY (chat_id, msg_id))")
    return conn


def remember_sticker(chat_id, msg_id):
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO made VALUES (?, ?)", (chat_id, msg_id))


def is_q_sticker(chat_id, msg_id):
    with closing(_connect()) as conn:
        return conn.execute("SELECT 1 FROM made WHERE chat_id=? AND msg_id=?", (chat_id, msg_id)).fetchone() is not None


def color_by_index(i):
    """Первые цвета из палитры, дальше новые оттенки по золотому сечению: не повторяются."""
    if i < len(PALETTE):
        return PALETTE[i]
    hue = (i * 0.61803398875) % 1.0
    value = 1.0 - 0.12 * ((i // 25) % 3)
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, 0.6, value))


def user_color(user_id):
    """Цвет участника: выдаётся один раз и остаётся навсегда (во всех чатах)."""
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO colors (user_id, idx) "
                     "SELECT ?, COALESCE(MAX(idx) + 1, 0) FROM colors", (user_id,))
        idx = conn.execute("SELECT idx FROM colors WHERE user_id=?", (user_id,)).fetchone()[0]
    return color_by_index(idx)


def get_pack(owner_id, user_id):
    with closing(_connect()) as conn:
        return conn.execute("SELECT n, short_name FROM packs WHERE owner_id=? AND user_id=?",
                            (owner_id, user_id)).fetchone()


def save_pack(owner_id, user_id, n, short_name):
    with closing(_connect()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO packs VALUES (?, ?, ?, ?)", (owner_id, user_id, n, short_name))


# ───────────────────────── отрисовка ─────────────────────────

@lru_cache(maxsize=64)
def _font(name, size):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONTS / name), size)


@lru_cache(maxsize=1)
def _emoji_font():
    from PIL import ImageFont
    for path in EMOJI_FONTS:
        try:
            return ImageFont.truetype(path, 109)    # единственный размер цветного Noto
        except OSError:
            continue
    return None


def _is_emoji(ch):
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF or o in (0x231A, 0x231B, 0x23F0, 0x23F3)


def tokens(text):
    """Режет строку на символы, склеивая эмодзи с тоном кожи, ZWJ и флагами."""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        j = i + 1
        if _is_emoji(ch):
            if 0x1F1E6 <= ord(ch) <= 0x1F1FF and j < n and 0x1F1E6 <= ord(text[j]) <= 0x1F1FF:
                j += 1
            while j < n:
                if text[j] == "\ufe0f" or 0x1F3FB <= ord(text[j]) <= 0x1F3FF:
                    j += 1
                elif text[j] == "\u200d" and j + 1 < n:
                    j += 2
                else:
                    break
            out.append((text[i:j], True))
        elif ch != "\ufe0f" and unicodedata.category(ch) not in ("Cf", "Cc", "Mn"):
            out.append((ch, False))
        i = j
    return out


def _width(token, font):
    ch, emoji = token
    return font.size * 1.15 if emoji else font.getlength(ch)


def _line_width(line, font):
    return sum(_width(t, font) for t in line)


def wrap(text, font, max_w):
    lines = []
    for para in text.split("\n"):
        line = []
        for tok in tokens(para):
            line.append(tok)
            if _line_width(line, font) <= max_w or len(line) == 1:
                continue
            spaces = [k for k, t in enumerate(line[:-1]) if t[0] == " "]
            cut = spaces[-1] if spaces else len(line) - 1
            lines.append(line[:cut])
            line = line[cut + 1:] if spaces else line[cut:]
        lines.append(line)
    return lines


def _draw_line(img, draw, xy, line, font, fill):
    from PIL import Image, ImageDraw
    x, y = xy
    for tok in line:
        ch, emoji = tok
        if not emoji:
            draw.text((x, y), ch, font=font, fill=fill)
        else:
            efont, side = _emoji_font(), int(font.size * 1.05)
            if efont is None:                       # нет шрифта эмодзи: цветная точка
                r = side // 5
                draw.ellipse((x + side // 2 - r, y + side // 2 - r, x + side // 2 + r, y + side // 2 + r), fill=fill)
            else:
                tile = Image.new("RGBA", (600, 160))
                td = ImageDraw.Draw(tile)
                td.text((0, 0), ch, font=efont, embedded_color=True)
                box = tile.getbbox()
                if box and box[2] - box[0] > 200:    # связка не склеилась: берём первый знак
                    tile = Image.new("RGBA", (600, 160))
                    ImageDraw.Draw(tile).text((0, 0), ch[0], font=efont, embedded_color=True)
                    box = tile.getbbox()
                if box:
                    piece = tile.crop(box)
                    piece.thumbnail((side, side), Image.LANCZOS)
                    img.alpha_composite(piece, (int(x), int(y + font.size * 0.12)))
        x += _width(tok, font)


def _avatar(photo, name, color, size):
    from PIL import Image, ImageDraw, ImageOps
    face = None
    if photo:
        try:
            face = ImageOps.fit(Image.open(io.BytesIO(photo)).convert("RGBA"), (size, size), Image.LANCZOS)
        except Exception:
            face = None
    if face is None:
        face = Image.new("RGBA", (size, size), color + (255,))
        letter = next((c for c in name if c.isalnum()), "?").upper()
        ImageDraw.Draw(face).text((size / 2, size / 2), letter, font=_font("FiraSans-Black.ttf", size // 2),
                                  fill=(20, 20, 30), anchor="mm")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    face.putalpha(mask)
    return face


def render_sticker(blocks, when=""):
    """Стикер WEBP из блоков (имя, цвет, аватарка, [тексты]): у каждого автора свой однотонный пузырь."""
    from PIL import Image, ImageDraw
    s = 2                                           # рисуем вдвое крупнее ради сглаживания
    W = 512 * s
    single = len(blocks) == 1
    edge, pad, gap = 4 * s, 22 * s, 8 * s
    inner = W - (edge + pad) * 2
    ava = (88 if single else 60) * s
    head, foot, last_foot = ava + 28 * s, 18 * s, 46 * s
    limit = max(60, MAX_CHARS // sum(len(b[3]) for b in blocks))
    blocks = [(n, c, ph, [t.strip() if len(t.strip()) <= limit else t.strip()[:limit].rstrip() + "…"
                          for t in texts]) for n, c, ph, texts in blocks]

    def height(wrapped, step):
        total = edge * 2 + gap * (len(wrapped) - 1) + foot * (len(wrapped) - 1) + last_foot
        for messages in wrapped:
            total += head + sum(len(m) for m in messages) * step + (len(messages) - 1) * (step // 3)
        return total

    words = [w for b in blocks for t in b[3] for w in t.split()]
    for size in range(96 if single else 64, 25, -4):    # самый крупный кегль, при котором всё помещается
        font = _font("FiraSans-Bold.ttf", size * s)
        step = int(size * s * 1.22)
        wrapped = [[wrap(t, font, inner) for t in b[3]] for b in blocks]
        whole = all(_line_width(tokens(w), font) <= inner for w in words)
        if height(wrapped, step) <= 512 * s and (whole or size <= 46):
            break
    else:
        while height(wrapped, step) > 512 * s:          # урезаем самое длинное сообщение
            longest = max((m for b in wrapped for m in b), key=len)
            if len(longest) == 1:
                break
            longest.pop()
            while longest[-1] and _line_width(longest[-1] + [("…", False)], font) > inner:
                longest[-1].pop()
            if longest[-1][-1:] != [("…", False)]:
                longest[-1].append(("…", False))

    H = height(wrapped, step)
    img = Image.new("RGBA", (W, H))
    draw = ImageDraw.Draw(img)
    name_font = _font("FiraSans-Black.ttf", (44 if single else 34) * s)
    name_w = inner - ava - 16 * s
    top = edge
    for k, ((name, color, photo, _), messages) in enumerate(zip(blocks, wrapped)):
        last = k == len(blocks) - 1
        bh = head + sum(len(m) for m in messages) * step + (len(messages) - 1) * (step // 3) \
            + (last_foot if last else foot)
        box = (edge, top, W - edge, top + bh)
        draw.rounded_rectangle(box, 40 * s, fill=tuple(int(c * 0.28) for c in color) + (255,),
                               outline=color + (255,), width=6 * s)
        x, y = edge + pad, top + 16 * s
        img.alpha_composite(_avatar(photo, name, color, ava), (x, y))
        title = tokens(" ".join(name.split()) or "Аноним")
        if _line_width(title, name_font) > name_w:
            while title and _line_width(title + [("…", False)], name_font) > name_w:
                title.pop()
            title.append(("…", False))
        _draw_line(img, draw, (x + ava + 16 * s, y + (ava - name_font.size) // 2 - 4 * s),
                   title, name_font, color + (255,))
        y = top + head
        for message in messages:
            for line in message:
                _draw_line(img, draw, (x, y), line, font, (255, 255, 255, 255))
                y += step
            y += step // 3
        if last:
            if when:
                draw.text((box[2] - pad, box[3] - 14 * s), when, font=_font("FiraSans-Medium.ttf", 28 * s),
                          fill=color + (255,), anchor="rs")
            draw.rounded_rectangle((x, box[3] - 28 * s, x + 64 * s, box[3] - 20 * s), 4 * s, fill=color)
        top += bh + gap

    img = img.resize((512, H // s), Image.LANCZOS)
    if img.height > 512:                            # очень много авторов: уменьшаем целиком
        img = img.resize((round(512 * 512 / img.height), 512), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "WEBP", lossless=True)
    if out.tell() > 500 * 1024:                     # лимит Telegram на статичный стикер 512 КБ
        out = io.BytesIO()
        img.save(out, "WEBP", quality=90)
    return out.getvalue()


# ───────────────────────── Telegram: наборы ─────────────────────────

class TelegramStickers:
    def __init__(self, client):
        self.client = client

    async def upload(self, webp):
        from telethon.tl.functions.messages import UploadMediaRequest
        from telethon.tl.types import (DocumentAttributeFilename, InputDocument,
                                       InputMediaUploadedDocument, InputPeerSelf)
        file = await self.client.upload_file(webp, file_name="sticker.webp")
        media = await self.client(UploadMediaRequest(InputPeerSelf(), InputMediaUploadedDocument(
            file=file, mime_type="image/webp", attributes=[DocumentAttributeFilename("sticker.webp")])))
        d = media.document
        return InputDocument(d.id, d.access_hash, d.file_reference)

    async def create(self, short_name, title, document):
        from telethon.tl.functions.stickers import CreateStickerSetRequest
        from telethon.tl.types import InputStickerSetItem, InputUserSelf
        await self.client(CreateStickerSetRequest(
            user_id=InputUserSelf(), title=title, short_name=short_name,
            stickers=[InputStickerSetItem(document=document, emoji=STICKER_EMOJI)]))

    async def add(self, short_name, document):
        from telethon.tl.functions.stickers import AddStickerToSetRequest
        from telethon.tl.types import InputStickerSetItem, InputStickerSetShortName
        await self.client(AddStickerToSetRequest(
            stickerset=InputStickerSetShortName(short_name),
            sticker=InputStickerSetItem(document=document, emoji=STICKER_EMOJI)))


def _is_error(exc, *codes):
    text = f"{type(exc).__name__} {getattr(exc, 'message', '')} {exc}".upper().replace("_", "")
    return any(c.replace("_", "") in text for c in codes)


async def add_to_pack(api, owner_id, chat_id, name, webp):
    """Добавляет стикер в общий набор чата, создавая набор при необходимости. -> (short_name, создан)."""
    document = await api.upload(webp)
    row = get_pack(owner_id, chat_id)
    n = 1
    if row:
        n, short_name = row
        try:
            await api.add(short_name, document)
            return short_name, False
        except Exception as exc:
            if _is_error(exc, "STICKERS_TOO_MUCH", "STICKERPACK_STICKERS_TOO_MUCH"):
                n += 1                              # набор полон: следующий том
            elif not _is_error(exc, "STICKERSET_INVALID"):
                raise                               # удалён вручную: создаём заново
    title = f"Цитаты · {' '.join(name.split())[:45]}" + (f" · {n}" if n > 1 else "")
    base = f"q{owner_id}_{abs(chat_id)}_{n}"
    for short_name in (base, f"{base}_{int(time.time())}"):
        try:
            await api.create(short_name, title[:64], document)
        except Exception as exc:
            if short_name == base and _is_error(exc, "SHORT_NAME_OCCUPIED", "SHORTNAME_OCCUPIED"):
                continue
            raise
        save_pack(owner_id, chat_id, n, short_name)
        return short_name, True


# ───────────────────────── команды ─────────────────────────

_locks = {}


async def _say(event, text):
    await event.client.send_human_message(event.chat_id, text, reply_to=event.id, parse_mode=None)


def _display(entity):
    if entity is None:
        return ""
    full = " ".join(x for x in (getattr(entity, "first_name", None), getattr(entity, "last_name", None)) if x)
    return full or getattr(entity, "title", None) or getattr(entity, "username", None) or ""


async def _author(client, message):
    """Автор (для пересланных настоящий) -> (id, имя, аватарка)."""
    fwd = getattr(message, "forward", None)
    entity, author_id = None, None
    try:
        if fwd is not None:
            entity = await fwd.get_sender() or await fwd.get_chat()
            author_id = fwd.sender_id or fwd.chat_id
            name = _display(entity) or fwd.from_name or "Аноним"
        else:
            entity = await message.get_sender()
            author_id = message.sender_id
            name = _display(entity) or "Аноним"
    except Exception:
        name = "Аноним"
    photo = None
    if entity is not None:
        try:
            photo = await client.download_profile_photo(entity, file=bytes, download_big=False)
        except Exception:
            log.debug("Аватарка не получена", exc_info=True)
    if author_id is None:                           # скрытый автор: цвет по имени
        author_id = -sum((i + 1) * ord(c) for i, c in enumerate(name))
    return author_id, name, photo


def _usable(chat_id, message):
    text = (getattr(message, "raw_text", "") or "").strip()
    return bool(text) and not text.startswith("/") and not blocked_users.is_blocked(chat_id, message.sender_id)


async def collect(event, count):
    """Сообщения для стикера по порядку. count=None: только то, на которое ответили."""
    reply = await event.get_reply_message()
    if count is None:
        return [reply] if reply is not None and (reply.raw_text or "").strip() else []
    count = max(1, min(count, MAX_MESSAGES))
    if reply is not None:                           # от него и вниз
        found = await event.client.get_messages(
            event.chat_id, limit=count + 20, min_id=reply.id - 1, max_id=event.id, reverse=True)
        return [m for m in found if _usable(event.chat_id, m)][:count]
    found = await event.client.get_messages(event.chat_id, limit=count + 20, max_id=event.id)
    return [m for m in found if _usable(event.chat_id, m)][:count][::-1]


async def _build(event, messages):
    blocks, authors, previous = [], {}, None
    for message in messages:
        fwd = getattr(message, "forward", None)
        key = (message.sender_id, getattr(fwd, "sender_id", None), getattr(fwd, "from_name", None))
        if key not in authors:
            authors[key] = await _author(event.client, message)
        author_id, name, photo = authors[key]
        if (author_id, name) != previous:
            blocks.append((name, user_color(author_id), photo, []))
            previous = (author_id, name)
        blocks[-1][3].append(message.raw_text)
    date = getattr(messages[-1], "date", None)
    when = date.astimezone().strftime("%H:%M") if date else ""
    return await asyncio.get_running_loop().run_in_executor(None, render_sticker, blocks, when)


async def handle_q(event):
    try:
        number = event.pattern_match.group(1)
        messages = await collect(event, int(number) if number else None)
        if not messages:
            await _say(event, "Ответь командой /q на сообщение с текстом или напиши /q3 для нескольких.")
            return
        webp = await _build(event, messages)
        from telethon.tl.types import DocumentAttributeSticker, InputStickerSetEmpty
        bio = io.BytesIO(webp)
        bio.name = "sticker.webp"
        sent = await event.client.send_file(
            event.chat_id, bio, reply_to=event.id,
            attributes=[DocumentAttributeSticker(alt=STICKER_EMOJI, stickerset=InputStickerSetEmpty())])
        if sent is not None:
            remember_sticker(event.chat_id, sent.id)
    except ImportError:
        await _say(event, "Для стикеров нужен Pillow: pkg install python-pillow")
    except Exception:
        log.warning("Ошибка /q", exc_info=True)
        await _say(event, "Не получилось сделать стикер.")


async def handle_qq(event):
    try:
        reply = await event.get_reply_message()
        if reply is None or not is_q_sticker(event.chat_id, reply.id):
            await _say(event, "Ответь командой /qq на стикер, который я сделал по /q.")
            return
        chat_id = event.chat_id
        async with _locks.setdefault(chat_id, asyncio.Lock()):
            webp = await event.client.download_media(reply, file=bytes)
            title = _display(await event.get_chat()) or "Чат"
            me = await event.client.get_me()
            short_name, created = await add_to_pack(
                TelegramStickers(event.client), me.id, chat_id, title, webp)
        head = "Набор создан, стикер добавлен" if created else "Стикер добавлен в набор чата"
        await _say(event, f"✅ {head}:\nhttps://t.me/addstickers/{short_name}")
    except ImportError:
        await _say(event, "Для стикеров нужен Pillow: pkg install python-pillow")
    except Exception as exc:
        if type(exc).__name__ == "FloodWaitError":
            await _say(event, f"Telegram просит подождать {getattr(exc, 'seconds', '?')} сек.")
            return
        log.warning("Ошибка /qq", exc_info=True)
        await _say(event, "Не получилось добавить стикер в набор.")


def register_qsticker(client):
    client.on(events.NewMessage(pattern=r"(?i)^/(?:q)(?:@\w+)?(?:\s*(\d{1,3}))?(?:@\w+)?\s*$"))(handle_q)
    client.on(events.NewMessage(pattern=r"(?i)^/(?:qq)(?:@\w+)?\s*$"))(handle_qq)
