# -*- coding: utf-8 -*-
"""Общее для автобэкапа и мусоросборника: блокировка, состояние, пороги из config.py."""
import json
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # не Linux/Android
    fcntl = None

ROOT = Path(__file__).resolve().parent.parent
DIR_NAME = "auto_backups"
_state_lock = threading.Lock()


def state_path(root=None):
    return Path(root or ROOT) / DIR_NAME / "state.json"


def load_state(root=None):
    try:
        data = json.loads(state_path(root).read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def update_state(root, section, **values):
    """Дописывает поля в раздел состояния (атомарно)."""
    with _state_lock:
        state = load_state(root)
        part = state.get(section)
        if not isinstance(part, dict):
            part = {}
        part.update(values)
        state[section] = part
        path = state_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(".state.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, path)
        return state


def config_value(root, name, default=None):
    """Читает NAME = число / True / False / "строка" из config.py без импорта."""
    try:
        text = (Path(root or ROOT) / "config.py").read_text("utf-8")
    except OSError:
        return default
    m = re.search(
        rf"^[ \t]*{re.escape(name)}[ \t]*=[ \t]*(True|False|-?\d+(?:\.\d+)?|\"[^\"\n]*\"|'[^'\n]*')[ \t]*(?:#.*)?$",
        text, re.M)
    if not m:
        return default
    raw = m.group(1)
    if raw in ("True", "False"):
        return raw == "True"
    if raw[0] in "\"'":
        return raw[1:-1]
    return float(raw) if "." in raw else int(raw)


@contextmanager
def lock(root=None, wait=0):
    """Одна служебная операция за раз (бэкап / чистка). BlockingIOError, если занято."""
    if fcntl is None:
        yield
        return
    path = Path(root or ROOT) / DIR_NAME / ".maintenance.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + wait
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise BlockingIOError("занято другой служебной операцией")
                time.sleep(0.5)
        yield
    finally:
        os.close(fd)


def free_bytes(root=None):
    try:
        return shutil.disk_usage(Path(root or ROOT)).free
    except OSError:
        return None


def fmt_size(n):
    n = float(n or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


def fmt_age(seconds):
    s = max(0, int(seconds))
    if s < 90:
        return "только что"
    if s < 5400:
        return f"{round(s / 60)} мин назад"
    if s < 172800:
        return f"{round(s / 3600)} ч назад"
    return f"{s // 86400} д назад"


def fmt_span(seconds):
    s = max(0, int(seconds))
    if s < 90:
        return "меньше минуты"
    if s < 5400:
        return f"{round(s / 60)} мин"
    return f"{s / 3600:.1f} ч".replace(".0", "").replace(".", ",")
