# -*- coding: utf-8 -*-
"""Браки, усыновление и семейное древо.

Команды:
  /брак [@user]      предложить вступить в брак (или ответом на сообщение)
  /да, /нет          ответ на предложение
  /развод            расторгнуть брак (достаточно желания одного)
  /усыновить [@user] супружеская пара усыновляет участника (нужно согласие только усыновляемого)
  /разусыновить      только создатель: снять с участника всех родителей (брак остаётся)
  /стереть           только создатель: полностью стереть участника из родословной чата
  /родословная       общее древо чата: все семьи на одной картинке (на странице есть кнопка «Моя семья»)
  /браки             список всех браков чата: дата и срок в днях/часах
  /мойбрак [@user]   профиль брака
  /пол [м|ж|сброс]   пол для подписей в древе (муж, жена, отец, дочь…)
  /сирота            добровольно стать сиротой и переехать в приют (нужно подтверждение)
  /несирота          выйти из приюта (нужно подтверждение)
  /приют [страница]  список приюта чата; сирот из приюта усыновляет любая пара без их согласия

Родство считается только по записям бота (усыновления) и не зависит от брака:
развод не рвёт родственные связи и не делает детей сиротами, а новый супруг
родителя не становится родителем его детей автоматически: новая пара может
усыновить ребёнка прошлого брака, тогда новый супруг запишется приёмным
родителем (отчим/мачеха), а прежние родители останутся. Все браки (в том числе расторгнутые)
хранятся в истории: бывшего супруга усыновить нельзя.
Если жених и невеста
связаны близким родством, это «кровосмешение»: шанс регистрации брака
показывается сразу и зависит от репутации того, кто делает предложение
(чем она ниже, тем шанс выше).
"""

import asyncio
import html
import io
import random
import re
import shutil
import sqlite3
import time
from collections import namedtuple
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger
from fun_commands.family_image import normalize_theme

log = get_logger("marriage")

DB = Path(__file__).with_name("marriage.db")

# ── Настройки (меняй здесь) ─────────────────────────────
PROPOSAL_TTL = 300        # сек: сколько живёт предложение
PROPOSAL_COOLDOWN = 60    # сек между предложениями одного человека
INCEST_COOLDOWN = 3600    # сек до новой попытки после неудачного «кровосмешения»
MAX_PARENTS = 2           # максимум основных родителей (пара, усыновившая первой)
MAX_STEP_PARENTS = 2      # максимум приёмных родителей (отчим/мачеха) сверх основных
DEFAULT_TREE_THEME = "light"   # тема картинок древа по умолчанию: light или dark
LABEL_DEPTH = 8           # на сколько поколений считать подписи родства
# Базовый шанс (%) регистрации кровосмесительного брака при репутации 0.
# Уровень родства: 3 — самое близкое, 1 — дальнее.
INCEST_BASE = {3: 20, 2: 20, 1: 20}
REP_STEP = 1.5            # +/- к шансу за каждый пункт репутации (ниже репутация → выше шанс)
REP_CLAMP = 30            # репутация учитывается в пределах ±этого значения
CHANCE_MIN = 1            # шанс всегда в этих пределах, %
CHANCE_MAX = 95
TREE_DEPTH = 3            # сколько поколений вверх и вниз показывать в личном древе
TREE_MAX_LINES = 40
CHAT_TREE_MAX_PEOPLE = 0   # сколько людей рисовать в /родословная (0 = всех)
CHAT_TREE_MAX_SIDE = 12000  # предел длинной стороны картинки /родословная, px
TREE_DOCUMENT_SIDE = 1600  # картинка крупнее этого (или тяжелее 5 МБ) уходит файлом, а не фото
SEND_HTML_TREE = True      # древо отправляется HTML-страницей (PNG только если HTML не вышел)
CHAT_TREE_MAX_LINES = 0    # длина текстового древа /родословная (0 = без обрезки)
ADOPT_BONUS = 2.0         # + к репутации каждому из родителей за усыновление сироты
ADOPT_BONUS_COOLDOWN = 7 * 86400   # за одного и того же сироту бонус не чаще, сек
SHELTER_BONUS = 1.0       # + к репутации каждому из родителей за усыновление из приюта
SHELTER_PAGE_SIZE = 10    # сколько людей показывать на странице /приют
SHELTER_NEED_BOTH = True  # усыновление из приюта подтверждают оба супруга (False — только тот, кто подал заявку)
FREE_CHILDREN = 3         # сколько детей у пары можно усыновить без броска
LARGE_BASE = 30           # базовый шанс (%) усыновить ещё одного, если детей уже FREE_CHILDREN и больше
LARGE_REP_STEP = 1.5      # +/- к шансу за пункт репутации пары (выше репутация → выше шанс, ниже → ниже)
LARGE_COOLDOWN = 3600     # сек до новой попытки после неудачного броска
MAX_CHILDREN = 11         # максимум детей у одного участника (в том числе приёмных)
LARGE_DROP = 3            # на сколько % падает шанс за каждого следующего ребёнка после FREE_CHILDREN
# ────────────────────────────────────────────────────────

Relation = namedtuple("Relation", "label tier")


# ═══════════ База данных ═══════════

@contextmanager
def session():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def init_db():
    with session() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS people (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS marriages (
                chat_id INTEGER NOT NULL,
                user_a INTEGER NOT NULL,
                user_b INTEGER NOT NULL,
                since INTEGER NOT NULL,
                incest INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (chat_id, user_a, user_b)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS parents (
                chat_id INTEGER NOT NULL,
                child_id INTEGER NOT NULL,
                parent_id INTEGER NOT NULL,
                since INTEGER NOT NULL,
                PRIMARY KEY (chat_id, child_id, parent_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS orphans (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                since INTEGER NOT NULL,
                ex_parents TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS orphan_bonus (
                chat_id INTEGER NOT NULL,
                child_id INTEGER NOT NULL,
                paid_at INTEGER NOT NULL,
                PRIMARY KEY (chat_id, child_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS shelter (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                since INTEGER NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS parent_kinds (
                chat_id INTEGER NOT NULL,
                child_id INTEGER NOT NULL,
                parent_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                PRIMARY KEY (chat_id, child_id, parent_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS user_prefs (
                user_id INTEGER PRIMARY KEY,
                gender TEXT,
                theme TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS marriage_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_a INTEGER NOT NULL,
                user_b INTEGER NOT NULL,
                married_at INTEGER NOT NULL,
                divorced_at INTEGER
            )
        """)
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_marriage_history_pair "
            "ON marriage_history (chat_id, user_a, user_b)"
        )
        migrated = migrate_marriage_history(db)
        if migrated:
            log.info("Действующие браки перенесены в историю: %s", migrated)
        reset = reset_all_genders_once(db)
        if reset:
            log.info("Пол сброшен у участников (один раз): %s", reset)


def reset_all_genders_once(db):
    """Один раз за всё время сбрасывает заданный пол у всех участников (все подписи — нейтральные).

    Сколько человек сброшено, столько и возвращает. Отметка об этом лежит в таблице app_flags, поэтому
    при следующих запусках бота пол, который люди задают командой /пол, уже не трогается.
    """
    db.execute("CREATE TABLE IF NOT EXISTS app_flags (name TEXT PRIMARY KEY)")
    if db.execute("SELECT 1 FROM app_flags WHERE name='gender_reset_v1'").fetchone():
        return 0
    cur = db.execute("UPDATE user_prefs SET gender=NULL WHERE gender IS NOT NULL")
    db.execute("INSERT INTO app_flags (name) VALUES ('gender_reset_v1')")
    return cur.rowcount


def migrate_marriage_history(db):
    """Каждому действующему браку без открытой записи в истории создаёт её (с датой брака).

    Безопасно при повторном запуске. Историю уже расторгнутых браков восстановить
    нечем (запись о них удалялась), поэтому она не придумывается.
    """
    cur = db.execute(
        "INSERT INTO marriage_history (chat_id, user_a, user_b, married_at, divorced_at) "
        "SELECT m.chat_id, m.user_a, m.user_b, m.since, NULL FROM marriages m "
        "WHERE NOT EXISTS ("
        "  SELECT 1 FROM marriage_history h "
        "  WHERE h.chat_id=m.chat_id AND h.user_a=m.user_a AND h.user_b=m.user_b "
        "  AND h.divorced_at IS NULL)"
    )
    return cur.rowcount


def remember(db, chat_id, user_id, name):
    db.execute(
        "INSERT INTO people (chat_id, user_id, name) VALUES (?, ?, ?) "
        "ON CONFLICT(chat_id, user_id) DO UPDATE SET name=excluded.name",
        (chat_id, user_id, name),
    )


def name_of(db, chat_id, user_id):
    row = db.execute(
        "SELECT name FROM people WHERE chat_id=? AND user_id=?",
        (chat_id, user_id),
    ).fetchone()
    return row["name"] if row else f"Участник {user_id}"


def mention(db, chat_id, user_id):
    """Имя со ссылкой на профиль (участник получит уведомление)."""
    return (
        f'<a href="tg://user?id={user_id}">'
        f"{html.escape(name_of(db, chat_id, user_id))}</a>"
    )


def plain(db, chat_id, user_id):
    """Имя без ссылки (для древа, чтобы не пинговать всех подряд)."""
    return html.escape(name_of(db, chat_id, user_id))


def spouse_of(db, chat_id, user_id):
    """(id партнёра, кровосмесительный ли брак) или None."""
    row = db.execute(
        "SELECT user_a, user_b, incest FROM marriages "
        "WHERE chat_id=? AND (user_a=? OR user_b=?)",
        (chat_id, user_id, user_id),
    ).fetchone()
    if not row:
        return None
    partner = row["user_b"] if row["user_a"] == user_id else row["user_a"]
    return partner, bool(row["incest"])


def load_parents(db, chat_id):
    """{ребёнок: {родители}} для всего чата."""
    result = {}
    for row in db.execute(
        "SELECT child_id, parent_id FROM parents WHERE chat_id=?", (chat_id,)
    ):
        result.setdefault(row["child_id"], set()).add(row["parent_id"])
    return result


def load_parent_kinds(db, chat_id):
    """{(ребёнок, родитель): "step"} для приёмных родителей (отчим/мачеха).

    Остальные связи обычные. Записи без связи в parents (устаревшие) не считаются.
    """
    return {
        (row["child_id"], row["parent_id"]): row["kind"]
        for row in db.execute(
            "SELECT k.child_id, k.parent_id, k.kind FROM parent_kinds k "
            "JOIN parents p ON p.chat_id=k.chat_id AND p.child_id=k.child_id "
            "AND p.parent_id=k.parent_id WHERE k.chat_id=?",
            (chat_id,),
        )
    }


def invert(parents):
    """{родитель: {дети}}."""
    children = {}
    for child, plist in parents.items():
        for parent in plist:
            children.setdefault(parent, set()).add(child)
    return children


# ═══════════ Родство и шанс ═══════════

def ancestors(parents, user_id, limit=8):
    """{предок: на сколько поколений выше} (минимальная глубина)."""
    found = {}
    frontier = {user_id}
    for depth in range(1, limit + 1):
        nxt = set()
        for person in frontier:
            for parent in parents.get(person, ()):
                if parent not in found:
                    found[parent] = depth
                    nxt.add(parent)
        if not nxt:
            break
        frontier = nxt
    return found


def relation(parents, a, b):
    """Родство a и b или None. tier: 3 — самое близкое, 1 — дальнее."""
    if a == b:
        return None
    anc_a = ancestors(parents, a)
    anc_b = ancestors(parents, b)

    # Прямая линия (родитель, дедушка, прадед…)
    depth = anc_a.get(b) or anc_b.get(a)
    if depth:
        if depth == 1:
            return Relation("родитель и ребёнок", 3)
        if depth == 2:
            return Relation("дедушка/бабушка и внук/внучка", 2)
        return Relation("прямые предок и потомок", 2)

    common = set(anc_a) & set(anc_b)
    if not common:
        return None
    da, db_ = min(((anc_a[c], anc_b[c]) for c in common), key=sum)
    total = da + db_

    if (da, db_) == (1, 1):
        shared = len(parents.get(a, set()) & parents.get(b, set()))
        if shared >= 2:
            return Relation("брат и сестра", 3)
        return Relation("сводные брат и сестра", 2)
    if total == 3:
        return Relation("дядя/тётя и племянник/племянница", 2)
    if total == 4:
        return Relation("двоюродная родня", 1)
    return None


def incest_chance(tier, balance):
    """Шанс (%) регистрации кровосмесительного брака. Чем ниже репутация, тем выше."""
    rep = max(-REP_CLAMP, min(REP_CLAMP, balance))
    chance = INCEST_BASE.get(tier, INCEST_BASE[3]) - rep * REP_STEP
    return int(max(CHANCE_MIN, min(CHANCE_MAX, round(chance))))


def large_family_chance(balance, kids=FREE_CHILDREN):
    """Шанс (%) усыновить ещё одного ребёнка: чем выше репутация пары, тем выше,
    а с каждым следующим ребёнком после FREE_CHILDREN ниже на LARGE_DROP."""
    rep = max(-REP_CLAMP, min(REP_CLAMP, balance))
    chance = LARGE_BASE - LARGE_DROP * max(0, kids - FREE_CHILDREN) + rep * LARGE_REP_STEP
    return int(max(CHANCE_MIN, min(CHANCE_MAX, round(chance))))


def couple_children(db, chat_id, a, b):
    """Дети этой пары (у которых оба родителя — a и b)."""
    children = invert(load_parents(db, chat_id))
    return children.get(a, set()) & children.get(b, set())


# ═══════════ Настройки участника: пол и тема древа ═══════════

GENDER_WORDS = {
    "м": "m", "муж": "m", "мужской": "m", "мужчина": "m", "парень": "m", "m": "m", "male": "m",
    "ж": "f", "жен": "f", "женский": "f", "женщина": "f", "девушка": "f", "f": "f", "female": "f",
    "нет": "n", "нейтрально": "n", "нейтр": "n", "неважно": "n", "n": "n",
    "сброс": "reset", "авто": "reset", "auto": "reset", "reset": "reset",
}
GENDER_TITLE = {"m": "мужской", "f": "женский", "n": "не указывать"}

def get_prefs(db, user_id):
    """(пол, тема): пол m|f|n или None, тема light|dark или None."""
    row = db.execute(
        "SELECT gender, theme FROM user_prefs WHERE user_id=?", (user_id,)
    ).fetchone()
    return (row["gender"], row["theme"]) if row else (None, None)


def set_pref(db, user_id, field_name, value):
    if field_name not in ("gender", "theme"):
        raise ValueError(field_name)
    db.execute(
        f"INSERT INTO user_prefs (user_id, {field_name}) VALUES (?, ?) "
        f"ON CONFLICT(user_id) DO UPDATE SET {field_name}=excluded.{field_name}",
        (user_id, value),
    )


def gender_of(db, chat_id, user_id):
    """«m», «f» или None: только то, что человек сам задал командой /пол; по имени пол не угадывается."""
    stored, _theme = get_prefs(db, user_id)
    return stored if stored in ("m", "f") else None


def tree_theme(db, user_id, word=None):
    """Тема картинки: слово из команды, иначе сохранённая у участника, иначе по умолчанию."""
    from fun_commands.family_image import normalize_theme
    return (normalize_theme(word)
            or normalize_theme(get_prefs(db, user_id)[1])
            or normalize_theme(DEFAULT_TREE_THEME) or "light")


def year_of(ts):
    return time.localtime(ts).tm_year


def date_span(married_at, divorced_at):
    """«01.03.2024–05.04.2025» (если брак и развод в один день — одна дата)."""
    first, last = format_date(married_at), format_date(divorced_at)
    return first if first == last else f"{first}–{last}"


def year_span(married_at, divorced_at):
    """«2025» или «2024–2025»."""
    first, last = year_of(married_at), year_of(divorced_at)
    return str(first) if first == last else f"{first}–{last}"


def load_exes(db, chat_id):
    """Бывшие браки: [(a, b, married_at, divorced_at)], a < b.

    По каждой паре берётся последний развод; пары, которые сейчас снова
    в браке, не входят (они нарисуются как действующий брак).
    """
    current = {
        (row["user_a"], row["user_b"])
        for row in db.execute(
            "SELECT user_a, user_b FROM marriages WHERE chat_id=?", (chat_id,))
    }
    last = {}
    for row in db.execute(
        "SELECT user_a, user_b, married_at, divorced_at FROM marriage_history "
        "WHERE chat_id=? AND divorced_at IS NOT NULL ORDER BY divorced_at, id",
        (chat_id,),
    ):
        pair = (min(row["user_a"], row["user_b"]), max(row["user_a"], row["user_b"]))
        if pair in current:
            continue
        last[pair] = (pair[0], pair[1], row["married_at"], row["divorced_at"])
    return sorted(last.values(), key=lambda e: (e[3], e[0], e[1]))


def reputation_balance(chat_id, user_id):
    """Баланс репутации (плюсы − минусы) из модуля reputation; при сбое 0."""
    try:
        from fun_commands.reputation import get_balance
        return float(get_balance(chat_id, user_id))
    except Exception:
        log.warning("Не удалось получить репутацию %s", user_id, exc_info=True)
        return 0.0


def give_reputation(chat_id, user_id, amount, source="marriage", reason=""):
    """Начисление (amount < 0 — списание) через интерфейс репутации; False при сбое."""
    try:
        from fun_commands.reputation import grant
        grant(chat_id, user_id, amount, source=source, reason=reason)
        return True
    except Exception:
        log.warning("Не удалось начислить бонус %s", user_id, exc_info=True)
        return False


# ═══════════ Операции над браками и семьёй ═══════════

def create_marriage(db, chat_id, a, b, incest):
    for user in (a, b):
        if in_shelter(db, chat_id, user):
            raise ValueError(f"участник {user} живёт в приюте и не может вступать в брак")
    lo, hi = sorted((a, b))
    now = int(time.time())
    db.execute(
        "INSERT INTO marriages (chat_id, user_a, user_b, since, incest) "
        "VALUES (?, ?, ?, ?, ?)",
        (chat_id, lo, hi, now, int(incest)),
    )
    db.execute(
        "INSERT INTO marriage_history (chat_id, user_a, user_b, married_at, divorced_at) "
        "VALUES (?, ?, ?, ?, NULL)",
        (chat_id, lo, hi, now),
    )


def ever_married(db, chat_id, a, b):
    """Состояли ли a и b в браке друг с другом хоть раз (в этом чате), в том числе сейчас."""
    lo, hi = sorted((a, b))
    for table in ("marriage_history", "marriages"):
        if db.execute(
            f"SELECT 1 FROM {table} WHERE chat_id=? AND user_a=? AND user_b=? LIMIT 1",
            (chat_id, lo, hi),
        ).fetchone():
            return True
    return False


def end_marriage(db, chat_id, user_id):
    """Расторгает брак, возвращает id бывшего партнёра или None.

    Родство не затрагивается: связи в parents остаются, дети не становятся сиротами.
    Запись о браке остаётся в истории с датой расторжения.
    """
    info = spouse_of(db, chat_id, user_id)
    if not info:
        return None
    partner = info[0]
    lo, hi = sorted((user_id, partner))
    now = int(time.time())
    closed = db.execute(
        "UPDATE marriage_history SET divorced_at=? "
        "WHERE chat_id=? AND user_a=? AND user_b=? AND divorced_at IS NULL",
        (now, chat_id, lo, hi),
    ).rowcount
    if not closed:
        # у действующего брака нет открытой записи (база не мигрирована): берём дату из брака
        row = db.execute(
            "SELECT since FROM marriages WHERE chat_id=? AND user_a=? AND user_b=?",
            (chat_id, lo, hi),
        ).fetchone()
        db.execute(
            "INSERT INTO marriage_history "
            "(chat_id, user_a, user_b, married_at, divorced_at) VALUES (?, ?, ?, ?, ?)",
            (chat_id, lo, hi, row["since"], now),
        )
    db.execute(
        "DELETE FROM marriages WHERE chat_id=? AND user_a=? AND user_b=?",
        (chat_id, lo, hi),
    )
    return partner


def generations_from(db, chat_id, start, parents=None):
    """{участник: поколение относительно start} по родству и бракам (в том числе бывшим).

    Родители на поколение выше (-1), дети ниже (+1), супруги в том же ряду.
    Берутся только те, кто связан с start семейными связями.
    """
    if parents is None:
        parents = load_parents(db, chat_id)
    links = {}

    def link(a, b, shift):
        links.setdefault(a, []).append((b, shift))
        links.setdefault(b, []).append((a, -shift))

    for child, plist in parents.items():
        for parent in plist:
            link(child, parent, -1)
    for table in ("marriages", "marriage_history"):
        for row in db.execute(
            f"SELECT user_a, user_b FROM {table} WHERE chat_id=?", (chat_id,)
        ):
            link(row["user_a"], row["user_b"], 0)
    level = {start: 0}
    queue = [start]
    while queue:
        person = queue.pop()
        for other, shift in links.get(person, ()):
            if other not in level:
                level[other] = level[person] + shift
                queue.append(other)
    return level


def children_count(db, chat_id, user_id):
    """Сколько у участника детей всего (родных, от прошлых браков и приёмных)."""
    return db.execute(
        "SELECT COUNT(DISTINCT child_id) FROM parents WHERE chat_id=? AND parent_id=?",
        (chat_id, user_id),
    ).fetchone()[0]


def adopt_error(db, chat_id, p1, p2, child):
    """Почему усыновление невозможно (текст) или None, если можно."""
    if child in (p1, p2):
        return "Усыновить самого себя или супруга нельзя."
    for parent in (p1, p2):
        already = db.execute(
            "SELECT 1 FROM parents WHERE chat_id=? AND child_id=? AND parent_id=?",
            (chat_id, child, parent),
        ).fetchone()
        if not already and children_count(db, chat_id, parent) >= MAX_CHILDREN:
            return f"У одного из родителей уже максимум детей: {MAX_CHILDREN}."
    parents = load_parents(db, chat_id)
    if child in ancestors(parents, p1) or child in ancestors(parents, p2):
        return "Нельзя усыновить собственного предка."
    for parent in (p1, p2):
        if generations_from(db, chat_id, parent, parents).get(child, 0) < 0:
            return "Нельзя усыновить представителя старшего поколения."
    existing = parents.get(child, set())
    spouse = spouse_of(db, chat_id, child)
    if spouse and existing:
        return "Этот участник состоит в браке, и у него уже есть родители."
    if existing:
        # Вариант «отчим/мачеха»: у ребёнка уже есть родитель из этой пары,
        # второй из пары становится приёмным родителем.
        present = existing & {p1, p2}
        if len(present) != 1:
            return "У этого участника уже есть родители."
        kinds = load_parent_kinds(db, chat_id)
        step_now = sum(1 for (c, _p), k in kinds.items() if c == child and k == "step")
        main_now = len(existing) - step_now
        if main_now > MAX_PARENTS or step_now + 1 > MAX_STEP_PARENTS:
            return "У этого участника уже максимум родителей."
    if ever_married(db, chat_id, p1, child) or ever_married(db, chat_id, p2, child):
        return "Нельзя усыновить бывшего супруга или супругу."
    if spouse:
        # Женатого/замужнюю без родителей усыновить можно, но брак не должен
        # внезапно стать кровосмесительным (например, усыновили сестру/брата супруга).
        after = {k: set(v) for k, v in parents.items()}
        after[child] = {p1, p2}
        if relation(after, child, spouse[0]) and not relation(parents, child, spouse[0]):
            return "После усыновления супруги оказались бы близкими родственниками."
    return None


def step_parent_of_pair(db, chat_id, p1, p2, child):
    """Кто из пары станет приёмным родителем (отчимом/мачехой), или None, если усыновление обычное."""
    existing = load_parents(db, chat_id).get(child, set())
    present = existing & {p1, p2}
    if existing and len(present) == 1:
        return ({p1, p2} - present).pop()
    return None


def _insert_parents(db, chat_id, p1, p2, child, now):
    has_parents = db.execute(
        "SELECT 1 FROM parents WHERE chat_id=? AND child_id=? LIMIT 1",
        (chat_id, child),
    ).fetchone()
    for parent in (p1, p2):
        added = db.execute(
            "INSERT OR IGNORE INTO parents (chat_id, child_id, parent_id, since) "
            "VALUES (?, ?, ?, ?)",
            (chat_id, child, parent, now),
        ).rowcount
        if not added:
            continue                       # уже был родителем: связь не меняем
        if has_parents:
            db.execute(
                "INSERT OR REPLACE INTO parent_kinds (chat_id, child_id, parent_id, kind) "
                "VALUES (?, ?, ?, 'step')",
                (chat_id, child, parent),
            )
        else:
            db.execute(
                "DELETE FROM parent_kinds WHERE chat_id=? AND child_id=? AND parent_id=?",
                (chat_id, child, parent),
            )


def create_adoption(db, chat_id, p1, p2, child):
    """Оформляет усыновление. True, если усыновили сироту и положен бонус к репутации."""
    now = int(time.time())
    _insert_parents(db, chat_id, p1, p2, child, now)
    row = db.execute(
        "SELECT ex_parents FROM orphans WHERE chat_id=? AND user_id=?",
        (chat_id, child),
    ).fetchone()
    if not row:
        return False
    db.execute(
        "DELETE FROM orphans WHERE chat_id=? AND user_id=?", (chat_id, child)
    )
    former = {int(x) for x in row["ex_parents"].split(",") if x}
    if p1 in former or p2 in former:
        return False                      # своего бывшего ребёнка «за бонус» не берут
    paid = db.execute(
        "SELECT paid_at FROM orphan_bonus WHERE chat_id=? AND child_id=?",
        (chat_id, child),
    ).fetchone()
    if paid and now - paid["paid_at"] < ADOPT_BONUS_COOLDOWN:
        return False
    db.execute(
        "INSERT OR REPLACE INTO orphan_bonus (chat_id, child_id, paid_at) "
        "VALUES (?, ?, ?)",
        (chat_id, child, now),
    )
    return True


def remove_parents(db, chat_id, child):
    """Разусыновление: убирает у участника всех родителей (основных и приёмных).

    Возвращает список id бывших родителей. Браки, дети самого участника и история не трогаются.
    """
    old = sorted(load_parents(db, chat_id).get(child, ()))
    db.execute("DELETE FROM parents WHERE chat_id=? AND child_id=?", (chat_id, child))
    db.execute("DELETE FROM parent_kinds WHERE chat_id=? AND child_id=?", (chat_id, child))
    return old


def refresh_incest_flags(db, chat_id):
    """Брак, который без этих родственных связей уже не кровосмесительный, переписывается в обычный.

    Смотрит все браки чата с пометкой о кровосмешении (родство могло оборваться и у других людей).
    Возвращает список (user_a, user_b) переписанных браков. Обратного не делает: обычные браки
    кровосмесительными не становятся.
    """
    parents = load_parents(db, chat_id)
    fixed = []
    for row in db.execute(
        "SELECT user_a, user_b FROM marriages WHERE chat_id=? AND incest=1", (chat_id,)
    ).fetchall():
        if not relation(parents, row["user_a"], row["user_b"]):
            db.execute(
                "UPDATE marriages SET incest=0 WHERE chat_id=? AND user_a=? AND user_b=?",
                (chat_id, row["user_a"], row["user_b"]),
            )
            fixed.append((row["user_a"], row["user_b"]))
    return fixed


def erase_person(db, chat_id, user_id):
    """Полностью стирает человека из родословной чата.

    Убирает его самого, браки (действующие и историю), связи с родителями и детьми, приют и сиротство.
    Остальные люди остаются; брак, переставший быть кровосмесительным, переписывается в обычный.
    Возвращает словарь с числом удалённых записей. Пол и тема (общие для всех чатов) не трогаются.
    """
    cnt = {}
    both = (chat_id, user_id, user_id)
    cnt["браков"] = db.execute(
        "DELETE FROM marriages WHERE chat_id=? AND (user_a=? OR user_b=?)", both).rowcount
    cnt["истории браков"] = db.execute(
        "DELETE FROM marriage_history WHERE chat_id=? AND (user_a=? OR user_b=?)", both).rowcount
    cnt["связей родства"] = db.execute(
        "DELETE FROM parents WHERE chat_id=? AND (child_id=? OR parent_id=?)", both).rowcount
    db.execute(
        "DELETE FROM parent_kinds WHERE chat_id=? AND (child_id=? OR parent_id=?)", both)
    db.execute("DELETE FROM orphan_bonus WHERE chat_id=? AND child_id=?", (chat_id, user_id))
    db.execute("DELETE FROM orphans WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    db.execute("DELETE FROM shelter WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    # в списках бывших родителей у других сирот его тоже не должно остаться
    for row in db.execute(
        "SELECT user_id, ex_parents FROM orphans WHERE chat_id=?", (chat_id,)
    ).fetchall():
        ids = [x for x in row["ex_parents"].split(",") if x]
        left = [x for x in ids if x != str(user_id)]
        if len(left) != len(ids):
            db.execute(
                "UPDATE orphans SET ex_parents=? WHERE chat_id=? AND user_id=?",
                (",".join(left), chat_id, row["user_id"]),
            )
    cnt["человек"] = db.execute(
        "DELETE FROM people WHERE chat_id=? AND user_id=?", (chat_id, user_id)).rowcount
    cnt["исправлено браков"] = len(refresh_incest_flags(db, chat_id))
    return cnt


# ═══════════ Приют (добровольное сиротство) ═══════════

def _begin_write(db):
    """Берёт блокировку записи заранее: проверка и изменение идут как одна операция."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")


def in_shelter(db, chat_id, user_id):
    return db.execute(
        "SELECT 1 FROM shelter WHERE chat_id=? AND user_id=?", (chat_id, user_id)
    ).fetchone() is not None


def orphan_entry_error(db, chat_id, user_id):
    """Почему нельзя объявить себя сиротой (текст) или None."""
    if in_shelter(db, chat_id, user_id):
        return "Ты уже в приюте."
    if spouse_of(db, chat_id, user_id):
        return "Ты состоишь в браке: сначала /развод."
    if load_parents(db, chat_id).get(user_id):
        return "У тебя уже есть родители: сиротой может стать только тот, у кого их нет."
    return None


def leave_error(db, chat_id, user_id):
    """Почему нельзя выйти из приюта (текст) или None."""
    if in_shelter(db, chat_id, user_id):
        return None
    if load_parents(db, chat_id).get(user_id):
        return "Тебя уже усыновили: статус изменить нельзя."
    return "Ты не в приюте."


def enter_shelter(db, chat_id, user_id):
    """Принимает в приют. Возвращает текст ошибки или None."""
    _begin_write(db)
    error = orphan_entry_error(db, chat_id, user_id)
    if error:
        return error
    db.execute(
        "INSERT INTO shelter (chat_id, user_id, since) VALUES (?, ?, ?)",
        (chat_id, user_id, int(time.time())),
    )
    return None


def leave_shelter(db, chat_id, user_id):
    """Выход из приюта. Родственные связи не трогает. Возвращает текст ошибки или None."""
    _begin_write(db)
    error = leave_error(db, chat_id, user_id)
    if error:
        return error
    db.execute(
        "DELETE FROM shelter WHERE chat_id=? AND user_id=?", (chat_id, user_id)
    )
    return None


def adopt_from_shelter(db, chat_id, p1, p2, child):
    """Усыновление сироты из приюта без его согласия.

    Возвращает (ошибка или None, положен ли бонус к репутации). Всё в одной транзакции:
    сирота «занимается» удалением из приюта, поэтому усыновить его может только одна пара.
    """
    _begin_write(db)
    info = spouse_of(db, chat_id, p1)
    if not info or info[0] != p2:
        return "Состав семьи изменился.", False
    gone = "Этот участник уже не в приюте: его усыновили или он сам вышел."
    if not in_shelter(db, chat_id, child):
        return gone, False
    error = adopt_error(db, chat_id, p1, p2, child)
    if error:
        return error, False
    claimed = db.execute(
        "DELETE FROM shelter WHERE chat_id=? AND user_id=?", (chat_id, child)
    ).rowcount
    if claimed != 1:
        return gone, False
    now = int(time.time())
    _insert_parents(db, chat_id, p1, p2, child, now)
    db.execute(
        "DELETE FROM orphans WHERE chat_id=? AND user_id=?", (chat_id, child)
    )
    paid = db.execute(
        "SELECT paid_at FROM orphan_bonus WHERE chat_id=? AND child_id=?",
        (chat_id, child),
    ).fetchone()
    if paid and now - paid["paid_at"] < ADOPT_BONUS_COOLDOWN:
        return None, False
    db.execute(
        "INSERT OR REPLACE INTO orphan_bonus (chat_id, child_id, paid_at) "
        "VALUES (?, ?, ?)",
        (chat_id, child, now),
    )
    return None, SHELTER_BONUS > 0


def list_shelter(db, chat_id):
    """Приют чата: давние первыми."""
    return db.execute(
        "SELECT user_id, since FROM shelter WHERE chat_id=? ORDER BY since, user_id",
        (chat_id,),
    ).fetchall()


def render_shelter(db, chat_id, page=1):
    rows = list_shelter(db, chat_id)
    if not rows:
        return "🏠 ПРИЮТ\n\nПриют пуст. Стать сиротой: /сирота"
    pages = (len(rows) + SHELTER_PAGE_SIZE - 1) // SHELTER_PAGE_SIZE
    page = max(1, min(page, pages))
    start = (page - 1) * SHELTER_PAGE_SIZE
    lines = [f"🏠 ПРИЮТ ({len(rows)})", ""]
    for i, row in enumerate(rows[start:start + SHELTER_PAGE_SIZE], start + 1):
        lines.append(f"{i}. {plain(db, chat_id, row['user_id'])}")
        lines.append(
            f"    🆔 {row['user_id']} · 📅 с {format_date(row['since'])}"
        )
    lines.append("")
    if pages > 1:
        lines.append(f"📄 Страница {page} из {pages}. Другая: /приют <номер>")
    lines.append(
        f"🎁 За усыновление из приюта каждый из родителей получает "
        f"+{SHELTER_BONUS:g} к репутации."
    )
    lines.append("Усыновить: /усыновить (ответом или @username). Согласие сироты не нужно.")
    return "\n".join(lines)


def marriage_shelter_error(db, chat_id, *user_ids):
    """Текст, если кто-то из участников живёт в приюте (брак им недоступен), иначе None."""
    for user in user_ids:
        if in_shelter(db, chat_id, user):
            return (
                f"{mention(db, chat_id, user)} живёт в приюте и не может вступать в брак. "
                "Выйти из приюта: /несирота."
            )
    return None


# ═══════════ Древо ═══════════

def _branch(db, chat_id, person, mapping, depth, prefix, lines):
    people = sorted(mapping.get(person, ()), key=lambda x: name_of(db, chat_id, x))
    for i, other in enumerate(people):
        last = i == len(people) - 1
        lines.append(f"{prefix}{'└' if last else '├'} {plain(db, chat_id, other)}")
        if depth > 1:
            _branch(db, chat_id, other, mapping, depth - 1,
                    prefix + ("  " if last else "│ "), lines)


def render_tree(db, chat_id, user_id):
    parents = load_parents(db, chat_id)
    children = invert(parents)
    lines = ["🌳 СЕМЕЙНОЕ ДРЕВО", f"👤 {plain(db, chat_id, user_id)}", ""]
    empty = True

    spouse = spouse_of(db, chat_id, user_id)
    if spouse:
        empty = False
        mark = "  ⚠️ кровосмесительный брак" if spouse[1] else ""
        lines.append(f"💍 Супруг(а): {plain(db, chat_id, spouse[0])}{mark}")
        lines.append("")

    exes = [e for e in load_exes(db, chat_id) if user_id in e[:2]]
    if exes:
        empty = False
        names = ", ".join(
            f"{plain(db, chat_id, a if b == user_id else b)} ({year_span(m, d)})"
            for a, b, m, d in exes
        )
        lines.append(f"💔 Бывшие: {names}")
        lines.append("")

    if parents.get(user_id):
        empty = False
        lines.append("👪 Родители и предки:")
        _branch(db, chat_id, user_id, parents, TREE_DEPTH, "", lines)
        lines.append("")

    siblings = {}
    for parent in parents.get(user_id, ()):
        for kid in children.get(parent, ()):
            if kid != user_id:
                siblings[kid] = siblings.get(kid, 0) + 1
    if siblings:
        empty = False
        lines.append("🧑‍🤝‍🧑 Братья и сёстры:")
        items = sorted(siblings, key=lambda x: name_of(db, chat_id, x))
        for i, sib in enumerate(items):
            half = " (сводный)" if siblings[sib] < len(parents[user_id]) else ""
            branch = "└" if i == len(items) - 1 else "├"
            lines.append(f"{branch} {plain(db, chat_id, sib)}{half}")
        lines.append("")

    if children.get(user_id):
        empty = False
        lines.append("👶 Дети и потомки:")
        _branch(db, chat_id, user_id, children, TREE_DEPTH, "", lines)
        lines.append("")

    if empty:
        lines.append("🌱 Пока пусто: ни брака, ни родни.")

    while lines and not lines[-1]:
        lines.pop()
    if len(lines) > TREE_MAX_LINES:
        lines = lines[:TREE_MAX_LINES] + ["…"]
    return "\n".join(lines)


def _by_gender(gen, male, female, neutral):
    return male if gen == "m" else female if gen == "f" else neutral


MAX_EXTRA_RELATIVES = 60   # сколько родственников по браку и боковых веток добавлять в личном древе


def role_labels(focus, parents, kinds, spouse, exes, gender, shown, spouses=None):
    """{id: подпись роли относительно focus}: муж, жена, отец, сын, брат, внучка…

    parents  {ребёнок: {родители}}; kinds {(ребёнок, родитель): "step"};
    spouse   id супруга(и) focus или None; exes — id бывших супругов focus;
    gender   функция id → "m" | "f" | None (None: нейтральная форма);
    shown    кто есть на картинке; spouses {id: партнёр} для подписей «муж/жена ребёнка».
    """
    labels = {}
    children = invert(parents)

    def put(pid, text):
        if pid in shown and pid != focus and pid not in labels:
            labels[pid] = text

    if spouse is not None:
        put(spouse, _by_gender(gender(spouse), "муж", "жена", "супруг(а)"))
    for ex in sorted(exes):
        put(ex, _by_gender(gender(ex), "бывший муж", "бывшая жена", "бывший(ая) супруг(а)"))

    for anc, depth in sorted(ancestors(parents, focus, LABEL_DEPTH).items(),
                             key=lambda kv: (kv[1], str(kv[0]))):
        gen = gender(anc)
        if depth == 1:
            if kinds.get((focus, anc)) == "step":
                text = _by_gender(gen, "отчим", "мачеха", "приёмный родитель")
            else:
                text = _by_gender(gen, "отец", "мать", "родитель")
        elif depth == 2:
            text = _by_gender(gen, "дедушка", "бабушка", "дедушка/бабушка")
        elif depth == 3:
            text = _by_gender(gen, "прадедушка", "прабабушка", "прадед/прабабушка")
        else:
            text = f"предок ({depth}-е колено)"
        put(anc, text)

    depth_of, frontier, depth = {}, [focus], 0
    while frontier and depth < LABEL_DEPTH:
        depth += 1
        nxt = []
        for person in frontier:
            for kid in sorted(children.get(person, ()), key=str):
                if kid != focus and kid not in depth_of:
                    depth_of[kid] = depth
                    nxt.append(kid)
        frontier = nxt
    for kid, depth in sorted(depth_of.items(), key=lambda kv: (kv[1], str(kv[0]))):
        gen = gender(kid)
        if depth == 1:
            if kinds.get((kid, focus)) == "step":
                text = _by_gender(gen, "пасынок", "падчерица", "приёмный ребёнок")
            else:
                text = _by_gender(gen, "сын", "дочь", "ребёнок")
        elif depth == 2:
            text = _by_gender(gen, "внук", "внучка", "внук/внучка")
        elif depth == 3:
            text = _by_gender(gen, "правнук", "правнучка", "правнук/правнучка")
        else:
            text = f"потомок ({depth}-е колено)"
        put(kid, text)

    mine = parents.get(focus, set())
    main_mine = {x for x in mine if kinds.get((focus, x)) != "step"}
    for other in sorted(shown, key=str):
        theirs = parents.get(other, set())
        if other == focus or not (mine & theirs):
            continue
        main_theirs = {x for x in theirs if kinds.get((other, x)) != "step"}
        full = bool(main_mine) and main_mine == main_theirs
        gen = gender(other)
        if full:
            text = _by_gender(gen, "брат", "сестра", "брат/сестра")
        else:
            text = _by_gender(gen, "сводный брат", "сводная сестра", "сводный брат/сестра")
        put(other, text)

    for kid in sorted(children.get(focus, ()), key=str):
        for co in sorted(parents.get(kid, ()), key=str):
            if co != focus:
                put(co, _by_gender(gender(co), "отец ребёнка", "мать ребёнка", "второй родитель"))

    for kid, depth in depth_of.items():
        partner = (spouses or {}).get(kid)
        if depth == 1 and partner is not None:
            put(partner, _by_gender(gender(partner), "муж ребёнка", "жена ребёнка", "супруг(а) ребёнка"))

    # ── Родня по браку и боковые ветви (то, что уже названо выше, не перезаписывается) ──
    fg = gender(focus)
    mine_set = set(mine)
    sp_parents = set(parents.get(spouse, ())) if spouse is not None else set()
    if spouse is not None:
        for par in sorted(sp_parents, key=str):
            if fg == "m":
                text = _by_gender(gender(par), "отец жены", "мать жены", "родитель жены")
            elif fg == "f":
                text = _by_gender(gender(par), "отец мужа", "мать мужа", "родитель мужа")
            else:
                text = _by_gender(gender(par), "родитель супруга", "родитель супруги",
                                  "родитель супруга(и)")
            put(par, text)
        for sib in sorted(shown, key=str):
            if sib in (focus, spouse) or not (sp_parents & set(parents.get(sib, ()))):
                continue
            g = gender(sib)
            if fg == "m":
                text = _by_gender(g, "брат жены", "сестра жены", "брат/сестра жены")
            elif fg == "f":
                text = _by_gender(g, "брат мужа", "сестра мужа", "брат/сестра мужа")
            else:
                text = _by_gender(g, "брат супруга(и)", "сестра супруга(и)", "брат/сестра супруга(и)")
            put(sib, text)

    sibs = {o for o in shown if o != focus and mine_set & set(parents.get(o, ()))}
    for s in sorted(sibs, key=str):
        partner = (spouses or {}).get(s)
        if partner is not None:
            put(partner, _by_gender(gender(partner), "муж брата/сестры", "жена брата/сестры", "супруг(а) брата/сестры"))
        for kid in sorted(children.get(s, ()), key=str):
            put(kid, _by_gender(gender(kid), "племянник", "племянница", "племянник/племянница"))

    for par in sorted(main_mine, key=str):
        for gp in sorted(parents.get(par, ()), key=str):
            for unc in sorted(children.get(gp, ()), key=str):
                if unc == par or unc == focus or unc in mine_set:
                    continue
                put(unc, _by_gender(gender(unc), "дядя", "тётя", "дядя/тётя"))
                partner = (spouses or {}).get(unc)
                if partner is not None and partner not in mine_set:
                    put(partner, _by_gender(gender(partner), "дядя", "тётя", "дядя/тётя"))
                for cz in sorted(children.get(unc, ()), key=str):
                    put(cz, _by_gender(gender(cz), "двоюродный брат", "двоюродная сестра",
                                       "двоюродный брат/сестра"))

    for kid, depth in sorted(depth_of.items(), key=lambda kv: str(kv[0])):
        partner = (spouses or {}).get(kid)
        if partner is None:
            continue
        if depth == 1:
            for par in sorted(parents.get(partner, ()), key=str):
                if par != focus and par != spouse:
                    put(par, _by_gender(gender(par), "отец супруга ребёнка", "мать супруга ребёнка", "родитель супруга ребёнка"))
        elif depth == 2:
            kg = gender(kid)
            who = "внука" if kg == "m" else "внучки" if kg == "f" else "внука/внучки"
            put(partner, _by_gender(gender(partner), "муж", "жена", "супруг(а)") + " " + who)
    return labels


def normalize_tree_theme(word):
    from fun_commands.family_image import normalize_theme
    return normalize_theme(word) or "light"


def tree_extras(db, chat_id, shown):
    """Данные для пометок на картинке: приёмные связи, бывшие браки, годы действующих браков."""
    kinds = {
        pair: kind for pair, kind in load_parent_kinds(db, chat_id).items()
        if pair[0] in shown and pair[1] in shown
    }
    exes = [
        (a, b, date_span(married, divorced))
        for a, b, married, divorced in load_exes(db, chat_id)
        if a in shown and b in shown
    ]
    notes = {
        (row["user_a"], row["user_b"]): f"с {format_date(row['since'])}"
        for row in list_marriages(db, chat_id)
        if row["user_a"] in shown and row["user_b"] in shown
    }
    return kinds, exes, notes


def marriage_times(db, chat_id, shown):
    """{(a, b): момент вступления в брак с точностью до секунды} для действующих и бывших браков.

    Нужен только для нумерации поколений на схеме; на странице показывается дата, как раньше.
    """
    times = {}
    for row in list_marriages(db, chat_id):
        if row["user_a"] in shown and row["user_b"] in shown:
            pair = (min(row["user_a"], row["user_b"]), max(row["user_a"], row["user_b"]))
            times[pair] = row["since"]
    for a, b, married, _divorced in load_exes(db, chat_id):
        if a in shown and b in shown:
            pair = (min(a, b), max(a, b))
            times[pair] = min(married, times.get(pair, married))
    return times


def tree_events(db, chat_id, shown):
    """События для ленты и ползунка времени на странице древа (TREE_SITE_V1).

    Список [время, вид, [id…]], старые первыми. Виды: «m» брак (a, b), «x» развод (a, b),
    «a» усыновление (ребёнок, затем родители). Берутся только события тех, кто есть на схеме.
    """
    shown = set(shown)
    events, married = [], set()
    for row in db.execute(
        "SELECT user_a, user_b, married_at, divorced_at FROM marriage_history WHERE chat_id=?",
        (chat_id,),
    ).fetchall():
        a, b = row["user_a"], row["user_b"]
        if a in shown and b in shown:
            events.append([int(row["married_at"]), "m", [a, b]])
            married.add((a, b, int(row["married_at"])))
            if row["divorced_at"]:
                events.append([int(row["divorced_at"]), "x", [a, b]])
    for row in db.execute(
        "SELECT user_a, user_b, since FROM marriages WHERE chat_id=?", (chat_id,)
    ).fetchall():
        a, b = row["user_a"], row["user_b"]
        if a in shown and b in shown and (a, b, int(row["since"])) not in married:
            events.append([int(row["since"]), "m", [a, b]])
    adoptions = {}
    for row in db.execute(
        "SELECT child_id, parent_id, since FROM parents WHERE chat_id=? ORDER BY since, parent_id",
        (chat_id,),
    ).fetchall():
        if row["child_id"] in shown and row["parent_id"] in shown:
            adoptions.setdefault((row["child_id"], int(row["since"])), []).append(row["parent_id"])
    for (child, since), plist in adoptions.items():
        events.append([since, "a", [child] + plist])
    order = {"m": 0, "a": 1, "x": 2}
    events.sort(key=lambda e: (e[0], order[e[1]], e[2]))
    return events[-1000:]


def incest_kin(db, chat_id, shown):
    """{(a, b): (кем a приходится b, кем b приходится a)} для кровосмесительных браков."""
    from fun_commands.kinship import pair_kin

    parents, kinds = load_parents(db, chat_id), load_parent_kinds(db, chat_id)
    result = {}
    for row in list_marriages(db, chat_id):
        a, b = sorted((row["user_a"], row["user_b"]))
        if row["incest"] and a in shown and b in shown:
            result[(a, b)] = pair_kin(parents, kinds, a, b, lambda p: gender_of(db, chat_id, p))
    return result


def collect_family(db, chat_id, user_id, theme=None):
    """Данные для картинки древа или None, если у участника нет ни семьи, ни родни."""
    from fun_commands.family_image import clean_name

    parents = load_parents(db, chat_id)
    children = invert(parents)
    level = {user_id: 0}

    for anc, depth in ancestors(parents, user_id, TREE_DEPTH).items():
        level.setdefault(anc, -depth)

    frontier, depth = {user_id}, 0
    while frontier and depth < TREE_DEPTH:
        depth += 1
        nxt = set()
        for person in frontier:
            for kid in children.get(person, ()):
                if kid not in level:
                    level[kid] = depth
                    nxt.add(kid)
        frontier = nxt

    for parent in parents.get(user_id, ()):
        for kid in children.get(parent, ()):
            level.setdefault(kid, 0)

    # Родня по браку и боковые ветви: родители и братья/сёстры супруга(и), дяди/тёти,
    # двоюродные, племянники. Нужны для подписей (мать жены, брат жены, дядя...).
    extras = set()
    step_kinds = load_parent_kinds(db, chat_id)

    def _add(pid, lvl):
        if pid not in level and len(extras) < MAX_EXTRA_RELATIVES:
            level[pid] = lvl
            extras.add(pid)

    own = spouse_of(db, chat_id, user_id)
    if own:
        for par in sorted(parents.get(own[0], ()), key=str):
            _add(par, -1)
        for par in sorted(parents.get(own[0], ()), key=str):
            for sib in sorted(children.get(par, ()), key=str):
                if sib != own[0]:
                    _add(sib, 0)
    my_parents = {p for p in parents.get(user_id, ()) if step_kinds.get((user_id, p)) != "step"}
    for par in sorted(my_parents, key=str):
        for gp in sorted(parents.get(par, ()), key=str):
            for unc in sorted(children.get(gp, ()), key=str):
                if unc != par and unc != user_id and unc not in parents.get(user_id, ()):
                    _add(unc, -1)
    for unc in sorted([p for p in extras if level[p] == -1 and p not in parents.get(own[0] if own else None, ())], key=str):
        for cz in sorted(children.get(unc, ()), key=str):
            if cz != user_id:
                _add(cz, 0)
    for par in sorted(my_parents, key=str):
        for sib in sorted(children.get(par, ()), key=str):
            if sib != user_id:
                for nephew in sorted(children.get(sib, ()), key=str):
                    _add(nephew, 1)

    for pid in list(level):
        info = spouse_of(db, chat_id, pid)
        if info:
            level.setdefault(info[0], level[pid])

    # Бывшие супруги участника и второй родитель его детей: рядом с ним, в одном ряду
    ex_ids = set()
    for a, b, _married, _divorced in load_exes(db, chat_id):
        if user_id in (a, b):
            other = b if a == user_id else a
            ex_ids.add(other)
            level.setdefault(other, 0)
    for kid in children.get(user_id, ()):
        for co_parent in parents.get(kid, ()):
            level.setdefault(co_parent, 0)

    if len(level) <= 1:
        return None

    marriages, spouses = set(), {}
    for pid in list(level):
        info = spouse_of(db, chat_id, pid)
        if info and info[0] in level:
            partner, incest = info
            marriages.add((min(pid, partner), max(pid, partner), incest))
            spouses[pid] = partner

    shown = set(level)
    kinds, exes, notes = tree_extras(db, chat_id, shown)
    kinds_all = load_parent_kinds(db, chat_id)
    gender_cache = {}

    def gender(pid):
        if pid not in gender_cache:
            gender_cache[pid] = gender_of(db, chat_id, pid)
        return gender_cache[pid]

    info = spouse_of(db, chat_id, user_id)
    labels = role_labels(
        user_id, parents, kinds_all, info[0] if info else None, ex_ids, gender, shown, spouses)

    return {
        "focus": user_id,
        "title": "Семейное древо · " + clean_name(name_of(db, chat_id, user_id)),
        "people": {pid: name_of(db, chat_id, pid) for pid in level},
        "level": level,
        "parents": {
            c: [p for p in plist if p in level]
            for c, plist in parents.items()
            if c in level and any(p in level for p in plist)
        },
        "marriages": sorted(marriages),
        "kinds": kinds,
        "exes": exes,
        "marriage_notes": notes,
        "marriage_ts": marriage_times(db, chat_id, shown),
        "events": tree_events(db, chat_id, shown),
        "kin": incest_kin(db, chat_id, shown),
        "labels": labels,
        "genders": {pid: gender(pid) for pid in level},
        "theme": theme or tree_theme(db, user_id),
    }


def _legacy_levels(parents, marriages, people):
    """Простая раскладка по поколениям (запасной вариант, если семьи зациклены)."""
    cap = len(people)
    level = {p: 0 for p in people}
    for _ in range(cap + 1):
        changed = False
        for child, plist in parents.items():
            if not plist:
                continue
            want = min(max(level[p] for p in plist) + 1, cap)
            if level[child] < want:
                level[child] = want
                changed = True
        for a, b, inc in marriages:
            if inc or level[a] == level[b]:
                continue
            low, high = (a, b) if level[a] < level[b] else (b, a)
            if not parents.get(low):
                level[low] = level[high]
                changed = True
        if not changed:
            break
    return level


def chat_family_levels(parents, marriages):
    """{id: поколение} для всех, кто есть в родне или браках чата.

    Правила, чтобы древо читалось:
    - ребёнок стоит ниже обоих родителей;
    - супруги стоят в одном ряду (кроме брака предка с потомком), даже если
      у каждого свои родители: ветка с более ранним поколением сдвигается вниз,
      а не тянет через всю картинку линию брака;
    - у пары без родителей поколение берётся так, чтобы быть вплотную к детям,
      а все дети одной пары стоят в одном ряду.
    """
    people = set(parents)
    for plist in parents.values():
        people.update(plist)
    for a, b, _inc in marriages:
        people.update((a, b))
    if not people:
        return {}

    # Предки каждого (с защитой от циклов): брак предка с потомком в один ряд не собрать
    anc = {}

    def ancestors(p):
        if p in anc:
            return anc[p]
        anc[p] = set()          # заглушка на время обхода: цикл не зациклит
        found = set()
        for q in parents.get(p, ()):
            found.add(q)
            found |= ancestors(q)
        anc[p] = found
        return found

    for p in people:
        ancestors(p)

    # Блоки одного поколения: супруги
    root = {p: p for p in people}

    def find(p):
        while root[p] != p:
            root[p] = root[root[p]]
            p = root[p]
        return p

    for a, b, _inc in marriages:
        if a in anc[b] or b in anc[a]:
            continue
        root[find(a)] = find(b)

    unit = {p: find(p) for p in people}
    nodes = sorted(set(unit.values()), key=str)
    edges = set()
    for child, plist in parents.items():
        for parent in plist:
            if unit[parent] != unit[child]:
                edges.add((unit[parent], unit[child]))
    kids = {u: set() for u in nodes}
    has_parent = set()
    for parent_u, child_u in edges:
        kids[parent_u].add(child_u)
        has_parent.add(child_u)

    cap = len(nodes) + 2

    def relax(level):
        for _ in range(cap):
            changed = False
            for parent_u, child_u in edges:
                if level[child_u] < level[parent_u] + 1:
                    level[child_u] = level[parent_u] + 1
                    changed = True
            if not changed:
                return True
        return False

    level = {u: 0 for u in nodes}
    if not relax(level):
        # поколения зациклены (родня «по кругу»): рисуем по-простому
        return _legacy_levels(parents, marriages, people)

    # Пары без родителей опускаем вплотную к детям; дети такой пары подтягиваются
    # к самому нижнему из них, и все стоят одним рядом
    roots = [u for u in nodes if u not in has_parent and kids[u]]
    for _ in range(4 * cap):
        moved = False
        for u in roots:
            want = max(level[c] for c in kids[u]) - 1
            if want > level[u]:
                level[u] = want
                moved = True
        if not relax(level) and not moved:
            break
        if not moved:
            break

    low = min(level.values())
    return {p: level[unit[p]] - low for p in people}


def collect_chat_family(db, chat_id, theme=None, limit=True):
    """Данные для общего древа чата или None, если в чате нет ни браков, ни родни.

    limit=False: без ограничения CHAT_TREE_MAX_PEOPLE (нужно для страниц династий)."""
    from fun_commands.family_image import clean_name

    parents = load_parents(db, chat_id)
    marriages = [
        (min(r["user_a"], r["user_b"]), max(r["user_a"], r["user_b"]), bool(r["incest"]))
        for r in list_marriages(db, chat_id)
    ]
    # Бывшие браки: берём те, где хотя бы один уже есть в древе, и ставим в тот же ряд
    in_tree = set(parents) | {x for plist in parents.values() for x in plist}
    for a, b, _inc in marriages:
        in_tree.update((a, b))
    ex_links = [
        (a, b, married, divorced)
        for a, b, married, divorced in load_exes(db, chat_id)
        if a in in_tree or b in in_tree
    ]
    level = chat_family_levels(
        parents, marriages + [(a, b, False) for a, b, _m, _d in ex_links])
    if not level:
        return None

    # Семьи: группы людей, связанных родством, браком или бывшим браком
    root = {p: p for p in level}

    def find(p):
        while root[p] != p:
            root[p] = root[root[p]]
            p = root[p]
        return p

    for child, plist in parents.items():
        for parent in plist:
            root[find(child)] = find(parent)
    for a, b, _inc in marriages:
        root[find(a)] = find(b)
    for a, b, _married, _divorced in ex_links:
        root[find(a)] = find(b)

    families = {}
    for p in level:
        families.setdefault(find(p), []).append(p)

    names = {p: name_of(db, chat_id, p) for p in level}
    ordered = sorted(
        families.values(),
        key=lambda f: (-len(f), min(clean_name(names[p]).lower() for p in f)),
    )

    shown, group, hidden = set(), {}, 0
    for fam in ordered:
        if limit and CHAT_TREE_MAX_PEOPLE and shown and len(shown) + len(fam) > CHAT_TREE_MAX_PEOPLE:
            hidden += len(fam)
            continue
        index = len(set(group.values()))
        for p in fam:
            group[p] = index
        shown.update(fam)

    kinds, exes, notes = tree_extras(db, chat_id, shown)
    return {
        "focus": None,
        "title": "Общее древо чата",
        "people": {p: names[p] for p in shown},
        "level": {p: level[p] for p in shown},
        "group": group,
        "parents": {
            c: [p for p in plist if p in shown]
            for c, plist in parents.items()
            if c in shown
        },
        "marriages": [m for m in marriages if m[0] in shown and m[1] in shown],
        "kinds": kinds,
        "exes": exes,
        "marriage_notes": notes,
        "marriage_ts": marriage_times(db, chat_id, shown),
        "events": tree_events(db, chat_id, shown),
        "kin": incest_kin(db, chat_id, shown),
        "genders": {p: gender_of(db, chat_id, p) for p in shown},
        "theme": theme or normalize_tree_theme(DEFAULT_TREE_THEME),
        "hidden": hidden,
        "max_side": CHAT_TREE_MAX_SIDE,
    }



# ───────────────────────── династии (DYNASTY_V1) ─────────────────────────

def dynasty_ids(parents, kinds, marriages, exes, user_id):
    """Династия человека: (кровные, супруги).

    Кровные: все предки и все потомки всех предков, в любом колене (усыновлённые считаются,
    отчимы и мачехи нет). Супруги: действующие и бывшие супруги кровных, которые сами не кровные.
    """
    def step(child, parent):
        return kinds.get((child, parent)) == "step"

    children = {}
    for child, plist in parents.items():
        for parent in plist:
            if not step(child, parent):
                children.setdefault(parent, set()).add(child)

    up, stack = {user_id}, [user_id]
    while stack:
        cur = stack.pop()
        for parent in parents.get(cur, ()):
            if parent not in up and not step(cur, parent):
                up.add(parent)
                stack.append(parent)

    blood, stack = set(up), list(up)
    while stack:
        cur = stack.pop()
        for kid in children.get(cur, ()):
            if kid not in blood:
                blood.add(kid)
                stack.append(kid)

    partners = {}
    for a, b, *_rest in list(marriages) + list(exes):
        partners.setdefault(a, set()).add(b)
        partners.setdefault(b, set()).add(a)
    spouses = set()
    for person in blood:
        spouses |= partners.get(person, set())
    return blood, spouses - blood


def _dynasty_title(full, blood):
    from fun_commands.family_image import clean_name

    kinds, parents = full.get("kinds") or {}, full.get("parents") or {}
    roots = [
        p for p in blood
        if not any(q in blood and kinds.get((p, q)) != "step" for q in parents.get(p, ()))
    ]
    names = sorted({clean_name(full["people"].get(p, "")) for p in roots} - {""}, key=str.lower)
    if not names:
        return "Династия"
    if len(names) == 1:
        return "Династия · " + names[0]
    if len(names) == 2:
        return "Династия · %s и %s" % tuple(names)
    return "Династия · %s, %s и ещё %d" % (names[0], names[1], len(names) - 2)


def dynasty_graph(full, ids, blood, title=None):
    """Граф страницы династии из полного графа чата: только ids, поколения считаются заново.

    Без «центра»: страница общая для всей династии, «это я» подсвечивается в самом браузере.
    """
    shown = set(ids)
    parents = {
        c: [p for p in plist if p in shown]
        for c, plist in (full.get("parents") or {}).items()
        if c in shown and any(p in shown for p in plist)
    }
    marriages = [m for m in full["marriages"] if m[0] in shown and m[1] in shown]
    exes = [e for e in (full.get("exes") or []) if e[0] in shown and e[1] in shown]
    level = chat_family_levels(parents, marriages + [(e[0], e[1], False) for e in exes])
    shown &= set(level)

    def pairs(mapping):
        return {k: v for k, v in (mapping or {}).items() if k[0] in shown and k[1] in shown}

    events = []
    for stamp, kind, who in full.get("events") or []:
        if kind == "a":
            kept = [who[0]] + [p for p in who[1:] if p in shown] if who[0] in shown else []
            if len(kept) > 1:
                events.append([stamp, kind, kept])
        elif all(p in shown for p in who):
            events.append([stamp, kind, who])

    return {
        "focus": None,
        "title": title or _dynasty_title(full, blood),
        "people": {p: full["people"][p] for p in shown},
        "level": {p: level[p] for p in shown},
        "parents": {c: [p for p in plist if p in shown] for c, plist in parents.items() if c in shown},
        "marriages": [m for m in marriages if m[0] in shown and m[1] in shown],
        "kinds": pairs(full.get("kinds")),
        "exes": [e for e in exes if e[0] in shown and e[1] in shown],
        "marriage_notes": pairs(full.get("marriage_notes")),
        "marriage_ts": pairs(full.get("marriage_ts")),
        "events": events,
        "kin": pairs(full.get("kin")),
        "genders": {p: g for p, g in (full.get("genders") or {}).items() if p in shown},
        "theme": full.get("theme"),
        "hidden": 0,
        "max_side": full.get("max_side"),
    }


def collect_dynasties(db, chat_id, theme=None, full=None):
    """Страницы династий чата: {"map": {id человека: имя страницы}, "pages": {имя: граф}} или None.

    Люди с одной и той же династией делят одну страницу. Имя страницы dНОМЕР (меньший id среди
    кровных; при совпадении добавляется _2, _3...). Страница лёгкая: на ней только эта династия.
    """
    full = full or collect_chat_family(db, chat_id, theme=theme, limit=False)
    if not full:
        return None
    parents, kinds = full.get("parents") or {}, full.get("kinds") or {}
    marriages, exes = full.get("marriages") or [], full.get("exes") or []
    groups = {}
    for pid in sorted(full["people"], key=str):
        blood, spouses = dynasty_ids(parents, kinds, marriages, exes, pid)
        ids = frozenset(blood | spouses)
        if len(ids) < 2:
            continue
        slot = groups.setdefault(ids, {"blood": blood, "owners": []})
        slot["owners"].append(pid)

    order = sorted(groups.items(), key=lambda kv: (str(min(kv[1]["blood"], key=str)), sorted(map(str, kv[0]))))
    taken, mapping, pages = set(), {}, {}
    for ids, slot in order:
        base = "d%s" % min(slot["blood"], key=str)
        name, n = base, 1
        while name in taken:
            n += 1
            name = "%s_%d" % (base, n)
        taken.add(name)
        for owner in slot["owners"]:
            mapping[owner] = name
        pages[name] = dynasty_graph(full, ids, slot["blood"])
        pages[name]["dynpage"] = name
    for graph in pages.values():
        graph["dyn"] = dict(mapping)
    return {"map": mapping, "pages": pages}


def render_chat_tree(graph):
    """Текстовое общее древо (запасной вариант, если картинку нарисовать нельзя)."""
    if graph is None:
        return "🌱 В чате пока нет ни браков, ни родни."

    people = graph["people"]
    group = graph["group"]
    parents = graph["parents"]
    children = invert(parents)
    spouse = {}
    for a, b, inc in graph["marriages"]:
        spouse[a] = (b, inc)
        spouse[b] = (a, inc)

    def name(p):
        return html.escape(people[p])

    ex_of = {}
    for a, b, span in graph.get("exes", ()):
        if a in people and b in people:
            ex_of.setdefault(a, []).append((b, span))
            ex_of.setdefault(b, []).append((a, span))

    def label(p):
        info = spouse.get(p)
        text = name(p)
        if info:
            mark = " ⚠️" if info[1] else ""
            text = f"{name(p)} 💍 {name(info[0])}{mark}"
        for other, span in ex_of.get(p, ()):
            text += f" 💔 {name(other)} ({span})"
        return text

    seen = set()
    lines = ["🌳 ОБЩЕЕ ДРЕВО ЧАТА"]

    def walk(person, prefix, last, top):
        partner = spouse.get(person, (None,))[0]
        seen.add(person)
        if partner is not None:
            seen.add(partner)
        if top:
            lines.append("")
            lines.append(f"👪 {label(person)}")
            child_prefix = ""
        else:
            lines.append(f"{prefix}{'└' if last else '├'} {label(person)}")
            child_prefix = prefix + ("  " if last else "│ ")

        kids = set(children.get(person, ()))
        if partner is not None:
            kids |= children.get(partner, set())
        picked, blocked = [], set()
        for kid in sorted(kids, key=lambda k: people[k].lower()):
            if kid in seen or kid in blocked:
                continue
            picked.append(kid)
            blocked.add(kid)
            if kid in spouse:
                blocked.add(spouse[kid][0])
        for i, kid in enumerate(picked):
            walk(kid, child_prefix, i == len(picked) - 1, False)

    roots = sorted(
        (p for p in people if not parents.get(p)),
        key=lambda p: (group[p], people[p].lower()),
    )
    for person in roots:
        if person in seen:
            continue
        info = spouse.get(person)
        if info and parents.get(info[0]) and info[0] not in seen:
            continue  # покажется рядом с супругом(ой) в его ветке
        walk(person, "", True, True)
    for person in sorted(people, key=lambda p: (group[p], people[p].lower())):
        if person not in seen:
            walk(person, "", True, True)

    if CHAT_TREE_MAX_LINES and len(lines) > CHAT_TREE_MAX_LINES:
        lines = lines[:CHAT_TREE_MAX_LINES] + ["…"]
    if graph.get("hidden"):
        lines.append("")
        lines.append(f"…и ещё людей в других семьях: {graph['hidden']}")
    return "\n".join(lines)


def tree_needs_file(png):
    """True, если картинку нужно слать документом: Telegram сжимает фото до ~1280 px."""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(png)) as im:
            width, height = im.size
    except Exception:
        return False
    longest, shortest = max(width, height), max(1, min(width, height))
    return (longest > TREE_DOCUMENT_SIDE or len(png) > 5 * 1024 * 1024
            or longest / shortest > 15)


def tree_text_file(text):
    """Текстовое древо как файл (в тексте нет HTML-экранирования)."""
    data = io.BytesIO(html.unescape(text).encode("utf-8"))
    data.name = "family_tree.txt"
    return data


# ═══════════ Предложения (живут в памяти) ═══════════

@dataclass
class Proposal:
    kind: str                 # "marry" | "adopt"
    chat_id: int
    proposer: int
    target: int               # жених/невеста или усыновляемый
    pending: set              # кто ещё должен ответить
    reply_to: int
    spouse: int = None        # для усыновления: второй родитель
    chance: int = None        # для кровосмешения: шанс, % (показан участникам)
    tier: int = None
    label: str = None
    created: float = field(default_factory=time.monotonic)
    task: object = None

    def expired(self):
        return time.monotonic() - self.created > PROPOSAL_TTL


_PENDING = {}                 # (chat_id, proposer) -> Proposal
_LAST_PROPOSAL = {}           # (chat_id, user_id) -> monotonic
_LARGE_BLOCK = {}             # (chat_id, user_id) -> monotonic, до какого момента нельзя усыновлять
_INCEST_BLOCK = {}            # (chat_id, user_id) -> monotonic, до какого момента нельзя


def drop(prop):
    key = (prop.chat_id, prop.proposer)
    if _PENDING.get(key) is prop:
        del _PENDING[key]
    task = prop.task
    if task is not None and task is not asyncio.current_task():
        task.cancel()


def drop_user_proposals(chat_id, user_id):
    """Аннулирует все живые предложения, где участвует user_id (предложивший, адресат, супруг)."""
    for key in list(_PENDING):
        prop = _PENDING.get(key)
        if prop and prop.chat_id == chat_id and user_id in (prop.proposer, prop.target, prop.spouse):
            drop(prop)


def find_for(chat_id, user_id):
    """Самое свежее живое предложение, на которое должен ответить user_id."""
    best = None
    for prop in list(_PENDING.values()):
        if prop.chat_id != chat_id:
            continue
        if prop.expired():
            drop(prop)
            continue
        if user_id in prop.pending and (best is None or prop.created > best.created):
            best = prop
    return best


def busy_with(chat_id, user_id, skip_proposer=None):
    """Живое предложение, в котором уже участвует user_id (кроме предложений skip_proposer), иначе None."""
    for prop in list(_PENDING.values()):
        if prop.chat_id != chat_id or prop.proposer == skip_proposer:
            continue
        if prop.expired():
            drop(prop)
            continue
        if user_id in prop.pending or user_id in (prop.proposer, prop.target, prop.spouse):
            return prop
    return None


def busy_text(chat_id, user_id, mention_text, skip_proposer=None):
    """Текст отказа, если у участника уже есть неразрешённое предложение, иначе None."""
    prop = busy_with(chat_id, user_id, skip_proposer)
    if prop is None:
        return None
    if user_id in prop.pending:
        return (f"⏳ {mention_text} сначала должен(на) разобраться с предыдущим предложением: "
                "ответить /да или /нет.")
    return f"⏳ {mention_text} сейчас занят(а) другим предложением. Подожди, пока оно решится."


# ═══════════ Даты и сроки ═══════════

def format_date(ts):
    return time.strftime("%d.%m.%Y", time.localtime(ts))


def format_datetime(ts):
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))


def format_duration(seconds):
    """«3 дн. 5 ч (всего 77 ч)», «5 ч», «менее часа»."""
    seconds = max(0, int(seconds))
    hours = seconds // 3600
    if hours < 1:
        return "менее часа"
    days, rest = divmod(hours, 24)
    if days == 0:
        return f"{hours} ч"
    text = f"{days} дн."
    if rest:
        text += f" {rest} ч"
    return f"{text} (всего {hours} ч)"


def list_marriages(db, chat_id):
    """Все браки чата: самые давние первыми."""
    return db.execute(
        "SELECT user_a, user_b, since, incest FROM marriages "
        "WHERE chat_id=? ORDER BY since, user_a",
        (chat_id,),
    ).fetchall()


LIST_LIMIT = 25           # сколько браков показывать в /браки


def render_marriage_list(db, chat_id, now=None):
    now = int(now if now is not None else time.time())
    rows = list_marriages(db, chat_id)
    if not rows:
        return "📖 РЕЕСТР БРАКОВ\n\n🕊 Пока ни одного брака. Начни первым: /брак"
    lines = [f"📖 РЕЕСТР БРАКОВ ({len(rows)})", ""]
    for i, row in enumerate(rows[:LIST_LIMIT], 1):
        mark = " ⚠️" if row["incest"] else ""
        lines.append(
            f"{i}. {plain(db, chat_id, row['user_a'])} + "
            f"{plain(db, chat_id, row['user_b'])}{mark}"
        )
        lines.append(
            f"    📅 с {format_date(row['since'])} · "
            f"⏳ {format_duration(now - row['since'])}"
        )
    if len(rows) > LIST_LIMIT:
        lines.append("")
        lines.append(f"…и ещё {len(rows) - LIST_LIMIT}")
    if any(r["incest"] for r in rows[:LIST_LIMIT]):
        lines.append("")
        lines.append("⚠️ — кровосмесительный брак")
    return "\n".join(lines)


def render_marriage_profile(db, chat_id, user_id, now=None):
    """Профиль брака участника (текст). Если не женат, короткий ответ."""
    now = int(now if now is not None else time.time())
    info = spouse_of(db, chat_id, user_id)
    me = plain(db, chat_id, user_id)
    if not info:
        return f"💍 {me} не состоит в браке."
    partner = info[0]
    lo, hi = sorted((user_id, partner))
    row = db.execute(
        "SELECT since, incest FROM marriages "
        "WHERE chat_id=? AND user_a=? AND user_b=?",
        (chat_id, lo, hi),
    ).fetchone()

    rows = list_marriages(db, chat_id)
    place = next(
        (i for i, r in enumerate(rows, 1)
         if (r["user_a"], r["user_b"]) == (lo, hi)),
        None,
    )

    parents = load_parents(db, chat_id)
    children = invert(parents)
    kids = sorted(
        children.get(user_id, set()) & children.get(partner, set()),
        key=lambda x: name_of(db, chat_id, x),
    )

    lines = [
        "💍 ПРОФИЛЬ БРАКА",
        f"👥 {me} + {plain(db, chat_id, partner)}",
        "",
        f"📅 Зарегистрирован: {format_datetime(row['since'])}",
        f"⏳ Вместе: {format_duration(now - row['since'])}",
    ]
    if place:
        lines.append(f"🏅 По стажу: №{place} из {len(rows)}")
    if row["incest"]:
        rel = relation(parents, user_id, partner)
        label = f" ({rel.label})" if rel else ""
        lines.append(f"⚠️ Кровосмесительный брак{label}")
    if kids:
        names = ", ".join(plain(db, chat_id, k) for k in kids)
        lines.append(f"👶 Усыновлённые ({len(kids)}): {names}")
    else:
        lines.append("👶 Усыновлённых нет")
    return "\n".join(lines)


# ═══════════ Тексты (стиль «ЗАГС») ═══════════

def minutes(seconds):
    return max(1, int(seconds // 60) + (1 if seconds % 60 else 0))


def user_name(user):
    return (
        getattr(user, "first_name", None)
        or getattr(user, "username", None)
        or "Участник"
    )


def is_real_user(obj):
    try:
        from telethon.tl.types import User
        return isinstance(obj, User)
    except Exception:
        return getattr(obj, "first_name", None) is not None


# ═══════════ Регистрация команд ═══════════

# ═══════════ Репутация и браки: голоса супругов и недели брака ═══════════
from datetime import datetime, timedelta, timezone

VOTE_AFTER_DIVORCE = 4 * 86400      # после развода бывшие супруги могут голосовать друг за друга через столько сек
ANNIV_HOUR, ANNIV_MINUTE = 10, 30   # время ежедневного списка юбиляров (МСК)
ANNIV_BASE = 2.0                    # бонус каждому из пары за первую неделю брака
ANNIV_STEP = 0.5                    # прибавка к бонусу за каждую следующую дату
ANNIV_MAX = 8.0                     # потолок бонуса
_MSK = timezone(timedelta(hours=3))


def _anniversary_days():
    """{день брака: номер даты}: 7, 18, 33, 52... Каждый следующий промежуток на ~полнедели длиннее
    (7, 11, 15, 19... дней: первая дата через неделю, вторая ещё через полторы недели с небольшим)."""
    out, days, gap, n = {}, 0, 7, 0
    while days < 20000:
        days += gap
        n += 1
        out[days] = n
        gap = 11 if gap == 7 else gap + 4
    return out


ANNIV_DAYS = _anniversary_days()

ANNIV_NAMES = (
    "Ромашковая свадьба", "Пельменная свадьба", "Тапочная свадьба", "Борщевая свадьба",
    "Плюшевая свадьба", "Мармеладная свадьба", "Пледовая свадьба", "Самоварная свадьба",
    "Сковородная свадьба", "Бархатная свадьба", "Чайная свадьба", "Вафельная свадьба",
    "Медовая свадьба", "Янтарная свадьба", "Хрустальная свадьба", "Серебряная свадьба",
)
ANNIV_NAMES_INCEST = (
    "Фамильная свадьба", "Свадьба «все свои»", "Свадьба с общими бабушками",
    "Корнеплодная свадьба", "Свадьба перепутанных веток", "Свадьба двойной фамилии",
    "Свадьба семейного подряда", "Наследственная свадьба", "Свадьба узловатого древа",
    "Свадьба «осторожно, ветки»",
)


def anniversary_title(n, incest):
    names = ANNIV_NAMES_INCEST if incest else ANNIV_NAMES
    if n <= len(names):
        return names[n - 1]
    return ("Запретная свадьба №%d" if incest else "Легендарная свадьба №%d") % n


def anniversary_amount(n, incest):
    """Плюс обоим супругам; в кровосмесительном браке вместо плюса минус."""
    amount = min(ANNIV_MAX, ANNIV_BASE + ANNIV_STEP * (n - 1))
    return -amount if incest else amount


def vote_blocker(chat_id, voter_id, target_id):
    """Для репутации: супруги не голосуют друг за друга, бывшие — первые 4 дня после развода."""
    try:
        with session() as db:
            info = spouse_of(db, chat_id, voter_id)
            if info and info[0] == target_id:
                return (
                    "⚠️ {name}, за свою пару голосовать нельзя: ни плюс, ни минус. "
                    "Следующий шаг: его кувалдируют. Размашисто, с подогревом "
                    "и под стоячие овации чата 🔨"
                )
            lo, hi = sorted((voter_id, target_id))
            row = db.execute(
                "SELECT MAX(divorced_at) AS d FROM marriage_history "
                "WHERE chat_id=? AND user_a=? AND user_b=? AND divorced_at IS NOT NULL",
                (chat_id, lo, hi),
            ).fetchone()
            if row and row["d"]:
                left = row["d"] + VOTE_AFTER_DIVORCE - time.time()
                if left > 0:
                    return (
                        "⏳ {name}, вы недавно развелись: голосовать друг за друга "
                        "можно будет через " + format_duration(left) + "."
                    )
    except Exception:
        log.warning("Проверка голоса супруга не удалась", exc_info=True)
    return None


def _anniv_init(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS anniversaries ("
        "chat_id INTEGER NOT NULL, user_a INTEGER NOT NULL, user_b INTEGER NOT NULL, "
        "since INTEGER NOT NULL, n INTEGER NOT NULL, "
        "PRIMARY KEY (chat_id, user_a, user_b, since, n))"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS anniversary_state "
        "(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )


def _anniv_last_run():
    with session() as db:
        _anniv_init(db)
        row = db.execute("SELECT value FROM anniversary_state WHERE key='last_run'").fetchone()
        return row["value"] if row else None


def _anniv_set_last_run(day):
    with session() as db:
        _anniv_init(db)
        db.execute(
            "INSERT INTO anniversary_state (key, value) VALUES ('last_run', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (day,),
        )


def pay_anniversaries(today):
    """Начисляет бонусы за сегодняшние недели брака. Возвращает {chat_id: [строки списка]}."""
    batches = {}
    with session() as db:
        _anniv_init(db)
        rows = db.execute(
            "SELECT chat_id, user_a, user_b, since, incest FROM marriages ORDER BY chat_id, since"
        ).fetchall()
        for row in rows:
            days = (today - datetime.fromtimestamp(row["since"], _MSK).date()).days
            n = ANNIV_DAYS.get(days)
            if not n:
                continue
            chat, a, b = row["chat_id"], row["user_a"], row["user_b"]
            if db.execute(
                "SELECT 1 FROM anniversaries WHERE chat_id=? AND user_a=? AND user_b=? AND since=? AND n=?",
                (chat, a, b, row["since"], n),
            ).fetchone():
                continue
            incest = bool(row["incest"])
            amount = anniversary_amount(n, incest)
            reason = "неделя брака №%d" % n
            if not (give_reputation(chat, a, amount, reason=reason)
                    and give_reputation(chat, b, amount, reason=reason)):
                continue                        # не начислилось: попробуем в следующий заход
            db.execute(
                "INSERT OR IGNORE INTO anniversaries (chat_id, user_a, user_b, since, n) VALUES (?, ?, ?, ?, ?)",
                (chat, a, b, row["since"], n),
            )
            icon = "🧬" if incest else "💍"
            batches.setdefault(chat, []).append(
                f"{icon} {mention(db, chat, a)} + {mention(db, chat, b)}: "
                f"{anniversary_title(n, incest)}, {days} дн. вместе, {amount:+g} каждому к репутации"
            )
    return batches


async def run_anniversaries(client, today):
    loop = asyncio.get_running_loop()
    batches = await loop.run_in_executor(None, pay_anniversaries, today)
    for chat, lines in batches.items():
        header = "🎉 ЮБИЛЯРЫ ДНЯ\n"
        chunk, size = [header], len(header)
        parts = []
        for line in lines:
            if size + len(line) > 3500:
                parts.append("\n".join(chunk))
                chunk, size = [header], len(header)
            chunk.append(line)
            size += len(line) + 1
        parts.append("\n".join(chunk))
        for text in parts:
            try:
                await client.send_human_message(chat, text, parse_mode="html")
            except Exception:
                log.warning("Список юбиляров не отправлен в чат %s", chat, exc_info=True)
    _anniv_set_last_run(today.isoformat())
    if batches:
        log.info("Юбиляры дня: чатов %d", len(batches))


async def _anniversary_loop(client):
    while True:
        try:
            now = datetime.now(_MSK)
            due = now.replace(hour=ANNIV_HOUR, minute=ANNIV_MINUTE, second=0, microsecond=0)
            loop = asyncio.get_running_loop()
            last = await loop.run_in_executor(None, _anniv_last_run)
            if now >= due and last != now.date().isoformat():
                await run_anniversaries(client, now.date())
        except Exception:
            log.warning("Список юбиляров не выполнен", exc_info=True)
        await asyncio.sleep(60)


_ANNIV_TASK = None


def start_anniversaries(client):
    """Запускает ежедневный список юбиляров. Вызывать из async-контекста (main)."""
    global _ANNIV_TASK
    if _ANNIV_TASK is None or _ANNIV_TASK.done():
        _ANNIV_TASK = asyncio.get_running_loop().create_task(_anniversary_loop(client))
        log.info("Недели брака: список юбиляров каждый день в %02d:%02d МСК", ANNIV_HOUR, ANNIV_MINUTE)


def _register_reputation_hooks():
    try:
        from fun_commands import reputation
        reputation.register_vote_blocker(vote_blocker)
    except Exception:
        log.warning("Не удалось подключить запрет голосов супругов", exc_info=True)


def register_marriage(client):
    _register_reputation_hooks()
    init_db()

    _SAY_TASKS = set()

    async def say(event, text):
        # Отправка в фоне: иначе блок with session() держит блокировку БД всю паузу отправки.
        task = asyncio.ensure_future(event.client.send_human_message(
            event.chat_id, text, parse_mode="html", reply_to=event.id
        ))
        _SAY_TASKS.add(task)

        def _done(t):
            _SAY_TASKS.discard(t)
            if not t.cancelled() and t.exception():
                log.warning("Сообщение не отправлено: %s", t.exception())

        task.add_done_callback(_done)
        return None

    async def resolve_target(event, usage):
        """Участник из ответа на сообщение или @username; иначе подсказка."""
        reply = await event.get_reply_message()
        target = None
        if reply:
            target = await reply.get_sender()
        elif event.pattern_match.group(1):
            try:
                target = await client.get_entity(event.pattern_match.group(1))
            except Exception:
                await say(event, "❌ Не удалось найти участника.")
                return None
        if not is_real_user(target):
            await say(event, usage)
            return None
        try:
            target = await client.get_entity(target.id)
        except Exception:
            pass
        if getattr(target, "bot", False):
            await say(event, "🤖 С ботами в ЗАГС не принимаем.")
            return None
        return target

    async def expire(prop, text):
        try:
            await asyncio.sleep(PROPOSAL_TTL)
        except asyncio.CancelledError:
            return
        if _PENDING.get((prop.chat_id, prop.proposer)) is not prop:
            return
        del _PENDING[(prop.chat_id, prop.proposer)]
        try:
            await client.send_human_message(
                prop.chat_id, text, parse_mode="html", reply_to=prop.reply_to
            )
        except Exception:
            log.warning("Не удалось отправить сообщение об истечении", exc_info=True)

    def register(prop, expire_text):
        old = _PENDING.get((prop.chat_id, prop.proposer))
        if old is not None:
            drop(old)
        _PENDING[(prop.chat_id, prop.proposer)] = prop
        prop.task = asyncio.create_task(expire(prop, expire_text))

    # ── /брак ──

    @client.on(events.NewMessage(
        pattern=r"^/брак(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def propose_marriage(event):
        if not event.is_group:
            return

        sender = await event.get_sender()
        if not is_real_user(sender):
            return
        target = await resolve_target(
            event,
            "💍 Как сделать предложение?\n\n"
            "Ответь на сообщение участника командой /брак\n"
            "Или напиши /брак @username",
        )
        if target is None:
            return

        chat = event.chat_id
        a, b = sender.id, target.id

        with session() as db:
            remember(db, chat, a, user_name(sender))
            remember(db, chat, b, user_name(target))
            ma, mb = mention(db, chat, a), mention(db, chat, b)

            if a == b:
                await say(event, "🪞 На себе жениться нельзя. Даже в этом чате.")
                return
            blocked_text = marriage_shelter_error(db, chat, a, b)
            if blocked_text:
                await say(event, f"🏠 {blocked_text}")
                return
            info = spouse_of(db, chat, a)
            if info:
                await say(
                    event,
                    f"💍 {ma}, ты уже в браке с {mention(db, chat, info[0])}. "
                    "Сначала /развод.",
                )
                return
            if spouse_of(db, chat, b):
                await say(event, f"💍 {mb} уже состоит в браке.")
                return

            busy = busy_text(chat, b, mb, skip_proposer=a)
            if busy:
                await say(event, busy)
                return

            wait = _LAST_PROPOSAL.get((chat, a), 0) + PROPOSAL_COOLDOWN - time.monotonic()
            if wait > 0:
                await say(event, f"⏳ {ma}, не так быстро: следующее предложение через {int(wait) + 1} сек.")
                return

            rel = relation(load_parents(db, chat), a, b)
            chance = balance = None
            if rel:
                blocked = _INCEST_BLOCK.get((chat, a), 0) - time.monotonic()
                if blocked > 0:
                    await say(
                        event,
                        f"🚫 {ma}, недавняя попытка не удалась. "
                        f"Новая — через {minutes(blocked)} мин.",
                    )
                    return
                balance = reputation_balance(chat, a)
                chance = incest_chance(rel.tier, balance)

        _LAST_PROPOSAL[(chat, a)] = time.monotonic()
        prop = Proposal(
            kind="marry", chat_id=chat, proposer=a, target=b,
            pending={b}, reply_to=event.id,
            chance=chance, tier=rel.tier if rel else None,
            label=rel.label if rel else None,
        )

        text = f"💍 {ma} делает предложение {mb}!\n\n"
        if rel:
            text += (
                f"⚠️ КРОВОСМЕШЕНИЕ: {ma} и {mb} — {rel.label}.\n"
                f"📜 Шанс, что брак зарегистрируют: {chance}%\n"
                f"📉 Репутация {ma}: {balance:+.1f} "
                "(чем она ниже, тем шанс выше)\n\n"
                f"{mb}, ответь /да или /нет в течение {minutes(PROPOSAL_TTL)} мин. "
                "Если согласишься, остальное решит бросок."
            )
        else:
            text += f"{mb}, ответь /да или /нет в течение {minutes(PROPOSAL_TTL)} мин."

        with session() as db:
            expire_text = f"⌛ {mention(db, chat, b)} так и не ответил(а) {mention(db, chat, a)}. Предложение аннулировано."
        register(prop, expire_text)
        await say(event, text)

    # ── /усыновить ──

    @client.on(events.NewMessage(
        pattern=r"^/усыновить(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def propose_adoption(event):
        if not event.is_group:
            return

        sender = await event.get_sender()
        if not is_real_user(sender):
            return
        target = await resolve_target(
            event,
            "👶 Кого усыновить?\n\n"
            "Ответь на сообщение участника командой /усыновить\n"
            "Или напиши /усыновить @username\n"
            "Усыновлять могут только супружеские пары.",
        )
        if target is None:
            return

        chat = event.chat_id
        a, c = sender.id, target.id

        with session() as db:
            remember(db, chat, a, user_name(sender))
            remember(db, chat, c, user_name(target))
            ma, mc = mention(db, chat, a), mention(db, chat, c)

            info = spouse_of(db, chat, a)
            if not info:
                await say(event, f"📄 {ma}, усыновлять могут только супружеские пары. Сначала /брак.")
                return
            b = info[0]
            mb = mention(db, chat, b)

            error = adopt_error(db, chat, a, b, c)
            if error:
                await say(event, f"🚫 {error}")
                return
            step_by = step_parent_of_pair(db, chat, a, b, c)
            ms = mention(db, chat, step_by) if step_by else None

            busy = busy_text(chat, c, mc, skip_proposer=a) or busy_text(chat, b, mb, skip_proposer=a)
            if busy:
                await say(event, busy)
                return

            wait = _LAST_PROPOSAL.get((chat, a), 0) + PROPOSAL_COOLDOWN - time.monotonic()
            if wait > 0:
                await say(event, f"⏳ {ma}, не так быстро: следующее предложение через {int(wait) + 1} сек.")
                return
            via_shelter = in_shelter(db, chat, c)
            expire_text = f"⌛ Усыновление {mc} не подтверждено вовремя. Заявка аннулирована."
            if via_shelter:
                expire_text = (
                    f"⌛ Усыновление {mc} из приюта не подтверждено вовремя. "
                    "Заявка аннулирована."
                )

            kids_n = max(children_count(db, chat, a), children_count(db, chat, b))
            chance = balance = None
            if not via_shelter and kids_n >= FREE_CHILDREN:
                blocked = max(
                    _LARGE_BLOCK.get((chat, a), 0), _LARGE_BLOCK.get((chat, b), 0)
                ) - time.monotonic()
                if blocked > 0:
                    await say(
                        event,
                        f"🚫 {ma}, недавняя попытка не удалась. "
                        f"Новая — через {minutes(blocked)} мин.",
                    )
                    return
                balance = (reputation_balance(chat, a) + reputation_balance(chat, b)) / 2
                chance = large_family_chance(balance, kids_n)

        _LAST_PROPOSAL[(chat, a)] = time.monotonic()
        if via_shelter:
            # сирота из приюта: его согласие не нужно, заявку подтверждает пара
            need = {a, b} if SHELTER_NEED_BOTH else {a}
            prop = Proposal(
                kind="shelter", chat_id=chat, proposer=a, target=c,
                pending=need, reply_to=event.id, spouse=b,
            )
            register(prop, expire_text)
            who = f"{ma} и {mb}, подтвердите" if SHELTER_NEED_BOTH else f"{ma}, подтверди"
            await say(
                event,
                f"🏠 {ma} и {mb} хотят усыновить {mc} из приюта!\n\n"
                f"Согласие {mc} не требуется.\n"
                f"🎁 Бонус: +{SHELTER_BONUS:g} к репутации каждому из родителей.\n\n"
                f"{who} усыновление: /да или /нет в течение {minutes(PROPOSAL_TTL)} мин.",
            )
            return
        prop = Proposal(
            kind="adopt", chat_id=chat, proposer=a, target=c,
            pending={c}, reply_to=event.id, spouse=b, chance=chance,
        )
        register(prop, expire_text)
        text = f"👶 {ma} и {mb} хотят усыновить {mc}!\n\n"
        if ms:
            text += (
                f"🧩 У {mc} уже есть родитель. {ms} станет приёмным родителем "
                "(отчимом/мачехой), прежние родители остаются.\n\n"
            )
        if chance is not None:
            text += (
                f"🎲 Детей у вас уже: {kids_n} из {MAX_CHILDREN}. Усыновление решит бросок.\n"
                f"📜 Шанс: {chance}%\n"
                f"📈 Репутация пары: {balance:+.1f} "
                "(чем выше, тем выше шанс)\n\n"
            )
        text += f"{mc}, ответь /да или /нет в течение {minutes(PROPOSAL_TTL)} мин."
        await say(event, text)

    # ── /да и /нет ──

    @client.on(events.NewMessage(
        pattern=r"^/да(?:@\w+)?\s*$"
    ))
    async def answer_yes(event):
        if not event.is_group:
            return
        sender = await event.get_sender()
        if not is_real_user(sender):
            return

        prop = find_for(event.chat_id, sender.id)
        if prop is None:
            await say(event, "🤷 Сейчас тебе никто ничего не предлагает.")
            return

        with session() as db:
            remember(db, prop.chat_id, sender.id, user_name(sender))
        prop.pending.discard(sender.id)

        if prop.pending:
            with session() as db:
                left = ", ".join(mention(db, prop.chat_id, u) for u in prop.pending)
                who = mention(db, prop.chat_id, sender.id)
            await say(event, f"✅ {who} согласен(на). Ждём ответа: {left}.")
            return

        drop(prop)
        if prop.kind == "marry":
            await finalize_marriage(event, prop)
        elif prop.kind == "shelter":
            await finalize_shelter_adoption(event, prop)
        elif prop.kind == "orphan":
            await finalize_orphan(event, prop)
        elif prop.kind == "unorphan":
            await finalize_unorphan(event, prop)
        else:
            await finalize_adoption(event, prop)

    @client.on(events.NewMessage(
        pattern=r"^/нет(?:@\w+)?\s*$"
    ))
    async def answer_no(event):
        if not event.is_group:
            return
        sender = await event.get_sender()
        if not is_real_user(sender):
            return

        prop = find_for(event.chat_id, sender.id)
        if prop is None:
            await say(event, "🤷 Сейчас тебе никто ничего не предлагает.")
            return

        with session() as db:
            remember(db, prop.chat_id, sender.id, user_name(sender))
            who = mention(db, prop.chat_id, sender.id)
            proposer = mention(db, prop.chat_id, prop.proposer)
            target = mention(db, prop.chat_id, prop.target)
        drop(prop)

        if prop.kind == "marry":
            await say(event, f"💔 {who} отказал(а) {proposer}. Мужайся.")
        elif prop.kind == "shelter":
            await say(event, f"💔 {who} против: усыновление из приюта отменено.")
        elif prop.kind in ("orphan", "unorphan"):
            await say(event, f"🙂 {who} передумал(а): статус не изменился.")
        else:
            await say(event, f"💔 {who} не согласен(на): усыновление отменено.")

    async def finalize_marriage(event, prop):
        chat, a, b = prop.chat_id, prop.proposer, prop.target
        with session() as db:
            ma, mb = mention(db, chat, a), mention(db, chat, b)

            if spouse_of(db, chat, a) or spouse_of(db, chat, b):
                await say(event, "🚫 Пока шло ожидание, кто-то уже вступил в брак. Предложение отменено.")
                return
            blocked_text = marriage_shelter_error(db, chat, a, b)
            if blocked_text:
                await say(event, f"🚫 {blocked_text} Предложение отменено.")
                return

            rel = relation(load_parents(db, chat), a, b)
            tier = rel.tier if rel else None
            if tier != prop.tier:
                await say(event, "🚫 Родство между вами изменилось. Сделайте предложение заново.")
                return

            if not rel:
                create_marriage(db, chat, a, b, incest=False)
                await say(event, f"🎊 Объявляю вас мужем и женой!\n{ma} + {mb} = 💞")
                return

            roll = random.random() * 100
            if roll < prop.chance:
                create_marriage(db, chat, a, b, incest=True)
                await say(
                    event,
                    f"😈 Бросок удался: выпало {roll:.0f} при шансе {prop.chance}%.\n"
                    f"Родство ({rel.label}) решили не замечать. "
                    f"{ma} и {mb} теперь в браке, чат в шоке.\n"
                    "⚠️ Брак помечен как кровосмесительный.",
                )
            else:
                _INCEST_BLOCK[(chat, a)] = time.monotonic() + INCEST_COOLDOWN
                await say(
                    event,
                    f"🚫 Брак не зарегистрирован: {rel.label}.\n"
                    f"Выпало {roll:.0f} при шансе {prop.chance}%.\n"
                    f"{ma}, новая попытка через {minutes(INCEST_COOLDOWN)} мин.",
                )

    async def finalize_adoption(event, prop):
        chat, a, b, c = prop.chat_id, prop.proposer, prop.spouse, prop.target
        with session() as db:
            info = spouse_of(db, chat, a)
            if not info or info[0] != b:
                await say(event, "🚫 Состав семьи изменился. Усыновление отменено.")
                return
            if in_shelter(db, chat, c):
                await say(event, "🚫 Этот участник теперь в приюте. Подайте заявку заново. Усыновление отменено.")
                return
            error = adopt_error(db, chat, a, b, c)
            if error:
                await say(event, f"🚫 {error} Усыновление отменено.")
                return
            roll_note = ""
            needs_roll = max(children_count(db, chat, a), children_count(db, chat, b)) >= FREE_CHILDREN
            if needs_roll != (prop.chance is not None):
                await say(event, "🚫 Пока шло ожидание, состав семьи изменился. Сделайте заявку заново.")
                return
            if needs_roll:
                roll = random.random() * 100
                if roll >= prop.chance:
                    block = time.monotonic() + LARGE_COOLDOWN
                    _LARGE_BLOCK[(chat, a)] = block
                    _LARGE_BLOCK[(chat, b)] = block
                    await say(
                        event,
                        f"🚫 Усыновление не состоялось: выпало {roll:.0f} при шансе {prop.chance}%.\n"
                        f"{mention(db, chat, a)}, новая попытка через {minutes(LARGE_COOLDOWN)} мин.",
                    )
                    return
                roll_note = f"\n🎲 Бросок удался: выпало {roll:.0f} при шансе {prop.chance}%."
            step_by = step_parent_of_pair(db, chat, a, b, c)
            bonus = create_adoption(db, chat, a, b, c)
            ma, mb, mc = (mention(db, chat, x) for x in (a, b, c))
            ms = mention(db, chat, step_by) if step_by else None
        if ms:
            text = (
                f"🧩 {ms} стал(а) приёмным родителем {mc} (отчим/мачеха).\n"
                f"Прежние родители остаются: семья {ma} и {mb} приняла {mc}. 🎉"
            )
        else:
            text = (
                f"👶 Семья {ma} и {mb} приняла {mc}.\n"
                f"Теперь у {mc} есть родители! 🎉"
            )
        text += roll_note
        if bonus and ADOPT_BONUS > 0:
            paid = [give_reputation(chat, p, ADOPT_BONUS) for p in (a, b)]
            if all(paid):
                text += (
                    f"\n🎁 Бонус за сироту: +{ADOPT_BONUS:g} к репутации "
                    f"{ma} и {mb}."
                )
        await say(event, text)

    async def finalize_shelter_adoption(event, prop):
        chat, a, b, c = prop.chat_id, prop.proposer, prop.spouse, prop.target
        with session() as db:
            error, bonus = adopt_from_shelter(db, chat, a, b, c)
            ma, mb, mc = (mention(db, chat, x) for x in (a, b, c))
        if error:
            await say(event, f"🚫 {error} Усыновление отменено.")
            return
        drop_user_proposals(chat, c)            # заявки других пар на этого сироту недействительны
        text = (
            f"👶 Семья {ma} и {mb} усыновила {mc} из приюта.\n"
            f"Теперь у {mc} есть родители! 🎉"
        )
        if bonus:
            paid = [give_reputation(chat, p, SHELTER_BONUS) for p in (a, b)]
            if all(paid):
                text += (
                    f"\n🎁 Бонус за усыновление из приюта: +{SHELTER_BONUS:g} к репутации "
                    f"{ma} и {mb}."
                )
        await say(event, text)

    async def finalize_orphan(event, prop):
        chat, u = prop.chat_id, prop.proposer
        with session() as db:
            error = enter_shelter(db, chat, u)
            mu = mention(db, chat, u)
        if error:
            await say(event, f"🚫 {error} Заявка отменена.")
            return
        drop_user_proposals(chat, u)            # старые предложения с его участием недействительны
        await say(
            event,
            f"🏠 {mu} объявил(а) себя сиротой и поступил(а) в приют.\n"
            "Пока он(а) там, вступать в брак нельзя, а любая пара может усыновить без согласия.\n"
            "Список: /приют · выйти: /несирота",
        )

    async def finalize_unorphan(event, prop):
        chat, u = prop.chat_id, prop.proposer
        with session() as db:
            error = leave_shelter(db, chat, u)
            mu = mention(db, chat, u)
        if error:
            await say(event, f"🚫 {error} Заявка отменена.")
            return
        drop_user_proposals(chat, u)            # заявки на усыновление из приюта недействительны
        await say(event, f"🏡 {mu} вышел(ла) из приюта. Брак снова доступен.")

    # ── /сирота, /несирота, /приют ──

    @client.on(events.NewMessage(pattern=r"^/сирота(?:@\w+)?\s*$"))
    async def become_orphan(event):
        if not event.is_group:
            return
        sender = await event.get_sender()
        if not is_real_user(sender):
            return
        chat, u = event.chat_id, sender.id
        with session() as db:
            remember(db, chat, u, user_name(sender))
            error = orphan_entry_error(db, chat, u)
            mu = mention(db, chat, u)
        if error:
            await say(event, f"🚫 {error}")
            return
        prop = Proposal(
            kind="orphan", chat_id=chat, proposer=u, target=u,
            pending={u}, reply_to=event.id,
        )
        register(prop, f"⌛ {mu} так и не подтвердил(а) решение. Заявка аннулирована.")
        await say(
            event,
            f"🏠 {mu}, ты хочешь стать сиротой и переехать в приют?\n\n"
            "• вступать в брак будет нельзя, пока ты в приюте\n"
            "• любая пара сможет усыновить тебя без твоего согласия\n"
            "• репутация и остальное сохраняются\n\n"
            f"Подтверди /да или /нет в течение {minutes(PROPOSAL_TTL)} мин.",
        )

    @client.on(events.NewMessage(pattern=r"^/несирота(?:@\w+)?\s*$"))
    async def stop_being_orphan(event):
        if not event.is_group:
            return
        sender = await event.get_sender()
        if not is_real_user(sender):
            return
        chat, u = event.chat_id, sender.id
        with session() as db:
            remember(db, chat, u, user_name(sender))
            error = leave_error(db, chat, u)
            mu = mention(db, chat, u)
        if error:
            await say(event, f"🚫 {error}")
            return
        prop = Proposal(
            kind="unorphan", chat_id=chat, proposer=u, target=u,
            pending={u}, reply_to=event.id,
        )
        register(prop, f"⌛ {mu} так и не подтвердил(а) решение. Заявка аннулирована.")
        await say(
            event,
            f"🏡 {mu}, выйти из приюта?\n\n"
            "Усыновить тебя через приют будет нельзя, а брак снова станет доступен.\n\n"
            f"Подтверди /да или /нет в течение {minutes(PROPOSAL_TTL)} мин.",
        )

    @client.on(events.NewMessage(pattern=r"^/приют(?:@\w+)?(?:\s+(\d+))?\s*$"))
    async def shelter_list(event):
        if not event.is_group:
            return
        raw = event.pattern_match.group(1)
        with session() as db:
            text = render_shelter(db, event.chat_id, int(raw) if raw else 1)
        await say(event, text)

    # ── /развод ──

    @client.on(events.NewMessage(pattern=r"^/развод(?:@\w+)?\s*$"))
    async def divorce(event):
        if not event.is_group:
            return
        sender = await event.get_sender()
        if not is_real_user(sender):
            return

        chat = event.chat_id
        with session() as db:
            remember(db, chat, sender.id, user_name(sender))
            info = spouse_of(db, chat, sender.id)
            if not info:
                await say(event, "📄 Ты и так не состоишь в браке.")
                return
            partner = end_marriage(db, chat, sender.id)
            ma, mb = mention(db, chat, sender.id), mention(db, chat, partner)

        for key in [k for k, p in _PENDING.items()
                    if p.chat_id == chat and sender.id in (p.proposer, p.spouse)]:
            drop(_PENDING[key])

        await say(event, f"📄 {ma} и {mb} больше не пара.")

    async def send_tree_html_file(event, graph):
        """HTML-страница с древом документом (открывать в браузере). True, если отправлена."""
        try:
            from fun_commands.family_image import build_html
            page = await asyncio.get_running_loop().run_in_executor(None, build_html, graph)
            bio = io.BytesIO(page.encode("utf-8"))
            bio.name = "family_tree.html"
            caption = "🌳 " + graph["title"]
            if graph.get("hidden"):
                caption += f" (показаны не все семьи, ещё людей: {graph['hidden']})"
            caption += ("\n🔍 Открой файл в браузере: щипок или кнопки — масштаб, "
                        "нажми на человека — подсветятся родители, дети и супруг.")
            await event.client.send_file(
                event.chat_id, bio, reply_to=event.id, caption=caption, force_document=True)
            return True
        except Exception:
            log.warning("HTML древа не отправлен", exc_info=True)
            return False

    async def send_tree_html(event, graph):
        """Древо HTML-страницей. По умолчанию файлом без ссылки (TREE_SEND_LINK = False в config.py);
        со ссылкой на сайт, если включена. True, если отправлено."""
        try:
            import config as _cfg
            send_link = bool(getattr(_cfg, "TREE_SEND_LINK", False))
        except Exception:
            send_link = False
        if not send_link:
            return await send_tree_html_file(event, graph)
        return await send_tree_html_link(event, graph)

    async def send_tree_html_link(event, graph):
        """Шлёт ссылку на страницу сайта. True, если ссылка отправлена."""
        try:
            from tools.site_publish import tree_url, PUBLISH_SITE
            if not PUBLISH_SITE:
                return False
            url = tree_url(event.chat_id, graph.get("focus"))
            if not url:
                return False
            text = "🌳 " + html.escape(graph["title"])
            if graph.get("hidden"):
                text += f" (показаны не все семьи, ещё людей: {graph['hidden']})"
            text += f'\n🔗 <a href="{url}">Открыть</a>\nСайт обновляется сам, свежие правки видны через 1-2 минуты.'
            await say(event, text)
            return True
        except Exception:
            log.warning("Ссылка на древо не отправлена", exc_info=True)
            return False

    async def send_tree_link(event, graph, key, user_id):
        """Публикует страницу древа на GitHub Pages и отвечает ссылкой. True, если вышло.

        Страница запоминается: дальше её сама обновляет фоновая задача, когда семья меняется."""
        from fun_commands import tree_pages
        if not tree_pages.enabled():
            return False
        try:
            url = await asyncio.get_running_loop().run_in_executor(
                None, lambda: tree_pages.publish(event.chat_id, key, user_id, graph))
        except tree_pages.PagesError as e:
            log.warning("Страница древа не опубликована: %s", e)
            return False
        except Exception:
            log.warning("Страница древа не опубликована", exc_info=True)
            return False
        text = "🌳 " + graph["title"]
        if graph.get("hidden"):
            text += f" (показаны не все семьи, ещё людей: {graph['hidden']})"
        text += (f"\n🔗 {url}\n"
                 "Страница обновляется сама, когда в чате появляются новые браки и ветви "
                 "(сайт подхватывает изменения за 1–2 минуты). Нажми на человека — подсветится его родня.")
        try:
            await event.client.send_message(event.chat_id, text, reply_to=event.id, link_preview=False)
        except Exception:
            log.warning("Ссылка на древо не отправлена", exc_info=True)
            return False
        return True

    async def send_tree(event, text, graph, page=None):
        """Ссылка на страницу GitHub Pages; если не вышло — HTML файлом, затем картинка, затем текст.

        page — (ключ страницы, id участника): «chat» для общего древа, «u<id>» для личного."""
        if graph and SEND_HTML_TREE and await send_tree_html(event, graph):  # HTML_ONLY_V2
            return
        png = None
        if graph:
            try:
                from fun_commands.family_image import build_png
                png = await asyncio.get_running_loop().run_in_executor(
                    None, build_png, graph, graph.get("max_side"))
            except Exception:
                log.warning("Картинка древа не нарисована, шлю текстом", exc_info=True)

        if png:
            try:
                bio = io.BytesIO(png)
                bio.name = "family_tree.png"
                caption = "🌳 " + graph["title"]
                if graph.get("hidden"):
                    caption += f" (показаны не все семьи, ещё людей: {graph['hidden']})"
                await event.client.send_file(
                    event.chat_id, bio, reply_to=event.id, caption=caption,
                    force_document=tree_needs_file(png),
                )
                return
            except Exception:
                log.warning("Не удалось отправить картинку, шлю текстом", exc_info=True)

        if len(text) > 3800:
            await event.client.send_file(
                event.chat_id, tree_text_file(text), reply_to=event.id,
                caption="🌳 Древо не влезает в сообщение, держи файлом",
                force_document=True,
            )
            return

        await say(event, text)

    # ── /родословная ──

    @client.on(events.NewMessage(
        pattern=r"^/родословная(?:@\w+)?(?:\s+([A-Za-zА-Яа-яЁё]+))?\s*$"
    ))
    async def chat_family_tree(event):
        if not event.is_group:
            return

        word = event.pattern_match.group(1)
        if word and normalize_theme(word) is None:
            await say(event, "❓ Тема древа: светлая или тёмная. Например: /родословная тёмная")
            return
        with session() as db:
            graph = collect_chat_family(
                db, event.chat_id, theme=tree_theme(db, getattr(event, "sender_id", None), word))
            text = render_chat_tree(graph)

        await send_tree(event, text, graph, page=("chat", None))

    # ── /пол ──

    @client.on(events.NewMessage(pattern=r"^/пол(?:@\w+)?(?:\s+(\S+))?\s*$"))
    async def set_gender(event):
        if not event.is_group:
            return
        sender = await event.get_sender()
        if not is_real_user(sender):
            return

        word = event.pattern_match.group(1)
        with session() as db:
            remember(db, event.chat_id, sender.id, user_name(sender))
            if not word:
                stored, _theme = get_prefs(db, sender.id)
                if stored in GENDER_TITLE:
                    now = f"👤 Твой пол в древе: {GENDER_TITLE[stored]}."
                else:
                    now = "👤 Пол не задан: подписи будут нейтральными."
                await say(event, now + "\nМеняется так: /пол м, /пол ж, /пол нет, /пол сброс")
                return
            value = GENDER_WORDS.get(word.lower())
            if value is None:
                await say(event, "❓ Напиши /пол м, /пол ж, /пол нет (без подписей по полу) или /пол сброс")
                return
            set_pref(db, sender.id, "gender", None if value == "reset" else value)
        if value == "reset":
            text = "🔄 Пол сброшен: подписи будут нейтральными."
        elif value == "n":
            text = "👤 Принято: подписи в древе будут нейтральными (супруг(а), родитель, ребёнок)."
        else:
            text = f"👤 Принято: {GENDER_TITLE[value]} пол. В древе подпишу соответственно."
        await say(event, text)

    # ── /браки ──

    @client.on(events.NewMessage(pattern=r"^/браки(?:@\w+)?\s*$"))
    async def marriage_list(event):
        if not event.is_group:
            return
        with session() as db:
            text = render_marriage_list(db, event.chat_id)
        await say(event, text)

    # ── /мойбрак ──

    @client.on(events.NewMessage(
        pattern=r"^/мойбрак(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def marriage_profile(event):
        if not event.is_group:
            return

        reply = await event.get_reply_message()
        user = None
        if reply:
            user = await reply.get_sender()
        elif event.pattern_match.group(1):
            try:
                user = await client.get_entity(event.pattern_match.group(1))
            except Exception:
                await say(event, "❌ Не удалось найти участника.")
                return
        else:
            user = await event.get_sender()

        if not is_real_user(user):
            return

        with session() as db:
            remember(db, event.chat_id, user.id, user_name(user))
            text = render_marriage_profile(db, event.chat_id, user.id)
            info = spouse_of(db, event.chat_id, user.id)
            if info:
                partner = info[0]
                text += (
                    "\n📊 Репутация: "
                    f"{plain(db, event.chat_id, user.id)} "
                    f"{reputation_balance(event.chat_id, user.id):+.1f} · "
                    f"{plain(db, event.chat_id, partner)} "
                    f"{reputation_balance(event.chat_id, partner):+.1f}"
                )
        await say(event, text)

    # ── Принудительные команды (только создатель) ──

    async def pick_users(event, names):
        users = []
        reply = await event.get_reply_message()
        if reply:
            u = await reply.get_sender()
            if is_real_user(u):
                users.append(u)
        for uname in names:
            if not uname:
                continue
            try:
                users.append(await client.get_entity(uname))
            except Exception:
                await say(event, f"❌ Не удалось найти @{uname}.")
                return None
        unique = []
        for u in users:
            if all(u.id != x.id for x in unique):
                unique.append(u)
        return unique

    def drop_related(chat, ids):
        for key in list(_PENDING):
            p = _PENDING.get(key)
            if p and p.chat_id == chat and ({p.proposer, p.target, p.spouse} & ids):
                drop(p)

    @client.on(events.NewMessage(
        pattern=r"^/форсбрак(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def force_marry(event):
        if not event.is_group or not getattr(event, "out", False):
            return
        users = await pick_users(event, event.pattern_match.groups())
        if users is None:
            return
        if len(users) != 2:
            await say(
                event,
                "👑 Укажи двоих: ответом на сообщение одного и @username второго "
                "или два @username.\n/форсбрак @user1 @user2",
            )
            return
        if any(getattr(u, "bot", False) for u in users):
            await say(event, "🤖 С ботами в ЗАГС не принимаем.")
            return

        chat = event.chat_id
        a, b = users[0].id, users[1].id
        with session() as db:
            for u in users:
                remember(db, chat, u.id, user_name(u))
            blocked_text = marriage_shelter_error(db, chat, a, b)
            if blocked_text:
                await say(event, "👑 " + blocked_text)
                return
            info = spouse_of(db, chat, a)
            if info and info[0] == b:
                await say(event, "👑 Эти двое уже состоят в браке.")
                return
            notes = []
            for uid in (a, b):
                old = end_marriage(db, chat, uid)
                if old:
                    notes.append(
                        f"📄 Прежний брак {mention(db, chat, uid)} и "
                        f"{mention(db, chat, old)} расторгнут."
                    )
            rel = relation(load_parents(db, chat), a, b)
            create_marriage(db, chat, a, b, incest=bool(rel))
            ma, mb = mention(db, chat, a), mention(db, chat, b)
        drop_related(chat, {a, b})

        text = f"👑 Указом создателя {ma} и {mb} объявлены мужем и женой!"
        if rel:
            text += f"\n⚠️ Брак помечен как кровосмесительный: {rel.label}."
        if notes:
            text += "\n" + "\n".join(notes)
        await say(event, text)

    @client.on(events.NewMessage(
        pattern=r"^/форсразвод(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def force_divorce(event):
        if not event.is_group or not getattr(event, "out", False):
            return
        users = await pick_users(event, event.pattern_match.groups())
        if users is None:
            return
        if not users or len(users) > 2:
            await say(
                event,
                "👑 Укажи участника (или пару): ответом на сообщение или @username.\n"
                "/форсразвод @user1 [@user2]",
            )
            return

        chat = event.chat_id
        with session() as db:
            for u in users:
                remember(db, chat, u.id, user_name(u))
            a = users[0].id
            info = spouse_of(db, chat, a)
            if not info:
                await say(event, f"👑 {plain(db, chat, a)} не состоит в браке.")
                return
            if len(users) == 2 and info[0] != users[1].id:
                await say(
                    event,
                    f"👑 {plain(db, chat, a)} и {plain(db, chat, users[1].id)} "
                    "не состоят в браке друг с другом.",
                )
                return
            partner = end_marriage(db, chat, a)
            ma, mb = mention(db, chat, a), mention(db, chat, partner)
        drop_related(chat, {a, partner})

        await say(event, f"👑 Указом создателя брак {ma} и {mb} расторгнут.")

    @client.on(events.NewMessage(
        pattern=r"^/разусыновить(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def force_unadopt(event):
        if not event.is_group or not getattr(event, "out", False):
            return
        users = await pick_users(event, event.pattern_match.groups())
        if users is None:
            return
        if len(users) != 1:
            await say(
                event,
                "👑 Укажи одного участника: ответом на сообщение или @username.\n"
                "/разусыновить @user",
            )
            return

        chat = event.chat_id
        child = users[0].id
        with session() as db:
            remember(db, chat, child, user_name(users[0]))
            mc = mention(db, chat, child)
            if not load_parents(db, chat).get(child):
                await say(event, f"👑 У {plain(db, chat, child)} нет родителей, разусыновлять нечего.")
                return
            _begin_write(db)
            old = remove_parents(db, chat, child)
            fixed = refresh_incest_flags(db, chat)
            old_names = ", ".join(plain(db, chat, x) for x in old)
            fixed_names = [
                f"{plain(db, chat, a)} и {plain(db, chat, b)}" for a, b in fixed
            ]
        drop_related(chat, {child})

        text = f"👑 Указом создателя {mc} разусыновлён(а): родители убраны ({old_names})."
        if fixed_names:
            text += (
                "\n💍 Брак больше не считается кровосмесительным: "
                + "; ".join(fixed_names) + "."
            )
        await say(event, text)

    @client.on(events.NewMessage(
        pattern=r"^/стереть(?:@\w+)?(?:\s+(?:@([A-Za-z0-9_]+)|(\d{5,})))?\s*$"
    ))
    async def force_erase(event):
        if not event.is_group or not getattr(event, "out", False):
            return
        chat = event.chat_id
        digits = event.pattern_match.group(2)
        if digits:
            target = int(digits)
        else:
            users = await pick_users(event, (event.pattern_match.group(1),))
            if users is None:
                return
            if len(users) != 1:
                await say(
                    event,
                    "👑 Укажи одного участника: ответом на сообщение, @username или числовым id.\n"
                    "/стереть @user",
                )
                return
            target = users[0].id
        with session() as db:
            exists = db.execute(
                "SELECT 1 FROM people WHERE chat_id=? AND user_id=?", (chat, target)
            ).fetchone() or db.execute(
                "SELECT 1 FROM marriages WHERE chat_id=? AND (user_a=? OR user_b=?) LIMIT 1",
                (chat, target, target),
            ).fetchone() or db.execute(
                "SELECT 1 FROM parents WHERE chat_id=? AND (child_id=? OR parent_id=?) LIMIT 1",
                (chat, target, target),
            ).fetchone() or db.execute(
                "SELECT 1 FROM shelter WHERE chat_id=? AND user_id=?", (chat, target)
            ).fetchone()
            if not exists:
                await say(event, "👑 Этого человека нет в родословной чата, стирать нечего.")
                return
            name = plain(db, chat, target)
            try:
                shutil.copy2(DB, str(DB) + ".bak_erase")
            except Exception:
                log.warning("Копия базы перед стиранием не создана", exc_info=True)
            _begin_write(db)
            cnt = erase_person(db, chat, target)
        drop_related(chat, {target})

        parts = [f"{k}: {v}" for k, v in cnt.items() if v and k != "человек"]
        text = f"👑 Указом создателя {name} стёрт(а) из родословной полностью."
        if parts:
            text += "\n🗑 Убрано — " + ", ".join(parts) + "."
        await say(event, text)

    @client.on(events.NewMessage(
        pattern=r"^/форсусыновить(?:@\w+)?(?:\s+@([A-Za-z0-9_]+))?(?:\s+@([A-Za-z0-9_]+))?\s*$"
    ))
    async def force_adopt(event):
        if not event.is_group or not getattr(event, "out", False):
            return
        users = await pick_users(event, event.pattern_match.groups())
        if users is None:
            return
        if len(users) != 2:
            await say(
                event,
                "👑 Укажи родителя (он должен быть в браке) и ребёнка: "
                "/форсусыновить @родитель @ребёнок\n"
                "Можно ответом на сообщение родителя и @ребёнок.",
            )
            return
        if any(getattr(u, "bot", False) for u in users):
            await say(event, "🤖 Ботов не усыновляем.")
            return

        chat = event.chat_id
        a, c = users[0].id, users[1].id
        with session() as db:
            for u in users:
                remember(db, chat, u.id, user_name(u))
            _begin_write(db)
            info = spouse_of(db, chat, a)
            if not info:
                await say(event, f"👑 {plain(db, chat, a)} не состоит в браке: отдать ребёнка можно только семье.")
                return
            b = info[0]
            error = adopt_error(db, chat, a, b, c)
            if error:
                await say(event, "👑 " + error)
                return
            step_by = step_parent_of_pair(db, chat, a, b, c)
            create_adoption(db, chat, a, b, c)
            db.execute("DELETE FROM shelter WHERE chat_id=? AND user_id=?", (chat, c))
            ma, mb, mc = (mention(db, chat, x) for x in (a, b, c))
            ms = mention(db, chat, step_by) if step_by else None
        drop_related(chat, {a, b, c})

        if ms:
            text = f"👑 Указом создателя {ms} стал(а) приёмным родителем {mc} (отчим/мачеха)."
        else:
            text = f"👑 Указом создателя {ma} и {mb} усыновили {mc}!"
        await say(event, text)

    log.info("Модуль браков загружен")
