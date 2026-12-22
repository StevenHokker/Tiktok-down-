# -*- coding: utf-8 -*-
"""Автобэкап проекта.

Два уровня: «data» (базы и json, часто) и «full» (весь проект, раз в сутки).
Базы sqlite снимаются безопасно (backup API) и проверяются PRAGMA integrity_check;
при находке порчи старые архивы не удаляются. Архивы лежат вне папки бота, в
TikBot_backups (на памяти телефона, без доступа к ней в домашней папке), копии в
«Избранное» Telegram (полный раз в сутки). config.py, cookies и сессия
в архив не попадают.

  python tools/auto_backup.py            полный бэкап сейчас
  python tools/auto_backup.py --data     только данные
  python tools/auto_backup.py --list     список архивов
  python tools/auto_backup.py --restore latest-full|latest-data|ИМЯ [--yes]
"""
import asyncio
import os
import re
import shutil
import signal
import sqlite3
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools import maintenance as M  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OLD_DIR_NAME = "auto_backups"       # здесь архивы лежали раньше, внутри бота
KINDS = ("data", "full")
INTERVAL_H = {"data": 4, "full": 24}
KEEP = {"data": 6, "full": 7}
MAX_FILE = 50 * 1024 * 1024
RETRY_S = 900
NAME_RE = re.compile(r"^autobackup_(?:(data|full)_)?(\d{8})_(\d{6})\.zip$")
BAK_RE = re.compile(r"\.(bak|backup|orig|old)(\d+|[._-].*)?$", re.I)
SKIP_DIRS = {".git", "__pycache__", "venv", ".venv", "node_modules", "auto_backups",
             "downloads", "logs", ".trash", "tmp",
             "emoji_png"}                   # набор эмодзи не меняется, в архивах не нужен
SKIP_DIR_PREFIXES = ("backup_patch_", ".human_", ".snap_")
SKIP_FILE_PREFIXES = ("config.py", "cookies")
SKIP_SUFFIXES = (".session", ".session-journal", ".pyc", ".lock", ".pid")
DB_SUFFIXES = (".db", ".sqlite", ".sqlite3")
_TELEGRAM_KEEP = 3


def _log():
    try:
        from administration.bot_logging import get_logger
        return get_logger("backup")
    except Exception:
        import logging
        return logging.getLogger("backup")


def _cfg(name, default):
    return M.config_value(ROOT, name, default)


def _interval(kind):
    return float(_cfg("BACKUP_DATA_HOURS" if kind == "data" else "BACKUP_FULL_HOURS", INTERVAL_H[kind]))


def _keep(kind):
    return int(_cfg("BACKUP_KEEP_DATA" if kind == "data" else "BACKUP_KEEP_FULL", KEEP[kind]))


# ───────── архивы ─────────

def parse_name(name):
    m = NAME_RE.match(name)
    if not m:
        return None
    kind = m.group(1) or "full"  # старые архивы без вида считаем полными
    ts = time.mktime(time.strptime(m.group(2) + m.group(3), "%Y%m%d%H%M%S"))
    return kind, ts


def list_backups(kind=None):
    out = []
    if BACKUP_DIR.is_dir():
        for p in BACKUP_DIR.iterdir():
            info = parse_name(p.name)
            if info and (kind is None or info[0] == kind):
                out.append((info[1], info[0], p))
    return [(k, p) for _, k, p in sorted(out, key=lambda t: (t[0], t[2].name))]


def last_ts(kind):
    """Время последнего бэкапа; полный закрывает и «данные»."""
    kinds = ("data", "full") if kind == "data" else ("full",)
    times = [parse_name(p.name)[1] for k, p in list_backups() if k in kinds]
    return max(times) if times else 0.0


def seconds_until_due(kind=None):
    waits = []
    for k in ((kind,) if kind else KINDS):
        last = last_ts(k)
        waits.append(0 if not last else max(0, last + _interval(k) * 3600 - time.time()))
    return min(waits)


def due_kind():
    """Какой бэкап нужен сейчас (None, если никакой)."""
    for k in ("full", "data"):
        if seconds_until_due(k) == 0:
            return k
    return None


def _is_sqlite(path):
    try:
        with open(path, "rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def _files(kind):
    for dirpath, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(SKIP_DIR_PREFIXES)]
        for n in names:
            low = n.lower()
            if low.startswith(SKIP_FILE_PREFIXES) or low.endswith(SKIP_SUFFIXES) or BAK_RE.search(n):
                continue
            p = Path(dirpath) / n
            if kind == "data":
                rel = p.relative_to(ROOT).parts
                if not (low.endswith(DB_SUFFIXES) or (low.endswith(".json") and "assets" not in rel)):
                    continue
            yield p


def _snapshot(src, dst):
    """Согласованная копия базы. None — ок, иначе описание проблемы."""
    try:
        with sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=10) as s, \
                sqlite3.connect(dst) as d:
            s.backup(d)
        return None
    except sqlite3.Error as e:
        shutil.copyfile(src, dst)
        return f"копия без backup API ({e})"


def _check_db(path):
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10) as c:
            pragma = "integrity_check" if os.path.getsize(path) < 32 << 20 else "quick_check"
            row = c.execute(f"PRAGMA {pragma}").fetchone()
        return None if row and row[0] == "ok" else f"{row[0] if row else '?'}"
    except sqlite3.Error as e:
        return str(e)


def _verify(path, expected):
    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            if bad:
                return f"ошибка CRC в {bad}"
            if len(zf.namelist()) != expected:
                return f"файлов {len(zf.namelist())} вместо {expected}"
    except (zipfile.BadZipFile, OSError) as e:
        return str(e)
    return None


def _cleanup_stale():
    if not BACKUP_DIR.is_dir():
        return
    for p in BACKUP_DIR.iterdir():
        stale = p.name.startswith(".snap_") or (p.name.startswith("tmp") and p.is_dir()) \
            or (p.name.startswith(".") and p.name.endswith(".tmp"))
        if stale and time.time() - p.stat().st_mtime > 300:
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)


def _external_dir():
    """Папка архивов вне бота: уже существующая TikBot_backups, иначе будет создана."""
    home = Path.home()
    custom = _cfg("BACKUP_EXTERNAL_DIR", "")
    bases = [] if custom == "off" else [home / "storage" / "shared", Path("/sdcard")]
    bases = [b for b in bases if b.is_dir() and os.access(b, os.W_OK)] + [home]
    if custom and custom != "off" and Path(custom).is_dir() and os.access(custom, os.W_OK):
        return Path(custom) / "TikBot_backups"
    existing = [b / "TikBot_backups" for b in bases if (b / "TikBot_backups").is_dir()]
    return existing[0] if existing else bases[0] / "TikBot_backups"


BACKUP_DIR = _external_dir()


def _move_old_archives():
    """Переносит архивы, оставшиеся в папке бота."""
    old = ROOT / OLD_DIR_NAME
    if not old.is_dir() or old.resolve() == BACKUP_DIR.resolve():
        return
    for p in old.iterdir():
        if parse_name(p.name):
            try:
                # copyfile: память телефона не даёт переносить права файла
                shutil.move(str(p), str(BACKUP_DIR / p.name), copy_function=shutil.copyfile)
            except OSError:
                _log().warning("Не удалось перенести %s", p.name, exc_info=True)


def _prepare_dir():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    _move_old_archives()


def _prune(kind, keep, protect):
    items = [p for k, p in list_backups(kind)]
    for old in items[:-keep] if keep > 0 else []:
        if old.name not in protect:
            old.unlink(missing_ok=True)


def make_backup(kind="full"):
    """Делает архив вида kind, проверяет его и чистит старые. Возвращает путь."""
    if kind not in KINDS:
        raise ValueError(kind)
    with M.lock(ROOT, wait=180):
        _prepare_dir()
        _cleanup_stale()
        stamp = time.strftime("%Y%m%d_%H%M%S")
        final = BACKUP_DIR / f"autobackup_{kind}_{stamp}.zip"
        tmp = BACKUP_DIR / f".{final.name}.tmp"
        problems, skipped, count = [], [], 0
        snapdir = Path(tempfile.mkdtemp(prefix=".snap_"))         # не на памяти телефона
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
                for i, src in enumerate(_files(kind)):
                    rel = src.relative_to(ROOT).as_posix()
                    try:
                        if _is_sqlite(src):
                            snap = snapdir / f"{i}.db"
                            warn = _snapshot(src, snap)
                            if warn:
                                problems.append(f"{rel}: {warn}")
                            bad = _check_db(snap)
                            if bad:
                                problems.append(f"{rel}: база повреждена ({bad[:80]})")
                            zf.write(snap, rel)
                        else:
                            size = src.stat().st_size
                            if size > MAX_FILE:
                                skipped.append(f"{rel} ({M.fmt_size(size)})")
                                continue
                            if src.suffix.lower() in DB_SUFFIXES and size:
                                problems.append(f"{rel}: файл базы без заголовка sqlite")
                            zf.write(src, rel)
                        count += 1
                    except OSError as e:
                        skipped.append(f"{rel} ({e.__class__.__name__})")
            err = _verify(tmp, count)
            if err:
                raise RuntimeError(f"архив не прошёл проверку: {err}")
            os.replace(tmp, final)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        finally:
            shutil.rmtree(snapdir, ignore_errors=True)

        state = M.load_state(ROOT)
        good = dict(state.get("last_good") or {})
        protect = {v for v in good.values() if v}
        if problems:
            _log().warning("Бэкап %s: найдены проблемы: %s", final.name, "; ".join(problems[:5]))
        else:
            good[kind] = final.name
            protect.add(final.name)
        _prune(kind, _keep(kind) + (3 if problems else 0), protect)
        M.update_state(ROOT, "last_good", **good)
        M.update_state(ROOT, "backup", **{kind: {
            "name": final.name, "ts": time.time(), "size": final.stat().st_size,
            "files": count, "problems": problems[:10], "skipped": skipped[:10]}})
        M.update_state(ROOT, "external", dir=str(BACKUP_DIR), error=None, ts=time.time())
        return final


# ───────── Telegram ─────────

async def send_to_telegram(client, path, kind):
    """Кладёт архив в «Избранное», хранит там последние 3. Возвращает None или текст ошибки."""
    if client is None or not _cfg("BACKUP_TELEGRAM", True):
        return None
    try:
        if path.stat().st_size > 1900 * 1024 * 1024:
            return "архив больше лимита Telegram"
        info = parse_name(path.name)
        when = time.strftime("%d.%m %H:%M", time.localtime(info[1]))
        msg = await client.send_file(
            "me", str(path),
            caption=f"💾 Автобэкап ({'полный' if kind == 'full' else 'данные'}) · {when} · "
                    f"{M.fmt_size(path.stat().st_size)}")
        ids = list((M.load_state(ROOT).get("telegram") or {}).get("ids") or []) + [msg.id]
        if len(ids) > _TELEGRAM_KEEP:
            try:
                await client.delete_messages("me", ids[:-_TELEGRAM_KEEP])
            except Exception:
                _log().warning("Не удалось удалить старые копии в Избранном", exc_info=True)
            ids = ids[-_TELEGRAM_KEEP:]
        M.update_state(ROOT, "telegram", ids=ids, ts=time.time(), error=None, name=path.name)
        return None
    except Exception as e:
        _log().warning("Копия в Избранное не отправлена", exc_info=True)
        M.update_state(ROOT, "telegram", error=f"{type(e).__name__}: {e}"[:200])
        return str(e)


async def run_backup(kind="full", client=None, send=None):
    """Бэкап в потоке + копия в Telegram (для полного по умолчанию). Возвращает (путь, ошибка_tg)."""
    path = await asyncio.to_thread(make_backup, kind)
    tg_err = None
    if send or (send is None and kind == "full"):
        tg_err = await send_to_telegram(client, path, kind)
    return path, tg_err


async def _loop(client):
    await asyncio.sleep(60)
    while True:
        try:
            kind = due_kind()
            if kind:
                path, _ = await run_backup(kind, client)
                _log().info("Автобэкап (%s) готов: %s", kind, path.name)
            await asyncio.sleep(max(60, min(seconds_until_due(), 3600)))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            _log().exception("Автобэкап не удался")
            M.update_state(ROOT, "last_error", ts=time.time(), text=f"{type(e).__name__}: {e}"[:200])
            await asyncio.sleep(RETRY_S)


def _install_sigterm(loop):
    """Перед остановкой бота (kill/pkill) — быстрый бэкап данных."""
    def handler():
        try:
            if time.time() - last_ts("data") > 600:
                make_backup("data")
        except Exception:
            _log().warning("Бэкап при остановке не удался", exc_info=True)
        finally:
            loop.remove_signal_handler(signal.SIGTERM)
            os.kill(os.getpid(), signal.SIGTERM)
    try:
        loop.add_signal_handler(signal.SIGTERM, handler)
    except (NotImplementedError, RuntimeError, ValueError):
        pass


def start_auto_backup(client=None):
    """Запускает фоновый автобэкап в цикле событий бота."""
    try:
        _prepare_dir()                  # сразу при старте: создать папку и забрать старые архивы
    except OSError:
        _log().warning("Папка бэкапов %s недоступна", BACKUP_DIR, exc_info=True)
    loop = asyncio.get_event_loop()
    task = loop.create_task(_loop(client))
    _install_sigterm(loop)
    return task


# ───────── восстановление ─────────

def restore(which, yes=False):
    items = list_backups()
    if which in ("latest-full", "latest-data"):
        pool = [p for k, p in items if k == which.split("-")[1]]
        path = pool[-1] if pool else None
    else:
        path = next((p for k, p in items if p.name == which or p.stem == which), None)
    if path is None:
        print("Архив не найден. Список: python tools/auto_backup.py --list")
        return 1
    err = _verify(path, len(zipfile.ZipFile(path).namelist()))
    if err:
        print("Архив повреждён:", err)
        return 1
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        if any(n.startswith("/") or ".." in Path(n).parts for n in names):
            print("Небезопасные пути в архиве")
            return 1
        print(f"{path.name}: {len(names)} файлов")
        if not yes:
            print("Остановите бота и добавьте --yes. Заменяемые файлы уйдут в .trash/")
            return 0
        trash = ROOT / ".trash" / time.strftime("%Y%m%d-%H%M%S")
        for n in names:
            dst = ROOT / n
            if dst.exists():
                (trash / n).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(dst, trash / n)
            dst.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(n) as s, open(dst, "wb") as d:
                shutil.copyfileobj(s, d)
    print("Готово. Заменённые файлы лежат в", trash)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--list" in argv:
        for k, p in list_backups():
            print(f"{k:<5} {p.name}  {M.fmt_size(p.stat().st_size)}")
        return 0
    if "--restore" in argv:
        i = argv.index("--restore")
        return restore(argv[i + 1] if i + 1 < len(argv) else "latest-full", "--yes" in argv)
    kind = "data" if "--data" in argv else "full"
    path = make_backup(kind)
    print(f"Готово: {path.name} ({M.fmt_size(path.stat().st_size)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
