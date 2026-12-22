# -*- coding: utf-8 -*-
"""Автозапуск мусоросборника из бота: проходы по расписанию, обслуживание баз, статистика."""
import asyncio
import os
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools import maintenance as M  # noqa: E402
from tools import trash_collector as tc  # noqa: E402

ROOT = M.ROOT
INTERVAL_MIN = 150
DB_EVERY_DAYS = 7
AUDIT_DB = "administration/command_audit.db"
SKIP = {".git", "auto_backups", ".trash", "venv", ".venv", "node_modules", "downloads", "logs"}


def _log():
    try:
        from administration.bot_logging import get_logger
        return get_logger("trash")
    except Exception:
        import logging
        return logging.getLogger("trash")


def _cfg(name, default):
    return M.config_value(ROOT, name, default)


def db_maintenance(root=None):
    """Раз в неделю: сжатие WAL, чистка старых записей аудита, VACUUM при >20% пустых страниц."""
    root = Path(root or ROOT)
    res = {"checked": 0, "vacuumed": 0, "saved": 0, "pruned": 0, "errors": 0}
    audit_days = int(_cfg("AUDIT_KEEP_DAYS", 60))
    for cur, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            low = f.lower()
            if not low.endswith((".db", ".sqlite", ".sqlite3")) or "session" in low:
                continue
            p = Path(cur) / f
            try:
                with open(p, "rb") as fh:
                    if fh.read(16) != b"SQLite format 3\x00":
                        continue
                before = p.stat().st_size
                with sqlite3.connect(p, timeout=5) as c:
                    c.isolation_level = None
                    if audit_days and p.relative_to(root).as_posix() == AUDIT_DB:
                        cut = int(time.time()) - audit_days * 86400
                        res["pruned"] += max(0, c.execute(
                            "DELETE FROM command_log WHERE timestamp < ?", (cut,)).rowcount)
                    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    pages = c.execute("PRAGMA page_count").fetchone()[0]
                    free = c.execute("PRAGMA freelist_count").fetchone()[0]
                    if pages and before > 256 * 1024 and free / pages > 0.2:
                        c.execute("VACUUM")
                        res["vacuumed"] += 1
                res["checked"] += 1
                res["saved"] += max(0, before - p.stat().st_size)
            except (sqlite3.Error, OSError):
                res["errors"] += 1
    return res


def pass_once(root=None, dry=False):
    """Один проход сборщика под общей блокировкой. None — занято, иначе словарь итогов."""
    root = Path(root or ROOT)
    try:
        os.setpriority(os.PRIO_PROCESS, 0, 10)  # потоку Linux: не мешать боту
    except (AttributeError, OSError):
        pass
    try:
        lk = M.lock(root, wait=0)
        lk.__enter__()
    except BlockingIOError:
        return None
    try:
        args = tc.build_parser().parse_args(["--quiet"] + (["--dry"] if dry else []))
        cfg = tc.make_cfg(root, args)
        tc._tls.buf, tc._tls.summary = [], None
        try:
            tc.run(root, args, cfg)
            out = "\n".join(tc._tls.buf)
            summary = tc._tls.summary or dict(dry=dry, total=0, cats={}, moved=0, failed=0,
                                              purged=0, purged_size=0)
        finally:
            tc._tls.buf = None
        summary["text"] = out
        summary["low_disk"] = bool(cfg.low_disk)
        if not dry:
            summary["db"] = None
            state = M.load_state(root).get("trash") or {}
            if time.time() - state.get("db_ts", 0) > DB_EVERY_DAYS * 86400:
                summary["db"] = db_maintenance(root)
        return summary
    finally:
        lk.__exit__(None, None, None)


def record(summary, root=None):
    """Пишет итоги прохода в состояние. Возвращает освобождённые байты."""
    root = Path(root or ROOT)
    st = M.load_state(root).get("trash") or {}
    if summary.get("dry"):
        return 0
    freed = summary["total"] + summary.get("purged_size", 0) + (summary.get("db") or {}).get("saved", 0)
    upd = dict(ts=time.time(), freed=freed, count=sum(c for c, _ in summary["cats"].values()),
               cats={k: list(v) for k, v in summary["cats"].items()}, low_disk=summary.get("low_disk", False),
               runs=st.get("runs", 0) + 1, total=st.get("total", 0) + freed,
               week=st.get("week", 0) + freed, error=None)
    if summary.get("db"):
        upd.update(db_ts=time.time(), db=summary["db"])
    M.update_state(root, "trash", **upd)
    return freed


async def _weekly_report(client, root):
    st = M.load_state(root).get("trash") or {}
    if not _cfg("TRASH_WEEKLY_REPORT", True) or client is None:
        return
    if time.time() - st.get("week_ts", time.time()) < 7 * 86400:
        if "week_ts" not in st:
            M.update_state(root, "trash", week_ts=time.time())
        return
    send = getattr(client, "send_human_message", None) or client.send_message
    await send("me", f"🧹 За неделю мусоросборник освободил {M.fmt_size(st.get('week', 0))}. "
                     f"Подробности: /сервис", parse_mode=None)
    M.update_state(root, "trash", week=0, week_ts=time.time())


async def _loop(client):
    await asyncio.sleep(120)
    while True:
        try:
            res = await asyncio.to_thread(pass_once)
            if res is not None:
                freed = record(res)
                if freed or res["failed"]:
                    _log().info("Мусоросборник: освобождено %s, пропущено %s",
                                M.fmt_size(freed), res["failed"])
            await _weekly_report(client, ROOT)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            _log().exception("Проход мусоросборника не удался")
            M.update_state(ROOT, "trash", error=f"{type(e).__name__}: {e}"[:200])
        await asyncio.sleep(max(10, float(_cfg("TRASH_INTERVAL_MIN", INTERVAL_MIN))) * 60)


def start_trash_collector(client=None):
    return asyncio.get_event_loop().create_task(_loop(client))
