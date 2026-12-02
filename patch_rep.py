import shutil
import sys
from pathlib import Path

found = sorted(Path(".").rglob("reputation.py"))
if not found:
    sys.exit("❌ reputation.py не найден. Запусти из папки проекта (где main.py).")
path = found[0]
src = path.read_text(encoding="utf-8")

if "rep_signals" in src:
    sys.exit("ℹ️ Патч уже применён.")


def cut(text, start, end, new, label):
    """Заменяет кусок от start (включая) до end (не включая)."""
    i = text.find(start)
    j = text.find(end, i + 1) if i != -1 else -1
    if i == -1 or j == -1:
        sys.exit(f"❌ Не нашёл блок: {label}. Файл отличается от ожидаемого, ничего не изменено.")
    return text[:i] + new + text[j:]


def swap(text, old, new, label):
    if text.count(old) != 1:
        sys.exit(f"❌ Не нашёл место: {label}. Файл отличается от ожидаемого, ничего не изменено.")
    return text.replace(old, new)


# ── 1. Константы ────────────────────────────────────────
CONSTS = r'''# ── Авторитет ───────────────────────────────────────────
AUTH_START = 50          # стартовый авторитет (шкала 0..100)
AUTH_MIN = 0
AUTH_MAX = 100
CLEAN_BONUS = 0.1        # + к авторитету за честную оценку (было 0.4: можно было нафармить)
PRAISE_BONUS = 0.3       # + авторитет цели за плюс от НОВОГО для неё человека (× вес)
AUTH_BONUS = (           # (авторитет не ниже, бонус к весу оценки); иначе +0
    (90, 0.3),
    (75, 0.2),
    (60, 0.1),
)
COOLDOWN_TIERS = (       # (авторитет ниже, кулдаун в сек); иначе VOTE_COOLDOWN
    (15, 90),
    (30, 45),
)
LABEL = "🎭 Накрутчик"
LABEL_BELOW = 15         # метка только при очень низком авторитете (повторные нарушения)
REP_PENALTY = 0          # системный минус к репутации за накрутку (0 = выключен)
# ── Вес оценки = (доверие + бонус авторитета) × пара × смягчение ──
HALF_LIFE_DAYS = 45      # через сколько дней вес оценки падает вдвое
TENURE_TIERS = ((14, 1.0), (3, 0.8), (0, 0.6))   # (дней в чате не меньше, доверие)
DIVERSITY_TIERS = ((8, 0.2), (3, 0.1))           # (разных людей поставили плюс, добавка)
DIRTY_TIERS = ((0.6, 0.6), (0.35, 0.8))          # (доля флагнутых оценок, множитель)
CLEAN_LOOKBACK = 20      # сколько последних оценок смотрим на чистоту
TRUST_MAX = 1.3          # потолок доверия без бонуса авторитета
VOICE_MAX = 1.5          # потолок веса одной оценки (доверие + бонус)
PAIR_WINDOW = 14 * 86400 # окно «пары» оценщик → цель
PAIR_DECAY = 0.6         # каждая следующая оценка той же цели весит меньше
PAIR_FLOOR = 0.2         # ниже этого пара не опускается
PAIR_CAP = 1.5           # МАКС. суммарный вклад одного человека в одну цель за окно
RECIPROCAL_FACTOR = 0.6  # плюс в ответ на плюс за 7 дней
RECIPROCAL_WINDOW = 7 * 86400
TARGET_NEG_DAY_CAP = 4.0 # МАКС. сумма минусов, которую цель получает за сутки
TARGET_POS_DAY_CAP = 8.0 # МАКС. сумма плюсов, которую цель получает за сутки
NEG_DAILY_LIMIT = 8      # минусов от одного человека за 24 часа (из DAILY_LIMIT)
MIN_WEIGHT = 0.1         # минимальный вес оценки (лимиты влияния могут опустить ниже)

# ── Лестница реакций на подозрение ──────────────────────
SOFT_FACTOR = 0.6        # слабый сигнал, 1-й раз: вес ниже, без сообщений и штрафов
WARN_FACTOR = 0.3        # сильный сигнал, 1-й раз: вес ниже + предупреждение, без штрафа
FLAG_FACTOR = 0.2        # повторные эпизоды за неделю
EPISODE_WINDOW = 7 * 86400
EPISODE_BUCKET = 900     # сигналы в пределах 15 минут = один эпизод
PENALTY_FROM_EPISODE = 2 # штраф авторитету только со 2-го эпизода за неделю
AUTH_PENALTY_CAP = 8     # максимум штрафа к авторитету за одну оценку
AUTH_PENALTY_DAY_CAP = 12  # максимум штрафа к авторитету за сутки
CREDIT_FACTOR = 0.4      # штраф × это для людей с чистой историей
CREDIT_DAYS = 14         # «кредит доверия»: в чате не меньше дней…
CREDIT_VOTES = 15        # …поставил не меньше оценок…
CREDIT_MAX_DIRTY = 0.1   # …и доля подозрительных не больше
ESTABLISHED_DAYS = 7     # «свой» человек (не участвует в сговоре по умолчанию)
ESTABLISHED_VOTES = 5
RECOVER_PER_HOUR = 1.0   # самовосстановление авторитета (до AUTH_START)
RECOVER_QUIET_SEC = 3600 # сколько без нарушений до начала восстановления

# ── Признаки накрутки ───────────────────────────────────
MUTUAL_MIN = 3           # 1. взаимные плюсы: по стольку с каждой стороны…
MUTUAL_WINDOW = 86400    #    …за это время
CONC_MIN = 8             # 2. оценок за сутки, чтобы считать долю…
CONC_SHARE = 0.75        #    …одной цели больше этой доли = накрутка
CONC_WINDOW = 86400
PILE_MIN = 4             # 4. минусов одной цели от разных людей…
PILE_WINDOW = 900        #    …за это время (сек); считается, только если среди них много «чужих»
RETALIATION_SEC = 40     # 5. минус в ответ на минус быстрее, чем за N сек
RHYTHM_VOTES = 8         # 6. столько оценок подряд…
RHYTHM_SLACK = 4         #    …с паузой не больше кулдауна + N сек = «бот»
SELECT_MIN = 8           # 8. выбор жертв: минимум однотипных оценок…
SELECT_LOOKBACK = 10     #    …из последних стольких…
SELECT_SHARE = 0.9       #    …доля «удобных» целей…
SELECT_TARGETS_MIN = 3   #    …и минимум разных целей
SUCK_AUTH = 70           #    плюсует только тех, у кого авторитет ≥ этого
NEWBIE_VOTES = 5         #    минусует только тех, кто получил оценок меньше

# код: (описание, штраф к авторитету, сильный сигнал?)
# Слабые сигналы не трогают людей с «кредитом доверия» вообще.
SIGNALS = {
    "mutual": ("взаимный обмен плюсами", 6, True),
    "focus": ("оценки одному человеку", 4, False),
    "pile": ("серия минусов одной цели", 6, True),
    "retaliation": ("ответка", 3, False),
    "rhythm": ("ритм бота", 5, True),
    "select": ("выбор жертв", 4, False),
}
LEVELS = {
    "quiet": "вес снижен тихо",
    "warn": "предупреждение, штрафа нет",
    "penalty": "штраф авторитета",
}
# ────────────────────────────────────────────────────────

'''
src = cut(src, "# ── Авторитет ──", "RANKS = [", CONSTS, "константы")

# ── 2. Пороги отрицательных рангов (отодвигаем) ─────────
for old, new in (("(-4, ", "(-6, "), ("(-9, ", "(-12, "), ("(-16, ", "(-20, "),
                 ("(-24, ", "(-30, "), ("(-34, ", "(-42, ")):
    src = swap(src, old, new, f"ранг {old}")

# ── 3. База: новая колонка и таблица сигналов ───────────
DB_ANCHOR = '        db.execute("""\n            CREATE TABLE IF NOT EXISTS reputation_migrations ('
DB_NEW = r'''        if "raw_weight" not in columns:
            db.execute(
                "ALTER TABLE vote_events ADD COLUMN raw_weight REAL"
            )

        db.execute("""
            CREATE TABLE IF NOT EXISTS rep_signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                voter_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                codes TEXT NOT NULL,
                level TEXT NOT NULL,
                penalty REAL NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_rep_signals
            ON rep_signals(chat_id, voter_id, created_at)
        """)

'''
src = swap(src, DB_ANCHOR, DB_NEW + DB_ANCHOR, "init_db")

# ── 4. Вес оценки: история, лимиты влияния ──────────────
WEIGHT = r'''def voter_history(db, chat_id, user_id, now):
    """Стаж, число поставленных оценок и доля подозрительных."""
    first = db.execute("""
        SELECT MIN(created_at) FROM vote_events
        WHERE chat_id = ? AND (voter_id = ? OR target_id = ?)
    """, (chat_id, user_id, user_id)).fetchone()[0]
    cast = db.execute("""
        SELECT COUNT(*) FROM vote_events
        WHERE chat_id = ? AND voter_id = ?
    """, (chat_id, user_id)).fetchone()[0]
    rows = db.execute("""
        SELECT flagged FROM vote_events
        WHERE chat_id = ? AND voter_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT ?
    """, (chat_id, user_id, CLEAN_LOOKBACK)).fetchall()
    dirty = sum(r[0] for r in rows) / len(rows) if len(rows) >= 5 else 0.0
    return {
        "days": (now - first) / 86400 if first else 0,
        "cast": cast,
        "dirty": dirty,
    }


def is_established(h):
    return h["days"] >= ESTABLISHED_DAYS and h["cast"] >= ESTABLISHED_VOTES


def has_credit(h):
    """Кредит доверия: долгая чистая история."""
    return (
        h["days"] >= CREDIT_DAYS
        and h["cast"] >= CREDIT_VOTES
        and h["dirty"] <= CREDIT_MAX_DIRTY
    )


def base_weight(db, chat_id, voter_id, target_id, value, now, auth):
    """Вес до смягчений и лимитов: (доверие + бонус) с потолком × пара."""
    weight = trust_for(db, chat_id, voter_id, now) + bonus_for(auth)
    weight = min(VOICE_MAX, weight)
    return weight * pair_factor(db, chat_id, voter_id, target_id, value, now)


def apply_caps(db, chat_id, voter_id, target_id, value, now, weight):
    """Лимиты влияния: на пару оценщик→цель и на цель за сутки."""
    used = db.execute("""
        SELECT COALESCE(SUM(weight), 0) FROM vote_events
        WHERE chat_id = ? AND voter_id = ? AND target_id = ?
          AND value = ? AND created_at > ?
    """, (chat_id, voter_id, target_id, value, now - PAIR_WINDOW)).fetchone()[0]
    weight = min(weight, max(0.0, PAIR_CAP - used))

    day_cap = TARGET_NEG_DAY_CAP if value == -1 else TARGET_POS_DAY_CAP
    used = db.execute("""
        SELECT COALESCE(SUM(weight), 0) FROM vote_events
        WHERE chat_id = ? AND target_id = ? AND value = ?
          AND voter_id <> 0 AND created_at > ?
    """, (chat_id, target_id, value, now - 86400)).fetchone()[0]
    return min(weight, max(0.0, day_cap - used))


def calc_weight(db, chat_id, voter_id, target_id, value, now, auth, flagged):
    weight = base_weight(db, chat_id, voter_id, target_id, value, now, auth)
    if flagged:
        weight *= FLAG_FACTOR
    weight = apply_caps(
        db, chat_id, voter_id, target_id, value, now,
        max(MIN_WEIGHT, weight),
    )
    return round(weight, 3)


'''
src = cut(src, "def calc_weight(", "def cooldown_for(", WEIGHT, "calc_weight")

# ── 5. Детектор и обработка оценки ──────────────────────
LOGIC = r'''def detect_cheating(db, chat_id, voter_id, target_id, value, now, cooldown):
    """Список кодов признаков накрутки для оценки, которую ставят сейчас."""
    flags = []
    hist = voter_history(db, chat_id, voter_id, now)
    credit = has_credit(hist)

    # 1. Взаимный обмен плюсами
    if value == 1:
        back = db.execute("""
            SELECT COUNT(*) FROM vote_events
            WHERE chat_id = ? AND voter_id = ? AND target_id = ?
              AND value = 1 AND created_at > ?
        """, (chat_id, target_id, voter_id, now - MUTUAL_WINDOW)).fetchone()[0]
        forth = db.execute("""
            SELECT COUNT(*) FROM vote_events
            WHERE chat_id = ? AND voter_id = ? AND target_id = ?
              AND value = 1 AND created_at > ?
        """, (chat_id, voter_id, target_id, now - MUTUAL_WINDOW)).fetchone()[0]

        if back >= MUTUAL_MIN and forth + 1 >= MUTUAL_MIN:
            flags.append("mutual")

    # 2. Слишком большая доля оценок одному человеку (слабый сигнал)
    if not credit:
        rows = db.execute("""
            SELECT target_id, COUNT(*) AS n
            FROM vote_events
            WHERE chat_id = ? AND voter_id = ? AND created_at > ?
            GROUP BY target_id
        """, (chat_id, voter_id, now - CONC_WINDOW)).fetchall()
        total = sum(r["n"] for r in rows) + 1
        to_target = sum(r["n"] for r in rows if r["target_id"] == target_id) + 1

        if total >= CONC_MIN and to_target / total > CONC_SHARE:
            flags.append("focus")

    if value == -1:
        # 4. Серия минусов от разных людей: накрутка, только если среди
        #    них много «чужих» (новички) и сам оценщик тоже не «свой».
        #    Толпа давних участников = обычная реакция чата.
        voters = [
            r[0] for r in db.execute("""
                SELECT DISTINCT voter_id FROM vote_events
                WHERE chat_id = ? AND target_id = ? AND value = -1
                  AND voter_id <> 0 AND voter_id <> ? AND created_at > ?
            """, (chat_id, target_id, voter_id, now - PILE_WINDOW))
        ]

        if len(voters) + 1 >= PILE_MIN and not is_established(hist):
            strangers = sum(
                1 for u in voters
                if not is_established(voter_history(db, chat_id, u, now))
            )
            if (strangers + 1) / (len(voters) + 1) >= 0.5:
                flags.append("pile")

        # 5. Ответка: минус в ответ на минус (слабый сигнал)
        if not credit:
            revenge = db.execute("""
                SELECT 1 FROM vote_events
                WHERE chat_id = ? AND voter_id = ? AND target_id = ?
                  AND value = -1 AND created_at > ?
                LIMIT 1
            """, (chat_id, target_id, voter_id, now - RETALIATION_SEC)).fetchone()

            if revenge:
                flags.append("retaliation")

    # 6. Ритм бота: серия оценок строго через кулдаун
    stamps = [
        r[0] for r in db.execute("""
            SELECT created_at FROM vote_events
            WHERE chat_id = ? AND voter_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
        """, (chat_id, voter_id, RHYTHM_VOTES - 1))
    ]

    if len(stamps) == RHYTHM_VOTES - 1:
        line = [now] + stamps
        gaps = [line[i] - line[i + 1] for i in range(len(line) - 1)]
        if all(gap <= cooldown + RHYTHM_SLACK for gap in gaps):
            flags.append("rhythm")

    # 8. Выбор жертв (слабый сигнал)
    if not credit:
        rows = db.execute("""
            SELECT target_id FROM vote_events
            WHERE chat_id = ? AND voter_id = ? AND value = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
        """, (chat_id, voter_id, value, SELECT_LOOKBACK - 1)).fetchall()
        targets = [target_id] + [r[0] for r in rows]

        if len(targets) >= SELECT_MIN and len(set(targets)) >= SELECT_TARGETS_MIN:
            if value == 1:
                hits = sum(
                    1 for t in targets
                    if authority_now(db, chat_id, t, now) >= SUCK_AUTH
                )
            else:
                hits = sum(
                    1 for t in targets
                    if received_count(db, chat_id, t) < NEWBIE_VOTES
                )

            if hits / len(targets) >= SELECT_SHARE:
                flags.append("select")

    return flags


def process_vote(db, chat_id, voter_id, target_id, value, now,
                 voter_name="Пользователь", target_name="Пользователь"):
    """Проверяет и записывает оценку. Вызывать внутри транзакции.

    result["level"]: clean / quiet / warn / penalty
      quiet   — слабый сигнал впервые: вес ниже, ни слова, ни штрафа
      warn    — сильный сигнал впервые: вес ниже + предупреждение, без штрафа
      penalty — повтор за неделю: штраф авторитету (с кредитом доверия мягче)
    """
    result = {
        "refusal": None,
        "flags": [],
        "weight": 1,
        "penalty": 0,
        "authority": 0.0,
        "level": "clean",
        "capped": False,
    }

    auth = authority_now(db, chat_id, voter_id, now)
    result["authority"] = auth
    result["auth_before"] = auth
    cooldown = cooldown_for(auth)

    # Кулдаун — между ЛЮБЫМИ оценками, а не только одному человеку.
    last = db.execute("""
        SELECT created_at
        FROM vote_events
        WHERE chat_id = ? AND voter_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
    """, (chat_id, voter_id)).fetchone()

    if last and now - last["created_at"] < cooldown:
        left = cooldown - (now - last["created_at"])
        extra = ""
        if cooldown > VOTE_COOLDOWN:
            extra = f"\nКулдаун увеличен до {cooldown} сек из-за низкого авторитета."
        result["refusal"] = (
            f"⏳ Не так быстро!\n\n"
            f"Следующую оценку можно поставить через {left} сек.{extra}"
        )
        return result

    daily = db.execute("""
        SELECT COUNT(*) AS total
        FROM vote_events
        WHERE chat_id = ? AND voter_id = ? AND created_at > ?
    """, (chat_id, voter_id, now - 86400)).fetchone()["total"]

    if daily >= DAILY_LIMIT:
        result["refusal"] = (
            f"🚫 Лимит исчерпан!\n\n"
            f"Максимум {DAILY_LIMIT} оценок за 24 часа. Отдохни 😌"
        )
        return result

    if value == -1:
        negs = db.execute("""
            SELECT COUNT(*) FROM vote_events
            WHERE chat_id = ? AND voter_id = ? AND value = -1
              AND created_at > ?
        """, (chat_id, voter_id, now - 86400)).fetchone()[0]

        if negs >= NEG_DAILY_LIMIT:
            result["refusal"] = (
                f"🚫 Лимит минусов!\n\n"
                f"Максимум {NEG_DAILY_LIMIT} минусов за 24 часа. Минус — это серьёзно 🙏"
            )
            return result

    flags = detect_cheating(
        db, chat_id, voter_id, target_id, value, now, cooldown
    )

    prior_pair = db.execute("""
        SELECT COUNT(*) FROM vote_events
        WHERE chat_id = ? AND voter_id = ? AND target_id = ? AND created_at > ?
    """, (chat_id, voter_id, target_id, now - PAIR_WINDOW)).fetchone()[0]

    raw = base_weight(db, chat_id, voter_id, target_id, value, now, auth)

    level, factor = "clean", 1.0
    if flags:
        strong = any(SIGNALS[f][2] for f in flags)
        episodes = db.execute("""
            SELECT COUNT(DISTINCT created_at / ?) FROM rep_signals
            WHERE chat_id = ? AND voter_id = ? AND created_at > ?
        """, (EPISODE_BUCKET, chat_id, voter_id,
              now - EPISODE_WINDOW)).fetchone()[0]
        this_bucket = db.execute("""
            SELECT 1 FROM rep_signals
            WHERE chat_id = ? AND voter_id = ? AND created_at / ? = ?
            LIMIT 1
        """, (chat_id, voter_id, EPISODE_BUCKET,
              now // EPISODE_BUCKET)).fetchone()
        if not this_bucket:
            episodes += 1

        if episodes >= PENALTY_FROM_EPISODE:
            level, factor = "penalty", FLAG_FACTOR
        elif strong:
            level, factor = "warn", WARN_FACTOR
        else:
            level, factor = "quiet", SOFT_FACTOR

    wanted = max(MIN_WEIGHT, raw * factor)
    weight = apply_caps(
        db, chat_id, voter_id, target_id, value, now, wanted
    )
    result["capped"] = weight < wanted - 0.001
    weight = round(weight, 3)
    marked = level in ("warn", "penalty")

    db.execute("""
        INSERT INTO vote_events(
            chat_id, voter_id, target_id, value, created_at,
            weight, flagged, raw_weight
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (chat_id, voter_id, target_id, value, now, weight,
          1 if marked else 0, round(raw, 3) if flags else None))

    db.execute("""
        INSERT INTO profiles(chat_id, user_id, name)
        VALUES (?, ?, ?)
        ON CONFLICT(chat_id, user_id)
        DO UPDATE SET name = excluded.name
    """, (chat_id, target_id, target_name))

    penalty = 0.0
    if level == "penalty":
        penalty = min(AUTH_PENALTY_CAP, sum(SIGNALS[f][1] for f in flags))
        if has_credit(voter_history(db, chat_id, voter_id, now)):
            penalty *= CREDIT_FACTOR
        spent = db.execute("""
            SELECT COALESCE(SUM(penalty), 0) FROM rep_signals
            WHERE chat_id = ? AND voter_id = ? AND created_at > ?
        """, (chat_id, voter_id, now - 86400)).fetchone()[0]
        penalty = round(min(penalty, max(0.0, AUTH_PENALTY_DAY_CAP - spent)), 1)

        if penalty > 0:
            result["authority"] = change_authority(
                db, chat_id, voter_id, -penalty, now, flagged=True
            )

        if REP_PENALTY:
            db.execute("""
                INSERT INTO vote_events(
                    chat_id, voter_id, target_id, value, created_at,
                    weight, flagged
                )
                VALUES (?, 0, ?, -1, ?, ?, 0)
            """, (chat_id, voter_id, now, REP_PENALTY))
            db.execute("""
                INSERT INTO profiles(chat_id, user_id, name)
                VALUES (?, ?, ?)
                ON CONFLICT(chat_id, user_id)
                DO UPDATE SET name = excluded.name
            """, (chat_id, voter_id, voter_name))
    elif level == "clean":
        result["authority"] = change_authority(
            db, chat_id, voter_id, CLEAN_BONUS, now
        )
        # Авторитет растёт и от того, что тебя ценят новые для тебя люди.
        if value == 1 and prior_pair == 0 and weight > 0:
            change_authority(
                db, chat_id, target_id, PRAISE_BONUS * min(1.0, weight), now
            )

    if flags:
        db.execute("""
            INSERT INTO rep_signals(
                chat_id, voter_id, target_id, codes, level, penalty, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (chat_id, voter_id, target_id, ",".join(flags),
              level, penalty, now))

    result["flags"] = flags
    result["weight"] = weight
    result["level"] = level
    result["penalty"] = penalty
    return result


'''
src = cut(src, "def detect_cheating(", "async def react(", LOGIC, "detect_cheating/process_vote")

# ── 6. Сообщения в чате ─────────────────────────────────
NOTICE = r'''            level = result.get("level")
            if level in ("warn", "penalty"):
                reasons = ", ".join(SIGNALS[f][0] for f in flags)
                new_auth = result["authority"]
                if level == "warn":
                    notice = (
                        f"⚠️ {voter_name}: {reasons}. "
                        f"Вес оценки снижен, штрафа нет."
                    )
                else:
                    if is_cheater(new_auth):
                        warn = "Ты помечен как накрутчик ⚠️"
                    elif cooldown_for(new_auth) > VOTE_COOLDOWN:
                        warn = f"Кулдаун вырос до {cooldown_for(new_auth)} сек ⚠️"
                    else:
                        warn = "Ещё раз, и авторитет просядет сильнее ⚠️"
                    if result["penalty"]:
                        head = (
                            f"Авторитет −{result['penalty']} "
                            f"(теперь {round(new_auth)})\n"
                        )
                    else:
                        head = "Вес оценки снижен.\n"
                    notice = f"🎭 {voter_name}: {reasons}. {head}{warn}"
                await say(event, notice, auto_delete=True)

'''
src = cut(
    src,
    "            if flags:\n                reasons = ",
    "            positive, negative = get_stats(chat_id, target_id)\n            balance = positive - negative\n            old_rank",
    NOTICE,
    "сообщение о накрутке",
)
src = swap(
    src,
    "            if flags:\n                return\n\n            # Обычная оценка",
    '            if level in ("warn", "penalty"):\n                return\n\n            # Обычная оценка',
    "ранний выход",
)
src = swap(
    src,
    'if abs(weight - 1) > 0.05 else ""',
    'if abs(weight - 1) > 0.05 or result.get("capped") else ""',
    "строка веса",
)
src = swap(
    src,
    'f"⚖️ Вес оценки: {weight:.2f}\\n"',
    'f"⚖️ Вес оценки: {weight:.2f}"\n                + (" (лимит влияния)" if result.get("capped") else "")\n                + "\\n"',
    "текст веса",
)

# ── 7. Команды /repcase и /repforgive ───────────────────
COMMANDS = r'''    @client.on(events.NewMessage(pattern=r"^/repcase(?:@\w+)?$"))
    async def reputation_case(event):
        if not event.is_group:
            return

        reply = await event.get_reply_message()
        user = await reply.get_sender() if reply else await event.get_sender()

        if not user:
            user = await my_user(event.client)

        if not user:
            return

        now = int(time.time())
        name = getattr(user, "first_name", None) or "Пользователь"

        with connect() as db:
            auth = authority_now(db, event.chat_id, user.id, now)
            rows = db.execute("""
                SELECT codes, level, penalty, created_at FROM rep_signals
                WHERE chat_id = ? AND voter_id = ? AND created_at > ?
                ORDER BY created_at DESC LIMIT 5
            """, (event.chat_id, user.id, now - EPISODE_WINDOW)).fetchall()

        lines = [f"🔍 {name}: авторитет {round(auth)}/100"]

        if not rows:
            lines.append("За 7 дней срабатываний антинакрутки нет ✅")
        else:
            for r in rows:
                reasons = ", ".join(
                    SIGNALS[c][0] for c in r["codes"].split(",") if c in SIGNALS
                )
                mins = max(1, (now - r["created_at"]) // 60)
                ago = f"{mins} мин" if mins < 120 else f"{mins // 60} ч"
                lines.append(
                    f"• {ago} назад: {reasons} — {LEVELS.get(r['level'], r['level'])}"
                )

        await say(event, "\n".join(lines), auto_delete=True)

    @client.on(events.NewMessage(pattern=r"^/repforgive(?:@\w+)?$"))
    async def reputation_forgive(event):
        if not event.is_group:
            return

        me = await my_user(event.client)
        my_id = getattr(me, "id", None)
        is_owner = bool(getattr(event, "out", False)) or (
            my_id is not None and event.sender_id == my_id
        )
        if not is_owner:
            return

        reply = await event.get_reply_message()
        if reply is None or reply.sender_id is None:
            await say(event, "↩️ Ответь командой на сообщение того, кого прощаем.",
                      auto_delete=True)
            return

        user_id = reply.sender_id
        now = int(time.time())

        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "DELETE FROM rep_signals WHERE chat_id = ? AND voter_id = ?",
                (event.chat_id, user_id),
            )
            db.execute("""
                UPDATE vote_events
                SET weight = COALESCE(raw_weight, weight),
                    raw_weight = NULL, flagged = 0
                WHERE chat_id = ? AND voter_id = ? AND raw_weight IS NOT NULL
            """, (event.chat_id, user_id))
            db.execute("""
                DELETE FROM vote_events
                WHERE chat_id = ? AND voter_id = 0 AND target_id = ?
            """, (event.chat_id, user_id))
            score = max(float(AUTH_START),
                        authority_now(db, event.chat_id, user_id, now))
            db.execute("""
                INSERT INTO authority(chat_id, user_id, score, updated_at, last_flag_at)
                VALUES (?, ?, ?, ?, 0)
                ON CONFLICT(chat_id, user_id) DO UPDATE SET
                    score = excluded.score,
                    updated_at = excluded.updated_at,
                    last_flag_at = 0
            """, (event.chat_id, user_id, score, now))

        await say(event, f"🕊 Прощено: авторитет {round(score)}, веса оценок возвращены.",
                  auto_delete=True)

'''
src = swap(
    src,
    '    print("⚖️ Модуль репутации загружен")',
    COMMANDS + '    print("⚖️ Модуль репутации загружен")',
    "регистрация команд",
)

# ── 8. Запись с бэкапом и проверкой синтаксиса ──────────
backup = path.with_name("reputation.py.bak")
shutil.copy2(path, backup)
path.write_text(src, encoding="utf-8")

try:
    compile(src, str(path), "exec")
except SyntaxError as error:
    shutil.copy2(backup, path)
    sys.exit(f"❌ Ошибка синтаксиса ({error}). Файл возвращён из бэкапа.")

print(f"✅ Готово: {path}")
print(f"💾 Бэкап: {backup}")
print("▶️ Перезапусти бота: pkill -9 -f main.py && nohup python main.py > bot.log 2>&1 &")
