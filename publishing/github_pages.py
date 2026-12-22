# -*- coding: utf-8 -*-
"""Публикация древа на GitHub Pages и автоматическое обновление страниц.

Как это работает
  • Страница древа собирается так же, как раньше (family_image.build_html), но звуки лежат не внутри
    файла, а отдельно в <сайт>/assets/: страница весит ~60 КБ вместо ~930 КБ и открывается в обычном
    браузере телефона (в Safari и Chrome), а не во встроенном просмотрщике файлов, где нет JavaScript.
  • Каждый чат получает свой адрес: <сайт>/t/<код чата>/. Код считается из PAGES_SECRET (HMAC), поэтому
    адрес нельзя угадать. Личное древо /семья лежит глубже: <сайт>/t/<код чата>/<код участника>/.
  • Страницы, которые хоть раз запрашивали, запоминаются в таблице tree_pages. Фоновая задача раз в
    PAGES_REFRESH_SEC секунд пересобирает данные и, если семья изменилась (новый брак, усыновление,
    развод, сирота…), заливает новую версию в репозиторий. Менять обработчики команд для этого не нужно.

Настройки (config.py): GITHUB_TOKEN, GITHUB_REPO («владелец/репозиторий»), PAGES_SECRET; необязательно
GITHUB_BRANCH (по умолчанию gh-pages), PAGES_BASE_URL (свой домен), PAGES_REFRESH_SEC (по умолчанию 30).
Первичная настройка репозитория: python -m publishing.setup_pages
"""

import asyncio
import base64
import hashlib
import hmac
import json
import threading
import time
from pathlib import Path
from urllib.parse import quote

from administration.bot_logging import get_logger

log = get_logger("tree_pages")

API = "https://api.github.com"
ASSETS = Path(__file__).resolve().parent.parent / "tree_site" / "assets"
ASSET_FILES = ("hymn_to_zagreus.mp3", "click.mp3", "santa_claus.mp3", "sleigh.mp3",
              "rumble.mp3")
DEFAULT_BRANCH = "gh-pages"
DEFAULT_REFRESH = 30            # сек между проверками изменений
PERSONAL_TTL = 30 * 86400       # личные страницы, которые не запрашивали дольше, перестают обновляться
HTTP_TIMEOUT = 40

_LOCK = threading.Lock()        # запись в репозиторий идёт строго по одной (иначе конфликты коммитов)
_assets_done = False


class PagesError(Exception):
    """Не удалось опубликовать страницу (текст можно показывать в логе, токена в нём нет)."""


# ───────────────────────── настройки ─────────────────────────

def _cfg(name, default=None):
    try:
        import config
    except ImportError:                                   # pragma: no cover
        return default
    value = getattr(config, name, default)
    return default if value in (None, "") else value


def settings():
    return {
        "token": str(_cfg("GITHUB_TOKEN", "") or ""),
        "repo": str(_cfg("GITHUB_REPO", "") or "").strip("/"),
        "branch": str(_cfg("GITHUB_BRANCH", DEFAULT_BRANCH)),
        "secret": str(_cfg("PAGES_SECRET", "") or ""),
        "base": str(_cfg("PAGES_BASE_URL", "") or "").rstrip("/"),
        "refresh": int(_cfg("PAGES_REFRESH_SEC", DEFAULT_REFRESH)),
    }


def enabled(s=None):
    s = s or settings()
    return bool(s["token"] and s["repo"] and "/" in s["repo"] and s["secret"])


def base_url(s=None):
    """Адрес сайта без «/» в конце."""
    s = s or settings()
    if s["base"]:
        return s["base"].rstrip("/")
    owner, name = s["repo"].split("/", 1)
    if name.lower() == owner.lower() + ".github.io":
        return "https://%s.github.io" % owner
    return "https://%s.github.io/%s" % (owner, name)


# ───────────────────────── адреса страниц ─────────────────────────

def _digest(secret, kind, value, n):
    return hmac.new(secret.encode("utf-8"), ("%s:%s" % (kind, value)).encode("utf-8"),
                    hashlib.sha256).hexdigest()[:n]


def page_path(chat_id, key, s=None):
    """Папка страницы в репозитории: t/<код чата>/ или t/<код чата>/<код участника>/."""
    s = s or settings()
    path = "t/%s/" % _digest(s["secret"], "chat", chat_id, 20)
    if key != "chat":
        path += "%s/" % _digest(s["secret"], "page", "%s:%s" % (chat_id, key), 12)
    return path


def page_url(chat_id, key, s=None):
    s = s or settings()
    return "%s/%s" % (base_url(s), page_path(chat_id, key, s))


# ───────────────────────── GitHub ─────────────────────────

def _headers(token):
    return {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "family-tree-bot",
    }


def _blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def put_file(path, data, message, s=None):
    """Создаёт или обновляет файл в ветке сайта. True — записано, False — такое содержимое уже лежит."""
    import requests

    s = s or settings()
    url = "%s/repos/%s/contents/%s" % (API, s["repo"], quote(path))
    headers = _headers(s["token"])
    want = _blob_sha(data)
    with _LOCK:
        for attempt in range(4):
            try:
                got = requests.get(url, headers=headers, params={"ref": s["branch"]}, timeout=HTTP_TIMEOUT)
            except requests.RequestException as e:
                raise PagesError("GitHub недоступен: %s" % type(e).__name__)
            sha = None
            if got.status_code == 200:
                info = got.json()
                sha = info.get("sha") if isinstance(info, dict) else None
                if sha == want:
                    return False
            elif got.status_code != 404:
                raise PagesError("GitHub %s при чтении %s" % (got.status_code, path))

            body = {"message": message, "branch": s["branch"],
                    "content": base64.b64encode(data).decode("ascii")}
            if sha:
                body["sha"] = sha
            try:
                put = requests.put(url, headers=headers, json=body, timeout=HTTP_TIMEOUT * 2)
            except requests.RequestException as e:
                raise PagesError("GitHub недоступен: %s" % type(e).__name__)
            if put.status_code in (200, 201):
                return True
            if put.status_code in (409, 422) and attempt < 3:      # кто-то успел закоммитить: пробуем ещё
                time.sleep(1.5 * (attempt + 1))
                continue
            hint = ""
            if put.status_code == 404:
                hint = " (нет репозитория или ветки %s: запусти python -m publishing.setup_pages)" % s["branch"]
            elif put.status_code in (401, 403):
                hint = " (проверь GITHUB_TOKEN: нужен доступ Contents: write к репозиторию)"
            raise PagesError("GitHub %s при записи %s%s" % (put.status_code, path, hint))
    return False                                                    # pragma: no cover


def ensure_assets(s=None):
    """Один раз за запуск заливает звуки в <сайт>/assets/ (если файл не менялся, коммита нет)."""
    global _assets_done
    if _assets_done:
        return
    s = s or settings()
    for name in ASSET_FILES:
        try:
            data = (ASSETS / name).read_bytes()
        except OSError:
            continue
        put_file("assets/" + name, data, "assets: " + name, s)
    from tree_site.page import site_assets
    for name, text in site_assets().items():      # общие CSS и JS страниц (TREE_SITE_V1)
        put_file("assets/" + name, text.encode("utf-8"), "assets: " + name, s)
    _assets_done = True


# ───────────────────────── отпечаток данных ─────────────────────────

def _norm(x):
    if isinstance(x, dict):
        return {str(k): _norm(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_norm(v) for v in x]
    if isinstance(x, (set, frozenset)):
        return sorted((_norm(v) for v in x), key=repr)
    if x is None or isinstance(x, (str, int, float, bool)):
        return x
    return repr(x)


_site_ver = None


def _site_version():
    """Версия общих CSS/JS страницы: сменился скрипт (например, обучение) — страницы нужно перезалить."""
    global _site_ver
    if _site_ver is None:
        try:
            from tree_site.page import site_assets
            _site_ver = hashlib.sha1("|".join(sorted(site_assets())).encode("utf-8")).hexdigest()[:8]
        except Exception:
            _site_ver = ""
    return _site_ver


def fingerprint(graph):
    """Короткий хеш данных древа: меняется только когда меняется семья."""
    text = json.dumps(_norm(graph), sort_keys=True, ensure_ascii=False)
    try:                                   # сменилась аватарка — страницу нужно перезалить
        from fun_commands.stats import avatars
        text += "|avatars:" + avatars.fingerprint()
    except Exception:
        pass
    from internals.theme import get_theme     # сменили тему — страницу нужно перезалить
    if get_theme():
        text += "|theme:%d|v4" % get_theme()
        if get_theme() == 1:
            from tree_site import xmas
            text += "|xmas:" + xmas.version()
    text += "|site:" + _site_version()
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


# ───────────────────────── реестр страниц (таблица в marriage.db) ─────────────────────────

def _marriage():
    from fun_commands.family import marriage
    return marriage


def _init(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS tree_pages (
            chat_id INTEGER NOT NULL,
            key TEXT NOT NULL,
            user_id INTEGER,
            fp TEXT NOT NULL DEFAULT '',
            updated INTEGER NOT NULL DEFAULT 0,
            touched INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, key)
        )
    """)


def _remember(chat_id, key, user_id, fp, touch):
    now = int(time.time())
    with _marriage().session() as db:
        _init(db)
        db.execute(
            "INSERT INTO tree_pages (chat_id, key, user_id, fp, updated, touched) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id, key) DO UPDATE SET fp=excluded.fp, updated=excluded.updated"
            + (", touched=excluded.touched" if touch else ""),
            (chat_id, key, user_id, fp, now, now))


def _registered():
    now = int(time.time())
    with _marriage().session() as db:
        _init(db)
        db.execute("DELETE FROM tree_pages WHERE key != 'chat' AND touched < ?", (now - PERSONAL_TTL,))
        return [(r["chat_id"], r["key"], r["user_id"], r["fp"])
                for r in db.execute("SELECT chat_id, key, user_id, fp FROM tree_pages")]


def forget_chat(chat_id):
    with _marriage().session() as db:
        _init(db)
        db.execute("DELETE FROM tree_pages WHERE chat_id=?", (chat_id,))


# ───────────────────────── публикация ─────────────────────────

def collect(chat_id, key, user_id):
    """Свежие данные древа для страницы (None, если показывать пока нечего)."""
    marriage = _marriage()
    with marriage.session() as db:
        if key == "chat":
            return marriage.collect_chat_family(db, chat_id)
        return marriage.collect_family(db, chat_id, user_id)


def publish(chat_id, key, user_id=None, graph=None, touch=True):
    """Собирает страницу и заливает её на сайт. Возвращает адрес. Синхронная: вызывать из потока."""
    s = settings()
    if not enabled(s):
        raise PagesError("публикация не настроена (GITHUB_TOKEN, GITHUB_REPO, PAGES_SECRET)")
    graph = graph or collect(chat_id, key, user_id)
    if not graph:
        raise PagesError("в чате пока нет семей для древа")
    from tree_site.image import build_html
    page = build_html(graph, sound_base=base_url(s))
    ensure_assets(s)
    path = page_path(chat_id, key, s)
    changed = put_file(path + "index.html", page.encode("utf-8"), "tree: %s" % path.rstrip("/"), s)
    fp = fingerprint(graph)
    _remember(chat_id, key, user_id, fp, touch)
    if changed:
        log.info("Страница древа обновлена: %s", path)
    return page_url(chat_id, key, s) + "?v=" + fp[:8]


def refresh_all():
    """Обновляет все запомненные страницы, у которых изменились данные. Возвращает число обновлённых."""
    if not enabled():
        return 0
    done = 0
    for chat_id, key, user_id, old in _registered():
        graph = collect(chat_id, key, user_id)
        if not graph or fingerprint(graph) == old:
            continue
        publish(chat_id, key, user_id, graph, touch=False)
        done += 1
        time.sleep(1)                         # не частим с коммитами
    return done


async def autoupdate_loop():
    loop = asyncio.get_running_loop()
    delay = 0
    while True:
        await asyncio.sleep(delay)
        wait = max(10, settings()["refresh"])
        try:
            done = await loop.run_in_executor(None, refresh_all)
            if done:
                log.info("Автообновление: страниц обновлено %d", done)
            delay = wait
        except PagesError as e:
            log.warning("Автообновление страниц: %s", e)
            delay = min(900, max(delay, wait) * 2)       # при сбоях сети/GitHub реже
        except Exception:
            log.warning("Автообновление страниц упало", exc_info=True)
            delay = min(900, max(delay, wait) * 2)


def start_autoupdate():
    """Запускает фоновое обновление (вызывать из работающего цикла событий). None, если публикация не настроена."""
    if not enabled():
        log.info("GitHub Pages не настроен: древо уходит файлом")
        return None
    log.info("GitHub Pages: %s, автообновление каждые %s с", base_url(), max(10, settings()["refresh"]))
    return asyncio.get_running_loop().create_task(autoupdate_loop())
