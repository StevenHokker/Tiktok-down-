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
VOTE_COOLDOWN = 60       # сек между оценками одному и тому же человеку
DAILY_LIMIT = 20         # всего оценок (+ и -) от одного человека за 24 часа
TOP_SIZE = 10            # сколько людей показывать в /reptop
AUTO_DELETE_SEC = 30     # через сколько удалять короткие служебные ответы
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
                created_at INTEGER NOT NULL
            )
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
    with connect() as db:
        row = db.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN value = 1 THEN 1 ELSE 0 END), 0) AS positive,
                COALESCE(SUM(CASE WHEN value = -1 THEN 1 ELSE 0 END), 0) AS negative
            FROM vote_events
            WHERE chat_id = ? AND target_id = ?
        """, (chat_id, user_id)).fetchone()

        return row["positive"], row["negative"]


def next_rank(balance):
    """Ближайший ранг выше текущего: (порог, название) или None."""
    for threshold, title in reversed(RANKS):
        if threshold > balance:
            return threshold, title
    return None


def rank_icon(balance):
    return get_rank(balance).split(" ", 1)[0]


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

        refusal = None  # эмодзи-реакция вместо текстового отказа

        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")

                last = db.execute("""
                    SELECT created_at
                    FROM vote_events
                    WHERE chat_id = ? AND voter_id = ? AND target_id = ?
                    ORDER BY created_at DESC, id DESC
                    LIMIT 1
                """, (chat_id, voter_id, target_id)).fetchone()

                if last and now - last["created_at"] < VOTE_COOLDOWN:
                    left = VOTE_COOLDOWN - (now - last["created_at"])
                    refusal = (
                        f"⏳ Не так быстро!\n\n"
                        f"Этого человека можно оценить снова через {left} сек."
                    )

                if not refusal:
                    daily = db.execute("""
                        SELECT COUNT(*) AS total
                        FROM vote_events
                        WHERE chat_id = ? AND voter_id = ? AND created_at > ?
                    """, (chat_id, voter_id, now - 86400)).fetchone()["total"]

                    if daily >= DAILY_LIMIT:
                        refusal = (
                            f"🚫 Лимит исчерпан!\n\n"
                            f"Максимум {DAILY_LIMIT} оценок за 24 часа. Отдохни 😌"
                        )

                if not refusal:
                    db.execute("""
                        INSERT INTO vote_events(
                            chat_id, voter_id, target_id, value, created_at
                        )
                        VALUES (?, ?, ?, ?, ?)
                    """, (chat_id, voter_id, target_id, value, now))

                    db.execute("""
                        INSERT INTO profiles(chat_id, user_id, name)
                        VALUES (?, ?, ?)
                        ON CONFLICT(chat_id, user_id)
                        DO UPDATE SET name = excluded.name
                    """, (chat_id, target_id, target_name))

            if refusal:
                # Отказ — молча, только реакцией на сообщение с «+»/«-»
                print(f"[rep] отказ ({voter_name} -> {target_name}): {refusal.replace(chr(10), ' ')}")
                await say(event, refusal)
                return

            print(f"[rep] {voter_name} -> {target_name}: {text}")

            asyncio.create_task(react(
                event, "👍" if value == 1 else "👎", msg_id=reply.id
            ))

            positive, negative = get_stats(chat_id, target_id)
            balance = positive - negative
            old_rank = get_rank(balance - value)
            new_rank = get_rank(balance)

            if new_rank != old_rank:
                # Единственный случай, когда пишем в чат всерьёз: смена ранга
                phrases = RANK_UP if value == 1 else RANK_DOWN
                title = random.choice(phrases).format(
                    name=target_name, rank=new_rank
                )
                await say(event, (
                    f"{title}\n"
                    f"\n"
                    f"📊 Баланс: {balance:+d}\n"
                    f"👍 Плюсов: {positive}  ·  👎 Минусов: {negative}\n"
                    f"✍️ Оценил: {voter_name}"
                ))
                return

            # Обычная оценка: тихая реакция на сообщение, за которое
            # поставили оценку. Если реакции недоступны — короткая строка,
            # которая сама удалится.
            arrow = "🟢" if value == 1 else "🔴"
            word = "получил плюс" if value == 1 else "получил минус"
            await say(
                event,
                f"{arrow} {target_name} {word} — {new_rank}\n"
                f"\n"
                f"📊 Баланс: {balance:+d}\n"
                f"👍 Плюсов: {positive}  ·  👎 Минусов: {negative}\n"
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

        lines = [
            f"👤 {name}",
            f"🏅 Ранг: {get_rank(balance)}",
            "",
            f"📊 Баланс: {balance:+d}",
            f"👍 Плюсов: {positive}  ·  👎 Минусов: {negative}",
            "",
        ]

        upcoming = next_rank(balance)
        if upcoming:
            threshold, title = upcoming
            lines.append(f"🎯 До ранга «{title}»: ещё {threshold - balance}")
        else:
            lines.append("🏔 Выше только небо!")

        await say(event, "\n".join(lines), auto_delete=True)

    @client.on(events.NewMessage(pattern=r"^/reptop(?:@\w+)?(?:\s+all)?$"))
    async def reputation_top(event):
        if not event.is_group:
            return

        show_all = (event.raw_text or "").strip().lower().endswith("all")

        with connect() as db:
            rows = db.execute("""
                SELECT
                    COALESCE(p.name, 'Пользователь') AS name,
                    SUM(CASE WHEN v.value = 1 THEN 1 ELSE 0 END) AS positive,
                    SUM(CASE WHEN v.value = -1 THEN 1 ELSE 0 END) AS negative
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

        if not rows:
            await say(event, "📊 Пока рейтингов нет. Ответь на сообщение плюсом!",
                      auto_delete=True)
            return

        shown = rows if show_all else rows[:TOP_SIZE]
        lines = ["🏆 Топ репутации", ""]

        for position, row in enumerate(shown, 1):
            balance = row["positive"] - row["negative"]
            mark = MEDALS.get(position, f"{position}.")
            lines.append(
                f"{mark} {row['name']} · {balance:+d} {rank_icon(balance)}"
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
