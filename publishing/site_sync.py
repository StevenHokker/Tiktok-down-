# -*- coding: utf-8 -*-
"""Сайт с древами: сам пересобирается при изменении браков/родни и пушится в git."""
import asyncio
import hashlib
import threading
import time
from pathlib import Path

from administration.bot_logging import get_logger

log = get_logger("site_sync")

try:
    import config
except ImportError:
    config = None

SITE_DIR = getattr(config, "SITE_DIR", "~/site")
SITE_URL = getattr(config, "SITE_URL", "").rstrip("/")
SITE_SALT = getattr(config, "SITE_SALT", "family-tree")
PUBLISH_SITE = getattr(config, "PUBLISH_SITE", True)
POLL_SECONDS = 60
QUIET_SECONDS = 8
TABLES = ("people", "marriages", "parents", "parent_kinds", "marriage_history",
          "orphans", "shelter", "user_prefs")

_lock = threading.Lock()
_state = {"fp": None}
_task = None


def chat_slug(chat_id):
    return hashlib.sha256(f"{SITE_SALT}:{chat_id}".encode()).hexdigest()[:10]


def tree_url(chat_id, user_id=None):
    if not SITE_URL:
        return ""
    name = "" if user_id is None else f"u{user_id}.html"
    return f"{SITE_URL}/c/{chat_slug(chat_id)}/{name}"


def _fingerprint():
    from fun_commands.family import marriage
    h = hashlib.sha256()
    with marriage.session() as db:
        for t in TABLES:
            try:
                rows = db.execute(f"SELECT * FROM {t} ORDER BY 1, 2, 3").fetchall()
            except Exception:
                continue
            h.update(t.encode())
            h.update(repr([tuple(r) for r in rows]).encode())
    try:                                   # новая или сменившаяся аватарка тоже пересобирает сайт
        from fun_commands.stats import avatars
        h.update(b"avatars" + avatars.fingerprint().encode())
    except Exception:
        pass
    from internals.theme import get_theme
    if get_theme():
        h.update(b"theme%d-v4" % get_theme())
        if get_theme() == 1:
            from tree_site import xmas
            h.update(b"xmas" + xmas.version().encode())
    return h.hexdigest()


_page_cache = {}       # {путь: (отпечаток графа, html)}: не пересчитываем раскладку, если семья не менялась


def _html(path, graph):
    from tree_site.image import build_html
    from publishing.github_pages import fingerprint
    key = fingerprint(graph) + "|" + SITE_URL
    hit = _page_cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    page = build_html(graph, sound_base=SITE_URL or None)
    _page_cache[path] = (key, page)
    return page


def _build_pages():
    from fun_commands.family import marriage
    pages = {}
    with marriage.session() as db:
        chats = [r[0] for r in db.execute("SELECT DISTINCT chat_id FROM people")]
        for chat in chats:
            theme = marriage.normalize_tree_theme(marriage.DEFAULT_TREE_THEME)
            common = marriage.collect_chat_family(db, chat, theme=theme)
            if not common:
                continue
            base = f"c/{chat_slug(chat)}/"
            try:                                   # DYNASTY_V1: лёгкие страницы династий для кнопки «Моя семья»
                dyn = marriage.collect_dynasties(db, chat, theme=theme) or {"map": {}, "pages": {}}
            except Exception:
                log.warning("Династии чата не собраны", exc_info=True)
                dyn = {"map": {}, "pages": {}}
            common["dyn"] = dyn["map"]
            pages[base + "index.html"] = _html(base + "index.html", common)
            for pid in common["people"]:
                graph = marriage.collect_family(db, chat, pid, theme=theme)
                if graph:
                    graph["dyn"] = dyn["map"]
                    pages[base + f"u{pid}.html"] = _html(base + f"u{pid}.html", graph)
            for name, graph in dyn["pages"].items():
                pages[base + name + ".html"] = _html(base + name + ".html", graph)
    for old in [k for k in _page_cache if k not in pages]:
        del _page_cache[old]
    return pages


def _sync_assets(site):
    """Кладёт звуки в <сайт>/assets/ (страницы ссылаются на них, а не вшивают base64).

    Устаревшие треки убираем, чтобы они не лежали в репозитории зря."""
    from publishing.github_pages import ASSETS, ASSET_FILES
    out = site / "assets"
    out.mkdir(parents=True, exist_ok=True)
    for name in ASSET_FILES:
        try:
            data = (ASSETS / name).read_bytes()
        except OSError:
            log.warning("Нет файла звука %s: страницы будут без него", name)
            continue
        path = out / name
        if not (path.is_file() and path.read_bytes() == data):
            path.write_bytes(data)
    for old in out.glob("*.mp3"):
        if old.name not in ASSET_FILES:
            old.unlink()
    from tree_site.page import site_assets
    wanted = site_assets()          # общие CSS и JS страниц (TREE_SITE_V1)
    for name, text in wanted.items():
        path = out / name
        data = text.encode("utf-8")
        if not (path.is_file() and path.read_bytes() == data):
            path.write_bytes(data)
    for old in out.glob("tree-*"):
        if old.name not in wanted:
            old.unlink()


def _git(site, *args):
    import subprocess
    return subprocess.run(["git", "-C", str(site), *args],
                          capture_output=True, text=True, timeout=180)


def _needs_push(site):
    """Есть коммиты, которых нет в origin/main (или origin/main ещё ни разу не пушили)."""
    if _git(site, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        return False                               # коммитов ещё нет
    ahead = _git(site, "rev-list", "--count", "origin/main..HEAD")
    if ahead.returncode != 0:
        return True                                # origin/main нет: первый push
    return ahead.stdout.strip() not in ("", "0")


# та же пустая заглушка, которую кладёт в корень publishing/setup_pages.py
STUB = "<!doctype html><meta charset=utf-8><title>·</title>".encode("utf-8")
_KEEP_ROOT = {"index.html", "404.html"}
_TREE_MARK = ("ftsnd", 'id="wrap"')           # по этим меткам узнаём страницу древа, а не чужой файл


def _is_tree_page(path):
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return any(mark in text for mark in _TREE_MARK)


def sweep_site(site, pages, assets):
    """Удаляет с сайта всё устаревшее: старую музыку, старые стили, страницы, которых бот больше не ведёт.

    Папки c/ и t/ и assets/ принадлежат боту, остальное трогаем только если это явно страница древа
    или mp3. Возвращает список удалённых файлов (пути от корня сайта)."""
    removed = []
    keep = set(pages) | {"assets/" + name for name in assets}
    for path in sorted(site.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(site).as_posix()
        if rel.startswith(".git/") or rel in keep:
            continue
        top = rel.split("/", 1)[0]
        name = path.name
        if top in ("c", "t"):
            stale = True                                      # любая лишняя страница или ресурс в папках бота
        elif top == "assets":
            stale = name.endswith(".mp3") or name.startswith("tree-")
        elif rel == "index.html":
            if path.read_bytes() != STUB and _is_tree_page(path):
                path.write_bytes(STUB)                       # старое древо в корне: заменяем заглушкой
                removed.append(rel)
            continue
        else:
            stale = name.endswith(".mp3") or (name.endswith(".html") and rel not in _KEEP_ROOT
                                              and _is_tree_page(path))
        if stale:
            path.unlink()
            removed.append(rel)
    for folder in sorted((p for p in site.rglob("*") if p.is_dir() and ".git" not in p.parts),
                         key=lambda p: len(p.parts), reverse=True):
        try:
            folder.rmdir()                                    # пустые папки (старые чаты) тоже убираем
        except OSError:
            pass
    return removed


def sync_site():
    with _lock:
        try:
            fp = _fingerprint()
            pages = _build_pages()
            site = Path(SITE_DIR).expanduser()
            if not (site / ".git").is_dir():
                log.warning("Сайт не обновлён: %s не git-репозиторий", site)
                return False
            if SITE_URL:
                _sync_assets(site)
            root = site / "c"
            for rel, text in pages.items():
                path = site / rel
                data = text.encode("utf-8")
                if path.is_file() and path.read_bytes() == data:
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            keep = {site / rel for rel in pages}
            if root.is_dir():
                for old in root.rglob("*.html"):
                    if old not in keep:
                        old.unlink()
            if SITE_URL and pages:                  # при пустой сборке (сбой базы) ничего не чистим
                from publishing.github_pages import ASSET_FILES
                from tree_site.page import site_assets
                removed = sweep_site(site, set(pages), set(ASSET_FILES) | set(site_assets()))
                if removed:
                    log.info("С сайта убрано устаревшего: %d (%s)", len(removed), ", ".join(removed[:5]))
            (site / ".nojekyll").touch()
            _git(site, "add", "-A")
            if _git(site, "diff", "--cached", "--quiet").returncode != 0:
                done = _git(site, "commit", "-m", "tree " + time.strftime("%Y-%m-%d %H:%M"))
                if done.returncode != 0:
                    log.warning("git commit: %s", (done.stderr or done.stdout).strip()[:300])
                    return False
            if _needs_push(site):                  # и свежий коммит, и недопушенный после сбоя
                pushed = _git(site, "push", "origin", "main")
                if pushed.returncode != 0:
                    log.warning("git push не удался: %s",
                                (pushed.stderr or pushed.stdout).strip()[:300])
                    return False
                log.info("Сайт обновлён: страниц %d", len(pages))
                _git(site, "gc", "--auto", "--quiet")      # старые версии не копятся в .git
            _state["fp"] = fp
            return True
        except Exception:
            log.warning("Сборка сайта не удалась", exc_info=True)
            return False


async def _loop():
    loop = asyncio.get_running_loop()
    while True:
        try:
            fp = await loop.run_in_executor(None, _fingerprint)
            if fp != _state["fp"]:
                await asyncio.sleep(QUIET_SECONDS)
                await loop.run_in_executor(None, sync_site)
        except Exception:
            log.warning("Слежение за сайтом: ошибка", exc_info=True)
        await asyncio.sleep(POLL_SECONDS)


def start_site_sync():
    global _task
    if not PUBLISH_SITE:
        return
    if _task is not None and not _task.done():
        return
    _task = asyncio.get_running_loop().create_task(_loop())
    log.info("Автообновление сайта включено")
