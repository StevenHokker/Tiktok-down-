#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Мусоросборник: ищет и чистит мусор проекта и кэши Termux.

  python trash_collector.py              проверить и очистить
  python trash_collector.py --dry        только показать, что найдено
  python trash_collector.py --watch 360  работать в цикле, проверка раз в 360 минут
  python trash_collector.py -v           подробный список

Не трогает: .git, config.py, cookies.txt, *.session*, рабочие базы (*.db, *.sqlite*),
исходники и всё, что изменялось недавно (окно отката --grace).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from collections import namedtuple
from pathlib import Path

GRACE_H = 24             # свежие бэкапы не трогаем: окно для отката
DL_H = 6                 # файлы в downloads старше этого - мусор
TMP_H = 1                # недокачанное и временные папки загрузок
LOG_MAX = 5 * 1024 * 1024    # лог больше этого размера обрезается
LOG_KEEP = 512 * 1024        # ...до последних N байт
GIT_LOOSE = 1000         # столько "рассыпанных" объектов git - пора паковать

BAK_EXT = re.compile(
    r"\.[^./]{1,12}\.(bak|backup|before|old|orig|rej|swp|tmp|broken|dedup|speedbak|cookiesbak)", re.I)
BAK_END = re.compile(r"(\.(bak|backup|old|orig|rej|swp|tmp)|~)$", re.I)
BAK_STAMP = re.compile(r"_(backup|before)_[a-z0-9_]*?\d{8}_\d{6}\.[a-z0-9]+$", re.I)
DB_NAME = re.compile(r"\.(db|sqlite3?)(\W|$)", re.I)
DL_FILE = re.compile(r"^\d{6,}_\d{9,}\.[A-Za-z0-9]+(\.(part|ytdl|temp))?$")
DL_TMP_DIR = re.compile(r"^(youtube_|tiktok_photos_)")

LABELS = {
    "pycache": "кэш Python",
    "backup": "бэкап-файлы",
    "backup-dir": "бэкап-папки",
    "log": "раздутые логи",
    "downloads": "старые загрузки",
    "legacy": "устаревшие данные",
    "stray": "случайный мусор",
    "termux-cache": "кэши Termux",
}

Item = namedtuple("Item", "cat path size action", defaults=("rm",))


def fmt(n):
    n = float(n)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}"
        n /= 1024


def tree_files(path):
    for cur, _dirs, files in os.walk(path):
        for f in files:
            p = os.path.join(cur, f)
            if not os.path.islink(p):
                yield p


def tree_size(path):
    total = 0
    for p in tree_files(path):
        try:
            total += os.lstat(p).st_size
        except OSError:
            pass
    return total


def tree_mtime(path):
    """Время последнего изменения самого свежего файла внутри папки (кэш .pyc не в счёт)."""
    newest = 0.0
    for p in tree_files(path):
        if p.endswith((".pyc", ".pyo")):
            continue
        try:
            newest = max(newest, os.lstat(p).st_mtime)
        except OSError:
            pass
    return newest or os.lstat(path).st_mtime


def is_backup_file(name):
    return bool(BAK_EXT.search(name) or BAK_END.search(name) or BAK_STAMP.search(name))


def is_backup_dir(name):
    n = name.lower()
    return "backup" in n or n.startswith((".human_", "before_")) or "_before_" in n


def downloads_dir(root):
    name = "downloads"
    try:
        text = (root / "config.py").read_text(encoding="utf-8")
        m = re.search(r"""^\s*DOWNLOAD_DIR\s*=\s*["']([^"']+)["']""", text, re.M)
        if m:
            name = m.group(1)
    except OSError:
        pass
    path = (root / name).resolve()
    # Папку вне проекта (например, /sdcard) не трогаем никогда.
    return path if root in path.parents else None


def looks_like_less_dump(path):
    """Файл `e` в корне - случайный вывод справки less."""
    try:
        head = path.read_bytes()[:4096].decode("utf-8", "ignore")
    except OSError:
        return False
    return "SUMMARY OF LESS COMMANDS" in re.sub(r".\x08", "", head)


def scan(root, now, grace, db_grace):
    items, fresh = [], 0
    dl = downloads_dir(root)

    for cur, dirs, files in os.walk(root):
        cur = Path(cur)
        keep = []
        for d in dirs:
            p = cur / d
            if d == ".git" or p.is_symlink() or p == dl:
                continue
            if d == "__pycache__":
                items.append(Item("pycache", p, tree_size(p)))
            elif is_backup_dir(d):
                if now - tree_mtime(p) >= grace * 3600:
                    items.append(Item("backup-dir", p, tree_size(p)))
                else:
                    fresh += 1
            else:
                keep.append(d)
        dirs[:] = keep

        for f in files:
            p = cur / f
            if p.is_symlink():
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            age = now - st.st_mtime

            if f.endswith((".pyc", ".pyo")):
                items.append(Item("pycache", p, st.st_size))
            elif is_backup_file(f):
                limit = (db_grace if DB_NAME.search(f) else grace) * 3600
                if age >= limit:
                    items.append(Item("backup", p, st.st_size))
                else:
                    fresh += 1
            elif f.endswith((".log", ".jsonl")) and st.st_size > LOG_MAX:
                items.append(Item("log", p, st.st_size - LOG_KEEP, "trim"))
            elif f == "randomizer_state.json":
                # Старый JSON-формат: мусор, если рядом уже есть заполненная sqlite-база.
                db = cur / "randomizer_state.sqlite3"
                if db.is_file() and db.stat().st_size > 64 * 1024:
                    items.append(Item("legacy", p, st.st_size))
            elif cur == root and f == "e" and looks_like_less_dump(p):
                items.append(Item("stray", p, st.st_size))

    if dl and dl.is_dir():
        for e in os.scandir(dl):
            if e.is_symlink():
                continue
            p = Path(e.path)
            if e.is_file() and DL_FILE.match(e.name):
                temp = e.name.endswith((".part", ".ytdl", ".temp"))
                st = e.stat()
                if now - st.st_mtime >= (TMP_H if temp else DL_H) * 3600:
                    items.append(Item("downloads", p, st.st_size))
            elif e.is_dir() and DL_TMP_DIR.match(e.name):
                if now - tree_mtime(p) >= TMP_H * 3600:
                    items.append(Item("downloads", p, tree_size(p)))
    return items, fresh


def termux_bases():
    prefix = os.environ.get("PREFIX", "")
    if "com.termux" not in prefix:
        return []
    # resolve(): в Android /data/data - ссылка на /data/user/0, пути должны совпадать.
    home = Path.home().resolve()
    return [home / ".cache", home / ".npm", Path(prefix).resolve() / "var" / "cache" / "apt"]


def termux_items():
    bases = termux_bases()
    if not bases:
        return []
    cache, npm, apt = bases
    items = []
    for p in (cache / "pip", npm / "_cacache"):
        if p.is_dir():
            items.append(Item("termux-cache", p, tree_size(p)))
    if (apt / "archives").is_dir():
        for deb in (apt / "archives").glob("*.deb"):
            items.append(Item("termux-cache", deb, deb.stat().st_size))
    return items


def open_mode(path):
    """None - файл никем не открыт; 'append' - открыт на дозапись; 'plain' - открыт иначе."""
    target, mode, me = str(path.resolve()), None, str(os.getpid())
    try:
        pids = [x for x in os.listdir("/proc") if x.isdigit() and x != me]
    except OSError:
        return None
    for pid in pids:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(f"{fd_dir}/{fd}") != target:
                    continue
                with open(f"/proc/{pid}/fdinfo/{fd}") as fh:
                    flags = int(re.search(r"flags:\s*(\d+)", fh.read()).group(1), 8)
            except (OSError, AttributeError, ValueError):
                continue
            if not flags & os.O_APPEND:
                return "plain"
            mode = "append"
    return mode


def trim_log(path):
    # Писатель без O_APPEND держит своё смещение: после обрезки он дописал бы
    # файл с дырой из нулей, поэтому такой лог не трогаем.
    if open_mode(path) == "plain":
        return False
    with open(path, "r+b") as f:
        size = f.seek(0, 2)
        if size <= LOG_MAX:
            return True
        f.seek(size - LOG_KEEP)
        data = f.read()
        cut = data.find(b"\n")
        data = data[cut + 1:] if cut >= 0 else data
        f.seek(0)
        f.write(data)
        f.truncate()
    return True


def is_safe(path, bases):
    try:
        real = path.resolve()
    except OSError:
        return False
    return (".git" not in real.parts
            and real not in bases
            and any(b in real.parents for b in bases))


def remove(item, bases):
    p = item.path
    if not is_safe(p, bases):
        return False
    try:
        if item.action == "trim":
            return trim_log(p)
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        else:
            p.unlink()
        return True
    except OSError:
        return False


def git_loose(root):
    if not (root / ".git").is_dir() or not shutil.which("git"):
        return None
    try:
        out = subprocess.run(["git", "-C", str(root), "count-objects", "-v"],
                             capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    info = dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)
    try:
        return int(info.get("count", 0)) + int(info.get("garbage", 0))
    except ValueError:
        return None


def git_gc(root):
    if (root / ".git" / "index.lock").exists():
        return False
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "-c", "pack.threads=2", "-c", "pack.windowMemory=64m",
             "gc", "--quiet", "--prune=1.hour.ago"],
            capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def run(root, args):
    now = time.time()
    # Резервные копии баз живут в 7 раз дольше обычных бэкапов.
    items, fresh = scan(root, now, args.grace, args.grace * 7)
    if args.system:
        items += termux_items()

    bases = [root] + (termux_bases() if args.system else [])
    groups = {}
    for it in items:
        groups.setdefault(it.cat, []).append(it)

    loose = None if args.no_git else git_loose(root)
    need_gc = loose is not None and loose >= GIT_LOOSE
    git_before = tree_size(root / ".git") if need_gc else 0

    if not items and not need_gc:
        if not args.quiet:
            print("🧹 Мусора нет.")
        return

    word = "найдено" if args.dry else "убрано"
    print(f"🧹 Мусоросборник ({'проверка' if args.dry else 'очистка'}): {root}")

    total, failed = 0, 0
    for cat, label in LABELS.items():
        group = groups.get(cat)
        if not group:
            continue
        done = size = 0
        for it in sorted(group, key=lambda x: str(x.path)):
            ok = True if args.dry else remove(it, bases)
            if ok:
                done += 1
                size += it.size
            else:
                failed += 1
            if args.verbose:
                try:
                    shown = it.path.relative_to(root)
                except ValueError:
                    shown = it.path
                mark = "·" if args.dry else ("✓" if ok else "✗")
                print(f"   {mark} {shown} ({fmt(it.size)})")
        total += size
        print(f" {label:<18} {done:>4} шт  {fmt(size):>9}")

    print(f" {'-' * 34}")
    print(f" {word.capitalize()} всего: {fmt(total)}")
    if fresh:
        print(f" Оставлено свежих бэкапов (<{args.grace} ч): {fresh}")
    if failed:
        print(f" Пропущено (занято/защищено): {failed}")

    if need_gc:
        if args.dry:
            print(f" git: {loose} рассыпанных объектов, .git = {fmt(tree_size(root / '.git'))}"
                  " - запусти без --dry, сожму")
        else:
            print(" git: упаковка и чистка объектов, подожди...", flush=True)
            if git_gc(root):
                after = tree_size(root / ".git")
                print(f" git: .git {fmt(git_before)} -> {fmt(after)}")
            else:
                print(" git: пропущено (репозиторий занят или gc не удался)")


def main():
    ap = argparse.ArgumentParser(description="Мусоросборник проекта и Termux")
    ap.add_argument("--dry", action="store_true", help="только показать, что найдено")
    ap.add_argument("-v", "--verbose", action="store_true", help="список всех файлов")
    ap.add_argument("-q", "--quiet", action="store_true", help="молчать, если мусора нет")
    ap.add_argument("--watch", type=int, metavar="МИН", help="повторять каждые N минут")
    ap.add_argument("--grace", type=int, default=GRACE_H, metavar="ЧАСЫ",
                    help=f"не трогать бэкапы моложе N часов (по умолчанию {GRACE_H})")
    ap.add_argument("--no-system", dest="system", action="store_false",
                    help="не чистить кэши Termux (pip, npm, apt)")
    ap.add_argument("--no-git", action="store_true", help="не упаковывать .git")
    ap.add_argument("--root", type=Path, help="корень проекта (по умолчанию - папка выше скрипта)")
    args = ap.parse_args()

    root = (args.root or Path(__file__).resolve().parent.parent).resolve()
    if not root.is_dir():
        sys.exit(f"Нет такой папки: {root}")

    while True:
        run(root, args)
        if not args.watch:
            break
        try:
            time.sleep(max(1, args.watch) * 60)
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    main()
