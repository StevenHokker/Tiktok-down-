
import sqlite3
import time
from pathlib import Path
from telethon import events

DB = Path(__file__).with_name("reputation.db")

POSITIVE_RANKS = [
    (100, "🌟 Икона сообщества"),
    (50, "👑 Легенда"),
    (30, "🥇 Авторитет"),
    (15, "🥈 Уважаемый"),
    (5, "🤝 Свой человек"),
    (1, "👀 Замеченный"),
    (0, "👤 Незнакомец"),
]

NEGATIVE_RANKS = [
    (100, "☠️ Враг народа"),
    (50, "💀 Абсолютное зло"),
    (30, "🚷 Изгой"),
    (15, "🤡 Токсик"),
    (5, "🗑 Мутный тип"),
    (1, "👁 Подозрительный"),
    (0, "😇 Чистая репутация"),
]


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
            CREATE TABLE IF NOT EXISTS vote_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                voter_id INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS profiles (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                PRIMARY KEY(chat_id, user_id)
            )
        """)


def get_rank(points, ranks):
    for threshold, title in ranks:
        if points >= threshold:
            return title
    return ranks[-1][1]


def get_overall_rank(positive, negative):
    total = positive + negative
    balance = positive - negative

    if total == 0:
        return "⚖️ Пока без репутации"

    if abs(balance) <= max(2, total * 0.15):
        if balance == 0:
            return "⚖️ Нейтральная личность"
        return "⚖️ Неоднозначная личность"

    if balance > 0:
        return get_rank(balance, POSITIVE_RANKS)

    return get_rank(abs(balance), NEGATIVE_RANKS)


def get_stats(chat_id, user_id):
    with connect() as db:
        row = db.execute("""
            SELECT
                COALESCE(SUM(CASE WHEN value = 1 THEN 1 ELSE 0 END), 0) AS positive,
                COALESCE(SUM(CASE WHEN value = -1 THEN 1 ELSE 0 END), 0) AS negative
            FROM votes
            WHERE chat_id = ? AND target_id = ?
        """, (chat_id, user_id)).fetchone()

        return row["positive"], row["negative"]


def save_profile(chat_id, user_id, name):
    with connect() as db:
        db.execute("""
            INSERT INTO profiles(chat_id, user_id, name)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, user_id)
            DO UPDATE SET name = excluded.name
        """, (chat_id, user_id, name))


def register_reputation(client):
    init_db()

    @client.on(events.NewMessage())
    async def reputation_vote(event):
        text = (event.raw_text or "").strip()

        if text not in ("+", "-"):
            return

        if not event.is_group:
            return

        reply = await event.get_reply_message()

        if reply is None or reply.sender_id is None:
            return

        voter_id = event.sender_id
        target_id = reply.sender_id

        if voter_id is None or voter_id == target_id:
            return

        voter = await event.get_sender()
        target = await reply.get_sender()

        if not voter or not target or getattr(voter, "bot", False) or getattr(target, "bot", False):
            return

        value = 1 if text == "+" else -1
        now = int(time.time())
        chat_id = event.chat_id

        voter_name = getattr(voter, "first_name", "Пользователь")
        target_name = getattr(target, "first_name", "Пользователь")

        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")

                existing = db.execute("""
                    SELECT value, updated_at FROM votes
                    WHERE chat_id = ? AND voter_id = ? AND target_id = ?
                """, (chat_id, voter_id, target_id)).fetchone()

                if existing and existing["value"] == value:
                    await event.reply("ℹ️ Ты уже оставлял такую оценку.")
                    return

                if existing and now - existing["updated_at"] < 86400:
                    await event.reply("⏳ Изменить оценку можно через 24 часа.")
                    return

                last = db.execute("""
                    SELECT MAX(created_at) AS last
                    FROM vote_log
                    WHERE chat_id = ? AND voter_id = ?
                """, (chat_id, voter_id)).fetchone()["last"]

                if last and now - last < 30:
                    await event.reply("⏳ Не так быстро! Подожди 30 секунд.")
                    return

                daily = db.execute("""
                    SELECT COUNT(*) AS total FROM vote_log
                    WHERE chat_id = ? AND voter_id = ?
                    AND created_at > ?
                """, (chat_id, voter_id, now - 86400)).fetchone()["total"]

                if daily >= 10:
                    await event.reply("🚫 Лимит: 10 голосований за сутки.")
                    return

                db.execute("""
                    INSERT INTO votes(
                        chat_id, voter_id, target_id,
                        value, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chat_id, voter_id, target_id)
                    DO UPDATE SET value = excluded.value,
                                  updated_at = excluded.updated_at
                """, (chat_id, voter_id, target_id, value, now, now))

                db.execute("""
                    INSERT INTO vote_log(chat_id, voter_id, created_at)
                    VALUES (?, ?, ?)
                """, (chat_id, voter_id, now))

                db.execute("""
                    INSERT INTO profiles(chat_id, user_id, name)
                    VALUES (?, ?, ?)
                    ON CONFLICT(chat_id, user_id)
                    DO UPDATE SET name = excluded.name
                """, (chat_id, target_id, target_name))

                db.commit()

            positive, negative = get_stats(chat_id, target_id)

            voter_label = (
                f"@{voter.username}"
                if getattr(voter, "username", None)
                else voter_name
            )
            target_label = (
                f"@{target.username}"
                if getattr(target, "username", None)
                else target_name
            )

            action = "повысил" if value == 1 else "понизил"
            emoji = "🟢" if value == 1 else "🔴"

            message = (
                f"{emoji} {voter_label} {action} репутацию "
                f"{target_label} на 1.\n\n"
                f"👍 {positive}  |  👎 {negative}\n"
                f"🏆 Ранг: {get_overall_rank(positive, negative)}"
            )

            await event.reply(message)

        except Exception as error:
            print(f"Ошибка репутации: {error}")

    @client.on(events.NewMessage(pattern=r"^/rep(?:@\w+)?$"))
    async def reputation_profile(event):
        if not event.is_group:
            return

        reply = await event.get_reply_message()

        if reply:
            user = await reply.get_sender()
        else:
            user = await event.get_sender()

        if not user:
            return

        positive, negative = get_stats(event.chat_id, user.id)

        name = getattr(user, "first_name", "Пользователь")

        await event.reply(
            f"⚖️ РЕПУТАЦИЯ\n"
            f"━━━━━━━━━━━━━━\n"
            f"👤 {name}\n\n"
            f"👍 Положительная: {positive}\n"
            f"👎 Отрицательная: {negative}\n"
            f"🏆 Ранг: {get_overall_rank(positive, negative)}\n"
            f"━━━━━━━━━━━━━━\n"
            f"📊 Баланс: {positive - negative:+d}"
        )

    async def show_top(event, negative=False):
        if not event.is_group:
            return

        with connect() as db:
            rows = db.execute("""
                SELECT p.user_id, p.name,
                    SUM(CASE WHEN v.value = 1 THEN 1 ELSE 0 END) AS positive,
                    SUM(CASE WHEN v.value = -1 THEN 1 ELSE 0 END) AS negative
                FROM profiles p
                JOIN votes v
                    ON p.chat_id = v.chat_id
                    AND p.user_id = v.target_id
                WHERE p.chat_id = ?
                GROUP BY p.user_id
                ORDER BY negative DESC, positive ASC
                LIMIT 10
            """ if negative else """
                SELECT p.user_id, p.name,
                    SUM(CASE WHEN v.value = 1 THEN 1 ELSE 0 END) AS positive,
                    SUM(CASE WHEN v.value = -1 THEN 1 ELSE 0 END) AS negative
                FROM profiles p
                JOIN votes v
                    ON p.chat_id = v.chat_id
                    AND p.user_id = v.target_id
                WHERE p.chat_id = ?
                GROUP BY p.user_id
                ORDER BY positive DESC, negative ASC
                LIMIT 10
            """, (event.chat_id,)).fetchall()

        if not rows:
            await event.reply("📊 Пока рейтингов нет.")
            return

        title = "💀 АНТИРЕЙТИНГ" if negative else "🏆 ТОП РЕПУТАЦИИ"

        lines = [title, "━━━━━━━━━━━━━━"]

        for i, row in enumerate(rows, 1):
            score = row["negative"] if negative else row["positive"]
            lines.append(f"{i}. {row['name']} — {score}")

        await event.reply("\n".join(lines))

    @client.on(events.NewMessage(pattern=r"^/reptop(?:@\w+)?$"))
    async def reputation_top(event):
        await show_top(event, False)

    @client.on(events.NewMessage(pattern=r"^/repbottom(?:@\w+)?$"))
    async def reputation_bottom(event):
        await show_top(event, True)

    print("⚖️ Модуль репутации загружен")
