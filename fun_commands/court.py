"""Суд чата в духе Ace Attorney: четыре раунда, три стороны, 12 присяжных.

/суд (ответом на сообщение или /суд @username) — выбирается статья и
обстоятельство дела из court_cases.json. Отвечающий становится подсудимым,
роли прокурора и адвоката занимают командами /суд прокурор и /суд адвокат.
/бросок <текст> — единственная команда игры: бросок d20 в свой ход.

Заседание:
  1. Обвинение: прокурор → подсудимый (признать / отрицать / молчать) → адвокат.
  2. Проверка показаний: прокурор → случайное событие → подсудимый → адвокат.
  3. Перекрёстный допрос: вопрос адвоката → ответ подсудимого → событие → прокурор.
  4. Заключительные выступления: прокурор → адвокат → подсудимый (последнее слово).

Подсудимый говорит словами в /бросок: «признаю», «молчу», в втором раунде ещё
«подтверждаю» и «меняю <новые показания>». Любой другой текст — показания.
Остальное (тактика адвоката и прокурора) бот решает сам. Перед вердиктом бот
стирает всё заседание, кроме карточки дела; итог остаётся в вердикте и protocol.txt.

У каждого из 12 присяжных своя скрытая шкала отношения от -6 до +6. Выступления,
броски и события двигают её по таблицам из court_data.py; после четвёртого
раунда каждый голосует сам. Чистая логика (без Telegram) собрана в функциях
ниже, поэтому tools/court_sim.py гоняет тысячи заседаний без сети.

Генератор случайных чисел тут обычный (random): антиповторы из
internals.randomizer суду не нужны.
"""
import asyncio
import html
import io
import json
import random
import re
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from telethon import events

from administration.bot_logging import get_logger
from fun_commands import court_data as D
from fun_commands import court_lines as L

log = get_logger("court")

CASES_FILE = Path(__file__).with_name("court_cases.json")

ROUNDS = 4
RECRUIT_SECONDS = 90      # сколько ждём желающих на роли
TURN_SECONDS = 210        # сколько ждём /бросок в свой ход (3,5 минуты на текст)
QUESTION_SECONDS = 210    # сколько у адвоката на вопрос в перекрёстном допросе
VERDICT_PAUSE = 15        # пауза после последнего слова: ход успевают прочитать до очистки
JURY_SIZE = 12
CLEANUP = True            # удалять приглашения «ваш ход» после хода
DC_RANGE = (10, 13)       # сложность дела (СЛ) выбирается на всё заседание
MOD_CAP = 4               # предел суммарной поправки к броску
NPC_NAMES = {"prosecutor": "Дежурный прокурор", "lawyer": "Дежурный адвокат"}

ARG_MIN_LEN = 25          # короче — аргумент не даёт бонуса
ARG_MAX_LEN = 250         # длиннее — обрезается, чтобы сообщение хода оставалось читаемым
ARG_BONUS = 2             # бонус к броску за настоящий аргумент
PROTOCOL_NAME = "protocol.txt"

SIDES = {
    "prosecutor": {"icon": "🔴", "title": "ПРОКУРОР", "role": "прокурора", "party": "обвинению"},
    "lawyer": {"icon": "🔵", "title": "АДВОКАТ", "role": "адвоката", "party": "защите"},
    "defendant": {"icon": "🟡", "title": "ПОДСУДИМЫЙ", "role": "подсудимого", "party": "подсудимому"},
}
CAMP = {"prosecutor": "pros", "lawyer": "def", "defendant": "def"}

ROUND_TITLES = {
    1: "Предъявление обвинения",
    2: "Проверка показаний",
    3: "Перекрёстный допрос",
    4: "Заключительные выступления",
}

# Порядок заседания: (раунд, кто, шаг). Шаг: main — речь с броском, statement —
# показания подсудимого, question — вопрос адвоката, answer — ответ, last —
# последнее слово, event — случайное событие.
SCRIPT = [
    (1, "prosecutor", "main"),
    (1, "defendant", "statement"),
    (1, "lawyer", "main"),
    (2, "prosecutor", "main"),
    (2, "event", "event"),
    (2, "defendant", "statement"),
    (2, "lawyer", "main"),
    (3, "lawyer", "question"),
    (3, "defendant", "answer"),
    (3, "event", "event"),
    (3, "prosecutor", "main"),
    (4, "prosecutor", "main"),
    (4, "lawyer", "main"),
    (4, "defendant", "last"),
]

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
    dc: int = 0

    @property
    def kind(self):
        if self.natural == 20:
            return "crit_ok"
        if self.natural == 1:
            return "crit_fail"
        return "ok" if self.success else "fail"

    @property
    def band(self):
        """Пять исходов: крит. успех, успех, нейтрально (на грани), провал, крит. провал."""
        if self.natural == 20:
            return "crit_ok"
        if self.natural == 1:
            return "crit_fail"
        if not self.dc:
            return "ok" if self.success else "fail"
        diff = self.total - self.dc
        if diff >= 2:
            return "ok"
        if diff <= -2:
            return "fail"
        return "neutral"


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

    return Roll(rolls, natural, mod, total, success, disadvantage, dc)


def momentum(prev):
    """Зал реагирует на соперника: его провал вдохновляет (+2), блеск давит (-2)."""
    if prev is None:
        return 0, ""
    if prev.natural == 1:
        return 2, "соперник облажался, зал на вашей стороне"
    if prev.natural == 20:
        return -2, "соперник блеснул, зал ещё под впечатлением"
    return 0, ""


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


def span(seconds):
    """Время для людей: 45 сек., 2 мин., 3,5 мин."""
    if seconds < 60:
        return f"{int(seconds)} сек."
    minutes = f"{seconds / 60:g}".replace(".", ",")
    return f"{minutes} мин."


def esc(text):
    return html.escape(str(text))


def cut(text, limit):
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


ROLL_MARKS = {
    "crit_ok": "🌟 критический успех",
    "ok": "✅",
    "neutral": "➖ на грани",
    "fail": "❌",
    "crit_fail": "💀 критический провал",
}


def roll_mark(roll):
    return ROLL_MARKS[roll.band]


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


# ───────────── Состояние заседания ─────────────

@dataclass
class Juror:
    num: int
    kind: str
    gain: float = 1.0       # личная восприимчивость
    score: int = 0          # скрытое отношение, -6..+6
    start: int = 0
    last: int = 0           # знак последнего реального сдвига: что запомнилось

    def shift(self, delta, rng=random):
        """Сдвиг с пределом на одно событие, ослаблением у крайних значений
        и рамками шкалы. Возвращает фактический сдвиг."""
        delta = max(-D.MAX_STEP, min(D.MAX_STEP, int(delta)))
        if delta and self.score * delta > 0 and abs(self.score) >= D.SATURATION_FROM:
            delta = stoch_round(delta * D.SATURATION_FACTOR, rng)
        new = max(-D.SCALE, min(D.SCALE, self.score + delta))
        applied = new - self.score
        self.score = new
        if applied:
            self.last = 1 if applied > 0 else -1
        return applied


@dataclass
class Statement:
    rnd: int
    stance: str          # admit / deny / silent
    text: str
    kind: str            # initial, confirm, clarify, change, shift, retract, refusal


@dataclass
class Contradiction:
    kind: str            # change, shift, retract
    severity: int        # 1 или 2
    rnd: int
    explained: bool = False


@dataclass
class Impact:
    rnd: int
    actor: str
    kind: str
    moment: str
    per_type: dict
    total: int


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
    kind: str = ""           # вид действия (ключ court_data.ACTIONS и т.п.)
    tactic: str = ""         # что бот решил делать за сторону
    extra: list = field(default_factory=list)  # готовые HTML-строки под репликой
    step: str = ""


@dataclass
class EventNote:
    rnd: int
    event: dict
    hint: str = ""


@dataclass
class Trial:
    chat_id: int
    accused: object = None
    case: dict = None
    circumstance: str = ""
    number: str = ""
    case_no: str = ""
    dc: int = 11
    phase: str = "setup"          # setup → recruit → session
    players: dict = field(default_factory=lambda: {"prosecutor": None, "lawyer": None, "defendant": None})
    ready: object = None          # asyncio.Event: обе роли заняты
    cancelled: bool = False
    waiting: str = None           # чей сейчас бросок
    signal: object = None         # asyncio.Event: /бросок пришёл
    roll_event: object = None
    roll_text: str = None         # то, что игрок написал после /бросок
    used_lines: set = field(default_factory=set)
    used_args: set = field(default_factory=set)
    used_shouts: dict = field(default_factory=lambda: {"prosecutor": set(), "lawyer": set()})
    rolls: dict = field(default_factory=lambda: {"prosecutor": [], "lawyer": [], "defendant": []})
    log: list = field(default_factory=list)       # ходы и события для протокола
    opening: list = field(default_factory=list)   # вступительные строки заседания
    card_id: int = None
    round: int = 1
    tracked: dict = field(default_factory=dict)   # раунд -> [id сообщений бота]
    trash: list = field(default_factory=list)     # id всего, что уйдёт перед вердиктом
    # механика четырёх раундов
    jury: list = field(default_factory=list)
    statements: list = field(default_factory=list)
    contradictions: list = field(default_factory=list)
    flags: set = field(default_factory=set)       # remorse, rude, mitigating, evidence_pro...
    pending: dict = field(default_factory=lambda: {"prosecutor": [], "lawyer": [], "defendant": []})
    counts: dict = field(default_factory=dict)    # (сторона, вид) -> сколько раз действовало
    applied: set = field(default_factory=set)     # ключи уже начисленного влияния
    impacts: list = field(default_factory=list)
    events_seen: list = field(default_factory=list)
    seq: list = field(default_factory=list)       # [(лагерь, Roll)] в порядке бросков
    def_last: dict = None                         # что сделал подсудимый в последний раз
    departed: set = field(default_factory=set)


TRIALS = {}


def new_case_no(now=None):
    now = now or datetime.now()
    return now.strftime("%y%m%d-%H%M")


# ───────────── Присяжные ─────────────

def stoch_round(x, rng=random):
    """Округление, сохраняющее среднее: 0.5 — это «+1 в половине случаев»."""
    sign = 1 if x >= 0 else -1
    x = abs(x)
    base = int(x)
    return sign * (base + (1 if rng.random() < x - base else 0))


def make_jury(rng=random):
    """12 присяжных: по двое каждого типа, у каждого своя восприимчивость.
    Старт около нуля, перекос всего состава не больше START_BALANCE."""
    kinds = [k for k in D.TYPE_ORDER for _ in range(D.JURY_PER_TYPE)]
    rng.shuffle(kinds)
    jury = [
        Juror(num=i + 1, kind=kind, gain=rng.choice(D.GAINS),
              score=rng.choice(D.START_SCORES))
        for i, kind in enumerate(kinds)
    ]
    while abs(sum(j.score for j in jury)) > D.START_BALANCE:
        sign = 1 if sum(j.score for j in jury) > 0 else -1
        rng.choice([j for j in jury if j.score * sign > 0]).score -= sign
    for j in jury:
        j.start = j.score
    return jury


def effect_table(kind, band):
    """Таблица влияния выступления на шесть типов присяжных при данном исходе."""
    spec = D.ACTIONS[kind]
    if band in ("crit_ok", "ok", "neutral"):
        base, sign = spec["good"], spec["dir"]
    else:
        base, sign = spec["bad"], -spec["dir"]
    k = sign * D.BAND_FACTOR[band] * D.SIDE_POWER[spec["side"]]
    return tuple(k * x for x in base)


def moment_text(kind, band):
    pair = D.MOMENTS.get(kind)
    if pair is None:
        return D.FIXED_MOMENTS.get(kind, "")
    if band in ("crit_ok", "ok"):
        return pair[0]
    if band in ("fail", "crit_fail"):
        return pair[1]
    return ""


def jury_apply(trial, table, rnd, actor, kind, moment="", rng=random,
               fatigue=None, key=None, scale=1.0, juror_filter=None):
    """Начисляет влияние присяжным. key защищает от повторного начисления за
    одно и то же действие; fatigue ослабляет одинаковые действия подряд."""
    if key is not None:
        if key in trial.applied:
            return None
        trial.applied.add(key)

    mult = scale
    if fatigue is not None:
        n = trial.counts.get(fatigue, 0)
        trial.counts[fatigue] = n + 1
        mult *= D.FATIGUE[min(n, len(D.FATIGUE) - 1)]

    per_type = {t: 0 for t in D.TYPE_ORDER}
    total = 0
    for juror in trial.jury:
        if juror_filter is not None and not juror_filter(juror):
            continue
        raw = table[D.TYPE_ORDER.index(juror.kind)] * juror.gain * mult
        applied = juror.shift(stoch_round(raw, rng), rng)
        per_type[juror.kind] += applied
        total += applied

    impact = Impact(rnd, actor, kind, moment, per_type, total)
    trial.impacts.append(impact)
    return impact


# ───────────── Показания и противоречия ─────────────

DEFENDANT_WORDS = {
    "признаю": "admit",
    "молчу": "silent",
    "подтверждаю": "confirm",
    "меняю": "change",
}


def parse_defendant(raw):
    """(действие, текст). Действия: admit, silent, confirm, change, testify.
    Первое слово «признаю» / «молчу» / «подтверждаю» / «меняю» — выбор;
    любой другой текст (или пустой) — показания с отрицанием вины."""
    text = clean_argument(raw)
    if not text:
        return "testify", ""
    first, _, rest = text.partition(" ")
    act = DEFENDANT_WORDS.get(first.strip(".,!?:;—-…«»\"").lower())
    if act is None:
        return "testify", text
    return act, rest.strip(" ,.:;—-")


def effective_stance(trial):
    """Позиция подсудимого сейчас: последняя не молчаливая; молчание её не меняет."""
    for st in reversed(trial.statements):
        if st.stance != "silent":
            return st.stance
    return "silent"


def unexplained(trial):
    return [c for c in trial.contradictions if not c.explained]


def explain_worst(trial):
    """Объясняет самое тяжёлое неразъяснённое расхождение. True, если нашлось."""
    open_ = unexplained(trial)
    if not open_:
        return False
    max(open_, key=lambda c: c.severity).explained = True
    return True


def classify_statement(trial, stance, body, declared):
    """(вид, тяжесть). Бот не разбирает смысл слов, это дело игроков. Расхождением
    считаются только явные действия: «меняю» (change), отрицание → признание
    (shift), отказ от признания (retract). Остальное: первые показания (initial),
    подтверждение (confirm), другие слова той же позиции (clarify), отказ (refusal)."""
    if stance == "silent":
        return "refusal", 0
    prev = [s for s in trial.statements if s.stance != "silent"]
    if not prev:
        return "initial", 0
    last = prev[-1]
    if last.stance == "admit" and stance == "deny":
        return "retract", 2
    if last.stance == "deny" and stance == "admit":
        return "shift", 1
    if stance == "admit" or declared == "confirm":
        return "confirm", 0
    if declared == "change":
        return "change", 1
    return ("clarify" if body else "confirm"), 0


# ───────────── Тактика и поправки к броску ─────────────

def opposing_recent(trial, camp, window=1):
    for c, roll in reversed(trial.seq[-window:]):
        if c != camp:
            return roll
    return None


def prosecutor_kind(trial, rnd):
    if rnd == 1:
        return "accusation"
    if rnd == 2:
        return {"deny": "probe", "silent": "evidence_review",
                "admit": "press_confession"}[effective_stance(trial)]
    if rnd == 3:
        return "expose" if unexplained(trial) else "cross_review"
    return "closing_pros"


def lawyer_kind(trial, rnd):
    if rnd >= 4:
        return "closing_def"
    if unexplained(trial):
        return "explain"
    last = trial.def_last
    if last is None:
        return "weakness"
    if last["act"] == "admit":
        return "mitigate"
    if last["act"] == "testify":
        if last["band"] in ("crit_ok", "ok"):
            return "amplify"
        if last["band"] in ("fail", "crit_fail"):
            return "rehabilitate"
    return "weakness"


def pick_kind(trial, side, rnd):
    return prosecutor_kind(trial, rnd) if side == "prosecutor" else lawyer_kind(trial, rnd)


def build_mods(trial, side, kind, text="", prev=None):
    """([(название, значение)], пояснение). Поправки: аргумент, зал, тактика,
    противоречия, поправки событий. Сумма не выходит за ±MOD_CAP."""
    mods, note = [], ""
    bonus, refused = argument_bonus(trial, text)
    if bonus:
        mods.append(("аргумент", bonus))
    elif refused:
        note = ARG_NOTES[refused]

    if prev is None:
        prev = opposing_recent(trial, CAMP[side], 1)
    crowd, _ = momentum(prev)
    if crowd:
        mods.append(("зал", crowd))

    if kind in D.KIND_MODS:
        mods.append(D.KIND_MODS[kind])
    if kind == "probe" and trial.def_last and trial.def_last["act"] == "testify":
        if trial.def_last["band"] in ("crit_ok", "ok"):
            mods.append(("показания были убедительны", -1))
        elif trial.def_last["band"] in ("fail", "crit_fail"):
            mods.append(("показания были слабы", 1))
    if kind in ("expose", "cross_review", "closing_pros"):
        n = min(2, sum(c.severity for c in unexplained(trial)))
        if n:
            mods.append(("противоречия", n))
    if kind == "explain" and any(c.severity >= 2 for c in unexplained(trial)):
        mods.append(("тяжёлое противоречие", -1))

    mods += trial.pending[side]
    trial.pending[side] = []

    total = sum(v for _, v in mods)
    if abs(total) > MOD_CAP:
        capped = MOD_CAP if total > 0 else -MOD_CAP
        mods.append(("предел", capped - total))
    return mods, note


def do_roll(trial, side, rnd, kind, text="", step="main", timed_out=False,
            prev=None, rng=random):
    """Бросок d20 и начисление влияния присяжным. Одно действие — одно
    начисление (ключ раунд/сторона/шаг). Возвращает (roll, mods, note)."""
    mods, note = build_mods(trial, side, kind, text, prev)
    roll = roll_d20(trial.dc, sum(v for _, v in mods), disadvantage=timed_out, rng=rng)
    trial.rolls[side].append(roll)
    jury_apply(
        trial, effect_table(kind, roll.band), rnd, side, kind,
        moment=moment_text(kind, roll.band), rng=rng,
        fatigue=(side, kind), key=("roll", rnd, side, step),
    )
    trial.seq.append((CAMP[side], roll))
    after_roll(trial, side, kind, roll)
    return roll, mods, note


def after_roll(trial, side, kind, roll):
    """Механические последствия броска, кроме сдвига присяжных."""
    good = roll.band in ("crit_ok", "ok")
    if side == "lawyer" and kind in ("explain", "closing_def"):
        if roll.band == "crit_ok" and kind == "explain":
            for c in trial.contradictions:
                c.explained = True
        elif good:
            explain_worst(trial)
        elif roll.band == "neutral" and kind == "explain":
            open_ = unexplained(trial)
            if open_:
                worst = max(open_, key=lambda c: c.severity)
                if worst.severity > 1:
                    worst.severity -= 1
    if side == "lawyer" and kind == "mitigate" and good:
        trial.flags.add("mitigating")
    if side == "defendant" and kind == "repentance" and good:
        trial.flags.add("remorse")


# ───────────── Выкрики и реплики ─────────────

def contextual_shout(side, roll, rnd, prev):
    """Выкрик по ситуации, если он есть. None — выберем случайный."""
    if roll.kind == "crit_ok":
        return "Take that!"
    if prev is not None and prev.success:
        return "Objection!"
    if prev is not None and prev.natural == 1 and roll.success:
        return "Shut up!"
    if rnd == ROUNDS and roll.success:
        return "Eureka!"
    if side == "prosecutor" and rnd == 1:
        return "Hold it!"
    if prev is not None and roll.success:
        return "Gotcha!"
    return None


def make_performance(trial, side, roll, rnd=2, rng=random,
                     prev=None, custom_line=None):
    """(выкрик, вступление, реплика) под исход броска и номер раунда.
    custom_line — аргумент игрока вместо реплики бота."""
    outcome = "ok" if roll.success else "fail"
    # Протестовать можно только против удачного хода соперника.
    usable = [s for s in L.SHOUTS
              if s != "Objection!" and eligible_lines(s, side, outcome, rnd)]
    wanted = contextual_shout(side, roll, rnd, prev)

    # Objection! — правило, а не украшение: повторяется сколько угодно раз.
    if wanted == "Objection!" or (wanted in usable and wanted not in trial.used_shouts[side]):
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
    key = "neutral" if roll.band == "neutral" else roll.kind
    header = rng.choice(L.JURY_HEADERS[key])
    text = pick_unused(L.JURY_REACTIONS[key], trial.used_lines, rng)
    return header, text


# ───────────── Ходы сторон ─────────────

def resolve_turn(trial, side, rnd, prev_roll=None, timed_out=False, raw_text=None,
                 kind=None, step="main", rng=random):
    """Речь прокурора или адвоката: бросок, влияние на присяжных и запись в
    протокол. Тактику (kind) бот выбирает сам. Возвращает Roll."""
    player = trial.players[side]
    who = NPC_NAMES[side] if player is None else mention(player)
    text = "" if timed_out else clean_argument(raw_text)
    kind = kind or pick_kind(trial, side, rnd)

    roll, mods, note = do_roll(trial, side, rnd, kind, text, step, timed_out,
                               prev=prev_roll, rng=rng)
    shout_prev = prev_roll if prev_roll is not None else opposing_recent(trial, CAMP[side], 2)
    shout, lead, line = make_performance(
        trial, side, roll, rnd, rng, prev=shout_prev, custom_line=text or None,
    )
    tactic = rng.choice(L.TACTIC_NOTES[kind]) if kind in L.TACTIC_NOTES else ""
    trial.log.append(Turn(
        rnd=rnd, side=side, who=who, roll=roll, shout=shout, lead=lead, line=line,
        jury=make_jury_reaction(trial, roll, rng), mods=mods, note=note,
        judge=judge_reaction(shout, roll, rng), timed_out=timed_out,
        custom=bool(text), kind=kind, tactic=tactic, step=step,
    ))
    return roll


def question_turn(trial, rnd, raw_text=None, timed_out=False, rng=random):
    """Вопрос адвоката на перекрёстном допросе. Без броска. Содержательный
    собственный вопрос даёт подсудимому +1 к ответу (он готов к вопросу)."""
    player = trial.players["lawyer"]
    who = NPC_NAMES["lawyer"] if player is None else mention(player)
    text = "" if timed_out else clean_argument(raw_text)
    if text:
        question = text if text.endswith("?") else text.rstrip(".!") + "?"
        bonus, _ = argument_bonus(trial, text)
        if bonus:
            trial.pending["defendant"].append(("вопрос защиты", 1))
    else:
        question = pick_unused(L.CROSS_QUESTIONS, trial.used_lines, rng)
    trial.log.append(Turn(
        rnd=rnd, side="lawyer", who=who, roll=None, shout="", lead="",
        line=question, jury=None, timed_out=timed_out, custom=bool(text),
        kind="question", step="question",
        extra=[f"🧑‍⚖️ <i>{esc(rng.choice(L.CROSS_ANNOUNCE))}</i>"],
    ))
    return question


def defendant_turn(trial, rnd, step="statement", raw_text=None, timed_out=False,
                   absent=False, rng=random):
    """Слово подсудимого: признание, показания или молчание. Фиксирует показание,
    ищет расхождения с прежними словами, бросает d20 (если он выступает) и
    двигает присяжных. Тайм-аут и уход из зала — молчание, а не признание."""
    who = mention(trial.accused)
    prior = effective_stance(trial)

    if timed_out or absent:
        act, body = "silent", ""
    else:
        act, body = parse_defendant(raw_text)

    declared = None
    if act == "confirm":
        declared = "confirm"
        act = {"admit": "admit", "deny": "testify"}.get(prior, "silent")
    elif act == "change":
        declared = "change"
        act = "testify"
    stance = {"admit": "admit", "testify": "deny", "silent": "silent"}[act]

    kind_c, severity = classify_statement(trial, stance, body, declared)
    trial.statements.append(Statement(rnd, stance, body, kind_c))

    turn = Turn(rnd=rnd, side="defendant", who=who, roll=None, shout="", lead="",
                line="", jury=None, timed_out=timed_out, step=step, custom=bool(body))
    trial.log.append(turn)

    if stance == "silent":
        if absent:
            pool = L.DEFENDANT_LINES["silent_absent"]
        elif timed_out:
            pool = L.DEFENDANT_LINES["silent_timeout"]
        elif step == "last":
            pool = L.DEFENDANT_LINES["silent_last"]
        else:
            pool = L.DEFENDANT_LINES["silent"]
        turn.kind = "silent"
        turn.line = rng.choice(pool)
        turn.custom = False
        trial.def_last = {"act": "admit" if prior == "admit" else "silent", "band": None}
        return turn

    if severity:
        trial.contradictions.append(Contradiction(kind_c, severity, rnd))
        turn.extra.append(f"⚠️ <i>{esc(L.CONTRADICTION_NOTES[kind_c])}</i>")
        jury_apply(trial, D.FIXED_EFFECTS["noticed"], rnd, "defendant", "noticed",
                   moment=D.FIXED_MOMENTS["noticed"], rng=rng, scale=severity,
                   key=("noticed", rnd, step), fatigue=("defendant", "noticed"))
    elif kind_c == "clarify" and step != "last":
        turn.extra.append("ℹ️ <i>Уточнение прежних показаний, а не противоречие.</i>")

    if stance == "admit":
        trial.flags.add("admitted")
        if prior == "admit":
            jury_apply(trial, D.FIXED_EFFECTS["admission"], rnd, "defendant", "admission",
                       moment="", rng=rng, scale=D.REPEAT_ADMISSION,
                       fatigue=("defendant", "admission"), key=("admit", rnd, step))
            pool = L.DEFENDANT_LINES["admit"]
        else:
            fixed = "late_admission" if prior == "deny" else "admission"
            jury_apply(trial, D.FIXED_EFFECTS[fixed], rnd, "defendant", fixed,
                       moment=D.FIXED_MOMENTS[fixed], rng=rng,
                       fatigue=("defendant", "admission"), key=("admit", rnd, step))
            pool = L.DEFENDANT_LINES["late_admit" if prior == "deny" else "admit"]
        turn.kind = "admission"
        trial.def_last = {"act": "admit", "band": None}
        base = rng.choice(pool)
        turn.line = f"Признаю вину. {body}" if body else base
        if step != "last":
            return turn
        kind = "repentance"
    else:
        kind = {"statement": "testimony", "answer": "answer", "last": "last_word"}[step]
        base = None

    roll, mods, note = do_roll(trial, "defendant", rnd, kind, body if stance == "deny" else "",
                               step, rng=rng)
    outcome = "ok" if roll.success else "fail"
    if stance == "deny":
        if declared == "change" and not body:
            pool = L.DEFENDANT_LINES["change"]
        else:
            key = {"testimony": "testimony", "answer": "answer", "last_word": "last"}[kind]
            pool = L.DEFENDANT_LINES[key][outcome]
        if body:
            turn.line = f"Меняю показания: {body}" if declared == "change" else body
        elif declared == "confirm":
            turn.line = "Подтверждаю свои прежние показания."
        else:
            turn.line = pick_unused(pool, trial.used_lines, rng)
        trial.def_last = {"act": "testify", "band": roll.band}
    else:
        if not body:
            turn.line = pick_unused(L.DEFENDANT_LINES["repentance"][outcome],
                                    trial.used_lines, rng)
        trial.def_last = {"act": "admit", "band": roll.band}
    turn.kind = kind
    turn.roll, turn.mods, turn.note = roll, mods, note
    turn.lead = rng.choice(L.LEAD_INS[("defendant", outcome)])
    turn.jury = make_jury_reaction(trial, roll, rng)
    return turn


# ───────────── Случайные события ─────────────

def event_allowed(ev, trial, rnd):
    when = ev.get("when", {})
    if ev["id"] in trial.events_seen or rnd not in when.get("rounds", (2, 3)):
        return False
    stance = effective_stance(trial)
    if "stance" in when and stance not in when["stance"]:
        return False
    if stance in when.get("not_stance", ()):
        return False
    if when.get("spoke") and not any(s.stance == "deny" for s in trial.statements):
        return False
    if len(unexplained(trial)) < when.get("contradictions", 0):
        return False
    if any(f not in trial.flags for f in when.get("flags", ())):
        return False
    if any(f in trial.flags for f in when.get("no_flags", ())):
        return False
    if "circ_any" in when and not any(w in trial.circumstance.lower() for w in when["circ_any"]):
        return False
    return True


def _tilt(ev):
    total = sum(ev["jury"])
    return (total > 0) - (total < 0)


def pick_event(trial, rnd, rng=random, events=None):
    """Случайное подходящее событие. Категория и «сторона» второго события
    реже повторяют первое: два одинаково односторонних подряд бывают редко."""
    pool = [e for e in (D.EVENTS if events is None else events)
            if event_allowed(e, trial, rnd)]
    if not pool:
        return None
    last = next((e for e in D.EVENTS if trial.events_seen and e["id"] == trial.events_seen[-1]), None)
    weights = []
    for e in pool:
        w = 1.0
        if last is not None:
            if e["cat"] == last["cat"]:
                w *= 0.4
            if _tilt(e) and _tilt(e) == _tilt(last):
                w *= 0.6
        weights.append(w)
    return rng.choices(pool, weights=weights, k=1)[0]


def event_hint(ev, extra=()):
    parts = []
    for side, value in ev.get("next", {}).items():
        parts.append(f"следующий бросок {D.SIDE_NAMES_GENITIVE[side]} {value:+d}".replace("-", "−"))
    parts += list(extra)
    return "; ".join(parts)


def apply_event(trial, ev, rnd, rng=random):
    """Применяет событие: влияние на присяжных, поправки к броскам, отметки дела."""
    trial.events_seen.append(ev["id"])
    extra = []
    for side, value in ev.get("next", {}).items():
        trial.pending[side].append((ev["title"].lower(), value))
    trial.flags.update(ev.get("flags", ()))

    jury_apply(trial, ev["jury"], rnd, "event", "event:" + ev["id"],
               moment=f"Событие заседания: {ev['title'].lower()}.", rng=rng,
               key=("event", rnd))

    fx = ev.get("fx")
    if fx == "drift":
        per_type = {t: 0 for t in D.TYPE_ORDER}
        total = 0
        for j in trial.jury:
            if abs(j.score) >= 2:
                step = -1 if j.score > 0 else 1
                j.score += step
                per_type[j.kind] += step
                total += step
        trial.impacts.append(Impact(rnd, "event", "event:" + ev["id"], "", per_type, total))
        extra.append("крайние мнения присяжных смягчились")
    elif fx == "reset_momentum":
        trial.seq.clear()
        extra.append("зал забыл прошлые выкрики")
    elif fx == "explain_one" and explain_worst(trial):
        extra.append("одно из расхождений получило объяснение")

    note = EventNote(rnd, ev, event_hint(ev, extra))
    trial.log.append(note)
    return note


def do_event(trial, rnd, rng=random, events=None):
    ev = pick_event(trial, rnd, rng, events)
    return apply_event(trial, ev, rnd, rng) if ev else None


# ───────────── Голосование и вердикт ─────────────

def type_bias(kind, trial):
    """Лёгкий наклон неопределившегося присяжного: -1, 0 или +1. Определяется
    ходом заседания, а не только типом, поэтому в разных делах он разный."""
    if kind == "accusatory":
        return 1
    if kind == "sympathetic":
        return -1
    if kind == "skeptic":
        if unexplained(trial):
            return 1
        return -1 if trial.contradictions else 0
    if kind == "legalist":
        score = ("evidence_pro" in trial.flags) - ("evidence_def" in trial.flags)
        score += "admitted" in trial.flags and effective_stance(trial) == "admit"
        return (score > 0) - (score < 0)
    if kind == "empath":
        if "remorse" in trial.flags:
            return -1
        return 1 if "rude" in trial.flags else 0
    return 0


def undecided_vote(juror, trial, rng=random):
    """Голос присяжного из зоны -1..+1: положение на шкале, наклон по типу и
    то, что запомнилось последним. Никогда не детерминирован."""
    p = 0.5 + 0.12 * juror.score + 0.07 * type_bias(juror.kind, trial) + 0.06 * juror.last
    return rng.random() < max(0.2, min(0.8, p))


def deliberate(trial, rng=random):
    """Индивидуальное голосование. Равенство голосов решает общее мнение:
    сумма шкал; при нуле действует презумпция невиновности."""
    votes = []
    for j in trial.jury:
        if j.score >= D.VOTE_GUILTY:
            votes.append((j, True, False))
        elif j.score <= D.VOTE_INNOCENT:
            votes.append((j, False, False))
        else:
            votes.append((j, undecided_vote(j, trial, rng), True))
    guilty = sum(v for _, v, _ in votes)
    innocent = len(votes) - guilty
    unsure = [v for _, v, und in votes if und]
    tiebreak = None

    if guilty == innocent:
        total = sum(j.score for j in trial.jury)
        verdict = total > 0
        tiebreak = "opinion" if total != 0 else "presumption"
    else:
        verdict = guilty > innocent

    return {
        "votes": votes,
        "guilty_votes": guilty,
        "innocent_votes": innocent,
        "undecided": len(unsure),
        "undecided_guilty": sum(unsure),
        "tiebreak": tiebreak,
        "guilty": verdict,
        "margin": abs(guilty - innocent),
    }


def key_moments(trial, limit=4):
    """Самые влиятельные эпизоды заседания в хронологическом порядке."""
    ranked = [(abs(i.total), -n, i) for n, i in enumerate(trial.impacts) if i.moment and i.total]
    top = sorted(ranked, reverse=True)[:limit]
    chosen = sorted((i for _, _, i in top), key=lambda i: trial.impacts.index(i))
    seen, result = set(), []
    for i in chosen:
        if i.moment not in seen:
            seen.add(i.moment)
            result.append(i.moment)
    return result


# ───────────── Сообщения ─────────────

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


def turn_text(trial, turn):
    """Сообщение о ходе: кто говорит, аргумент, бросок."""
    meta = SIDES[turn.side]
    lines = [
        f"{meta['icon']} <b>{meta['title']}</b> {turn.who} · раунд {turn.rnd} из {ROUNDS}"
    ]
    if turn.tactic:
        lines.append(f"<i>🎯 {esc(turn.tactic)}</i>")
    if turn.timed_out and turn.roll is not None:
        lines.append("<i>Время вышло: кубик бросил секретарь, с помехой.</i>")
    if turn.lead:
        lines.append(f"<i>{esc(turn.lead)}</i>")
    lines.append("")
    if turn.shout:
        lines.append(f"<b>«{esc(turn.shout.upper())}»</b> {esc(turn.line)}")
    elif turn.kind == "question":
        lines.append(f"❓ <b>{esc(turn.line)}</b>")
    elif turn.kind in ("silent", "admission"):
        lines.append(f"<i>{esc(turn.line)}</i>" if turn.kind == "silent" else esc(turn.line))
    else:
        lines.append(f"«{esc(turn.line)}»" if turn.side == "defendant" else esc(turn.line))
    if turn.judge:
        lines.append(f"🧑‍⚖️ <i>{esc(turn.judge)}</i>")
    lines += turn.extra
    if turn.roll is not None:
        lines += ["", turn_math(turn, trial.dc)]
        header, text = turn.jury
        jury = f"🪑 <b>{esc(header)}</b>"
        if turn.roll.kind in ("crit_ok", "crit_fail"):
            jury += f" {esc(text)}"
        lines.append(jury)
    return "\n".join(lines)


def event_text(note):
    ev = note.event
    lines = [
        f"🎭 <b>СОБЫТИЕ · {esc(D.CATEGORIES[ev['cat']].upper())}</b>",
        f"<b>{esc(ev['title'])}</b>",
        esc(ev["text"]),
    ]
    if note.hint:
        lines.append(f"<i>({esc(note.hint)})</i>")
    return "\n".join(lines)


def render_item(trial, item):
    return event_text(item) if isinstance(item, EventNote) else turn_text(trial, item)


def role_line(trial, side):
    meta = SIDES[side]
    player = trial.players[side]
    cmd = "прокурор" if side == "prosecutor" else "адвокат"
    who = mention(player) if player is not None else f"свободно — <code>/суд {cmd}</code>"
    return f"{meta['icon']} <b>{meta['title'].capitalize()}:</b> {who}"


def card_text(trial, recruiting=True):
    """Карточка дела: статья, обстоятельства, стороны. Правится без новых сообщений."""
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

    if trial.opening:
        head.append("")
        head += [f"<i>{esc(x)}</i>" for x in trial.opening]
    return "\n".join(head)


def plain(text):
    """HTML-разметка сообщения → обычный текст для файла."""
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def stats_text(trial, result):
    """Подробная статистика для протокола: видна только после суда."""
    lines = ["СТАТИСТИКА СОВЕЩАНИЯ", "",
             "Присяжные (старт → итог, голос):"]
    for j, vote, undecided in sorted(result["votes"], key=lambda x: x[0].num):
        title = D.JUROR_TYPES[j.kind]["title"]
        how = "колебался" if undecided else "уверенно"
        lines.append(
            f"  №{j.num:>2} {title:<16} {j.start:+d} → {j.score:+d}  "
            f"{'виновен' if vote else 'невиновен'} ({how})".replace("-", "−")
        )
    lines += ["", "Влияние событий и выступлений (сумма сдвигов по присяжным):"]
    for i in trial.impacts:
        if not i.total and not any(i.per_type.values()):
            continue
        who = {"prosecutor": "прокурор", "lawyer": "адвокат", "defendant": "подсудимый",
               "event": "событие"}[i.actor]
        by_type = ", ".join(
            f"{D.JUROR_TYPES[t]['title'][:5]}. {v:+d}" for t, v in i.per_type.items() if v
        )
        lines.append(f"  р.{i.rnd} {who}: {i.kind} → {i.total:+d} ({by_type or 'без сдвига'})")
    if trial.contradictions:
        lines += ["", "Противоречия:"]
        for c in trial.contradictions:
            lines.append(
                f"  р.{c.rnd} {c.kind}, тяжесть {c.severity}: "
                f"{'объяснено' if c.explained else 'не объяснено'}"
            )
    lines += ["", "Показания:"]
    for s in trial.statements:
        lines.append(f"  р.{s.rnd} {s.stance} / {s.kind}" + (f": {s.text}" if s.text else ""))
    return "\n".join(lines)


def protocol_text(trial, verdict, result=None):
    """Протокол заседания целиком: дело, все ходы, вердикт и статистика."""
    parts = ["ПРОТОКОЛ ЗАСЕДАНИЯ", plain(card_text(trial, recruiting=False))]
    parts += [plain(render_item(trial, item)) for item in trial.log]
    parts.append("ВЕРДИКТ\n" + plain(verdict).strip())
    if result is not None:
        parts.append(stats_text(trial, result))
    return ("\n\n" + "─" * 30 + "\n\n").join(parts) + "\n"


def final_text(trial, result, rng=random):
    """Итоговая карточка. Должна помещаться в подпись файла (1024 символа)."""
    p, lw = trial.players["prosecutor"], trial.players["lawyer"]
    head = [
        "⚖️ <b>ИТОГИ СУДЕБНОГО РАЗБИРАТЕЛЬСТВА</b>",
        f"Дело № {esc(trial.case_no)} · ст. {esc(trial.number)} УК РФ",
        f"👤 Подсудимый: {mention(trial.accused)}",
        f"🔴 Прокурор: {mention(p) if p is not None else NPC_NAMES['prosecutor']}",
        f"🔵 Адвокат: {mention(lw) if lw is not None else NPC_NAMES['lawyer']}",
        "",
        f"🔴 Обвинительный приговор: <b>{result['guilty_votes']}</b>",
        f"🟢 Оправдательный приговор: <b>{result['innocent_votes']}</b>",
    ]
    if result["undecided"]:
        head.append(
            f"🤔 Колебались и решили на совещании: {result['undecided']} "
            f"(за обвинение {result['undecided_guilty']})"
        )
    if result["tiebreak"] == "opinion":
        head.append("<i>Голоса разделились поровну: решило общее мнение присяжных.</i>")
    elif result["tiebreak"] == "presumption":
        head.append("<i>Голоса разделились поровну и без перевеса: действует презумпция невиновности.</i>")

    tail = [""]
    if result["guilty"]:
        pros = trial.rolls["prosecutor"]
        crits = sum(r.natural == 20 for r in pros)
        mitigating = bool(trial.flags & {"mitigating", "remorse"})
        severity = 0.3 + 0.05 * result["margin"] + 0.08 * crits - (0.15 if mitigating else 0)
        soft = result["margin"] <= 2 or mitigating
        tail.append(f"🔴 <b>ВИНОВЕН.</b> {esc(rng.choice(L.VERDICT_GUILTY))}")
        tail.append(
            "⚖️ <b>НАКАЗАНИЕ:</b> "
            + roll_punishment(trial.case["sanctions"], max(0.0, min(1.0, severity)), soft, rng)
        )
        if mitigating:
            tail.append("<i>Суд учёл смягчающие обстоятельства.</i>")
    else:
        tail.append(f"🟢 <b>ОПРАВДАН.</b> {esc(rng.choice(L.VERDICT_INNOCENT))}")

    moments = key_moments(trial, 4)
    while True:
        mid = (["", "<b>КЛЮЧЕВЫЕ МОМЕНТЫ:</b>"] + [f"— {esc(m)}" for m in moments]) if moments else []
        text = "\n".join(head + mid + tail)
        if len(plain(text)) <= 1000 or not moments:
            return text
        moments = moments[:-1]


async def send_verdict(client, trial, verdict, reply_to, result=None):
    """Вердикт с протоколом в .txt. Файл не ушёл — вердикт идёт обычным сообщением."""
    document = io.BytesIO(protocol_text(trial, verdict, result).encode("utf-8-sig"))
    document.name = PROTOCOL_NAME
    try:
        await client.send_file(
            trial.chat_id, document, caption=verdict, parse_mode="html",
            force_document=True, reply_to=reply_to,
        )
    except Exception:
        log.warning("Не удалось отправить протокол файлом", exc_info=True)
        await say(client, trial.chat_id, verdict, reply_to=reply_to)


# ───────────── Запуск заседания без Telegram ─────────────

def init_session(trial, rng=random):
    """Присяжные и номер дела. Вызывается, когда стороны определены."""
    trial.jury = make_jury(rng)
    trial.case_no = trial.case_no or new_case_no()


def new_trial(rng=random, chat_id=0, accused=None, prosecutor=None, lawyer=None):
    """Готовое заседание для тестов и симуляций (без Telegram)."""
    trial = Trial(chat_id=chat_id)
    trial.case, trial.circumstance = pick_case(chat_id, rng)
    trial.number = trial.case["number"]
    trial.dc = rng.randint(*DC_RANGE)
    trial.accused = accused or SimpleNamespace(id=1, first_name="Подсудимый")
    trial.players = {"prosecutor": prosecutor, "lawyer": lawyer, "defendant": trial.accused}
    init_session(trial, rng)
    return trial


# ───────────── Telegram: ход заседания ─────────────

def track(trial, rnd, message_id):
    """Запоминает служебное сообщение бота, чтобы удалить его после хода."""
    if message_id is not None:
        trial.tracked.setdefault(rnd, []).append(message_id)


async def purge(client, trial, below):
    """Удаляет служебные сообщения бота из раундов раньше below. Карточка дела,
    ходы, события, вердикт и команды участников (в том числе /бросок) не трогаются."""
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


async def clear_session(client, trial):
    """Перед вердиктом стирает всё заседание, кроме карточки дела: ходы, события,
    приглашения и команды игроков. Вердикт и protocol.txt хранят итог целиком.
    Чужие сообщения без прав администратора Telegram не даст удалить, это не ошибка."""
    if not CLEANUP:
        return
    ids = list(trial.trash)
    for rnd in sorted(trial.tracked):
        ids += trial.tracked.pop(rnd)
    trial.trash.clear()
    ids = [i for i in dict.fromkeys(ids) if i != trial.card_id]
    for start in range(0, len(ids), 100):
        try:
            await client.delete_messages(trial.chat_id, ids[start:start + 100])
        except Exception:
            log.warning("Не удалось удалить сообщения суда", exc_info=True)


async def say(client, chat_id, text, reply_to=None):
    sender = getattr(client, "send_human_message", None) or client.send_message
    return await sender(
        chat_id, text, parse_mode="html", link_preview=False, reply_to=reply_to
    )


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


def floor_text(trial, side, rnd, step="main"):
    """Короткое приглашение в свой ход. Удаляется, когда ход сыгран."""
    meta = SIDES[side]
    player = trial.players[side]
    head = f"⚖️ <b>РАУНД {rnd} из {ROUNDS} · {esc(ROUND_TITLES[rnd])}</b>"

    if side == "defendant":
        what = "ответьте на вопрос адвоката" if step == "answer" else (
            "ваше последнее слово" if step == "last" else "ваше слово")
        lines = [
            head,
            f"<i>{esc(random.choice(L.FLOOR_DEFENDANT))}</i>",
            "",
            f"{meta['icon']} {mention(player)}, {what}:",
            "• <code>/бросок ваши показания</code> — не признаю вину",
            "• <code>/бросок признаю</code> — признать вину",
            "• <code>/бросок молчу</code> — отказаться от показаний",
        ]
        if rnd == 2:
            lines.append("• <code>/бросок подтверждаю</code> или <code>/бросок меняю новые показания</code>")
        lines.append(f"(у вас {span(TURN_SECONDS)}; без ответа суд посчитает это молчанием)")
        return "\n".join(lines)

    if step == "question":
        return "\n".join([
            head,
            f"<i>{esc(random.choice(L.CROSS_ANNOUNCE))}</i>",
            "",
            f"{meta['icon']} {mention(player)}, ваш вопрос подсудимому: "
            f"<code>/бросок ваш вопрос</code>",
            f"Без вопроса его задаст суд. Свой вопрос от {ARG_MIN_LEN} символов даёт подсудимому +1 "
            f"к ответу. (у вас {span(QUESTION_SECONDS)})",
        ])

    pool = L.FLOOR_PROSECUTOR if side == "prosecutor" else L.FLOOR_LAWYER
    return "\n".join([
        head + f" · слово {meta['party']}",
        f"<i>{esc(random.choice(pool))}</i>",
        "",
        f"{meta['icon']} {mention(player)}, ваш ход: <code>/бросок ваш аргумент</code>",
        f"Аргумент от {ARG_MIN_LEN} символов даёт +{ARG_BONUS} к броску. "
        f"(у вас {span(TURN_SECONDS)})",
    ])


async def wait_for_roll(trial, side, seconds=None):
    """(событие /бросок или None, время вышло?). Дежурный и ушедший игрок
    не ждут: у них нет /бросок."""
    if trial.players[side] is None:
        if side != "defendant":
            await asyncio.sleep(random.uniform(0.5, 1.5))
        return None, False

    trial.signal = asyncio.Event()
    trial.roll_event = None
    trial.roll_text = None
    trial.waiting = side
    try:
        await asyncio.wait_for(trial.signal.wait(), seconds or TURN_SECONDS)
        if trial.players[side] is None:   # игрок вышел, пока мы ждали
            return None, False
        return trial.roll_event, False
    except asyncio.TimeoutError:
        return None, True
    finally:
        trial.waiting = None


async def play_turn(client, trial, rnd, side, step, reply_to):
    """Один ход игрока или дежурного. Возвращает id сообщения хода (или None)."""
    trial.round = rnd
    player = trial.players[side]

    if player is not None:
        ping = await say(client, trial.chat_id, floor_text(trial, side, rnd, step),
                         reply_to=reply_to)
        if ping is None:
            return None
        track(trial, rnd, ping.id)

    seconds = QUESTION_SECONDS if step == "question" else TURN_SECONDS
    roll_event, timed_out = await wait_for_roll(trial, side, seconds)
    raw_text = trial.roll_text if roll_event is not None else None

    if side == "defendant":
        defendant_turn(trial, rnd, step, raw_text, timed_out=timed_out,
                       absent=trial.players["defendant"] is None)
    elif step == "question":
        question_turn(trial, rnd, raw_text, timed_out=timed_out)
    else:
        resolve_turn(trial, side, rnd, None, timed_out, raw_text, step=step)

    message = await say(
        client, trial.chat_id, turn_text(trial, trial.log[-1]),
        reply_to=roll_event.id if roll_event is not None else reply_to,
    )
    if message is None:
        return None
    trial.trash.append(message.id)
    if roll_event is not None:
        trial.trash.append(roll_event.id)
    return message.id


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

    if trial.cancelled:
        await update_card(client, trial, recruiting=False)
        await say(client, chat_id, "🚪 Подсудимый покинул зал до начала заседания. Дело закрыто.",
                  reply_to=card.id)
        return

    missing = [s for s in ("prosecutor", "lawyer") if trial.players[s] is None]

    if len(missing) == 2:
        await update_card(client, trial, recruiting=False)
        await say(client, chat_id, f"🚪 {random.choice(L.NO_SHOW)}", reply_to=card.id)
        return

    init_session(trial)
    trial.opening = [f"🔔 {random.choice(L.OPENING)}"]
    if missing:
        trial.opening.append(
            f"🧑‍⚖️ На роль {SIDES[missing[0]]['role']} никто не вызвался. "
            f"Суд назначает дежурного, кубик за него бросит секретарь."
        )
    await update_card(client, trial, recruiting=False)

    reply_to = card.id

    for rnd, side, step in SCRIPT:
        trial.round = rnd
        if side == "event":
            note = do_event(trial, rnd)
            if note is None:
                continue
            message = await say(client, chat_id, event_text(note), reply_to=reply_to)
            if message is None:
                return
            trial.trash.append(message.id)
            reply_to = message.id
            continue

        message_id = await play_turn(client, trial, rnd, side, step, reply_to)
        if message_id is None:
            return
        reply_to = message_id
        await purge(client, trial, below=rnd + 1)

    result = deliberate(trial)
    note = await say(client, chat_id, "🔔 Прения окончены. Присяжные удаляются на совещание.",
                     reply_to=reply_to)
    if note is not None:
        trial.trash.append(note.id)
    await asyncio.sleep(VERDICT_PAUSE)
    await clear_session(client, trial)
    await send_verdict(client, trial, final_text(trial, result), card.id, result)


# ───────────── Telegram ─────────────

async def leave_court(client, trial, side):
    """Участник вышел из чата: прокурора и адвоката заменяет дежурный, подсудимый
    молчит (заочно), его молчание не признание."""
    trial.players[side] = None
    trial.departed.add(side)
    if trial.phase == "recruit":
        if side == "defendant":
            trial.cancelled = True
        if trial.ready is not None:
            trial.ready.set()
        if side != "defendant":
            await update_card(client, trial, recruiting=True)
        return

    if side == "defendant":
        text = "🚪 Подсудимый покинул зал. Заседание продолжается заочно: молчание не признание."
    else:
        text = (f"🚪 {SIDES[side]['title'].capitalize()} покинул зал. "
                f"Суд назначает дежурного, кубик за него бросит секретарь.")
    await say(client, trial.chat_id, text)
    if trial.waiting == side and trial.signal is not None:
        trial.signal.set()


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
            trial.players["defendant"] = accused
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
            # Всё состояние заседания живёт в Trial и уходит вместе с ним.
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
        trial.trash.append(event.id)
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

        player_ids = {p.id for p in trial.players.values() if p is not None}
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

        # Принимаем ровно один /бросок за ход: ожидание гасится до любого await.
        trial.roll_event = event
        trial.roll_text = event.pattern_match.group(1) if event.pattern_match else None
        trial.waiting = None
        trial.signal.set()

    async def court_leave_handler(event):
        if not (getattr(event, "user_left", False) or getattr(event, "user_kicked", False)):
            return
        trial = TRIALS.get(event.chat_id)
        if trial is None:
            return
        ids = set(getattr(event, "user_ids", None) or [])
        if getattr(event, "user_id", None):
            ids.add(event.user_id)
        for side, player in list(trial.players.items()):
            if player is not None and player.id in ids:
                await leave_court(client, trial, side)

    # События входа и выхода идут мимо обёртки main.py: она проверяет владельца и
    # белый список по сообщениям (sender_id, текст) и на таких событиях падает.
    # Сам обработчик ничего не делает, если в чате нет идущего суда.
    register = getattr(type(client), "add_event_handler", None)
    if register is not None:
        register(client, court_leave_handler, events.ChatAction)
    else:
        client.on(events.ChatAction)(court_leave_handler)
