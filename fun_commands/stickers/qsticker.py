"""/q: сообщение в стикер-цитату. /qq: тот же стикер в личный набор участника.

На стикере видны текст, фото, стикеры и кадр GIF (без реакций).
Реплай показывается одной строкой и только если того сообщения нет на самом стикере.
Цепочка ответов рисуется веткой: ответ сдвинут вправо и соединён линией с предыдущим пузырём.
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
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger
from fun_commands.stickers import qsticker_extras as extras
from fun_commands.stickers import qsticker_media as media
from fun_commands.stickers import qsticker_soft as soft
from fun_commands.stickers.qsticker_media import Msg
from internals import blocked_users, glyphs
from internals.glyphs import tokens

log = get_logger("qsticker")

DB_FILE = Path(__file__).resolve().parent.parent.parent / "internals" / "qsticker.sqlite3"
FONTS = Path(__file__).resolve().parent.parent / "fonts"
# палитра «Ночной город»
PALETTE = ((232, 112, 138), (232, 146, 104), (208, 170, 112), (140, 188, 110), (98, 190, 182),
           (112, 150, 232), (160, 136, 230), (188, 128, 222), (164, 190, 104), (224, 122, 188))
FILL = (32, 35, 52)      # общий тёмно-синий фон пузырей
MAX_CHARS = 700
MAX_MESSAGES = 10
INDENT = 36              # сдвиг ответа в цепочке
MAX_DEPTH = 3            # дальше не сдвигаем, чтобы пузыри не сжимались
REPLY_H = 36             # высота строки реплая
STICKER_EMOJI = "💬"
# цвета префиксов по роли, как в Telegram
TAG_COLORS = {"owner": (160, 136, 230), "admin": (140, 188, 110), "member": (150, 158, 180)}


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
    soft.mark(msg_id, chat_id)


def is_q_sticker(chat_id, msg_id):
    with closing(_connect()) as conn:
        return conn.execute("SELECT 1 FROM made WHERE chat_id=? AND msg_id=?", (chat_id, msg_id)).fetchone() is not None


def color_by_index(i):
    """Первые цвета из палитры, дальше новые оттенки по золотому сечению: не повторяются."""
    if i < len(PALETTE):
        return PALETTE[i]
    hue = (i * 0.61803398875) % 1.0
    value = 0.88 - 0.08 * ((i // 25) % 3)
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, 0.48, value))


def pill_color(paint):
    """Подложка префикса: чуть подкрашенный фон пузыря."""
    return tuple(round(f * 0.82 + c * 0.18) for f, c in zip(FILL, paint))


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


@lru_cache(maxsize=20000)
def _char_width(char, font):
    return glyphs.length(font, char)


def _width(token, font):
    # ширину букв запоминаем: замер шрифтом съедал большую часть времени отрисовки
    return glyphs.length(font, token[0]) if token[1] else _char_width(token[0], font)


def _line_width(line, font):
    return sum(_width(t, font) for t in line)


def wrap(text, font, max_w):
    lines = []
    for para in text.split("\n"):
        line, width = [], 0                     # ширину копим, а не считаем строку заново
        for tok in tokens(para):
            line.append(tok)
            width += _width(tok, font)
            if width <= max_w or len(line) == 1:
                continue
            spaces = [k for k, t in enumerate(line[:-1]) if t[0] == " "]
            cut = spaces[-1] if spaces else len(line) - 1
            lines.append(line[:cut])
            line = line[cut + 1:] if spaces else line[cut:]
            width = _line_width(line, font)
        lines.append(line)
    return lines


def _draw_line(draw, xy, line, font, fill):
    draw.text(xy, "".join(t for t, _ in line), font=font, fill=fill)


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
        glyphs.draw_on(face).text((size / 2, size / 2), letter, font=_font("FiraSans-Black.ttf", size // 2),
                                  fill=(20, 20, 30), anchor="mm")
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    face.putalpha(mask.reduce(4))                       # сглаженный круг
    return face


def _fit(text, font, max_w):
    line = tokens(" ".join(text.split()))
    if _line_width(line, font) > max_w:
        while line and _line_width(line + [("…", False)], font) > max_w:
            line.pop()
        line.append(("…", False))
    return line


def _header(name, tag, status, width, size, s):
    """Раскладка шапки: имя (длинное обрезается), эмодзи-статус и префикс под ними."""
    name = " ".join(name.split()) or "Аноним"
    name_size = (size - 4 if tag else size) * s
    status_w = name_size * 1.15 + 8 * s if status else 0
    font = _font("FiraSans-Black.ttf", name_size)
    while name_size > size * 3 * s // 4 and _line_width(tokens(name), font) > width - status_w:
        name_size -= 2 * s                          # чуть уменьшаем, дальше обрезаем
        font = _font("FiraSans-Black.ttf", name_size)
    status_w = name_size * 1.15 + 8 * s if status else 0
    lines = [_fit(name, font, width - status_w) or tokens("Аноним")]    # всегда одна строка
    pill = None
    if tag:
        tag_font = _font("FiraSans-Bold.ttf", (size * 3 // 5) * s)
        pill = (_fit(tag[0], tag_font, width - 20 * s), tag_font, TAG_COLORS[tag[1]])
    step = int(name_size * 1.18)
    height = step * len(lines) + (int(pill[1].size * 1.3) + 4 * s if pill else 0)
    need = max(_line_width(line, font) for line in lines) + status_w
    if pill:
        need = max(need, _line_width(pill[0], pill[1]) + 20 * s)
    return font, lines, step, pill, height, need


def _draw_header(draw, x, y, ava, header, color, status, s):
    """Имя и префикс одной группой по центру высоты аватарки."""
    font, lines, step, pill, height, _ = header
    y += max(0, (ava - height) // 2)
    for k, line in enumerate(lines):
        _draw_line(draw, (x, y - 2 * s), line, font, color + (255,))
        if status and k == len(lines) - 1:
            draw.text((x + _line_width(line, font) + 8 * s, y - 2 * s), status, font=font, fill=color + (255,))
        y += step
    if pill:
        text, tag_font, paint = pill
        tall = int(tag_font.size * 1.3)
        y += 4 * s
        box = (x, y, x + _line_width(text, tag_font) + 20 * s, y + tall)
        draw.rounded_rectangle(box, tall // 2, fill=pill_color(paint) + (255,))
        _draw_line(draw, (x + 10 * s, y + (tall - tag_font.size) // 2 - 2 * s), text, tag_font, paint + (255,))


def _start_size(texts, single):
    """Кегль по объёму текста: короткое крупно, длинное мельче, без гигантских букв."""
    parts = [t for text in texts for t in tokens(text) if t[0] not in (" ", "\n")]
    if single and parts and all(emoji for _, emoji in parts) and len(parts) <= 8:
        return 100 if len(parts) <= 3 else 68           # одни эмодзи показываем крупно
    total = sum(len(text) for text in texts)
    size = 52 if total <= 25 else 44 if total <= 80 else 36 if total <= 180 else 32
    return size if single else min(size, 36)


def _balance(text, font, max_w, min_w, s):
    """Переносы с самой узкой шириной при том же числе строк: без одинокого слова в конце."""
    lines = wrap(text, font, max_w)
    if len(lines) < 2:
        return lines
    low, high = int(min_w), int(max_w)
    while high - low > 4 * s:
        middle = (low + high) // 2
        if len(wrap(text, font, middle)) > len(lines):
            low = middle
        else:
            high = middle
    return wrap(text, font, high)


def _fit_size(image, max_w, max_h):
    scale = min(max_w / image.width, max_h / image.height)
    return max(1, int(image.width * scale)), max(1, int(image.height * scale))


def _picture(msg, max_w, max_h, s):
    """Стикер или кадр GIF в нужном размере; на GIF скруглённые углы и плашка."""
    from PIL import Image, ImageChops, ImageDraw
    image = msg.media
    # reducing_gap: большие кадры сначала грубо уменьшаются, это заметно быстрее при том же качестве
    image = image.resize(_fit_size(image, max_w, max_h), Image.LANCZOS, reducing_gap=2.0)
    if not (msg.label or msg.rounded):
        return image
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), 18 * s, fill=255)
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    if not msg.label:
        return image
    font = _font("FiraSans-Black.ttf", 22 * s)
    badge = Image.new("RGBA", (int(font.getlength(msg.label)) + 20 * s, 32 * s))
    pen = ImageDraw.Draw(badge)
    pen.rounded_rectangle((0, 0, badge.width - 1, badge.height - 1), 12 * s, fill=(0, 0, 0, 165))
    pen.text((badge.width / 2, badge.height / 2), msg.label, font=font, fill=(255, 255, 255, 255), anchor="mm")
    if badge.width + 16 * s <= image.width and badge.height + 16 * s <= image.height:
        image.alpha_composite(badge, (8 * s, 8 * s))
    return image


def _extra(msg, max_w, max_h, s):
    """Место под реплай и картинку -> (высота, ширина). Картинку делаем один раз, когда размер подобран."""
    height = width = 0
    if msg.reply:
        name, _, text = msg.reply
        height = REPLY_H * s
        width = min(max_w, 14 * s + _line_width(tokens(f"{name}  {text}"), _font("FiraSans-Bold.ttf", 22 * s)))
    if msg.media is not None:
        w, h = _fit_size(msg.media, max_w, max_h)
        height, width = height + h + 8 * s, max(width, w)
    return height, width


def _draw_reply(draw, x, y, width, reply, s):
    """Тонкая черта, имя и начало текста в одну строку: без плашки и миниатюры."""
    name, color, text = reply
    bold, plain = _font("FiraSans-Bold.ttf", 22 * s), _font("FiraSans-Medium.ttf", 22 * s)
    draw.rounded_rectangle((x, y + 3 * s, x + 4 * s, y + 27 * s), 2 * s, fill=color + (255,))
    left, room = x + 14 * s, width - 14 * s
    head = _fit(name, bold, room * 0.45)            # имя не должно съедать всю строку
    _draw_line(draw, (left, y + 2 * s), head, bold, color + (255,))
    used = _line_width(head, bold) + 10 * s
    _draw_line(draw, (left + used, y + 2 * s), _fit(text, plain, room - used), plain, (185, 190, 200, 255))


def _bubble(img, box, radius, fill, outline, width):
    """Пузырь со сглаженными краями: вдвое крупнее рисуется только он, а не весь стикер."""
    from PIL import Image, ImageDraw
    w, h = box[2] - box[0] + 1, box[3] - box[1] + 1
    tile = Image.new("RGBA", (w * 2, h * 2), outline[:3] + (0,))
    ImageDraw.Draw(tile).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius * 2, fill=fill,
                                           outline=outline, width=width * 2)
    img.alpha_composite(tile.reduce(2), (box[0], box[1]))


def render_sticker(blocks, when=""):
    """Стикер WEBP из блоков (имя, цвет, аватарка, [тексты][, префикс, статус, глубина ответа])."""
    from PIL import Image, ImageDraw
    s = 1                                           # сразу в итоговом размере: в разы быстрее
    W = 512 * s
    single = len(blocks) == 1
    edge, pad, gap = 4 * s, (22 if single else 16) * s, (8 if single else 4) * s
    inner = W - (edge + pad) * 2
    ava = (80 if single else 48) * s
    name_size = 40 if single else 30
    top_pad, head_gap = (16 * s, 10 * s) if single else (10 * s, 4 * s)
    foot, last_foot = (16 * s, 42 * s) if single else (6 * s, 34 * s)
    limit = max(60, MAX_CHARS // sum(len(b[3]) for b in blocks))
    depths = [b[6] if len(b) > 6 else 0 for b in blocks]
    indents = [min(d, MAX_DEPTH) * INDENT * s for d in depths]
    shift = max(indents)
    inner -= shift                                  # место под ветку ответов
    badges = [(tuple(b[4:]) + (None, None))[:2] for b in blocks]
    items = [[t if isinstance(t, Msg) else Msg(t) for t in b[3]] for b in blocks]
    blocks = [(n, c, ph, [t if len(t) <= limit else t[:limit].rstrip() + "…"
                          for t in (m.text.strip() for m in messages)])
              for (n, c, ph, *_), messages in zip(blocks, items)]
    max_h = (290 if sum(map(len, items)) == 1 else 160) * s
    extra_w = inner                                 # ширина, под которую подбираются картинки
    extra = full = [[_extra(m, extra_w, max_h, s) for m in messages] for messages in items]
    headers = [_header(b[0], *badge, inner - ava - 16 * s, name_size, s) for b, badge in zip(blocks, badges)]
    heads = [max(ava, h[4]) + top_pad + head_gap for h in headers]

    def height(wrapped, step):
        total = edge * 2 + gap * (len(wrapped) - 1) + foot * (len(wrapped) - 1) + last_foot
        for head, messages, more in zip(heads, wrapped, extra):
            total += sum(e[0] for e in more)
            total += head + sum(len(m) for m in messages) * step + (len(messages) - 1) * (step // 3)
        return total

    words = [w for b in blocks for t in b[3] for w in t.split()]
    start = _start_size([t for b in blocks for t in b[3]], single)
    for size in range(start, 25 if single else 31, -4):   # уменьшаем, пока не поместится по высоте
        font = _font("FiraSans-Bold.ttf", size * s)
        step = int(size * s * 1.22)
        wrapped = [[wrap(t, font, inner) if t else [] for t in b[3]] for b in blocks]
        whole = all(_line_width(tokens(w), font) <= inner for w in words)
        # сначала ужимаются картинки, а не весь стикер: так текст и имена остаются крупными
        limit_h, extra = max_h, full
        while height(wrapped, step) > 512 * s and limit_h > 110 * s:
            limit_h = max(110 * s, limit_h - 10 * s)
            extra = [[_extra(m, extra_w, limit_h, s) for m in messages] for messages in items]
        if height(wrapped, step) <= 512 * s and (whole or size <= 36):
            break
    else:
        while height(wrapped, step) > (512 if sum(map(len, wrapped)) == 1 else 900) * s:   # несколько сообщений не режем зря
            longest = max((m for b in wrapped for m in b), key=len)
            if len(longest) <= 1:
                break
            longest.pop()
            while longest[-1] and _line_width(longest[-1] + [("…", False)], font) > inner:
                longest[-1].pop()
            if longest[-1][-1:] != [("…", False)]:
                longest[-1].append(("…", False))

    # ширина пузыря по содержимому: от 300 px до всей ширины стикера
    header = ava + 16 * s + max(h[5] for h in headers)
    floor = max(300 * s - (edge + pad) * 2, min(header, inner))
    if sum(len(m) for b in wrapped for m in b) <= sum(len(b[3]) for b in blocks) * 12:
        balanced = [[_balance(t, font, inner, floor, s) if t else [] for t in b[3]] for b in blocks]
        if height(balanced, step) <= height(wrapped, step):
            wrapped = balanced
    widest = max((_line_width(line, font) for b in wrapped for m in b for line in m), default=0)
    widest = max(widest, max(e[1] for more in extra for e in more))
    inner = int(min(inner, max(floor, widest)))
    bw = inner + (edge + pad) * 2 + shift
    x0 = (W - bw) // 2                              # узкий пузырь по центру прозрачного поля

    H = height(wrapped, step)
    img = Image.new("RGBA", (W, H))
    draw = glyphs.draw_on(img)
    top = edge
    for k, ((name, color, photo, _), messages) in enumerate(zip(blocks, wrapped)):
        last = k == len(blocks) - 1
        bh = heads[k] + sum(e[0] for e in extra[k]) + sum(len(m) for m in messages) * step + (len(messages) - 1) * (step // 3) \
            + (last_foot if last else foot)
        box = (x0 + edge + indents[k], top, x0 + bw - edge, top + bh)
        _bubble(img, box, (40 if single else 28) * s, FILL + (255,),
                color + (255,), (6 if single else 4) * s)
        x, y = box[0] + pad, top + top_pad
        if depths[k]:                               # уголок от пузыря, на который ответили
            joint, middle = top - gap - 1, y + ava // 2
            paint = blocks[k - 1][1] + (255,)
            if indents[k] > indents[k - 1]:
                stem = box[0] - INDENT * s // 2
                draw.line((stem, joint, stem, middle, box[0], middle), fill=paint, width=4 * s, joint="curve")
            else:                                   # сдвигать уже некуда: короткая перемычка
                draw.line((box[0] + pad, joint, box[0] + pad, top + 2 * s), fill=paint, width=6 * s)
        img.alpha_composite(_avatar(photo, name, color, ava), (x, y))
        _draw_header(draw, x + ava + 16 * s, y, ava, headers[k], color, badges[k][1], s)
        y = top + heads[k]
        for msg, message in zip(items[k], messages):
            if msg.reply:
                _draw_reply(draw, x, y, inner, msg.reply, s)
                y += REPLY_H * s
            if msg.media is not None:
                picture = _picture(msg, extra_w, limit_h, s)
                img.alpha_composite(picture, (x, y))
                y += picture.height + 8 * s
            for line in message:
                _draw_line(draw, (x, y), line, font, (255, 255, 255, 255))
                y += step
            y += step // 3
        if last:
            if when:
                draw.text((box[2] - pad, box[3] - 14 * s), when, font=_font("FiraSans-Medium.ttf", 28 * s),
                          fill=color + (255,), anchor="rs")
            draw.rounded_rectangle((x, box[3] - 22 * s, x + 64 * s, box[3] - 15 * s), 4 * s, fill=color)
        top += bh + gap

    w, h = 512, H // s
    if h > 512:                                     # очень много авторов: уменьшаем целиком
        w, h = round(512 * 512 / h), 512
    if img.size != (w, h):
        img = img.resize((w, h), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "WEBP", lossless=True, quality=0, method=0)    # без потерь, самый быстрый режим
    if out.tell() > 500 * 1024:                     # лимит Telegram на статичный стикер 512 КБ
        out = io.BytesIO()
        img.save(out, "WEBP", lossless=True, quality=80, method=4)   # сначала сжимаем плотнее
    if out.tell() > 500 * 1024:
        out = io.BytesIO()
        img.save(out, "WEBP", quality=95)
    return out.getvalue()


# ───────────────────────── Telegram: наборы ─────────────────────────

class TelegramStickers:
    def __init__(self, client):
        self.client = client

    async def find(self, prefix):
        """Ищет среди наборов аккаунта уже созданный для этого чата -> (том, short_name) или None."""
        from telethon.tl.functions.messages import GetMyStickersRequest
        found, offset = [], 0
        for _ in range(10):
            result = await self.client(GetMyStickersRequest(offset_id=offset, limit=100))
            for item in result.sets:
                name = item.set.short_name
                if name.startswith(prefix):
                    parts = name[len(prefix):].split("_")
                    if parts[0].isdigit():
                        stamp = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
                        found.append((int(parts[0]), stamp, name))
            if len(result.sets) < 100:
                break
            offset = result.sets[-1].set.id
        return (max(found)[0], max(found)[2]) if found else None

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
        made = await self.client(CreateStickerSetRequest(
            user_id=InputUserSelf(), title=title, short_name=short_name,
            stickers=[InputStickerSetItem(document=document, emoji=STICKER_EMOJI)]))
        soft.mark(made.documents[-1].id)

    async def add(self, short_name, document):
        from telethon.tl.functions.stickers import AddStickerToSetRequest
        from telethon.tl.types import InputStickerSetItem, InputStickerSetShortName
        made = await self.client(AddStickerToSetRequest(
            stickerset=InputStickerSetShortName(short_name),
            sticker=InputStickerSetItem(document=document, emoji=STICKER_EMOJI)))
        soft.mark(made.documents[-1].id)


def _is_error(exc, *codes):
    text = f"{type(exc).__name__} {getattr(exc, 'message', '')} {exc}".upper().replace("_", "")
    return any(c.replace("_", "") in text for c in codes)


async def add_to_pack(api, owner_id, chat_id, name, webp):
    """Добавляет стикер в общий набор чата, создавая набор при необходимости. -> (short_name, создан)."""
    document = await api.upload(webp)
    row = get_pack(owner_id, chat_id)
    if row is None:                                 # запись потеряна: ищем набор на самом аккаунте
        try:
            row = await api.find(f"q{owner_id}_{abs(chat_id)}_")
        except Exception:
            log.warning("Не удалось посмотреть наборы аккаунта", exc_info=True)
    n = 1
    if row:
        n, short_name = row
        try:
            await api.add(short_name, document)
            save_pack(owner_id, chat_id, n, short_name)
            return short_name, False
        except Exception as exc:
            if _is_error(exc, "STICKERS_TOO_MUCH", "STICKERPACK_STICKERS_TOO_MUCH"):
                n += 1                              # набор полон: следующий том
            elif not _is_error(exc, "STICKERSET_INVALID"):
                raise                               # удалён вручную: создаём заново
            log.warning("Набор %s больше не принимает стикеры (%s), создаю новый", short_name, type(exc).__name__)
    title = f"Цитаты · {' '.join(name.split())[:45]}" + (f" · {n}" if n > 1 else "")
    base = f"q{owner_id}_{abs(chat_id)}_{n}"
    for short_name in (base, f"{base}_{int(time.time())}"):
        try:
            await api.create(short_name, title[:64], document)
        except Exception as exc:
            if short_name == base and _is_error(exc, "SHORT_NAME_OCCUPIED", "SHORTNAME_OCCUPIED"):
                try:                                # имя занято нашим же набором: берём его
                    await api.add(short_name, document)
                except Exception as error:
                    if not _is_error(error, "STICKERSET_INVALID"):
                        raise
                    continue
                save_pack(owner_id, chat_id, n, short_name)
                return short_name, False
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


_avatars = {}          # (id, id фото) -> байты: смена аватарки меняет ключ


async def _photo(client, entity):
    photo_id = getattr(getattr(entity, "photo", None), "photo_id", None)
    key = (getattr(entity, "id", None), photo_id)
    if photo_id and key in _avatars:
        return _avatars[key]
    data = await client.download_profile_photo(entity, file=bytes, download_big=False)
    if photo_id and data:
        if len(_avatars) >= 128:
            _avatars.pop(next(iter(_avatars)))
        _avatars[key] = data
    return data


async def _author(client, message):
    """Автор (для пересланных настоящий) -> (id, имя, аватарка, id эмодзи-статуса)."""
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
            photo = await _photo(client, entity)
        except Exception:
            log.debug("Аватарка не получена", exc_info=True)
    if author_id is None:                           # скрытый автор: цвет по имени
        author_id = -sum((i + 1) * ord(c) for i, c in enumerate(name))
    status = getattr(entity, "emoji_status", None)
    return author_id, name, photo, getattr(status, "document_id", None)


def _usable(chat_id, message):
    text = (getattr(message, "raw_text", "") or "").strip()
    return bool(text or media.kind_of(message)) and not text.startswith("/") and not blocked_users.is_blocked(chat_id, message.sender_id)


async def collect(event, count):
    """Сообщения для стикера по порядку. count=None: только то, на которое ответили."""
    reply = await event.get_reply_message()
    if count is None:
        ok = reply is not None and bool((reply.raw_text or "").strip() or media.kind_of(reply))
        return [reply] if ok else []
    count = max(1, min(count, MAX_MESSAGES))
    if reply is not None:                           # от него и вниз
        found = await event.client.get_messages(
            event.chat_id, limit=count + 20, min_id=reply.id - 1, max_id=event.id, reverse=True)
        return [m for m in found if _usable(event.chat_id, m)][:count]
    found = await event.client.get_messages(event.chat_id, limit=count + 20, max_id=event.id)
    return [m for m in found if _usable(event.chat_id, m)][:count][::-1]


async def _build(event, messages):
    client = event.client
    ids = [e.document_id for m in messages for e in extras.custom_entities(m)]
    def key_of(message):
        fwd = getattr(message, "forward", None)
        return (message.sender_id, getattr(fwd, "sender_id", None), getattr(fwd, "from_name", None),
                getattr(message, "from_rank", None), getattr(message, "post_author", None))

    async def load(message):
        author_id, name, photo, status_id = await _author(client, message)
        tag = await extras.author_tag(client, event, message, author_id)
        return author_id, name, photo, tag, status_id

    first = {}
    for message in messages:
        first.setdefault(key_of(message), message)

    def parent_of(message):                         # id сообщения этого чата, на которое ответили
        header = getattr(message, "reply_to", None)
        if getattr(header, "reply_to_peer_id", None):
            return None
        return getattr(header, "reply_to_msg_id", None)

    before = {id(m): getattr(p, "id", None) for p, m in zip(messages, messages[1:])}

    async def replied(message):                     # ответ на соседнее сверху и так виден
        if parent_of(message) is not None and parent_of(message) == before.get(id(message)):
            return None
        return await media.reply_of(client, event.chat_id, message)

    loaded, pictures, found = await asyncio.gather(
        asyncio.gather(*map(load, first.values())),
        asyncio.gather(*(media.media_image(client, m) for m in messages)),
        asyncio.gather(*map(replied, messages)))
    authors = dict(zip(first, loaded))

    ids += [a[4] for a in authors.values() if a[4]]
    quoted = [r[3] for r in found if r and r[3] is not None]
    ids += [e.document_id for m in quoted for e in extras.custom_entities(m)]
    chars = await extras.load_custom(client, ids) if ids else {}
    texts = [extras.replace_custom(m, chars) for m in messages]
    names = [a[1] for a in authors.values()] + [a[3][0] for a in authors.values() if a[3]]
    replies = []
    for reply in found:
        if not reply:
            replies.append(None)
            continue
        author_id, name, text, original = reply
        if original is not None and extras.custom_entities(original):
            if not getattr(original.reply_to, "quote_text", None) and original.raw_text:
                text = " ".join(extras.replace_custom(original, chars).split())[:120]
        replies.append((name, user_color(author_id), text))
    names += [value for r in replies if r for value in (r[0], r[2])]
    extras.load_emoji(texts + names)

    blocks, previous, members = [], None, set()     # members: id сообщений последнего пузыря
    for message, text, picture, reply in zip(messages, texts, pictures, replies):
        author_id, name, photo, tag, status_id = authors[key_of(message)]
        parent = parent_of(message)
        if (author_id, name, tag) != previous:
            linked = parent is not None and parent in members
            depth = blocks[-1][6] + 1 if linked else 0
            blocks.append((name, user_color(author_id), photo, [], tag, chars.get(status_id), depth))
            previous, members = (author_id, name, tag), set()
            if linked:
                reply = None                        # связь показывает линия
        members.add(getattr(message, "id", None))
        kind = media.kind_of(message)
        if kind and picture is None and not text.strip():
            text = media.describe(message)          # картинка не скачалась: хотя бы подпись
        blocks[-1][3].append(Msg(text, picture, "GIF" if kind == "gif" else "",
                                 rounded=kind in ("gif", "photo"), reply=reply))
    date = getattr(messages[-1], "date", None)
    when = date.astimezone().strftime("%H:%M") if date else ""
    return await asyncio.get_running_loop().run_in_executor(None, render_sticker, blocks, when)


async def handle_q(event):
    try:
        number = event.pattern_match.group(1)
        messages = await collect(event, int(number) if number else None)
        if not messages:
            await _say(event, "Ответь командой /q на сообщение с текстом, фото, стикером или GIF, или напиши /q3 для нескольких.")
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
            if not soft.is_new(reply.id, chat_id):      # стикер в старых цветах
                webp = soft.recolor_webp(webp, soft.old_state(reply.id, chat_id))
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
