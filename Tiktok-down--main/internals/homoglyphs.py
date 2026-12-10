# -*- coding: utf-8 -*-
"""Подмена нескольких случайных символов в тексте на визуально похожие.

Заменяются только буквы, у которых есть двойник в другой раскладке
(кириллица <-> латиница). Все замены однокодовые и из BMP, поэтому длина
строки в UTF-16 не меняется и offsets у entities/форматирования не едут.

Не трогаются: ссылки, @упоминания, /команды, HTML-теги и сущности,
код в обратных кавычках, плейсхолдеры в фигурных скобках, цифры.
"""
import random
import re

# Кириллица -> латиница
_CYR_TO_LAT = {
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y",
    "і": "i", "к": "k", "м": "m", "т": "t", "н": "h", "в": "b",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O",
    "Р": "P", "С": "C", "Т": "T", "Х": "X", "У": "Y",
}
# Латиница -> кириллица (обратное направление)
_LAT_TO_CYR = {
    "a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х", "y": "у",
    "i": "і", "k": "к",
    "A": "А", "B": "В", "E": "Е", "H": "Н", "K": "К", "M": "М", "O": "О",
    "P": "Р", "C": "С", "T": "Т", "X": "Х", "Y": "У",
}

HOMOGLYPHS = {**_CYR_TO_LAT, **_LAT_TO_CYR}

# Участки, которые менять нельзя.
_PROTECTED = re.compile(
    r"https?://\S+"            # ссылки
    r"|www\.\S+"
    r"|t\.me/\S+"
    r"|(?<!\w)@\w+"            # @упоминания
    r"|(?<!\S)/\w+(?:@\w+)?"   # /команды
    r"|<[^>]*>"                # HTML-теги
    r"|&#?\w+;"                # HTML-сущности
    r"|`[^`]*`"                # код
    r"|\{[^{}]*\}",            # плейсхолдеры
    re.UNICODE,
)


def _protected_mask(text):
    mask = [False] * len(text)
    for m in _PROTECTED.finditer(text):
        for i in range(m.start(), m.end()):
            mask[i] = True
    return mask


def swap_chars(text, count=2, rng=random):
    """Вернуть text, где `count` случайных символов заменены на похожие.

    Если подходящих символов меньше, чем count, заменяется сколько есть.
    """
    if not isinstance(text, str) or count <= 0 or not text:
        return text
    mask = _protected_mask(text)
    candidates = [
        i for i, ch in enumerate(text)
        if ch in HOMOGLYPHS and not mask[i]
    ]
    if not candidates:
        return text
    chosen = rng.sample(candidates, min(count, len(candidates)))
    chars = list(text)
    for i in chosen:
        chars[i] = HOMOGLYPHS[chars[i]]
    return "".join(chars)


def _settings():
    """Настройки из config.py (необязательно): HOMOGLYPHS_ENABLED, HOMOGLYPHS_COUNT."""
    try:
        import config
    except Exception:
        return True, 2
    enabled = bool(getattr(config, "HOMOGLYPHS_ENABLED", True))
    try:
        count = int(getattr(config, "HOMOGLYPHS_COUNT", 2))
    except (TypeError, ValueError):
        count = 2
    return enabled, count


def apply(text, rng=random):
    """Применить подмену по настройкам из config.py."""
    enabled, count = _settings()
    if not enabled:
        return text
    return swap_chars(text, count, rng)
