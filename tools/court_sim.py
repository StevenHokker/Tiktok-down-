"""Статистика суда: тысячи заседаний без Telegram.

Запуск:  python tools/court_sim.py [число_заседаний]

Гоняет движок fun_commands/court.py по сценариям (подсудимый отрицает, признаёт,
меняет показания, молчит; одна из сторон выигрывает все броски; события
благоприятствуют одной стороне) и печатает долю обвинительных приговоров.
Нужен, чтобы убедиться: ни один сценарий не даёт гарантированного исхода.
"""
import random
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from tests import _stubs  # noqa: F401  (config и Telegram не нужны)
except Exception:  # pragma: no cover
    pass

from fun_commands import court, court_data as D  # noqa: E402

PROSECUTOR = SimpleNamespace(id=2, first_name="Прокурор")
LAWYER = SimpleNamespace(id=3, first_name="Адвокат")

TESTIMONY = [
    "Я не был причастен и могу подробно объяснить, как всё происходило на самом деле",
    "Обвинение не учитывает очевидные детали, которые я готов назвать суду по порядку",
    "Мои слова не расходятся с материалами дела, если читать их внимательно и целиком",
    "Я не отказываюсь от сказанного и повторю главное своими словами для присяжных",
]


class SimRng(random.Random):
    """Обычный генератор, у которого кубик d20 можно подкрутить сценарием."""
    mode = None   # "win" — кубик высокий, "lose" — низкий

    def randint(self, a, b):
        if (a, b) == (1, 20):
            if self.mode == "win":
                return super().randint(14, 20)
            if self.mode == "lose":
                return super().randint(2, 8)
        return super().randint(a, b)


# ───── политики подсудимого: (шаг, раунд) → текст /бросок ─────

def deny(step, rnd, trial, rng):
    return rng.choice(TESTIMONY)


def admit(step, rnd, trial, rng):
    return "признаю" if rnd != 2 else "подтверждаю"


def silent(step, rnd, trial, rng):
    return "молчу"


def flip(step, rnd, trial, rng):
    return {1: rng.choice(TESTIMONY), 2: "меняю " + rng.choice(TESTIMONY),
            3: "признаю", 4: rng.choice(TESTIMONY)}[rnd]


def mixed(step, rnd, trial, rng):
    return rng.choice([deny, admit, silent, flip])(step, rnd, trial, rng)


def play(rng, defendant=deny, modes=None, events=None, arguing=False):
    """Одно заседание → (итог голосования, Trial)."""
    trial = court.new_trial(rng, prosecutor=PROSECUTOR, lawyer=LAWYER)
    modes = modes or {}
    for rnd, side, step in court.SCRIPT:
        if side == "event":
            court.do_event(trial, rnd, rng, events)
            continue
        rng.mode = modes.get(side)
        if side == "defendant":
            court.defendant_turn(trial, rnd, step, defendant(step, rnd, trial, rng), rng=rng)
        elif step == "question":
            court.question_turn(trial, rnd, None, rng=rng)
        else:
            text = None
            if arguing:
                text = f"Аргумент номер {rnd} {rng.random():.6f} звучит довольно убедительно для суда"
            court.resolve_turn(trial, side, rnd, None, False, text, step=step, rng=rng)
    rng.mode = None
    return court.deliberate(trial, rng), trial


def rate(n, seed=0, **kwargs):
    rng = SimRng(seed)
    guilty = votes = unanimous = 0
    for _ in range(n):
        result, _ = play(rng, **kwargs)
        guilty += result["guilty"]
        votes += result["guilty_votes"]
        unanimous += result["guilty_votes"] in (0, court.JURY_SIZE)
    return guilty / n, votes / n, unanimous / n


def tilted(sign):
    return [e for e in D.EVENTS if (sum(e["jury"]) > 0) - (sum(e["jury"]) < 0) == sign]


SCENARIOS = {
    "подсудимый отрицает, броски случайные": dict(defendant=deny),
    "подсудимый признаёт с первого раунда": dict(defendant=admit),
    "подсудимый меняет показания": dict(defendant=flip),
    "подсудимый молчит": dict(defendant=silent),
    "подсудимый ведёт себя случайно": dict(defendant=mixed),
    "прокурор выигрывает все броски": dict(modes={"prosecutor": "win"}),
    "адвокат выигрывает все броски": dict(modes={"lawyer": "win"}),
    "подсудимый выигрывает все броски": dict(modes={"defendant": "win"}),
    "защита (адвокат и подсудимый) выигрывает всё": dict(modes={"lawyer": "win", "defendant": "win"}),
    "прокурор выигрывает, защита проигрывает": dict(
        modes={"prosecutor": "win", "lawyer": "lose", "defendant": "lose"}),
    "защита выигрывает, прокурор проигрывает": dict(
        modes={"prosecutor": "lose", "lawyer": "win", "defendant": "win"}),
    "события в пользу обвинения": dict(events=tilted(1)),
    "события в пользу защиты": dict(events=tilted(-1)),
    "аргументы игроков (+2 к броскам)": dict(arguing=True),
}


def main(n=2000):
    print(f"Заседаний на сценарий: {n}\n")
    print(f"{'сценарий':<52}{'обвинит.':>9}{'голосов':>9}{'единогл.':>10}")
    for name, kwargs in SCENARIOS.items():
        g, v, u = rate(n, **kwargs)
        print(f"{name:<52}{g:>8.0%}{v:>9.1f}{u:>10.0%}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
