"""Мост между судом в userbot и сайтом (Supabase). Telegram-команды не меняются.

Что делает:
  • после каждого шага суда кладёт в очередь снимок дела, список ролей и новые события;
  • очередь лежит в sqlite: если телефон остался без сети, всё уйдёт позже и по порядку;
  • выдаёт каждому игроку личную ссылку (в личные сообщения), зрителям даёт публичную;
  • забирает действия игроков с сайта и пропускает их через тот же E.handle, что и команды.
Если в config.py нет SUPABASE_URL / SUPABASE_SERVICE_KEY / COURT_SITE_URL, модуль молчит.
"""
import asyncio
import hashlib
import html
import json
import random
import re
import secrets
import sqlite3
import time
from pathlib import Path

import requests

from administration.bot_logging import get_logger

log = get_logger("court_web")
QUEUE_DB = Path(__file__).with_name("court_web_queue.db")
PULL_EVERY = 1.5
BEAT_EVERY = 15.0
_started = False
_client = None
_rolls = []          # броски d20, которые движок сделал с прошлой отправки


def _hook_rolls():
    from fun_commands import court_engine as E
    if getattr(E.roll_d20, "_web", False):
        return
    orig = E.roll_d20

    def wrapped(dc, parts=(), rng=None):
        roll = orig(dc, parts) if rng is None else orig(dc, parts, rng)
        try:
            _rolls.append({"n": roll.natural, "mod": roll.mod, "total": roll.total, "dc": roll.dc,
                           "band": roll.band, "parts": [[v, why] for v, why in roll.parts]})
        except Exception:
            pass
        return roll
    wrapped._web = True
    E.roll_d20 = wrapped


def _cfg(name, default=""):
    try:
        import config
        return getattr(config, name, default) or default
    except Exception:
        return default


def enabled():
    return bool(_cfg("SUPABASE_URL") and _cfg("SUPABASE_SERVICE_KEY") and _cfg("COURT_SITE_URL"))


def _headers(extra=None):
    key = _cfg("SUPABASE_SERVICE_KEY")
    h = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    h.update(extra or {})
    return h


def _rest(method, path, body=None, prefer=None):
    r = requests.request(method, _cfg("SUPABASE_URL").rstrip("/") + "/rest/v1/" + path,
                         headers=_headers({"Prefer": prefer} if prefer else None),
                         data=json.dumps(body, ensure_ascii=False, default=str) if body is not None else None,
                         timeout=15)
    r.raise_for_status()
    return r.json() if r.text else None


# ───────────── Очередь ─────────────

def _db():
    conn = sqlite3.connect(QUEUE_DB)
    conn.execute("CREATE TABLE IF NOT EXISTS q (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT, body TEXT, prefer TEXT)")
    return conn


def enqueue(path, body, prefer=None):
    conn = _db()
    with conn:
        conn.execute("INSERT INTO q (path, body, prefer) VALUES (?,?,?)",
                     (path, json.dumps(body, ensure_ascii=False, default=str), prefer))
    conn.close()


async def _flush_loop():
    delay = 1.0
    while True:
        try:
            conn = _db()
            row = conn.execute("SELECT id, path, body, prefer FROM q ORDER BY id LIMIT 1").fetchone()
            conn.close()
            if not row:
                await asyncio.sleep(0.7)
                continue
            await asyncio.to_thread(_rest, "POST", row[1], json.loads(row[2]), row[3])
            conn = _db()
            with conn:
                conn.execute("DELETE FROM q WHERE id=?", (row[0],))
            conn.close()
            delay = 1.0
        except requests.HTTPError as e:
            if e.response is not None and 400 <= e.response.status_code < 500 and e.response.status_code != 429:
                log.warning("Сайт отклонил запись, пропускаю: %s", e.response.text[:200])
                conn = _db()
                with conn:
                    conn.execute("DELETE FROM q WHERE id=(SELECT MIN(id) FROM q)")
                conn.close()
            else:
                await asyncio.sleep(delay); delay = min(delay * 2, 60)
        except Exception:
            await asyncio.sleep(delay); delay = min(delay * 2, 60)   # нет сети: ждём и повторяем


# ───────────── Данные дела ─────────────

def web_id(trial):
    return trial.flags.setdefault("web_id", secrets.token_urlsafe(6).replace("_", "x").replace("-", "y"))


def _uid(trial):
    n = trial.flags.get("web_n", 0) + 1
    trial.flags["web_n"] = n
    return f"{web_id(trial)}-{n}"


def clean(text):
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def roster(trial):
    out = {}
    for role in ("prosecutor", "lawyer", "defendant"):
        p = getattr(trial, role, None)
        if p:
            out[role] = p
    for key, p in (trial.witnesses or {}).items():
        if p:
            out[key] = p
    for camp, p in (trial.leaders or {}).items():      # лидеры присяжных: настоящие игроки
        if isinstance(p, dict) and p.get("id") and p.get("name"):
            out[f"leader_{camp}"] = p
    return {r: p for r, p in out.items() if isinstance(p, dict) and p.get("id")}


def snapshot(trial):
    from fun_commands import court_engine as E
    cur = trial.cur or {}
    cmds = [{"cmd": c, "desc": d} for c, d in E.phase_commands(trial)]
    turn = None
    if trial.phase == "trial" and cur and cur.get("kind") != "wcall":
        p = E.person_of(trial, cur["actor"])
        turn = {"actor": cur["actor"], "name": (p or {}).get("name", E.TITLES[cur["actor"]]), "kind": cur["kind"],
                "hint": E.STEP_HINTS.get(cur["kind"], "")}
    jury = [{"num": j.get("num"), "conf": j.get("conf"), "s": j.get("s")} for j in (trial.jurors or []) if isinstance(j, dict)]
    return {
        "id": web_id(trial), "chat_id": trial.chat_id, "number": trial.number, "title": trial.title,
        "phase": trial.phase,
        "state": {
            "round": trial.rnd, "deadline": trial.deadline, "circumstance": trial.circumstance,
            "step": {"kind": cur.get("kind"), "actor": cur.get("actor")} if cur else None,
            "evidence": trial.evidence, "contradictions": trial.contras, "experts": trial.experts,
            "points": trial.pts,
            "total": {"pros": sum(v.get("pros", 0) for v in trial.pts.values()), "def": sum(v.get("def", 0) for v in trial.pts.values())},
            "verdict": trial.verdict_text, "result": trial.result,
            "commands": cmds, "turn": turn, "jury": jury, "leaders": {k: (v or {}).get("name") for k, v in (trial.leaders or {}).items()},
            "witnesses": {k: (v or {}).get("name") for k, v in (trial.witnesses or {}).items()},
            "defendant": (trial.defendant or {}).get("name"),
        },
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def emit(trial, kind, text="", role=None, name=None, payload=None):
    enqueue("court_events", {"uid": _uid(trial), "court_id": web_id(trial), "kind": kind, "role": role,
                             "name": name, "text": text, "payload": payload or {}},
            prefer="resolution=ignore-duplicates,return=minimal")


def public_link(trial):
    return f"{_cfg('COURT_SITE_URL').rstrip('/')}/#/court/{web_id(trial)}"


# ───────────── Хуки для court.py ─────────────

def on_deliver(trial, messages):
    """Вызывается из deliver(): отдаёт на сайт снимок, роли и реплики суда."""
    if not enabled():
        return
    try:
        cid = web_id(trial)
        _hook_rolls()
        rolls = list(_rolls); _rolls.clear()
        for r in rolls:
            emit(trial, "roll", "", payload=r)
        enqueue("court_cases?on_conflict=id", snapshot(trial), prefer="resolution=merge-duplicates,return=minimal")
        tokens = trial.flags.setdefault("web_tokens", {})
        for role, p in roster(trial).items():
            if role not in tokens:
                tokens[role] = secrets.token_urlsafe(18)
                enqueue("court_participants?on_conflict=court_id,role",
                        {"court_id": cid, "role": role, "tg_user_id": int(p["id"]), "name": p["name"],
                         "token_hash": hashlib.sha256(tokens[role].encode()).hexdigest()},
                        prefer="resolution=merge-duplicates,return=minimal")
                trial.flags.setdefault("web_dm", []).append(role)
        for item in messages:
            emit(trial, "verdict" if trial.verdict_text and item["text"] == trial.verdict_text else "court",
                 clean(item["text"]))
        if not trial.flags.get("web_phase") == trial.phase:
            trial.flags["web_phase"] = trial.phase
            emit(trial, "phase", trial.phase, payload={"round": trial.rnd})
    except Exception:
        log.exception("court_web.on_deliver")


async def after_deliver(client, trial):
    """Личные ссылки игрокам; публичная ссылка в чат один раз."""
    if not enabled():
        return
    try:
        from fun_commands.court import say
        if not trial.flags.get("web_announced"):
            trial.flags["web_announced"] = True
            await say(client, trial.chat_id, f"🏛 Заседание идёт на сайте. Смотреть может любой: {public_link(trial)}")
        pend = trial.flags.get("web_dm", [])
        for role in list(pend):
            p = roster(trial).get(role)
            if not p:
                pend.remove(role); continue
            try:
                await client.send_message(
                    int(p["id"]),
                    f"⚖️ Твоя личная ссылка на суд (никому не передавай): {public_link(trial)}?k={trial.flags['web_tokens'][role]}")
                pend.remove(role)
            except Exception:
                log.warning("Не удалось отправить ссылку игроку %s", p.get("name"))
    except Exception:
        log.exception("court_web.after_deliver")


# ───────────── Действия с сайта ─────────────

async def _apply(action):
    from fun_commands import court as C
    from fun_commands import court_engine as E
    session = next((s for s in C.SESSIONS.values()
                    if s.trial and s.trial.flags.get("web_id") == action["court_id"]), None)
    status = "failed"
    if session and session.trial.phase != "done":
        async with session.lock:
            trial = session.trial
            user = {"id": int(action["tg_user_id"]), "name": action["name"]}
            before = len(trial.log)
            E.handle(trial, user, action["verb"], action["arg"], time.time(), random)
            text = action["arg"]
            if text:
                actor = E.actor_of(trial, user["id"]) or action["role"]
                emit(trial, "say", text, role=action["role"], name=action["name"],
                     payload={"verb": action["verb"], "actor": actor})
            else:
                emit(trial, "say", "", role=action["role"], name=action["name"], payload={"verb": action["verb"]})
            await C.deliver(_client, session)
            status = "done"
    await asyncio.to_thread(_rest, "PATCH", f"court_actions?id=eq.{action['id']}", {"status": status})


async def _pull_loop():
    while True:
        try:
            rows = await asyncio.to_thread(_rest, "GET", "court_actions?status=eq.pending&order=id&limit=20")
            for a in rows or []:
                try:
                    await _apply(a)
                except Exception:
                    log.exception("Действие с сайта не выполнено")
                    await asyncio.to_thread(_rest, "PATCH", f"court_actions?id=eq.{a['id']}", {"status": "failed"})
        except Exception:
            await asyncio.sleep(5)
        await asyncio.sleep(PULL_EVERY)


async def _beat_loop():
    from fun_commands import court as C
    while True:
        for s in list(C.SESSIONS.values()):
            if s.trial and s.trial.flags.get("web_id") and s.trial.phase != "done":
                try:
                    await asyncio.to_thread(_rest, "PATCH", f"court_cases?id=eq.{s.trial.flags['web_id']}",
                                            {"bot_seen_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                except Exception:
                    pass
        await asyncio.sleep(BEAT_EVERY)


def start(client):
    """Один раз за запуск: запускает очередь, приём действий и сигнал «бот жив»."""
    global _started, _client
    if _started or not enabled():
        return
    _started, _client = True, client
    for coro in (_flush_loop(), _pull_loop(), _beat_loop()):
        asyncio.get_event_loop().create_task(coro)
    log.info("Мост с сайтом суда запущен")
