"""Симулятор баланса тамагочи: сколько живёт питомец в чатах разной активности.

Запуск из корня проекта:  python tools/tamagotchi_balance.py [число_питомцев_на_профиль]

Берёт настоящие функции движка (evaluate_activity, hp_delta_for), поэтому после правки кривых в
fun_commands/tamagotchi/settings.py сразу видно, как изменилась жизнь. Чат моделируется честно:
ночной спад, оживлённые вечера, разная активность по дням, неравномерные всплески разговоров
и разная разговорчивость участников. Случайность есть только в самом чате, сама игра детерминирована.
"""
import math
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    from fun_commands.tamagotchi import engine, settings
except ImportError:                                   # на машине без telethon
    from tests import _stubs  # noqa: F401
    from fun_commands.tamagotchi import engine, settings

# Множитель активности по часу суток: ночь тихая, вечер самый шумный.
HOURLY = [0.25] * 7 + [0.6] * 4 + [1.0] * 7 + [1.6] * 6
DAY_SIGMA = 0.30        # насколько день на день не похож
BURST_SIGMA = 0.50      # неравномерность разговоров внутри суток (всплески и затишья)
USER_SIGMA = 0.90       # разброс разговорчивости участников

# (название, участников, сообщений за 20 минут в дневной час)
PROFILES = [
    ("слабый чат", 6, 6),
    ("обычный чат", 12, 18),
    ("активный чат", 25, 45),
    ("очень активный", 40, 90),
    ("экстремальный", 60, 250),
]
MAX_DAYS = 40
THRESHOLDS = (3, 10, 15, 20, 30)
EDGE_HP = 30            # «на грани»: HP ниже этого
EDGE_FROM_DAY = 7       # смотрим на жизнь на грани после этого возраста


def _poisson(rng, lam):
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def lifetime(users, per_tick, rng, max_days=MAX_DAYS):
    """Сколько суток проживёт питомец: (сутки, тиков после EDGE_FROM_DAY, из них на грани).

    Если дожил до max_days, сутки равны max_days.
    """
    shares = [math.exp(rng.gauss(0, USER_SIGMA)) for _ in range(users)]
    total = sum(shares)
    shares = [s / total for s in shares]
    tick = settings.TICK_SECONDS
    ticks_per_day = 86400 // tick
    hp = settings.START_HP
    start_hour = rng.randrange(24)
    day_factor = 1.0
    late = edge = 0
    for t in range(max_days * ticks_per_day):
        if t % ticks_per_day == 0:
            day_factor = math.exp(rng.gauss(0, DAY_SIGMA))
        hour = (start_hour + t * tick // 3600) % 24
        burst = math.exp(rng.gauss(0, BURST_SIGMA) - BURST_SIGMA ** 2 / 2)
        lam = per_tick * HOURLY[hour] * day_factor * burst
        per_user = {}
        for u, share in enumerate(shares):
            n = _poisson(rng, lam * share)
            if n:
                per_user[u] = float(n)                    # каждое сообщение «живое»: вес 1
        age = t * tick + tick / 2.0
        level = engine.evaluate_activity(per_user, age)["level"]
        hp = min(settings.MAX_HP, hp + engine.hp_delta_for(level, age))
        if hp <= 0:
            return (t + 1) * tick / 86400.0, late, edge
        if age >= EDGE_FROM_DAY * 86400:
            late += 1
            edge += hp < EDGE_HP
    return float(max_days), late, edge


def survival_table(trials=100, seed=1, profiles=PROFILES):
    rows = []
    for name, users, per_tick in profiles:
        rng = random.Random(seed * 1000 + users)
        runs = [lifetime(users, per_tick, rng) for _ in range(trials)]
        lives = sorted(r[0] for r in runs)
        share = {d: sum(1 for x in lives if x >= d) / float(trials) for d in THRESHOLDS}
        late, edge = sum(r[1] for r in runs), sum(r[2] for r in runs)
        rows.append((name, users, per_tick, lives[trials // 2], share, (edge / late) if late else None))
    return rows


def main():
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    print(f"Сколько живёт питомец (питомцев на профиль: {trials}, потолок {MAX_DAYS} суток)\n")
    head = f"{'профиль':<16}{'чел.':>5}{'сообщ./20мин':>14}{'медиана, сут':>14}" + "".join(f"{'≥%d сут' % d:>9}" for d in THRESHOLDS) + f"{'на грани':>10}"
    print(head)
    for name, users, per_tick, median, share, edge in survival_table(trials):
        edge_text = "—" if edge is None else f"{edge * 100:.0f}%"
        print(f"{name:<16}{users:>5}{per_tick:>14}{median:>14.1f}" + "".join(f"{share[d] * 100:>8.1f}%" for d in THRESHOLDS) + f"{edge_text:>10}")
    print(f"(на грани: доля времени с HP ниже {EDGE_HP} после {EDGE_FROM_DAY}-х суток у тех, кто до них дожил)")
    print("\nТребования по возрасту (очки за 20 минут, чтобы HP не падал; человек минимум):")
    for d in (0, 3, 5, 7, 10, 15, 20, 30):
        msgs, people = engine.need_summary(d * 86400)
        p = engine.age_params(d * 86400)
        print(f"  {d:>2} сут: ~{msgs:>3} сообщ., от {people:>2} чел. | порог ×{p['score']:.1f}, потери ×{p['drain']:.1f}, восстановление ×{p['gain']:.2f}")


if __name__ == "__main__":
    main()
