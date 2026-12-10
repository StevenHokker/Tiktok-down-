#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Автобэкап: раз в 12 часов кладёт в auto_backups/ zip с данными и кодом бота.

Хранится только самый свежий архив: после каждого нового бэкапа все старые удаляются.
Старые удаляются лишь когда новый архив готов и прошёл проверку целостности.

  python auto_backup.py          сделать один бэкап сейчас
  python auto_backup.py --watch  работать в цикле, бэкап раз в 12 часов

В боте запускается из main.py через start_auto_backup().
Базы (в том числе файл сессии Telegram) копируются через sqlite3 backup API,
поэтому архив получается целым, даже если бот в этот момент пишет в базу.
Не входят: .git, логи, downloads, кэши, временные файлы.
"""
import argparse
import asyncio
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP_DIR = ROOT / "auto_backups"
PREFIX = "autobackup_"
INTERVAL_H = 12          # как часто делать бэкап
KEEP = 1                 # сколько последних архивов хранить (1 - только самый свежий)
RETRY_S = 600            # пауза после неудачной попытки
MAX_FILE = 50 * 1024 * 1024   # файлы крупнее этого в архив не берём

SKIP_DIRS = {".git", "__pycache__", "auto_backups", "downloads", "logs",
             "node_modules", ".cache", ".venv", "venv"}
SKIP_SUFFIX = (".pyc", ".pyo", ".log", ".jsonl", ".part", ".ytdl", ".temp", ".tmp",
               "-wal", "-shm", "-journal")
SKIP_PREFIXES = ("config.py", "cookies")   # секреты и их копии (config.py.bak и т.п.)
SQLITE_MAGIC = b"SQLite format 3\x00"

try:
    from administration.bot_logging import get_logger
    log = get_logger("auto_backup")
except ImportError:          # запуск отдельным скриптом
    log = logging.getLogger("auto_backup")

_task = None


def _is_sqlite(path):
    try:
        with open(path, "rb") as f:
            return f.read(16) == SQLITE_MAGIC
    except OSError:
        return False


def _snapshot(src, dst):
    """Целостная копия sqlite-файла; если не вышло - обычная копия."""
    try:
        s = sqlite3.connect(str(src), timeout=10)
        try:
            d = sqlite3.connect(str(dst))
            try:
                s.backup(d)
            finally:
                d.close()
        finally:
            s.close()
    except sqlite3.Error:
        shutil.copyfile(src, dst)


def _files():
    for cur, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs
                   if d not in SKIP_DIRS and not os.path.islink(os.path.join(cur, d))]
        for f in files:
            p = Path(cur) / f
            if f.startswith(SKIP_PREFIXES) or f.endswith(".session") or ".session-" in f:
                continue
            if f.endswith(SKIP_SUFFIX) or p.is_symlink():
                continue
            try:
                if p.stat().st_size > MAX_FILE:
                    continue
            except OSError:
                continue
            yield p


def list_backups():
    if not BACKUP_DIR.is_dir():
        return []
    return sorted(BACKUP_DIR.glob(f"{PREFIX}*.zip"), key=lambda p: p.stat().st_mtime)


def _verify(path, expected):
    """None, если архив цел и в нём все файлы; иначе короткое описание проблемы."""
    try:
        with zipfile.ZipFile(path) as zf:
            if zf.testzip() is not None:
                return "ошибка CRC"
            if len(zf.namelist()) != expected:
                return "не хватает файлов"
    except (OSError, zipfile.BadZipFile) as error:
        return str(error)
    return None


def make_backup():
    """Делает один бэкап, чистит старые. Возвращает путь к архиву."""
    BACKUP_DIR.mkdir(exist_ok=True)
    for stale in BACKUP_DIR.glob(".*.tmp"):      # хвосты прерванных попыток
        stale.unlink(missing_ok=True)

    name = f"{PREFIX}{time.strftime('%Y%m%d_%H%M%S')}.zip"
    final = BACKUP_DIR / name
    part = BACKUP_DIR / f".{name}.tmp"
    count = 0
    try:
        with tempfile.TemporaryDirectory(dir=BACKUP_DIR) as tmp, \
                zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in _files():
                src = p
                if _is_sqlite(p):
                    src = Path(tmp) / f"{count}.snap"
                    _snapshot(p, src)
                try:
                    zf.write(src, p.relative_to(ROOT).as_posix())
                    count += 1
                except OSError as error:
                    log.warning("Бэкап: пропущен %s: %s", p.name, error)
        os.replace(part, final)
    finally:
        part.unlink(missing_ok=True)

    # Старые бэкапы удаляем только после проверки нового: битый архив не должен
    # стоить нам последней рабочей копии.
    problem = _verify(final, count)
    if problem:
        final.unlink(missing_ok=True)
        raise RuntimeError(f"новый бэкап не прошёл проверку ({problem}), старые сохранены")
    for old in list_backups()[:-KEEP]:
        old.unlink(missing_ok=True)

    log.info("Бэкап готов: %s (%d файлов, %.1f МБ)",
             final.name, count, final.stat().st_size / 1048576)
    return final


def seconds_until_due():
    """Сколько ждать до следующего бэкапа (0 - пора делать)."""
    found = list_backups()
    if not found:
        return 0
    return max(0, found[-1].stat().st_mtime + INTERVAL_H * 3600 - time.time())


async def _loop():
    while True:
        wait = seconds_until_due()
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            await asyncio.to_thread(make_backup)
        except Exception:
            log.exception("Автобэкап не удался, повтор через %d мин", RETRY_S // 60)
            await asyncio.sleep(RETRY_S)


def start_auto_backup():
    """Запускает фоновый автобэкап (один раз). Вызывать из работающего event loop."""
    global _task
    if _task is not None and not _task.done():
        return
    _task = asyncio.get_running_loop().create_task(_loop())
    log.info("Автобэкап включён: раз в %d ч, хранится архивов: %d", INTERVAL_H, KEEP)


def main():
    ap = argparse.ArgumentParser(description="Автобэкап бота")
    ap.add_argument("--watch", action="store_true",
                    help=f"работать в цикле, бэкап раз в {INTERVAL_H} ч")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    if not args.watch:
        make_backup()
        return
    try:
        asyncio.run(_loop())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
