# -*- coding: utf-8 -*-
"""Единая система логов бота.

Куда пишет:
  logs/bot.log     все события (INFO и выше), ротация 1 МБ x 5 файлов
  logs/errors.log  только предупреждения и ошибки с трейсбеками, 0.5 МБ x 3
  консоль          то же самое, коротко (с цветом, если терминал умеет)

Как пользоваться в модулях:
  from administration.bot_logging import get_logger
  log = get_logger("pidor")
  log.info("Готово: %s", name)
  log.exception("Ошибка /pidor")      # внутри except: запишет и трейсбек

Уровень: по умолчанию INFO. Изменить можно переменной окружения
BOT_LOG_LEVEL=DEBUG или строкой LOG_LEVEL = "DEBUG" в config.py.
"""

import asyncio
import logging
import os
import re
import shutil
import sys
import textwrap
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from internals import banner

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = PROJECT_ROOT / "logs"
MAIN_LOG = LOG_DIR / "bot.log"
ERROR_LOG = LOG_DIR / "errors.log"

ROOT_NAME = "bot"

MAIN_LOG_BYTES = 1_000_000
MAIN_LOG_FILES = 5
ERROR_LOG_BYTES = 500_000
ERROR_LOG_FILES = 3

_SHORT_LEVELS = {
    "DEBUG": "DEBUG",
    "INFO": "INFO",
    "WARNING": "WARN",
    "ERROR": "ERROR",
    "CRITICAL": "CRIT",
}
_LEVEL_RANK = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40, "CRIT": 50}
_RESET = "\033[0m"

# Начало записи в файле: "2026-12-03 12:34:56 | INFO  | имя | ..."
_ENTRY_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) \| (\w+)\s*\| ([^|\n]*?) \| ",
    re.M,
)

_configured = False

# Секреты не должны попадать ни в файлы логов, ни в консоль, ни в уведомления.
_SECRET_PATTERNS = (
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{35}"),
    re.compile(r"(?<![\w+])\+\d{11,15}(?!\d)"),
    re.compile(r"(?i)(?<=/сменаакк )(?:код|пароль)\s+\S+"),
)
_SECRET_SETTINGS = ("API_HASH", "GITHUB_TOKEN", "PAGES_SECRET")


def redact(text):
    """Заменяет токены, номера телефонов и секреты из config.py на ***."""
    config = sys.modules.get("config")
    for key in _SECRET_SETTINGS:
        value = str(getattr(config, key, "") or "")
        if len(value) >= 8:
            text = text.replace(value, "***")
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("***", text)
    return text


# ══════════════════════════════════════════════
# ФОРМАТЫ
# ══════════════════════════════════════════════

def _short_name(record):
    prefix = ROOT_NAME + "."
    if record.name.startswith(prefix):
        return record.name[len(prefix):]
    return record.name


class _FileFormatter(logging.Formatter):
    """2026-12-03 12:34:56 | INFO  | модуль | сообщение (+ трейсбек)."""

    def __init__(self):
        super().__init__(
            fmt="%(asctime)s | %(short_level)-5s | %(short_name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    def format(self, record):
        record.short_name = _short_name(record)
        record.short_level = _SHORT_LEVELS.get(record.levelname, record.levelname)
        return redact(super().format(record))


class _ConsoleFormatter(logging.Formatter):
    """12:34:56 ✔ модуль     сообщение (с переносом под узкий экран)."""

    _ICONS = {"DEBUG": "·", "INFO": "✔", "WARNING": "▲", "ERROR": "✖", "CRITICAL": "✖"}
    _LEVEL_COLORS = {"DEBUG": 244, "INFO": 48, "WARNING": 214, "ERROR": 196, "CRITICAL": 196}
    _NAME_COLORS = (75, 114, 141, 175, 180, 209, 81)
    _INDENT = 22  # время + значок + имя модуля

    def __init__(self, color):
        super().__init__(datefmt="%H:%M:%S")
        self.color = color

    def _paint(self, text, number):
        if not self.color:
            return text
        return f"\033[38;5;{number}m{text}{_RESET}"

    def format(self, record):
        name = _short_name(record)
        icon = self._ICONS.get(record.levelname, "•")
        level_color = self._LEVEL_COLORS.get(record.levelname, 250)

        message = record.getMessage()
        if record.exc_info:
            message += "\n" + self.formatException(record.exc_info)
        if record.stack_info:
            message += "\n" + self.formatStack(record.stack_info)
        lines = redact(message).split("\n")

        if self.color:
            room = shutil.get_terminal_size((100, 24)).columns - self._INDENT
            if room >= 20:
                lines = [
                    part
                    for line in lines
                    for part in (textwrap.wrap(line, room) if len(line) > room else [line])
                ]

        if record.levelno >= logging.WARNING:
            lines[0] = self._paint(lines[0], level_color)

        name_color = self._NAME_COLORS[sum(map(ord, name)) % len(self._NAME_COLORS)]
        head = " ".join((
            self._paint(self.formatTime(record, self.datefmt), 240),
            self._paint(icon, level_color),
            self._paint(f"{name[:10]:<10}", name_color),
        ))
        return f"{head} " + ("\n" + " " * self._INDENT).join(lines)


def _supports_color(stream):
    if os.environ.get("NO_COLOR"):
        return False
    try:
        return bool(stream.isatty())
    except Exception:
        return False


# ══════════════════════════════════════════════
# НАСТРОЙКА
# ══════════════════════════════════════════════

def get_logger(name):
    """Логгер модуля: get_logger("pidor") -> bot.pidor."""
    return logging.getLogger(f"{ROOT_NAME}.{name}")


def _resolve_level(level=None):
    candidate = level or os.environ.get("BOT_LOG_LEVEL")

    if not candidate:
        try:
            import config  # необязательная настройка LOG_LEVEL

            candidate = getattr(config, "LOG_LEVEL", None)
        except Exception:
            candidate = None

    if isinstance(candidate, int):
        return candidate

    if isinstance(candidate, str):
        value = logging.getLevelName(candidate.strip().upper())
        if isinstance(value, int):
            return value

    return logging.INFO


def _quiet_boot(record):
    """Во время запуска прячет из консоли обычные INFO (в файлы они пишутся)."""
    if record.levelno >= logging.WARNING:
        if banner.booting:
            banner.problems += 1
        return True
    if banner.booting:
        key = _short_name(record)
        banner.seen[key] = banner.seen.get(key, "") + " " + record.getMessage()
    # при LOG_LEVEL = "DEBUG" показываем всё
    return not banner.booting or get_logger("log").isEnabledFor(logging.DEBUG)


def setup_logging(level=None):
    """Настраивает логи один раз. Повторные вызовы ничего не меняют."""
    global _configured

    if _configured:
        return

    _configured = True
    level = _resolve_level(level)

    root = logging.getLogger()
    root.setLevel(logging.WARNING)  # чужие библиотеки: только WARNING и выше

    for handler in list(root.handlers):
        root.removeHandler(handler)

    logging.getLogger(ROOT_NAME).setLevel(level)

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(_ConsoleFormatter(_supports_color(sys.stdout)))
    console.addFilter(_quiet_boot)
    root.addHandler(console)

    file_error = None

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)

        main_handler = RotatingFileHandler(
            MAIN_LOG,
            maxBytes=MAIN_LOG_BYTES,
            backupCount=MAIN_LOG_FILES,
            encoding="utf-8",
            delay=True,
        )
        main_handler.setLevel(level)
        main_handler.setFormatter(_FileFormatter())
        root.addHandler(main_handler)

        error_handler = RotatingFileHandler(
            ERROR_LOG,
            maxBytes=ERROR_LOG_BYTES,
            backupCount=ERROR_LOG_FILES,
            encoding="utf-8",
            delay=True,
        )
        error_handler.setLevel(logging.WARNING)
        error_handler.setFormatter(_FileFormatter())
        root.addHandler(error_handler)
    except OSError as error:
        file_error = error

    for noisy in ("telethon", "asyncio", "urllib3", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.captureWarnings(True)
    install_exception_hooks()

    log = get_logger("log")

    if file_error is not None:
        log.warning("Файловые логи недоступны, пишу только в консоль: %s", file_error)
    else:
        log.info(
            "Логи: %s (уровень %s)",
            LOG_DIR.name + "/",
            logging.getLevelName(level),
        )


def install_exception_hooks():
    """Необработанные исключения (в том числе в потоках) попадают в лог."""
    crash = get_logger("crash")

    def excepthook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        crash.critical("Необработанное исключение", exc_info=(exc_type, exc, tb))

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        crash.critical(
            "Необработанное исключение в потоке %s",
            getattr(args.thread, "name", "?"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = excepthook
    threading.excepthook = thread_hook


def install_asyncio_hook(loop=None):
    """Ошибки фоновых задач asyncio («Task exception was never retrieved»)."""
    loop = loop or asyncio.get_running_loop()
    log = get_logger("asyncio")

    def handler(_loop, context):
        exc = context.get("exception")
        message = context.get("message") or "Ошибка в asyncio"

        if isinstance(exc, asyncio.CancelledError):
            return

        if exc is not None:
            log.error(message, exc_info=(type(exc), exc, exc.__traceback__))
        else:
            log.error(message)

    loop.set_exception_handler(handler)


# ══════════════════════════════════════════════
# ЧТЕНИЕ ЛОГОВ (для /botlog)
# ══════════════════════════════════════════════

def read_entries(path=MAIN_LOG, limit=30, min_level=None, max_bytes=2_000_000):
    """Последние записи лога. Многострочные записи (трейсбеки) не рвутся.

    Возвращает список кортежей (дата, время, уровень, модуль, текст).
    """
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - max_bytes))
            data = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return []

    matches = list(_ENTRY_RE.finditer(data))
    entries = []

    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(data)
        day, clock, level, name = match.group(1, 2, 3, 4)
        text = data[match.end():end].rstrip("\n")
        entries.append((day, clock, level, name, text))

    if min_level:
        threshold = _LEVEL_RANK.get(min_level, 0)
        entries = [e for e in entries if _LEVEL_RANK.get(e[2], 0) >= threshold]

    return entries[-limit:]


def describe_logs():
    """Файлы логов: [(имя, размер в байтах)] — только существующие."""
    result = []

    for path in (MAIN_LOG, ERROR_LOG):
        try:
            result.append((path.name, path.stat().st_size))
        except OSError:
            continue

    return result


def chunk_text(text, limit=3500):
    """Режет длинный текст на части по строкам, влезающие в сообщение Telegram."""
    chunks = []

    while text:
        if len(text) <= limit:
            chunks.append(text)
            break

        cut = text.rfind("\n", 0, limit)

        if cut <= 0:
            cut = limit

        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")

    return chunks
