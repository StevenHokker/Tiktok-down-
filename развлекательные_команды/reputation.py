import sqlite3
import time
from pathlib import Path
from telethon import events

DB = Path(__file__).with_name("reputation.db")

RANKS = [
    (100, "🌟 ИКОНА СООБЩЕСТВА"),
    (50, "👑 ЛЕГЕНДЫ"),
    (30, "🥇 АВТОРИТЕТЫ"),
    (15, "🥈 УВАЖАЕМЫЕ"),
    (5, "🤝 СВОИ ЛЮДИ"),
    (1, "👀 ЗАМЕЧЕННЫЕ"),
    (0, "⚖️ НЕЙТРАЛЬНЫЕ"),
    (-4, "👁 ПОДОЗРИТЕЛЬНЫЕ"),
    (-14, "🗑 МУТНЫЕ ТИПЫ"),
    (-29, "🤡 ТОКСИКИ"),
    (-49, "🚷 ИЗГОИ"),
    (-99, "💀 АБСОЛЮТНОЕ ЗЛО"),
    (-1000000000, "☠️ ВРАГИ НАРОДА"),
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


def register_reputation(client):
    init_db()

    @client.on(events.NewMessage())
    async def reputation_vote(event):
        text = (event.raw_text or "").strip()

        if text not in ("+", "-") or not event.is_group:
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

        if not voter or not target:
            return

        if getattr(voter, "bot", False) or getattr(target, "bot", False):
            return

        value = 1 if text == "+" else -1
        now = int(time.time())
        chat_id = event.chat_id

        voter_name = getattr(voter, "first_name", "Пользователь")
        target_name = getattr(target, "first_name", "Пользователь")

        error_message = None

        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")

                last = db.execute("""
                    SELECT value, created_at
                    FROM vote_events
                    WHERE chat_id = ?
                    AND voter_id = ?
                    AND target_id = ?
                    ORDER BY created_at DESC, id DESC
                    LIMIT 1
                """, (chat_id, voter_id, target_id)).fetchone()

                if last:
                    elapsed = now - last["created_at"]

                    if last["value"] == value and elapsed < 30:
                        error_message = (
                            f"⏳ Повторить оценку можно через "
                            f"{30 - elapsed} сек."
                        )

                    elif last["value"] != value and elapsed < 120:
                        error_message = (
                            f"🔄 Сменить оценку можно через "
                            f"{120 - elapsed} сек."
                        )

                if not error_message:
                    daily = db.execute("""
                        SELECT COUNT(*) AS total
                        FROM vote_events
                        WHERE chat_id = ?
                        AND voter_id = ?
                        AND value = ?
                        AND created_at > ?
                    """, (chat_id, voter_id, value, now - 86400)).fetchone()["total"]

                    if daily >= 15:
                        kind = "плюсов" if value == 1 else "минусов"
                        error_message = f"🚫 Лимит: 15 {kind} за 24 часа."

                if not error_message:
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

            if error_message:
                await event.client.send_human_message(event.chat_id, error_message, reply_to=event.id)
                return

            positive, negative = get_stats(chat_id, target_id)
            balance = positive - negative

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

            await event.client.send_human_message(event.chat_id,
                f"{emoji} {voter_label} {action} репутацию "
                f"{target_label} на 1.\n\n"
                f"👍 {positive}  |  👎 {negative}\n"
                f"📊 Баланс: {balance:+d}\n"
                f"🏆 Ранг: {get_rank(balance)}"
            , reply_to=event.id)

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
        balance = positive - negative

        name = getattr(user, "first_name", "Пользователь")

        await event.client.send_human_message(event.chat_id,
            f"⚖️ РЕПУТАЦИЯ\n"
            f"━━━━━━━━━━━━━━\n"
            f"👤 {name}\n\n"
            f"👍 Положительная: {positive}\n"
            f"👎 Отрицательная: {negative}\n"
            f"📊 Баланс: {balance:+d}\n"
            f"🏆 Ранг: {get_rank(balance)}\n"
            f"━━━━━━━━━━━━━━"
        , reply_to=event.id)

    @client.on(events.NewMessage(pattern=r"^/reptop(?:@\w+)?$"))
    async def reputation_top(event):
        if not event.is_group:
            return

        with connect() as db:
            rows = db.execute("""
                SELECT
                    p.user_id,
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
            await event.client.send_human_message(event.chat_id, "📊 Пока рейтингов нет.")
            retur, reply_to=event.idn

        groups = {}

        for row in rows:
            balance = row["positive"] - row["negative"]
            rank = get_rank(balance)

            groups.setdefault(rank, []).append(
                (row["name"], balance)
            )

        lines = [
            f"🏆 ТОП РЕПУТАЦИИ {getattr(await event.get_chat(), 'title', None) or 'ЧАТ'}",
            "━━━━━━━━━━━━━━━━━━"
        ]

        position = 1

        for _, title in RANKS:
            members = groups.get(title, [])

            if not members:
                continue

            lines.append("")
            lines.append(title)

            for name, balance in members:
                lines.append(
                    f"{position}. {name} | {balance:+d}"
                )
                position += 1

        lines.append("")
        lines.append("━━━━━━━━━━━━━━━━━━")
        lines.append(f"👥 Всего участников: {len(rows)}")

        message = "\n".join(lines)

        # Разбиваем длинный рейтинг на сообщения Telegram
        chunks = []
        current = ""

        for line in message.split("\n"):
            if len(current) + len(line) + 1 > 3500:
                chunks.append(current)
                current = ""

            current += line + "\n"

        if current:
            chunks.append(current)

        for chunk in chunks:
            await event.client.send_human_message(event.chat_id, chunk.rstrip(), reply_to=event.id)

    print("⚖️ Модуль репутации загружен")
