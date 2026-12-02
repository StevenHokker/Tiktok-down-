import asyncio
import random
import sqlite3
import time
from pathlib import Path

from telethon import events
from telethon.tl.functions.messages import SendReactionRequest
from telethon.tl.types import ReactionEmoji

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
CLEAN_BONUS = 0.4        # + к авторитету за каждую честную оценку
# Вес оценки = вес авторитета (0.5..1.5) × вес ранга оценщика
AUTH_WEIGHT_MIN = 0.5    # при авторитете 0 (при 50 вес ×1.0)
AUTH_WEIGHT_MAX = 1.5    # при авторитете 100
RANK_WEIGHTS = (         # (баланс оценщика не ниже, множитель)
    (100, 1.6), (50, 1.4), (30, 1.25), (15, 1.15), (5, 1.08), (1, 1.03),
    (0, 1.0), (-4, 0.9), (-14, 0.75), (-29, 0.6), (-49, 0.45), (-99, 0.3),
)
RANK_WEIGHT_FLOOR = 0.2  # ниже последнего порога
WEIGHT_MIN = 0.1
WEIGHT_MAX = 3.0
IDLE_WEIGHTS = (         # (минут с последней оценки не больше, множитель)
    (2, 0.6),            # до 2 минут: частит — оценка слабее
    (5, 0.7),            # до 5 минут
    (15, 0.8),           # до 15 минут
    (60, 0.9),           # до часа
    (180, 1.0),          # до 3 часов: обычная сила
    (360, 1.05),         # до 6 часов
    (720, 1.1),          # до 12 часов
    (1440, 1.2),         # до суток
)
IDLE_WEIGHT_FLOOR = 1.3  # давно не оценивал (больше суток) — оценка сильнее
FIRST_VOTE_WEIGHT = 1.0  # самая первая оценка в чате
COOLDOWN_TIERS = (       # (авторитет ниже, кулдаун в сек); иначе VOTE_COOLDOWN
    (15, 120),
    (30, 60),
)
LABEL = "🎭 Накрутчик"
LABEL_BELOW = 30         # метка, если авторитет ниже
REP_PENALTY = 0          # (0 — не штрафовать репу оценщика)
# штраф к репутации за каждую накрученную оценку
FLAGGED_MULT = 0.25      # накрученная оценка весит столько от обычной (0 — не считать)
AUTH_PENALTY_CAP = 10    # максимум штрафа к авторитету за одну оценку
RECOVER_PER_HOUR = 0.5   # самовосстановление авторитета (до AUTH_START)
RECOVER_QUIET_SEC = 2 * 3600  # сколько часов без нарушений до начала восстановления

# ── Признаки накрутки ───────────────────────────────────
MUTUAL_MIN = 2           # 1. взаимные плюсы: по стольку с каждой стороны…
MUTUAL_WINDOW = 86400    #    …за это время
CONC_MIN = 6             # 2. оценок за сутки, чтобы считать долю…
CONC_SHARE = 0.6         #    …одной цели больше этой доли = накрутка
CONC_WINDOW = 86400
PILE_MIN = 4             # 4. минусов одной цели от разных людей…
PILE_WINDOW = 900        #    …за это время (сек)
RETALIATION_SEC = 40     # 5. минус в ответ на минус быстрее, чем за N сек
RHYTHM_VOTES = 6         # 6. столько оценок подряд…
RHYTHM_SLACK = 10        #    …с паузой не больше кулдауна + N сек = «бот»
SELECT_MIN = 6           # 8. выбор жертв: минимум однотипных оценок…
SELECT_LOOKBACK = 8      #    …из последних стольких…
SELECT_SHARE = 0.85      #    …доля «удобных» целей…
SELECT_TARGETS_MIN = 3   #    …и минимум разных целей
SUCK_AUTH = 70           #    плюсует только тех, у кого авторитет ≥ этого
NEWBIE_VOTES = 5         #    минусует только тех, кто получил оценок меньше

# код: (описание, штраф к авторитету)
SIGNALS = {
    "mutual": ("взаимный обмен плюсами", 6),
    "focus": ("оценки одному человеку", 5),
    "pile": ("серия минусов одной цели", 6),
    "retaliation": ("ответка", 4),
    "rhythm": ("ритм бота", 4),
    "select": ("выбор жертв", 5),
}
# ────────────────────────────────────────────────────────

RANKS = [
    (100, "🌟 Икона чата"),
    (50, "👑 Легенда"),
    (30, "🥇 Авторитет"),
    (15, "🥈 Уважаемый"),
    (5, "🤝 Свой в доску"),
    (1, "👀 Замечен"),
    (0, "⚖️ Серая мышь"),
    (-4, "👁 Подозрительный"),
    (-14, "🗑 Мутный тип"),
    (-29, "🤡 Токсик"),
    (-49, "🚷 Изгой"),
    (-99, "💀 Абсолютное зло"),
    (-1000000000, "☠️ Враг народа"),
]

RANK_UP = [
    "🎉 {name} вырос до ранга {rank}!",
    "🚀 {name} взлетел: теперь {rank}!",
    "🔥 {name} на повышении — {rank}!",
]

RANK_DOWN = [
    "📉 {name} скатился до ранга {rank}...",
    "🪂 {name} падает вниз: теперь {rank}.",
    "😬 {name} разжалован — {rank}.",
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
    """Плюсы и минусы цели с учётом веса оценок."""
    with connect() as db:
        row = db.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN value = 1 THEN weight ELSE 0 END), 0) AS positive,
                COALESCE(SUM(CASE WHEN value = -1 THEN weight ELSE 0 END), 0) AS negative
            FROM vote_events
            WHERE chat_id = ? AND target_id = ?
        """, (chat_id, user_id)).fetchone()

        return round(row["positive"], 2), round(row["negative"], 2)


def next_rank(balance):
    """Ближайший ранг выше текущего: (порог, название) или None."""
    for threshold, title in reversed(RANKS):
        if threshold > balance:
            return threshold, title
    return None


def rank_icon(balance):
    return get_rank(balance).split(" ", 1)[0]


# ── Авторитет ───────────────────────────────────────────

def rank_weight(balance):
    for threshold, mult in RANK_WEIGHTS:
        if balance >= threshold:
            return mult
    return RANK_WEIGHT_FLOOR


def authority_weight(score):
    score = max(AUTH_MIN, min(AUTH_MAX, score))
    return AUTH_WEIGHT_MIN + (AUTH_WEIGHT_MAX - AUTH_WEIGHT_MIN) * score / AUTH_MAX


def idle_weight(last_at, now):
    """Множитель за давность последней оценки оценщика."""
    if last_at is None:
        return FIRST_VOTE_WEIGHT
    minutes = (now - last_at) / 60
    for limit, mult in IDLE_WEIGHTS:
        if minutes <= limit:
            return mult
    return IDLE_WEIGHT_FLOOR


def weight_for(score, balance=0, idle=1.0):
    """Вес оценки: авторитет × ранг × давность последней оценки."""
    w = authority_weight(score) * rank_weight(balance) * idle
    return round(max(WEIGHT_MIN, min(WEIGHT_MAX, w)), 2)


def balance_of(db, chat_id, user_id):
    return db.execute("""
        SELECT COALESCE(SUM(value * weight), 0) FROM vote_events
        WHERE chat_id = ? AND target_id = ?
    """, (chat_id, user_id)).fetchone()[0]


def fnum(x):
    return f"{round(x, 1):+g}"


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

    # 2. Слишком большая доля оценок одному человеку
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
        # 4. Серия минусов одной цели от разных людей
        pile = db.execute("""
            SELECT COUNT(*) FROM vote_events
            WHERE chat_id = ? AND target_id = ? AND value = -1
              AND voter_id <> 0 AND voter_id <> ? AND created_at > ?
        """, (chat_id, target_id, voter_id, now - PILE_WINDOW)).fetchone()[0]

        if pile + 1 >= PILE_MIN:
            flags.append("pile")

        # 5. Ответка: минус в ответ на минус
        revenge = db.execute("""
            SELECT 1 FROM vote_events
            WHERE chat_id = ? AND voter_id = ? AND target_id = ?
              AND value = -1 AND created_at > ?
            LIMIT 1
        """, (chat_id, target_id, voter_id, now - RETALIATION_SEC)).fetchone()

        if revenge:
            flags.append("retaliation")

    # 6. Ритм бота: серия оценок без пауз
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

    # 8. Выбор жертв: плюсует только «верхушку» или минусует только новичков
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
    """Проверяет и записывает оценку. Вызывать внутри транзакции."""
    result = {
        "refusal": None,
        "flags": [],
        "weight": 1,
        "penalty": 0,
        "authority": 0.0,
    }

    auth = authority_now(db, chat_id, voter_id, now)
    result["authority"] = auth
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

    flags = detect_cheating(
        db, chat_id, voter_id, target_id, value, now, cooldown
    )
    idle = idle_weight(last["created_at"] if last else None, now)
    weight = weight_for(auth, balance_of(db, chat_id, voter_id), idle)
    if flags:
        weight = round(weight * FLAGGED_MULT, 2)

    db.execute("""
        INSERT INTO vote_events(
            chat_id, voter_id, target_id, value, created_at, weight, flagged
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (chat_id, voter_id, target_id, value, now, weight, 1 if flags else 0))

    db.execute("""
        INSERT INTO profiles(chat_id, user_id, name)
        VALUES (?, ?, ?)
        ON CONFLICT(chat_id, user_id)
        DO UPDATE SET name = excluded.name
    """, (chat_id, target_id, target_name))

    if flags:
        penalty = min(
            AUTH_PENALTY_CAP, sum(SIGNALS[f][1] for f in flags)
        )
        result["authority"] = change_authority(
            db, chat_id, voter_id, -penalty, now, flagged=True
        )
        result["penalty"] = penalty

        # Штраф к репутации оценщика — системная оценка (voter_id = 0).
        if REP_PENALTY:
            db.execute("""
                INSERT INTO vote_events(
                    chat_id, voter_id, target_id, value, created_at, weight, flagged
                )
                VALUES (?, 0, ?, -1, ?, ?, 0)
            """, (chat_id, voter_id, now, REP_PENALTY))

        db.execute("""
            INSERT INTO profiles(chat_id, user_id, name)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, user_id)
            DO UPDATE SET name = excluded.name
        """, (chat_id, voter_id, voter_name))
    else:
        result["authority"] = change_authority(
            db, chat_id, voter_id, CLEAN_BONUS, now
        )

    result["flags"] = flags
    result["weight"] = weight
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
    message = await event.client.send_human_message(
        event.chat_id, text, reply_to=event.id, fast=True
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
            print(f"[rep] не определён автор или цель: {voter_id} -> {target_id}")
            return

        if voter_id == target_id:
            print("[rep] попытка оценить самого себя")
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

        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                result = process_vote(
                    db, chat_id, voter_id, target_id, value, now,
                    voter_name, target_name,
                )

            refusal = result["refusal"]

            if refusal:
                print(f"[rep] отказ ({voter_name} -> {target_name}): {refusal.replace(chr(10), ' ')}")
                await say(event, refusal)
                return

            flags = result["flags"]
            weight = result["weight"]
            print(
                f"[rep] {voter_name} -> {target_name}: {text} ×{weight}"
                + (f" ⚠ {','.join(flags)}" if flags else "")
            )

            asyncio.create_task(react(
                event, "👍" if value == 1 else "👎", msg_id=reply.id
            ))

            if flags:
                reasons = ", ".join(SIGNALS[f][0] for f in flags)
                await say(event, (
                    f"🎭 Подозрительная оценка от {voter_name}\n"
                    f"Причина: {reasons}\n"
                    f"Вес оценки ×{FLAGGED_MULT:g} от обычного, "
                    f"авторитет −{result['penalty']} "
                    f"(теперь {round(result['authority'])})"
                ), auto_delete=True)

            positive, negative = get_stats(chat_id, target_id)
            balance = positive - negative
            old_rank = get_rank(balance - value * weight)
            new_rank = get_rank(balance)
            weight_line = f"⚖️ Вес оценки: ×{weight:g}\n" if weight != 1 else ""

            if new_rank != old_rank:
                # Смена ранга — пишем в чат всерьёз
                phrases = RANK_UP if value == 1 else RANK_DOWN
                title = random.choice(phrases).format(
                    name=target_name, rank=new_rank
                )
                await say(event, (
                    f"{title}\n"
                    f"👍 Плюсов: {positive:g}  ·  👎 Минусов: {negative:g}\n"
                    f"📊 Баланс: {fnum(balance)}\n"
                    f"{weight_line}"
                    f"✍️ Оценил: {voter_name}"
                ))
                return

            if flags:
                return

            # Обычная оценка: короткая строка, которая сама удалится.
            arrow = "🟢" if value == 1 else "🔴"
            word = "получил плюс" if value == 1 else "получил минус"
            await say(
                event,
                f"{arrow} {target_name} {word}\n"
                f"Ранг: {new_rank}\n"
                f"👍 Плюсов: {positive:g}  ·  👎 Минусов: {negative:g}\n"
                f"📊 Баланс: {fnum(balance)}\n"
                f"{weight_line}"
                f"✍️ Оценил: {voter_name}",
                auto_delete=True,
            )

        except Exception as error:
            print(f"Ошибка репутации: {error}")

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
            last_at = db.execute("""
                SELECT MAX(created_at) FROM vote_events
                WHERE chat_id = ? AND voter_id = ?
            """, (event.chat_id, user.id)).fetchone()[0]
        idle = idle_weight(last_at, int(time.time()))

        lines = [
            f"👤 {name_with_label(name, auth)}",
            f"🏅 Ранг: {get_rank(balance)}",
            "",
            f"📊 Баланс: {fnum(balance)}",
            f"👍 Плюсов: {positive:g}  ·  👎 Минусов: {negative:g}",
            f"🛡 Авторитет: {round(auth)}/100",
            f"⚖️ Вес оценки: ×{weight_for(auth, balance, idle):g} "
            f"(авторитет ×{authority_weight(auth):.2f} · "
            f"ранг ×{rank_weight(balance):g} · "
            f"активность ×{idle:g})",
        ]

        if cooldown_for(auth) > VOTE_COOLDOWN:
            lines.append(f"⏳ Кулдаун оценок: {cooldown_for(auth)} сек")

        lines.append("")

        upcoming = next_rank(balance)
        if upcoming:
            threshold, title = upcoming
            lines.append(f"🎯 До ранга «{title}»: ещё {round(threshold - balance, 1):g}")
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
            rows = db.execute("""
                SELECT
                    v.target_id AS uid,
                    COALESCE(p.name, 'Пользователь') AS name,
                    SUM(CASE WHEN v.value = 1 THEN v.weight ELSE 0 END) AS positive,
                    SUM(CASE WHEN v.value = -1 THEN v.weight ELSE 0 END) AS negative
                FROM vote_events v
                LEFT JOIN profiles p
                    ON p.chat_id = v.chat_id
                    AND p.user_id = v.target_id
                WHERE v.chat_id = ?
                GROUP BY v.target_id
                ORDER BY
                    (positive - negative) DESC,
                    positive DESC,
                    negative ASC,
                    name COLLATE NOCASE ASC
            """, (event.chat_id,)).fetchall()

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
                f"{mark} {name} · {fnum(balance)} {rank_icon(balance)}"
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

    print("⚖️ Модуль репутации загружен")
