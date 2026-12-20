"""Тексты тамагочи. Без привязки к полу питомца: везде «питомец»."""
import random

STAGE_NAMES = {
    "egg": "Яйцо",
    "baby": "Малыш",
    "teen": "Подросток",
    "adult": "Взрослый",
    "elder": "Старейшина",
}

STATE_LABELS = {
    "healthy": "Здоровый",
    "sad": "Грустный",
    "weak": "Ослабленный",
    "sick": "Больной",
    "dying": "При смерти",
    "dead": "Мёртв",
}

STATE_DESCRIPTIONS = {
    "healthy": [
        "Бодр, сыт и доволен жизнью. Чат его кормит болтовнёй.",
        "Глаза горят, хвост (или что там у него) трубой.",
        "Чувствует себя отлично и подслушивает все ваши сплетни.",
    ],
    "sad": [
        "Заскучал. Чату пора бы поговорить побольше.",
        "Вздыхает и поглядывает на тишину в чате.",
        "Не жалуется, но явно ждёт, когда его развеселят разговорами.",
    ],
    "weak": [
        "Еле держится на ногах. Тишина в чате его подтачивает.",
        "Слабеет с каждым часом тишины.",
        "Лежит и смотрит в одну точку. Напишите что-нибудь!",
    ],
    "sick": [
        "Плохо себя чувствует. Ему срочно нужны ваши сообщения.",
        "Бледный, слабый, кашляет эхом из пустого чата.",
        "Болеет от одиночества. Лекарство одно: живой разговор.",
    ],
    "dying": [
        "Держится из последних сил. Ещё немного тишины, и всё.",
        "Едва дышит. Только общение может его спасти.",
        "Еле слышно шепчет: «пишите хоть что-нибудь…»",
    ],
    "dead": [
        "Покоится с миром.",
    ],
}

REACTIONS = {
    "feed": {
        "ok": [
            "Питомец {name} с аппетитом чавкает.",
            "{name} съел всё до крошки и облизывается.",
            "{name} довольно хрустит угощением.",
        ],
        "bad": [
            "{name} едва откусил кусочек и грустно вздохнул.",
            "{name} слабо жуёт. Аппетита почти нет.",
        ],
    },
    "pet": {
        "ok": [
            "{name} жмурится и мурлычет от удовольствия.",
            "{name} подставляет макушку: ещё!",
            "{name} растаял от ласки.",
        ],
        "bad": [
            "{name} слабо улыбается в ответ на поглаживание.",
            "{name} тихо тянется к руке.",
        ],
    },
    "play": {
        "ok": [
            "{name} носится за мячиком и сияет.",
            "{name} прыгает и требует продолжения игры.",
            "{name} устроил в чате маленький праздник.",
        ],
        "bad": [
            "{name} попробовал поиграть, но быстро устал.",
            "{name} вяло катает мячик лапой.",
        ],
    },
}

ACTION_TITLES = {"feed": "Кормление", "pet": "Поглаживание", "play": "Игра"}

NO_PET = (
    "🥚 У этого чата ещё нет питомца.\n"
    "Он будет общим для всех участников и живёт, пока в чате общаются.\n\n"
    "Чтобы завести его, напишите: /питомец завести"
)
NO_PET_ALIVE_HINT = "Заведите нового: /питомец завести"
ALREADY_HAS = "🐾 У чата уже есть питомец. Его карточка выше."
NEEDS_PET = "🥚 В чате нет живого питомца. Завести: /питомец завести"
BORN = "🥚 В чате появился питомец: {name}!\nОн пока яйцо. Общайтесь, чтобы он вылупился и вырос."
NO_PILLOW = "Для картинки нужен Pillow: pkg install python-pillow"

DEATH = (
    "🕯 Питомец {name} умер.\n"
    "Чат слишком долго молчал.\n\n"
    "Прожил: {age} · уровень {level} · {stage}\n"
    "Завести нового питомца: /питомец завести"
)
LAST_DEAD = "🕯 Прошлый питомец: {name}, прожил {age}, уровень {level}.\n\n"


def describe(state):
    return random.choice(STATE_DESCRIPTIONS[state])


def reaction(kind, state, name):
    group = "bad" if state in ("sick", "dying") else "ok"
    return random.choice(REACTIONS[kind][group]).format(name=name)


def need_line(age):
    """Что нужно, чтобы питомец не слабел. Пока требования почти не выросли, строка пустая."""
    from . import engine
    if engine.age_params(age)["score"] < 1.25:
        return ""
    msgs, people = engine.need_summary(age)
    return f"Чтобы не слабеть, нужно около {msgs} сообщений за 20 минут от {people}+ человек."


def caption(view):
    text = (
        f"🐾 {view['name']}\n"
        f"{STAGE_NAMES[view['stage']]} · уровень {view['level']} · опыт {view['xp']}\n"
        f"❤ {view['hp']}/100 · {STATE_LABELS[view['state']]}\n\n"
        f"{describe(view['state'])}"
    )
    extra = need_line(view["age"]) if view["state"] != "dead" else ""
    return f"{text}\n\n{extra}" if extra else text


# ───────────── уход ─────────────

COOLDOWN_WHAT = {"feed": "кормить", "pet": "гладить", "play": "играть с питомцем"}


def format_wait(seconds):
    minutes = max(1, -(-int(seconds) // 60))
    if minutes >= 60:
        return "1 ч"
    return f"{minutes} мин"


def cooldown_text(kind, name, wait):
    return f"⏳ {name} пока не готов: {COOLDOWN_WHAT[kind]} снова можно через {format_wait(wait)}."


def interaction_text(kind, state, name, xp_gain):
    return f"{reaction(kind, state, name)}\n✨ +{xp_gain} опыта"


# ───────────── редкие уведомления о самочувствии ─────────────

NOTICES = {
    "warn": [
        "🤒 {name} занемог ({hp}/100). {need}",
        "🤧 {name} слабеет ({hp}/100). {need}",
    ],
    "crit": [
        "🚨 {name} на грани ({hp}/100). Пишите срочно, иначе не дотянет. {need}",
        "🆘 {name} при смерти ({hp}/100). Ещё немного тишины, и всё. {need}",
    ],
    "recover": [
        "💚 {name} оклемался ({hp}/100). Не расслабляйтесь.",
        "🌿 {name} пришёл в себя ({hp}/100). Продолжайте болтать.",
    ],
    "recover_elder": [
        "💚 {name} отдышался ({hp}/100). Старость не радость: держите темп.",
    ],
}


def notice_text(notice, name):
    kind = notice["kind"]
    key = "recover_elder" if kind == "recover" and notice.get("stage") == "elder" else kind
    need = f"Чтобы не слабеть, нужно около {notice['need_msgs']} сообщений за 20 минут от {notice['need_users']}+ человек."
    return random.choice(NOTICES[key]).format(name=name, hp=notice["hp"], need=need)


# ───────────── /killpet ─────────────

NO_PET_TO_KILL = "🔪 Убивать некого: в чате нет живого питомца."

KILL_STORIES = [
    "{name} даже пикнуть не успел: его схватили за шкирку и прогнали через мясорубку. С другого конца "
    "вылезли шесть аккуратных котлет и один глаз, который ещё минуту укоризненно моргал.",
    "{name} лопнул, как перезрелый арбуз. Кишки гирляндой повисли на люстре, ковёр стал красным навсегда, "
    "а один зуб до сих пор катится по полу и стучит о плинтус.",
    "Топор вошёл в {name} по самую рукоятку. Брызнуло так, что обои сменили цвет, а из угла ещё долго "
    "доносилось бульканье.",
    "{name} разобрали на запчасти без наркоза. Лапы лежат в миске, хвост висит на гвоздике, "
    "а лужа на полу уже учится быть озером.",
    "Бензопила взвыла один раз. Потолок теперь в красных веснушках, на стене остался силуэт {name} "
    "в натуральную величину, и он всё ещё слегка дёргается.",
    "{name} сплющило катком: остался блин с глазами и тихое «хлюп». Соскрести его можно, "
    "но лопатой, и лучше всем чатом.",
]


def kill_report(view):
    story = random.choice(KILL_STORIES).format(name=view["name"])
    return (
        f"🔪 Питомец {view['name']} убит.\n\n{story}\n\n"
        f"Прожил: {format_age_short(view['age'])} · уровень {view['level']} · {STAGE_NAMES[view['stage']]}\n"
        "Завести нового: /питомец завести"
    )


def format_age_short(seconds):
    from .engine import format_age
    return format_age(seconds)


# ───────────── взросление ─────────────

HATCHED = "🐣 Питомец {name} вылупился!"
GREW = "🌱 Питомец {name} вырос! Теперь он {stage}!"
STAGE_NOUNS = {"baby": "малыш", "teen": "подросток", "adult": "взрослый", "elder": "старейшина"}


def evolution_text(name, stage, age=None):
    if stage == "baby":
        return HATCHED.format(name=name)
    text = GREW.format(name=name, stage=STAGE_NOUNS.get(stage, STAGE_NAMES.get(stage, stage).lower()))
    if stage in ("adult", "elder") and age is not None and need_line(age):
        text += "\n" + OLDER_HARDER + " " + need_line(age)
    return text


OLDER_HARDER = "С возрастом жить труднее."


# ───────────── кладбище ─────────────

GRAVEYARD_EMPTY = "🪦 На кладбище этого чата пока пусто: ни один питомец ещё не умер."
GRAVEYARD_SHOW = 15


def graveyard_text(rows):
    """rows: записи из архива, свежие первыми."""
    import time as _time
    from .engine import format_age
    if not rows:
        return GRAVEYARD_EMPTY
    lived = lambda r: r["died_at"] - r["born_at"]
    best = max(rows, key=lived)
    lines = [
        "🪦 Кладбище питомцев",
        f"Похоронено: {len(rows)} · рекорд: {best['name']} ({format_age(lived(best))})",
        "",
    ]
    for i, r in enumerate(rows[:GRAVEYARD_SHOW], 1):
        date = _time.strftime("%d.%m.%Y", _time.localtime(r["died_at"]))
        lines.append(f"{i}. {r['name']} · {STAGE_NAMES.get(r['stage'], r['stage'])}, ур. {r['level']} · "
                     f"прожил {format_age(lived(r))} · † {date}")
    if len(rows) > GRAVEYARD_SHOW:
        lines.append(f"…и ещё {len(rows) - GRAVEYARD_SHOW}")
    return "\n".join(lines)
