"""Суд чата в духе Ace Attorney.

/суд (ответом на сообщение или /суд @username) — выбирается статья и
обстоятельство дела из court_cases.json, участникам предлагают роли.
/суд прокурор и /суд адвокат — первый написавший становится стороной.
/бросок <аргумент> — бросок d20 в свой ход. Три раунда, первое слово у прокурора.

Аргумент игрока попадает в протокол вместо случайной реплики бота. Аргумент от
25 символов, не повторяющий уже прозвучавшие, даёт +2 к броску. Заседание
ведётся в одном сообщении (карточка дела, она же протокол): оно правится после
каждого броска. Короткое приглашение «ваш ход» удаляется, когда ход сыгран.

Игрок может начать с выкрика: «/бросок Objection! Свидетель путает даты».
Иначе выкрик подбирается по ситуации (см. contextual_shout). На Objection!
судья отвечает «Протест принят/отклонён» по исходу броска.

Больше удачных бросков — выигрывает сторона; присяжные (бот) голосуют, а при
обвинительном вердикте бот выбирает меру наказания по санкции статьи.

Генератор случайных чисел тут обычный (random): антиповторы из
internals.randomizer суду не нужны.
"""
import asyncio
import html
import json
import math
import random
import re
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger
from fun_commands import court_lines as L

log = get_logger("court")

CASES_FILE = Path(__file__).with_name("court_cases.json")

ROUNDS = 3
RECRUIT_SECONDS = 90      # сколько ждём желающих на роли
TURN_SECONDS = 90         # сколько ждём /бросок в свой ход
JURY_SIZE = 12
CLEANUP = True            # удалять приглашения «ваш ход» после хода
DC_RANGE = (10, 13)       # сложность дела (СЛ) выбирается на всё заседание
NPC_NAMES = {"prosecutor": "Дежурный прокурор", "lawyer": "Дежурный адвокат"}

ARG_MIN_LEN = 25          # короче — аргумент не даёт бонуса
ARG_MAX_LEN = 250         # длиннее — обрезается, чтобы протокол влез в сообщение
ARG_BONUS = 2             # бонус к броску за настоящий аргумент
MESSAGE_LIMIT = 3900      # у Telegram лимит 4096, оставляем запас

SIDES = {
    "prosecutor": {"icon": "🔴", "title": "ПРОКУРОР", "role": "прокурора", "party": "обвинению"},
    "lawyer": {"icon": "🔵", "title": "АДВОКАТ", "role": "адвоката", "party": "защите"},
}

# Ответ судьи на Objection!: исход броска решает, принят ли протест.
JUDGE_OBJECTION = {
    "ok": [
        "Протест принят.",
        "Протест принят. Продолжайте, но осторожнее.",
        "Протест принят. Секретарь записывает: суд приятно удивлён.",
        "Протест принят. Возразить нечем, и это зафиксировано.",
    ],
    "fail": [
        "Протест отклонён.",
        "Протест отклонён. Суд не уловил, против чего именно.",
        "Протест отклонён. Присаживайтесь.",
        "Протест отклонён. Секретарь, не записывайте это.",
    ],
}

# Выкрики, которые игрок может написать сам. С «!» после слова или одним словом.
SHOUT_KEYS = {
    "objection": "Objection!", "протестую": "Objection!", "возражаю": "Objection!",
    "hold it": "Hold it!", "стойте": "Hold it!",
    "take that": "Take that!", "получай": "Take that!",
    "gotcha": "Gotcha!", "попался": "Gotcha!",
    "silence": "Silence!", "тишина": "Silence!",
    "eureka": "Eureka!", "эврика": "Eureka!",
    "overruled": "Overruled!", "отклоняется": "Overruled!",
    "not so fast": "Not so fast!", "не так быстро": "Not so fast!",
    "shut up": "Shut up!", "замолчите": "Shut up!",
}
_SHOUT_RE = re.compile(
    r"^(" + "|".join(sorted(map(re.escape, SHOUT_KEYS), key=len, reverse=True)) + r")"
    r"(?:\s*!+\s*(?P<rest>.*)|\s*$)",
    re.IGNORECASE | re.DOTALL,
)


# ───────────── База дел ─────────────

_CASES = None
_RECENT = {}  # chat_id -> последние (статья, номер обстоятельства)


def load_cases():
    global _CASES
    if _CASES is None:
        data = json.loads(CASES_FILE.read_text(encoding="utf-8"))
        _CASES = [c for c in data if c.get("circumstances") and c.get("sanctions")]
        if not _CASES:
            raise RuntimeError("court_cases.json пуст")
    return _CASES


def pick_case(chat_id=0, rng=random):
    """(статья, текст обстоятельства): без повторов подряд внутри чата."""
    cases = load_cases()
    recent = _RECENT.setdefault(chat_id, deque(maxlen=30))
    pool = [
        (case, i)
        for case in cases
        for i in range(len(case["circumstances"]))
        if (case["number"], i) not in recent
    ] or [(case, i) for case in cases for i in range(len(case["circumstances"]))]
    case, index = rng.choice(pool)
    recent.append((case["number"], index))
    return case, case["circumstances"][index]


# ───────────── Кубик ─────────────

@dataclass
class Roll:
    rolls: list          # выпавшие значения (два при помехе)
    natural: int         # зачтённое значение d20
    mod: int
    total: int
    success: bool
    disadvantage: bool = False

    @property
    def kind(self):
        if self.natural == 20:
            return "crit_ok"
        if self.natural == 1:
            return "crit_fail"
        return "ok" if self.success else "fail"


def roll_d20(dc, mod=0, disadvantage=False, rng=random):
    """20 — всегда успех, 1 — всегда провал. Иначе d20 + мод против СЛ.
    С помехой бросаются два кубика, берётся худший."""
    rolls = [rng.randint(1, 20) for _ in range(2 if disadvantage else 1)]
    natural = min(rolls)
    total = natural + mod

    if natural == 20:
        success = True
    elif natural == 1:
        success = False
    else:
        success = total >= dc

    return Roll(rolls, natural, mod, total, success, disadvantage)


def momentum(prev):
    """Зал реагирует на соперника: его провал вдохновляет (+2), блеск давит (-2)."""
    if prev is None:
        return 0, ""
    if prev.natural == 1:
        return 2, "соперник облажался, зал на вашей стороне"
    if prev.natural == 20:
        return -2, "соперник блеснул, зал ещё под впечатлением"
    return 0, ""


def tally(p_rolls, l_rolls, rng=random):
    """Итог заседания: счёт, перевес, число голосов присяжных."""
    ps = sum(r.success for r in p_rolls)
    ls = sum(r.success for r in l_rolls)
    score = float(ps - ls)
    tiebreak = None

    if score == 0:
        pt = sum(r.total for r in p_rolls)
        lt = sum(r.total for r in l_rolls)
        if pt > lt:
            score, tiebreak = 0.5, "prosecutor"
        elif lt > pt:
            score, tiebreak = -0.5, "lawyer"
        else:
            tiebreak = "even"

    if score == 0:
        guilty_votes = JURY_SIZE // 2
    else:
        raw = round(JURY_SIZE / 2 + score * 2.2 + rng.uniform(-1, 1))
        if score > 0:
            guilty_votes = min(JURY_SIZE, max(JURY_SIZE // 2 + 1, raw))
        else:
            guilty_votes = max(0, min(JURY_SIZE // 2 - 1, raw))

    return {
        "prosecutor_wins": ps,
        "lawyer_wins": ls,
        "score": score,
        "tiebreak": tiebreak,
        "guilty_votes": guilty_votes,
        "innocent_votes": JURY_SIZE - guilty_votes,
        "guilty": guilty_votes > JURY_SIZE - guilty_votes,
    }


# ───────────── Наказание ─────────────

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
    """Случайный вид наказания из санкции статьи; severity (0..1) сдвигает
    меру к верхнему пределу. soft — можно дать лишение свободы условно."""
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

def mention(user):
    raw = (
        getattr(user, "first_name", None)
        or getattr(user, "title", None)
        or getattr(user, "username", None)
        or ""
    )
    raw = "".join(
        ch for ch in str(raw)
        if unicodedata.category(ch) not in ("Cf", "Cc", "Cs")
    )
    raw = " ".join(raw.split()).strip()
    if not raw:
        raw = getattr(user, "username", None) or "Безымянный"
    return f'<a href="tg://user?id={user.id}">{html.escape(raw)}</a>'


def short_title(title, limit=140):
    title = " ".join(str(title).split()).rstrip(" .")
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


def esc(text):
    return html.escape(str(text))


def cut(text, limit):
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


ROLL_MARKS = {
    "crit_ok": "🌟 критический успех",
    "ok": "✅",
    "fail": "❌",
    "crit_fail": "💀 критический провал",
}


def roll_mark(roll):
    return ROLL_MARKS[roll.kind]


def pick_unused(pool, used, rng=random):
    fresh = [x for x in pool if x not in used] or list(pool)
    choice = rng.choice(fresh)
    used.add(choice)
    return choice


def eligible_lines(shout, side, outcome, rnd):
    pool = L.LINES[shout][side][outcome]
    if side == "prosecutor" and rnd == 1:
        # Первым говорит прокурор: отвечать ему пока не на что.
        pool = [x for x in pool if not x.startswith(L.REACTIVE)]
    return pool


# ───────────── Аргумент игрока ─────────────

def clean_argument(raw):
    """Текст игрока без управляющих символов, в одну строку, не длиннее ARG_MAX_LEN."""
    if not raw:
        return ""
    text = "".join(
        " " if ch in "\r\n\t" else ch
        for ch in str(raw)
        if ch in "\r\n\t" or unicodedata.category(ch) not in ("Cf", "Cc", "Cs")
    )
    return cut(" ".join(text.split()), ARG_MAX_LEN)


def parse_roll_text(raw):
    """(выкрик или None, аргумент). Выкрик распознаётся только в начале и
    только вместе с «!» («Objection! ...») или если это единственное слово."""
    text = clean_argument(raw)
    match = _SHOUT_RE.match(text)
    if not match:
        return None, text
    shout = SHOUT_KEYS[match.group(1).lower()]
    if shout not in L.SHOUTS:
        return None, text
    return shout, (match.group("rest") or "").strip()


def _norm(text):
    return "".join(ch for ch in text.lower() if ch.isalnum())


def argument_bonus(trial, text):
    """(бонус к броску, причина отказа: "", "short" или "repeat").
    Бонус даёт текст от ARG_MIN_LEN символов, не набор букв и не повтор."""
    if not text:
        return 0, ""
    key = _norm(text)
    if len(text) < ARG_MIN_LEN or len(text.split()) < 4 or len(set(key)) < 8:
        return 0, "short"
    if key in trial.used_args:
        return 0, "repeat"
    trial.used_args.add(key)
    return ARG_BONUS, ""


ARG_NOTES = {
    "short": "аргумент слабоват, бонуса нет",
    "repeat": "такой довод уже звучал, бонуса нет",
}


# ───────────── Выкрики и реплики ─────────────

def contextual_shout(side, roll, rnd, prev):
    """Выкрик по ситуации, если он есть. None — выберем случайный."""
    if roll.kind == "crit_ok":
        return "Take that!"
    if prev is not None and prev.natural == 1 and roll.success:
        return "Shut up!"
    if rnd == ROUNDS and roll.success:
        return "Eureka!"
    if side == "lawyer" and prev is not None and prev.success:
        return "Not so fast!"
    if side == "prosecutor" and rnd == 1:
        return "Hold it!"
    if prev is not None and roll.success and not prev.success:
        return "Gotcha!"
    if prev is not None:
        return "Objection!"
    return None


def make_performance(trial, side, roll, rnd=2, rng=random,
                     prev=None, forced_shout=None, custom_line=None):
    """(выкрик, вступление, реплика) под исход броска и номер раунда.
    forced_shout — выкрик игрока, custom_line — его аргумент вместо реплики бота."""
    outcome = "ok" if roll.success else "fail"
    usable = [s for s in L.SHOUTS if eligible_lines(s, side, outcome, rnd)]

    if forced_shout and (custom_line or forced_shout in usable):
        shout = forced_shout
    else:
        wanted = contextual_shout(side, roll, rnd, prev)
        if wanted in usable and wanted not in trial.used_shouts[side]:
            shout = wanted
        else:
            fresh = [s for s in usable if s not in trial.used_shouts[side]] or usable
            shout = rng.choice(fresh)
    trial.used_shouts[side].add(shout)

    if custom_line:
        line = custom_line
    else:
        line = pick_unused(eligible_lines(shout, side, outcome, rnd), trial.used_lines, rng)
        line = line.removeprefix(L.REACTIVE).replace("{number}", trial.number)
    lead = rng.choice(L.LEAD_INS[(side, outcome)])
    return shout, lead, line


def judge_reaction(shout, roll, rng=random):
    """Судья отвечает только на протест."""
    if shout != "Objection!":
        return ""
    return rng.choice(JUDGE_OBJECTION["ok" if roll.success else "fail"])


def make_jury_reaction(trial, roll, rng=random):
    header = rng.choice(L.JURY_HEADERS[roll.kind])
    text = pick_unused(L.JURY_REACTIONS[roll.kind], trial.used_lines, rng)
    return header, text


# ───────────── Протокол ─────────────

@dataclass
class Turn:
    rnd: int
    side: str
    who: str                 # готовая HTML-ссылка или имя дежурного
    roll: object
    shout: str
    lead: str
    line: str
    jury: tuple
    mods: list = field(default_factory=list)   # [(название, значение)]
    note: str = ""           # почему бонуса за аргумент нет
    judge: str = ""
    timed_out: bool = False
    custom: bool = False     # реплику написал игрок


def turn_math(turn, dc):
    roll = turn.roll
    if roll.disadvantage:
        shown = f"[{roll.rolls[0]}, {roll.rolls[1]}] → {roll.natural}"
    else:
        shown = str(roll.natural)
    mod = f" {roll.mod:+d}".replace("-", "−") if roll.mod else ""
    total = f" = <b>{roll.total}</b>" if roll.mod else ""
    why = ", ".join(f"{name} {value:+d}".replace("-", "−") for name, value in turn.mods if value)
    extra = [x for x in (why, turn.note) if x]
    tail = f" <i>({esc('; '.join(extra))})</i>" if extra else ""
    return f"🎲 <b>{shown}</b>{mod}{total} против {dc} · {roll_mark(roll)}{tail}"


def turn_text(trial, turn, level=0):
    """Запись о ходе. level 0 — полная, 1 — без вступления, 2 — коротко."""
    icon = SIDES[turn.side]["icon"]
    head = f"<b>Р{turn.rnd}</b> {icon} {turn.who}"
    if turn.timed_out:
        head += " · <i>время вышло, кубик бросил секретарь, с помехой</i>"
    lines = [head]
    if level == 0:
        lines.append(f"<i>{esc(turn.lead)}</i>")
    line = turn.line if level < 2 else cut(turn.line, 80)
    lines.append(f"<b>«{esc(turn.shout.upper())}»</b> {esc(line)}")
    if turn.judge:
        lines.append(f"🧑‍⚖️ <i>{esc(turn.judge)}</i>")
    lines.append(turn_math(turn, trial.dc))
    header, text = turn.jury
    crit = turn.roll.kind in ("crit_ok", "crit_fail")
    jury = f"🪑 <b>{esc(header)}</b>"
    if crit and level < 2:
        jury += f" {esc(text)}"
    lines.append(jury)
    return "\n".join(lines)


# ───────────── Состояние заседания ─────────────

@dataclass
class Trial:
    chat_id: int
    accused: object = None
    case: dict = None
    circumstance: str = ""
    number: str = ""
    dc: int = 11
    phase: str = "setup"          # setup → recruit → session
    players: dict = field(default_factory=lambda: {"prosecutor": None, "lawyer": None})
    ready: object = None          # asyncio.Event: обе роли заняты
    waiting: str = None           # чей сейчас бросок
    signal: object = None         # asyncio.Event: /бросок пришёл
    roll_event: object = None
    roll_text: str = None         # то, что игрок написал после /бросок
    used_lines: set = field(default_factory=set)
    used_args: set = field(default_factory=set)
    used_shouts: dict = field(default_factory=lambda: {"prosecutor": set(), "lawyer": set()})
    rolls: dict = field(default_factory=lambda: {"prosecutor": [], "lawyer": []})
    log: list = field(default_factory=list)       # записи протокола (Turn)
    opening: list = field(default_factory=list)   # вступительные строки протокола
    card_id: int = None
    round: int = 1
    tracked: dict = field(default_factory=dict)   # раунд -> [id сообщений бота]


TRIALS = {}


def track(trial, rnd, message_id):
    """Запоминает служебное сообщение бота, чтобы удалить его после хода."""
    if message_id is not None:
        trial.tracked.setdefault(rnd, []).append(message_id)


async def purge(client, trial, below):
    """Удаляет служебные сообщения бота из раундов раньше below. Карточка дела,
    итоговое сообщение и команды участников (в том числе /бросок) не трогаются."""
    if not CLEANUP:
        return

    ids = []
    for rnd in sorted(r for r in trial.tracked if r < below):
        ids += trial.tracked.pop(rnd)

    if ids:
        try:
            await client.delete_messages(trial.chat_id, ids)
        except Exception:
            log.warning("Не удалось удалить сообщения суда", exc_info=True)


async def say(client, chat_id, text, reply_to=None):
    sender = getattr(client, "send_human_message", None) or client.send_message
    return await sender(
        chat_id, text, parse_mode="html", link_preview=False, reply_to=reply_to
    )


def role_line(trial, side):
    meta = SIDES[side]
    player = trial.players[side]
    cmd = "прокурор" if side == "prosecutor" else "адвокат"
    who = mention(player) if player is not None else f"свободно — <code>/суд {cmd}</code>"
    return f"{meta['icon']} <b>{meta['title'].capitalize()}:</b> {who}"


def _card(trial, recruiting, level):
    head = [
        "⚖️ <b>СУД ЧАТА</b>",
        "",
        "<b>ПОДСУДИМЫЙ</b>",
        f"👤 {mention(trial.accused)}",
        "",
        "🔴 <b>ОБВИНЕНИЕ</b>",
        f"ст. {esc(trial.number)} УК РФ — {esc(short_title(trial.case['title']))}",
        "",
        "📜 <b>ОБСТОЯТЕЛЬСТВА ДЕЛА</b>",
        f"<i>{esc(trial.circumstance)}</i>",
        "",
        f"🎲 Сложность дела: <b>{trial.dc}</b>",
        "",
        role_line(trial, "prosecutor"),
        role_line(trial, "lawyer"),
    ]
    if recruiting:
        head.append(f"⏳ Кто первый напишет, тот и займёт роль. Ждём {RECRUIT_SECONDS} сек.")
    else:
        head.append("🔒 Стороны определены")

    if trial.opening or trial.log:
        head += ["", "📋 <b>ПРОТОКОЛ ЗАСЕДАНИЯ</b>"]
        head += [f"<i>{esc(x)}</i>" for x in trial.opening]
        for turn in trial.log:
            head += ["", turn_text(trial, turn, level)]
    return "\n".join(head)


def card_text(trial, recruiting=True):
    """Карточка дела, она же протокол. Роли и ходы дописываются правкой
    сообщения, без новых. Если не влезает в сообщение, протокол ужимается."""
    for level in (0, 1, 2):
        text = _card(trial, recruiting, level)
        if len(text) <= MESSAGE_LIMIT:
            break
    return text


async def update_card(client, trial, recruiting=True):
    """Правит карточку; если не вышло, молча продолжаем (роли всё равно записаны)."""
    if trial.card_id is None:
        return
    try:
        await client.edit_message(
            trial.chat_id, trial.card_id, card_text(trial, recruiting),
            parse_mode="html", link_preview=False,
        )
    except Exception:
        log.warning("Не удалось обновить карточку дела", exc_info=True)


def final_text(trial, result):
    p_rolls, l_rolls = trial.rolls["prosecutor"], trial.rolls["lawyer"]
    lines = [
        "",
        f"📊 Удачных бросков: 🔴 <b>{result['prosecutor_wins']}</b> · 🔵 <b>{result['lawyer_wins']}</b>",
        "",
        f"🗳 <b>ГОЛОСА ПРИСЯЖНЫХ ({JURY_SIZE}):</b> виновен — "
        f"<b>{result['guilty_votes']}</b> · невиновен — <b>{result['innocent_votes']}</b>",
        f"<i>Особое мнение присяжного №{random.randint(1, JURY_SIZE)}: "
        f"«{esc(random.choice(L.JURY_NOTES))}»</i>",
    ]

    if result["tiebreak"] == "even":
        lines.append(f"<i>{esc(L.TIE_NOTE)}</i>")
    elif result["tiebreak"] in ("prosecutor", "lawyer"):
        who = "обвинения" if result["tiebreak"] == "prosecutor" else "защиты"
        lines.append(
            f"<i>Бросков поровну, поэтому присяжные сверили сумму очков. Она у {who}.</i>"
        )

    lines.append("")
    if result["guilty"]:
        lines.append(f"🔴 <b>ВИНОВЕН.</b> {esc(random.choice(L.VERDICT_GUILTY))}")
        margin = abs(result["score"])
        crits = sum(r.natural == 20 for r in p_rolls)
        severity = 0.2 + 0.2 * margin + 0.1 * crits
        soft = margin <= 1 and not crits
        lines.append(
            "⚖️ <b>НАКАЗАНИЕ:</b> "
            + roll_punishment(trial.case["sanctions"], severity, soft)
        )
    else:
        lines.append(f"🟢 <b>ОПРАВДАН.</b> {esc(random.choice(L.VERDICT_INNOCENT))}")

    return "\n".join(lines)


# ───────────── Ход заседания ─────────────

def floor_text(trial, side, rnd):
    """Короткое приглашение в свой ход. Удаляется, когда ход сыгран."""
    meta = SIDES[side]
    player = trial.players[side]
    pool = L.FLOOR_PROSECUTOR if side == "prosecutor" else L.FLOOR_LAWYER
    return "\n".join([
        f"⚖️ <b>РАУНД {rnd} из {ROUNDS}</b> · слово {meta['party']}",
        f"<i>{esc(random.choice(pool))}</i>",
        "",
        f"{meta['icon']} {mention(player)}, ваш ход: <code>/бросок ваш аргумент</code>",
        f"Аргумент от {ARG_MIN_LEN} символов даёт +{ARG_BONUS} к броску. "
        f"Можно начать с выкрика: <code>/бросок Objection! ...</code> "
        f"(у вас {TURN_SECONDS} сек.)",
    ])


async def wait_for_roll(trial, side):
    """(событие /бросок или None, время вышло?)"""
    if trial.players[side] is None:
        await asyncio.sleep(random.uniform(0.5, 1.5))
        return None, False

    trial.signal = asyncio.Event()
    trial.roll_event = None
    trial.roll_text = None
    trial.waiting = side
    try:
        await asyncio.wait_for(trial.signal.wait(), TURN_SECONDS)
        return trial.roll_event, False
    except asyncio.TimeoutError:
        return None, True
    finally:
        trial.waiting = None


def resolve_turn(trial, side, rnd, prev_roll, timed_out, raw_text=None):
    """Бросок и запись в протокол. Возвращает Roll."""
    player = trial.players[side]
    who = NPC_NAMES[side] if player is None else mention(player)

    forced_shout, text = ("", "") if timed_out else parse_roll_text(raw_text)
    forced_shout = forced_shout or None

    mods, note = [], ""
    bonus, refused = argument_bonus(trial, text)
    if bonus:
        mods.append(("аргумент", bonus))
    elif refused:
        note = ARG_NOTES[refused]
    crowd, _ = momentum(prev_roll)
    if crowd:
        mods.append(("зал", crowd))

    roll = roll_d20(trial.dc, sum(v for _, v in mods), disadvantage=timed_out)
    trial.rolls[side].append(roll)

    shout, lead, line = make_performance(
        trial, side, roll, rnd, prev=prev_roll,
        forced_shout=forced_shout, custom_line=text or None,
    )
    trial.log.append(Turn(
        rnd=rnd, side=side, who=who, roll=roll, shout=shout, lead=lead, line=line,
        jury=make_jury_reaction(trial, roll), mods=mods, note=note,
        judge=judge_reaction(shout, roll), timed_out=timed_out, custom=bool(text),
    ))
    return roll


async def run_trial(client, trial, reply_target):
    chat_id = trial.chat_id

    card = await say(client, chat_id, card_text(trial), reply_to=reply_target)
    if card is None:
        return
    trial.card_id = card.id

    trial.ready = asyncio.Event()
    trial.phase = "recruit"

    try:
        await asyncio.wait_for(trial.ready.wait(), RECRUIT_SECONDS)
    except asyncio.TimeoutError:
        pass

    trial.phase = "session"
    missing = [s for s in ("prosecutor", "lawyer") if trial.players[s] is None]

    if len(missing) == 2:
        await update_card(client, trial, recruiting=False)
        await say(client, chat_id, f"🚪 {random.choice(L.NO_SHOW)}", reply_to=card.id)
        return

    trial.opening = [f"🔔 {random.choice(L.OPENING)}"]
    if missing:
        trial.opening.append(
            f"🧑‍⚖️ На роль {SIDES[missing[0]]['role']} никто не вызвался. "
            f"Суд назначает дежурного, кубик за него бросит секретарь."
        )
    await update_card(client, trial, recruiting=False)

    turns = [(rnd, side) for rnd in range(1, ROUNDS + 1)
             for side in ("prosecutor", "lawyer")]

    reply_to = card.id
    prev = None

    for rnd, side in turns:
        trial.round = rnd

        if trial.players[side] is not None:
            ping = await say(client, chat_id, floor_text(trial, side, rnd), reply_to=reply_to)
            if ping is None:
                return
            track(trial, rnd, ping.id)

        roll_event, timed_out = await wait_for_roll(trial, side)
        raw_text = trial.roll_text if roll_event is not None else None
        prev = resolve_turn(trial, side, rnd, prev, timed_out, raw_text)
        if roll_event is not None:
            reply_to = roll_event.id

        await purge(client, trial, below=rnd + 1)
        await update_card(client, trial, recruiting=False)

    verdict = tally(trial.rolls["prosecutor"], trial.rolls["lawyer"])
    await say(
        client, chat_id,
        "🏛 <b>Присяжные удаляются для вынесения вердикта…</b>\n" + final_text(trial, verdict),
        reply_to=reply_to,
    )


# ───────────── Telegram ─────────────

def register_court(client):

    @client.on(events.NewMessage(
        pattern=r"^/суд(?:@\w+)?(?:\s+(@[A-Za-z0-9_]{5,32}))?\s*$"
    ))
    async def court_handler(event):
        if not event.is_group:
            return

        chat_id = event.chat_id

        if chat_id in TRIALS:
            await say(client, chat_id,
                      "⚖️ В зале уже идёт заседание. Новое дело начнётся, когда присяжные вернутся.",
                      reply_to=event.id)
            return

        trial = Trial(chat_id=chat_id)
        TRIALS[chat_id] = trial  # место занято сразу, до любых await

        try:
            username = event.pattern_match.group(1)
            reply_target = event.id

            if username:
                accused = await client.get_entity(username)
            else:
                reply = await event.get_reply_message()
                if not reply:
                    await say(client, chat_id,
                              "⚖️ Ответь на сообщение участника командой /суд "
                              "или используй /суд @username.",
                              reply_to=event.id)
                    return
                accused = await reply.get_sender()
                reply_target = reply.id

            if (
                not accused
                or getattr(accused, "bot", False)
                or getattr(accused, "deleted", False)
            ):
                await say(client, chat_id, "❌ Не удалось определить подсудимого.",
                          reply_to=event.id)
                return

            case, circumstance = pick_case(chat_id)
            trial.accused = accused
            trial.case = case
            trial.circumstance = circumstance
            trial.number = case["number"]
            trial.dc = random.randint(*DC_RANGE)

            await run_trial(client, trial, reply_target)

        except Exception:
            log.exception("Ошибка /суд")
            try:
                await say(client, chat_id,
                          "❌ Ошибка суда. Подробности в журнале ошибок.",
                          reply_to=event.id)
            except Exception:
                pass
        finally:
            if TRIALS.get(chat_id) is trial:
                TRIALS.pop(chat_id, None)

    @client.on(events.NewMessage(
        pattern=r"(?i)^/суд(?:@\w+)?\s+(прокурор|адвокат)\s*$"
    ))
    async def court_role_handler(event):
        if not event.is_group:
            return

        trial = TRIALS.get(event.chat_id)
        if trial is None or trial.phase != "recruit":
            return

        side = "prosecutor" if event.pattern_match.group(1).lower() == "прокурор" else "lawyer"
        user = await event.get_sender()
        if user is None:
            return

        # Дальше без await до записи роли: «кто первый» решает порядок обработки.
        if trial.phase != "recruit":
            return

        if trial.players[side] is not None:
            reply = await say(client, event.chat_id, f"🙅 {random.choice(L.ROLE_TAKEN)}",
                              reply_to=event.id)
            if reply is not None:
                track(trial, 1, reply.id)
            return

        if user.id == trial.accused.id:
            pool = L.PROSECUTOR_IS_ACCUSED if side == "prosecutor" else L.LAWYER_IS_ACCUSED
            reply = await say(client, event.chat_id, f"🙅 {random.choice(pool)}",
                              reply_to=event.id)
            if reply is not None:
                track(trial, 1, reply.id)
            return

        other = "lawyer" if side == "prosecutor" else "prosecutor"
        if trial.players[other] is not None and trial.players[other].id == user.id:
            reply = await say(client, event.chat_id, f"🙅 {random.choice(L.BOTH_ROLES)}",
                              reply_to=event.id)
            if reply is not None:
                track(trial, 1, reply.id)
            return

        trial.players[side] = user
        other = "lawyer" if side == "prosecutor" else "prosecutor"
        if trial.players[other] is not None:
            trial.ready.set()

        await update_card(client, trial, recruiting=True)

    @client.on(events.NewMessage(pattern=r"(?is)^/бросок(?:@\w+)?(?:\s+(.+?))?\s*$"))
    async def court_roll_handler(event):
        if not event.is_group:
            return

        trial = TRIALS.get(event.chat_id)
        if trial is None or trial.phase != "session":
            return

        player_ids = {
            p.id for p in trial.players.values() if p is not None
        }
        sender_id = event.sender_id

        if trial.waiting is None:
            # Ход уже зачтён или бот ещё объявляет очередь: молчим.
            return

        player = trial.players[trial.waiting]
        if player is None or sender_id != player.id:
            if sender_id in player_ids:
                reply = await say(client, event.chat_id,
                                  "🎲 Сейчас не ваша очередь. Судья делает вид, что ничего не заметил.",
                                  reply_to=event.id)
                if reply is not None:
                    track(trial, trial.round, reply.id)
            return

        trial.roll_event = event
        trial.roll_text = event.pattern_match.group(1) if event.pattern_match else None
        trial.waiting = None
        trial.signal.set()
