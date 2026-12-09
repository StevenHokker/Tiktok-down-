# -*- coding: utf-8 -*-
"""Сокращатель ссылок на древо: только для ответов /семья и /родословная.

Один файл, положи его в папку проекта (рядом с main.py).

  python tree_shortener.py            подключить к боту (в main.py добавятся 3 строки, копия main.py.bak_shorten)
  python tree_shortener.py --remove   отключить (строки убираются из main.py)

Как работает: перехватывает отправку сообщений. Если сообщение начинается с «🌳» и в нём есть
ссылка на сайт с древами (SITE_URL или GitHub Pages), ссылка заменяется короткой
(clck.ru, затем is.gd, затем TinyURL). Остальные сообщения и ссылки не трогаются. Если сервисы не
ответили, уходит обычная длинная ссылка. Выключатель в config.py: SHORTEN_TREE_LINKS = False.

Важно: полный адрес страницы древа при сокращении узнаёт сторонний сервис.
"""
import asyncio
import re
import shutil
import sys
import urllib.parse
from pathlib import Path

MARK = "# TREE_SHORTENER"
BLOCK = (
    MARK + "\n"
    "from tree_shortener import install as _install_tree_shortener\n"
    "_install_tree_shortener(client)\n"
)

TIMEOUT = 8
CACHE_LIMIT = 200
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
TRAIL = ".,;:!?)]}»…"

# (имя, шаблон запроса); {url} подставляется закодированным.
PROVIDERS = (
    ("clck.ru", "https://clck.ru/--?url={url}"),
    ("is.gd", "https://is.gd/create.php?format=simple&url={url}"),
    ("tinyurl", "https://tinyurl.com/api-create.php?url={url}"),
)

_cache = {}


# ───────────────────────── сокращение ─────────────────────────

def _log():
    try:
        from administration.bot_logging import get_logger
        return get_logger("tree_shortener")
    except Exception:
        import logging
        return logging.getLogger("tree_shortener")


def _config(name, default):
    try:
        import config
    except Exception:
        return default
    return getattr(config, name, default)


def shorten_sync(url, providers=PROVIDERS, get=None):
    """Короткая ссылка или None, если ни один сервис не ответил."""
    if get is None:
        import requests
        get = requests.get
    quoted = urllib.parse.quote(url, safe="")
    for name, template in providers:
        try:
            resp = get(template.format(url=quoted), timeout=TIMEOUT)
            short = (resp.text or "").strip()
            if resp.status_code == 200 and re.fullmatch(r"https?://\S+", short):
                return short
            _log().warning("%s: код %s", name, resp.status_code)
        except Exception as e:
            _log().warning("%s: %s", name, type(e).__name__)
    return None


async def shorten_cached(url):
    if url in _cache:
        return _cache[url]
    short = await asyncio.to_thread(shorten_sync, url)
    if short:
        if len(_cache) >= CACHE_LIMIT:
            _cache.pop(next(iter(_cache)))
        _cache[url] = short
    return short


# ───────────────────────── какие ссылки трогать ─────────────────────────

def tree_hosts():
    """Адреса сайта с древами: SITE_URL, PAGES_BASE_URL и база GitHub Pages."""
    hosts = set()
    for key in ("SITE_URL", "PAGES_BASE_URL"):
        value = _config(key, "")
        if value:
            hosts.add(urllib.parse.urlparse(value).netloc.lower())
    try:
        from publishing import github_pages
        if github_pages.enabled():
            hosts.add(urllib.parse.urlparse(github_pages.base_url()).netloc.lower())
    except Exception:
        pass
    return {h for h in hosts if h}


def find_tree_urls(text):
    """Ссылки на древо в тексте ответа (только если он начинается с «🌳»)."""
    if not isinstance(text, str) or not text.lstrip().startswith("🌳"):
        return []
    hosts = tree_hosts()
    found = []
    for m in URL_RE.finditer(text):
        url = m.group(0).rstrip(TRAIL)
        host = urllib.parse.urlparse(url).netloc.lower()
        if (not hosts or host in hosts) and url not in found:
            found.append(url)
    return found


async def shorten_text(text):
    """Текст ответа с короткими ссылками (или без изменений)."""
    if not _config("SHORTEN_TREE_LINKS", True):
        return text
    for url in find_tree_urls(text):
        short = await shorten_cached(url)
        if short:
            text = text.replace(url, short)
    return text


# ───────────────────────── подключение к боту ─────────────────────────

def install(client):
    """Оборачивает send_message и send_human_message клиента."""
    for name in ("send_message", "send_human_message"):
        orig = getattr(client, name, None)
        if orig is None or getattr(orig, "_tree_shortener", False):
            continue

        def make(orig):
            async def wrapper(*args, **kwargs):
                try:
                    if "message" in kwargs:
                        if isinstance(kwargs["message"], str):
                            kwargs["message"] = await shorten_text(kwargs["message"])
                    elif len(args) > 1 and isinstance(args[1], str):
                        args = (args[0], await shorten_text(args[1])) + tuple(args[2:])
                except Exception:
                    _log().warning("Сокращение ссылки не удалось", exc_info=True)
                return await orig(*args, **kwargs)
            wrapper._tree_shortener = True
            return wrapper

        setattr(client, name, make(orig))
    _log().info("Сокращатель ссылок на древо подключён")


# ───────────────────────── подключение к main.py ─────────────────────────

def patch_main(path="main.py", remove=False):
    p = Path(path)
    if not p.is_file():
        return "не нашёл %s: запускай из папки проекта" % path
    s = p.read_text(encoding="utf-8").replace("\r\n", "\n")

    if remove:
        if MARK not in s:
            return "в main.py сокращателя нет, нечего убирать"
        shutil.copy2(p, str(p) + ".bak_shorten")
        p.write_text(s.replace("\n" + BLOCK, "", 1), encoding="utf-8")
        return "готово: сокращатель отключён"

    if MARK in s:
        return "уже подключено"
    for anchor, before in (("\n_guard_sends(client)\n", False), ("\n\nasync def main():", True)):
        if s.count(anchor) == 1:
            if before:
                new = s.replace(anchor, "\n" + BLOCK + anchor, 1)
            else:
                new = s.replace(anchor, anchor + "\n" + BLOCK, 1)
            shutil.copy2(p, str(p) + ".bak_shorten")
            p.write_text(new, encoding="utf-8")
            return "готово: сокращатель подключён (копия: main.py.bak_shorten), перезапусти бота"
    return "не нашёл, куда вставить в main.py: ничего не менял"


if __name__ == "__main__":
    print(patch_main(remove="--remove" in sys.argv[1:]))
