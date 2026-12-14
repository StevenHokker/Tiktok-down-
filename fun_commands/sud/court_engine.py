"""Движок суда без Telegram: состояние, шаги, броски d20, присяжные, вердикт.

Движок ничего не отправляет и ничего не читает из сообщений: его кормят уже
разобранными командами (handle) и временем (tick), а он складывает готовые
сообщения в очередь trial.outbox. Поэтому tools/court_sim.py и тесты гоняют
сотни заседаний без сети, а court.py только доставляет сообщения в чат.

Свободный текст игроков движок не анализирует: улики, предметы экспертиз и
противоречия хранятся дословно и попадают в чат и protocol.txt как есть.
Исход любого действия решают команда, бросок d20, поправки и случайные события.

Данные для protocol.txt записываются в момент шага (trial.log), а не
восстанавливаются потом: сначала считает движок, потом тот же расчёт
оформляется словами.
"""
import html
import json
import random
import re
import unicodedata
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

from fun_commands.sud import court_data as D
from fun_commands.sud import court_feedback as F
from fun_commands.sud import court_lines as L
from fun_commands.sud import court_protocol as P

CASES_FILE = Path(__file__).with_name("court_cases.json")
PROTOCOL_NAME = "protocol.txt"
MAX_LINES = 0            # строк в одном сообщении суда: 0 — без ограничения, режем только по лимиту Telegram
MAX_CHARS = 3500         # запас до лимита Telegram в 4096

ACTORS = ("prosecutor", "lawyer", "defendant", "w_pros", "w_def")
CAMP = {"prosecutor": "pros", "w_pros": "pros", "lawyer": "def", "defendant": "def", "w_def": "def"}
TITLES = {
    "prosecutor": "Прокурор", "lawyer": "Адвокат", "defendant": "Подсудимый",
    "w_pros": "Свидетель обвинения", "w_def": "Свидетель защиты",
}
ICONS = {"prosecutor": "🔴", "lawyer": "🔵", "defendant": "🟡", "w_pros": "🟠", "w_def": "🟣"}
CAMP_WORDS = {"pros": "обвинение", "def": "защита"}
CAMP_GEN = {"pros": "обвинения", "def": "защиты"}
LEADER_TITLES = {"obv": "лидер обвинительной группы", "def": "лидер оправдательной группы"}
LEADER_SHORT = {"obv": "обвинения", "def": "оправдания"}
LEADER_GEN = {"obv": "лидера обвинительной группы", "def": "лидера оправдательной группы"}


class Reject(Exception):
    """Команда не принята: текст ошибки уйдёт игроку, состояние не меняется."""


# ───────────── Кубик ─────────────

@dataclass
class Roll:
    natural: int
    parts: list          # [(поправка, причина словами)]
    raw_mod: int         # сумма поправок до предела
    mod: int             # сумма поправок после предела
    capped: bool
    total: int
    dc: int
    band: str            # crit_ok, strong, ok, fail, crit_fail

    @property
    def success(self):
        return self.band in ("crit_ok", "strong", "ok")


def roll_d20(dc, parts=(), rng=random):
    """d20 + поправки против порога. 20 — всегда успех, 1 — всегда провал.
    Суммарная поправка не выходит за MOD_CAP."""
    natural = rng.randint(1, 20)
    parts = [(int(v), str(why)) for v, why in parts if v]
    raw = sum(v for v, _ in parts)
    mod = max(-D.MOD_CAP, min(D.MOD_CAP, raw))
    total = natural + mod
    if natural == 20:
        band = "crit_ok"
    elif natural == 1:
        band = "crit_fail"
    elif total >= dc + D.STRONG_MARGIN:
        band = "strong"
    elif total >= dc:
        band = "ok"
    else:
        band = "fail"
    return Roll(natural, parts, raw, mod, raw != mod, total, dc, band)


# ───────────── База дел и наказание ─────────────

_CASES = None
_RECENT = {}


def load_cases():
    global _CASES
    if _CASES is None:
        data = json.loads(CASES_FILE.read_text(encoding="utf-8"))
        _CASES = [c for c in data if c.get("circumstances") and c.get("sanctions")]
        if not _CASES:
            raise RuntimeError("court_cases.json пуст")
    return _CASES


def pick_case(chat_id=0, rng=random):
    """(статья, обстоятельство): без повторов подряд внутри чата."""
    from collections import deque
    cases = load_cases()
    recent = _RECENT.setdefault(chat_id, deque(maxlen=30))
    pool = [
        (case, i) for case in cases for i in range(len(case["circumstances"]))
        if (case["number"], i) not in recent
    ] or [(case, i) for case in cases for i in range(len(case["circumstances"]))]
    case, index = rng.choice(pool)
    recent.append((case["number"], index))
    return case, case["circumstances"][index]


_MIN = {"fine": 5000, "compulsory": 60, "corrective": 2,
        "restriction": 2, "forced": 2, "arrest": 1, "prison": 2}
_LABELS = {
    "corrective": "🛠 Исправительные работы",
    "restriction": "🚧 Ограничение свободы",
    "forced": "⛏ Принудительные работы",
    "arrest": "🚔 Арест",
    "prison": "⛓ Лишение свободы",
}


def _plural(n, one, few, many):
    n = abs(n) % 100
    if 11 <= n <= 14:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def _duration(months):
    years, rest = divmod(months, 12)
    parts = []
    if years:
        parts.append(f"{years} {_plural(years, 'год', 'года', 'лет')}")
    if rest:
        parts.append(f"{rest} мес.")
    return " ".join(parts) or "1 мес."


def roll_punishment(sanctions, severity=0.5, soft=False, rng=random):
    """Случайный вид наказания из санкции статьи; severity (0..1) сдвигает меру
    к верхнему пределу. soft — лишение свободы можно дать условно."""
    kinds = [k for k in sanctions if k != "life"]
    if not kinds:
        return "⚖️ Наказание на усмотрение суда"
    kind = rng.choice(kinds)
    spec = sanctions[kind]
    lo, hi = (spec if isinstance(spec, (list, tuple)) else (None, spec))
    lo = min(_MIN[kind], hi) if lo is None else lo
    mode = lo + (hi - lo) * max(0.0, min(1.0, severity))
    value = rng.triangular(lo, hi, mode)
    if kind == "fine":
        step = 1000 if hi >= 10000 else 1
        value = max(lo, round(value / step) * step)
        return f"💰 Штраф {int(value):,} ₽".replace(",", " ")
    if kind == "compulsory":
        value = max(lo, round(value / 10) * 10)
        return f"🛠 Обязательные работы — {int(value)} ч."
    months = max(lo, int(round(value)))
    text = f"{_LABELS[kind]} — {_duration(months)}"
    if kind == "prison" and soft:
        probation = max(6, min(60, months))
        text += f" условно, испытательный срок {_duration(probation)}"
    return text


# ───────────── Оформление ─────────────

def esc(text):
    return html.escape(str(text))


def clean_name(raw):
    raw = "".join(ch for ch in str(raw or "") if unicodedata.category(ch) not in ("Cf", "Cc", "Cs"))
    return " ".join(raw.split()).strip()


def person(user):
    """{'id', 'name'} из пользователя Telegram или любой заглушки с id и именем."""
    if user is None:
        return None
    if isinstance(user, dict):
        return {"id": int(user["id"]), "name": user["name"]}
    name = clean_name(
        getattr(user, "first_name", None) or getattr(user, "title", None)
        or getattr(user, "username", None) or ""
    ) or "Безымянный"
    return {"id": int(user.id), "name": name}


def mention(p):
    return f'<a href="tg://user?id={p["id"]}">{esc(p["name"])}</a>'


def cap1(text):
    """Первая буква заглавная, остальное как есть (str.capitalize портит #X1)."""
    return text[:1].upper() + text[1:]


def one_line(text):
    """Текст игрока в одну строку для чата (в протоколе он остаётся как есть)."""
    return " ".join(str(text).split())


_FLAVOR = random.Random()    # реплики и реакции берутся отдельным генератором: на кубик и итоги он не влияет


def pick(options):
    return _FLAVOR.choice(list(options))


def quote_line(text):
    """Цитата игрока (или бота вместо него) для чата: блок quote Telegram, одной строкой."""
    return f"<blockquote>«{esc(one_line(text))}»</blockquote>"


def two_jurors():
    a, b = _FLAVOR.sample(range(1, D.BOT_JURORS + 1), 2)
    return a, b




def jury_react(options):
    a, b = two_jurors()
    return "👥 " + pick(options).format(a=a, b=b)


def judge_line(kind, band):
    """Реплика судьи: по смыслу действия, иначе общая по исходу."""
    special = L.JUDGE_KIND.get(kind, {}).get(band)
    if special and _FLAVOR.random() < 0.7:
        return "🧑‍⚖️ " + pick(special)
    return "🧑‍⚖️ " + pick(L.JUDGE_SPEECH[band])


def span(seconds):
    seconds = int(seconds)
    if seconds < 120:
        return f"{seconds} сек"
    return f"{round(seconds / 60)} мин"


def pack(blocks, max_lines=MAX_LINES, max_chars=MAX_CHARS):
    """Склеивает блоки текста в сообщения. Лимита по строкам нет (max_lines=0):
    сообщение режется, только если не влезает в лимит Telegram по символам."""
    out, cur = [], []

    def flush():
        nonlocal cur
        if cur:
            out.append("\n".join(cur))
            cur = []

    for block in blocks:
        for line in str(block).split("\n"):
            while len(line) > max_chars:
                flush()
                out.append(line[:max_chars])
                line = line[max_chars:]
            if cur and (len("\n".join(cur + [line])) > max_chars or (max_lines and len(cur) >= max_lines)):
                flush()
            cur.append(line)
    flush()
    return out


# ───────────── Состояние ─────────────



@dataclass
class Trial:
    chat_id: int
    case_no: str = ""
    number: str = ""
    title: str = ""
    circumstance: str = ""
    sanctions: dict = field(default_factory=dict)
    dc: int = 11
    defendant: dict = None
    prosecutor: dict = None
    lawyer: dict = None
    phase: str = "recruit"        # recruit → trial → jury_call → deliberation → voting → done
    rnd: int = 0
    queue: list = field(default_factory=list)
    cur: dict = None
    sid: int = 0
    deadline: float = 0.0
    created: float = 0.0
    seen: list = field(default_factory=list)
    # материалы дела
    evidence: list = field(default_factory=list)
    experts: list = field(default_factory=list)
    contras: list = field(default_factory=list)
    witnesses: dict = field(default_factory=lambda: {"w_pros": None, "w_def": None})
    invites: list = field(default_factory=list)
    invite_count: dict = field(default_factory=lambda: {"prosecutor": 0, "lawyer": 0})
    no_witness: list = field(default_factory=list)
    testimony: dict = field(default_factory=dict)
    # баллы и поправки
    pts: dict = field(default_factory=dict)
    round_bonus: dict = field(default_factory=dict)
    oneshot: dict = field(default_factory=dict)
    flags: dict = field(default_factory=dict)
    last_exam: dict = None
    prelim: dict = None
    npc_used: list = field(default_factory=list)     # устарело: дежурных больше нет, поле нужно старым сохранениям
    # присяжные
    jurors: list = field(default_factory=list)
    leaders: dict = field(default_factory=lambda: {"obv": None, "def": None})
    volunteers: dict = field(default_factory=lambda: {"obv": [], "def": []})
    actions_left: dict = field(default_factory=lambda: {"obv": 0, "def": 0})
    finished: list = field(default_factory=list)
    npc_due: dict = field(default_factory=lambda: {"obv": 0.0, "def": 0.0})
    cohesion: dict = field(default_factory=lambda: {"obv": 0, "def": 0})
    last_event: str = ""
    last_actor: str = ""
    votes: dict = field(default_factory=dict)
    result: dict = None
    # выходные данные
    log: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    outbox: list = field(default_factory=list)
    verdict_text: str = ""
    protocol: str = ""
    sent: bool = False
    # Учёт сообщений для уборки после вердикта (заполняет слой Telegram).
    card_id: int = 0                                 # карточка дела: сообщение о начале суда
    junk: list = field(default_factory=list)         # сообщения суда, уберутся после вердикта
    cmds: list = field(default_factory=list)         # команды игроков, уберутся после вердикта
    keep: list = field(default_factory=list)         # вердикт и protocol.txt остаются
    cleaned: bool = False


def to_json(trial):
    data = asdict(trial)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def from_json(text):
    data = json.loads(text)
    known = {f.name for f in fields(Trial)}
    return Trial(**{k: v for k, v in data.items() if k in known})


# ───────────── Вывод в чат ─────────────

TEAM_BANNERS = {"pros": "🟥🟥🟥 <b>ОБВИНЕНИЕ</b>", "def": "🟦🟦🟦 <b>ЗАЩИТА</b>", "dft": "🟨🟨🟨 <b>ПОДСУДИМЫЙ</b>"}
_TEAM_WORDS = {"dft": ("подсудим",), "pros": ("прокурор", "обвинен", "обвинитель"),
               "def": ("адвокат", "защит", "оправдательн")}


def team_of(text):
    """Чья это реплика, по первой строке сообщения: обвинение, защита, подсудимый или никто."""
    first = re.sub(r"<a [^>]*>.*?</a>|<[^>]+>", "", str(text).split("\n", 1)[0]).lower()
    hit = [k for k, words in _TEAM_WORDS.items() if any(w in first for w in words)]
    return hit[0] if len(hit) == 1 else None


def team_banner(text):
    """Цветная шапка команды, чтобы ходы сторон не сливались в ленте."""
    team = team_of(text)
    return f"{TEAM_BANNERS[team]}\n{text}" if team else text


def say(trial, text, solo=False, reply=False, turn=False):
    """Кладёт блок текста в очередь. Подряд идущие блоки при flush_out склеиваются
    в сообщения до MAX_LINES строк; solo-блок всегда уходит отдельным сообщением.
    turn=True — это подсказка «слово вам»: при D.MERGE_TURN_PROMPT она дописывается
    к итогу предыдущего хода, чтобы игрок получал одно уведомление, а не два."""
    if not solo and not reply:
        text = team_banner(text)
    trial.pending.append({"text": text, "solo": solo, "reply": reply, "turn": turn})


def merge_turn_prompts(items):
    """Подсказка хода уходит в одном сообщении с тем, что было прямо перед ней (если это не solo-блок)."""
    if not D.MERGE_TURN_PROMPT:
        return list(items)
    out = []
    for item in items:
        if item.get("turn") and out and not out[-1]["solo"]:
            prev = dict(out[-1])
            prev["text"] = prev["text"] + "\n" + D.TURN_DIVIDER + "\n" + item["text"]
            out[-1] = prev
            continue
        out.append(item)
    return out


def flush_out(trial, reply_first=False):
    """Упаковывает накопленное в готовые сообщения trial.outbox."""
    groups, run = [], []
    for item in merge_turn_prompts(trial.pending):
        if item["solo"]:
            if run:
                groups.append(("run", run))
                run = []
            groups.append(("solo", [item]))
        else:
            run.append(item)
    if run:
        groups.append(("run", run))
    trial.pending = []

    first = True
    if D.SPLIT_OUTPUT:
        # Каждый вывод уходит отдельным сообщением: блоки разных команд и событий не склеиваются.
        for kind, items in groups:
            for item in items:
                for text in pack([item["text"]]):
                    trial.outbox.append({"text": text, "reply": bool(item["reply"]) or (reply_first and first)})
                    first = False
        return
    for kind, items in groups:
        texts = pack([i["text"] for i in items])
        for text in texts:
            reply = bool(items[0]["reply"]) or (reply_first and first)
            trial.outbox.append({"text": text, "reply": reply})
            first = False


def take_outbox(trial):
    out, trial.outbox = trial.outbox, []
    return out


# ───────────── Участники ─────────────

def person_of(trial, actor):
    if actor == "prosecutor":
        return trial.prosecutor
    if actor == "lawyer":
        return trial.lawyer
    if actor == "defendant":
        return trial.defendant
    return trial.witnesses.get(actor)


def who(trial, actor):
    """Имя для чата: роль и ссылка на игрока."""
    p = person_of(trial, actor)
    if p is None:
        return TITLES[actor].lower()
    return f"{TITLES[actor].lower()} {mention(p)}"


def nm(trial, actor):
    """«Прокурор <ссылка>» для сообщений чата."""
    p = person_of(trial, actor)
    if p is None:
        return TITLES[actor]
    return f"{TITLES[actor]} {mention(p)}"


def plain_who(trial, actor):
    p = person_of(trial, actor)
    if p is None:
        return TITLES[actor].lower()
    return f"{p['name']}"


def role_ids(trial):
    """id всех, кто занят в процессе (роли несовместимы друг с другом)."""
    ids = set()
    for actor in ACTORS:
        p = person_of(trial, actor)
        if p:
            ids.add(p["id"])
    for inv in trial.invites:
        if inv["status"] == "pending":
            ids.add(inv["user"]["id"])
    return ids


def actor_of(trial, user_id):
    for actor in ACTORS:
        p = person_of(trial, actor)
        if p and p["id"] == user_id:
            return actor
    return None


def leader_camp(trial, user_id):
    for camp in ("obv", "def"):
        p = trial.leaders.get(camp)
        if p and p["id"] == user_id:
            return camp
    return None


# ───────────── Поправки, баллы, журнал ─────────────

def add_oneshot(trial, actor, value, why):
    trial.oneshot.setdefault(actor, []).append([value, why])
    F.on_oneshot(trial, actor, value, why)


def mods_for(trial, actor, extra=(), oneshot=True):
    """Поправки к броску игрока: преимущество раунда от судьи, разовые бонусы и
    штрафы (списываются на этом броске), плюс пояснения конкретного действия."""
    parts = [(v, why) for v, why in trial.round_bonus.get(actor, [])]
    if oneshot:
        parts += [(v, why) for v, why in trial.oneshot.pop(actor, [])]
    parts += list(extra)
    return parts


def camp_weight(trial, camp):
    """Вес улик и экспертиз стороны: то, что она реально предъявила суду."""
    return (sum(e["weight"] for e in trial.evidence if e["camp"] == camp)
            + sum(expert_weight(x) for x in trial.experts if x["camp"] == camp))


def situation_mods(trial, actor):
    """Поправки по обстановке в зале для прокурора и адвоката: перевес улик, выявленные противоречия,
    сильный свидетель, отставание в счёте. Игрок видит их в подсказке хода и в строке броска."""
    if actor not in ("prosecutor", "lawyer"):
        return []
    camp = CAMP[actor]
    other = "def" if camp == "pros" else "pros"
    parts = []
    gap = camp_weight(trial, camp) - camp_weight(trial, other)
    if gap >= D.SIT_EVIDENCE_GAP:
        parts.append((D.SIT_EVIDENCE_BONUS, "за перевес по уликам и экспертизам"))
    elif gap <= -D.SIT_EVIDENCE_GAP:
        parts.append((D.SIT_EVIDENCE_MALUS, "за перевес улик у противника"))
    if any(c["camp"] == camp and c["revealed"] and c["stage"] == "trial" for c in trial.contras):
        parts.append((D.SIT_CONTRADICTION_BONUS, "за выявленное противоречие"))
    if trial.testimony.get("w_" + camp) in ("strong", "crit_ok"):
        parts.append((D.SIT_WITNESS_BONUS, "за убедительного свидетеля стороны"))
    pros, deff = total_pts(trial)
    behind = (deff - pros) if camp == "pros" else (pros - deff)
    if behind >= D.SIT_COMEBACK_GAP:
        parts.append((D.SIT_COMEBACK_BONUS, "за отставание в счёте: шанс отыграться"))
    return parts


def roll_preview(trial, actor, dc=None):
    """Что получит ближайший бросок игрока: порог и все поправки, без списания разовых."""
    parts = [(v, why) for v, why in trial.round_bonus.get(actor, [])]
    parts += [(v, why) for v, why in trial.oneshot.get(actor, [])]
    parts += situation_mods(trial, actor)
    parts = [(int(v), str(w)) for v, w in parts if v]
    return F.preview(trial.dc if dc is None else dc, parts)


def throw(trial, actor, rng, extra=(), dc=None, oneshot=True):
    """Бросок игрока с учётом всех поправок. Критические исходы оставляют след
    на следующем броске этого же игрока."""
    parts = mods_for(trial, actor, extra, oneshot)
    if oneshot:
        parts += situation_mods(trial, actor)
    roll = roll_d20(trial.dc if dc is None else dc, parts, rng)
    if roll.band == "crit_ok":
        if CAMP.get(actor) == "pros":
            trial.flags["pros_crits"] = trial.flags.get("pros_crits", 0) + 1
        add_oneshot(trial, actor, D.CRIT_OK_NEXT, "за предыдущий критический успех")
    elif roll.band == "crit_fail":
        add_oneshot(trial, actor, D.CRIT_FAIL_NEXT, "за предыдущий критический провал")
    return roll


def award(trial, camp, n):
    trial.pts.setdefault(str(trial.rnd), {"pros": 0, "def": 0})[camp] += n


def round_pts(trial, rnd):
    return trial.pts.get(str(rnd), {"pros": 0, "def": 0})


def total_pts(trial):
    pros = sum(v["pros"] for v in trial.pts.values())
    deff = sum(v["def"] for v in trial.pts.values())
    return pros, deff


def pts_phrase(camp, n):
    word = CAMP_WORDS[camp]
    if n > 0:
        return f"{word} получает {n} {_plural(n, 'балл', 'балла', 'баллов')}"
    if n < 0:
        return f"{word} теряет {abs(n)} {_plural(n, 'балл', 'балла', 'баллов')}"
    return f"{word} баллов не получает"


def record(trial, sec, head, lines):
    trial.log.append({"sec": sec, "head": head, "lines": list(lines)})


def head_of(trial, title, what):
    return f"[Раунд {trial.rnd} | {title} — {what}]"


def log_block(trial, title, what, rolls=(), extra=(), changes=(), before=(), after=(), sec="trial"):
    """Записывает блок шага в протокол в момент шага. Реплика игрока (если была) идёт дословно."""
    said = trial.flags.pop("quote", "")
    if said:
        before = [f"Реплика ({title.lower()}), дословно:", said] + list(before)
    block = P.step_block(head_of(trial, title, what), list(rolls), extra, changes, before, after)
    block["sec"] = sec
    trial.log.append(block)


def mark(roll):
    """Короткая оценка исхода без цифр (в чат числа с кубика не выводятся)."""
    return {"crit_ok": "✨ блестяще", "strong": "👍 сильно", "ok": "🙂 засчитано",
            "fail": "😬 мимо", "crit_fail": "💥 провал"}[roll.band]


# ───────────── Создание дела ─────────────

def new_trial(chat_id, defendant, now, rng=random, case=None, circumstance=None):
    """Новое дело: основа без улик (их стороны представят сами)."""
    trial = Trial(chat_id=chat_id, created=now)
    if case is None:
        case, circumstance = pick_case(chat_id, rng)
    trial.number = case["number"]
    trial.title = case["title"]
    trial.sanctions = case["sanctions"]
    trial.circumstance = circumstance
    trial.case_no = datetime.fromtimestamp(now).strftime("%y%m%d-%H%M")
    trial.dc = rng.randint(*D.DC_RANGE)
    trial.defendant = person(defendant) if not isinstance(defendant, dict) else defendant
    trial.deadline = now + D.RECRUIT_SECONDS
    say(trial, card_text(trial), solo=True, reply=True)
    flush_out(trial)
    return trial


def card_text(trial):
    def seat(actor, command):
        p = person_of(trial, actor)
        return mention(p) if p else f"свободно: /{command}"

    return "\n".join([
        f"⚖️ <b>Дело № {esc(trial.case_no)} · ст. {esc(trial.number)} УК РФ</b>",
        f"<i>{esc(trial.title)}</i>",
        f"📄 {esc(trial.circumstance)}",
        f"🟡 Подсудимый: {mention(trial.defendant)}",
        f"🔴 Прокурор: {seat('prosecutor', 'прокурор')}",
        f"🔵 Адвокат: {seat('lawyer', 'адвокат')}",
        f"⏳ На выбор ролей {span(D.RECRUIT_SECONDS)}. Пока не заняты обе роли, суд не начнётся. "
        f"Улик пока нет: их представят стороны.",
    ])


def claim_role(trial, user, side, now, rng):
    p = person(user)
    actor = "prosecutor" if side == "прокурор" else "lawyer"
    if trial.phase != "recruit":
        raise Reject("🙅 Роли уже розданы.")
    if person_of(trial, actor) is not None:
        raise Reject("🙅 " + rng.choice(L.ROLE_TAKEN))
    if p["id"] == trial.defendant["id"]:
        pool = L.PROSECUTOR_IS_ACCUSED if actor == "prosecutor" else L.LAWYER_IS_ACCUSED
        raise Reject("🙅 " + rng.choice(pool))
    other = "lawyer" if actor == "prosecutor" else "prosecutor"
    if person_of(trial, other) and person_of(trial, other)["id"] == p["id"]:
        raise Reject("🙅 " + rng.choice(L.BOTH_ROLES))
    if actor == "prosecutor":
        trial.prosecutor = p
    else:
        trial.lawyer = p
    if trial.prosecutor and trial.lawyer:
        begin(trial, now, rng)
    else:
        say(trial, card_text(trial), solo=True)


def end_recruit(trial, now, rng):
    """Время набора вышло. Дежурных нет: пока обе роли не заняты людьми, суд не начинается."""
    missing = [TITLES[a].lower() + "а" for a in ("prosecutor", "lawyer") if person_of(trial, a) is None]
    if not missing:
        begin(trial, now, rng)
        return
    if len(missing) == 2:
        head = "🚪 " + rng.choice(L.NO_SHOW)
    else:
        head = "🚪 Не набралось достаточно участников."
    say(trial, f"{head}\nНе занята роль: {' и '.join(missing)}. Суд не начинается, дело закрыто без заседания. "
               f"Новое дело запускает владелец командой /суд.", solo=True)
    trial.phase = "done"


def begin(trial, now, rng):
    trial.phase = "trial"
    say(trial, "🔔 " + rng.choice(L.OPENING))
    say(trial, F.RULES, solo=True)
    start_round(trial, 1, now)
    advance(trial, now, rng)


# ───────────── Раунды и шаги ─────────────

def mk(trial, kind, actor, opt=False, **extra):
    trial.sid += 1
    secs = D.OPTIONAL_SECONDS if opt else D.STEP_SECONDS
    step = {"sid": trial.sid, "kind": kind, "actor": actor, "opt": opt, "secs": secs, "rnd": trial.rnd}
    step.update(extra)
    return step


def start_round(trial, rnd, now):
    trial.rnd = rnd
    trial.flags["r2_mode"] = trial.flags.get("r2_mode") if rnd > 2 else None
    say(trial, f"⚖️ <b>Раунд {rnd} из {D.ROUNDS} · {L.ROUND_TITLES[rnd]}</b>\n🧑‍⚖️ " + pick(L.ROUND_INTRO[rnd]))
    if rnd == 1:
        trial.queue = [mk(trial, "charge", "prosecutor"), mk(trial, "statement", "defendant"),
                       mk(trial, "defense", "lawyer")]
    elif rnd == 2:
        trial.flags["r2_v2"] = True      # новый порядок: экспертизы сторон, затем оспаривание отдельной частью
        trial.queue = [mk(trial, "choice", "prosecutor"), mk(trial, "statement", "defendant"),
                       mk(trial, "counter", "lawyer")]
    elif rnd == 3:
        trial.queue = [mk(trial, "wcall", "both", secs=D.WITNESS_SECONDS)]
    else:
        trial.queue = [mk(trial, "closing", "prosecutor"), mk(trial, "closing", "lawyer"),
                       mk(trial, "last", "defendant")]


XKINDS = ("xq", "xa", "xr", "xb")     # четыре хода круга перекрёстного допроса
TARGET_WORDS = {"defendant": "подсудимому", "w_pros": "свидетелю обвинения", "w_def": "свидетелю защиты"}


def cross_target(trial, lead):
    """Кого допрашивает ведущий круга: свидетеля противоположной стороны, а если его нет, подсудимого.
    Прокурор допрашивает свидетеля защиты, адвокат свидетеля обвинения (как у Ace Attorney)."""
    witness = "w_def" if lead == "prosecutor" else "w_pros"
    return witness if trial.witnesses.get(witness) else "defendant"


def other_counsel(lead):
    return "lawyer" if lead == "prosecutor" else "prosecutor"


def build_cross(trial):
    """Очередь третьего раунда после вызова свидетелей: показания, затем CROSS_CIRCLES кругов допроса.
    Первый круг ведёт прокурор, второй адвокат. Ходы круга 2-4 ставятся в очередь по ходу круга
    (их порождает предыдущий ход), поэтому здесь только вопросы ведущих."""
    q = []
    for actor in ("w_pros", "w_def"):
        if trial.witnesses.get(actor):
            q.append(mk(trial, "testify", actor))
    for circle, lead in list(enumerate(("prosecutor", "lawyer"), 1))[:D.CROSS_CIRCLES]:
        q.append(mk(trial, "xq", lead, circle=circle))
    trial.queue = q


def push_step(trial, kind, actor, **extra):
    """Следующий ход круга идёт сразу, раньше остальной очереди."""
    trial.queue.insert(0, mk(trial, kind, actor, **extra))


def cross_tag(trial, step):
    """Строка-заголовок хода допроса: круг и номер хода из четырёх."""
    kind, circle = step["kind"], step.get("circle", 1)
    xc = trial.flags.get("xc") or {}
    if kind == "xq":
        what = f"1 из 4 · вопрос {TARGET_WORDS[cross_target(trial, step['actor'])]}"
    elif kind == "xa":
        what = "2 из 4 · ответ на вопрос"
    elif kind == "xr":
        what = "3 из 4 · возражение или встречный вопрос"
    else:
        what = ("4 из 4 · ответ на возражение" if step.get("mode") == "defend"
                else "4 из 4 · ответ на встречный вопрос")
    return f"🎙 <b>Перекрёстный допрос · круг {circle} из {D.CROSS_CIRCLES} · ход {what}</b>"


def step_commands(trial, step):
    """[(команда, что делает)] для текущего шага. Из них же берётся список допустимых слов."""
    kind = step["kind"]
    if kind == "charge":
        return [("/обвинение (речь)", "выдвинуть обвинение")]
    if kind == "defense":
        return [("/защита (речь)", "выступить в защиту")]
    if kind == "statement":
        return [("/оправдываюсь (реплика)", "оправдываться"),
                ("/отказаться", "отказаться от показаний"),
                ("/признаю (реплика)", "признать вину")]
    if kind == "choice":
        return [("/давление (реплика)", "надавить на подсудимого"),
                ("/экспертиза (предмет)", "запросить экспертизу")]
    if kind == "second":
        return [("/дожать (реплика)", "второй ход"), ("/пропустить", "не использовать")]
    if kind == "challenge":
        return [("/оспорить (реплика)", "оспорить экспертизу противника"),
                ("/апелляция (реплика)", "апелляция и повторная проверка"),
                ("/пропустить", "не оспаривать")]
    if kind == "counter":
        if trial.flags.get("r2_v2"):
            return [("/экспертиза (предмет)", "запросить свою экспертизу"), ("/защита (речь)", "обычная защита")]
        if trial.flags.get("r2_mode") == "expert":
            return [("/оспорить (реплика)", "оспорить экспертизу"),
                    ("/апелляция (реплика)", "апелляция и повторная проверка"),
                    ("/защита (речь)", "обычная защита")]
        return [("/экспертиза (предмет)", "запросить свою экспертизу"), ("/защита (речь)", "обычная защита")]
    if kind == "testify":
        return [("/показание (показания)", "дать показания")]
    if kind == "xq":
        return [("/допрос (вопрос)", f"задать вопрос {TARGET_WORDS[cross_target(trial, step['actor'])]}")]
    if kind in ("xa", "xb"):
        what = "ответить на возражение" if step.get("mode") == "defend" else "ответить на вопрос"
        return [("/ответ (реплика)", what)]
    if kind == "xr":
        return [("/возражение (реплика)", "возразить против вопроса или ответа"),
                ("/допрос (вопрос)", "задать встречный вопрос"), ("/пропустить", "не использовать")]
    if kind == "exam":      # заседания, начатые до перекрёстного допроса в два круга
        out = [("/допрос (вопросы)", step["label"])]
        if step["opt"]:
            out.append(("/пропустить", "не использовать"))
        return out
    if kind == "midlaw":
        return [("/возражение (реплика)", "возразить против вопросов прокурора"),
                ("/допрос (вопросы)", "задать свои вопросы"), ("/пропустить", "не использовать")]
    if kind == "closing":
        return [("/заключение (речь)", "заключительная речь")]
    if kind == "last":
        return [("/настаиваю (реплика)", "настаивать на невиновности"),
                ("/признаю (реплика)", "признать вину"), ("/снисхождение (реплика)", "просить снисхождения"),
                ("/отказаться", "отказаться от последнего слова")]
    return []


def allowed_verbs(trial, step):
    return {cmd.split()[0].lstrip("/") for cmd, _ in step_commands(trial, step)}


def free_commands(trial):
    out = []
    if trial.phase == "trial" and 1 <= trial.rnd <= 3:
        out.append(("/улика (текст)", "представить улику (сторонам, до 3 на сторону)"))
    if trial.phase == "trial" and trial.rnd in (2, 3):
        out.append(("/противоречие (текст)", "заявить противоречие (сторонам, до 2 на сторону)"))
    return out


STEP_HINTS = {
    "charge": "Бросок d20 решает, насколько убедительна речь: удача приносит очки обвинению.",
    "defense": "Бросок d20 решает, насколько убедительна речь: удача приносит очки защите.",
    "closing": "Бросок d20 решает, насколько убедительна речь: удача приносит очки вашей стороне.",
    "statement": "Оправдание — бросок на очки защиты. Признание вины отдаёт очки обвинению, но смягчит наказание. "
                 "Молчание очков не даёт, но ослабит вас на допросе и в последнем слове.",
    "choice": "Давление — бросок на очки; удачное ослабит обычную защиту адвоката в этом раунде. "
              "Экспертиза засчитается в конце раунда по своему весу.",
    "second": "Второй ход необязателен: он усиливает успех или исправляет неудачу первого.",
    "challenge": "Оспаривание экспертизы противника — бросок: успех снимет с неё очки; апелляция труднее, "
                 "а её провал даёт штраф следующему броску. Можно не оспаривать.",
    "xq": "Вопрос — бросок d20: успех приносит очки вашей стороне. Заявленное ранее противоречие раскроется "
          "на удачном вопросе и даст ещё балл.",
    "xa": "Ответ — бросок d20: уверенный ответ смягчает вопрос оппонента, а критический провал отдаёт очко "
          "спросившему. Промолчать можно без штрафа.",
    "xr": "Возражение — бросок: принятое возражение снимает очки вопроса, необоснованное даёт штраф "
          "к вашему следующему броску. Решение судьи будет после ответа второй стороны.",
    "last": "Настаивать — бросок на очки защиты. Признание и снисхождение дают очки обвинению, "
            "но смягчат наказание. Отказ очков не меняет.",
}


def step_hint(trial, step):
    """Строка «на что повлияет ход». Один раз за заседание на каждый вид хода: без повторов."""
    kind = step["kind"]
    text = STEP_HINTS.get(kind)
    if kind == "counter":
        if trial.flags.get("r2_v2"):
            text = ("Экспертиза — два броска (качество и сила), вес засчитается в конце раунда. Экспертизы сторон "
                    "оспариваются отдельной частью после этого хода. Защита — бросок на очки защиты.")
        else:
            text = ("Оспорить или подать апелляцию на экспертизу — бросок: успех снимет с неё очки; апелляция труднее, "
                    "а её провал даёт штраф следующему броску." if trial.flags.get("r2_mode") == "expert" else
                    "Защита — бросок на очки защиты. Своя экспертиза засчитается в конце раунда по своему весу.")
        kind = "counter_" + str(bool(trial.flags.get("r2_v2")) or trial.flags.get("r2_mode") == "expert")
    if not text:
        return ""
    seen = trial.flags.setdefault("hints", [])
    if kind in seen:
        return ""
    seen.append(kind)
    return "💡 " + text


def prompt(trial, step):
    actor = step["actor"]
    p = person_of(trial, actor)
    head = f"{ICONS[actor]} {TITLES[actor]} {mention(p)}, слово вам ({span(step['secs'])}):"
    lines = [head] + [f"• <code>{esc(c)}</code> — {esc(d)}" for c, d in step_commands(trial, step)]
    if step["kind"] in XKINDS:
        lines.insert(0, cross_tag(trial, step))
        if step["kind"] == "xq":
            lines.insert(1, "🧑‍⚖️ " + pick(L.CROSS_OPEN[step["actor"]]))
    if step["kind"] != "wcall" and actor in ("prosecutor", "lawyer", "defendant", "w_pros", "w_def"):
        x = find_expert(trial, step.get("xid")) if step["kind"] == "challenge" else None
        if x:
            lines.append(roll_preview(trial, actor, challenge_dc(trial, x)))
            lines.append(f"🔬 Экспертиза #{x['id']} {CAMP_GEN[x['camp']]} (вес {expert_weight(x)} из {D.EXPERT_CAP}): "
                         f"порог оспаривания {challenge_dc(trial, x)}, апелляции {challenge_dc(trial, x, True)}. "
                         "Чем весомее заключение, тем труднее его пошатнуть, а грубый провал может его усилить.")
        else:
            lines.append(roll_preview(trial, actor))
            if step["kind"] == "counter" and trial.flags.get("r2_mode") == "expert" and not trial.flags.get("r2_v2"):
                x = find_expert(trial, trial.flags.get("x_pros"))
                if x:
                    lines.append(f"🔬 Экспертиза #{x['id']} (вес {expert_weight(x)} из {D.EXPERT_CAP}): порог оспаривания "
                                 f"{challenge_dc(trial, x)}, апелляции {challenge_dc(trial, x, True)}.")
    hint = step_hint(trial, step)
    if hint:
        lines.append(hint)
    if not trial.flags.get("hint_said"):
        trial.flags["hint_said"] = True
        lines.append("💬 Говорите от лица своего героя: реплику пишите прямо после команды, например "
                     "<code>/обвинение Ваша честь, пельмень был последним!</code>")
    return "\n".join(lines)


def advance(trial, now, rng):
    """Ведёт процесс вперёд до ближайшего шага, где нужен человек. Ушедший
    подсудимый и шаги без участников отрабатываются сами."""
    for _ in range(400):
        if trial.phase != "trial":
            return
        if trial.cur is None:
            if not trial.queue:
                end_round(trial, now, rng)
                continue
            trial.cur = trial.queue.pop(0)
        step = trial.cur
        kind, actor = step["kind"], step["actor"]

        if kind == "wcall":
            open_witness_call(trial, step, now)
            return

        # Свидетель, которого уже нет, просто не даёт показаний.
        if actor in ("w_pros", "w_def") and not trial.witnesses.get(actor):
            record(trial, "trial", head_of(trial, TITLES[actor], "ответ" if kind in XKINDS else "показания"),
                   ["Свидетель покинул зал: " + ("ответа нет" if kind in XKINDS else "показаний нет")
                    + ", обе стороны остаются в прежнем положении."])
            trial.cur = None
            continue

        if actor == "defendant" and trial.flags.get("defendant_gone"):
            do_step(trial, step, "отказаться", "", now, rng, auto="подсудимый покинул зал")
            continue

        trial.deadline = now + step["secs"]
        say(trial, prompt(trial, step), turn=True)
        return


def skip_step(trial, step, why, penalty=True):
    """Шаг пропущен: броска нет, баллов нет. За пропуск основного хода — штраф на следующий бросок."""
    actor = step["actor"]
    lines_change = ["баллы не изменились"]
    if penalty and actor in ("prosecutor", "lawyer"):
        add_oneshot(trial, actor, D.SKIP_PENALTY, "за пропущенный ход")
        lines_change.append(f"следующий бросок {TITLES[actor].lower()}а получит {D.SKIP_PENALTY} за пропуск")
    fx = F.pop_effects(trial)
    log_block(trial, TITLES[actor], "ход пропущен",
              before=[f"Причина: {why}. Бросок не делался."], changes=lines_change)
    lines = []
    if why.startswith("время"):
        lines.append(f"⏱ {TITLES[actor]}: {why}. Ход пропущен"
                     + (", штраф к следующему броску." if penalty and actor in ("prosecutor", "lawyer") else "."))
    lines += fx                      # уведомление и штраф уходят одним сообщением
    if lines:
        say(trial, "\n".join(lines))


# ───────────── Действия шагов ─────────────


def clean_input(raw):
    """Текст игрока дословно. Меняются только переводы строк и нулевые символы."""
    return (raw or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()


def check_text(arg, verb, what="текст"):
    text = clean_input(arg)
    if not text:
        if verb in D.SPEECH_COMMANDS or what == "реплика":
            raise Reject(f"🎤 Нужна реплика! Напишите её сразу после команды: <code>/{verb} ваши слова</code>")
        raise Reject(f"❌ Нужен текст: <code>/{verb} ваш текст</code>")
    if len(text) > D.INPUT_LIMIT:
        raise Reject(
            f"❌ Текст слишком длинный: {len(text)} из {D.INPUT_LIMIT} символов. "
            f"Сократите его и отправьте команду заново: суд ничего не обрезает."
        )
    return text


def level_of(roll):
    """Уровень результата экспертизы: 0 низкий, 1 средний, 2 высокий."""
    if roll.band == "crit_fail":
        return 0
    if roll.band == "crit_ok":
        return 2
    diff = roll.total - roll.dc
    if diff <= D.EXPERT_LOW:
        return 0
    if diff >= D.EXPERT_HIGH:
        return 2
    return 1


def expert_weight(x):
    """Вес экспертизы 0..3: качество и сила (каждое 0..2) сводятся в шкалу, оспаривание вычитает.
    Шкала не обрезает сумму, поэтому оспорить можно и безупречную экспертизу."""
    base = D.EXPERT_SCALE[x["quality"] + x["force"]]
    return max(0, min(D.EXPERT_CAP, base + x["adj"]))


FORCE_TEXT = {
    0: "дала результат с низкой доказательной силой и почти не усиливает позицию {party}",
    1: "дала результат со средней доказательной силой и может учитываться как вспомогательный довод {party}",
    2: "дала результат с высокой доказательной силой и может быть использована в качестве аргумента {party}",
}
PARTY = {"pros": "обвинения", "def": "защиты"}




def wrote_by(p):
    return p["name"] if p else "не указан"


def make_expert(trial, actor, text, rng):
    camp = CAMP[actor]
    xid = f"X{len(trial.experts) + 1}"
    r_quality = throw(trial, actor, rng)
    r_force = throw(trial, actor, rng, oneshot=False)
    x = {"id": xid, "actor": actor, "camp": camp, "author": person_of(trial, actor), "subject": text,
         "quality": level_of(r_quality), "force": level_of(r_force), "adj": 0,
         "round": trial.rnd, "counted": False, "q_band": r_quality.band}
    trial.experts.append(x)
    weight = expert_weight(x)
    log_block(
        trial, TITLES[actor], f"экспертиза #{xid}",
        [("Бросок на качество проведения", r_quality), ("Бросок на доказательную силу", r_force)],
        changes=[
            f"качество проведения - {D.LEVEL_QUALITY[x['quality']]}, доказательная сила - {D.LEVEL_FORCE[x['force']]}",
            f"вес экспертизы {weight} из {D.EXPERT_CAP}: баллы {CAMP_GEN[camp]} судья засчитает в конце раунда",
        ],
        before=[f"Предмет экспертизы (дословно, ввёл: {wrote_by(x['author'])}):", text],
    )
    say(trial, "\n".join([
        f"🔬 {nm(trial, actor)} запросил экспертизу #{xid}:",
        quote_line(text),
        "🧪 Эксперт вернулся с заключением: экспертиза " + FORCE_TEXT[x["force"]].format(party=PARTY[camp]) + ".",
        F.dice(r_quality, "Качество"),
        F.dice(r_force, "Сила"),
        "🧑‍⚖️ " + pick(L.JUDGE_WEIGHT[weight]),
        f"📎 Вес экспертизы {weight} из {D.EXPERT_CAP}: столько баллов судья добавит в конце раунда",
    ]))
    return x


def challenge_dc(trial, x, appeal=False):
    """Порог оспаривания: чем весомее экспертиза, тем труднее её пошатнуть; слабую оспорить проще."""
    return (trial.dc + D.CHALLENGE_DC + (D.APPEAL_DC if appeal else 0)
            + D.CHALLENGE_PER_WEIGHT * (expert_weight(x) - 1))


def find_expert(trial, xid):
    for x in trial.experts:
        if x["id"] == xid:
            return x
    return None


def speech_result(trial, actor, phrase, roll, rng, extra="", text="", kind=""):
    """Выступление в чате: кто говорит, цитата, реакция судьи, реакция присяжных."""
    head = f"{ICONS[actor]} {nm(trial, actor)} {phrase}" + (":" if text else ".")
    lines = [head]
    if text:
        lines.append(quote_line(text))
    lines.append(F.dice(roll))
    lines.append(judge_line(kind, roll.band) + (" " + extra if extra else ""))
    say(trial, "\n".join(lines))


def finish(trial):
    trial.cur = None


def h_speech(trial, step, verb, arg, rng, auto, extra_parts=(), what=None, phrase=None):
    actor, kind = step["actor"], step["kind"]
    text = clean_input(arg)
    what = what or {"charge": "обвинение", "defense": "защита", "closing": "заключительная речь"}[kind]
    phrase = phrase or {"charge": "выдвинул обвинение", "defense": "выступил в защиту",
                        "closing": "произнёс заключительную речь"}[kind]
    roll = throw(trial, actor, rng, extra_parts)
    camp = CAMP[actor]
    n = D.POINTS[roll.band]
    award(trial, camp, n)
    log_block(trial, TITLES[actor], what, [("Бросок", roll)],
              changes=[pts_phrase(camp, n)] + (["следующий бросок получит штраф за критический провал"]
                                                if roll.band == "crit_fail" else
                                                ["следующий бросок получит бонус за критический успех"]
                                                if roll.band == "crit_ok" else []),
              before=[f"Действие совершил: {plain_who(trial, actor)}."] if auto else ())
    speech_result(trial, actor, phrase, roll, rng, text=text)
    finish(trial)


def h_statement(trial, step, verb, arg, rng, auto):
    actor = "defendant"
    name = mention(trial.defendant)
    text = clean_input(arg)
    why = {"время": "подсудимый не ответил в срок: суд считает это молчанием, а не признанием",
           "подсудимый покинул зал": "подсудимый покинул зал: заседание идёт заочно, это молчание, а не признание"}.get(auto, "")
    if verb == "оправдываюсь":
        roll = throw(trial, actor, rng)
        n = D.POINTS[roll.band]
        award(trial, "def", n)
        log_block(trial, "Подсудимый", "оправдывается", [("Бросок", roll)], changes=[pts_phrase("def", n)])
        speech_result(trial, actor, "оправдывается", roll, rng, text=text, kind="plea")
    elif verb == "признаю":
        first = trial.flags.get("admitted", 0) == 0
        n = D.ADMIT_POINTS if first else D.ADMIT_REPEAT_POINTS
        trial.flags["admitted"] = trial.flags.get("admitted", 0) + 1
        trial.flags["mitigating"] = True
        award(trial, "pros", n)
        changes = [pts_phrase("pros", n), "суд учтёт признание как смягчающее обстоятельство при наказании"]
        if first:
            add_oneshot(trial, "lawyer", D.ADMIT_LAWYER_PENALTY, "защищать признавшегося подсудимого труднее")
            changes.append(f"следующий бросок адвоката получит {D.ADMIT_LAWYER_PENALTY}")
        log_block(trial, "Подсудимый", "признаёт вину", changes=changes,
                  before=["Бросок не нужен: признание вины - выбор подсудимого, а не проверка."])
        say(trial, "\n".join(filter(None, [
            f"🟡 Подсудимый {name} признаёт вину" + (":" if text else "."),
            quote_line(text) if text else "",
            "🧑‍⚖️ " + pick(L.JUDGE_ADMIT),
            jury_react(L.JURY_ADMIT),
        ])))
    else:
        trial.flags["silent"] = trial.flags.get("silent", 0) + 1
        F.effect(trial, "🟢 Бафф прокурору: порог допроса подсудимого ниже на 1")
        F.effect(trial, "🔴 Дебафф подсудимому: −1 к последнему слову")
        log_block(trial, "Подсудимый", "отказ от показаний",
                  before=[why] if why else (),
                  changes=["баллов никто не получил: молчание не доказательство вины и обвинение не усиливает",
                           f"но на допросе третьего раунда порог для вопросов прокурора ниже на {abs(D.SILENCE_RESIST)}, "
                           f"а последнее слово даётся труднее ({D.SILENCE_LAST_WORD})"])
        say(trial, "\n".join([
            f"🟡 Подсудимый {name} отказался от показаний" + (" (не ответил в срок)." if auto == "время" else "."),
            "🧑‍⚖️ " + pick(L.JUDGE_SILENT),
            jury_react(L.JURY_SILENT),
        ]))
    finish(trial)


def h_choice(trial, step, verb, arg, rng, auto):
    actor = "prosecutor"
    if verb == "давление":
        text = clean_input(arg)
        roll = throw(trial, actor, rng)
        n = D.POINTS[roll.band]
        award(trial, "pros", n)
        trial.flags["r2_mode"] = "pressure"
        trial.flags["pressure_ok"] = roll.success
        if roll.success:
            F.effect(trial, f"🔴 Дебафф: адвокат {D.PRESSURE_LAWYER_PENALTY} к обычной защите в этом раунде")
        changes = [pts_phrase("pros", n)]
        if roll.success:
            changes.append(f"обычная защита адвоката в этом раунде получит {D.PRESSURE_LAWYER_PENALTY}")
        else:
            changes.append("давление не удалось: адвокат не получает ни бонуса, ни штрафа")
        if roll.band != "crit_fail":
            trial.queue.insert(0, mk(trial, "second", actor, opt=True, first=roll.band, mode="pressure"))
            changes.append("открыто второе действие прокурора")
        else:
            changes.append("критический провал лишает прокурора второго действия")
        log_block(trial, TITLES[actor], "давление", [("Бросок", roll)], changes=changes)
        speech_result(trial, actor, "давит на подсудимого", roll, rng,
                      "Защита чувствует нажим." if roll.success else "", text=text, kind="pressure")
    else:
        text = check_text(arg, "экспертиза")
        x = make_expert(trial, actor, text, rng)
        trial.flags["r2_mode"] = "expert"
        trial.flags["x_pros"] = x["id"]
        if x["q_band"] != "crit_fail":
            trial.queue.insert(0, mk(trial, "second", actor, opt=True, first=x["q_band"], mode="expert",
                                     xid=x["id"]))
            say(trial, "➕ У прокурора есть ещё один ход: уточнить экспертизу (/дожать) или не трогать (/пропустить).")
    finish(trial)


def h_second(trial, step, verb, arg, rng, auto):
    actor = step["actor"]
    if verb == "пропустить":
        log_block(trial, TITLES[actor], "второе действие не использовано",
                  changes=["ничего не изменилось, штрафа за отказ нет"])
        say(trial, f"➖ {TITLES[actor]} не стал использовать второе действие.")
        finish(trial)
        return
    text = clean_input(arg)
    mode, first = step["mode"], step["first"]
    roll = throw(trial, actor, rng)
    if mode == "pressure":
        if first in ("ok", "strong", "crit_ok"):
            n = D.SECOND_BOOST_POINTS.get(roll.band, 0)
            what = "второе действие: усилить давление"
            note = "преимущество усилено" if n else "усилить не удалось"
        else:
            n = {"ok": D.SECOND_FIX_POINTS, "strong": D.SECOND_FIX_POINTS,
                 "crit_ok": D.SECOND_FIX_POINTS + 1}.get(roll.band, 0)
            what = "второе действие: исправить неудачу"
            note = "неудача исправлена частично" if n else "исправить не удалось"
        if roll.band == "crit_fail":
            n = D.SECOND_FAIL_PENALTY
            note = "второе действие провалено, прокурор теряет балл"
        award(trial, "pros", n)
        log_block(trial, TITLES[actor], what, [("Бросок", roll)],
                  changes=[pts_phrase("pros", n), note],
                  before=["Это дополнительное действие, а не переброс: первый результат остаётся в силе."])
        speech_result(trial, actor, "дожимает", roll, rng, cap1(note) + ".", text=text, kind="pressure")
    else:
        x = find_expert(trial, step["xid"])
        changes = []
        if roll.band in ("ok", "strong"):
            x["force"] = min(2, x["force"] + 1)
            changes.append(f"доказательная сила экспертизы #{x['id']} выросла до уровня: {D.LEVEL_FORCE[x['force']]}")
        elif roll.band == "crit_ok":
            x["force"] = min(2, x["force"] + 1)
            x["quality"] = min(2, x["quality"] + 1)
            changes.append(f"качество и доказательная сила экспертизы #{x['id']} выросли: "
                           f"{D.LEVEL_QUALITY[x['quality']]} и {D.LEVEL_FORCE[x['force']]}")
        elif roll.band == "crit_fail":
            x["quality"] = max(0, x["quality"] - 1)
            changes.append(f"дополнительная проверка нашла ошибки: качество экспертизы #{x['id']} теперь "
                           f"{D.LEVEL_QUALITY[x['quality']]}")
        else:
            changes.append("дополнительная проверка ничего не изменила")
        log_block(trial, TITLES[actor], f"второе действие: уточнить экспертизу #{x['id']}", [("Бросок", roll)],
                  changes=changes, before=["Это дополнительное действие, а не переброс: первый результат остаётся в силе."])
        gain = {"ok": "Эксперт подтвердил: вывод стал весомее.", "strong": "Эксперт подтвердил: вывод стал весомее.",
                "crit_ok": "Эксперт перепроверил всё и усилил заключение.",
                "crit_fail": "Эксперт нашёл у себя ошибки, заключение стало слабее."}.get(roll.band, "Эксперт ничего нового не нашёл.")
        speech_result(trial, actor, f"уточняет экспертизу #{x['id']}", roll, rng, gain, text=text)
    finish(trial)


def h_counter(trial, step, verb, arg, rng, auto):
    actor = "lawyer"
    v2 = bool(trial.flags.get("r2_v2"))
    if verb == "экспертиза":
        text = check_text(arg, "экспертиза")
        x = make_expert(trial, actor, text, rng)
        trial.flags["x_def"] = x["id"]
        if v2 and x["q_band"] != "crit_fail":
            trial.queue.insert(0, mk(trial, "second", actor, opt=True, first=x["q_band"], mode="expert",
                                     xid=x["id"]))
            say(trial, "➕ У адвоката есть ещё один ход: уточнить экспертизу (/дожать) или не трогать (/пропустить).")
    elif verb == "защита":
        extra = ()
        if trial.flags.get("pressure_ok"):
            extra = [(D.PRESSURE_LAWYER_PENALTY, "за удачное давление прокурора в этом раунде")]
        h_speech(trial, step, verb, arg, rng, auto, extra_parts=extra, what="обычная защита",
                 phrase="продолжил обычную защиту")
        if v2:
            open_challenges(trial)
        return
    else:       # старый порядок (заседания, начатые до обновления): оспаривание прямо в ходе адвоката
        _challenge(trial, actor, find_expert(trial, trial.flags.get("x_pros")), verb, arg, rng)
    if v2:
        open_challenges(trial)
    finish(trial)


def _challenge(trial, actor, x, verb, arg, rng):
    """Оспаривание или апелляция против экспертизы x от имени actor (адвокат против прокурорской, и наоборот)."""
    text = clean_input(arg)
    appeal = verb == "апелляция"
    dc = challenge_dc(trial, x, appeal)
    roll = throw(trial, actor, rng, dc=dc)
    table = D.APPEAL_CUT if appeal else D.CHALLENGE_CUT
    cut = table.get(roll.band, 0)
    label = "апелляция и повторная проверка" if appeal else "оспаривание экспертизы"
    changes = []
    if cut:
        x["adj"] -= cut
        changes.append(f"вес экспертизы #{x['id']} снижен: теперь {expert_weight(x)} из {D.EXPERT_CAP}")
    else:
        changes.append(f"экспертиза #{x['id']} остаётся в силе")
    backfire = roll.band == "crit_fail" and expert_weight(x) < D.EXPERT_CAP
    if backfire:
        x["adj"] += D.CHALLENGE_BACKFIRE
        changes.append(f"эксперт парировал нападки: вес экспертизы #{x['id']} вырос до {expert_weight(x)} из {D.EXPERT_CAP}")
    if appeal and not roll.success:
        add_oneshot(trial, actor, D.APPEAL_FAIL_PENALTY, "за неудачную апелляцию")
        changes.append(f"следующий бросок {TITLES[actor].lower()}а получит {D.APPEAL_FAIL_PENALTY} за неудачную апелляцию")
    trial.flags.setdefault("appeals", []).append({"id": x["id"], "kind": label, "band": roll.band, "cut": cut})
    log_block(trial, TITLES[actor], label, [("Бросок", roll)], changes=changes,
              before=[f"Предмет: экспертиза #{x['id']} ({CAMP_GEN[x['camp']]}). "
                      f"Порог {dc}: чем весомее экспертиза, тем он выше"
                      + (f"; апелляция труднее на {D.APPEAL_DC}." if appeal else ".")])
    lines = [f"{ICONS[actor]} {nm(trial, actor)} {'подал апелляцию' if appeal else 'оспорил экспертизу'} #{x['id']}:",
             quote_line(text),
             F.dice(roll),
             "🧑‍⚖️ " + pick(L.JUDGE_CHALLENGE[bool(cut)])]
    if backfire:
        lines.append("🔬 Эксперт парировал: нападки только добавили заключению веса!")
    lines.append(f"⚖️ Вес экспертизы #{x['id']} теперь {expert_weight(x)} из {D.EXPERT_CAP}")
    say(trial, "\n".join(lines))


def h_challenge(trial, step, verb, arg, rng, auto):
    actor = step["actor"]
    if verb == "пропустить":
        log_block(trial, TITLES[actor], "экспертиза противника не оспаривается",
                  changes=["вес экспертизы не изменился, штрафа нет"])
        say(trial, f"➖ {TITLES[actor]} не стал оспаривать экспертизу противника.")
    else:
        _challenge(trial, actor, find_expert(trial, step["xid"]), verb, arg, rng)
    finish(trial)


def open_challenges(trial):
    """Вторая часть раунда: каждая сторона может оспорить экспертизу противника. Адвокат ходил
    вторым в первой части, поэтому оспаривает первым."""
    steps = []
    for actor, target in (("lawyer", trial.flags.get("x_pros")), ("prosecutor", trial.flags.get("x_def"))):
        if target and find_expert(trial, target):
            steps.append(mk(trial, "challenge", actor, opt=True, xid=target))
    if steps:
        trial.queue.extend(steps)
        say(trial, "⚔️ <b>Часть 2: оспаривание экспертиз.</b> Каждая сторона может оспорить экспертизу противника "
                   "(адвокат первым). Вес экспертиз засчитается в конце раунда.")


def judge_word(trial, rng):
    """Слово судьи: если веса экспертиз сторон различаются ровно на 1, судья бросает кубик и склоняется
    либо к более весомой экспертизе, либо к более слабой. Склонённая получает +1 к весу (в пределах максимума)."""
    px, dx = find_expert(trial, trial.flags.get("x_pros")), find_expert(trial, trial.flags.get("x_def"))
    if not (px and dx) or abs(expert_weight(px) - expert_weight(dx)) != 1:
        return
    heavy, light = (px, dx) if expert_weight(px) > expert_weight(dx) else (dx, px)
    roll = roll_d20(D.JUDGE_WORD_DC, (), rng)
    chosen = heavy if roll.success else light
    gained = expert_weight(chosen) < D.EXPERT_CAP
    if gained:
        chosen["adj"] += 1
    reason = ("более весомое заключение убедительнее" if roll.success else "более слабое заключение заслуживает шанса")
    log_block(trial, "Судья", "слово судьи по экспертизам", [("Бросок", roll)],
              changes=[f"экспертизы почти равны по весу, судья склоняется к экспертизе #{chosen['id']} "
                       f"({CAMP_GEN[chosen['camp']]}): {reason}"
                       + (f"; её вес теперь {expert_weight(chosen)} из {D.EXPERT_CAP}" if gained
                          else "; вес уже максимальный")],
              sec="trial")
    say(trial, "\n".join([
        f"🧑‍⚖️ Судья: «Экспертизы почти равны по весу. Взвешиваю.»",
        F.dice(roll, "Судья"),
        f"⚖️ Судья склоняется к экспертизе #{chosen['id']} ({CAMP_GEN[chosen['camp']]}): "
        f"вес теперь {expert_weight(chosen)} из {D.EXPERT_CAP}" + ("" if gained else " (выше нельзя)")]))


def h_testify(trial, step, verb, arg, rng, auto):
    actor = step["actor"]
    camp = CAMP[actor]
    text = clean_input(arg)
    roll = throw(trial, actor, rng)
    n = D.POINTS[roll.band]
    award(trial, camp, n)
    trial.testimony[actor] = roll.band
    resist = D.WITNESS_RESIST[roll.band]
    F.effect(trial, "🟢 Бафф свидетелю: порог его допроса +1" if resist > 0
             else "🔴 Дебафф свидетелю: порог его допроса −1")
    log_block(trial, TITLES[actor], "показания", [("Бросок", roll)],
              changes=[pts_phrase(camp, n),
                       ("свидетеля теперь сложнее допросить (порог +1)" if resist > 0
                        else "свидетеля теперь проще допросить (порог -1)")],
              before=[f"Свидетель: {person_of(trial, actor)['name']}."])
    speech_result(trial, actor, "даёт показания", roll, rng, text=text, kind="testify")
    finish(trial)


def target_resist(trial, target):
    if target == "defendant":
        if trial.flags.get("silent"):
            return D.SILENCE_RESIST, f"подсудимый отказывался от показаний: его проще разговорить (порог {D.SILENCE_RESIST:+d})"
        return 0, ""
    band = trial.testimony.get(target)
    if band is None:
        return 0, ""
    r = D.WITNESS_RESIST[band]
    return r, ("свидетель дал уверенные показания: допросить его труднее (порог +1)" if r > 0
               else "показания свидетеля были неудачными: поймать его проще (порог -1)")


def h_exam(trial, step, verb, arg, rng, auto):
    actor, target = step["actor"], step["target"]
    camp = CAMP[actor]
    if verb == "пропустить":
        log_block(trial, TITLES[actor], step["label"] + " не проводился",
                  changes=["ничего не изменилось, штрафа за отказ нет"])
        say(trial, f"➖ {TITLES[actor]} отказался от этапа: {step['label']}.")
        finish(trial)
        return
    text = clean_input(arg)
    own = step.get("own", False)
    if own:
        roll = throw(trial, actor, rng)
        n = D.REEXAM_POINTS[roll.band]
        award(trial, camp, n)
        log_block(trial, TITLES[actor], step["label"], [("Бросок", roll)],
                  changes=[pts_phrase(camp, n)])
        speech_result(trial, actor, f"ведёт {step['label']}", roll, rng, text=text, kind="exam")
        finish(trial)
        return
    resist, note = target_resist(trial, target)
    roll = throw(trial, actor, rng, dc=trial.dc + resist)
    n = D.POINTS[roll.band]
    changes, chat_extra = [], ""
    if roll.success:
        pending = [c for c in trial.contras if c["camp"] == camp and not c["revealed"] and c["stage"] == "trial"]
        if pending:
            c = pending[0]
            c["revealed"] = True
            n += D.CONTRADICTION_REVEAL
            changes.append(f"выявлено заявленное ранее противоречие #{c['id']}")
            chat_extra = f"Выявлено противоречие #{c['id']}!"
    award(trial, camp, n)
    changes.insert(0, pts_phrase(camp, n))
    if actor == "prosecutor":
        trial.last_exam = {"points": max(0, n), "target": target}
    log_block(trial, TITLES[actor], step["label"], [("Бросок", roll)], extra=[note], changes=changes)
    speech_result(trial, actor, f"ведёт {step['label']}", roll, rng, chat_extra, text=text, kind="exam")
    finish(trial)


def _ask(trial, actor, target, text, rng):
    """Вопрос в допросе. Чужому человеку (спрашивающий и допрашиваемый из разных лагерей) задают с броском
    против порога допрашиваемого; «своему» человеку вопрос проще и приносит меньше.
    Запоминает вопрос в trial.flags["xc"]["cur"]: на него отвечают и против него возражают."""
    camp = CAMP[actor]
    hostile = CAMP[target] != camp
    changes, extra, note = [], "", ""
    if hostile:
        resist, note = target_resist(trial, target)
        roll = throw(trial, actor, rng, dc=trial.dc + resist)
        n = D.POINTS[roll.band]
        if roll.success:
            pending = [c for c in trial.contras if c["camp"] == camp and not c["revealed"] and c["stage"] == "trial"]
            if pending:
                c = pending[0]
                c["revealed"] = True
                n += D.CONTRADICTION_REVEAL
                changes.append(f"выявлено заявленное ранее противоречие #{c['id']}")
                extra = f"Выявлено противоречие #{c['id']}!"
    else:
        roll = throw(trial, actor, rng)
        n = D.REEXAM_POINTS[roll.band]
    award(trial, camp, n)
    changes.insert(0, pts_phrase(camp, n))
    xc = trial.flags.setdefault("xc", {})
    xc["cur"] = {"asker": actor, "camp": camp, "target": target, "hostile": hostile, "points": max(0, n)}
    return roll, changes, note, extra


def _answer(trial, step, verb, arg, rng, auto):
    """Ответ допрашиваемого на текущий вопрос. Возвращает True, если ответ был."""
    actor = step["actor"]
    circle = step.get("circle", 1)
    xc = trial.flags.get("xc") or {}
    cur = xc.get("cur")
    what = f"круг {circle}, ответ"
    if verb != "ответ" or cur is None:
        why = ("допрашиваемый покинул зал" if auto and auto != "время" else "ответа не последовало в срок")
        log_block(trial, TITLES[actor], what + " не дан", before=[f"Причина: {why}."],
                  changes=["ничего не изменилось, штрафа за молчание нет"])
        say(trial, f"➖ {nm(trial, actor)} не ответил на вопрос.")
        return False
    text = clean_input(arg)
    roll = throw(trial, actor, rng)
    band = roll.band
    changes, extra = [], ""
    if cur["hostile"]:
        removed = min(D.ANSWER_CUT.get(band, 0), cur["points"])
        if removed:
            award(trial, cur["camp"], -removed)
            cur["points"] -= removed
            changes.append(f"ответ смягчил вопрос: {pts_phrase(cur['camp'], -removed)}")
            extra = "Ответ смягчил вопрос."
        if band == "crit_fail":
            award(trial, cur["camp"], D.ANSWER_SLIP_POINTS)
            changes.append(f"допрашиваемый запутался: {pts_phrase(cur['camp'], D.ANSWER_SLIP_POINTS)}")
            extra = "Допрашиваемый запутался!"
        if not changes:
            changes.append("баллы не изменились")
    else:
        n = D.FRIENDLY_ANSWER_POINTS[band]
        award(trial, CAMP[actor], n)
        changes.append(pts_phrase(CAMP[actor], n))
    log_block(trial, TITLES[actor], what, [("Бросок", roll)], changes=changes)
    speech_result(trial, actor, "отвечает на вопрос", roll, rng, extra, text=text, kind="answer")
    return True


def h_xq(trial, step, verb, arg, rng, auto):
    """Ход 1 из 4: ведущий задаёт вопрос."""
    actor = step["actor"]
    circle = step.get("circle", 1)
    target = cross_target(trial, actor)
    text = clean_input(arg)
    trial.flags["xc"] = {"lead": actor, "circle": circle, "target": target, "cur": None, "obj": None}
    roll, changes, note, extra = _ask(trial, actor, target, text, rng)
    log_block(trial, TITLES[actor], f"круг {circle}, вопрос {TARGET_WORDS[target]}", [("Бросок", roll)],
              extra=[note], changes=changes)
    speech_result(trial, actor, f"задаёт вопрос {TARGET_WORDS[target]}", roll, rng, extra, text=text, kind="exam")
    push_step(trial, "xa", target, opt=True, secs=D.ANSWER_SECONDS, circle=circle)
    finish(trial)


def h_xa(trial, step, verb, arg, rng, auto):
    """Ход 2 из 4: допрашиваемый отвечает. Молчание не штрафуется, круг идёт дальше."""
    xc = trial.flags.get("xc") or {}
    _answer(trial, step, verb, arg, rng, auto)
    push_step(trial, "xr", other_counsel(xc.get("lead", "prosecutor")), opt=True, circle=step.get("circle", 1))
    finish(trial)


def h_xr(trial, step, verb, arg, rng, auto):
    """Ход 3 из 4: вторая сторона возражает или задаёт встречный вопрос."""
    actor = step["actor"]
    circle = step.get("circle", 1)
    xc = trial.flags.setdefault("xc", {})
    if verb == "пропустить" or not xc.get("cur"):
        log_block(trial, TITLES[actor], f"круг {circle}: возражения и встречные вопросы не использованы",
                  changes=["ничего не изменилось, штрафа за отказ нет"])
        say(trial, f"➖ {nm(trial, actor)} не стал возражать и не задавал встречных вопросов.")
        finish(trial)
        return
    text = clean_input(arg)
    lead = xc.get("lead", other_counsel(actor))
    if verb == "возражение":
        roll = throw(trial, actor, rng)
        xc["obj"] = {"actor": actor, "band": roll.band}
        log_block(trial, TITLES[actor], f"круг {circle}, возражение", [("Бросок", roll)],
                  changes=["решение судьи будет после ответа второй стороны"])
        trial.flags["fb_note"] = "⏳ Решение по возражению: после ответа второй стороны"
        say(trial, "\n".join([L.SHOUT_OBJECTION,
                              f"{ICONS[actor]} {nm(trial, actor)} возражает:", quote_line(text),
                              F.dice(roll), "🧑‍⚖️ " + pick(L.JUDGE_REPLY_NEEDED)]))
        push_step(trial, "xb", lead, opt=True, secs=D.ANSWER_SECONDS, circle=circle, mode="defend")
    else:
        target = xc.get("target", "defendant")
        roll, changes, note, extra = _ask(trial, actor, target, text, rng)
        log_block(trial, TITLES[actor], f"круг {circle}, встречный вопрос {TARGET_WORDS[target]}",
                  [("Бросок", roll)], extra=[note], changes=changes)
        say(trial, "\n".join([L.SHOUT_HOLD_IT,
                              f"{ICONS[actor]} {nm(trial, actor)} задаёт встречный вопрос {TARGET_WORDS[target]}:",
                              quote_line(text), F.dice(roll),
                              judge_line("exam", roll.band) + (" " + extra if extra else "")]))
        push_step(trial, "xb", target, opt=True, secs=D.ANSWER_SECONDS, circle=circle, mode="answer")
    finish(trial)


def h_xb(trial, step, verb, arg, rng, auto):
    """Ход 4 из 4: ответ на встречный вопрос или ответ ведущего на возражение (тут же решение судьи)."""
    if step.get("mode") != "defend":
        _answer(trial, step, verb, arg, rng, auto)
        finish(trial)
        return
    actor = step["actor"]
    circle = step.get("circle", 1)
    xc = trial.flags.get("xc") or {}
    obj, cur = xc.get("obj"), xc.get("cur")
    if not obj:
        finish(trial)
        return
    text, roll = "", None
    if verb == "ответ":
        text = clean_input(arg)
        roll = throw(trial, actor, rng)
    objector = obj["actor"]
    obj_ok = obj["band"] in ("ok", "strong", "crit_ok")
    resp_rank = D.BAND_RANK[roll.band] if roll else -1
    sustained = obj_ok and D.BAND_RANK[obj["band"]] > resp_rank
    changes = []
    if sustained:
        removed = min(D.OBJECTION_CUT[obj["band"]], cur["points"]) if cur else 0
        if removed:
            award(trial, cur["camp"], -removed)
            cur["points"] -= removed
            changes.append(f"возражение принято, {pts_phrase(cur['camp'], -removed)}")
        else:
            changes.append("возражение принято, но у вопроса уже не осталось баллов")
    else:
        changes.append("возражение отклонено, ничего не изменилось")
        if not obj_ok:
            add_oneshot(trial, objector, D.OBJECTION_FAIL_NEXT, "за необоснованное возражение")
            changes.append(f"следующий бросок {TITLES[objector].lower()}а получит {D.OBJECTION_FAIL_NEXT} за необоснованное возражение")
    log_block(trial, TITLES[actor], f"круг {circle}, ответ на возражение", [("Бросок", roll)] if roll else [],
              before=[f"Возражение заявил: {TITLES[objector].lower()}; исход его броска: {D.BAND_WORDS[obj['band']]}."]
              + ([] if roll else ["Ответа на возражение не последовало."]), changes=changes)
    lines = []
    if roll:
        lines += [f"{ICONS[actor]} {nm(trial, actor)} отвечает на возражение:", quote_line(text), F.dice(roll)]
    else:
        lines.append(f"➖ {nm(trial, actor)} не ответил на возражение.")
    lines += ["🧑‍⚖️ " + pick(L.JUDGE_OBJECTION[sustained]), jury_react(L.JURY_OBJECTION[sustained])]
    say(trial, "\n".join(lines))
    xc["obj"] = None
    finish(trial)


def h_midlaw(trial, step, verb, arg, rng, auto):
    actor = "lawyer"
    if verb == "пропустить":
        log_block(trial, TITLES[actor], "возражения и дополнительный допрос не использованы",
                  changes=["ничего не изменилось, штрафа за отказ нет"])
        say(trial, "➖ Адвокат не стал возражать и не задавал дополнительных вопросов.")
        finish(trial)
        return
    text = clean_input(arg)
    if verb == "возражение":
        last = trial.last_exam
        if not last or last.get("points", 0) <= 0:
            trial.flags.pop("quote", None)
            raise Reject("❌ Возражать не против чего: у прокурора пока нет удачных вопросов.")
        roll = throw(trial, actor, rng)
        cut = D.OBJECTION_CUT.get(roll.band, 0)
        removed = min(cut, last["points"])
        award(trial, "pros", -removed)
        last["points"] -= removed
        log_block(trial, TITLES[actor], "возражение", [("Бросок", roll)],
                  changes=[f"возражение принято, обвинение теряет {removed} {_plural(removed, 'балл', 'балла', 'баллов')}"
                           if removed else "судья отклонил возражение, ничего не изменилось"])
        say(trial, "\n".join([
            f"🔵 {nm(trial, actor)} заявляет возражение:",
            quote_line(text),
            F.dice(roll),
            "🧑‍⚖️ " + pick(L.JUDGE_OBJECTION[bool(removed)]),
            jury_react(L.JURY_OBJECTION[bool(removed)]),
        ]))
    else:
        roll = throw(trial, actor, rng)
        n = D.REEXAM_POINTS[roll.band]
        award(trial, "def", n)
        log_block(trial, TITLES[actor], "дополнительный допрос", [("Бросок", roll)], changes=[pts_phrase("def", n)])
        speech_result(trial, actor, "задаёт дополнительные вопросы", roll, rng, text=text, kind="exam")
    finish(trial)


def h_last(trial, step, verb, arg, rng, auto):
    actor = "defendant"
    name = mention(trial.defendant)
    text = clean_input(arg)
    if verb == "настаиваю":
        extra = [(D.SILENCE_LAST_WORD, "подсудимый отказывался от показаний")] if trial.flags.get("silent") else []
        roll = throw(trial, actor, rng, extra)
        n = D.POINTS[roll.band]
        award(trial, "def", n)
        log_block(trial, "Подсудимый", "последнее слово: настаивает на невиновности", [("Бросок", roll)],
                  changes=[pts_phrase("def", n)])
        speech_result(trial, actor, "в последнем слове настаивает на невиновности", roll, rng, text=text, kind="last")
    elif verb == "признаю":
        n = D.ADMIT_POINTS if trial.flags.get("admitted", 0) == 0 else D.ADMIT_REPEAT_POINTS
        trial.flags["admitted"] = trial.flags.get("admitted", 0) + 1
        trial.flags["mitigating"] = True
        award(trial, "pros", n)
        log_block(trial, "Подсудимый", "последнее слово: признаёт вину",
                  changes=[pts_phrase("pros", n), "суд учтёт признание как смягчающее обстоятельство"],
                  before=["Бросок не нужен: это выбор подсудимого."])
        say(trial, "\n".join([f"🟡 Подсудимый {name} в последнем слове признаёт вину:", quote_line(text),
                              "🧑‍⚖️ " + pick(L.JUDGE_ADMIT), jury_react(L.JURY_ADMIT)]))
    elif verb == "снисхождение":
        trial.flags["mitigating"] = True
        award(trial, "pros", 1)
        log_block(trial, "Подсудимый", "последнее слово: просит снисхождения",
                  changes=[pts_phrase("pros", 1) + ": просьба допускает вину",
                           "суд учтёт просьбу как смягчающее обстоятельство"],
                  before=["Бросок не нужен: это выбор подсудимого."])
        say(trial, "\n".join([f"🟡 Подсудимый {name} просит снисхождения:", quote_line(text),
                              "🧑‍⚖️ " + pick(L.JUDGE_MERCY), jury_react(L.JURY_ADMIT)]))
    else:
        why = "не ответил в срок" if auto == "время" else ("покинул зал" if auto else "сам отказался")
        log_block(trial, "Подсудимый", "последнее слово: отказ", changes=["ничего не изменилось"],
                  before=[f"Подсудимый {why}: последнее слово не использовано."])
        say(trial, f"🟡 Подсудимый {name} отказался от последнего слова.\n🧑‍⚖️ Судья: «Как знаете».")
    finish(trial)


HANDLERS = {
    "charge": h_speech, "defense": h_speech, "closing": h_speech, "statement": h_statement,
    "choice": h_choice, "second": h_second, "counter": h_counter, "challenge": h_challenge, "testify": h_testify,
    "exam": h_exam, "midlaw": h_midlaw, "last": h_last,
    "xq": h_xq, "xa": h_xa, "xr": h_xr, "xb": h_xb,
}


def do_step(trial, step, verb, arg, now, rng, auto=""):
    """Выполняет действие шага. Ошибка (Reject) до первого изменения оставляет шаг на месте."""
    trial.flags["quote"] = clean_input(arg) if (verb in D.SPEECH_COMMANDS and not auto) else ""
    try:
        before, index = F.totals(trial), len(trial.pending)
        HANDLERS[step["kind"]](trial, step, verb, arg, rng, auto)
        if verb != "пропустить":
            F.report(trial, before, index)
    finally:
        trial.flags.pop("quote", None)
    trial.cur = None


# ───────────── Оценка судьи ─────────────

def count_materials(trial):
    """Улики и экспертизы, ещё не учтённые судьёй, дают баллы лагерям. Возвращает строки для протокола."""
    notes = []
    for camp in ("pros", "def"):
        items = [e for e in trial.evidence if e["camp"] == camp and not e["counted"]]
        if items:
            raw = sum(e["weight"] for e in items)
            got = min(raw, D.EVIDENCE_CAP)
            for e in items:
                e["counted"] = True
            award(trial, camp, got)
            ids = ", ".join(f"#{e['id']} ({D.WEIGHT_WORDS[e['weight']]})" for e in items)
            line = f"улики {CAMP_GEN[camp]}: {ids}: {got} {_plural(got, 'балл', 'балла', 'баллов')}"
            if raw > got:
                line += f"; бонус упёрся в предел {D.EVIDENCE_CAP}, лишнее не засчиталось"
            notes.append(line)
        exps = [x for x in trial.experts if x["camp"] == camp and not x["counted"]]
        if exps:
            raw = sum(expert_weight(x) for x in exps)
            got = min(raw, D.EXPERT_CAP)
            for x in exps:
                x["counted"] = True
            award(trial, camp, got)
            ids = ", ".join(f"#{x['id']} (вес {expert_weight(x)})" for x in exps)
            line = f"экспертизы {CAMP_GEN[camp]}: {ids}: {got} {_plural(got, 'балл', 'балла', 'баллов')}"
            if raw > got:
                line += f"; бонус упёрся в предел {D.EXPERT_CAP}, лишнее не засчиталось"
            notes.append(line)
    return notes


def end_round(trial, now, rng):
    rnd = trial.rnd
    if rnd == 2:
        judge_word(trial, rng)
    notes = count_materials(trial)
    pts = round_pts(trial, rnd)
    pros, deff = pts["pros"], pts["def"]
    diff = pros - deff
    lead = "pros" if diff > 0 else "def" if diff < 0 else None
    size = "big" if abs(diff) >= D.ADV_BIG else "small" if abs(diff) >= D.ADV_SMALL else None

    lines = [f"Баллы раунда: обвинение {pros}, защита {deff}."]
    lines += [f"Учтено: {n}." for n in notes]
    contras = [c for c in trial.contras if c["stage"] == "trial" and not c["revealed"]]
    if rnd in (2, 3) and contras:
        lines.append("Заявленные, но не раскрытые противоречия: "
                     + ", ".join(f"#{c['id']} ({CAMP_WORDS[c['camp']]})" for c in contras)
                     + ": баллов не дают, пока не выявлены в допросе.")

    changes, chat = [], []
    if rnd < 4:
        trial.round_bonus = {}
        if lead and size:
            win = D.ADV_BONUS[size]
            lose = D.ADV_TRAILING[size]
            names = {"pros": ["prosecutor"], "def": ["lawyer", "defendant"]}
            for actor in names[lead]:
                trial.round_bonus.setdefault(actor, []).append([win, f"за преимущество из {rnd}-го раунда"])
            if lose:
                for actor in names["def" if lead == "pros" else "pros"]:
                    trial.round_bonus.setdefault(actor, []).append([lose, f"за отставание в {rnd}-м раунде"])
            changes.append(
                f"преимущество у {CAMP_GEN[lead]}: {signed_n(win)} ко всем броскам {CAMP_GEN[lead]} "
                f"в раунде {rnd + 1}"
                + (f", {signed_n(lose)} противоположной стороне" if lose else ""))
            chat.append(f"Преимущество у {CAMP_GEN[lead]} ({'значительное' if size == 'big' else 'небольшое'}): "
                        f"на следующий раунд {CAMP_WORDS[lead]} получает бонус"
                        + (", соперник получает штраф." if lose else "."))
        else:
            changes.append(f"раунд прошёл почти вничью: поправок на раунд {rnd + 1} нет")
            chat.append("Раунд прошёл почти вничью: поправок на следующий раунд нет.")
    else:
        total_p, total_d = total_pts(trial)
        balance = total_p - total_d
        label = next(text for edge, text in D.PRELIM_STEPS if balance >= edge)
        trial.prelim = {"balance": balance, "label": label}
        changes.append(f"предварительная оценка процесса: {label} (всего баллов: обвинение {total_p}, защита {total_d})")
        chat.append(f"Предварительная оценка судьи: {label}.")

    log_block(trial, "Судья", "оценка раунда", before=lines, changes=changes)
    key = "tie" if not (lead and size) else f"{lead}_{size}"
    verdict_line = "🧑‍⚖️ " + pick(L.ROUND_END[key])
    if rnd == 4:
        verdict_line += f"\n🧑‍⚖️ Судья: «Перед уходом присяжных скажу так: {trial.prelim['label']}»."
    say(trial, f"🏁 <b>Раунд {rnd} окончен.</b>\n" + verdict_line
        + "\n" + F.round_summary(trial, rnd, notes))

    if rnd < 4:
        start_round(trial, rnd + 1, now)
    else:
        start_jury_call(trial, now, rng)


def signed_n(n):
    return f"+{n}" if n >= 0 else f"{n}"


# ───────────── Свидетели ─────────────

WSIDE = {"prosecutor": "w_pros", "lawyer": "w_def"}


def settled(trial, side):
    return bool(trial.witnesses[WSIDE[side]]) or side in trial.no_witness


def open_witness_call(trial, step, now):
    trial.deadline = now + step["secs"]
    if not trial.flags.get("wc_said"):
        trial.flags["wc_said"] = True
        say(trial, "\n".join([
            "🧑‍⚖️ Каждая сторона может вызвать одного свидетеля из участников чата. Это необязательно. "
            "Решают прокурор и адвокат, остальные могут получить приглашение.",
            "• <code>/свидетель @имя</code> (или ответом на сообщение) — пригласить",
            "• <code>/принять</code> или <code>/отказаться</code> — ответ приглашённого",
            "• <code>/без свидетеля</code> — обойтись без него",
            f"Без свидетеля никто не штрафуется. Время: {span(step['secs'])}.",
        ]))
    if all(settled(trial, s) for s in ("prosecutor", "lawyer")):
        close_witness_call(trial, now, quiet=True)


def close_witness_call(trial, now, quiet=False):
    for inv in trial.invites:
        if inv["status"] == "pending":
            inv["status"] = "expired"
    names = []
    for actor, side in (("w_pros", "обвинения"), ("w_def", "защиты")):
        p = trial.witnesses.get(actor)
        names.append(f"свидетель {side} — {p['name']}" if p else f"свидетеля {side} нет")
    log_block(trial, "Суд", "вызов свидетелей",
              before=[f"Итог: {'; '.join(names)}."]
              + [f"Приглашение для {inv['user']['name']} ({CAMP_WORDS['pros' if inv['side'] == 'prosecutor' else 'def']}): "
                 f"{ {'declined': 'отказ', 'expired': 'нет ответа в срок', 'accepted': 'принято'}[inv['status']] }."
                 for inv in trial.invites],
              changes=["отсутствие свидетеля не даёт другой стороне ни бонусов, ни штрафов"])
    mentions = []
    for actor, side in (("w_pros", "обвинения"), ("w_def", "защиты")):
        p = trial.witnesses.get(actor)
        mentions.append(f"{ICONS[actor]} Свидетель {side}: {mention(p)}" if p else f"{ICONS[actor]} Свидетеля {side} нет")
    say(trial, "\n".join(["🧑‍⚖️ Вызов свидетелей окончен."] + mentions
                         + ["Допрос начинается; отсутствие свидетеля ничего не меняет в расчётах."]))
    trial.flags["wc_said"] = False
    trial.cur = None
    build_cross(trial)


def cmd_invite(trial, user_id, target, now):
    actor = actor_of(trial, user_id)
    if actor not in ("prosecutor", "lawyer"):
        raise Reject("⛔ Свидетелей вызывают только прокурор и адвокат.")
    if not (trial.cur and trial.cur["kind"] == "wcall"):
        raise Reject("❌ Свидетелей можно вызывать только в начале третьего раунда.")
    wactor = WSIDE[actor]
    if trial.witnesses[wactor]:
        raise Reject("❌ У вашей стороны уже есть свидетель.")
    if any(i["status"] == "pending" and i["side"] == actor for i in trial.invites):
        raise Reject("⏳ Ваше приглашение ещё ждёт ответа. Подождите или дождитесь отказа.")
    if trial.invite_count[actor] >= D.MAX_INVITES:
        raise Reject(f"❌ Больше {D.MAX_INVITES} приглашений от одной стороны не бывает.")
    if target is None:
        raise Reject("❌ Укажите участника: <code>/свидетель @имя</code> или ответьте командой на его сообщение.")
    if target.get("bot"):
        raise Reject("❌ Ботов в свидетели не вызывают.")
    if target["id"] in role_ids(trial):
        raise Reject("❌ Этот участник уже занят в процессе: роли нельзя совмещать, "
                     "и один человек не бывает свидетелем обеих сторон.")
    if actor_of(trial, target["id"]) or leader_camp(trial, target["id"]):
        raise Reject("❌ Этот участник уже занят в процессе.")
    if actor in trial.no_witness:
        trial.no_witness.remove(actor)
    trial.invite_count[actor] += 1
    person_t = {"id": target["id"], "name": target["name"]}
    trial.invites.append({"side": actor, "user": person_t, "status": "pending",
                          "until": now + D.INVITE_SECONDS})
    say(trial, f"📨 {nm(trial, actor)} зовёт свидетеля {'обвинения' if actor == 'prosecutor' else 'защиты'}: "
               f"{mention(person_t)}.\n"
               f"{mention(person_t)}, ответьте: <code>/принять</code> или <code>/отказаться</code> "
               f"({span(D.INVITE_SECONDS)}). Свидетель поддерживает позицию позвавшей стороны.")


def cmd_invite_answer(trial, user_id, verb, now):
    inv = next((i for i in trial.invites if i["status"] == "pending" and i["user"]["id"] == user_id), None)
    if inv is None:
        return False
    side = inv["side"]
    if verb == "принять":
        inv["status"] = "accepted"
        trial.witnesses[WSIDE[side]] = inv["user"]
        say(trial, f"✅ Приглашение принято: свидетелем {'обвинения' if side == 'prosecutor' else 'защиты'} "
                   f"будет {mention(inv['user'])}.")
    else:
        inv["status"] = "declined"
        say(trial, f"🙅 Приглашение отклонено: {mention(inv['user'])} свидетелем не будет. "
                   f"{nm(trial, side)} может позвать другого.")
    return True


def cmd_no_witness(trial, user_id):
    actor = actor_of(trial, user_id)
    if actor not in ("prosecutor", "lawyer"):
        raise Reject("⛔ Это решение принимают прокурор и адвокат.")
    if not (trial.cur and trial.cur["kind"] == "wcall"):
        raise Reject("❌ Сейчас нет вызова свидетелей.")
    if trial.witnesses[WSIDE[actor]]:
        raise Reject("❌ Ваш свидетель уже принял приглашение.")
    if actor not in trial.no_witness:
        trial.no_witness.append(actor)
    for inv in trial.invites:
        if inv["side"] == actor and inv["status"] == "pending":
            inv["status"] = "expired"
    say(trial, f"➖ {nm(trial, actor)} обойдётся без свидетеля. Это никого не штрафует.")


def expire_invites(trial, now):
    for inv in trial.invites:
        if inv["status"] == "pending" and now >= inv["until"]:
            inv["status"] = "expired"
            say(trial, f"⌛ Приглашение для {mention(inv['user'])} осталось без ответа. "
                       f"{nm(trial, inv['side'])} может позвать другого.")


# ───────────── Улики и противоречия ─────────────

def cmd_evidence(trial, user_id, arg, rng):
    actor = actor_of(trial, user_id)
    if actor not in ("prosecutor", "lawyer"):
        raise Reject("⛔ Улики представляют только прокурор и адвокат.")
    if trial.phase != "trial" or trial.rnd not in (1, 2, 3):
        raise Reject("❌ Улики принимаются только в раундах 1-3.")
    text = check_text(arg, "улика")
    camp = CAMP[actor]
    if len([e for e in trial.evidence if e["camp"] == camp]) >= D.MAX_EVIDENCE:
        raise Reject(f"❌ Каждая сторона может представить не больше {D.MAX_EVIDENCE} улик.")
    eid = f"E{len(trial.evidence) + 1}"
    roll = roll_d20(trial.dc, mods_for(trial, actor, oneshot=False), rng)
    weight = D.EVIDENCE_POINTS[roll.band]
    author = person_of(trial, actor)
    trial.evidence.append({"id": eid, "camp": camp, "author": author, "text": text, "weight": weight,
                           "band": roll.band, "round": trial.rnd, "counted": False})
    log_block(trial, TITLES[actor], f"улика #{eid}", [("Бросок на доказательную значимость", roll)],
              changes=[f"улика признана {D.WEIGHT_INSTR[weight]}: {weight} из {D.EVIDENCE_CAP} возможных баллов "
                       f"{CAMP_GEN[camp]}, судья засчитает их в конце раунда"],
              before=[f"Улика #{eid} (сторона: {CAMP_WORDS[camp]}, представил: {wrote_by(author)}). Текст дословно:", text])
    lines = [f"📎 Улика #{eid} от {CAMP_GEN[camp]} ({mention(author)}):", quote_line(text),
             F.dice(roll),
             "🧑‍⚖️ " + pick(L.JUDGE_WEIGHT[weight]),
             f"📊 За улику: +{weight} ({CAMP_WORDS[camp]}), засчитаю в конце раунда"]
    lines += F.pop_effects(trial)
    say(trial, "\n".join(lines))


def cmd_contradiction_trial(trial, user_id, arg):
    actor = actor_of(trial, user_id)
    if actor not in ("prosecutor", "lawyer"):
        raise Reject("⛔ Противоречия в процессе заявляют только прокурор и адвокат.")
    if trial.rnd not in (2, 3):
        raise Reject("❌ Противоречия заявляют во 2-м и 3-м раундах: их раскрывают в допросе.")
    text = check_text(arg, "противоречие")
    camp = CAMP[actor]
    if len([c for c in trial.contras if c["camp"] == camp and c["stage"] == "trial"]) >= D.MAX_CONTRADICTIONS:
        raise Reject(f"❌ Каждая сторона может заявить не больше {D.MAX_CONTRADICTIONS} противоречий.")
    cid = f"C{len(trial.contras) + 1}"
    author = person_of(trial, actor)
    trial.contras.append({"id": cid, "camp": camp, "author": author, "text": text, "revealed": False,
                          "stage": "trial", "round": trial.rnd})
    log_block(trial, TITLES[actor], f"противоречие #{cid}",
              before=[f"Противоречие #{cid} (сторона: {CAMP_WORDS[camp]}, заявил: {wrote_by(author)}). Текст дословно:", text],
              changes=["бросок не нужен: смысл текста суд не оценивает",
                       "баллов даёт только после того, как будет выявлено удачным вопросом в допросе"])
    say(trial, f"⚠️ Противоречие #{cid} от {CAMP_GEN[camp]} ({mention(author)}):\n{quote_line(text)}\n"
               f"🧑‍⚖️ {pick(L.JUDGE_CONTRA)}")


# ───────────── Присяжные ─────────────

def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def sign_of(camp):
    return 1 if camp == "obv" else -1


def juror_label(j):
    return f"Присяжный №{j['num']} ({', '.join(P.trait_words(j))})"


def make_jury(trial, rng):
    """Боты (D.BOT_JURORS) с закрытыми чертами. Начальная склонность идёт от итога процесса,
    личной предвзятости и случайного разброса. Игрокам она не показывается."""
    pros, deff = total_pts(trial)
    balance = clamp(pros - deff, -D.BALANCE_CAP, D.BALANCE_CAP)
    jurors = []
    for i in range(1, D.BOT_JURORS + 1):
        traits = {t: rng.randint(1, 5) for t in D.TRAITS}
        bias_dir = rng.choice((-1, 0, 0, 1))
        bias = bias_dir * D.BIAS_UNIT * traits["biased"] / 3
        base = balance * D.BALANCE_SCALE * (1 + 0.12 * (traits["impressionable"] - 3))
        if base > 0:
            base *= 1 - 0.1 * (traits["skeptic"] - 3)
        s = clamp(base + bias + rng.gauss(0, D.NOISE), -D.LEAN_LIMIT, D.LEAN_LIMIT)
        conf = clamp(1.0 + 0.5 * abs(s) + 0.35 * (traits["principled"] - 3), 0.0, D.CONF_MAX)
        jurors.append({"num": i, "traits": traits, "bias_dir": bias_dir, "s": s, "s0": s, "conf": conf,
                       "conf0": conf, "rel": {"obv": rng.choice((-1, 0, 0, 1)), "def": rng.choice((-1, 0, 0, 1))},
                       "heat": 0})
    return jurors


def vote_of(j):
    guilty_at = D.GUILTY_AT + D.SKEPTIC_STEP * (j["traits"]["skeptic"] - 3)
    if j["s"] >= guilty_at:
        return "guilty"
    if j["s"] <= D.INNOCENT_AT:
        return "innocent"
    return "insufficient"


def mood_of(j, s=None):
    """(группа, шатко): obv, mid или def; шатко, если до порога «виновен» рукой подать."""
    s = j["s"] if s is None else s
    guilty_at = D.GUILTY_AT + D.SKEPTIC_STEP * (j["traits"]["skeptic"] - 3)
    group = "obv" if s >= guilty_at else "def" if s <= D.INNOCENT_AT else "mid"
    return group, abs(s - guilty_at) < 0.8


def jury_board(trial, compact=False):
    """Настрой ботов-присяжных словами и значками, без чисел. «?» — может передумать."""
    groups = {"obv": [], "mid": [], "def": []}
    for j in trial.jurors:
        g, shaky = mood_of(j)
        groups[g].append(f"№{j['num']}" + ("?" if shaky else ""))
    names = {"obv": ("🔴", "К обвинению"), "mid": ("⚪", "Не определились"), "def": ("🔵", "К оправданию")}
    if compact:
        return " · ".join(f"{names[g][0]} {' '.join(v)}" for g, v in groups.items() if v)
    return "\n".join(f"{names[g][0]} {names[g][1]}: {', '.join(v)}" for g, v in groups.items() if v)


def jury_update(trial, before):
    """Что изменилось в коллегии после хода. Если ничего, то одна короткая строка."""
    words = {"obv": "к обвинению", "mid": "засомневался", "def": "к оправданию"}
    changes = []
    for j in trial.jurors:
        (was, was_shaky), (now, now_shaky) = mood_of(j, before[j["num"]]), mood_of(j)
        if was != now:
            changes.append(f"№{j['num']} {'перешёл ' if now != 'mid' else ''}{words[now]}")
        elif now_shaky and not was_shaky:
            changes.append(f"№{j['num']} поколебался")
        elif was_shaky and not now_shaky:
            changes.append(f"№{j['num']} укрепился в позиции")
    if not changes:
        return "👥 Расклад прежний"
    more = f" и ещё {len(changes) - 3}" if len(changes) > 3 else ""
    return "👥 " + "; ".join(changes[:3]) + more + "\n🧭 " + jury_board(trial, compact=True)


def susceptibility(j):
    t = j["traits"]
    return clamp(1 + 0.22 * (t["impressionable"] - 3) + 0.12 * (t["credulous"] - 3)
                 - 0.22 * (t["principled"] - 3) - 0.1 * (t["skeptic"] - 3), 0.4, 1.8)


def resist_factor(j):
    return 1 / (1 + 0.3 * j["conf"]) * max(0.5, 1 - 0.08 * j["heat"])


def shift(j, delta):
    """Двигает присяжного и обновляет его уверенность: движение к центру её подтачивает."""
    before = j["s"]
    j["s"] = clamp(before + delta, -D.LEAN_LIMIT, D.LEAN_LIMIT)
    moved = j["s"] - before
    if moved * before < 0:
        j["conf"] = max(0.0, j["conf"] - 0.6 * min(1.0, abs(moved)))
    elif moved * before > 0:
        j["conf"] = min(D.CONF_MAX, j["conf"] + 0.2 * min(1.0, abs(moved)))
    return moved


def snapshot(trial):
    return {j["num"]: j["s"] for j in trial.jurors}


def moved_lines(trial, before, skip=()):
    """Строки протокола: кто из присяжных заметно сдвинулся. Остальные одной фразой."""
    lines, quiet = [], 0
    for j in trial.jurors:
        if j["num"] in skip:
            continue
        delta = j["s"] - before[j["num"]]
        if abs(delta) >= 0.8:
            lines.append(f"{juror_label(j)}: {P.move_words(delta)} {P.direction_words(delta)}.")
        else:
            quiet += 1
    if quiet:
        lines.append(f"Остальные присяжные ({quiet}) почти не изменили мнения.")
    return lines


def reason_words(j, d, band, delta):
    t = j["traits"]
    small = abs(delta) < 0.8
    if band == "crit_fail":
        return "нажим вызвал раздражение, и присяжный отодвинулся от этой стороны"
    if band == "fail":
        return "довод не нашёл отклика"
    if small and t["skeptic"] >= 4:
        return "скептичный присяжный не поверил давлению без новой улики"
    if small and t["principled"] >= 4:
        return "принципиальный присяжный не стал менять мнение под нажимом"
    if small and j["bias_dir"] * d < 0 and t["biased"] >= 4:
        return "предвзятость к другой стороне мешала согласиться"
    if small and j["conf"] >= 3:
        return "присяжный был слишком уверен в своей позиции"
    if not small and t["impressionable"] >= 4:
        return "впечатлительный присяжный откликнулся сильнее обычного"
    if not small and t["credulous"] >= 4:
        return "доверчивый присяжный легко поверил"
    return "обычная реакция на довод"


# ───────────── Старт совещания ─────────────

def start_jury_call(trial, now, rng):
    trial.phase = "jury_call"
    trial.cur = None
    trial.queue = []
    trial.deadline = now + D.JURY_CALL_SECONDS
    say(trial, "\n".join([
        f"🏛 Прения окончены. Дело уходит к присяжным: {D.JURY_SIZE} человек, из них два лидера-игрока и {D.BOT_JURORS} ботов.",
        f"Набор лидеров ({span(D.JURY_CALL_SECONDS)}), участникам процесса лидерами быть нельзя:",
        "• <code>/лидер обвинения</code> — убеждать коллегию, что доказательств хватает для приговора",
        "• <code>/лидер оправдания</code> — убеждать, что подсудимый невиновен или доказательств мало",
        "Желающих больше двух на позицию — выбор случайный. Пустые места займут боты.",
    ]), solo=True)


def cmd_leader(trial, user, arg, now):
    uid = user["id"]
    if trial.phase != "jury_call":
        raise Reject("❌ Набор лидеров сейчас не идёт.")
    if uid in role_ids(trial) or actor_of(trial, uid):
        raise Reject("⛔ Участники процесса не могут быть присяжными: роли несовместимы.")
    word = (arg or "").strip().lower()
    if word.startswith("обвин"):
        camp = "obv"
    elif word.startswith(("оправд", "защит")):
        camp = "def"
    else:
        raise Reject("❌ Укажите позицию: <code>/лидер обвинения</code> или <code>/лидер оправдания</code>.")
    other = "def" if camp == "obv" else "obv"
    if any(v["id"] == uid for v in trial.volunteers[other]):
        raise Reject("❌ Вы уже записались лидером другой группы. Одному человеку достаточно одной позиции.")
    if any(v["id"] == uid for v in trial.volunteers[camp]):
        raise Reject("✔ Вы уже записаны на эту позицию.")
    trial.volunteers[camp].append({"id": uid, "name": user["name"]})
    say(trial, f"🙋 {mention(user)} претендует на роль {LEADER_GEN[camp]}"
               f" ({len(trial.volunteers[camp])} {_plural(len(trial.volunteers[camp]), 'желающий', 'желающих', 'желающих')}).")


def close_jury_call(trial, now, rng):
    lines = []
    for camp in ("obv", "def"):
        pool = trial.volunteers[camp]
        if pool:
            chosen = rng.choice(pool)
            trial.leaders[camp] = chosen
            tail = f" (выбран случайно из {len(pool)})" if len(pool) > 1 else ""
            lines.append(f"{'🔴' if camp == 'obv' else '🔵'} {LEADER_TITLES[camp].capitalize()}: {mention(chosen)}{tail}")
        else:
            lines.append(f"{'🔴' if camp == 'obv' else '🔵'} {LEADER_TITLES[camp].capitalize()}: бот (желающих не нашлось)")
    say(trial, "\n".join(["🏛 Лидеры коллегии определены:"] + lines))
    start_deliberation(trial, now, rng)


def materials_lines(trial):
    """Материалы для лидеров: ссылки по ID. Тексты игроков идут как есть, в одну строку."""
    lines = []
    for e in trial.evidence:
        lines.append(f"#{e['id']} улика {CAMP_GEN[e['camp']]}, {D.WEIGHT_WORDS[e['weight']]}: «{esc(one_line(e['text']))}»")
    for x in trial.experts:
        lines.append(f"#{x['id']} экспертиза {CAMP_GEN[x['camp']]} «{esc(one_line(x['subject']))}»: "
                     f"{D.WEIGHT_WORDS[expert_weight(x)]}")
    for c in trial.contras:
        state = "выявлено" if c["revealed"] else "заявлено, не раскрыто"
        lines.append(f"#{c['id']} противоречие {CAMP_GEN[c['camp']]} ({state}): «{esc(one_line(c['text']))}»")
    for a in trial.flags.get("appeals", []):
        lines.append(f"экспертиза #{a['id']}: {a['kind']}, {D.BAND_WORDS[a['band']]}")
    for actor, title in (("w_pros", "обвинения"), ("w_def", "защиты")):
        p = trial.witnesses.get(actor)
        if p:
            band = trial.testimony.get(actor)
            lines.append(f"свидетель {title}: {esc(p['name'])}" + (f", показания: {D.BAND_WORDS[band]}" if band else ""))
    return lines or ["Ни улик, ни экспертиз, ни противоречий стороны не представили."]


def start_deliberation(trial, now, rng):
    trial.phase = "deliberation"
    trial.jurors = make_jury(trial, rng)
    trial.actions_left = {"obv": D.LEADER_ACTIONS, "def": D.LEADER_ACTIONS}
    trial.finished = []
    trial.deadline = now + D.DELIBERATION_SECONDS
    for camp in ("obv", "def"):
        trial.npc_due[camp] = now + rng.uniform(*D.NPC_GAP)
    # Протокол: состав коллегии словами
    pros, deff = total_pts(trial)
    lines = [
        f"Коллегия: {D.JURY_SIZE} присяжных. Лидеры групп - "
        + "; ".join(leader_name_plain(trial, c) for c in ("obv", "def")) + f". Остальные {D.BOT_JURORS} - боты.",
        f"Предварительная оценка судьи: {trial.prelim['label']}.",
        "Подробное состояние ботов перед совещанием:",
    ]
    for j in trial.jurors:
        lines.append(f"{juror_label(j)}: {P.lean_words(j['s0'], j['conf0'])}.")
    trial.log.append({"sec": "jury", "head": "[Совещание | Состав коллегии]", "lines": lines})
    mats = materials_lines(trial)
    say(trial, "📂 <b>Материалы дела для лидеров</b> (ссылайтесь на ID):\n" + "\n".join(mats), solo=True)
    say(trial, "\n".join([
        f"🧑‍⚖️ Судья: «Присяжные, уходите совещаться. Если коротко, дело выглядит так: {trial.prelim['label']}».",
        f"🗳 Закрытое совещание ({span(D.DELIBERATION_SECONDS)}). Действуют только лидеры: "
        f"{leader_short(trial, 'obv')} и {leader_short(trial, 'def')}. Остальные наблюдают.",
        f"У каждого лидера по {D.LEADER_ACTIONS} хода, и каждый ход это реплика, обращённая к коллегии:",
        "• <code>/убедить 3 ваши слова</code> — уговорить присяжного №3",
        "• <code>/сомнение 3 ваши слова</code> — заронить сомнение в присяжном №3",
        "• <code>/объединить ваши слова</code> — сплотить своих",
        "• <code>/порядок ваши слова</code> — успокоить комнату",
        "• <code>/противоречие текст</code> — указать на нестыковку",
        f"Номера присяжных от 1 до {D.BOT_JURORS}. Закончить раньше: <code>/завершить</code>.",
    ]), solo=True)
    say(trial, "\n".join([
        "🧭 <b>Настрой коллегии</b> (знак «?» — может передумать):",
        jury_board(trial),
        "Приговор выносит судья, но голосование присяжных сильно влияет на его решение. Выбирайте, кого убеждать.",
    ]), solo=True)
    if rng.random() < D.START_EVENT_CHANCE:
        run_event(trial, rng, "в начале совещания")
    npc_catchup(trial, now, rng)


# ───────────── Случайные события ─────────────

EVENT_KINDS = ("dispute", "scandal", "argument", "split", "reconcile", "drawn_out", "agreement", "trust_loss")


def pick_by(trial, rng, key, n):
    pool = sorted(trial.jurors, key=lambda j: -(j["traits"][key] + rng.random() * 2))
    return pool[:n]


def run_event(trial, rng, when=""):
    kinds = [k for k in EVENT_KINDS if k != trial.last_event]
    kind = rng.choice(kinds)
    trial.last_event = kind
    before = snapshot(trial)
    a = b = None
    camp_word = ""
    if kind == "dispute":
        a, b = pick_by(trial, rng, "conflict", 2)
        for j in (a, b):
            j["heat"] = min(3, j["heat"] + 1)
        for j in trial.jurors:
            if j["traits"]["conflict"] >= 4:
                j["heat"] = min(3, j["heat"] + 1)
                shift(j, 0.5 * (1 if j["s"] >= 0 else -1))
        what = "спор довёл конфликтных присяжных до ожесточения: они крепче вцепились в свои позиции"
    elif kind == "scandal":
        a, b = pick_by(trial, rng, "conflict", 2)
        for j in (a, b):
            j["heat"] = min(3, j["heat"] + 2)
            j["conf"] = max(0.0, j["conf"] - 0.5)
            for camp in ("obv", "def"):
                j["rel"][camp] = max(-2, j["rel"][camp] - 1)
        what = "двое присяжных рассорились: их доверие к обоим лидерам упало, уверенность пошатнулась"
    elif kind == "argument":
        a = pick_by(trial, rng, "impressionable", 1)[0]
        lead = trial.prelim["balance"] if trial.prelim else 0
        d = 1 if lead > 0 else -1 if lead < 0 else rng.choice((-1, 1))
        if rng.random() < 0.3:
            d = -d
        for j in trial.jurors:
            shift(j, d * 0.45 * (0.8 + 0.1 * j["traits"]["impressionable"]))
        shift(a, d * 0.8)
        what = f"довод прозвучал {'в пользу обвинения' if d > 0 else 'в пользу оправдания'}: впечатлительные присяжные поддались сильнее"
        b = a
    elif kind == "split":
        for j in trial.jurors:
            if abs(j["s"]) >= 1:
                shift(j, 0.4 * (1 if j["s"] > 0 else -1))
            j["heat"] = min(3, j["heat"] + (1 if j["traits"]["conflict"] >= 3 else 0))
        what = "коллегия разделилась на лагеря: определившиеся присяжные отошли от середины"
    elif kind == "reconcile":
        for j in trial.jurors:
            j["heat"] = max(0, j["heat"] - 1)
            j["s"] *= 0.95
        what = "обстановка разрядилась: раздражение спало, позиции чуть смягчились"
    elif kind == "drawn_out":
        for j in trial.jurors:
            j["s"] *= 0.94 if j["traits"]["principled"] >= 4 else 0.86
            j["conf"] = max(0.0, j["conf"] - 0.3)
        what = "усталость сделала присяжных осторожнее: уверенность упала, позиции сместились к середине"
    elif kind == "agreement":
        pos = [j for j in trial.jurors if j["s"] > 0.5]
        neg = [j for j in trial.jurors if j["s"] < -0.5]
        if pos and neg:
            a, b = rng.choice(pos), rng.choice(neg)
            mid = (a["s"] + b["s"]) / 2
            a["s"], b["s"] = (a["s"] + mid) / 2, (b["s"] + mid) / 2
            what = "двое присяжных с противоположными взглядами сошлись ближе к середине"
        else:
            what = "попытка найти общий язык ничего не изменила: спорить было не с кем"
            a = b = None
            kind = "reconcile"
    else:
        camp = trial.last_actor or rng.choice(("obv", "def"))
        for j in trial.jurors:
            j["rel"][camp] = max(-2, j["rel"][camp] - 1)
        camp_word = LEADER_SHORT[camp]
        what = f"присяжные потеряли доверие к лидеру {camp_word}: он слишком давил"
    text = rng.choice(L.EVENT_TEXTS[kind])
    num_a = a["num"] if a else 0
    num_b = b["num"] if b and b is not a else (a["num"] if a else 0)
    text = text.format(a=num_a, b=num_b, camp=camp_word)
    say(trial, "🎭 Событие" + (f" {when}" if when else "") + f": {text}\n" + jury_update(trial, before))
    lines = [f"Событие в совещательной комнате: {text}", f"Что изменилось: {what}."] + moved_lines(trial, before)
    trial.log.append({"sec": "jury", "head": "[Совещание | Случайное событие]", "lines": lines})


def maybe_event(trial, rng):
    if rng.random() < D.EVENT_CHANCE:
        run_event(trial, rng)


# ───────────── Действия лидеров ─────────────

def leader_label(trial, camp):
    p = trial.leaders.get(camp)
    icon = "🔴" if camp == "obv" else "🔵"
    return f"{icon} {LEADER_TITLES[camp].capitalize()} {mention(p)}" if p else f"{icon} Бот — {LEADER_TITLES[camp]}"


def leader_short(trial, camp):
    """🔴 Имя или 🔵 бот: коротко, для списков."""
    p = trial.leaders.get(camp)
    icon = "🔴" if camp == "obv" else "🔵"
    return f"{icon} {mention(p)}" if p else f"{icon} бот"


def leader_name_plain(trial, camp):
    p = trial.leaders.get(camp)
    return f"{LEADER_TITLES[camp].capitalize()} {p['name']}" if p else f"Бот — {LEADER_TITLES[camp]}"


def juror_state(band):
    return "win" if band in ("ok", "strong", "crit_ok") else "angry" if band == "crit_fail" else "stay"


def juror_reply(j, band):
    """Реплика присяжного в ответ на убеждение: по самой выраженной черте характера."""
    state = juror_state(band)
    trait = max(L.JUROR_REPLY, key=lambda t: j["traits"][t])
    pool = L.JUROR_REPLY[trait][state] if j["traits"][trait] >= 4 else L.JUROR_REPLY_DEFAULT[state]
    return pick(pool)


def group_line(table, state):
    a, _ = two_jurors()
    return "👥 " + pick(table[state]).format(a=a)


def do_leader(trial, camp, verb, num, text, now, rng):
    """Одно тактическое действие лидера. Проверки допустимости сделаны до вызова.
    text — реплика лидера (у бота подставляется готовая)."""
    d = sign_of(camp)
    key = f"leader_{camp}"
    roll = throw(trial, key, rng, dc=D.DELIB_DC)
    band = roll.band
    before = snapshot(trial)
    plain = leader_name_plain(trial, camp)
    head = f"[Совещание | {plain} — {verb}]"
    lines_after, chat = [], []
    target = next((j for j in trial.jurors if j["num"] == num), None) if num else None
    spoken = clean_input(text)
    if not spoken and verb in L.BOT_LEADER_LINES:
        spoken = pick(L.BOT_LEADER_LINES[verb][camp])
    said = [quote_line(spoken)] if spoken else []

    if verb == "убедить":
        power = D.PERSUADE_POWER[band]
        if power > 0:
            f = susceptibility(target)
            if target["bias_dir"] * d < 0:
                f *= 0.7
            if target["s"] * d < -1:
                f /= 1 + 0.2 * trial.cohesion["def" if camp == "obv" else "obv"]
            delta = d * power * f * resist_factor(target) * (1 + 0.15 * target["rel"][camp])
            target["rel"][camp] = min(2, target["rel"][camp] + 1)
        elif power < 0:
            delta = d * power * 0.7 * susceptibility(target)
            target["rel"][camp] = max(-2, target["rel"][camp] - 1)
            target["heat"] = min(3, target["heat"] + 1)
        else:
            delta = 0.0
        moved = shift(target, delta)
        lines_after.append(f"{juror_label(target)}: {P.move_words(moved)}"
                           + (" " + P.direction_words(moved) if abs(moved) >= 0.25 else "")
                           + f" ({reason_words(target, d, band, moved)}).")
        lines_after += moved_lines(trial, before, skip=(num,))
        chat.append(f"🗣 {leader_label(trial, camp)} обращается к присяжному №{num}:")
        chat += said
        chat.append(f"👤 Присяжный №{num} {L.REACTIONS[band]}: {juror_reply(target, band)}")
        what = f"убеждает присяжного №{num}"
    elif verb == "сомнение":
        f = D.DOUBT_POWER[band]
        if f > 0:
            shrink = clamp(f * (1 + 0.2 * (target["traits"]["skeptic"] - 3)), 0.0, 0.8)
            target["s"] *= 1 - shrink
            cut = {"crit_ok": 1.5, "strong": 1.2, "ok": 0.8}[band] * (1 + 0.1 * (target["traits"]["skeptic"] - 3))
            target["conf"] = max(0.0, target["conf"] - cut)
        elif band == "crit_fail":
            target["conf"] = min(D.CONF_MAX, target["conf"] + 0.5)
            target["heat"] = min(3, target["heat"] + 1)
        moved = target["s"] - before[num]
        lines_after.append(f"{juror_label(target)}: " + (
            "уверенность в позиции заметно пошатнулась" if f > 0 and band in ("strong", "crit_ok")
            else "засомневался" if f > 0
            else "упёрся и стал увереннее" if band == "crit_fail" else "остался при своём") + ".")
        lines_after += moved_lines(trial, before, skip=(num,))
        chat.append(f"🗣 {leader_label(trial, camp)} сеет сомнение в присяжном №{num}:")
        chat += said
        chat.append(f"👤 Присяжный №{num} {L.REACTIONS[band]}: {pick(L.JUROR_DOUBT[juror_state(band)])}")
        what = f"ставит под сомнение позицию присяжного №{num}"
    elif verb == "объединить":
        f = D.UNITE_POWER[band]
        names = []
        if f > 0:
            for j in trial.jurors:
                if j["s"] * d >= 0.5:
                    j["conf"] = min(D.CONF_MAX, j["conf"] + f * 2)
                    shift(j, d * f * 0.5)
                    names.append(j["num"])
            trial.cohesion[camp] = min(3, trial.cohesion[camp] + (2 if band == "crit_ok" else 1))
        lines_after.append(
            ("Сторонники лидера сплотились и стали упорнее: присяжные " + ", ".join(f"№{n}" for n in names) + ".")
            if names else ("Сплотить сторонников не удалось." if f == 0 else "Сплачивать было некого."))
        chat.append(f"🗣 {leader_label(trial, camp)} обращается к своим сторонникам:")
        chat += said
        chat.append(group_line(L.GROUP_UNITE, "win" if names else "stay"))
        what = "объединяет сторонников"
    elif verb == "противоречие":
        cid = f"C{len(trial.contras) + 1}"
        trial.contras.append({"id": cid, "camp": "pros" if camp == "obv" else "def", "author": trial.leaders.get(camp),
                              "text": text, "revealed": band in ("ok", "strong", "crit_ok"), "stage": "jury", "round": 0})
        power = D.CONTRA_POWER[band]
        for j in trial.jurors:
            f = (0.7 + 0.15 * j["traits"]["skeptic"]) * (1 - 0.08 * (j["traits"]["principled"] - 3)) / (1 + 0.3 * j["conf"])
            shift(j, d * power * f)
        lines_after.append(f"Противоречие #{cid} (дословно, указал: {leader_name_plain(trial, camp)}):")
        lines_after.append(text)
        lines_after += moved_lines(trial, before)
        chat.append(f"🗣 {leader_label(trial, camp)} указывает на противоречие #{cid}:")
        chat += said
        chat.append(group_line(L.GROUP_CONTRA, "win" if band in ("ok", "strong", "crit_ok") else "stay"))
        what = f"выявляет противоречие #{cid}"
    else:  # порядок
        cut = D.ORDER_HEAT_CUT[band]
        for j in trial.jurors:
            j["heat"] = max(0, j["heat"] - cut)
        if band == "crit_fail":
            for j in rng.sample(trial.jurors, 2):
                j["heat"] = min(3, j["heat"] + 1)
                j["rel"][camp] = max(-2, j["rel"][camp] - 1)
        if cut:
            add_oneshot(trial, key, D.SECOND_ORDER_BONUS, "за удачный призыв к порядку")
        lines_after.append("Присяжные успокоились: раздражение спало." if cut else
                           "Призыв к порядку не подействовал." if band == "fail" else
                           "Призыв к порядку только раззадорил часть присяжных.")
        chat.append(f"🗣 {leader_label(trial, camp)} призывает коллегию к порядку:")
        chat += said
        chat.append(group_line(L.GROUP_ORDER, "win" if cut else "stay"))
        what = "призывает к порядку"

    chat.insert(1 + len(said), F.dice(roll))
    chat.append(jury_update(trial, before))
    chat += F.pop_effects(trial)
    trial.actions_left[camp] -= 1
    trial.last_actor = camp
    left = trial.actions_left[camp]
    if left == 1:
        chat.append("⏳ У лидера остался последний ход.")
    elif left <= 0:
        chat.append("✋ У лидера больше нет ходов.")
    say(trial, "\n".join(chat))
    first = lines_after[0].rstrip(".") if lines_after else "ничего существенного"
    quote_before = [] if verb == "противоречие" else ["Реплика лидера, дословно:", spoken]
    block = P.step_block(head, [("Бросок", roll)], [], [first], before=[f"Действие: {plain} {what}."] + quote_before,
                         after=lines_after[1:])
    block["sec"] = "jury"
    trial.log.append(block)
    maybe_event(trial, rng)


def cmd_leader_action(trial, user_id, verb, arg, now, rng):
    camp = leader_camp(trial, user_id)
    if trial.phase != "deliberation":
        raise Reject("❌ Совещание сейчас не идёт.")
    if camp is None:
        raise Reject("⛔ Действовать на совещании могут только лидеры групп.")
    if verb == "завершить":
        if camp not in trial.finished:
            trial.finished.append(camp)
        say(trial, f"✋ {leader_label(trial, camp)} закончил с доводами.")
        return
    if camp in trial.finished or trial.actions_left[camp] <= 0:
        raise Reject("❌ У вас не осталось действий.")
    num, text = None, ""
    if verb in ("убедить", "сомнение"):
        parts = (arg or "").split(None, 1)
        try:
            num = int(parts[0].lstrip("№#"))
        except (ValueError, IndexError):
            raise Reject(f"❌ Укажите номер присяжного и реплику: <code>/{verb} 3 ваши слова</code> (номера от 1 до {D.BOT_JURORS}).")
        if not 1 <= num <= D.BOT_JURORS:
            raise Reject(f"❌ Присяжные бывают с номерами от 1 до {D.BOT_JURORS}.")
        text = check_text(parts[1] if len(parts) > 1 else "", verb, what="реплика")
    elif verb in ("объединить", "порядок"):
        text = check_text(arg, verb, what="реплика")
    elif verb == "противоречие":
        text = check_text(arg, "противоречие")
    do_leader(trial, camp, verb, num, text, now, rng)


def npc_leader_act(trial, camp, now, rng):
    d = sign_of(camp)
    juniors = trial.jurors
    r = rng.random()
    if r < 0.55:
        pool = [j for j in juniors if j["s"] * d < 1] or juniors
        do_leader(trial, camp, "убедить", rng.choice(pool)["num"], "", now, rng)
    elif r < 0.75:
        pool = [j for j in juniors if j["s"] * d < -1] or juniors
        do_leader(trial, camp, "сомнение", rng.choice(pool)["num"], "", now, rng)
    elif r < 0.9:
        do_leader(trial, camp, "объединить", None, "", now, rng)
    else:
        do_leader(trial, camp, "порядок", None, "", now, rng)


def npc_catchup(trial, now, rng):
    """Боты-лидеры действуют по расписанию, пока есть действия."""
    for camp in ("obv", "def"):
        if trial.leaders.get(camp) is None and trial.actions_left[camp] > 0 and now >= trial.npc_due[camp]:
            npc_leader_act(trial, camp, now, rng)
            trial.npc_due[camp] = now + rng.uniform(*D.NPC_GAP)


def deliberation_over(trial, now):
    if now >= trial.deadline:
        return True
    for camp in ("obv", "def"):
        if trial.actions_left[camp] > 0 and camp not in trial.finished:
            return False
    return True


# ───────────── Голосование и вердикт ─────────────

def end_deliberation(trial, now, rng):
    trial.phase = "voting"
    trial.deadline = now + D.VOTE_SECONDS
    bots = {str(j["num"]): vote_of(j) for j in trial.jurors}
    trial.votes = {"bots": bots, "obv": None, "def": None}
    lines = ["Итоги совещания по каждому присяжному (от начала к концу):"]
    for j in trial.jurors:
        total = j["s"] - j["s0"]
        lines.append(
            f"{juror_label(j)}: перед совещанием {P.lean_words(j['s0'], j['conf0'])}; за совещание "
            f"{P.move_words(total)}{(' ' + P.direction_words(total)) if abs(total) >= 0.25 else ''}; "
            f"в итоге проголосует: {D.VOTE_TITLES[bots[str(j['num'])]]}.")
    trial.log.append({"sec": "jury", "head": "[Совещание | Итоги]", "lines": lines})
    # Боты-лидеры голосуют сразу по своей позиции.
    if trial.leaders["obv"] is None:
        trial.votes["obv"] = "guilty"
    if trial.leaders["def"] is None:
        trial.votes["def"] = "innocent" if (trial.prelim and trial.prelim["balance"] <= -2) else "insufficient"
    humans = [c for c in ("obv", "def") if trial.leaders[c] is not None]
    if not humans:
        say(trial, "🔔 Совещание окончено. Присяжные приступают к голосованию.")
        finish_trial(trial, now, rng)
        return
    done, total = F.vote_progress(trial)
    waiting = " и ".join(leader_short(trial, c) for c in humans)
    say(trial, "\n".join([
        "🔔 Совещание окончено. Присяжные-боты проголосовали втайне.",
        "🗳 <b>ГОЛОСОВАНИЕ ПРИСЯЖНЫХ</b>",
        f"Проголосовало: {done}/{total}. Осталось голосов: {total - done} (лидеры {waiting}).",
        f"Лидеры, ваш голос ({span(D.VOTE_SECONDS)}):",
        "<code>/голос виновен</code> · <code>/голос невиновен</code> · "
        "<code>/голос недостаточно</code>",
        "Кто не проголосует вовремя, тот воздержится.",
    ]), solo=True)


def cmd_vote(trial, user_id, arg, now, rng):
    camp = leader_camp(trial, user_id)
    if trial.phase != "voting":
        raise Reject("❌ Голосование сейчас не идёт.")
    if camp is None:
        raise Reject("⛔ Голосуют только лидеры групп: боты уже проголосовали.")
    if trial.votes.get(camp):
        raise Reject("✔ Вы уже проголосовали.")
    word = (arg or "").strip().lower()
    vote = D.VOTE_WORDS.get(word) or D.VOTE_WORDS.get(word.split()[0] if word else "")
    if vote is None:
        raise Reject("❌ Варианты: <code>/голос виновен</code>, <code>невиновен</code> или <code>недостаточно</code>.")
    trial.votes[camp] = vote
    done, total = F.vote_progress(trial)
    say(trial, f"🗳 {leader_label(trial, camp)} проголосовал. Решение будет объявлено после подсчёта."
               + (f"\nПроголосовало: {done}/{total}. Осталось голосов: {total - done}." if done < total else ""))
    if all(trial.votes.get(c) or trial.leaders[c] is None for c in ("obv", "def")):
        finish_trial(trial, now, rng)


def finish_trial(trial, now, rng):
    votes = list(trial.votes["bots"].values())
    abstain = 0
    for camp in ("obv", "def"):
        v = trial.votes.get(camp)
        if v:
            votes.append(v)
        else:
            abstain += 1
    g, i, n = (votes.count(k) for k in ("guilty", "innocent", "insufficient"))
    # Решает судья: его позиция = итог процесса (баллы сторон) + голосование присяжных.
    # Голоса «невиновен» и «недостаточно» тянут к оправданию, воздержавшиеся не считаются.
    cast = g + i + n
    jury_score = (g - i - n) / cast if cast else 0.0
    balance = trial.prelim["balance"] if trial.prelim else (lambda p, d_: p - d_)(*total_pts(trial))
    evidence_score = clamp(balance / D.BALANCE_CAP, -1.0, 1.0)
    judge_score = D.JUDGE_EVIDENCE_W * evidence_score + D.JUDGE_JURY_W * jury_score
    verdict = "guilty" if judge_score > 0 else "innocent"   # ничья и недостаток доказательств = оправдание

    vote_lines = ["Голоса ботов: " + ", ".join(
        f"№{num} - {D.VOTE_TITLES[v]}" for num, v in trial.votes["bots"].items()) + "."]
    for camp in ("obv", "def"):
        v = trial.votes.get(camp)
        vote_lines.append(f"{leader_name_plain(trial, camp)}: "
                          + (f"голос - {D.VOTE_TITLES[v]}." if v else "не проголосовал вовремя и воздержался."))
    vote_lines.append(f"Итог: виновен {g}, невиновен {i}, недостаточно доказательств {n}"
                      + (f", воздержались {abstain}" if abstain else "") + ".")
    vote_lines.append(f"Позиция судьи: итог процесса {evidence_score:+.2f} (вес {D.JUDGE_EVIDENCE_W}), "
                      f"голосование присяжных {jury_score:+.2f} (вес {D.JUDGE_JURY_W}), общая оценка {judge_score:+.2f}.")
    vote_lines.append("Правило: приговор выносит судья. Голосование присяжных существенно влияет на его позицию, "
                      "но не заменяет её: сильные доказательства одной стороны перевешивают колеблющуюся коллегию. "
                      "Оценка выше нуля - виновен, иначе подсудимый оправдан; «недостаточно доказательств» "
                      "засчитывается в пользу подсудимого.")
    trial.log.append({"sec": "end", "head": "[Голосование]", "lines": vote_lines})

    punishment = ""
    if verdict == "guilty":
        mitig = bool(trial.flags.get("mitigating"))
        severity = (D.SEVERITY_BASE + D.SEVERITY_PER_VOTE * max(0, g - 5)
                    + D.SEVERITY_PER_CRIT * trial.flags.get("pros_crits", 0)
                    - (D.MITIGATING_CUT if mitig else 0))
        severity = clamp(severity, 0.0, 1.0)
        soft = g <= D.SOFT_VOTES or mitig
        punishment = roll_punishment(trial.sanctions, severity, soft, rng)
        reason = (f"тяжесть выбрана по числу голосов «виновен» ({g})"
                  + (", смягчающее обстоятельство (признание или просьба о снисхождении) снизило наказание"
                     if mitig else "")
                  + (", лишение свободы условное" if soft else ""))
        trial.log.append({"sec": "end", "head": "[Наказание]",
                          "lines": [f"Наказание из санкции статьи {trial.number}: {_strip_html(punishment)}.",
                                    f"Что повлияло: {reason}."]})
    title = {"guilty": "ВИНОВЕН", "innocent": "ОПРАВДАН", "insufficient": "НЕДОСТАТОЧНО ДОКАЗАТЕЛЬСТВ"}[verdict]
    icon = {"guilty": "🔴", "innocent": "🟢", "insufficient": "🟠"}[verdict]
    flavor = rng.choice(L.VERDICT_GUILTY if verdict == "guilty" else
                        L.VERDICT_INNOCENT if i >= 5 else L.VERDICT_INSUFFICIENT)
    lines = [
        f"⚖️ <b>ВЕРДИКТ · дело № {esc(trial.case_no)}</b> · ст. {esc(trial.number)} УК РФ",
        f"Подсудимый: {mention(trial.defendant)}",
        f"Голоса: виновен {g} · невиновен {i} · недостаточно доказательств {n}"
        + (f" · воздержались {abstain}" if abstain else ""),
        f"{icon} <b>{title}</b>",
    ]
    if punishment:
        lines.append(f"Наказание: {punishment}")
    lines.append(f"<i>{esc(flavor)}</i>")
    trial.verdict_text = "\n".join(lines)
    trial.result = {"verdict": verdict, "guilty": g, "innocent": i, "insufficient": n, "abstain": abstain,
                    "punishment": punishment}
    trial.log.append({"sec": "end", "head": "[Вердикт]",
                      "lines": [f"Решение: {title}.", flavor]})
    trial.phase = "done"
    say(trial, F.verdict_summary(trial), solo=True)
    say(trial, pick(L.PRE_VERDICT), solo=True)
    say(trial, trial.verdict_text, solo=True)
    trial.protocol = build_protocol(trial)


def _strip_html(text):
    return text.replace("<b>", "").replace("</b>", "")


# ───────────── protocol.txt ─────────────

def build_protocol(trial):
    created = datetime.fromtimestamp(trial.created).strftime("%d.%m.%Y %H:%M")
    header = [
        f"Дело № {trial.case_no} · ст. {trial.number} УК РФ - «{trial.title}»",
        f"Дата заседания: {created}",
        "Обстоятельства дела:",
        trial.circumstance,
        "",
        f"Подсудимый: {trial.defendant['name']}",
        f"Прокурор: {plain_who(trial, 'prosecutor')}",
        f"Адвокат: {plain_who(trial, 'lawyer')}",
    ]
    for actor, title in (("w_pros", "Свидетель обвинения"), ("w_def", "Свидетель защиты")):
        p = trial.witnesses.get(actor)
        header.append(f"{title}: {p['name']}" if p else f"{title}: нет")
    for camp in ("obv", "def"):
        header.append(f"{LEADER_TITLES[camp].capitalize()}: {leader_name_plain(trial, camp).split(' ', 3)[-1] if trial.leaders.get(camp) else 'бот'}")
    header.append(f"Порог дела: {trial.dc} (столько нужно набрать на d20 с поправками, чтобы действие удалось).")

    summary = []
    for e in trial.evidence:
        summary.append(f"#{e['id']} - улика {CAMP_GEN[e['camp']]}, представил {wrote_by(e['author'])}; "
                       f"суд счёл её {D.WEIGHT_INSTR[e['weight']]}.")
    for x in trial.experts:
        summary.append(f"#{x['id']} - экспертиза {CAMP_GEN[x['camp']]}, запросил {wrote_by(x['author'])}; "
                       f"качество {D.LEVEL_QUALITY[x['quality']]}, сила {D.LEVEL_FORCE[x['force']]}, "
                       f"итоговый вес {expert_weight(x)} из {D.EXPERT_CAP}.")
    for c in trial.contras:
        state = "выявлено" if c["revealed"] else "заявлено, но не раскрыто"
        place = "в процессе" if c["stage"] == "trial" else "на совещании"
        summary.append(f"#{c['id']} - противоречие {CAMP_GEN[c['camp']]} ({place}), {state}.")
    return P.render(trial, header, summary)


# ───────────── Команды игроков ─────────────

LEADER_VERBS = {"убедить", "сомнение", "объединить", "противоречие", "порядок", "завершить"}


def _turn_message(trial, step):
    return (f"⏳ Сейчас ход: {nm(trial, step['actor'])}. Дождитесь своей очереди: "
            "<code>/статус</code> покажет, где мы и что доступно.")


def wc_check(trial, now, rng):
    step = trial.cur
    if trial.phase == "trial" and step and step["kind"] == "wcall":
        if all(settled(trial, s) for s in ("prosecutor", "lawyer")) or now >= trial.deadline:
            close_witness_call(trial, now)
            advance(trial, now, rng)


def _trial_cmd(trial, user, canon, arg, now, rng, target):
    uid = user["id"]
    if canon == "улика":
        return cmd_evidence(trial, uid, arg, rng)
    if canon == "противоречие":
        return cmd_contradiction_trial(trial, uid, arg)
    if canon == "свидетель":
        cmd_invite(trial, uid, target, now)
        return
    if canon == "без":
        if not (arg or "").lower().startswith("свидетел"):
            raise Reject("❌ Нужно так: <code>/без свидетеля</code>.")
        cmd_no_witness(trial, uid)
        wc_check(trial, now, rng)
        return
    if canon in ("принять", "отказаться") and any(
            i["status"] == "pending" and i["user"]["id"] == uid for i in trial.invites):
        cmd_invite_answer(trial, uid, canon, now)
        wc_check(trial, now, rng)
        return
    step = trial.cur
    if step is None or step["kind"] == "wcall":
        raise Reject("❌ Сейчас эта команда не нужна. Команды этой фазы: <code>/помощь</code>.")
    p = person_of(trial, step["actor"])
    if p is None or p["id"] != uid:
        if actor_of(trial, uid) or uid == trial.defendant["id"]:
            raise Reject(_turn_message(trial, step))
        raise Reject("⛔ Это действие доступно только участникам процесса.")
    if canon not in allowed_verbs(trial, step):
        cmds = ", ".join(f"<code>{esc(c)}</code>" for c, _ in step_commands(trial, step))
        raise Reject(f"❌ На этом шаге доступно: {cmds}.")
    if canon in D.SPEECH_COMMANDS:
        check_text(arg, canon, what="реплика")
    do_step(trial, step, canon, arg, now, rng)
    advance(trial, now, rng)


def _dispatch(trial, user, verb, arg, now, rng, target):
    canon = D.ALIASES.get((verb or "").strip().lower())
    if canon is None:
        raise Reject("❓ Не знаю такой команды. Что доступно сейчас: <code>/помощь</code>.")
    if canon == "помощь":
        say(trial, help_text(trial), solo=True, reply=True)
        return
    if canon == "статус":
        say(trial, status_text(trial, now), solo=True, reply=True)
        return
    ph = trial.phase
    if ph == "done":
        raise Reject("🏁 Заседание уже окончено.")
    if ph == "recruit":
        if canon in ("прокурор", "адвокат"):
            return claim_role(trial, user, canon, now, rng)
        raise Reject("❌ Сейчас идёт набор ролей: <code>/прокурор</code> или <code>/адвокат</code>.")
    if ph == "trial":
        return _trial_cmd(trial, user, canon, arg, now, rng, target)
    if ph == "jury_call":
        if canon == "лидер":
            return cmd_leader(trial, user, arg, now)
        raise Reject("❌ Сейчас набор лидеров: <code>/лидер обвинения</code> или <code>/лидер оправдания</code>.")
    if ph == "deliberation":
        if canon in LEADER_VERBS:
            return cmd_leader_action(trial, user["id"], canon, arg, now, rng)
        raise Reject("❌ Идёт совещание присяжных: действуют только лидеры, остальные наблюдают. "
                     "Что доступно: <code>/помощь</code>.")
    if ph == "voting":
        if canon == "голос":
            return cmd_vote(trial, user["id"], arg, now, rng)
        raise Reject("❌ Идёт голосование. Команда лидеров: <code>/голос виновен|невиновен|недостаточно</code>.")


def handle(trial, user, verb, arg, now, rng=random, msg_id=None, target=None):
    """Команда /<verb> <arg> от user ({'id', 'name'}). Все ответы суда уходят в trial.outbox.
    Отклонённая команда состояние не меняет: игроку приходит понятная ошибка."""
    mark_n = len(trial.pending)
    try:
        if msg_id is not None:
            if msg_id in trial.seen:
                return
            trial.seen.append(msg_id)
            del trial.seen[:-D.SEEN_KEEP]
        _dispatch(trial, user, verb, arg, now, rng, target)
    except Reject as e:
        del trial.pending[mark_n:]
        say(trial, str(e), solo=True, reply=True)
    flush_out(trial, reply_first=True)


# ───────────── Время, выход игроков, возобновление ─────────────

def timeout_step(trial, step, now, rng):
    kind = step["kind"]
    actor = step["actor"]
    if kind in ("statement", "last"):
        do_step(trial, step, "отказаться", "", now, rng, auto="время")
    elif kind == "testify":
        log_block(trial, TITLES[actor], "показания", before=["Свидетель не явился к даче показаний в срок."],
                  changes=["баллов никто не получил"])
        say(trial, f"⏱ {nm(trial, actor)} не дал показаний вовремя: стороны остаются в прежнем положении.")
        trial.cur = None
    elif kind in ("second", "challenge", "midlaw", "xa", "xr", "xb") or (kind == "exam" and step["opt"]):
        if kind not in ("xa", "xb") or step.get("mode") == "defend":
            say(trial, f"⏱ {TITLES[actor]} не ответил вовремя: необязательное действие пропущено без штрафа.")
        else:
            say(trial, f"⏱ {TITLES[actor]}: время на ответ вышло.")
        do_step(trial, step, "пропустить", "", now, rng)
    else:
        skip_step(trial, step, "время хода вышло", penalty=True)
        trial.cur = None
    advance(trial, now, rng)


def tick(trial, now, rng=random):
    """Периодическая проверка таймеров."""
    ph = trial.phase
    if ph == "recruit" and now >= trial.deadline:
        end_recruit(trial, now, rng)
    elif ph == "trial":
        expire_invites(trial, now)
        step = trial.cur
        if step is None:
            advance(trial, now, rng)
        elif step["kind"] == "wcall":
            wc_check(trial, now, rng)
        elif now >= trial.deadline:
            timeout_step(trial, step, now, rng)
    elif ph == "jury_call" and now >= trial.deadline:
        close_jury_call(trial, now, rng)
    elif ph == "deliberation":
        npc_catchup(trial, now, rng)
        if deliberation_over(trial, now):
            end_deliberation(trial, now, rng)
    elif ph == "voting" and now >= trial.deadline:
        finish_trial(trial, now, rng)
    flush_out(trial)


def leave(trial, user_id, now, rng=random):
    """Участник покинул чат. Дежурных нет: если до присяжных уходит прокурор или адвокат,
    заседание прекращается. Ушедшего лидера присяжных заменяет бот, суд продолжается."""
    if trial.phase == "done":
        return
    ph = trial.phase
    if trial.defendant["id"] == user_id:
        if ph == "recruit":
            say(trial, "🏃 Подсудимый покинул зал до начала заседания. Дело закрыто.", solo=True)
            trial.phase = "done"
        else:
            trial.flags["defendant_gone"] = True
            say(trial, "🏃 Подсудимый покинул зал. Заседание идёт заочно: его ходы считаются молчанием, не признанием.")
            log_block(trial, "Подсудимый", "покинул зал", changes=["дальше его ходы засчитываются как отказ от показаний"])
    actor = actor_of(trial, user_id)
    if actor in ("prosecutor", "lawyer"):
        if ph == "recruit":
            setattr(trial, actor, None)
            say(trial, "🚪 " + TITLES[actor] + " покинул зал, роль снова свободна.\n" + card_text(trial), solo=True)
        elif ph == "trial":
            say(trial, f"🚪 {TITLES[actor]} покинул зал, а заменить его некому: дежурных в суде нет. "
                       f"Заседание прекращено без вердикта. Новое дело запускает владелец командой /суд.", solo=True)
            trial.phase = "done"
            trial.protocol = ""
            trial.cur, trial.queue = None, []
            flush_out(trial)
            return
        # В фазах присяжных роли сторон уже не нужны: уход прокурора или адвоката ничего не меняет.
    elif actor in ("w_pros", "w_def"):
        trial.witnesses[actor] = None
        say(trial, f"🚪 {TITLES[actor]} покинул зал: показаний не будет, расчёты не меняются.")
    camp = leader_camp(trial, user_id)
    if camp:
        trial.leaders[camp] = None
        say(trial, f"🚪 {LEADER_TITLES[camp].capitalize()} покинул зал, его заменяет бот.")
    for inv in trial.invites:
        if inv["status"] == "pending" and inv["user"]["id"] == user_id:
            inv["status"] = "declined"
    for camp_key in trial.volunteers:
        trial.volunteers[camp_key] = [v for v in trial.volunteers[camp_key] if v["id"] != user_id]
    if trial.phase == "trial":
        wc_check(trial, now, rng)
        advance(trial, now, rng)
    flush_out(trial)


def resume(trial, now, rng=random):
    """Бот перезапустился: таймерам даётся запас, текущий ход напоминается."""
    if trial.phase == "done":
        return
    if trial.phase == "trial" and (trial.prosecutor is None or trial.lawyer is None):
        # Заседание, начатое ещё с дежурным: дежурных больше нет, продолжать некому.
        say(trial, "⚖️ В этом заседании не хватает прокурора или адвоката, а дежурных в суде больше нет. "
                   "Заседание прекращено без вердикта.", solo=True)
        trial.phase = "done"
        trial.protocol = ""
        trial.cur, trial.queue = None, []
        flush_out(trial)
        return
    trial.deadline = max(trial.deadline, now + D.RESUME_GRACE)
    for inv in trial.invites:
        if inv["status"] == "pending":
            inv["until"] = max(inv["until"], now + D.RESUME_GRACE)
    for camp in ("obv", "def"):
        trial.npc_due[camp] = max(trial.npc_due[camp], now + D.NPC_GAP[0])
    say(trial, "🔁 Заседание возобновлено после перезапуска бота: состояние сохранено, таймеры продлены.")
    if trial.phase == "trial" and trial.cur and trial.cur["kind"] != "wcall":
        say(trial, prompt(trial, trial.cur), turn=True)
    flush_out(trial)


# ───────────── Справка и статус ─────────────

def phase_commands(trial):
    ph = trial.phase
    if ph == "recruit":
        return [("/прокурор", "занять место прокурора"), ("/адвокат", "занять место адвоката")]
    if ph == "trial":
        step = trial.cur
        if step and step["kind"] == "wcall":
            out = [("/свидетель @имя", "позвать свидетеля (прокурор и адвокат)"),
                   ("/принять", "согласиться быть свидетелем (приглашённый)"),
                   ("/отказаться", "отказаться (приглашённый)"),
                   ("/без свидетеля", "обойтись без свидетеля")]
        else:
            out = step_commands(trial, step) if step else []
        return out + free_commands(trial)
    if ph == "jury_call":
        return [("/лидер обвинения", "стать лидером обвинительной группы"),
                ("/лидер оправдания", "стать лидером оправдательной группы")]
    if ph == "deliberation":
        return [("/убедить N (реплика)", "убедить присяжного №N"), ("/сомнение N (реплика)", "поколебать присяжного №N"),
                ("/объединить (реплика)", "сплотить сторонников"), ("/противоречие <текст>", "указать противоречие"),
                ("/порядок (реплика)", "призвать к порядку"), ("/завершить", "закончить досрочно")]
    if ph == "voting":
        return [("/голос виновен", "голос за обвинение"), ("/голос невиновен", "голос за оправдание"),
                ("/голос недостаточно", "недостаточно доказательств")]
    return []


def help_text(trial):
    if trial.phase == "done":
        return "🏁 Заседание окончено. Новое дело запускает владелец командой /суд."
    head = {"recruit": "Набор ролей.", "jury_call": "Набор лидеров присяжных.",
            "deliberation": "Совещание присяжных (команды лидеров).", "voting": "Голосование лидеров."}.get(trial.phase)
    if trial.phase == "trial":
        step = trial.cur
        if step and step["kind"] == "wcall":
            head = "Вызов свидетелей."
        elif step:
            head = f"Сейчас ход: {nm(trial, step['actor'])}."
    lines = [f"📖 {head} Команды этой фазы:"]
    lines += [f"• <code>{esc(c)}</code> — {esc(d)}" for c, d in phase_commands(trial)]
    lines.append("• <code>/статус</code> — где мы сейчас")
    return "\n".join(lines)


def status_text(trial, now):
    ph = trial.phase
    title = {"recruit": "набор ролей", "jury_call": "набор лидеров присяжных",
             "deliberation": "совещание присяжных", "voting": "голосование", "done": "заседание окончено",
             "trial": f"раунд {trial.rnd} из {D.ROUNDS}"}[ph]
    lines = [f"⚖️ <b>Дело № {esc(trial.case_no)}</b> · ст. {esc(trial.number)} · {title}"]
    if ph == "trial" and trial.cur:
        if trial.cur["kind"] == "wcall":
            lines.append("Идёт вызов свидетелей.")
        else:
            lines.append(f"Сейчас слово: {nm(trial, trial.cur['actor'])}.")
    if ph == "voting":
        done, total = F.vote_progress(trial)
        lines.append(f"Проголосовало: {done}/{total}. Осталось голосов: {total - done}.")
    if ph == "deliberation":
        left = trial.actions_left
        lines.append(f"Ходов у лидеров осталось: 🔴 {left['obv']} · 🔵 {left['def']}.")
    if ph in ("recruit", "jury_call", "voting"):
        lines.append("Доступно: " + ", ".join(f"<code>{esc(c)}</code>" for c, _ in phase_commands(trial)))
    if ph == "trial" and trial.cur and trial.cur["kind"] != "wcall" and person_of(trial, trial.cur["actor"]):
        lines.append("Доступно: " + ", ".join(f"<code>{esc(c)}</code>" for c, _ in step_commands(trial, trial.cur)))
    if ph != "done":
        lines.append(f"Осталось времени: {span(max(0, trial.deadline - now))}")
    return "\n".join(lines)
