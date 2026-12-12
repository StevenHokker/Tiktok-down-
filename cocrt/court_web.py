"""Зал суда на сайте: лента в Firebase, ходы с сайта, в чате только набор и вердикт."""
import asyncio, hashlib, html, json, random, re, secrets, time
from pathlib import Path
import requests
from telethon import events
import config
from fun_commands import court as C, court_data as D, court_engine as E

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

SIDES = ("prosecutor", "lawyer")

def role_of(t, uid):
    actor, camp = E.actor_of(t, uid), E.leader_camp(t, uid)
    if actor:
        return actor                       # prosecutor, lawyer, defendant, w_pros, w_def
    if camp:
        return "leader_" + camp
    if any(i["status"] == "pending" and i["user"]["id"] == uid for i in t.invites):
        return "invited_witness"
    return "spectator"

def action(cmd, label):
    """Кнопка из команды движка: сайт не держит своего списка команд."""
    verb, _, rest = cmd[1:].partition(" ")
    out = {"v": verb, "label": label, "input": "none", "a": ""}
    if rest.startswith("@"):
        out["input"] = "username"
    elif rest.startswith("N "):
        out["input"] = "juror"
    elif rest.startswith(("(", "<")):
        out["input"] = "text"
    else:
        out["a"] = rest
    return out

def actions(t, uid):
    actor, camp, ph, step = E.actor_of(t, uid), E.leader_camp(t, uid), t.phase, t.cur or {}
    cmds = []
    if ph == "recruit":
        if not actor and uid != t.defendant["id"]:
            cmds = [c for c in E.phase_commands(t)
                    if not E.person_of(t, "prosecutor" if c[0] == "/прокурор" else "lawyer")]
    elif ph == "trial":
        if step.get("kind") == "wcall":
            invited = role_of(t, uid) == "invited_witness"
            pending = any(i["status"] == "pending" and i["side"] == actor for i in t.invites)
            for c in E.phase_commands(t):
                verb = c[0].split()[0]
                if verb in ("/принять", "/отказаться"):
                    ok = invited
                elif actor in SIDES and not t.witnesses[E.WSIDE[actor]]:
                    ok = (not pending and t.invite_count[actor] < D.MAX_INVITES) if verb == "/свидетель" \
                        else verb == "/без" and actor not in t.no_witness
                else:
                    ok = False
                if ok:
                    cmds.append(c)
        elif step and (E.person_of(t, step["actor"]) or {}).get("id") == uid:
            cmds = E.step_commands(t, step)
        if actor in SIDES:
            cmds = cmds + E.free_commands(t)
    elif ph == "jury_call":
        if uid not in E.role_ids(t) and not any(v["id"] == uid for q in t.volunteers.values() for v in q):
            cmds = E.phase_commands(t)
    elif ph == "deliberation":
        if camp and camp not in t.finished and t.actions_left[camp] > 0:
            cmds = E.phase_commands(t)
    elif ph == "voting":
        if camp and not t.votes.get(camp):
            cmds = E.phase_commands(t)
    return [action(c, label) for c, label in cmds]

def pick(items, *keys):
    """Только перечисленные поля: без Telegram ID и скрытых данных."""
    return [dict({k: x.get(k) for k in keys}, author=(x.get("author") or {}).get("name", "")) for x in items]

def name(p):
    return p["name"] if p else ""

def state(t, d=None):
    cur = (t.cur or {}) if t.phase == "trial" else {}
    kind, xc = cur.get("kind", ""), t.flags.get("xc") or {}
    target = E.cross_target(t, cur["actor"]) if kind == "xq" else xc.get("target") if kind in E.XKINDS else ""
    players = {}
    for code, p in DB.get("_bind", {}).items():
        uid = p["id"]
        players[code] = {"role": role_of(t, uid), "acts": actions(t, uid),
                         "voted": bool(t.votes.get(E.leader_camp(t, uid))),
                         "ack": (d or {}).get("ack", {}).get(code)}
    done, total = E.F.vote_progress(t) if t.phase in ("voting", "done") else (0, 0)
    return {
        "phase": t.phase, "rnd": t.rnd, "number": t.number, "title": t.title, "article": t.case_no,
        "turn": cur.get("actor", ""), "kind": kind, "mode": cur.get("mode", ""),
        "circle": cur.get("circle", 0), "circles": D.CROSS_CIRCLES, "target": target or "",
        "deadline": t.deadline, "now": time.time(),
        "names": {"defendant": name(t.defendant), "prosecutor": name(t.prosecutor), "lawyer": name(t.lawyer),
                  "w_pros": name(t.witnesses.get("w_pros")), "w_def": name(t.witnesses.get("w_def")),
                  "leader_obv": name(t.leaders.get("obv")), "leader_def": name(t.leaders.get("def"))},
        "left": t.actions_left, "finished": t.finished, "jurors": len(t.jurors),
        "votes": [done, total], "score": E.F.totals(t),
        "evidence": pick(t.evidence, "id", "camp", "text", "weight", "round", "counted"),
        "experts": pick(t.experts, "id", "camp", "subject", "quality", "force", "adj", "round", "counted"),
        "contras": pick(t.contras, "id", "camp", "text", "revealed", "round"),
        "players": players}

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

async def web_command(client, session, m, send):
    """Один ход из inbox. Проверки прав делает движок."""
    t = session.trial
    code = hashlib.sha256(str(m.get("s")).encode()).hexdigest()[:12].upper()
    user = DB.get("_bind", {}).get(code)
    arg = str(m.get("a", ""))[:400]
    verb = C.canonical_verb(str(m.get("v")), arg)
    if not user or not verb:
        return
    target = None
    if verb == "свидетель" and re.fullmatch(r"\s*@[A-Za-z]\w{3,31}\s*", arg):
        target = await C.resolve_user(client, None, arg.strip())     # get_entity + E.person + bot
    async with session.lock:
        if session.trial is not t or t.phase == "done":
            return
        cid = str(m.get("id") or "")[:40]
        msg_id = "web:" + cid if cid else None
        if msg_id and msg_id in t.seen:
            return
        E.handle(t, user, verb, arg, time.time(), random, msg_id=msg_id, target=target)
        errors = [x for x in t.outbox if x["reply"]]        # отказ видит только автор хода
        t.outbox = [x for x in t.outbox if not x["reply"]]
        err = html.unescape(re.sub("<[^>]+>", "", " ".join(x["text"] for x in errors)))
        room(t).setdefault("ack", {})[code] = {"id": cid, "err": err}
        await send(client, session)

async def notify_invites(cl, t, d):
    """Лента не видна в Telegram: приглашённого свидетеля зовём сообщением в чате."""
    for i in t.invites:
        key = f"{i['side']}:{i['until']}"
        if i["status"] == "pending" and key not in d.setdefault("told", []):
            sent = await C.say(cl, t.chat_id, f"📨 {E.mention(i['user'])}, вас зовут свидетелем. "
                               f"Ответьте /принять или /отказаться. Зал суда: {config.COURT_SITE}?r={d['room']}")
            C.remember(t, C.msg_id(sent), "junk")
            d["told"].append(key); save()

def setup(client):
    if getattr(client, "_court_web", False):
        return
    client._court_web = True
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
            await asyncio.to_thread(api, "PUT", d["room"] + "/feed/~state", state(t, d))
            if not d["link"]:
                await C.say(cl, t.chat_id, f"⚖️ Зал суда: {config.COURT_SITE}?r={d['room']}\n"
                            "Откройте сайт и напишите здесь роль с кодом, например /прокурор КОД")
                d["link"] = True; save()
            await notify_invites(cl, t, d)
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
                    if not s.trial: continue
                    d = room(s.trial)
                    inbox = await asyncio.to_thread(api, "GET", d["room"] + "/inbox") or {}
                    for key, m in inbox.items():
                        await asyncio.to_thread(api, "DELETE", f"{d['room']}/inbox/{key}")
                        await web_command(client, s, m, deliver)
                except Exception:
                    C.log.warning("Ошибка обмена с сайтом", exc_info=True)

    task = []
    async def start(update):
        if not task: task.append(asyncio.create_task(poll()))
    type(client).add_event_handler(client, start, events.Raw)
