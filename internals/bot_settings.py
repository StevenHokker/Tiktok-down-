"""Настройки, которые меняются командами (/фразы, /human) и переживают перезапуск."""
import json
from pathlib import Path

FILE = Path(__file__).resolve().parent / "bot_settings.json"
_cache = {}          # путь -> настройки: speed_factor() спрашивает их на каждый ответ


def load():
    data = _cache.get(FILE)
    if data is None:
        try:
            data = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        _cache[FILE] = data
    return data


def save(key, value):
    """value=None убирает настройку: снова действует значение по умолчанию."""
    data = dict(load())
    if value is None:
        data.pop(key, None)
    else:
        data[key] = value
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)
    _cache[FILE] = data


def phrases_on(chat_id):
    return chat_id not in load().get("phrases_off", [])


def set_phrases(chat_id, on):
    off = set(load().get("phrases_off", []))
    off.discard(chat_id) if on else off.add(chat_id)
    save("phrases_off", sorted(off))


def tiktok_on(chat_id):
    return chat_id not in load().get("tiktok_off", [])


def set_tiktok(chat_id, on):
    off = set(load().get("tiktok_off", []))
    off.discard(chat_id) if on else off.add(chat_id)
    save("tiktok_off", sorted(off))
