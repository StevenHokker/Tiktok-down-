"""Зал суда на сайте: лента в Firebase, ходы с сайта, в чате только набор и вердикт."""
import asyncio, hashlib, html, json, random, re, secrets, time
from pathlib import Path
import requests
from telethon import events
import config
from fun_commands import court as C, court_engine as E

FILE = Path(__file__).with_name("court_web.json")
DB = json.loads(FILE.read_text()) if FILE.exists() else {}
ROLLS = {}
BUBBLE = {"обвинение": "TAKE THAT!", "защита": "OBJECTION!", "возражение": "OBJECTION!",
          "допрос": "HOLD IT!", "давление": "HOLD IT!", "дожать": "HOLD IT!", "улика": "TAKE THAT!",
          "оспорить": "OBJECTION!", "апелляция": "OBJECTION!", "заключение": "TAKE THAT!"}

def save(): FILE.write_text(json.dumps(DB, ensure_ascii=False))

def api(method, path, data=None):
    r = requests.request(method, f"{config.FIREBASE_URL.rstrip('/')}/rooms/{path}.json",
                         params={"auth": config.FIREBASE_SECRET}, json=data, timeout=10)
    r.raise_for_status()
    return r.json()

def room(t):
    d = DB.get(str(t.chat_id))
    if not d or d["at"] != t.created:
        d = DB[str(t.chat_id)] = {"at": t.created, "room": secrets.token_hex(8), "bind": {}, "link": False}
        save()
    return d

def role_of(t, uid):
    pairs = [("prosecutor", t.prosecutor), ("lawyer", t.lawyer), ("defendant", t.defendant)]
    pairs += [("witness", w) for w in t.witnesses.values()]
    return next((r for r, p in pairs if p and p.get("id") == uid), "jury")

def state(t):
    cur = t.cur or {}
    if t.phase in ("jury_call", "deliberation", "voting"):
        v = ["лидер", "убедить", "сомнение", "объединить", "порядок", "голос"]
    else:
        v = sorted(E.allowed_verbs(t, cur)) if cur else []
        v += [c.split()[0][1:] for c, _ in E.free_commands(t)]
    return {"turn": str(cur.get("actor", "")), "rnd": t.rnd, "phase": t.phase, "v": v,
            "bind": {c: role_of(t, p["id"]) for c, p in DB.get("_bind", {}).items()}}

old_throw, old_handle = E.throw, E.handle

def throw(trial, actor, *a, **k):
    r = old_throw(trial, actor, *a, **k)
    ROLLS.setdefault(trial.chat_id, []).append(
        {"k": "roll", "role": str(actor), "n": r.natural, "total": r.total, "dc": r.dc, "ok": r.success})
    return r

def handle(trial, user, verb, arg, *a, **k):
    before = (trial.sid, len(trial.log), len(trial.evidence))
    n = len(ROLLS.get(trial.chat_id, []))
    role = role_of(trial, user["id"])
    old_handle(trial, user, verb, arg, *a, **k)
    if arg and not re.fullmatch("[0-9A-Fa-f]{12}", arg.strip()) and before != (trial.sid, len(trial.log), len(trial.evidence)):
        word = C.canonical_verb(verb, arg) or verb
        ROLLS.setdefault(trial.chat_id, []).insert(n,
            {"k": "say", "role": role, "name": user["name"], "text": arg, "bubble": BUBBLE.get(word, "")})

def setup(client):
    E.throw, E.handle = throw, handle
    old_deliver, old_play = C.deliver, C.play_command

    async def deliver(cl, session, reply_to=None):
        t = session.trial
        d = room(t)
        items = ROLLS.pop(t.chat_id, []) + [
            {"k": "judge", "text": html.unescape(re.sub("<[^>]+>", "", m["text"]))} for m in t.outbox]
        try:
            for item in items:
                await asyncio.to_thread(api, "POST", d["room"] + "/feed", item)
            await asyncio.to_thread(api, "PUT", d["room"] + "/feed/~state", state(t))
            if not d["link"]:
                await C.say(cl, t.chat_id, f"⚖️ Зал суда: {config.COURT_SITE}?r={d['room']}\n"
                            "Откройте сайт и напишите здесь роль с кодом, например /прокурор КОД")
                d["link"] = True; save()
            if t.phase not in ("recruit", "done"):
                t.outbox = []          # игра идёт на сайте, чат не засоряем
        except Exception:
            C.log.warning("Сайт суда недоступен, пишу в чат", exc_info=True)
        await old_deliver(cl, session, reply_to)

    async def play(cl, event, session, rest, verb=None, arg=None):
        t, code = session.trial, (arg or "").strip().upper()
        if t and re.fullmatch("[0-9A-F]{12}", code):
            s = await event.get_sender()
            DB.setdefault("_bind", {})[code] = E.person(s); save()
        await old_play(cl, event, session, rest, verb, arg)

    C.deliver, C.play_command = deliver, play

    async def poll():
        while True:
            await asyncio.sleep(1.5)
            for chat, s in list(C.SESSIONS.items()):
                try:
                    t = s.trial
                    if not t: continue
                    d = room(t)
                    inbox = await asyncio.to_thread(api, "GET", d["room"] + "/inbox") or {}
                    for key, m in inbox.items():
                        await asyncio.to_thread(api, "DELETE", f"{d['room']}/inbox/{key}")
                        user = DB.get("_bind", {}).get(hashlib.sha256(str(m.get("s")).encode()).hexdigest()[:12].upper())
                        verb = C.canonical_verb(str(m.get("v")), str(m.get("a", "")))
                        if not user or not verb or verb == "свидетель": continue
                        async with s.lock:
                            if t.phase == "done": break
                            E.handle(t, user, verb, str(m.get("a", ""))[:400], time.time(), random)
                            await deliver(client, s)
                except Exception:
                    C.log.warning("Ошибка обмена с сайтом", exc_info=True)

    task = []
    async def start(update):
        if not task: task.append(asyncio.create_task(poll()))
    type(client).add_event_handler(client, start, events.Raw)
