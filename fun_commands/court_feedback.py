"""Понятные итоги хода: баллы, баффы/дебаффы, реакция присяжных. Только текст."""
import html

from fun_commands import court_data as D

NAMES = {"prosecutor": "прокурор", "lawyer": "адвокат", "defendant": "подсудимый",
         "w_pros": "свидетель обвинения", "w_def": "свидетель защиты",
         "leader_obv": "лидер обвинения", "leader_def": "лидер оправдания"}
SIDE = {"pros": "обвинение", "def": "защита"}

RULES = "\n".join([
    "📖 <b>Как считаются баллы</b>",
    "🎲 d20 + бонусы/штрафы против порога дела",
    "Крит. успех +3 · уверенный +2 · успех +1 · провал 0 · крит. провал −1",
    "📎 Улики и экспертизы засчитываются в конце раунда (до 3 баллов)",
    "👥 Общий счёт задаёт стартовый настрой присяжных, приговор решают их голоса",
])


def signed(n):
    return f"+{n}" if n >= 0 else f"−{abs(n)}"


def effect(trial, text):
    trial.flags.setdefault("fx", []).append(text)


def pop_effects(trial):
    return trial.flags.pop("fx", [])


def on_oneshot(trial, actor, value, why):
    kind = "🟢 Бафф" if value > 0 else "🔴 Дебафф"
    effect(trial, f"{kind}: {NAMES.get(actor, actor)} {signed(value)} к следующему броску ({why})")


def totals(trial):
    return {k: sum(v[k] for v in trial.pts.values()) for k in SIDE}


def scales(trial):
    t = totals(trial)
    balance = t["pros"] - t["def"]
    red = max(0, min(10, 5 + int(balance / 2) + (1 if balance % 2 and balance > 0 else 0)
                     - (1 if balance % 2 and balance < 0 else 0)))
    lead = ("равновесие" if not balance else
            f"перевес {'обвинения' if balance > 0 else 'защиты'} на {abs(balance)}")
    return f"⚖️ {'🟥' * red}{'🟦' * (10 - red)} {lead}"


def reaction(side, delta):
    whose = "обвинения" if side == "pros" else "защиты"
    if delta >= 3:
        return f"👥 Присяжные потрясены: довод {whose} бьёт в цель 😲"
    if delta == 2:
        return f"👥 Присяжные одобрительно кивают стороне {whose} 👍"
    if delta == 1:
        return f"👥 Присяжные прислушались: чуть больше веры стороне {whose} 🙂"
    if delta < 0:
        return f"👥 Присяжные морщатся: доверие к стороне {whose} упало 😒"
    return "👥 Присяжные переглянулись, но мнения не изменили 😐"


def report(trial, before, index):
    """Дописывает итог к первому сообщению, созданному этим ходом."""
    after = totals(trial)
    changed = [(k, after[k] - before[k]) for k in SIDE if after[k] != before[k]]
    lines = ["🧑‍⚖️ <b>Итог судьи:</b>"]
    lines += [f"📊 {SIDE[k]} {signed(d)}" for k, d in changed] or ["📊 баллы сейчас не изменились"]
    lines += pop_effects(trial) or ["✨ Баффов и дебаффов нет"]
    r = trial.pts.get(str(trial.rnd), {"pros": 0, "def": 0})
    lines.append(f"🏆 Раунд {trial.rnd}: обвинение {r['pros']} : {r['def']} защита "
                 f"(всего {after['pros']} : {after['def']})")
    said = trial.pending[index]["text"] if len(trial.pending) > index else ""
    if "👥" not in said:     # реакция присяжных уже есть в самом сообщении
        lines.append(reaction(*changed[0]) if changed else reaction("pros", 0))
    lines.append(scales(trial))
    text = "\n".join(lines)
    if len(trial.pending) > index:
        trial.pending[index]["text"] += "\n" + text
    else:
        trial.pending.append({"text": text, "solo": False, "reply": False})


def dice(roll, label=""):
    """Бросок с бонусами: «🎲 d20: 11 + 2 = 13 (+2 за преимущество) против порога 12»."""
    head = f"🎲 {label} (d20)" if label else "🎲 d20"
    if roll.natural == 20:
        return f"{head}: 20 — ✨ критический успех"
    if roll.natural == 1:
        return f"{head}: 1 — 💥 критический провал"
    calc = str(roll.natural)
    if roll.mod:
        calc += f" {'+' if roll.mod > 0 else '−'} {abs(roll.mod)} = {roll.total}"
        why = ", ".join(f"{signed(v)} {html.escape(str(w))}" for v, w in roll.parts)
        calc += f" ({why}{'; предел ±' + str(D.MOD_CAP) if roll.capped else ''})"
    return f"{head}: {calc} против порога {roll.dc} — {D.BAND_WORDS[roll.band]}"


def round_summary(trial, rnd, notes):
    r = trial.pts.get(str(rnd), {"pros": 0, "def": 0})
    t = totals(trial)
    lines = [f"📊 Раунд: обвинение {r['pros']} : {r['def']} защита",
             f"🏆 Всего: обвинение {t['pros']} : {t['def']} защита"]
    lines += [f"📎 Засчитаны {n}" for n in notes]
    if rnd < D.ROUNDS:
        for actor, parts in trial.round_bonus.items():
            for value, _ in parts:
                kind = "🟢 Бафф" if value > 0 else "🔴 Дебафф"
                lines.append(f"{kind}: {NAMES[actor]} {signed(value)} ко всем броскам раунда {rnd + 1}")
        if not trial.round_bonus:
            lines.append("✨ Баффов и дебаффов на следующий раунд нет")
    lines.append(scales(trial))
    return "\n".join(lines)


def jury_moves(trial, before):
    """Кто из присяжных куда сдвинулся (без раскрытия скрытой позиции)."""
    lines = []
    for j in trial.jurors:
        d = j["s"] - before[j["num"]]
        if abs(d) < 0.05:
            continue
        size = "сильно" if abs(d) >= 1.5 else "заметно" if abs(d) >= 0.6 else "чуть-чуть"
        side = "🔴 к обвинению" if d > 0 else "🔵 к оправданию"
        lines.append(f"№{j['num']}: {size} {side}")
    if not lines:
        return "👥 Присяжные не сдвинулись 😐"
    return "👥 Реакция присяжных:\n" + "\n".join(lines)


def verdict_summary(trial):
    icons = {"guilty": "🔴", "innocent": "🟢", "insufficient": "🟠"}
    bots = " ".join(f"№{n}{icons[v]}" for n, v in trial.votes["bots"].items())
    t = totals(trial)
    return "\n".join([
        f"👥 Голоса присяжных: {bots}",
        "🔴 виновен · 🟢 невиновен · 🟠 мало доказательств (идёт за оправдание)",
        "⚖️ Для обвинения нужно 5 «виновен» из 9, иначе оправдание",
        f"🏆 Счёт прений: обвинение {t['pros']} : {t['def']} защита",
    ])
