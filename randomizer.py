import json
import random
import hashlib
import threading
import os
from pathlib import Path

STATE_FILE = Path(__file__).with_name("randomizer_state.json")
LOCK = threading.RLock()


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save_state(data):
    temp = STATE_FILE.with_suffix(".tmp")

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    os.replace(temp, STATE_FILE)


def make_id(item):
    raw = json.dumps(
        item,
        ensure_ascii=False,
        sort_keys=True,
        default=str
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def choice(category, items, chat_id=0):
    """
    Случайный выбор без повторений до исчерпания вариантов.

    category — название раздела.
    items — список вариантов.
    chat_id — ID чата для независимой истории.

    После исчерпания списка начинается новый перемешанный цикл.
    Последний вариант предыдущего цикла не повторяется первым.
    """

    items = list(items)

    if not items:
        raise ValueError("Список вариантов пуст!")

    if len(items) == 1:
        return items[0]

    with LOCK:
        state = load_state()

        key = f"{chat_id}:{category}"

        ids = [make_id(item) for item in items]

        saved = state.get(key, {})

        remaining = saved.get("remaining", [])
        last = saved.get("last")

        available = set(ids)

        remaining = [
            item_id for item_id in remaining
            if item_id in available
        ]

        if not remaining:
            remaining = ids.copy()
            random.shuffle(remaining)

            if len(remaining) > 1 and remaining[0] == last:
                remaining[0], remaining[1] = (
                    remaining[1],
                    remaining[0]
                )

        selected = remaining.pop(0)

        state[key] = {
            "remaining": remaining,
            "last": selected
        }

        save_state(state)

        index = ids.index(selected)

        return items[index]


def random_choice(category, items, chat_id=0):
    return choice(category, items, chat_id)


def reset(category=None, chat_id=None):
    """Сброс истории одного раздела или всех разделов."""

    with LOCK:
        state = load_state()

        if category is None and chat_id is None:
            state.clear()

        elif category is not None and chat_id is not None:
            state.pop(f"{chat_id}:{category}", None)

        elif category is not None:
            suffix = f":{category}"
            state = {
                k: v for k, v in state.items()
                if not k.endswith(suffix)
            }

        elif chat_id is not None:
            prefix = f"{chat_id}:"
            state = {
                k: v for k, v in state.items()
                if not k.startswith(prefix)
            }

        save_state(state)


def remaining(category, items, chat_id=0):
    """Количество вариантов до следующего перемешивания."""

    with LOCK:
        state = load_state()
        saved = state.get(f"{chat_id}:{category}", {})
        available = {make_id(item) for item in items}

        return len([
            item for item in saved.get("remaining", [])
            if item in available
        ])
