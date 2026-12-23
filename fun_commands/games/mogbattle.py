"""Могбатл: /mog ответом на сообщение, /go принимает вызов. Аура хранится в mogbattle.db."""
import asyncio
import html
import random
import re
import sqlite3
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from telethon import events
from telethon.tl.types import User

from administration.bot_logging import get_logger

log = get_logger("mogbattle")

DB = Path(__file__).with_name("mogbattle.db")
START_AURA = 1000
WAIT = 60          # сколько ждём /go
PICK_WAIT = 90     # сколько ждём карты в личке
COOLDOWN = 300     # перерыв игрока между боями
STREAK_FROM = 3    # с какой победы подряд даётся бонус
STREAK_BONUS = 30

MOVES = {"1": "👁 взгляд", "2": "🤫 мьюинг", "3": "🦴 фрейм"}
BEATS = {("1", "2"), ("2", "3"), ("3", "1")}
RANKS = ((3000, "тру адам"), (2200, "гигачад"), (1700, "чад"), (1300, "чадлайт"),
         (1000, "HTN"), (700, "MTN"), (400, "LTN"), (0, "саб5"))

HELP = ("После /go каждому выпадут 3 карты. Напиши мне в личку, в каком порядке их сыграть, "
        "например: <b>мью взгляд фрейм</b> или <b>213</b> (1 взгляд, 2 мью, 3 фрейм).\n\n"
        "👁 взгляд бьёт 🤫 мьюинг, 🤫 мьюинг бьёт 🦴 фрейм, 🦴 фрейм бьёт 👁 взгляд. "
        "Одинаковые карты: раунд берёт тот, у кого лукс выше.")

WORDS = {"взгляд": "1", "стер": "1", "👁": "1", "мью": "2", "мьюинг": "2", "🤫": "2",
         "фрейм": "3", "🦴": "3"}

PENDING = {}       # chat_id -> вызов
LAST = {}          # (chat_id, user_id) -> время последнего боя
_TASKS = set()


def random_moves():
    return "".join(random.choice("123") for _ in range(3))


def parse_cards(text):
    """'мью взгляд фрейм' -> '213'. Обычный разговор (есть посторонние слова) -> None."""
    text = (text or "").lower().replace("\ufe0f", "")
    digits = re.sub(r"[\s,.;/-]", "", text)
    if re.fullmatch(r"[123]{3}", digits):
        return digits
    tokens = re.findall(r"[а-яё]+|[👁🤫🦴]", text)
    rest = re.sub(r"[а-яё]+|[👁🤫🦴]|[\s,.;>/-]", "", text)
    if rest or not tokens or any(t not in WORDS for t in tokens):
        return None
    return "".join(WORDS[t] for t in tokens)


def show(cards):
    return ", ".join(MOVES[c] for c in cards)


def pick_prompt(foe, hand):
    # пример в другом порядке, чем розданы карты: видно, что переставлять можно
    turned = hand[1:] + hand[:1]
    example = " ".join({"1": "взгляд", "2": "мью", "3": "фрейм"}[c] for c in turned)
    return (f"⚔️ <b>Могбатл против {html.escape(foe)}</b>\n\n"
            f"Твои карты: {show(hand)}\n\n"
            "<b>Что сделать:</b> ответь здесь тремя словами или цифрами, в каком порядке сыграть карты. "
            "Первое идёт в 1-й раунд, второе во 2-й, третье в 3-й.\n\n"
            f"Например: <code>{example}</code>\n"
            f"Или цифрами: <code>{turned}</code> (1 = взгляд, 2 = мью, 3 = фрейм)\n\n"
            "👁 взгляд бьёт 🤫 мьюинг\n🤫 мьюинг бьёт 🦴 фрейм\n🦴 фрейм бьёт 👁 взгляд\n\n"
            f"Есть {PICK_WAIT} секунд. Соперник твой порядок не увидит.")


def roll():
    """(выпавший лукс, итоговый с учётом ascension)."""
    base = random.randint(1, 100)
    return base, base + 20 if base < 35 else base


def fight(a_moves, b_moves, a_lux, b_lux):
    """Возвращает (раунды [0/1/None], победитель 0/1/None)."""
    by_lux = 0 if a_lux > b_lux else 1 if b_lux > a_lux else None
    rounds = []
    for a, b in zip(a_moves, b_moves):
        rounds.append(by_lux if a == b else 0 if (a, b) in BEATS else 1)
    a, b = rounds.count(0), rounds.count(1)
    return rounds, 0 if a > b else 1 if b > a else by_lux


def stake(winner_lux, loser_lux):
    diff = winner_lux - loser_lux
    if diff < 0:
        return 120          # камбэк
    return 50 if diff <= 15 else 120 if diff <= 40 else 250


def rank(aura):
    return next(name for low, name in RANKS if aura >= low)


def _db():
    db = sqlite3.connect(DB, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS aura (chat_id INTEGER, user_id INTEGER, "
               "name TEXT, aura INTEGER, PRIMARY KEY (chat_id, user_id))")
    db.execute("CREATE TABLE IF NOT EXISTS streak (chat_id INTEGER, user_id INTEGER, "
               "wins INTEGER, PRIMARY KEY (chat_id, user_id))")
    db.execute("CREATE TABLE IF NOT EXISTS daily (chat_id INTEGER, user_id INTEGER, "
               "day TEXT, PRIMARY KEY (chat_id, user_id))")
    return db


def get_aura(chat_id, user_id):
    with closing(_db()) as db:
        row = db.execute("SELECT aura FROM aura WHERE chat_id=? AND user_id=?",
                         (chat_id, user_id)).fetchone()
    return row[0] if row else START_AURA


def transfer(chat_id, winner, loser, amount):
    """winner и loser: (id, имя). Возвращает (переведено, аура победителя, аура проигравшего)."""
    won, lost = get_aura(chat_id, winner[0]), get_aura(chat_id, loser[0])
    amount = min(amount, lost)
    with closing(_db()) as db, db:
        db.executemany("INSERT OR REPLACE INTO aura VALUES (?,?,?,?)", (
            (chat_id, winner[0], winner[1], won + amount),
            (chat_id, loser[0], loser[1], lost - amount)))
    return amount, won + amount, lost - amount


def add_streak(chat_id, winner, loser):
    """winner и loser: (id, имя). Возвращает (побед подряд, бонус ауры)."""
    with closing(_db()) as db, db:
        row = db.execute("SELECT wins FROM streak WHERE chat_id=? AND user_id=?",
                         (chat_id, winner[0])).fetchone()
        wins = (row[0] if row else 0) + 1
        db.executemany("INSERT OR REPLACE INTO streak VALUES (?,?,?)",
                       ((chat_id, winner[0], wins), (chat_id, loser[0], 0)))
    bonus = STREAK_BONUS if wins >= STREAK_FROM else 0
    if bonus:
        _set_aura(chat_id, winner, get_aura(chat_id, winner[0]) + bonus)
    return wins, bonus


def _set_aura(chat_id, player, aura):
    with closing(_db()) as db, db:
        db.execute("INSERT OR REPLACE INTO aura VALUES (?,?,?,?)",
                   (chat_id, player[0], player[1], aura))


def looksmax(chat_id, player, today=None):
    """Ежедневный бонус. Возвращает (прибавка, аура) или (None, аура), если уже брали."""
    today = today or date.today().isoformat()
    aura = get_aura(chat_id, player[0])
    with closing(_db()) as db, db:
        row = db.execute("SELECT day FROM daily WHERE chat_id=? AND user_id=?",
                         (chat_id, player[0])).fetchone()
        if row and row[0] == today:
            return None, aura
        db.execute("INSERT OR REPLACE INTO daily VALUES (?,?,?)", (chat_id, player[0], today))
    gain = random.randint(30, 80)
    _set_aura(chat_id, player, aura + gain)
    return gain, aura + gain


def top(chat_id):
    with closing(_db()) as db:
        return db.execute("SELECT name, aura FROM aura WHERE chat_id=? "
                          "ORDER BY aura DESC LIMIT 10", (chat_id,)).fetchall()


def battle_text(chat_id, first, second, rolls=None):
    """first и second: (id, имя, ходы). Считает бой, меняет ауру, возвращает HTML."""
    players = (first, second)
    rolls = rolls or (roll(), roll())
    rounds, win = fight(first[2], second[2], rolls[0][1], rolls[1][1])
    names = [html.escape(p[1]) for p in players]
    lines = ["⚔️ <b>МОГБАТЛ</b>"]
    for name, (base, lux) in zip(names, rolls):
        boost = f" (было {base}, 🚀 ascension)" if lux != base else ""
        lines.append(f"{name}: <b>{lux}</b>{boost}")
    lines.append("")
    for i, result in enumerate(rounds):
        verdict = "ничья" if result is None else f"раунд за {names[result]}"
        lines.append(f"{i + 1}️⃣ {MOVES[first[2][i]]} vs {MOVES[second[2][i]]}: {verdict}")
    lines.append("")
    if win is None:
        lines.append("🤝 Взаимный фрод, оба норми. Аура не меняется.")
        return "\n".join(lines)
    lose = 1 - win
    w_lux, l_lux = rolls[win][1], rolls[lose][1]
    amount, w_aura, l_aura = transfer(
        chat_id, players[win][:2], players[lose][:2], stake(w_lux, l_lux))
    title = {50: "ЛЕГОНЬКО МОГНУЛ", 120: "ЖЁСТКО ЗАЛУКМАКСИЛ", 250: "ПЕРЕМОГАЛ В ДНО"}[stake(w_lux, l_lux)]
    score = f"{rounds.count(win)}:{rounds.count(lose)}"
    lines.append(f"💪 <b>{names[win]} {title}</b> соперника ({score})")
    if w_lux < l_lux:
        lines.append("🔥 Камбэк, мы так вернулись!")
    lines.append(f"{names[win]}: {w_aura} ауры 📈 +{amount}")
    lines.append(f"{names[lose]}: {l_aura} ауры 📉 −{amount}")
    wins, bonus = add_streak(chat_id, players[win][:2], players[lose][:2])
    if bonus:
        lines.append(f"⚡ {wins} побед подряд: ещё +{bonus}, итого {w_aura + bonus}")
    return "\n".join(lines)


def _spawn(coro):
    task = asyncio.ensure_future(coro)
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return task


def register_mogbattle(client, add_raw_handler):

    async def expire(chat_id, challenge):
        await asyncio.sleep(WAIT)
        if PENDING.get(chat_id) is challenge:
            del PENDING[chat_id]
            await say(chat_id, f"⌛ Могбатл отменён: {challenge['foe']} не ответил за {WAIT} секунд.")

    async def say(chat_id, text, reply_to=None):
        await client.send_message(chat_id, text, reply_to=reply_to, parse_mode="html")

    async def finish(chat_id, game):
        """Вскрывает карты. Кто не прислал порядок, играет случайным."""
        del PENDING[chat_id]
        players = []
        for player_id, name, hand in game["players"]:
            moves = game["picks"].get(player_id) or "".join(random.sample(hand, 3))
            players.append((player_id, name, moves))
        await say(chat_id, battle_text(chat_id, *players, rolls=game["rolls"]))

    async def pick_timeout(chat_id, game):
        await asyncio.sleep(PICK_WAIT)
        if PENDING.get(chat_id) is not game:
            return
        if game["picks"]:
            await finish(chat_id, game)
        else:
            del PENDING[chat_id]
            await say(chat_id, "⌛ Могбатл отменён: никто не прислал карты.")

    async def instant(peer, text):
        await type(client).send_message(client, peer, text, parse_mode="html")

    async def send_prompts(chat_id, game, users):
        first, second = game["players"]
        async def one(user, mine, foe):
            try:
                await instant(user, pick_prompt(foe[1], mine[2]))
            except Exception:
                log.warning("Могбатл: не удалось написать в личку %s", mine[0], exc_info=True)

        await asyncio.gather(one(users[0], first, second), one(users[1], second, first))

    async def pick_handler(event):
        # личка: входящие сообщения участников и «Избранное» владельца
        if not event.is_private or event.chat_id != event.sender_id:
            return
        moves = parse_cards(event.raw_text)
        if moves is None:
            return
        for chat_id, game in list(PENDING.items()):
            hands = {p[0]: p[2] for p in game.get("players", ())}
            hand = hands.get(event.sender_id)
            if hand is None:
                continue
            if sorted(moves) != sorted(hand):
                await instant(event.chat_id, f"Нужны все три твои карты в любом порядке: {show(hand)}")
                return
            changed = event.sender_id in game["picks"]
            game["picks"][event.sender_id] = moves
            done = len(game["picks"]) == 2
            if done:
                await finish(chat_id, game)
            status = "смотри чат." if done else "ждём соперника, порядок ещё можно поменять."
            await instant(event.chat_id, f"{'🔁 Заменил' if changed else '✅ Принято'}: {show(moves)}. Дальше: {status}")
            return

    add_raw_handler(pick_handler, events.NewMessage())

    def cooldown_left(chat_id, user_id):
        passed = time.monotonic() - LAST.get((chat_id, user_id), -COOLDOWN)
        return max(0, int(COOLDOWN - passed))

    @client.on(events.NewMessage(
        pattern=r"(?i)^/(?:mog|go|aura|auratop|looksmax)(?:@\w+)?(?:\s+.*)?$"
    ))
    async def mogbattle_handler(event):
        if not event.is_group:
            return
        parts = event.raw_text.split(maxsplit=1)
        command = parts[0].split("@")[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        chat_id = event.chat_id
        sender = await event.get_sender()
        if not isinstance(sender, User) or sender.bot:
            return
        name = (sender.first_name or sender.username or "Участник")[:32]

        if command == "/aura":
            aura = get_aura(chat_id, sender.id)
            await say(chat_id, f"🌀 {html.escape(name)}: <b>{aura}</b> ауры, {rank(aura)}")
            return
        if command == "/looksmax":
            gain, aura = looksmax(chat_id, (sender.id, name))
            text = (f"🧴 {html.escape(name)} лукмаксится: +{gain} ауры, теперь <b>{aura}</b>"
                    if gain else f"⏳ {html.escape(name)}, сегодня уже лукмаксился. Приходи завтра.")
            await say(chat_id, text)
            return
        if command == "/auratop":
            rows = top(chat_id)
            body = "\n".join(f"{i}. {html.escape(n)}: {a}, {rank(a)}"
                             for i, (n, a) in enumerate(rows, 1)) or "Боёв ещё не было."
            await say(chat_id, "🏆 <b>Топ ауры</b>\n" + body)
            return

        if command == "/mog" and arg.lower() == "help":
            await say(chat_id, "⚔️ Ответь на сообщение: <b>/mog</b>\n\n" + HELP)
            return

        left = cooldown_left(chat_id, sender.id)

        if command == "/mog":
            reply = await event.get_reply_message()
            target = await reply.get_sender() if reply else None
            if not isinstance(target, User) or target.bot or target.id == sender.id:
                await say(chat_id, "Ответь командой /mog на сообщение соперника.", reply_to=event.id)
                return
            # от проверки до записи вызова нет await: два боя разом не начнутся
            if chat_id in PENDING or left or cooldown_left(chat_id, target.id):
                await say(chat_id, "⏳ Арена занята или кто-то из вас ещё на перерыве.")
                return
            foe = (target.first_name or target.username or "Участник")[:32]
            challenge = {"from": (sender.id, name), "user": sender, "to": target.id,
                         "foe": html.escape(foe)}
            PENDING[chat_id] = challenge
            text = (f"⚔️ <b>{html.escape(name)}</b> хочет вызвать "
                    f'<a href="tg://user?id={target.id}">{html.escape(foe)}</a> на могбатл!\n\n'
                    f"Напиши <b>/go</b>, чтобы принять. Есть {WAIT} секунд.\n\n{HELP}")
            try:
                await say(chat_id, text)
            except Exception:
                if PENDING.get(chat_id) is challenge:
                    del PENDING[chat_id]
                raise
            if PENDING.get(chat_id) is challenge:
                _spawn(expire(chat_id, challenge))
            return

        challenge = PENDING.get(chat_id)
        if not challenge or challenge.get("to") != sender.id:
            return
        first = challenge["from"]
        LAST[(chat_id, first[0])] = LAST[(chat_id, sender.id)] = time.monotonic()
        game = {"players": [(first[0], first[1], random_moves()), (sender.id, name, random_moves())],
                "rolls": (roll(), roll()), "picks": {}}
        PENDING[chat_id] = game
        # сначала личка: она не должна ждать, пока «напечатается» сообщение в чат
        await send_prompts(chat_id, game, (challenge["user"], sender))
        _spawn(pick_timeout(chat_id, game))
        me = await client.get_me()
        lines = ["🃏 <b>Карты розданы</b>"]
        for (_, player, hand), (_, lux) in zip(game["players"], game["rolls"]):
            lines.append(f"{html.escape(player)} (лукс <b>{lux}</b>): {show(hand)}")
        lines.append(f'\nНапишите <a href="tg://user?id={me.id}">мне в личку</a> порядок своих карт, '
                     f"например: мью взгляд фрейм. Инструкцию я прислал туда же.")
        await say(chat_id, "\n".join(lines))

    log.info("Модуль могбатла загружен")
