"""Игровая логика тамагочи без Telegram и без картинок.

Центральная механика: раз в 20 минут (TICK_SECONDS) оценивается активность чата за
этот интервал, HP питомца меняется по таблице, начисляется опыт. Интервал обрабатывается
ровно один раз: запись статистики с ключом (питомец, начало интервала) и условное
обновление last_tick не дают начислить или списать HP повторно.
"""
import json
import math
import random
import re
import time

from . import assets, settings, store

# Чаты, где сейчас есть живой питомец (чтобы не писать в базу сообщения чужих чатов).
_alive = set()

DEFAULT_NAMES = ["Тест-1", "Тест-2", "Тест-3"]      # только если names.json пропал


# ───────────── характеристики ─────────────

def stage_for_xp(xp):
    stage = settings.STAGES[0]
    for name, need in zip(settings.STAGES, settings.STAGE_XP):
        if xp >= need:
            stage = name
    return stage


def level_for_xp(xp):
    return min(settings.MAX_LEVEL, 1 + math.isqrt(max(0, int(xp)) // settings.LEVEL_XP_STEP))


def state_for_hp(hp):
    for low, state in settings.STATE_BANDS:
        if hp >= low:
            return state
    return "dead"


def format_age(seconds):
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days} д {hours} ч"
    if hours:
        return f"{hours} ч {minutes} мин"
    return f"{minutes} мин"


def pet_view(row, now=None, died_at=None):
    """Всё, что нужно показать о питомце. Работает и для живого, и для умершего."""
    now = int(now if now is not None else time.time())
    keys = row.keys()
    hp = row["hp"] if "hp" in keys else 0
    end = died_at if died_at is not None else now
    xp = row["xp"]
    return {
        "id": row["id"],
        "chat_id": row["chat_id"],
        "name": row["name"],
        "look": row["look"],
        "hp": hp,
        "xp": xp,
        "level": level_for_xp(xp),
        "stage": stage_for_xp(xp),
        "state": state_for_hp(hp),
        "born_at": row["born_at"],
        "age": max(0, end - row["born_at"]),
        "died_at": died_at,
    }


# ───────────── оценка сообщений ─────────────

_URL_RE = re.compile(r"https?://\S+", re.I)
_JUNK_RE = re.compile(r"[\W_]+", re.UNICODE)
_STRETCH_RE = re.compile(r"(.)\1{2,}")


def normalize_text(text):
    t = _URL_RE.sub("link", (text or "").lower().replace("ё", "е"))
    t = _JUNK_RE.sub("", t)
    return _STRETCH_RE.sub(r"\1", t)


def message_weight(text, media_id=None, forwarded=False):
    """(подпись для поиска повторов, базовый вес сообщения)."""
    text = (text or "").strip()
    norm = normalize_text(text)
    if norm:
        if len(norm) < settings.MIN_MEANINGFUL_CHARS:
            weight = settings.W_SHORT
        elif len(norm) >= 8 and len(set(norm)) <= 2:
            weight = settings.W_LOWDIV
        else:
            weight = settings.W_TEXT
        sig = "t:" + norm
    elif media_id is not None:
        sig, weight = "m:" + str(media_id), settings.W_MEDIA
    elif text:
        sig, weight = "s:" + text, settings.W_SHORT        # одни смайлики и знаки
    else:
        sig, weight = "m:other", settings.W_MEDIA
    if forwarded:
        weight *= settings.W_FORWARD
    return sig, weight


def record_message(chat_id, user_id, ts, text, media_id=None, forwarded=False, now=None):
    """Записывает сообщение в активность. Возвращает учтённый вес (0 для повторов)."""
    if chat_id not in _alive:
        return None
    now = int(now if now is not None else time.time())
    ts = min(int(ts), now)
    sig, weight = message_weight(text, media_id, forwarded)
    with store.db() as conn:
        if weight > 0 and store.seen_recently(conn, chat_id, user_id, sig, ts - settings.REPEAT_WINDOW):
            weight = settings.W_REPEAT
        store.add_activity(conn, chat_id, user_id, ts, weight, sig)
    return weight


DAY = 86400


def age_params(age):
    """Множители сложности для возраста age (секунды): пороги, потери, восстановление."""
    d = max(0.0, age) / DAY
    return {
        "score": 1.0 + (d / settings.AGE_SCALE_DAYS) ** settings.AGE_SCALE_POWER,
        "drain": 1.0 + (d / settings.AGE_LOSS_DAYS) ** settings.AGE_LOSS_POWER,
        "gain": settings.AGE_GAIN_FLOOR + (1.0 - settings.AGE_GAIN_FLOOR) / (1.0 + (d / settings.AGE_GAIN_DAYS) ** settings.AGE_GAIN_POWER),
    }


def _round_half_up(x):
    return int(math.floor(x + 0.5))


def hp_delta_for(level, age=0):
    """Изменение HP за расчёт: базовая таблица, пересчитанная под возраст.

    Потери никогда не округляются до нуля: недостаточная активность всегда стоит здоровья.
    """
    base = settings.HP_DELTA[level]
    p = age_params(age)
    if base > 0:
        return _round_half_up(base * p["gain"])
    return -max(1, _round_half_up(-base * p["drain"]))


def activity_rules(age=0):
    """Пороги уровней активности для питомца возраста age: (название, очки, участники)."""
    mult = age_params(age)["score"]
    return [(name, round(min_score * mult, 2), min_users) for name, min_score, min_users in settings.ACTIVITY_RULES]


def survival_hint(age=0):
    """Минимальная активность, при которой HP не падает: (уровень, очки, участники)."""
    rules = {name: (score, users) for name, score, users in activity_rules(age)}
    for level in reversed(settings.LEVEL_ORDER):
        if level in rules and hp_delta_for(level, age) >= 0:
            return level, rules[level][0], rules[level][1]
    name = settings.ACTIVITY_RULES[0][0]
    return name, rules[name][0], rules[name][1]


def need_summary(age=0):
    """Требование «чтобы не слабеть» человеческими словами: (сообщений за 20 минут, человек)."""
    _, score, users = survival_hint(age)
    people = max(users, -(-int(math.ceil(score)) // 3))        # один человек даёт не больше USER_CAP очков
    return int(math.ceil(score)), people


def evaluate_activity(per_user, age=0):
    """per_user: {user_id: вес за окно}. Возвращает уровень, очки и число участников.

    age: возраст питомца в секундах. Чем он старше, тем выше пороги очков (settings.AGE_SCALE_*).
    """
    weights = {u: w for u, w in per_user.items() if w and w > 0}
    if not weights:
        return {"level": "none", "score": 0.0, "users": 0, "top_share": 0.0}
    cap = settings.USER_CAP
    eff = {u: cap * (1 - math.exp(-w / cap)) for u, w in weights.items()}
    score = sum(eff.values())
    users = sum(1 for w in weights.values() if w >= settings.ACTIVE_USER_MIN_WEIGHT)
    top_share = max(eff.values()) / score

    level = "very_low"
    for name, min_score, min_users in activity_rules(age):
        if score >= min_score and users >= min_users:
            level = name
            break
    order = settings.LEVEL_ORDER
    if level in order[:3] and users >= 2 and top_share > settings.SHARE_LIMIT:
        level = order[order.index(level) + 1]              # один человек тащит чат: на ступень ниже
    return {"level": level, "score": round(score, 2), "users": users, "top_share": round(top_share, 2)}


# ───────────── создание питомца ─────────────

def load_names():
    try:
        data = json.loads(settings.NAMES_FILE.read_text("utf-8"))
        names = [str(n) for n in data.get("names", []) if str(n).strip()]
        looks = {str(k): str(v) for k, v in (data.get("looks") or {}).items()}
    except Exception:
        names, looks = [], {}
    return (names or list(DEFAULT_NAMES)), looks


def init():
    """Подготовка базы и списка чатов с живыми питомцами."""
    with store.db() as conn:
        _alive.clear()
        _alive.update(r["chat_id"] for r in store.all_pets(conn))


def chat_has_pet(chat_id):
    return chat_id in _alive


def create_pet(chat_id, now=None, rng=random):
    """Заводит питомца. None, если в чате уже есть живой."""
    now = int(now if now is not None else time.time())
    names, looks = load_names()
    with store.db() as conn:
        taken = store.living_names(conn)
        pool = [n for n in names if n not in taken] or names     # все заняты: повторы разрешены
        name = rng.choice(pool)
        look = looks.get(name)
        if look is None or not assets.is_known(look):
            look = rng.choice(assets.random_pool())
        pet = store.insert_pet(conn, chat_id, name, look, now)
    if pet is not None:
        _alive.add(chat_id)
    return pet


def current_pet(chat_id):
    with store.db() as conn:
        return store.get_pet(conn, chat_id)


def add_interaction(chat_id, pet_id, user_id, kind, now=None):
    """Только запись в историю: на игровые характеристики не влияет."""
    with store.db() as conn:
        store.add_interaction(conn, chat_id, pet_id, user_id, kind, int(now if now is not None else time.time()))


def interact(chat_id, user_id, kind, now=None):
    """/покормить, /погладить, /поиграть: немного опыта и кулдаун. Здоровье не трогаем никогда.

    Возвращает {"status": "no_pet" | "cooldown" | "ok", ...}. Всё в одной транзакции.
    """
    now = int(now if now is not None else time.time())
    xp_gain = settings.ACTION_XP[kind]
    with store.db() as conn:
        with store.tx(conn):
            pet = store.get_pet(conn, chat_id)
            if pet is None:
                return {"status": "no_pet"}
            who = user_id if settings.COOLDOWN_PER_USER else None
            last = store.last_interaction_ts(conn, pet["id"], kind, who)
            if last is not None and now - last < settings.ACTION_COOLDOWN:
                return {"status": "cooldown", "wait": settings.ACTION_COOLDOWN - (now - last), "row": pet}
            xp = pet["xp"] + xp_gain
            conn.execute("UPDATE pets SET xp=? WHERE id=?", (xp, pet["id"]))
            store.add_interaction(conn, chat_id, pet["id"], user_id, kind, now)
            new_stage = stage_for_xp(xp)
            if new_stage != stage_for_xp(pet["xp"]):
                store.add_evolution(conn, pet["id"], chat_id, new_stage, now)
            row = store.get_pet(conn, chat_id)
    return {"status": "ok", "row": row, "xp_gain": xp_gain}


# ───────────── расчёт раз в 20 минут ─────────────

def mark_startup(now=None):
    """При запуске: если бот долго не работал, запоминаем простой."""
    now = int(now if now is not None else time.time())
    with store.db() as conn:
        last = store.get_meta(conn, settings.HEARTBEAT_KEY)
        if last is not None and now - int(last) > settings.DOWNTIME_MIN_GAP:
            store.add_gap(conn, int(last), now)
        store.set_meta(conn, settings.HEARTBEAT_KEY, now)


def heartbeat(now=None):
    with store.db() as conn:
        store.set_meta(conn, settings.HEARTBEAT_KEY, int(now if now is not None else time.time()))


def _observed_seconds(conn, start, end):
    missing = 0
    for g_start, g_end in store.gaps(conn):
        missing += max(0, min(end, g_end) - max(start, g_start))
    return (end - start) - min(missing, end - start)


def _process_one(conn, pet_id, now):
    """Один час одного питомца. None, если считать пока нечего."""
    with store.tx(conn):
        pet = conn.execute("SELECT * FROM pets WHERE id=?", (pet_id,)).fetchone()
        if pet is None:
            return None
        start = pet["last_tick"]
        end = start + settings.TICK_SECONDS
        if end + settings.TICK_GRACE > now:
            return None

        per_user, raw = store.activity_between(conn, pet["chat_id"], start, end)
        observed = _observed_seconds(conn, start, end)
        skipped = (not settings.COUNT_DOWNTIME) and observed < settings.MIN_OBSERVED_SHARE * settings.TICK_SECONDS
        if skipped:
            ev = {"level": "none", "score": 0.0, "users": 0}
            delta = xp_gain = 0
        else:
            age = start + settings.TICK_SECONDS / 2.0 - pet["born_at"]       # возраст в середине интервала
            ev = evaluate_activity(per_user, age)
            delta = hp_delta_for(ev["level"], age)
            xp_gain = settings.XP_GAIN[ev["level"]]

        hp_before = pet["hp"]
        hp = max(0, min(settings.MAX_HP, hp_before + delta))
        died = hp <= 0
        if died:
            xp_gain = 0
        xp = pet["xp"] + xp_gain
        new_stage = stage_for_xp(xp)
        evolved = new_stage if (not died and new_stage != stage_for_xp(pet["xp"])) else None

        conn.execute(
            "INSERT INTO activity_stats (pet_id, chat_id, interval_start, interval_end, messages, weight, "
            "users, score, level, hp_before, hp_delta, xp_gain, skipped) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pet["id"], pet["chat_id"], start, end, raw, round(sum(per_user.values()), 3), ev["users"],
             ev["score"], "skipped" if skipped else ev["level"], hp_before, hp - hp_before, xp_gain, int(skipped)),
        )
        cur = conn.execute(
            "UPDATE pets SET hp=?, xp=?, last_tick=?, last_level=?, last_delta=? WHERE id=? AND last_tick=?",
            (hp, xp, end, "skipped" if skipped else ev["level"], hp - hp_before, pet["id"], start),
        )
        if cur.rowcount != 1:
            raise RuntimeError("час уже обработан")           # откат: повторного начисления не будет
        if evolved:
            store.add_evolution(conn, pet["id"], pet["chat_id"], evolved, end)      # цикл сообщит в чат
        if died:
            conn.execute(
                "INSERT INTO graveyard (id, chat_id, name, look, born_at, died_at, xp, level, stage) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (pet["id"], pet["chat_id"], pet["name"], pet["look"], pet["born_at"], end, xp,
                 level_for_xp(xp), stage_for_xp(xp)),
            )
            conn.execute("DELETE FROM pets WHERE id=?", (pet["id"],))
        return {"pet_id": pet["id"], "chat_id": pet["chat_id"], "died": died, "level": ev["level"],
                "skipped": skipped, "hp": hp, "xp": xp, "age": end - pet["born_at"], "evolved": evolved, "notice": None}


def _decide_notice(conn, pet_id, hp, xp, now):
    """Редкое сообщение о самочувствии: None, "warn", "crit" или "recover".

    Состояние эпизода (0 обычно, 1 предупредили, 2 сказали «при смерти») и время последнего сообщения
    лежат в meta. Эпизод сбрасывается, только когда питомец поправился до NOTICE_RECOVER_HP.
    """
    key = f"notice:{pet_id}"
    level, last_ts = 0, 0
    raw = store.get_meta(conn, key)
    if raw:
        try:
            level, last_ts = (int(x) for x in raw.split(":"))
        except ValueError:
            level, last_ts = 0, 0
    kind = None
    if hp >= settings.NOTICE_RECOVER_HP:
        if level > 0:
            kind, level = "recover", 0
    elif hp < settings.NOTICE_CRIT_HP:
        if level < 2 and now - last_ts >= settings.NOTICE_CRIT_GAP:
            kind, level = "crit", 2
    elif hp < settings.NOTICE_WARN_HP:
        if level < 1 and now - last_ts >= settings.NOTICE_MIN_GAP:
            kind, level = "warn", 1
    if kind:
        store.set_meta(conn, key, f"{level}:{now}")
    return kind


def tick(now=None):
    """Обрабатывает все созревшие часы всех питомцев. Возвращает список результатов.

    В последнем результате по каждому живому питомцу может быть "notice": редкое сообщение
    о самочувствии (см. _decide_notice).
    """
    now = int(now if now is not None else time.time())
    results = []
    with store.db() as conn:
        for pet in store.all_pets(conn):
            last = None
            while True:
                try:
                    res = _process_one(conn, pet["id"], now)
                except Exception:
                    break
                if res is None:
                    break
                results.append(res)
                last = res
                if res["died"]:
                    _alive.discard(res["chat_id"])
                    store.del_meta(conn, f"notice:{pet['id']}")
                    break
            if last is not None and not last["died"]:
                kind = _decide_notice(conn, pet["id"], last["hp"], last["xp"], now)
                if kind:
                    msgs, people = need_summary(last["age"])
                    last["notice"] = {"kind": kind, "hp": last["hp"], "stage": stage_for_xp(last["xp"]),
                                      "need_msgs": msgs, "need_users": people}
        store.prune(conn, now)
    return results


def kill_pet(chat_id, now=None):
    """Досрочная смерть (команда /killpet). Возвращает вид убитого питомца или None, если живого нет.

    Запись сразу помечается как «сообщено»: о смерти расскажет сама команда, а не часовой цикл.
    """
    now = int(now if now is not None else time.time())
    with store.db() as conn:
        with store.tx(conn):
            pet = conn.execute("SELECT * FROM pets WHERE chat_id=?", (chat_id,)).fetchone()
            if pet is None:
                return None
            conn.execute(
                "INSERT INTO graveyard (id, chat_id, name, look, born_at, died_at, xp, level, stage, notified) "
                "VALUES (?,?,?,?,?,?,?,?,?,1)",
                (pet["id"], pet["chat_id"], pet["name"], pet["look"], pet["born_at"], now, pet["xp"],
                 level_for_xp(pet["xp"]), stage_for_xp(pet["xp"])),
            )
            conn.execute("DELETE FROM pets WHERE id=?", (pet["id"],))
            store.del_meta(conn, f"notice:{pet['id']}")
    _alive.discard(chat_id)
    view = pet_view({"id": pet["id"], "chat_id": pet["chat_id"], "name": pet["name"], "look": pet["look"],
                     "xp": pet["xp"], "born_at": pet["born_at"], "hp": 0}, died_at=now)
    view["killed"] = True
    return view


def pending_evolutions():
    with store.db() as conn:
        return store.unnotified_evolutions(conn)


def mark_evolution_notified(evo_id):
    with store.db() as conn:
        store.mark_evolution_notified(conn, evo_id)


def graveyard_rows(chat_id):
    with store.db() as conn:
        return store.graveyard(conn, chat_id)


def pending_deaths():
    with store.db() as conn:
        return store.unnotified_deaths(conn)


def mark_notified(pet_id):
    with store.db() as conn:
        store.mark_notified(conn, pet_id)
