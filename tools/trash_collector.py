#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Мусоросборник: ищет и чистит мусор проекта и кэши Termux.

  python trash_collector.py              проверить и очистить
  python trash_collector.py --dry        только показать, что найдено
  python trash_collector.py --watch 360  работать в цикле, проверка раз в 360 минут
  python trash_collector.py -v           подробный список
  python trash_collector.py --bak-days 14  убирать ручные .bak-файлы старше 14 дней
  python trash_collector.py --hard       удалять сразу, без корзины .trash/
  python trash_collector.py --log-hours 12   в логах оставить только последние 12 часов

Спорное (старый randomizer_state.json, случайный файл `e`, старые .bak) не удаляется
сразу, а переносится в .trash/<дата-время>/ и лежит там 48 часов.

Из *.log выкидываются строки успешных тестов вида `test_x (tests.m.C.test_x) ... ok`
(их автогит дописывает в autogit.log сотнями на каждый прогон); ошибки, FAIL и итоги
остаются. Отключить: --keep-noise.

Логи (*.log, *.jsonl): если в строках есть дата (2026-12-08 12:00:00 ...), всё, что старше
последних 36 часов, обрезается. Если дат нет - лог больше 1,5 МБ обрезается до последних ~1 МБ.

Пороги можно задать флагами (--dl-hours, --tmp-hours, --log-hours, --log-max-mb,
--bak-days, --trash-hours) или в config.py: TRASH_DL_HOURS, TRASH_TMP_HOURS,
TRASH_LOG_HOURS, TRASH_LOG_MAX_MB, TRASH_BAK_DAYS, TRASH_KEEP_HOURS. Приоритет: флаг > config.py > значение по умолчанию.

Не трогает: .git, config.py, cookies.txt, *.session*, рабочие базы (*.db, *.sqlite*),
исходники, auto_backups/ (их делает auto_backup.py). Ручные .bak-файлы исходников
по умолчанию только показывает.

Кэш Python (__pycache__) чистится выборочно: живые .pyc, у которых есть исходник, остаются
(иначе бот при каждом запуске компилировал бы всё заново и зря грел процессор). Убираются
только .pyc без исходника и .pyc от другой версии Python, если свежий уже есть.

В ручные бэкапы входят и .bak медиафайлов (mp3, mp4, png...), .gitignore.bak и папки
backup_patch_ГГГГММДД_ЧЧММСС/.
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

sys.dont_write_bytecode = True  # сам сборщик не должен плодить кэш, который потом чистит

try:  # единые правила имён загрузок: internals/download_naming.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from internals.download_naming import FILE_RE as DL_FILE
    from internals.download_naming import TEMP_DIR_PREFIXES
except ImportError:  # запуск на чужом проекте: запасные значения
    DL_FILE = re.compile(r"^\d{6,}_\d{9,}\.[A-Za-z0-9]+(\.(part|ytdl|temp))?$")
    TEMP_DIR_PREFIXES = ("youtube_", "tiktok_photos_")

DL_H = 6                 # файлы в downloads старше этого - мусор
TMP_H = 1                # недокачанное и временные папки загрузок
LOG_HOURS = 36           # в логах с датами оставляем только последние N часов
LOG_MAX = int(1.5 * 1024 * 1024)   # лог БЕЗ дат больше этого размера обрезается
LOG_KEEP = 1024 * 1024             # ...до последних N байт
LOG_IDLE_S = 300         # если нельзя узнать, кто пишет в лог: трогаем только простаивающий
GIT_LOOSE = 1000         # столько "рассыпанных" объектов git - пора паковать
GIT_GC_MIN_H = 24        # git gc не чаще раза в сутки
TRASH_KEEP_H = 48        # сколько часов лежит содержимое .trash/

TEMP_H = 24             # временные файлы моложе этого не трогаем (их может держать редактор)
# Начало строки лога: 2026-12-08 12:00:00 / 2026-12-08T12:00:00 / [2026-12-08 12:00:00]
LOG_TS = re.compile(rb"^\[?(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})")
LOG_TS_PROBE = 50       # столько первых строк смотрим, прежде чем решить, что дат в логе нет
# Шум в логах: строка успешного теста из `unittest -v`. FAIL/ERROR/итоги сюда не подходят.
NOISE_RE = re.compile(rb"^test\w* \([\w.]+\) \.\.\. ok$")
TEMP_END = re.compile(r"(\.(swp|swo|tmp)|~)$", re.I)

# Ручные бэкапы исходников: foo.py.bak, foo.py.bak2, foo.py.bak_roles ...
# Только для текстовых исходников: базы, конфиги и сессии сюда не попадают.
BAK_RE = re.compile(
    r"(\.(py|html|js|css|json|md|txt|sh|mp3|mp4|ogg|wav|png|jpe?g|gif|webp|svg)"
    r"|^\.git(ignore|attributes))\.(bak|backup|orig|old)(\d+|[._-].*)?$", re.I)
# Папки бэкапов от патч-скриптов: backup_patch_20261205_065033/
PATCH_DIR_RE = re.compile(r"^backup_patch_\d{8}_\d{6}$")
# Файл кэша: foo.cpython-314.pyc, foo.cpython-314.opt-1.pyc
PYC_RE = re.compile(r"^(.+?)\.((?:cpython|pypy)-?\d+)(\.opt-\d)?\.py[co]$")

# Бэкапы секретов и сессий не трогаем никогда, даже если они похожи на исходники.
SENSITIVE_RE = re.compile(r"config|cookie|session|secret|token|credential|\.env|\.key|\.pem", re.I)

TRASH_DIR = ".trash"
TRASH_STAMP = re.compile(r"^\d{8}-\d{6}$")
LOCK_NAME = ".trash_collector.lock"
GC_MARK = "trash_collector_last_gc"

# Эти папки не обходим вообще: там нечего чистить, а обход на телефоне долгий.
SKIP_DIRS = {".git", "auto_backups", TRASH_DIR, "venv", ".venv", "node_modules",
             "site-packages", ".tox", ".mypy_cache"}

LABELS = {
    "pycache": "кэш Python",
    "temp": "временные файлы",
    "log": "раздутые логи",
    "downloads": "старые загрузки",
    "legacy": "устаревшие данные",
    "stray": "случайный мусор",
    "bak": "ручные .bak",
    "termux-cache": "кэши Termux",
}

# action: rm - удалить, mv - в корзину .trash/, trim - обрезать лог, keep - только показать
Item = namedtuple("Item", "cat path size action", defaults=("rm",))
Ctx = namedtuple("Ctx", "root stamp cfg now")


class Cfg:
    """Пороги очистки. По умолчанию - константы модуля."""

    def __init__(self, dl_h=DL_H, tmp_h=TMP_H, log_max=LOG_MAX, log_keep=LOG_KEEP,
                 bak_days=0, trash_keep_h=TRASH_KEEP_H, hard=False, log_hours=LOG_HOURS,
                 noise=True, bak_cover=None, patch_days=0, low_disk=False):
        self.dl_h = dl_h
        self.tmp_h = tmp_h
        self.log_max = log_max
        self.log_keep = min(log_keep, max(1, log_max * 3 // 4))
        self.log_hours = log_hours      # 0 - по времени логи не обрезать
        self.noise = noise              # True - выкидывать строки успешных тестов из логов
        self.bak_days = bak_days        # 0 - .bak-файлы только показывать
        self.trash_keep_h = trash_keep_h
        self.hard = hard                # True - без корзины
        self.bak_cover = bak_cover      # не None: .bak трогаем, только если бэкап новее файла
        self.patch_days = patch_days    # 0 - применённые zip-патчи не трогать
        self.low_disk = low_disk


def stamp_now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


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


def config_text(root):
    try:
        return (root / "config.py").read_text(encoding="utf-8")
    except OSError:
        return ""


def config_number(root, name):
    """Число из строки `NAME = 12` в config.py (без импорта config.py) или None."""
    m = re.search(rf"^\s*{re.escape(name)}\s*=\s*(\d+(?:\.\d+)?)\s*(?:#.*)?$",
                  config_text(root), re.M)
    return float(m.group(1)) if m else None


def make_cfg(root, args):
    def pick(cli, name, default):
        if cli is not None:
            return cli
        value = config_number(root, name)
        return default if value is None else value

    cfg = Cfg(
        dl_h=pick(getattr(args, "dl_hours", None), "TRASH_DL_HOURS", DL_H),
        tmp_h=pick(getattr(args, "tmp_hours", None), "TRASH_TMP_HOURS", TMP_H),
        log_hours=pick(getattr(args, "log_hours", None), "TRASH_LOG_HOURS", LOG_HOURS),
        log_max=int(pick(getattr(args, "log_max_mb", None), "TRASH_LOG_MAX_MB",
                         LOG_MAX / 1048576) * 1048576),
        bak_days=pick(getattr(args, "bak_days", None), "TRASH_BAK_DAYS", 0),
        trash_keep_h=pick(getattr(args, "trash_hours", None), "TRASH_KEEP_HOURS",
                          TRASH_KEEP_H),
        hard=bool(getattr(args, "hard", False)),
        noise=not getattr(args, "keep_noise", False),
    )
    return _finish_cfg(root, args, cfg)


def downloads_dir(root):
    name = "downloads"
    m = re.search(r"""^\s*DOWNLOAD_DIR\s*=\s*["']([^"']+)["']""", config_text(root), re.M)
    if m:
        name = m.group(1)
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


def pycache_items(path, parent):
    """Мусор внутри одной папки __pycache__.

    Мусор: .pyc без исходника рядом, файл с непонятным именем и .pyc от другой версии
    Python, если для того же модуля уже есть свежий. Живой кэш не трогаем: пересборка
    при каждом старте бота стоит процессорного времени и батареи.
    Если мусор - всё содержимое папки, возвращаем её целиком."""
    tag = sys.implementation.cache_tag or ""
    try:
        entries = list(os.scandir(path))
    except OSError:
        return []
    files = [e for e in entries if e.is_file(follow_symlinks=False)]
    parsed = [(e, PYC_RE.match(e.name)) for e in files]
    fresh = {m.group(1) for _e, m in parsed if m and m.group(2) == tag}
    junk = []
    for e, m in parsed:
        if not m:
            junk.append(e)
        elif not (parent / (m.group(1) + ".py")).is_file():
            junk.append(e)
        elif tag and m.group(2) != tag and m.group(1) in fresh:
            junk.append(e)
    if len(junk) == len(entries):           # в папке нет ничего живого (и подпапок тоже)
        return [Item("pycache", path, tree_size(path))]
    items = []
    for e in junk:
        try:
            items.append(Item("pycache", Path(e.path), e.stat().st_size))
        except OSError:
            pass
    return items


# ── служебный режим: автозапуск из бота, .bak под защитой бэкапа, патч-архивы ──
import threading as _threading
import zipfile as _zipfile

_tls = _threading.local()
DB_BAK_RE = re.compile(r"\.(db|sqlite3?)\.(bak|backup|orig|old)(\d+|[._-].*)?$", re.I)
DEFAULT_BAK_DAYS = 5
LABELS["patch"] = "применённые патчи"


def _p(*args, **kw):
    """print, который в потоке автозапуска копит вывод в буфер."""
    buf = getattr(_tls, "buf", None)
    if buf is None:
        print(*args, **kw)
    else:
        buf.append(" ".join(str(a) for a in args))


def _covered(cfg, mtime):
    return cfg.bak_cover is None or mtime < cfg.bak_cover


def _backup_cover(root):
    """Время новейшего проверенного бэкапа: .bak старше него считаются покрытыми."""
    try:
        from tools import maintenance as M
        from tools.auto_backup import parse_name
        names = (M.load_state(root).get("last_good") or {}).values()
        times = [parse_name(n)[1] for n in names if n and parse_name(n)]
        return max(times) if times else -1.0
    except Exception:
        return -1.0


def _finish_cfg(root, args, cfg):
    explicit = (getattr(args, "bak_days", None) is not None
                or config_number(root, "TRASH_BAK_DAYS") is not None)
    if not explicit:
        cfg.bak_days = DEFAULT_BAK_DAYS
        cfg.bak_cover = _backup_cover(root)
    days = config_number(root, "TRASH_PATCH_DAYS")
    cfg.patch_days = 3 if days is None else days
    low = config_number(root, "TRASH_LOW_DISK_MB")
    low = 1024 if low is None else low
    try:
        free = shutil.disk_usage(root).free
    except OSError:
        free = None
    if low and free is not None and free < low * 1048576:
        cfg.low_disk = True
        cfg.dl_h = min(cfg.dl_h, 1)
        cfg.tmp_h = min(cfg.tmp_h, 0.25)
        cfg.trash_keep_h = min(cfg.trash_keep_h, 6)
    return cfg


def _patch_zips(root, now, cfg, soft):
    """Zip-архивы патчей в корне проекта, уже применённые (все файлы из них есть в проекте)."""
    out = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return out
    for e in entries:
        if not e.is_file(follow_symlinks=False) or not e.name.lower().endswith(".zip"):
            continue
        try:
            st = e.stat()
            if now - st.st_mtime < cfg.patch_days * 86400 or st.st_size > 200 << 20:
                continue
            with _zipfile.ZipFile(e.path) as zf:
                names = [n for n in zf.namelist() if not n.endswith("/")]
            if not names:
                continue
            if not all((root / n).is_file() or (root / Path(*Path(n).parts[1:])).is_file()
                       for n in names):
                continue
        except (_zipfile.BadZipFile, OSError):
            continue
        out.append(Item("patch", Path(e.path), st.st_size, soft))
    return out


def scan(root, now, cfg=None):
    cfg = cfg or Cfg()
    soft = "rm" if cfg.hard else "mv"      # спорное уходит в корзину
    items = []
    dl = downloads_dir(root)

    for cur, dirs, files in os.walk(root):
        cur = Path(cur)
        keep = []
        for d in dirs:
            p = cur / d
            if d in SKIP_DIRS or p.is_symlink() or p == dl:
                continue
            if d == "__pycache__":
                items.extend(pycache_items(p, cur))
            elif PATCH_DIR_RE.match(d):
                tm = tree_mtime(p)
                old = (cfg.bak_days and now - tm >= cfg.bak_days * 86400
                       and _covered(cfg, tm))
                items.append(Item("bak", p, tree_size(p), soft if old else "keep"))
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

            if f.endswith((".pyc", ".pyo")):
                items.append(Item("pycache", p, st.st_size))
            elif TEMP_END.search(f):
                if now - st.st_mtime >= TEMP_H * 3600:
                    items.append(Item("temp", p, st.st_size))
            elif ((BAK_RE.search(f) or (cfg.bak_cover is not None and DB_BAK_RE.search(f)))
                  and not SENSITIVE_RE.search(f)):
                old = (cfg.bak_days and now - st.st_mtime >= cfg.bak_days * 86400
                       and _covered(cfg, st.st_mtime))
                items.append(Item("bak", p, st.st_size, soft if old else "keep"))
            elif f.endswith((".log", ".jsonl")):
                try:
                    drop = log_plan(p, cfg, now, noise=cfg.noise and f.endswith(".log")).drop
                except OSError:
                    drop = 0
                if drop > 0:
                    items.append(Item("log", p, drop, "trim"))
            elif f == "randomizer_state.json":
                # Старый JSON-формат: мусор, если рядом уже есть заполненная sqlite-база.
                db = cur / "randomizer_state.sqlite3"
                if db.is_file() and db.stat().st_size > 64 * 1024:
                    items.append(Item("legacy", p, st.st_size, soft))
            elif cur == root and f == "e" and looks_like_less_dump(p):
                items.append(Item("stray", p, st.st_size, soft))

    if cfg.patch_days:
        items.extend(_patch_zips(root, now, cfg, soft))

    if dl and dl.is_dir():
        for e in os.scandir(dl):
            if e.is_symlink():
                continue
            p = Path(e.path)
            if e.is_file() and DL_FILE.match(e.name):
                temp = e.name.endswith((".part", ".ytdl", ".temp"))
                st = e.stat()
                if now - st.st_mtime >= (cfg.tmp_h if temp else cfg.dl_h) * 3600:
                    items.append(Item("downloads", p, st.st_size))
            elif e.is_dir() and e.name.startswith(TEMP_DIR_PREFIXES):
                if now - tree_mtime(p) >= cfg.tmp_h * 3600:
                    items.append(Item("downloads", p, tree_size(p)))
    return items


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
    """Кто держит файл открытым.

    None      - никто;
    'append'  - открыт на дозапись;
    'plain'   - открыт иначе (писатель со своим смещением);
    'unknown' - есть другие процессы, но их /proc/<pid>/fd не читаются
                (так на новых Android), узнать нельзя.
    """
    target, mode, me = str(path.resolve()), None, str(os.getpid())
    try:
        pids = [x for x in os.listdir("/proc") if x.isdigit() and x != me]
    except OSError:
        return None
    readable = 0
    for pid in pids:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        readable += 1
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
    if mode is None and pids and not readable:
        return "unknown"
    return mode


def line_time(line):
    """Время из начала строки лога (локальное, как пишет logging) или None."""
    m = LOG_TS.match(line)
    if not m:
        return None
    try:
        y, mo, d, h, mi, sec = map(int, m.groups())
        return time.mktime((y, mo, d, h, mi, sec, 0, 0, -1))
    except (ValueError, OverflowError):
        return None


Plan = namedtuple("Plan", "start noise undated drop")


def _time_cut(path, cfg, now):
    """Байт с начала, которые старше cfg.log_hours часов. None - в логе нет дат."""
    if not cfg.log_hours:
        return None
    cutoff = now - cfg.log_hours * 3600
    pos = lines = 0
    dated = False
    with open(path, "rb") as f:
        for line in f:
            t = line_time(line)
            if t is not None:
                dated = True
                if t >= cutoff:
                    return pos
            lines += 1
            if not dated and lines >= LOG_TS_PROBE:
                return None
            pos += len(line)
    return pos if dated else None       # весь лог старше границы / дат нет


def noise_bytes(path, start):
    """Сколько байт занимают строки успешных тестов после позиции start."""
    total = 0
    with open(path, "rb") as f:
        f.seek(start)
        for line in f:
            if line.endswith(b"\n") and NOISE_RE.match(line.rstrip(b"\r\n")):
                total += len(line)
    return total


def log_plan(path, cfg, now, noise=None):
    """Что можно убрать из лога.

    start   - байт с начала, старше cfg.log_hours часов (лог с датами);
    noise   - байт в строках успешных тестов дальше start;
    undated - в логе нет дат: тогда, если после очистки он всё ещё больше
              cfg.log_max, оставляем последние cfg.log_keep байт;
    drop    - итого байт будет убрано.
    """
    size = path.stat().st_size
    cut = _time_cut(path, cfg, now)
    undated = cut is None
    start = cut or 0
    use_noise = cfg.noise if noise is None else noise
    junk = noise_bytes(path, start) if use_noise else 0
    drop = start + junk
    left = size - drop
    if undated and left > cfg.log_max:
        drop += left - cfg.log_keep
    return Plan(start, junk, undated, drop)


def _shift(f, cut, end):
    """Сдвигает байты [cut, end) в начало файла и обрезает его. Возвращает новый размер."""
    src, dst = cut, 0
    while src < end:
        f.seek(src)
        chunk = f.read(min(1 << 20, end - src))
        if not chunk:
            break
        f.seek(dst)
        f.write(chunk)
        src += len(chunk)
        dst += len(chunk)
    f.truncate(dst)
    return dst


def _rewrite(f, start, drop_noise):
    """Переписывает файл на месте: пропускает первые start байт и строки-шум."""
    r, w, carry = start, 0, b""
    while True:
        f.seek(r)
        chunk = f.read(1 << 20)
        if not chunk:
            break
        r += len(chunk)
        parts = (carry + chunk).split(b"\n")
        carry = parts.pop()             # недописанная строка: оставим на следующий круг
        keep = [x + b"\n" for x in parts
                if not (drop_noise and NOISE_RE.match(x.rstrip(b"\r")))]
        data = b"".join(keep)
        f.seek(w)
        f.write(data)                   # w не обгоняет r, непрочитанное не затираем
        w += len(data)
    f.seek(w)
    f.write(carry)                      # хвост без перевода строки не трогаем
    w += len(carry)
    f.truncate(w)
    return w


def trim_log(path, cfg=None, now=None):
    cfg = cfg or Cfg()
    now = time.time() if now is None else now
    mode = open_mode(path)
    # Писатель без O_APPEND держит своё смещение: после обрезки он дописал бы
    # файл с дырой из нулей, поэтому такой лог не трогаем.
    if mode == "plain":
        return False
    # Не видим, кто пишет: обрезаем только лог, в который давно ничего не писали.
    if mode == "unknown" and now - path.stat().st_mtime < LOG_IDLE_S:
        return False
    plan = log_plan(path, cfg, now, noise=cfg.noise and path.name.endswith(".log"))
    if plan.drop <= 0:
        return True
    with open(path, "r+b") as f:
        size = _rewrite(f, plan.start, plan.noise > 0)
        if plan.undated and size > cfg.log_max:
            cut = size - cfg.log_keep
            f.seek(cut)
            first = f.readline()        # доходим до конца строки, чтобы не рвать её
            if first.endswith(b"\n"):
                cut += len(first)
            _shift(f, cut, size)
    return True


def is_safe(path, bases):
    try:
        real = path.resolve()
    except OSError:
        return False
    return (".git" not in real.parts
            and real not in bases
            and any(b in real.parents for b in bases))


def to_trash(path, root, stamp):
    """Переносит файл в root/.trash/<stamp>/<тот же относительный путь>."""
    try:
        dest = root / TRASH_DIR / stamp / path.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(dest))
    except (OSError, ValueError, shutil.Error):
        return False
    return True


def purge_trash(root, now, keep_h, dry=False):
    """Удаляет из .trash/ партии старше keep_h часов. Возвращает (шт, байт)."""
    base = root / TRASH_DIR
    if base.is_symlink() or not base.is_dir():
        return 0, 0
    count = size = 0
    for e in os.scandir(base):
        if e.is_symlink() or not e.is_dir() or not TRASH_STAMP.match(e.name):
            continue
        try:
            born = time.mktime(time.strptime(e.name, "%Y%m%d-%H%M%S"))
        except (ValueError, OverflowError):
            continue
        if now - born < keep_h * 3600:
            continue
        s = tree_size(e.path)
        try:
            if not dry:
                shutil.rmtree(e.path)
        except OSError:
            continue
        count += 1
        size += s
    return count, size


def remove(item, bases, ctx=None):
    p = item.path
    if not is_safe(p, bases):
        return False
    try:
        if item.action == "trim":
            return trim_log(p, ctx.cfg if ctx else None, ctx.now if ctx else None)
        if item.action == "mv":
            return bool(ctx) and to_trash(p, ctx.root, ctx.stamp)
        if item.action == "keep":
            return True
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


def gc_due(root, now):
    """git gc не чаще раза в GIT_GC_MIN_H часов (метка - файл в .git)."""
    try:
        return now - (root / ".git" / GC_MARK).stat().st_mtime >= GIT_GC_MIN_H * 3600
    except OSError:
        return True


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
    if r.returncode != 0:
        return False
    try:
        (root / ".git" / GC_MARK).touch()
    except OSError:
        pass
    return True


def run(root, args, cfg=None):
    cfg = cfg or make_cfg(root, args)
    now = time.time()
    items = scan(root, now, cfg)
    if args.system:
        items += termux_items()

    bases = [root] + (termux_bases() if args.system else [])
    groups = {}
    for it in items:
        groups.setdefault(it.cat, []).append(it)

    purged_n, purged_size = purge_trash(root, now, cfg.trash_keep_h, dry=args.dry)

    loose = None if args.no_git else git_loose(root)
    need_gc = (loose is not None and loose >= GIT_LOOSE
               and (args.dry or args.git_now or gc_due(root, now)))
    git_before = tree_size(root / ".git") if need_gc else 0

    if not items and not need_gc and not purged_n:
        if not args.quiet:
            _p(f"🧹 {stamp_now()} Мусора нет.")
        return

    ctx = Ctx(root, time.strftime("%Y%m%d-%H%M%S", time.localtime(now)), cfg, now)
    word = "найдено" if args.dry else "убрано"
    _p(f"🧹 Мусоросборник ({'проверка' if args.dry else 'очистка'}) "
          f"{stamp_now()}: {root}")

    total, failed, moved = 0, 0, 0
    cats = {}
    for cat, label in LABELS.items():
        group = groups.get(cat)
        if not group:
            continue
        work = [it for it in group if it.action != "keep"]
        kept = [it for it in group if it.action == "keep"]
        done = size = 0
        for it in sorted(work, key=lambda x: str(x.path)):
            ok = True if args.dry else remove(it, bases, ctx)
            if ok:
                done += 1
                size += it.size
                moved += it.action == "mv" and not args.dry
            else:
                failed += 1
            if args.verbose:
                shown = _shown(it.path, root)
                mark = "·" if args.dry else ("✓" if ok else "✗")
                _p(f"   {mark} {shown} ({fmt(it.size)})")
        if work:
            total += size
            cats[cat] = (done, size)
            _p(f" {label:<18} {done:>4} шт  {fmt(size):>9}")
        if kept:
            if args.verbose:
                for it in sorted(kept, key=lambda x: str(x.path)):
                    _p(f"   ○ {_shown(it.path, root)} ({fmt(it.size)})")
            _p(f" {label:<18} {len(kept):>4} шт  {fmt(sum(i.size for i in kept)):>9}"
                  "  не трогаю (--bak-days N - убирать старые)")

    _p(f" {'-' * 34}")
    _p(f" {word.capitalize()} всего: {fmt(total)}")
    _tls.summary = dict(dry=bool(args.dry), total=total, cats=cats, moved=moved,
                        failed=failed, purged=purged_n, purged_size=purged_size)
    if moved:
        _p(f" В корзине {TRASH_DIR}/ (хранится {cfg.trash_keep_h:g} ч): {moved} шт")
    if purged_n:
        _p(f" Корзина: {'будет очищено' if args.dry else 'очищено'} партий: "
              f"{purged_n} ({fmt(purged_size)})")
    if failed:
        _p(f" Пропущено (занято/защищено): {failed}")

    if need_gc:
        if args.dry:
            _p(f" git: {loose} рассыпанных объектов, .git = {fmt(tree_size(root / '.git'))}"
                  " - запусти без --dry, сожму")
        else:
            _p(" git: упаковка и чистка объектов, подожди...", flush=True)
            if git_gc(root):
                after = tree_size(root / ".git")
                _p(f" git: .git {fmt(git_before)} -> {fmt(after)}")
            else:
                _p(" git: пропущено (репозиторий занят или gc не удался)")


def _shown(path, root):
    try:
        return path.relative_to(root)
    except ValueError:
        return path


def acquire_lock(root):
    """Блокировка от двойного запуска. BlockingIOError - уже запущен; None - не поддерживается."""
    try:
        import fcntl
    except ImportError:
        return None
    fh = open(root / LOCK_NAME, "a")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise BlockingIOError("уже запущен")
    return fh


def loop(root, args, cfg):
    """Один проход или цикл --watch; ошибка прохода не убивает цикл."""
    while True:
        try:
            run(root, args, cfg)
        except Exception as e:  # noqa: BLE001 - цикл должен жить
            if not args.watch:
                raise
            print(f"⚠️ {stamp_now()} ошибка прохода: {type(e).__name__}: {e}",
                  file=sys.stderr, flush=True)
        if not args.watch:
            return
        try:
            time.sleep(max(1, args.watch) * 60)
        except KeyboardInterrupt:
            return


def build_parser():
    ap = argparse.ArgumentParser(description="Мусоросборник проекта и Termux")
    ap.add_argument("--dry", action="store_true", help="только показать, что найдено")
    ap.add_argument("-v", "--verbose", action="store_true", help="список всех файлов")
    ap.add_argument("-q", "--quiet", action="store_true", help="молчать, если мусора нет")
    ap.add_argument("--watch", type=int, metavar="МИН", help="повторять каждые N минут")
    ap.add_argument("--no-system", dest="system", action="store_false",
                    help="не чистить кэши Termux (pip, npm, apt)")
    ap.add_argument("--no-git", action="store_true", help="не упаковывать .git")
    ap.add_argument("--git-now", action="store_true",
                    help="упаковать .git, даже если gc уже был за последние сутки")
    ap.add_argument("--keep-noise", action="store_true",
                    help="не выкидывать из логов строки успешных тестов (... ok)")
    ap.add_argument("--hard", action="store_true", help="удалять сразу, без корзины .trash/")
    ap.add_argument("--dl-hours", type=float, metavar="Ч",
                    help=f"возраст готовых загрузок, часов (по умолчанию {DL_H})")
    ap.add_argument("--tmp-hours", type=float, metavar="Ч",
                    help=f"возраст недокачанного и временных папок (по умолчанию {TMP_H})")
    ap.add_argument("--log-hours", type=float, metavar="Ч",
                    help=f"в логах с датами оставлять последние N часов (по умолчанию {LOG_HOURS}, 0 - выкл.)")
    ap.add_argument("--log-max-mb", type=float, metavar="МБ",
                    help=f"лог без дат больше этого размера обрезается (по умолчанию {LOG_MAX / 1048576:g})")
    ap.add_argument("--bak-days", type=float, metavar="ДНЕЙ",
                    help="убирать ручные .bak-файлы старше N дней (по умолчанию только показ)")
    ap.add_argument("--trash-hours", type=float, metavar="Ч",
                    help=f"сколько хранить .trash/ (по умолчанию {TRASH_KEEP_H})")
    ap.add_argument("--root", type=Path, help="корень проекта (по умолчанию - папка выше скрипта)")
    return ap


def main():
    args = build_parser().parse_args()

    root = (args.root or Path(__file__).resolve().parent.parent).resolve()
    if not root.is_dir():
        sys.exit(f"Нет такой папки: {root}")

    cfg = make_cfg(root, args)
    lock = None
    if not args.dry:  # проверка ничего не меняет, ей блокировка не нужна
        try:
            lock = acquire_lock(root)
        except BlockingIOError:
            sys.exit("Мусоросборник уже запущен (--watch?). Для проверки используй --dry.")
    try:
        loop(root, args, cfg)
    finally:
        if lock:
            lock.close()


if __name__ == "__main__":
    main()
