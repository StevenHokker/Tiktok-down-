"""Понятные итоги хода: баллы, баффы/дебаффы, реакция присяжных. Только текст."""
import html

from fun_commands.sud import court_data as D

NAMES = {"prosecutor": "прокурор", "lawyer": "адвокат", "defendant": "подсудимый",
         "w_pros": "свидетель обвинения", "w_def": "свидетель защиты",
         "leader_obv": "лидер обвинения", "leader_def": "лидер оправдания"}
SIDE = {"pros": "обвинение", "def": "защита"}

RULES = "\n".join([
    "📖 <b>Как считаются баллы</b>",
    "🎲 d20 + бонусы/штрафы против порога дела (перед ходом бот показывает, что вы получите)",
    "🟢 Бонусы: перевес по экспертизам, выявленное противоречие, убедительный свидетель, шанс отыграться при отставании",
    "🔴 Штрафы: перевес экспертиз у противника, пропущенный ход, критический провал, давление, признание подсудимого",
    "Крит. успех +3 · уверенный +2 · успех +1 · провал 0 · крит. провал −1",
    "📎 Экспертизы засчитываются в конце раунда (до 3 баллов)",
    "👥 Общий счёт задаёт стартовый настрой присяжных, приговор решают их голоса",
    "⏱ На каждый ход есть время: не успели — ход пропускается "
    "(у прокурора и адвоката за это штраф к следующему броску)",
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
    note = trial.flags.pop("fb_note", "")      # пояснение, если итог ещё впереди (например, возражение)
    lines = ["🧑‍⚖️ <b>Итог судьи:</b>"]
    lines += [f"📊 {SIDE[k]} {signed(d)}" for k, d in changed] or [note or "📊 Счёт не изменился"]
    lines += pop_effects(trial)               # баффы и дебаффы только когда они есть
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
        why = ", ".join(f"{'🟢' if v > 0 else '🔴'} {signed(v)} {html.escape(str(w))}" for v, w in roll.parts)
        calc += f" ({why}{'; предел ±' + str(D.MOD_CAP) if roll.capped else ''})"
    return f"{head}: {calc} против порога {roll.dc} — {D.BAND_WORDS[roll.band]}"


def preview(dc, parts):
    """Строка перед ходом: порог дела и поправки, которые получит бросок игрока."""
    if not parts:
        return f"🎯 Бросок: нужно набрать {dc}, поправок нет"
    raw = sum(v for v, _ in parts)
    mod = max(-D.MOD_CAP, min(D.MOD_CAP, raw))
    why = ", ".join(f"{'🟢' if v > 0 else '🔴'} {signed(v)} {html.escape(w)}" for v, w in parts)
    cap = f", предел ±{D.MOD_CAP}" if raw != mod else ""
    return f"🎯 Бросок: нужно набрать {dc}. Поправки: {why} (итого {signed(mod)}{cap})"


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
    lines.append(scales(trial))
    return "\n".join(lines)


def jury_moves(trial, before):
    """Куда качнулась коллегия: сводкой, без разбора по каждому присяжному."""
    obv = deff = 0
    top_num, top_delta = None, 0.0
    for j in trial.jurors:
        d = j["s"] - before[j["num"]]
        if abs(d) < 0.05:
            continue
        if d > 0:
            obv += 1
        else:
            deff += 1
        if abs(d) > abs(top_delta):
            top_num, top_delta = j["num"], d
    if not obv and not deff:
        return "👥 Присяжные не сдвинулись 😐"
    if obv + deff == 1:
        size = "сильно" if abs(top_delta) >= 1.5 else "заметно" if abs(top_delta) >= 0.6 else "чуть-чуть"
        side = "🔴 к обвинению" if top_delta > 0 else "🔵 к оправданию"
        return f"👥 Присяжный №{top_num} качнулся {size} {side}"
    parts = []
    if obv:
        parts.append(f"🔴 к обвинению — {obv}")
    if deff:
        parts.append(f"🔵 к оправданию — {deff}")
    text = "👥 Коллегия качнулась: " + " · ".join(parts)
    if abs(top_delta) >= 0.6:
        text += f" (заметнее всех — №{top_num})"
    return text


VOTE_ICONS = {"guilty": "🔴", "innocent": "🟢", "insufficient": "🟠"}


def vote_tally(trial):
    """(виновен, невиновен, недостаточно, воздержались) по ботам и лидерам."""
    votes = list(trial.votes["bots"].values())
    abstain = 0
    for camp in ("obv", "def"):
        v = trial.votes.get(camp)
        if v:
            votes.append(v)
        else:
            abstain += 1
    return (votes.count("guilty"), votes.count("innocent"), votes.count("insufficient"), abstain)


def vote_progress(trial):
    """(проголосовало, всего): боты-присяжные и два лидера."""
    total = len(trial.votes.get("bots", {})) + 2
    done = len(trial.votes.get("bots", {})) + sum(1 for c in ("obv", "def") if trial.votes.get(c))
    return done, total


def verdict_summary(trial):
    g, i, n, abstain = vote_tally(trial)
    done, total = vote_progress(trial)
    t = totals(trial)
    lines = [
        "⚖️ <b>ГОЛОСОВАНИЕ ПРИСЯЖНЫХ</b>",
        f"Проголосовало: {total - abstain}/{total}" + (f" (воздержались: {abstain})" if abstain else ""),
        "",
        "Результат:",
        f"• {VOTE_ICONS['guilty']} Виновен: {g}",
        f"• {VOTE_ICONS['innocent']} Невиновен: {i}",
        f"• {VOTE_ICONS['insufficient']} Недостаточно доказательств: {n} (это голоса за оправдание)",
        "",
        f"🎯 Голосов «виновен»: {g} из {total}. Приговор выносит судья, учитывая итог процесса и голосование.",
        f"🏆 Счёт прений: обвинение {t['pros']} : {t['def']} защита",
    ]
    return "\n".join(lines)
