"""protocol.txt: подробный разбор заседания «простым языком для любопытного игрока».

Правила файла:
  * никаких имён переменных, полей состояния, JSON, кода и сырых весов;
  * расчёт идёт цепочкой: действие -> что повлияло -> бросок -> эффект;
  * числа только понятные игроку: d20, поправки (+2 / -1), порог, голоса, баллы;
  * скрытые черты и сдвиги ботов-присяжных описаны словами;
  * тексты игроков вставляются дословно, без сокращений и HTML.

Блоки шагов (их заготавливает движок в момент самого шага) лежат в журнале
заседания готовыми строками. Здесь они только собираются в файл.
"""
from fun_commands.sud import court_data as D

LINE = "─" * 40


def signed(n):
    return f"+{n}" if n >= 0 else f"-{abs(n)}"


# ───────────── Бросок словами ─────────────

def roll_line(roll, label="Бросок"):
    """«Бросок: 11 + 2 = 13 против порога 12 -> успех.»"""
    if roll.mod > 0:
        calc = f"{roll.natural} + {roll.mod} = {roll.total}"
    elif roll.mod < 0:
        calc = f"{roll.natural} - {abs(roll.mod)} = {roll.total}"
    else:
        calc = f"{roll.natural} (без поправок)"
    text = f"{label}: {calc} против порога {roll.dc} -> {D.BAND_WORDS[roll.band]}."
    if roll.natural == 20:
        text += " Выпала 20: это успех при любых поправках."
    elif roll.natural == 1:
        text += " Выпала 1: это провал при любых поправках."
    return text


def cap_note(roll):
    """Фраза о потолке поправки или пустая строка."""
    if not roll.capped:
        return ""
    side = "бонус" if roll.raw_mod > 0 else "штраф"
    return (f"{side} упёрся в предел ({signed(roll.mod)}): "
            f"по расчёту было бы {signed(roll.raw_mod)}, лишнее не засчиталось")


def influence_text(rolls, extra=()):
    """Одна строка «Что повлияло»: поправки броска(ов) и пояснения движка."""
    items = []
    for roll in rolls:
        items += [f"{signed(v)} {why}" for v, why in roll.parts]
        note = cap_note(roll)
        if note:
            items.append(note)
    items += [x for x in extra if x]
    items = list(dict.fromkeys(items))   # две проверки подряд с теми же поправками не дублируем
    return "; ".join(items) if items else "поправок не было"


def step_block(head, rolls, extra_influence=(), changes=(), before=(), after=()):
    """Готовый блок шага для протокола.

    head — «[Раунд 2 | Прокурор — давление]»; rolls — [(подпись, бросок)];
    before/after — дословные тексты и пояснения вокруг расчёта."""
    lines = list(before)
    for label, roll in rolls:
        lines.append(roll_line(roll, label))
    if rolls or extra_influence:
        lines.append("Что повлияло: " + influence_text([r for _, r in rolls], extra_influence) + ".")
    lines.append("Что изменилось: " + ("; ".join(changes) if changes else "ничего существенного") + ".")
    lines += list(after)
    return {"head": head, "lines": lines}


# ───────────── Присяжные словами ─────────────

TRAIT_WORDS = {
    "principled": ("уступчивый", "принципиальный"),
    "impressionable": ("хладнокровный", "впечатлительный"),
    "conflict": ("миролюбивый", "конфликтный"),
    "credulous": ("недоверчивый", "доверчивый"),
    "skeptic": ("не склонный сомневаться", "скептичный"),
    "biased": (None, "предвзятый"),
}


def trait_words(juror):
    """Заметные черты присяжного словами (крайние значения шкалы)."""
    out = []
    for trait, (low, high) in TRAIT_WORDS.items():
        value = juror["traits"][trait]
        if value >= 4:
            word = high
            if trait == "biased":
                if juror["bias_dir"] > 0:
                    word += " к обвинению"
                elif juror["bias_dir"] < 0:
                    word += " к оправданию"
                else:
                    continue
            out.append(word)
        elif value <= 2 and low:
            out.append(low)
    return out or ["без ярко выраженных черт"]


def lean_words(score, conf):
    """Склонность присяжного словами, без чисел."""
    firm = "твёрдо" if abs(score) >= 4 or conf >= 3 else "скорее"
    if score >= D.GUILTY_AT:
        return f"{firm} склонялся к обвинению"
    if score <= D.INNOCENT_AT:
        return f"{firm} склонялся к оправданию"
    if abs(score) < 0.6:
        return "не имел мнения"
    return "сомневался, ему не хватало оснований"


def move_words(delta):
    """Насколько сдвинулся присяжный."""
    size = abs(delta)
    if size < 0.25:
        return "почти не изменил мнения"
    if size < 0.8:
        return "чуть сдвинулся"
    if size < 1.6:
        return "заметно сдвинулся"
    return "сильно сдвинулся"


def direction_words(delta):
    return "в сторону обвинения" if delta > 0 else "в сторону оправдания"


# ───────────── Сборка файла ─────────────

def render_block(block):
    return block["head"] + "\n" + "\n".join(block["lines"])


def render(trial, header, summary):
    """Файл целиком: шапка, как читать, ход процесса, совещание, итог, сводка.

    header и summary — готовые списки строк от движка."""
    out = ["ПРОТОКОЛ СУДЕБНОГО ЗАСЕДАНИЯ", ""] + header
    out += [
        "",
        LINE,
        "КАК ЧИТАТЬ ПРОТОКОЛ",
        "Каждое действие проверяется броском d20: к выпавшему числу добавляются поправки (+2 / -1),",
        "и сумма сравнивается с порогом дела. Достигли порога - успех, нет - провал.",
        "Выпавшая 20 - всегда успех, выпавшая 1 - всегда провал, что бы ни говорили поправки.",
        f"Суммарная поправка не выходит за предел {D.MOD_CAP} в обе стороны.",
        "Баллы - условная мера силы довода: успех даёт 1, уверенный успех 2, критический 3,",
        "провал 0, критический провал минус 1. Улики и экспертизы дают баллы по своему весу.",
        "В конце каждого раунда судья сравнивает баллы сторон и выдаёт поправки на следующий.",
    ]
    sections = [("trial", "ХОД ПРОЦЕССА"), ("jury", "СОВЕЩАНИЕ ПРИСЯЖНЫХ"), ("end", "ГОЛОСОВАНИЕ И ВЕРДИКТ")]
    for key, title in sections:
        blocks = [b for b in trial.log if b.get("sec") == key]
        if not blocks:
            continue
        out += ["", LINE, title, ""]
        out.append("\n\n".join(render_block(b) for b in blocks))
    if summary:
        out += ["", LINE, "СВОДКА МАТЕРИАЛОВ"] + summary
    return "\n".join(out).rstrip() + "\n"
