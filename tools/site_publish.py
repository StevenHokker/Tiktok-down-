# -*- coding: utf-8 -*-
"""Сайт с древами: сам пересобирается при изменении браков/родни и пушится в git."""
import asyncio
import hashlib
import threading
import time
from pathlib import Path

from administration.bot_logging import get_logger

log = get_logger("site_publish")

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
    from fun_commands import marriage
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
        from fun_commands import avatars
        h.update(b"avatars" + avatars.fingerprint().encode())
    except Exception:
        pass
    from internals.theme import get_theme
    if get_theme():
        h.update(b"theme%d-music" % get_theme())
    return h.hexdigest()


def _build_pages():
    from fun_commands import marriage
    from fun_commands.family_image import build_html
    pages = {}
    with marriage.session() as db:
        chats = [r[0] for r in db.execute("SELECT DISTINCT chat_id FROM people")]
        for chat in chats:
            theme = marriage.normalize_tree_theme(marriage.DEFAULT_TREE_THEME)
            common = marriage.collect_chat_family(db, chat, theme=theme)
            if not common:
                continue
            base = f"c/{chat_slug(chat)}/"
            pages[base + "index.html"] = build_html(common, sound_base=SITE_URL or None)
            for pid in common["people"]:
                graph = marriage.collect_family(db, chat, pid, theme=theme)
                if graph:
                    pages[base + f"u{pid}.html"] = build_html(graph, sound_base=SITE_URL or None)
    return pages


def _sync_assets(site):
    """Кладёт звуки в <сайт>/assets/ (страницы ссылаются на них, а не вшивают base64).

    Устаревшие треки убираем, чтобы они не лежали в репозитории зря."""
    from fun_commands.tree_pages import ASSETS, ASSET_FILES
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
    from fun_commands import family_html
    wanted = family_html.site_assets()          # общие CSS и JS страниц (TREE_SITE_V1)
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
