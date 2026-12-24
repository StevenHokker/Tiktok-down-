"""Перевод уже созданных стикеров /q в палитру «Ночной город» и перекраска наборов.

Старые стикеры не фильтруются: пиксели старых цветов заменяются на новые, картинки внутри остаются.
"""
import asyncio
import colorsys
import io
import re
from contextlib import closing

from PIL import Image, ImageEnhance, ImageFilter

from administration.bot_logging import get_logger

log = get_logger("qsticker")

# цвета, которыми стикеры рисовались раньше
OLD_PALETTE = ((255, 92, 122), (255, 159, 67), (254, 211, 48), (46, 213, 115), (0, 210, 211),
               (72, 156, 255), (146, 112, 255), (232, 98, 255), (163, 230, 53), (255, 121, 198))
OLD_TAGS = {"owner": (178, 140, 255), "admin": (84, 214, 110), "member": (168, 176, 188)}
WHITE, GRAY = (255, 255, 255), (185, 190, 200)
_tasks = set()


def _old_color(i):
    if i < len(OLD_PALETTE):
        return OLD_PALETTE[i]
    value = 1.0 - 0.12 * ((i // 25) % 3)
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb((i * 0.61803398875) % 1.0, 0.6, value))


def _restore(image, state):
    """Приблизительно снимает прошлую перекраску: 1 первая, 2 «сумерки», 0 без перекраски."""
    if state == 1:
        return ImageEnhance.Color(ImageEnhance.Brightness(image).enhance(1 / 0.86)).enhance(1 / 0.65)
    if state == 2:
        h, s, v = image.convert("HSV").split()
        return Image.merge("HSV", (h, s.point(lambda x: round(x / 0.55)),
                                   v.point(lambda x: round(x / 0.76)))).convert("RGB")
    return image


def _near(a, b, limit):
    return abs(a[0] - b[0]) <= limit and abs(a[1] - b[1]) <= limit and abs(a[2] - b[2]) <= limit


def _palette(count, limit):
    """Какие старые цвета есть на стикере -> (переходы «старый -> новый», цвета старого фона)."""
    from fun_commands.stickers import qsticker as q

    def present(color):
        return sum(n for c, n in count.items() if _near(c, color, limit)) >= 60

    with closing(q._connect()) as conn:
        top = conn.execute("SELECT COALESCE(MAX(idx), 0) FROM colors").fetchone()[0]
    segments, backgrounds = [], []
    for i in range(max(top + 1, len(OLD_PALETTE))):
        old = _old_color(i)
        if not present(old):
            continue
        fill, new = tuple(int(c * 0.28) for c in old), q.color_by_index(i)
        backgrounds.append(fill)
        segments += [(fill, old, q.FILL, new), (fill, WHITE, q.FILL, WHITE), (fill, GRAY, q.FILL, GRAY)]
    for role, old in OLD_TAGS.items():
        pill = tuple(int(c * 0.22) for c in old)
        if present(pill):
            new = q.TAG_COLORS[role]
            backgrounds.append(pill)
            segments.append((pill, old, q.pill_color(new), new))
    return segments, backgrounds


def _map(color, segments, limit):
    """-> (новый цвет, это чистый цвет рамки или имени) либо None."""
    best = None
    for a, b, na, nb in segments:
        d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        length = d[0] * d[0] + d[1] * d[1] + d[2] * d[2] or 1
        t = ((color[0] - a[0]) * d[0] + (color[1] - a[1]) * d[1] + (color[2] - a[2]) * d[2]) / length
        accent = b not in (WHITE, GRAY)
        # уменьшенные стикеры дают на краях цвета чуть ярче исходного: продлеваем переход
        high = 1.25 if accent else 1.0
        t = 0.0 if t < 0 else high if t > high else t
        miss = max(abs(color[k] - a[k] - t * d[k]) for k in range(3))
        if miss <= limit and (best is None or miss < best[0]):
            new = tuple(min(255, max(0, round(na[k] + t * (nb[k] - na[k])))) for k in range(3))
            best = miss, new, accent and t >= 0.93
    return best and best[1:]


def recolor_webp(data, state=0):
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    alpha = image.getchannel("A")
    rgb = _restore(image.convert("RGB"), state)
    pixels, opacity = list(rgb.getdata()), list(alpha.getdata())
    count = {}
    for color, a in zip(pixels, opacity):
        if a:
            count[color] = count.get(color, 0) + 1
    limit = 9 if state else 3               # после снятия перекраски цвета чуть неточные
    segments, backgrounds = _palette(count, limit)
    table = {color: _map(color, segments, limit) for color in count}
    # переходы букв и рамок лежат вплотную к фону; так картинки внутри стикера не задеваются
    ground = {c for c in count if any(_near(c, b, limit) for b in backgrounds)}
    mask = Image.new("L", image.size)
    mask.putdata([255 if c in ground else 0 for c in pixels])
    close = list(mask.filter(ImageFilter.MaxFilter(5)).getdata())
    out = [found[0] if (found := table.get(c)) and (found[1] or near) else c for c, near in zip(pixels, close)]
    rgb.putdata(out)
    rgb.putalpha(alpha)
    buffer = io.BytesIO()
    rgb.save(buffer, "WEBP", lossless=True)
    if buffer.tell() > 500 * 1024:
        buffer = io.BytesIO()
        rgb.save(buffer, "WEBP", quality=95)
    return buffer.getvalue()


def _db():
    from fun_commands.stickers import qsticker as q
    conn = q._connect()
    for table in ("soft", "dim", "night"):      # первая перекраска, «сумерки», «ночной город»
        conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (chat_id INTEGER, item INTEGER, PRIMARY KEY (chat_id, item))")
    return conn


def _has(table, item, chat_id):
    with closing(_db()) as conn:
        return conn.execute(f"SELECT 1 FROM {table} WHERE chat_id=? AND item=?", (chat_id, item)).fetchone() is not None


def mark(item, chat_id=0):
    """chat_id=0: документ в наборе, иначе сообщение со стикером в чате."""
    with closing(_db()) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO night VALUES (?, ?)", (chat_id, item))


def is_new(item, chat_id=0):
    return _has("night", item, chat_id)


def old_state(item, chat_id=0):
    return 2 if _has("dim", item, chat_id) else 1 if _has("soft", item, chat_id) else 0


async def _call(client, request):
    """Запрос, который пережидает ограничение Telegram."""
    while True:
        try:
            return await client(request)
        except Exception as exc:
            wait = getattr(exc, "seconds", None)
            if type(exc).__name__ != "FloodWaitError" or not wait:
                raise
            await asyncio.sleep(wait + 1)


def _input(document):
    from telethon.tl.types import InputDocument
    return InputDocument(document.id, document.access_hash, document.file_reference)


async def _replace(client, api, document):
    from telethon.tl.functions.stickers import ReplaceStickerRequest
    from telethon.tl.types import InputStickerSetItem
    data = await client.download_media(document, file=bytes)
    webp = await asyncio.get_running_loop().run_in_executor(None, recolor_webp, data, old_state(document.id))
    new = await api.upload(webp)
    emoji = next((a.alt for a in document.attributes if getattr(a, "alt", None)), "💬")
    item = InputStickerSetItem(document=new, emoji=emoji)
    result = await _call(client, ReplaceStickerRequest(sticker=_input(document), new_sticker=item))
    return new, result


async def _keep_place(client, result, known, place):
    """Возвращает заменённый стикер на прежнее место, если Telegram его сдвинул."""
    from telethon.tl.functions.stickers import ChangeStickerPositionRequest
    for position, document in enumerate(result.documents):
        if document.id not in known and position != place:
            await _call(client, ChangeStickerPositionRequest(sticker=_input(document), position=place))


async def repaint(client):
    from telethon.tl.functions.messages import GetMyStickersRequest, GetStickerSetRequest
    from telethon.tl.types import InputStickerSetShortName
    from fun_commands.stickers import qsticker as q
    me = (await client.get_me()).id
    if is_new(me, chat_id=1):                      # этот аккаунт уже перекрашен
        return
    api = q.TelegramStickers(client)
    pattern = re.compile(rf"^q{me}_(\d+)_\d+(_\d+)?$")
    names, offset = [], 0
    while True:
        page = await client(GetMyStickersRequest(offset_id=offset, limit=100))
        names += [s.set.short_name for s in page.sets if pattern.match(s.set.short_name)]
        if len(page.sets) < 100:
            break
        offset = page.sets[-1].set.id
    done = failed = 0
    for name in names:
        chat = int(pattern.match(name).group(1))
        lock = q._locks.setdefault(-chat, asyncio.Lock())     # не мешаем /qq этого чата
        async with lock:
            try:
                found = await client(GetStickerSetRequest(InputStickerSetShortName(name), hash=0))
            except Exception:
                log.warning("Набор %s не открылся", name, exc_info=True)
                failed += 1
                continue
            known = {d.id for d in found.documents}
            for place, document in enumerate(found.documents):
                if document.mime_type != "image/webp" or is_new(document.id):
                    continue
                for attempt in range(3):
                    try:
                        new, result = await _replace(client, api, document)
                        break
                    except Exception as exc:
                        wait = getattr(exc, "seconds", None)
                        if wait and attempt < 2:
                            await asyncio.sleep(wait + 1)
                            continue
                        log.warning("Стикер из %s не перекрашен", name, exc_info=True)
                        result = None
                        failed += 1
                        break
                if result is not None:
                    current = {d.id for d in result.documents}
                    for item in (current - known) | {new.id}:
                        mark(item)
                    done += 1
                    try:
                        await _keep_place(client, result, known, place)
                    except Exception:
                        log.warning("Порядок в %s не восстановлен", name, exc_info=True)
                        failed += 1
                    known |= current
                await asyncio.sleep(3)              # чтобы Telegram не ограничил аккаунт
    if not failed:
        mark(me, chat_id=1)
    log.info("Перекраска: наборов %d, стикеров %d, ошибок %d", len(names), done, failed)
    if done or failed:
        tail = f"\nОшибок: {failed}, подробности в журнале." if failed else ""
        await client.send_message("me", f"🌃 Наборов: {len(names)}, перекрашено стикеров: {done}.{tail}")


def start_repaint(client):
    async def run():
        try:
            await repaint(client)
        except Exception:
            log.warning("Перекраска наборов не выполнена", exc_info=True)

    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
