# -*- coding: utf-8 -*-
"""Аватарки участников древа.

Фото профиля берётся из Telegram (Telethon), обрезается до квадрата, ужимается до маленького JPEG и
кладётся в SQLite-кэш (internals/avatars.sqlite3, он уже в .gitignore). Страница древа читает только
кэш: сборка страниц ничего не качает и не зависит от сети.

  • data_uri / load(ids)       — готовые data:-ссылки для карточек (пусто, если фото нет);
  • fingerprint()              — хеш кэша: меняется, когда у кого-то сменилось фото (сайт пересоберётся);
  • start_avatar_refresher(c)  — фоновая задача: раз в несколько минут докачивает недостающие
                                 и устаревшие фото (скачивает только тех, кто в древе).

Любая ошибка здесь гасится: без фото в кружочке просто остаются инициалы.
"""
import asyncio
import base64
import hashlib
import io
import sqlite3
import time
from pathlib import Path

from administration.bot_logging import get_logger

log = get_logger("avatars")

DB_FILE = Path(__file__).resolve().parent.parent.parent / "internals" / "avatars.sqlite3"

SIZE = 384                     # сторона квадрата в кэше: портрет на карточке статистики 330×372
PAGE_SIZE = 128                # в страницу древа кладём копию поменьше: кружок там 42 px
PAGE_QUALITY = 75
QUALITY = 82                   # качество JPEG
CACHE_VERSION = 3              # поднять при смене размера/качества: все фото перекачаются
FOUND_TTL = 24 * 3600          # у кого фото есть — перепроверяем раз в сутки
MISSING_TTL = 6 * 3600         # у кого фото нет или скрыто — раз в 6 часов
ERROR_TTL = 30 * 60            # сбой скачивания — повтор через полчаса
CHECK_INTERVAL = 5 * 60        # как часто фон просматривает список людей
PAUSE = 1.5                    # пауза между скачиваниями, чтобы не ловить FloodWait
MAX_PER_PASS = 40              # не больше стольких скачиваний за один проход
MAX_BYTES = 64 * 1024          # страховка: фото больше этого не кладём в кэш

_task = None
_thumbs = {}                   # (отпечаток фото, размер) -> уменьшенная копия: считаем один раз


# ───────────────────────── кэш ─────────────────────────

def _connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_FILE), timeout=10, check_same_thread=False)
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS avatars (
            user_id INTEGER PRIMARY KEY,
            photo BLOB,
            sha TEXT NOT NULL DEFAULT '',
            checked_at INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'none'
        )
    """)
    if conn.execute("PRAGMA user_version").fetchone()[0] < CACHE_VERSION:
        # старые фото остаются на экране, пока фон не заменит их на чёткие
        conn.execute("UPDATE avatars SET checked_at=0")
        conn.execute("PRAGMA user_version=%d" % CACHE_VERSION)
        conn.commit()
    return conn


def _uri(blob):
    return "data:image/jpeg;base64," + base64.b64encode(bytes(blob)).decode("ascii")


def _shrink(blob, size):
    """Уменьшенная копия JPEG. Не вышло или фото и так не больше — отдаём как есть.

    Сайт читает одни и те же фото для каждой страницы, поэтому результат запоминается."""
    key = (hashlib.sha1(blob).digest(), size)
    hit = _thumbs.get(key)
    if hit is not None:
        return hit
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(blob))
        if im.width <= size:
            return blob
        im.draft("RGB", (size, size))
        buf = io.BytesIO()
        im.convert("RGB").resize((size, size), Image.LANCZOS).save(buf, "JPEG", quality=PAGE_QUALITY, optimize=True)
    except Exception:
        return blob
    if len(_thumbs) >= 4000:
        _thumbs.clear()
    _thumbs[key] = buf.getvalue()
    return _thumbs[key]


def load(user_ids, size=None):
    """{user_id: data-ссылка} для тех, у кого есть фото. Ошибки кэша → пустой словарь."""
    ids = sorted({int(u) for u in user_ids if str(u).lstrip("-").isdigit()})
    if not ids:
        return {}
    out = {}
    try:
        conn = _connect()
        try:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                for uid, blob in conn.execute(
                        "SELECT user_id, photo FROM avatars WHERE photo IS NOT NULL AND user_id IN (%s)" % marks,
                        chunk):
                    if blob:
                        out[uid] = _uri(_shrink(blob, size) if size else blob)
        finally:
            conn.close()
    except Exception:
        log.warning("Не удалось прочитать кэш аватарок", exc_info=True)
        return {}
    return out


def data_uri(user_id):
    return load([user_id]).get(int(user_id), "")


def fingerprint():
    """Хеш всех фото в кэше: сайт пересобирается, когда появляется или меняется чья-то аватарка."""
    try:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT user_id, sha FROM avatars WHERE photo IS NOT NULL ORDER BY user_id").fetchall()
        finally:
            conn.close()
    except Exception:
        return ""
    return hashlib.sha256(repr(rows).encode()).hexdigest()[:16]


def _save(conn, user_id, photo, status):
    sha = hashlib.sha1(photo).hexdigest()[:12] if photo else ""
    conn.execute(
        "INSERT INTO avatars (user_id, photo, sha, checked_at, status) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET photo=excluded.photo, sha=excluded.sha, "
        "checked_at=excluded.checked_at, status=excluded.status",
        (user_id, photo, sha, int(time.time()), status))


def _touch_error(conn, user_id):
    """Сбой: старое фото (если было) оставляем, время проверки обновляем."""
    now = int(time.time())
    cur = conn.execute("UPDATE avatars SET checked_at=?, status='error' WHERE user_id=?", (now, user_id))
    if not cur.rowcount:
        conn.execute("INSERT INTO avatars (user_id, photo, sha, checked_at, status) VALUES (?, NULL, '', ?, 'error')",
                     (user_id, now))


def _stale(conn, user_ids):
    """Кого пора (пере)скачать: нет записи или вышел срок."""
    now = int(time.time())
    have = {}
    ids = sorted(set(user_ids))
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        marks = ",".join("?" * len(chunk))
        for uid, ts, st in conn.execute(
                "SELECT user_id, checked_at, status FROM avatars WHERE user_id IN (%s)" % marks, chunk):
            have[uid] = (ts, st)
    ttl = {"ok": FOUND_TTL, "none": MISSING_TTL, "error": ERROR_TTL}
    return [u for u in ids if u not in have or now - have[u][0] >= ttl.get(have[u][1], MISSING_TTL)]


# ───────────────────────── обработка картинки ─────────────────────────

def process(raw):
    """Сырые байты фото → квадратный JPEG SIZE×SIZE. None, если картинку не разобрать."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return None
    try:
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im = ImageOps.fit(im, (SIZE, SIZE), method=Image.LANCZOS, centering=(0.5, 0.4))
        for q in (QUALITY, 70, 60, 50):
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=q, optimize=True, progressive=False)
            if buf.tell() <= MAX_BYTES:
                return buf.getvalue()
        return None
    except Exception:
        return None


# ───────────────────────── скачивание из Telegram ─────────────────────────

def known_user_ids():
    """Все люди, которые есть в древах (синхронно: вызывать из потока)."""
    from fun_commands.family import marriage
    ids = set()
    with marriage.session() as db:
        for sql in ("SELECT user_id FROM people",
                    "SELECT user_a FROM marriages", "SELECT user_b FROM marriages",
                    "SELECT child_id FROM parents", "SELECT parent_id FROM parents"):
            try:
                ids.update(int(r[0]) for r in db.execute(sql))
            except Exception:
                continue
    return ids


async def refresh_users(client, user_ids, limit=MAX_PER_PASS):
    """Докачивает фото тем, у кого его нет или оно устарело. Возвращает, сколько записей обновлено."""
    loop = asyncio.get_running_loop()
    conn = await loop.run_in_executor(None, _connect)
    done = 0
    try:
        todo = (await loop.run_in_executor(None, _stale, conn, user_ids))[:limit]
        for uid in todo:
            try:
                raw = await client.download_profile_photo(uid, file=bytes, download_big=True)
            except Exception as e:
                name = type(e).__name__
                if name == "FloodWaitError":
                    wait = min(int(getattr(e, "seconds", 30) or 30), 120)
                    log.warning("Аватарки: FloodWait %s с, продолжу позже", wait)
                    await asyncio.sleep(wait)
                    break
                log.info("Аватарка %s не получена (%s)", uid, name)
                _touch_error(conn, uid)
                conn.commit()
                continue
            if raw:
                small = await loop.run_in_executor(None, process, bytes(raw))
                if small:
                    _save(conn, uid, small, "ok")
                    done += 1
                else:
                    _touch_error(conn, uid)
            else:
                _save(conn, uid, None, "none")      # фото нет или скрыто настройками приватности
            conn.commit()
            await asyncio.sleep(PAUSE)
    finally:
        conn.close()
    return done


async def _loop(client):
    loop = asyncio.get_running_loop()
    await asyncio.sleep(20)                       # даём боту спокойно запуститься
    while True:
        try:
            ids = await loop.run_in_executor(None, known_user_ids)
            if ids:
                n = await refresh_users(client, ids)
                if n:
                    log.info("Аватарки: обновлено %d", n)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Фоновое обновление аватарок: ошибка", exc_info=True)
        await asyncio.sleep(CHECK_INTERVAL)


def start_avatar_refresher(client):
    """Запускает фоновое обновление (вызывать из работающего цикла событий)."""
    global _task
    if _task is not None and not _task.done():
        return _task
    _task = asyncio.get_running_loop().create_task(_loop(client))
    log.info("Аватарки участников древа: фоновое обновление включено")
    return _task
