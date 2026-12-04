import json
import random
import hashlib
import sqlite3
import threading

from pathlib import Path
from functools import lru_cache
from contextlib import contextmanager

from администрирование.bot_logging import get_logger

log = get_logger("randomizer")

DB_FILE = Path(__file__).with_name("randomizer_state.sqlite3")

LEGACY_FILE = Path(__file__).with_name("randomizer_state.json")

_LOCK = threading.RLock()


@contextmanager
def _db():
    conn = sqlite3.connect(str(DB_FILE), timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA synchronous=NORMAL")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _init():
    with _db() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""
            CREATE TABLE IF NOT EXISTS randomizer_state (
                state_key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        count = db.execute(
            "SELECT COUNT(*) FROM randomizer_state"
        ).fetchone()[0]

        if count == 0 and LEGACY_FILE.exists():
            try:
                legacy = json.loads(
                    LEGACY_FILE.read_text(encoding="utf-8")
                )

                if isinstance(legacy, dict):
                    db.executemany(
                        """
                        INSERT OR REPLACE INTO randomizer_state
                        (state_key, value)
                        VALUES (?, ?)
                        """,
                        [
                            (
                                str(key),
                                json.dumps(
                                    value,
                                    ensure_ascii=False,
                                    separators=(",", ":")
                                )
                            )
                            for key, value in legacy.items()
                        ]
                    )

                    log.info(
                        "Перенесено записей из старого формата: %d",
                        len(legacy),
                    )

            except (OSError, ValueError, TypeError) as exc:
                raise RuntimeError(
                    f"Ошибка переноса истории: {exc}"
                ) from exc


@lru_cache(maxsize=8192)
def _cached_hash(raw):
    return hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()


def _key(item, index):
    raw = json.dumps(
        item,
        ensure_ascii=False,
        sort_keys=True,
        default=str
    )
    return _cached_hash(raw) + ":" + str(index)


def _get(db, key):
    row = db.execute(
        "SELECT value FROM randomizer_state WHERE state_key=?",
        (key,)
    ).fetchone()

    if not row:
        return {}

    try:
        value = json.loads(row[0])
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def _put(db, key, value):
    db.execute(
        """
        INSERT INTO randomizer_state (state_key, value)
        VALUES (?, ?)
        ON CONFLICT(state_key)
        DO UPDATE SET value=excluded.value
        """,
        (
            key,
            json.dumps(
                value,
                ensure_ascii=False,
                separators=(",", ":")
            )
        )
    )


def choice(category, items, chat_id=0):
    items = list(items)

    if not items:
        raise ValueError(f"Пустой список: {category}")

    if len(items) == 1:
        return items[0]

    ids = [_key(item, i) for i, item in enumerate(items)]
    id_to_index = dict(zip(ids, range(len(ids))))
    ids_set = set(ids)

    key = f"{chat_id}:{category}"

    with _LOCK:
        with _db() as db:
            saved = _get(db, key)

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

            new_ids = [
                x for x in ids if x not in seen_set
            ]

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

            _put(db, key, {
                "remaining": remaining,
                "seen": seen,
                "last": selected
            })

    return items[id_to_index[selected]]


def reset(category=None, chat_id=None):
    with _LOCK:
        with _db() as db:
            if category is None and chat_id is None:
                db.execute("DELETE FROM randomizer_state")

            elif category is not None and chat_id is not None:
                db.execute(
                    "DELETE FROM randomizer_state WHERE state_key=?",
                    (f"{chat_id}:{category}",)
                )

            elif category is not None:
                db.execute(
                    "DELETE FROM randomizer_state WHERE state_key LIKE ?",
                    (f"%:{category}",)
                )

            else:
                db.execute(
                    "DELETE FROM randomizer_state WHERE state_key LIKE ?",
                    (f"{chat_id}:%",)
                )


def remaining(category, items, chat_id=0):
    with _LOCK:
        with _db() as db:
            saved = _get(db, f"{chat_id}:{category}")
            return len(saved.get("remaining", []))


def sample(category, items, k, chat_id=0):
    items = list(items)

    if k < 0 or k > len(items):
        raise ValueError("Некорректный размер выборки")

    if k == 0:
        return []

    if k == 1:
        return [choice(category, items, chat_id)]

    ids = [_key(item, i) for i, item in enumerate(items)]
    id_to_index = dict(zip(ids, range(len(ids))))
    ids_set = set(ids)

    key = f"{chat_id}:{category}"
    selected = []

    with _LOCK:
        with _db() as db:
            saved = _get(db, key)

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

            new_ids = [
                x for x in ids if x not in seen_set
            ]

            if new_ids:
                random.shuffle(new_ids)
                remaining.extend(new_ids)
                seen.extend(new_ids)

            for _ in range(k):
                available = [
                    x for x in remaining if x not in selected
                ]

                if not available:
                    remaining = [
                        x for x in ids if x not in selected
                    ]
                    random.shuffle(remaining)

                    if len(remaining) > 1 and remaining[0] == last:
                        remaining[0], remaining[1] = (
                            remaining[1], remaining[0]
                        )

                    seen = ids.copy()
                    available = remaining

                picked = available[0]
                remaining.remove(picked)

                selected.append(picked)
                last = picked

            _put(db, key, {
                "remaining": remaining,
                "seen": seen,
                "last": last
            })

    return [items[id_to_index[x]] for x in selected]


def choice_grouped(category, items, group_key, subgroup_key, chat_id=0):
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
        with _db() as db:
            saved = _get(db, key)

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

            if (
                len(available_groups) > 1
                and available_groups[0] == last_group
            ):
                available_groups[0], available_groups[1] = (
                    available_groups[1],
                    available_groups[0]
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
            seen_items.setdefault(group, []).append(
                str(selected["id"])
            )

            _put(db, key, {
                "seen_groups": seen_groups,
                "seen_subgroups": seen_subgroups,
                "seen_items": seen_items,
                "last_group": group,
                "last_item": str(selected["id"])
            })

    return selected


_init()
