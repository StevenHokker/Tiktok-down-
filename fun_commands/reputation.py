import asyncio
import random
import sqlite3
import time
from pathlib import Path

from telethon import events
from telethon.tl.functions.messages import SendReactionRequest
from telethon.tl.types import ReactionEmoji
from administration.bot_logging import get_logger
from internals import blocked_users

log = get_logger("rep")


DB = Path(__file__).with_name("reputation.db")

# ── Настройки (меняй здесь) ─────────────────────────────
VOTE_COOLDOWN = 30       # сек между ЛЮБЫМИ двумя оценками одного человека
DAILY_LIMIT = 20         # всего оценок (+ и -) от одного человека за 24 часа
TOP_SIZE = 10            # сколько людей показывать в /reptop
AUTO_DELETE_SEC = 30     # через сколько удалять короткие служебные ответы

# ── Авторитет ───────────────────────────────────────────
AUTH_START = 50          # стартовый авторитет (шкала 0..100)
AUTH_MIN = 0
AUTH_MAX = 100
CLEAN_BONUS = 0.1        # + к авторитету за честную оценку (было 0.4: можно было нафармить)
PRAISE_BONUS = 0.3       # + авторитет цели за плюс от НОВОГО для неё человека (× вес)
AUTH_BONUS = (           # (авторитет не ниже, бонус к весу оценки); иначе +0
    (90, 0.5),
    (75, 0.35),
    (60, 0.2),
)
COOLDOWN_TIERS = (       # (авторитет ниже, кулдаун в сек); иначе VOTE_COOLDOWN
    (15, 90),
    (30, 45),
)
LABEL = "🎭 Накрутчик"
LABEL_BELOW = 15         # метка только при очень низком авторитете (повторные нарушения)
REP_PENALTY = 0          # системный минус к репутации за накрутку (0 = выключен)
# ── Вес оценки = (доверие + бонус авторитета) × пара × смягчение ──
HALF_LIFE_DAYS = 90      # через сколько дней вес оценки падает вдвое
TENURE_TIERS = ((7, 1.6), (1, 1.4), (0, 1.2))   # (дней в чате не меньше, доверие)
DIVERSITY_TIERS = ((8, 0.3), (3, 0.15))           # (разных людей поставили плюс, добавка)
DIRTY_TIERS = ((0.6, 0.6), (0.35, 0.8))          # (доля флагнутых оценок, множитель)
CLEAN_LOOKBACK = 20      # сколько последних оценок смотрим на чистоту
TRUST_MAX = 2.0          # потолок доверия без бонуса авторитета
VOICE_MAX = 2.2          # потолок веса одной оценки (доверие + бонус)
PAIR_WINDOW = 14 * 86400 # окно «пары» оценщик → цель
PAIR_DECAY = 0.7         # каждая следующая оценка той же цели весит меньше
PAIR_FLOOR = 0.3         # ниже этого пара не опускается
PAIR_CAP = 6.0           # МАКС. суммарный вклад одного человека в одну цель за окно
RECIPROCAL_FACTOR = 0.6  # плюс в ответ на плюс за 7 дней
RECIPROCAL_WINDOW = 7 * 86400
TARGET_NEG_DAY_CAP = 12.0 # МАКС. сумма минусов, которую цель получает за сутки
TARGET_POS_DAY_CAP = 20.0 # МАКС. сумма плюсов, которую цель получает за сутки
NEG_DAILY_LIMIT = 8      # минусов от одного человека за 24 часа (из DAILY_LIMIT)
MIN_WEIGHT = 0.2         # минимальный вес оценки (лимиты влияния могут опустить ниже)
BASE_WEIGHT_BONUS = 2.0  # прибавка к весу каждой оценки (доверие + авторитет считаются отдельно, с потолком VOICE_MAX)
NEWBIE_TIERS = ((7, 1.0), (3, 0.85), (1, 0.65), (0, 0.4))  # (дней в чате не меньше, множитель веса): новичок весит меньше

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

RANKS = [
    (80, "🪐 Вселенная чата"),
    (50, "🌟 Икона чата"),
    (38, "🏆 Столп чата"),
    (25, "👑 Легенда"),
    (19, "💎 Звезда"),
    (15, "🥇 Авторитет"),
    (14, "🔥 Любимчик"),
    (12, "🥈 Уважаемый"),
    (9, "😎 Проверенный"),
    (6, "🤝 Свой в доску"),
    (4, "🙂 Приятный"),
    (2, "👀 Замечен"),
    (0, "⚖️ Серая мышь"),
    (-4, "👁 Подозрительный"),
    (-7, "🗑 Мутный тип"),
    (-9, "🌪 Баламут"),
    (-11, "🤡 Токсик"),
    (-13, "☣️ Яд чата"),
    (-15, "🚷 Изгой"),
    (-18, "🧟 Проклятый"),
    (-21, "💀 Абсолютное зло"),
    (-28, "👹 Исчадие чата"),
    (-1000000000, "☠️ Враг народа"),
]

RANK_UP = [
    "🎉 {name} → {rank}",
    "🚀 {name} → {rank}",
    "🔥 {name} → {rank}",
]

RANK_DOWN = [
    "📉 {name} → {rank}",
    "🪂 {name} → {rank}",
    "😬 {name} → {rank}",
]

UP_TIPS = [
    "Так держать! 💪",
    "Растёшь на глазах 🚀",
    "Отличный путь, продолжай 🔥",
    "Чат тебя ценит 👏",
]

DOWN_TIPS = [
    "Осторожнее ⚠️",
    "Ещё шаг вниз, и будет хуже 😬",
    "Пора сбавить тон ⚠️",
    "Исправляйся, пока не поздно 🙏",
]

MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def init_db():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS votes (
                chat_id INTEGER NOT NULL,
                voter_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                value INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY(chat_id, voter_id, target_id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS vote_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                voter_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                value INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                weight INTEGER NOT NULL DEFAULT 1,
                flagged INTEGER NOT NULL DEFAULT 0
            )
        """)

        # Старые базы: добавляем вес оценки и пометку накрутки.
        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(vote_events)")
        }
        if "weight" not in columns:
            db.execute(
                "ALTER TABLE vote_events "
                "ADD COLUMN weight INTEGER NOT NULL DEFAULT 1"
            )
        if "flagged" not in columns:
            db.execute(
                "ALTER TABLE vote_events "
                "ADD COLUMN flagged INTEGER NOT NULL DEFAULT 0"
            )

        if "raw_weight" not in columns:
            db.execute(
                "ALTER TABLE vote_events ADD COLUMN raw_weight REAL"
            )

        # Откуда начисление: NULL — оценка или старый системный штраф; bonus/marriage/admin — интерфейс grant().
        if "source" not in columns:
            db.execute("ALTER TABLE vote_events ADD COLUMN source TEXT")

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

        db.execute("""
            CREATE TABLE IF NOT EXISTS reputation_migrations (
                name TEXT PRIMARY KEY
            )
        """)

        migrated = db.execute("""
            SELECT 1 FROM reputation_migrations
            WHERE name = 'legacy_votes'
        """).fetchone()

        if not migrated:
            db.execute("""
                INSERT INTO vote_events
                    (chat_id, voter_id, target_id, value, created_at)
                SELECT chat_id, voter_id, target_id, value, created_at
                FROM votes
            """)

            db.execute("""
                INSERT INTO reputation_migrations(name)
                VALUES ('legacy_votes')
            """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS profiles (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                PRIMARY KEY(chat_id, user_id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS authority (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                score REAL NOT NULL,
                updated_at INTEGER NOT NULL,
                last_flag_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(chat_id, user_id)
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_rep_target
            ON vote_events(chat_id, target_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_rep_voter
            ON vote_events(chat_id, voter_id, created_at)
        """)


def get_rank(balance):
    for threshold, title in RANKS:
        if balance >= threshold:
            return title
    return RANKS[-1][1]


def get_overall_rank(positive, negative):
    return get_rank(positive - negative)


def get_stats(chat_id, user_id):
    """Плюсы и минусы цели: вес оценки с затуханием по времени."""
    now = int(time.time())
    positive = negative = 0.0

    with connect() as db:
        rows = db.execute("""
            SELECT value, weight, created_at FROM vote_events
            WHERE chat_id = ? AND target_id = ?
        """, (chat_id, user_id)).fetchall()

    for row in rows:
        w = decayed(row["weight"], row["created_at"], now)
        if row["value"] == 1:
            positive += w
        else:
            negative += w

    return round(positive, 1), round(negative, 1)


def get_balance(chat_id, user_id):
    """Баланс репутации (плюсы − минусы). Единая точка входа для других модулей."""
    positive, negative = get_stats(chat_id, user_id)
    return positive - negative


def grant(chat_id, user_id, amount, source="bonus", reason=""):
    """Начисление или списание репутации не от человека (автор 0). Плюс — amount > 0, минус — amount < 0.

    source помечает происхождение: bonus, marriage, admin. Начисление затухает как обычные оценки.
    """
    amount = float(amount)
    if amount == 0:
        return
    with connect() as db:
        db.execute("""
            INSERT INTO vote_events(
                chat_id, voter_id, target_id, value, created_at, weight, flagged, source
            )
            VALUES (?, 0, ?, ?, ?, ?, 0, ?)
        """, (chat_id, user_id, 1 if amount > 0 else -1, int(time.time()), abs(amount), source))
    if reason:
        log.info("Репутация %s: %+g (%s, %s)", user_id, amount, source, reason)


def grant_bonus(chat_id, user_id, amount):
    """Старое имя: плюс к репутации. Оставлено для совместимости."""
    grant(chat_id, user_id, amount, source="bonus")


# Блокировщики оценок: другие модули (браки) регистрируют функцию
# fn(chat_id, voter_id, target_id) -> текст отказа с {name} или None.
VOTE_BLOCKERS = []


def register_vote_blocker(fn):
    if fn not in VOTE_BLOCKERS:
        VOTE_BLOCKERS.append(fn)


def vote_block_reason(chat_id, voter_id, target_id):
    for fn in VOTE_BLOCKERS:
        try:
            reason = fn(chat_id, voter_id, target_id)
        except Exception:
            log.warning("Блокировщик оценок упал", exc_info=True)
            continue
        if reason:
            return reason
    return None


def next_rank(balance):
    """Ближайший ранг выше текущего: (порог, название) или None."""
    for threshold, title in reversed(RANKS):
        if threshold > balance:
            return threshold, title
    return None


def rank_icon(balance):
    return get_rank(balance).split(" ", 1)[0]


# ── Авторитет ───────────────────────────────────────────

def bonus_for(score):
    """Бонус к оценке по авторитету: от +0 до +3."""
    for threshold, bonus in AUTH_BONUS:
        if score >= threshold:
            return bonus
    return 0


def weight_for(score):
    """Устарело: оставлено для совместимости."""
    return 1 + bonus_for(score)


def decayed(weight, created_at, now):
    """Вес оценки с учётом возраста (полураспад HALF_LIFE_DAYS)."""
    age = max(0, now - created_at)
    return weight * 0.5 ** (age / (HALF_LIFE_DAYS * 86400))


def trust_for(db, chat_id, user_id, now):
    """Доверие к оценщику по истории: стаж, разнообразие, чистота."""
    first = db.execute("""
        SELECT MIN(created_at) FROM vote_events
        WHERE chat_id = ? AND (voter_id = ? OR target_id = ?)
    """, (chat_id, user_id, user_id)).fetchone()[0]
    days = (now - first) / 86400 if first else 0

    base = TENURE_TIERS[-1][1]
    for limit, value in TENURE_TIERS:
        if days >= limit:
            base = value
            break

    raters = db.execute("""
        SELECT COUNT(DISTINCT voter_id) FROM vote_events
        WHERE chat_id = ? AND target_id = ? AND value = 1
          AND voter_id <> 0 AND voter_id <> ?
    """, (chat_id, user_id, user_id)).fetchone()[0]
    for need, add in DIVERSITY_TIERS:
        if raters >= need:
            base += add
            break

    rows = db.execute("""
        SELECT flagged FROM vote_events
        WHERE chat_id = ? AND voter_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT ?
    """, (chat_id, user_id, CLEAN_LOOKBACK)).fetchall()
    if len(rows) >= 5:
        share = sum(r[0] for r in rows) / len(rows)
        for limit, mult in DIRTY_TIERS:
            if share >= limit:
                base *= mult
                break

    return min(TRUST_MAX, base)


def pair_factor(db, chat_id, voter_id, target_id, value, now):
    """Убывающая отдача: чем чаще оценщик бьёт в одну цель, тем меньше вес."""
    n = db.execute("""
        SELECT COUNT(*) FROM vote_events
        WHERE chat_id = ? AND voter_id = ? AND target_id = ? AND created_at > ?
    """, (chat_id, voter_id, target_id, now - PAIR_WINDOW)).fetchone()[0]
    factor = PAIR_DECAY ** n

    if value == 1:
        back = db.execute("""
            SELECT COUNT(*) FROM vote_events
            WHERE chat_id = ? AND voter_id = ? AND target_id = ?
              AND value = 1 AND created_at > ?
        """, (chat_id, target_id, voter_id, now - RECIPROCAL_WINDOW)).fetchone()[0]
        if back:
            factor *= RECIPROCAL_FACTOR

    return max(PAIR_FLOOR, factor)


def voter_history(db, chat_id, user_id, now):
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


def newbie_factor(db, chat_id, user_id, now):
    """Множитель веса по стажу в чате: новый аккаунт весит заметно меньше."""
    first = db.execute("""
        SELECT MIN(created_at) FROM vote_events
        WHERE chat_id = ? AND (voter_id = ? OR target_id = ?)
    """, (chat_id, user_id, user_id)).fetchone()[0]
    days = (now - first) / 86400 if first else 0
    for limit, factor in NEWBIE_TIERS:
        if days >= limit:
            return factor
    return NEWBIE_TIERS[-1][1]


def base_weight(db, chat_id, voter_id, target_id, value, now, auth):
    """Вес до смягчений и лимитов: ((доверие + бонус) с потолком + BASE_WEIGHT_BONUS) × новичок × пара."""
    weight = trust_for(db, chat_id, voter_id, now) + bonus_for(auth)
    weight = min(VOICE_MAX, weight) + BASE_WEIGHT_BONUS
    weight *= newbie_factor(db, chat_id, voter_id, now)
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


def cooldown_for(score):
    """Кулдаун между оценками по авторитету: 30 / 60 / 120 сек."""
    for limit, cooldown in COOLDOWN_TIERS:
        if score < limit:
            return cooldown
    return VOTE_COOLDOWN


def is_cheater(score):
    return score < LABEL_BELOW


def name_with_label(name, score):
    return f"{name} {LABEL}" if is_cheater(score) else name


def authority_now(db, chat_id, user_id, now):
    """Текущий авторитет с учётом самовосстановления."""
    row = db.execute("""
        SELECT score, updated_at, last_flag_at
        FROM authority
        WHERE chat_id = ? AND user_id = ?
    """, (chat_id, user_id)).fetchone()

    if row is None:
        return float(AUTH_START)

    score = row["score"]

    if score < AUTH_START:
        since = max(row["updated_at"], row["last_flag_at"] + RECOVER_QUIET_SEC)
        if now > since:
            score = min(
                float(AUTH_START),
                score + (now - since) / 3600 * RECOVER_PER_HOUR,
            )

    return score


def change_authority(db, chat_id, user_id, delta, now, flagged=False):
    score = authority_now(db, chat_id, user_id, now)
    score = max(AUTH_MIN, min(AUTH_MAX, score + delta))

    db.execute("""
        INSERT INTO authority(chat_id, user_id, score, updated_at, last_flag_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(chat_id, user_id) DO UPDATE SET
            score = excluded.score,
            updated_at = excluded.updated_at,
            last_flag_at = CASE
                WHEN excluded.last_flag_at > 0 THEN excluded.last_flag_at
                ELSE authority.last_flag_at
            END
    """, (chat_id, user_id, score, now, now if flagged else 0))

    return score


def received_count(db, chat_id, user_id):
    return db.execute("""
        SELECT COUNT(*) FROM vote_events
        WHERE chat_id = ? AND target_id = ? AND voter_id <> 0
    """, (chat_id, user_id)).fetchone()[0]


def detect_cheating(db, chat_id, voter_id, target_id, value, now, cooldown):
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


async def react(event, emoji, msg_id=None):
    """Ставит реакцию на сообщение (по умолчанию на текущее). True, если вышло."""
    try:
        await event.client(SendReactionRequest(
            peer=event.chat_id,
            msg_id=msg_id or event.id,
            reaction=[ReactionEmoji(emoticon=emoji)],
        ))
        return True
    except Exception:
        return False


_ME = {}


async def my_user(client):
    """Аккаунт владельца бота (кэшируется)."""
    if "user" not in _ME:
        try:
            _ME["user"] = await client.get_me()
        except Exception:
            _ME["user"] = None
    return _ME["user"]


async def delete_later(message, delay=AUTO_DELETE_SEC):
    await asyncio.sleep(delay)
    try:
        await message.delete()
    except Exception:
        pass


async def say(event, text, auto_delete=False):
    # Для «+» / «-» отвечаем на сообщение того, кому ставят оценку,
    # для остальных команд — на сообщение с командой.
    reply_to = event.id
    if (event.raw_text or "").strip() in ("+", "-") and event.reply_to_msg_id:
        reply_to = event.reply_to_msg_id

    message = await event.client.send_human_message(
        event.chat_id, text, reply_to=reply_to, fast=True
    )

    if auto_delete and message is not None and hasattr(message, "delete"):
        asyncio.create_task(delete_later(message))

    return message


def register_reputation(client):
    init_db()

    @client.on(events.NewMessage())
    async def reputation_vote(event):
        text = (event.raw_text or "").strip()

        if text not in ("+", "-") or not event.is_group:
            return

        reply = await event.get_reply_message()

        if reply is None:
            return

        me = await my_user(event.client)
        my_id = getattr(me, "id", None)

        # Сообщения владельца бота иногда приходят без sender_id —
        # определяем его по флагу «исходящее».
        voter_id = event.sender_id
        if voter_id is None and getattr(event, "out", False):
            voter_id = my_id

        target_id = reply.sender_id
        if target_id is None and getattr(reply, "out", False):
            target_id = my_id

        if voter_id is None or target_id is None:
            log.warning("Не определён автор или цель оценки: %s -> %s", voter_id, target_id)
            return

        if voter_id == target_id:
            log.info("Попытка оценить самого себя (id %s)", voter_id)
            await say(event, "🙅 Себе оценку ставить нельзя!\n\nХорошая попытка 😏")
            return

        voter = await event.get_sender()
        target = await reply.get_sender()

        if not voter and voter_id == my_id:
            voter = me
        if not target and target_id == my_id:
            target = me

        if not voter or not target:
            return

        if getattr(voter, "bot", False) or getattr(target, "bot", False):
            return

        value = 1 if text == "+" else -1
        now = int(time.time())
        chat_id = event.chat_id
        target_name = getattr(target, "first_name", None) or "Пользователь"
        voter_name = getattr(voter, "first_name", None) or "Пользователь"

        blocked = vote_block_reason(chat_id, voter_id, target_id)
        if blocked:
            log.info("Оценка заблокирована (%s -> %s)", voter_name, target_name)
            await say(event, blocked.format(name=voter_name))
            return

        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                result = process_vote(
                    db, chat_id, voter_id, target_id, value, now,
                    voter_name, target_name,
                )

            refusal = result["refusal"]

            if refusal:
                log.info("Отказ в оценке (%s -> %s): %s", voter_name, target_name, refusal.replace(chr(10), " "))
                await say(event, refusal)
                return

            flags = result["flags"]
            weight = result["weight"]
            log.info(
                "Оценка %s -> %s: %s (вес %.2f)%s",
                voter_name, target_name, text, weight,
                f" ⚠ {','.join(flags)}" if flags else "",
            )

            asyncio.create_task(react(
                event, "👍" if value == 1 else "👎", msg_id=reply.id
            ))

            if not flags:
                old_bonus = bonus_for(result["auth_before"])
                new_bonus = bonus_for(result["authority"])
                if new_bonus > old_bonus:
                    await say(event, (
                        f"🛡 {voter_name}: бонус авторитета теперь "
                        f"+{new_bonus:g}, так держать!"
                    ), auto_delete=True)

            level = result.get("level")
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

            positive, negative = get_stats(chat_id, target_id)
            balance = positive - negative
            old_rank = get_rank(balance - value * weight)
            new_rank = get_rank(balance)
            weight_line = (
                f"⚖️ Вес оценки: {weight:.2f}"
                + (" (лимит влияния)" if result.get("capped") else "")
                + "\n"
                if abs(weight - 1) > 0.05 or result.get("capped") else ""
            )

            if new_rank != old_rank:
                # Смена ранга — пишем в чат всерьёз
                phrases = RANK_UP if value == 1 else RANK_DOWN
                title = random.choice(phrases).format(
                    name=target_name, rank=new_rank
                )
                tip = random.choice(UP_TIPS if value == 1 else DOWN_TIPS)
                await say(event, (
                    f"{title}\n"
                    f"📊 Баланс: {balance:+.1f} · оценил {voter_name}\n"
                    f"{tip}"
                ))
                return

            if level in ("warn", "penalty"):
                return

            # Обычная оценка: короткая строка, которая сама удалится.
            arrow = "🟢" if value == 1 else "🔴"
            word = "получил плюс" if value == 1 else "получил минус"
            await say(
                event,
                f"{arrow} {target_name} {word}\n"
                f"Ранг: {new_rank}\n"
                f"👍 Плюсов: {positive}  ·  👎 Минусов: {negative}\n"
                f"📊 Баланс: {balance:+.1f}\n"
                f"{weight_line}"
                f"✍️ Оценил: {voter_name}",
                auto_delete=True,
            )

        except Exception as error:
            log.exception("Ошибка репутации")

    @client.on(events.NewMessage(pattern=r"^/rep(?:@\w+)?$"))
    async def reputation_profile(event):
        if not event.is_group:
            return

        reply = await event.get_reply_message()
        user = await reply.get_sender() if reply else await event.get_sender()

        if not user:
            user = await my_user(event.client)

        if not user:
            return

        positive, negative = get_stats(event.chat_id, user.id)
        balance = positive - negative
        name = getattr(user, "first_name", None) or "Пользователь"

        with connect() as db:
            auth = authority_now(db, event.chat_id, user.id, int(time.time()))

        lines = [
            f"👤 {name_with_label(name, auth)}",
            f"🏅 Ранг: {get_rank(balance)}",
            "",
            f"📊 Баланс: {balance:+.1f}",
            f"👍 Плюсов: {positive}  ·  👎 Минусов: {negative}",
            f"🛡 Авторитет: {round(auth)}/100 (бонус +{bonus_for(auth):g})",
        ]

        if cooldown_for(auth) > VOTE_COOLDOWN:
            lines.append(f"⏳ Кулдаун оценок: {cooldown_for(auth)} сек")

        lines.append("")

        upcoming = next_rank(balance)
        if upcoming:
            threshold, title = upcoming
            lines.append(f"🎯 До ранга «{title}»: ещё {threshold - balance:.1f}")
        else:
            lines.append("🏔 Выше только небо!")

        await say(event, "\n".join(lines), auto_delete=True)

    @client.on(events.NewMessage(pattern=r"^/reptop(?:@\w+)?(?:\s+all)?$"))
    async def reputation_top(event):
        if not event.is_group:
            return

        show_all = (event.raw_text or "").strip().lower().endswith("all")
        now = int(time.time())

        with connect() as db:
            data = {}
            for r in db.execute("""
                SELECT target_id, value, weight, created_at
                FROM vote_events WHERE chat_id = ?
            """, (event.chat_id,)):
                d = data.setdefault(r["target_id"], [0.0, 0.0])
                d[0 if r["value"] == 1 else 1] += decayed(
                    r["weight"], r["created_at"], now
                )

            names = {
                r["user_id"]: r["name"]
                for r in db.execute(
                    "SELECT user_id, name FROM profiles WHERE chat_id = ?",
                    (event.chat_id,),
                )
            }
            hidden = blocked_users.blocked_ids(event.chat_id)
            rows = [
                {
                    "uid": u,
                    "name": names.get(u, "Пользователь"),
                    "positive": round(p, 1),
                    "negative": round(n, 1),
                }
                for u, (p, n) in data.items()
                if u not in hidden
            ]
            rows.sort(key=lambda r: (
                -(r["positive"] - r["negative"]),
                -r["positive"],
                r["negative"],
                r["name"].lower(),
            ))

            scores = {
                row["uid"]: authority_now(db, event.chat_id, row["uid"], now)
                for row in rows
            }

        if not rows:
            await say(event, "📊 Пока рейтингов нет. Ответь на сообщение плюсом!",
                      auto_delete=True)
            return

        shown = rows if show_all else rows[:TOP_SIZE]
        lines = ["🏆 Топ репутации", ""]

        for position, row in enumerate(shown, 1):
            balance = row["positive"] - row["negative"]
            mark = MEDALS.get(position, f"{position}.")
            name = name_with_label(row["name"], scores[row["uid"]])
            lines.append(
                f"{mark} {name} · {balance:+.1f} {rank_icon(balance)}"
            )

        if len(rows) > len(shown):
            lines.append("")
            lines.append(f"… и ещё {len(rows) - len(shown)}. Все: /reptop all")

        message = "\n".join(lines)

        chunks, current = [], ""
        for line in message.split("\n"):
            if len(current) + len(line) + 1 > 3500:
                chunks.append(current)
                current = ""
            current += line + "\n"
        if current:
            chunks.append(current)

        for chunk in chunks:
            await say(event, chunk.rstrip())

    @client.on(events.NewMessage(pattern=r"^/repcase(?:@\w+)?$"))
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
                WHERE chat_id = ? AND voter_id = 0 AND target_id = ? AND value = -1
                  AND (source IS NULL OR source = 'penalty')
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

    @client.on(events.NewMessage(
        pattern=r"^/форсреп(?:@\w+)?\s+([+-]?\d{1,12}(?:[.,]\d+)?)(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def force_reputation(event):
        if not event.is_group or not getattr(event, "out", False):
            return
        amount = float(event.pattern_match.group(1).replace(",", "."))
        if amount == 0:
            await say(event, "👑 Укажи число не равное нулю: /форсреп +7 или /форсреп -3.", auto_delete=True)
            return

        user = None
        reply = await event.get_reply_message()
        if reply is not None:
            user = await reply.get_sender()
        elif event.pattern_match.group(2):
            try:
                user = await event.client.get_entity(event.pattern_match.group(2))
            except Exception:
                await say(event, "❌ Не удалось найти участника.", auto_delete=True)
                return
        if user is None or getattr(user, "id", None) is None:
            await say(event, "👑 Ответь на сообщение участника или укажи @username: /форсреп +7", auto_delete=True)
            return

        chat = event.chat_id
        grant(chat, user.id, amount, source="admin", reason="форсреп")
        positive, negative = get_stats(chat, user.id)
        name = getattr(user, "first_name", None) or getattr(user, "username", None) or str(user.id)
        await say(
            event,
            f"👑 Указом создателя {name}: {amount:+g} к репутации.\n"
            f"Теперь: {positive - negative:+.1f} (👍 {positive:g} / 👎 {negative:g})",
        )

    log.info("Модуль репутации загружен")
