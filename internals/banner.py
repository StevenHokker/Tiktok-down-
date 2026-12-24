# -*- coding: utf-8 -*-
"""Оформление запуска в консоли: логотип, цвета и финальная панель.

Без терминала (или с NO_COLOR) всё печатается обычным текстом без цветов.
"""

import os
import platform
import re
import shutil
import sys
import time

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
# 256-цветный градиент: фиолетовый -> розовый -> оранжевый
_GRADIENT = (57, 93, 129, 165, 201, 200, 199, 198, 204, 210, 216)

_started = time.monotonic()

# Пока идёт запуск, консоль показывает только предупреждения и ошибки.
booting = False
problems = 0
seen = {}  # имя логгера -> его сообщения за время запуска

_PARTS = (
    ("Модули", (("rep", "Репутация"), ("treat", "Угощения"), ("marriage", "Браки"),
                ("mogbattle", "Могбатл"), ("tamagotchi", "Тамагочи"), ("human", "Как человек"))),
    ("Фоновые службы", (("keep_online", "Всегда в сети"), ("members", "Участники"),
                        ("site_sync", "Сайт"), ("avatars", "Аватарки"))),
)


def supports_color(stream=None):
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR"):
        return False
    try:
        return bool(stream.isatty())
    except Exception:
        return False


def width():
    """Ширина панели: под узкий экран телефона, но не шире 56."""
    return max(24, min(56, shutil.get_terminal_size((56, 24)).columns))


def paint(text, *codes):
    text = str(text)
    if not codes or not supports_color():
        return text
    return "".join(codes) + text + _RESET


def color(number):
    return f"\033[38;5;{number}m"


def gradient(text):
    if not supports_color():
        return text
    last = max(1, len(text) - 1)
    out = []
    for i, char in enumerate(text):
        out.append(color(_GRADIENT[i * (len(_GRADIENT) - 1) // last]) + char)
    return "".join(out) + _RESET


def rule():
    return gradient("━" * width())


def intro():
    global booting, problems, _started
    booting, problems, _started = True, 0, time.monotonic()
    seen.clear()
    print("\n" + paint("◌ Запускаюсь…", _DIM), flush=True)


def section(title):
    tail = "─" * max(0, width() - len(title) - 4)
    print()
    print(f"{paint('──', color(93))} {paint(title, _BOLD, color(207))} {paint(tail, color(93))}")


def _find(name, pattern):
    """Число из сообщения модуля, чтобы панель показывала настоящие настройки."""
    return re.search(pattern, seen.get(name, ""))


def ready(name, user_id, commands, chats, owners, log_dir):
    """Панель «всё запустилось»."""
    global booting
    booting = False
    seconds = time.monotonic() - _started

    def row(icon, label, value):
        print(f" {icon} {paint(f'{label:<10}', _DIM)}{value}")

    if problems:
        status = paint(f"▲ ЗАПУЩЕН, проблем: {problems}", _BOLD, color(214))
    else:
        status = paint("● ВСЁ РАБОТАЕТ", _BOLD, color(48))

    print()
    print(rule())
    print(f" {status}")
    print(" " + paint(f"{time.strftime('%d.%m.%Y  %H:%M')}  ·  старт за {seconds:.1f} сек", _DIM))
    print(rule())

    section("БОТ")
    row("👤", "Аккаунт", paint(name, _BOLD))
    row("🆔", "ID", user_id)
    if owners:
        row("👑", "Владелец", ", ".join("@" + owner for owner in owners))
    row("🧩", "Команды", paint(commands, _BOLD))
    row("💬", "Чаты", f"{paint(chats, _BOLD)} в белом списке")

    for title, parts in _PARTS:
        active = [(key, label) for key, label in parts if key in seen]
        if not active:
            continue
        section(f"{title.upper()} · {len(active)}")
        if title == "Модули":
            labels = [label for _, label in active]
            for i in range(0, len(labels), 2):
                print(" " + "".join(
                    paint("✔ ", color(48)) + f"{label:<16}" for label in labels[i:i + 2]
                ).rstrip())
            continue
        refresh = _find("members", r"раз в (\d+) час")
        notes = {
            "keep_online": "аккаунт онлайн",
            "members": f"кэш раз в {refresh[1]} ч" if refresh else "кэш",
            "site_sync": "автообновление",
            "avatars": "обновляются в фоне",
        }
        for key, label in active:
            print(f" {paint('✔', color(48))} {label:<15}{paint(notes[key], _DIM)}")

    limits = _find("human", r"не больше (\d+) сообщений в минуту на чат и (\d+)")
    if limits:
        section("АНТИСПАМ")
        row("🛡", "На чат", f"до {limits[1]} сообщ./мин")
        row("🌐", "Всего", f"до {limits[2]} сообщ./мин")

    section("СИСТЕМА")
    telethon = getattr(sys.modules.get("telethon"), "__version__", None)
    versions = f"Python {platform.python_version()}"
    if telethon:
        versions += f" · Telethon {telethon}"
    row("⚙", "Версии", versions)
    row("📁", "Логи", f"{log_dir}/")
    row("📋", "Журналы", paint("/cmdlog /botlog /сервис", color(216)))

    print()
    print(rule())
    print(" " + gradient("📥 Жду ссылки TikTok и YouTube"))
    print(flush=True)
