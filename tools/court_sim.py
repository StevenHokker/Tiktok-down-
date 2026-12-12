"""Статистика суда: сотни заседаний без Telegram.

Запуск:  python tools/court_sim.py [число_заседаний]

Гоняет движок fun_commands/court_engine.py: условные игроки шлют команды, а
время идёт виртуальное, поэтому тысяча заседаний считается за секунды. Печатает
долю вердиктов по сценариям (активные и пассивные стороны, боты-лидеры или
живые лидеры) и проверяет правила подачи: длину сообщений (в лимит Telegram, без ограничения
по строкам), чистоту protocol.txt и дословность реплик и текстов игроков. Нужен, чтобы подкрутить court_data.py и
убедиться: ни один сценарий не даёт гарантированного исхода.
"""
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fun_commands import court_data as D  # noqa: E402
from fun_commands import court_engine as E  # noqa: E402

DEFENDANT = {"id": 10, "name": "Подсудимый"}
PROSECUTOR = {"id": 11, "name": "Прокурор"}
LAWYER = {"id": 12, "name": "Адвокат"}
WITNESSES = {"w_pros": {"id": 21, "name": "СвидетельО", "bot": False},
             "w_def": {"id": 22, "name": "СвидетельЗ", "bot": False}}
LEADERS = {"obv": {"id": 31, "name": "ЛидерО"}, "def": {"id": 32, "name": "ЛидерЗ"}}

EVIDENCE_TEXT = "Отпечатки на ручке двери <b>совпали</b>\nи камера снимала тот же угол."
EXPERT_TEXT = "Сравнение почерка в записке: «я тут был» & «я тут не был»"
CONTRA_TEXT = "В 21:00 подсудимый был «в кино», а в 21:10 — «на кухне»."
SPEECH_TEXT = "Ваша честь, <i>это</i> не я,\nэто всё пельмени & обстоятельства!"


@dataclass
class Profile:
    name: str
    respond: dict = field(default_factory=lambda: {"prosecutor": 1.0, "lawyer": 1.0, "defendant": 1.0})
    evidence: dict = field(default_factory=lambda: {"prosecutor": 0.5, "lawyer": 0.5})
    expert: float = 0.5
    contradiction: float = 0.4
    witnesses: float = 0.6
    claim: bool = True             # занимают ли люди роли прокурора и адвоката
    leaders: str = "both"          # both, none
    admit: float = 0.05
    silent: float = 0.15


PROFILES = [
    Profile("обычная игра"),
    Profile("боты-лидеры", leaders="none"),
    Profile("прокурор активен, защита молчит",
            respond={"prosecutor": 1.0, "lawyer": 0.0, "defendant": 0.5},
            evidence={"prosecutor": 1.0, "lawyer": 0.0}, expert=1.0),
    Profile("защита активна, прокурор молчит",
            respond={"prosecutor": 0.0, "lawyer": 1.0, "defendant": 1.0},
            evidence={"prosecutor": 0.0, "lawyer": 1.0}, expert=1.0),
    Profile("обе стороны на максимуме",
            evidence={"prosecutor": 1.0, "lawyer": 1.0}, expert=1.0, contradiction=1.0, witnesses=1.0),
    Profile("роли заняты, но все молчат (таймеры)",
            respond={"prosecutor": 0.0, "lawyer": 0.0, "defendant": 0.0}, leaders="none"),
]


def play_trial(rng, profile, stats=None):
    """Один заседание от /суд до вердикта. Возвращает (trial, список сообщений чата, поданные тексты)."""
    now = 1_700_000_000.0
    trial = E.new_trial(1, DEFENDANT, now, rng)
    chat = [m["text"] for m in E.take_outbox(trial)]
    given = []

    def drain():
        chat.extend(m["text"] for m in E.take_outbox(trial))

    def say_cmd(user, verb, arg="", target=None):
        E.handle(trial, user, verb, arg, now, rng, target=target)
        drain()

    if profile.claim:
        say_cmd(PROSECUTOR, "прокурор")
        say_cmd(LAWYER, "адвокат")
    if trial.phase == "recruit":
        now = trial.deadline + 1
        E.tick(trial, now, rng)
        drain()

    guard = 0
    while trial.phase != "done" and guard < 800:
        guard += 1
        now += rng.uniform(1, 12)
        ph = trial.phase
        if ph == "trial":
            jump = _play_trial_step(trial, profile, rng, say_cmd, given)
            if jump:
                now = max(now, jump)
            now = _tick(trial, rng, now, drain)
        elif ph == "jury_call":
            if profile.leaders == "both":
                say_cmd(LEADERS["obv"], "лидер", "обвинения")
                say_cmd(LEADERS["def"], "лидер", "оправдания")
            now = trial.deadline + 1
            now = _tick(trial, rng, now, drain)
        elif ph == "deliberation":
            for camp in ("obv", "def"):
                if trial.leaders.get(camp) and trial.actions_left[camp] > 0:
                    verb = rng.choice(["убедить", "сомнение", "объединить", "порядок", "противоречие"])
                    if verb in ("убедить", "сомнение"):
                        arg = f"{rng.randint(1, D.BOT_JURORS)} {SPEECH_TEXT}"
                        given.append(SPEECH_TEXT)
                    elif verb == "противоречие":
                        arg = CONTRA_TEXT
                        given.append(CONTRA_TEXT)
                    else:
                        arg = SPEECH_TEXT
                        given.append(SPEECH_TEXT)
                    say_cmd(LEADERS[camp], verb, arg)
            now += 40
            now = _tick(trial, rng, now, drain)
        elif ph == "voting":
            for camp in ("obv", "def"):
                if trial.leaders.get(camp) and not trial.votes.get(camp):
                    pick = rng.choice(["виновен", "невиновен", "недостаточно"]) if camp == "def" else \
                        rng.choice(["виновен", "виновен", "недостаточно"])
                    say_cmd(LEADERS[camp], "голос", pick)
            now = trial.deadline + 1
            now = _tick(trial, rng, now, drain)
        else:
            now = _tick(trial, rng, now + 30, drain)
    drain()
    return trial, chat, given


def _tick(trial, rng, now, drain):
    E.tick(trial, now, rng)
    drain()
    return now


def _play_trial_step(trial, profile, rng, say_cmd, given):
    """Один ход условных игроков. Возвращает момент, до которого надо промотать время
    (когда кто-то не ответил), или None."""
    step = trial.cur
    if step is None:
        return None
    if step["kind"] == "wcall":
        if rng.random() < profile.witnesses and profile.respond["prosecutor"] > 0:
            say_cmd(PROSECUTOR, "свидетель", "@x", target=WITNESSES["w_pros"])
            say_cmd(WITNESSES["w_pros"], "принять")
        if rng.random() < profile.witnesses and profile.respond["lawyer"] > 0:
            say_cmd(LAWYER, "свидетель", "@y", target=WITNESSES["w_def"])
            say_cmd(WITNESSES["w_def"], rng.choice(["принять", "принять", "отказаться"]))
        for who, user in (("prosecutor", PROSECUTOR), ("lawyer", LAWYER)):
            if not trial.witnesses["w_pros" if who == "prosecutor" else "w_def"]:
                say_cmd(user, "без", "свидетеля")
        return trial.deadline + 1
    actor = step["actor"]
    person = E.person_of(trial, actor)
    key = actor if actor in ("prosecutor", "lawyer", "defendant") else None
    if person is None:
        return trial.deadline + 1
    if key and rng.random() >= profile.respond[key]:
        return trial.deadline + 1
    # Свободные действия сторон: улики и противоречия.
    for who, user in (("prosecutor", PROSECUTOR), ("lawyer", LAWYER)):
        if E.person_of(trial, who) and rng.random() < profile.evidence[who] * 0.5 and trial.rnd <= 3:
            say_cmd(user, "улика", EVIDENCE_TEXT)
            given.append(EVIDENCE_TEXT)
        if E.person_of(trial, who) and rng.random() < profile.contradiction * 0.3 and trial.rnd in (2, 3):
            say_cmd(user, "противоречие", CONTRA_TEXT)
            given.append(CONTRA_TEXT)
    if trial.cur is not step:
        return None
    cmds = [c.split()[0].lstrip("/") for c, _ in E.step_commands(trial, step)]
    verb = cmds[0]
    arg = ""
    kind = step["kind"]
    if kind == "statement":
        verb = rng.choices(["оправдываюсь", "отказаться", "признаю"],
                           [1 - profile.silent - profile.admit, profile.silent, profile.admit])[0]
    elif kind == "last":
        verb = rng.choices(["настаиваю", "отказаться", "признаю", "снисхождение"], [0.7, 0.1, 0.1, 0.1])[0]
    elif kind == "choice":
        verb = "экспертиза" if rng.random() < profile.expert else "давление"
    elif kind == "counter":
        verb = rng.choice(cmds)
    elif kind == "midlaw":
        verb = rng.choice(["возражение", "допрос", "пропустить"])
        if verb == "возражение" and not (trial.last_exam and trial.last_exam.get("points", 0) > 0):
            verb = "допрос"
    elif kind in ("second", "exam") and step["opt"] and rng.random() < 0.3:
        verb = "пропустить"
    if verb == "экспертиза":
        arg = EXPERT_TEXT
        given.append(EXPERT_TEXT)
    elif verb in D.SPEECH_COMMANDS:
        arg = SPEECH_TEXT
        given.append(SPEECH_TEXT)
    say_cmd(person, verb, arg)
    return None


def check_invariants(trial, chat, given):
    """Правила подачи. Возвращает список нарушений."""
    bad = []
    for text in chat:
        if len(text) > 4096:
            bad.append("сообщение длиннее лимита Telegram")
    verdict = trial.verdict_text
    for text in chat:
        for token in ("/суд ", "🎲"):
            if token in text and not text.startswith("⚖️ <b>Дело №") and "владелец" not in text:
                bad.append(f"в чате остался след старой подачи {token!r}: {text[:60]!r}")
    protocol = trial.protocol
    for token in ("{", "}", "trial.", "round_bonus", "oneshot", "json", "lambda", "self."):
        if token in protocol and not any(token in g for g in given):
            bad.append(f"в протоколе служебный след: {token!r}")
    for tag in re.findall(r"</?(?:b|i|a|code|pre)\b[^>]*>", protocol):
        if not any(tag in g for g in given):
            bad.append(f"в протоколе HTML-тег: {tag}")
    for text in set(given):
        if text not in protocol:
            bad.append(f"текст игрока не дошёл до протокола дословно: {text[:40]!r}")
    return bad


def main(count=300):
    rng = random.Random(2026)
    total_bad = 0
    print(f"Заседаний на сценарий: {count}\n")
    for profile in PROFILES:
        verdicts, votes_g, msgs, lens = Counter(), [], [], []
        for _ in range(count):
            trial, chat, given = play_trial(rng, profile)
            if trial.result is None:
                verdicts["закрыто за неявкой"] += 1
                continue
            verdicts[trial.result["verdict"]] += 1
            votes_g.append(trial.result["guilty"])
            msgs.append(len(chat))
            bad = check_invariants(trial, chat, given)
            total_bad += len(bad)
            for item in bad[:2]:
                print("  !", item)
        n = sum(verdicts.values())
        share = lambda k: f"{100 * verdicts[k] / n:4.0f}%"
        print(f"{profile.name:42} виновен {share('guilty')} · недостаточно {share('insufficient')} "
              f"· оправдан {share('innocent')} · сообщений ~{sum(msgs) // max(1, len(msgs))}"
              + (f" · закрыто за неявкой {verdicts['закрыто за неявкой']}" if verdicts["закрыто за неявкой"] else ""))
    print("\nНарушений правил подачи:", total_bad)
    return total_bad


if __name__ == "__main__":
    sys.exit(1 if main(int(sys.argv[1]) if len(sys.argv) > 1 else 300) else 0)
