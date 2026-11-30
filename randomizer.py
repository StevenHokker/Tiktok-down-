
import json
import random
import hashlib
import os
import threading
from pathlib import Path
from functools import lru_cache

STATE_FILE = Path(__file__).with_name("randomizer_state.json")
_LOCK = threading.RLock()
_STATE_CACHE = None


def _load():
    global _STATE_CACHE

    if _STATE_CACHE is None:
        try:
            data = json.loads(
                STATE_FILE.read_text(encoding="utf-8")
            )
            _STATE_CACHE = data if isinstance(data, dict) else {}
        except (OSError, ValueError, TypeError):
            _STATE_CACHE = {}

    return _STATE_CACHE


def _save(data):
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            separators=(",", ":")
        ),
        encoding="utf-8"
    )
    os.replace(temp, STATE_FILE)


@lru_cache(maxsize=8192)
def _cached_hash(raw):
    return hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()


def _key(item, index):
    raw = json.dumps(
        item, ensure_ascii=False,
        sort_keys=True, default=str
    )
    return _cached_hash(raw) + ":" + str(index)


def choice(category, items, chat_id=0):
    items = list(items)

    if not items:
        raise ValueError(f"Пустой список: {category}")

    if len(items) == 1:
        return items[0]

    ids = [_key(item, i) for i, item in enumerate(items)]
    id_to_index = {identifier: i for i, identifier in enumerate(ids)}
    ids_set = set(ids)
    key = f"{chat_id}:{category}"

    with _LOCK:
        state = _load()
        saved = state.get(key, {})

        remaining = [
            x for x in saved.get("remaining", [])
            if x in ids_set
        ]

        seen = [
            x for x in saved.get("seen", [])
            if x in ids_set
        ]

        seen_set = set(seen)

        last = saved.get("last")

        new_ids = [x for x in ids if x not in seen_set]

        if new_ids:
            random.shuffle(new_ids)
            remaining.extend(new_ids)
            seen.extend(new_ids)

        if not remaining:
            remaining = ids.copy()
            random.shuffle(remaining)

            if len(remaining) > 1 and remaining[0] == last:
                remaining[0], remaining[1] = (
                    remaining[1], remaining[0]
                )

            seen = ids.copy()

        selected = remaining.pop(0)

        state[key] = {
            "remaining": remaining,
            "seen": seen,
            "last": selected
        }

        _save(state)

        return items[id_to_index[selected]]


def reset(category=None, chat_id=None):
    with _LOCK:
        state = _load()

        if category is None and chat_id is None:
            state.clear()

        elif category is not None and chat_id is not None:
            state.pop(f"{chat_id}:{category}", None)

        elif category is not None:
            keys = [
                k for k in state
                if k.endswith(f":{category}")
            ]
            for k in keys:
                state.pop(k, None)

        else:
            keys = [
                k for k in state
                if k.startswith(f"{chat_id}:")
            ]
            for k in keys:
                state.pop(k, None)

        _save(state)


def remaining(category, items, chat_id=0):
    with _LOCK:
        state = _load()
        saved = state.get(f"{chat_id}:{category}", {})
        return len(saved.get("remaining", []))


def sample(category, items, k, chat_id=0):
    """Выбирает k разных элементов с общей историей."""
    items = list(items)

    if k < 0 or k > len(items):
        raise ValueError("Некорректный размер выборки")
    if k == 0:
        return []
    if k == 1:
        return [choice(category, items, chat_id)]

    ids = [_key(item, i) for i, item in enumerate(items)]
    id_to_index = {identifier: i for i, identifier in enumerate(ids)}
    ids_set = set(ids)
    key = f"{chat_id}:{category}"
    selected = []

    with _LOCK:
        state = _load()
        saved = state.get(key, {})

        remaining = [
            x for x in saved.get("remaining", [])
            if x in ids_set
        ]

        seen = [
            x for x in saved.get("seen", [])
            if x in ids_set
        ]

        seen_set = set(seen)
        last = saved.get("last")

        new_ids = [x for x in ids if x not in seen_set]

        if new_ids:
            random.shuffle(new_ids)
            remaining.extend(new_ids)
            seen.extend(new_ids)

        for _ in range(k):
            available = [x for x in remaining if x not in selected]

            if not available:
                remaining = [x for x in ids if x not in selected]
                random.shuffle(remaining)

                if len(remaining) > 1 and remaining[0] == last:
                    remaining[0], remaining[1] = remaining[1], remaining[0]

                seen = ids.copy()
                available = remaining

            picked = available[0]
            remaining.remove(picked)
            selected.append(picked)
            last = picked

        state[key] = {
            "remaining": remaining,
            "seen": seen,
            "last": last
        }

        _save(state)

    return [items[id_to_index[x]] for x in selected]


def choice_grouped(category, items, group_key, subgroup_key, chat_id=0):
    """Выбирает элемент без повторения групп до завершения их цикла."""
    items = list(items)
    if not items:
        raise ValueError(f"Пустой список: {category}")

    groups = {}
    for item in items:
        group = str(item[group_key])
        subgroup = str(item[subgroup_key])
        groups.setdefault(group, {}).setdefault(subgroup, []).append(item)

    if not groups:
        raise ValueError(f"Нет групп: {category}")

    key = f"{chat_id}:{category}:grouped"

    with _LOCK:
        state = _load()
        saved = state.get(key, {})

        group_names = list(groups)
        seen_groups = [
            x for x in saved.get("seen_groups", [])
            if x in groups
        ]

        available_groups = [
            x for x in group_names if x not in seen_groups
        ]

        if not available_groups:
            available_groups = group_names[:]
            seen_groups = []

        random.shuffle(available_groups)

        last_group = saved.get("last_group")
        if len(available_groups) > 1 and available_groups[0] == last_group:
            available_groups[0], available_groups[1] = (
                available_groups[1], available_groups[0]
            )

        group = available_groups[0]
        seen_groups.append(group)

        subgroups = groups[group]
        seen_subgroups = saved.get("seen_subgroups", {})
        used_subgroups = [
            x for x in seen_subgroups.get(group, [])
            if x in subgroups
        ]

        available_subgroups = [
            x for x in subgroups if x not in used_subgroups
        ]

        if not available_subgroups:
            available_subgroups = list(subgroups)
            seen_subgroups[group] = []

        subgroup = random.choice(available_subgroups)
        seen_subgroups.setdefault(group, []).append(subgroup)

        candidates = subgroups[subgroup]
        seen_items = saved.get("seen_items", {})
        used_items = set(seen_items.get(group, []))

        available_items = [
            item for item in candidates
            if str(item["id"]) not in used_items
        ]

        if not available_items:
            available_items = candidates[:]
            seen_items[group] = []

        last_item = saved.get("last_item")
        if len(available_items) > 1:
            without_last = [
                item for item in available_items
                if str(item["id"]) != last_item
            ]
            if without_last:
                available_items = without_last

        selected = random.choice(available_items)
        seen_items.setdefault(group, []).append(str(selected["id"]))

        state[key] = {
            "seen_groups": seen_groups,
            "seen_subgroups": seen_subgroups,
            "seen_items": seen_items,
            "last_group": group,
            "last_item": str(selected["id"]),
        }

        _save(state)
        return selected
