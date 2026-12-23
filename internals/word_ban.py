import asyncio, json, re, unicodedata
from pathlib import Path
from telethon import events
from administration.bot_logging import get_logger

log = get_logger("word_ban")
CHAT = -1002081650924   # «Дурак онлайн»
USERS = ("skypejoynextqwerty", "darinakyyyy")
TEXT = "Слово Даринка в бане. Хуй пизда сковорода"
FILE = Path(__file__).with_name("word_ban.json")
S = r"[\W_]*"
RX = re.compile(
    S.join(["[дdδ∂]+", "[аa@4α*#]+", "[рrpρ]+", "[иiіїйyl1!|u*#]+", "[нnhη]+"])
    + S + r"(?:[кkκ]|\|<|[оo0*]+" + S + r"(?:[кkκ]|(?:ч|ch)" + S + r"[кkκеe])|ч|ch)[^\W\d_]*|lfhbyr[a-z]*")
try:
    state = json.loads(FILE.read_text(encoding="utf-8"))
except (OSError, ValueError):
    state = {"ids": {}, "off": []}

def norm(text):
    text = re.sub(r"(?<!\S)@[A-Za-z]\w{4,}|https?://\S+", " ", text or "").lower()
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        if ch not in "йё":
            ch = "".join(c for c in unicodedata.normalize("NFKD", ch)
                         if unicodedata.category(c) not in ("Mn", "Me", "Cf"))
        out.append(ch)
    return "".join(out)

def banned(chat, uid):
    return chat == CHAT and any(state["ids"].get(u) == uid for u in USERS if u not in state["off"])

def clean(chat, uid, text):
    return RX.sub(" ", norm(text)) if banned(chat, uid) else text

def save():
    FILE.write_text(json.dumps(state), encoding="utf-8")

def purge_sync(uid):
    from fun_commands.stats import activity, chat_stats
    conn = chat_stats._connect()
    try:
        with conn:
            bad = [i for i, w in conn.execute("SELECT id, word FROM dict") if RX.search(norm(w))]
            rows = conn.execute("SELECT hour, words FROM activity WHERE chat_id=? AND user_id=?", (CHAT, uid)).fetchall()
            for hour, blob in rows:
                have = activity.unpack(blob)
                minus = {i: -have[i] for i in bad if i in have}
                if minus:
                    activity.add(conn, CHAT, hour, uid, words=minus)
            conn.executemany("DELETE FROM all_words WHERE chat_id=? AND user_id=? AND word_id=?",
                             [(CHAT, uid, i) for i in bad])
    finally:
        conn.close()

async def purge():
    from fun_commands.stats import chat_stats
    await chat_stats.flush()
    async with chat_stats._db_lock():
        for u in USERS:
            uid = state["ids"].get(u)
            if uid and u not in state["off"]:
                await asyncio.get_running_loop().run_in_executor(None, purge_sync, uid)

async def start_word_ban(client):
    for u in USERS:
        if u not in state["ids"]:
            try:
                state["ids"][u] = (await client.get_entity(u)).id
                save()
            except Exception:
                log.warning("Не найден @%s", u, exc_info=True)
    try:
        await purge()
    except Exception:
        log.warning("Статистика не очищена", exc_info=True)

def register_word_ban(client, add_handler, is_owner):
    async def watch(event):
        if event.chat_id != CHAT or event.out:
            return
        name = (getattr(await event.get_sender(), "username", None) or "").lower()
        if name in USERS and name not in state["ids"]:
            state["ids"][name] = event.sender_id
            save()
        if banned(CHAT, event.sender_id) and RX.search(norm(event.raw_text)):
            await client.send_human_message(CHAT, TEXT, reply_to=event.id)

    async def command(event):
        if event.chat_id != CHAT or not is_owner(event):
            return
        cmd, who = event.pattern_match.group(1).lower(), (event.pattern_match.group(2) or "").lower()
        if who and who not in USERS:
            await event.reply("Только для: @" + ", @".join(USERS))
            return
        targets = [who] if who else list(USERS)
        off = set(state["off"])
        off = off - set(targets) if cmd == "даринбан" else off | set(targets)
        state["off"] = sorted(off)
        save()
        if cmd == "даринбан":
            await start_word_ban(client)
        done = "забанено" if cmd == "даринбан" else "разбанено"
        await event.reply(f"Слово {done} для: @" + ", @".join(targets))

    add_handler(watch, events.NewMessage(incoming=True))
    add_handler(watch, events.MessageEdited(incoming=True))
    add_handler(command, events.NewMessage(pattern=r"(?i)^/(даринбан|даринразбан)(?:@\w+)?(?:\s+@?(\w+))?\s*$"))
