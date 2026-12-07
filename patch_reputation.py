# -*- coding: utf-8 -*-
"""Патч: репутация и браки.

Запуск из папки бота:  python patch_reputation.py
Можно запускать повторно: уже применённое пропускается. Перед правкой делаются копии *.bak_rep.

Что делает:
  * интерфейс репутации: get_balance / grant(source) / столбец source в vote_events;
    браки и предсказания берут баланс и начисляют бонусы только через него;
    /repforgive больше не стирает ручные и брачные начисления;
  * угасание оценок (плюсы и минусы) 90 дней вместо 45;
  * базовый вес оценки +2; новички весят меньше (по стажу в чате);
    лимиты влияния подняты под новый вес;
  * пороги начальных рангов (плюсовых и минусовых) чуть выше;
  * супругам нельзя голосовать друг за друга; после развода можно через 4 дня;
  * базовый шанс кровосмесительного брака 20%;
  * недели брака: каждый день в 10:30 МСК общий список юбиляров (бонус; для кровосмесительных браков минус);
  * /форсреп использует новый интерфейс (если команда уже установлена).
"""
import re
import shutil
import sys

problems = []
EDITS = []


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    shutil.copy2(path, path + ".bak_rep")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class Edit:
    """Набор правок одного файла: либо все применяются, либо файл не меняется."""

    def __init__(self, path):
        self.path = path
        self.text = read(path)
        self.changed = False
        EDITS.append(self)

    def sub(self, old, new, marker=None, optional=False):
        """Заменяет точный фрагмент old (ровно одно вхождение). marker — признак «уже применено»."""
        if marker:
            if marker in self.text:
                return
        elif new in self.text and old not in self.text:
            return
        if self.text.count(old) != 1:
            if optional:
                print("  пропущено (нет в файле):", old.strip().splitlines()[0][:60])
                return
            problems.append("%s: не найдено или не однозначно: %r" % (self.path, old.strip().splitlines()[0][:70]))
            return
        self.text = self.text.replace(old, new)
        self.changed = True

    def rx(self, pattern, repl, marker=None):
        """Замена по регулярному выражению (ровно одно совпадение)."""
        if marker and marker in self.text:
            return
        found = re.findall(pattern, self.text, re.M)
        if len(found) != 1:
            problems.append("%s: шаблон %r нашёлся %d раз" % (self.path, pattern, len(found)))
            return
        updated = re.sub(pattern, repl, self.text, count=1, flags=re.M)
        if updated != self.text:
            self.text = updated
            self.changed = True

    def save(self):
        if self.changed:
            write(self.path, self.text)
            print("OK:", self.path)
        else:
            print("без изменений:", self.path)


# ═══════════════════════ fun_commands/reputation.py ═══════════════════════
R = Edit("fun_commands/reputation.py")

# 1. Угасание 90 дней (и плюсы, и минусы).
R.rx(r"^HALF_LIFE_DAYS = \d+", "HALF_LIFE_DAYS = 90", marker="HALF_LIFE_DAYS = 90")

# 2. Лимиты влияния под вес +2.
R.rx(r"^PAIR_CAP = [\d.]+", "PAIR_CAP = 6.0", marker="PAIR_CAP = 6.0")
R.rx(r"^TARGET_NEG_DAY_CAP = [\d.]+", "TARGET_NEG_DAY_CAP = 12.0", marker="TARGET_NEG_DAY_CAP = 12.0")
R.rx(r"^TARGET_POS_DAY_CAP = [\d.]+", "TARGET_POS_DAY_CAP = 20.0", marker="TARGET_POS_DAY_CAP = 20.0")

# 3. Новые настройки веса.
R.rx(
    r"^(MIN_WEIGHT = [\d.]+.*)$",
    r"\1\n"
    "BASE_WEIGHT_BONUS = 2.0  # прибавка к весу каждой оценки (доверие + авторитет считаются отдельно, с потолком VOICE_MAX)\n"
    "NEWBIE_TIERS = ((7, 1.0), (3, 0.85), (1, 0.65), (0, 0.4))  # (дней в чате не меньше, множитель веса): новичок весит меньше",
    marker="BASE_WEIGHT_BONUS",
)

# 4. Ранги: пороги начальных рангов чуть выше.
for old, new in (
    ('(11, "🔥 Любимчик")', '(14, "🔥 Любимчик")'),
    ('(8, "🥈 Уважаемый")', '(12, "🥈 Уважаемый")'),
    ('(5, "😎 Проверенный")', '(9, "😎 Проверенный")'),
    ('(3, "🤝 Свой в доску")', '(6, "🤝 Свой в доску")'),
    ('(2, "🙂 Приятный")', '(4, "🙂 Приятный")'),
    ('(1, "👀 Замечен")', '(2, "👀 Замечен")'),
    ('(-3, "👁 Подозрительный")', '(-4, "👁 Подозрительный")'),
    ('(-6, "🗑 Мутный тип")', '(-7, "🗑 Мутный тип")'),
    ('(-8, "🌪 Баламут")', '(-9, "🌪 Баламут")'),
    ('(-10, "🤡 Токсик")', '(-11, "🤡 Токсик")'),
):
    R.sub(old, new)

# 5. Столбец source у начислений.
R.sub(
    '''        if "raw_weight" not in columns:
            db.execute(
                "ALTER TABLE vote_events ADD COLUMN raw_weight REAL"
            )
''',
    '''        if "raw_weight" not in columns:
            db.execute(
                "ALTER TABLE vote_events ADD COLUMN raw_weight REAL"
            )

        # Откуда начисление: NULL — оценка или старый системный штраф; bonus/marriage/admin — интерфейс grant().
        if "source" not in columns:
            db.execute("ALTER TABLE vote_events ADD COLUMN source TEXT")
''',
    marker='"ALTER TABLE vote_events ADD COLUMN source TEXT"',
)

# 6. Интерфейс: get_balance, grant, блокировщики оценок.
R.sub(
    '''def grant_bonus(chat_id, user_id, amount):
    """Бонус к репутации от системы (автор 0, как у штрафов); затухает как обычные оценки."""
    with connect() as db:
        db.execute("""
            INSERT INTO vote_events(
                chat_id, voter_id, target_id, value, created_at, weight, flagged
            )
            VALUES (?, 0, ?, 1, ?, ?, 0)
        """, (chat_id, user_id, int(time.time()), amount))
''',
    '''def get_balance(chat_id, user_id):
    """Баланс репутации (плюсы − минусы). Единая точка входа для других модулей."""
    positive, negative = get_stats(chat_id, user_id)
    return positive - negative


def grant(chat_id, user_id, amount, source="bonus", reason=""):
    """Начисление или списание репутации не от человека (автор 0). Плюс — amount > 0, минус — amount < 0.

    source помечает происхождение: bonus, marriage, admin. Начисление затухает как обычные оценки.
    """
    amount = float(amount)
    if amount == 0:
        return
    with connect() as db:
        db.execute("""
            INSERT INTO vote_events(
                chat_id, voter_id, target_id, value, created_at, weight, flagged, source
            )
            VALUES (?, 0, ?, ?, ?, ?, 0, ?)
        """, (chat_id, user_id, 1 if amount > 0 else -1, int(time.time()), abs(amount), source))
    if reason:
        log.info("Репутация %s: %+g (%s, %s)", user_id, amount, source, reason)


def grant_bonus(chat_id, user_id, amount):
    """Старое имя: плюс к репутации. Оставлено для совместимости."""
    grant(chat_id, user_id, amount, source="bonus")


# Блокировщики оценок: другие модули (браки) регистрируют функцию
# fn(chat_id, voter_id, target_id) -> текст отказа с {name} или None.
VOTE_BLOCKERS = []


def register_vote_blocker(fn):
    if fn not in VOTE_BLOCKERS:
        VOTE_BLOCKERS.append(fn)


def vote_block_reason(chat_id, voter_id, target_id):
    for fn in VOTE_BLOCKERS:
        try:
            reason = fn(chat_id, voter_id, target_id)
        except Exception:
            log.warning("Блокировщик оценок упал", exc_info=True)
            continue
        if reason:
            return reason
    return None
''',
    marker="def vote_block_reason",
)

# 7. Вес: +2 и множитель новичка.
R.sub(
    '''def base_weight(db, chat_id, voter_id, target_id, value, now, auth):
    """Вес до смягчений и лимитов: (доверие + бонус) с потолком × пара."""
    weight = trust_for(db, chat_id, voter_id, now) + bonus_for(auth)
    weight = min(VOICE_MAX, weight)
    return weight * pair_factor(db, chat_id, voter_id, target_id, value, now)
''',
    '''def newbie_factor(db, chat_id, user_id, now):
    """Множитель веса по стажу в чате: новый аккаунт весит заметно меньше."""
    first = db.execute("""
        SELECT MIN(created_at) FROM vote_events
        WHERE chat_id = ? AND (voter_id = ? OR target_id = ?)
    """, (chat_id, user_id, user_id)).fetchone()[0]
    days = (now - first) / 86400 if first else 0
    for limit, factor in NEWBIE_TIERS:
        if days >= limit:
            return factor
    return NEWBIE_TIERS[-1][1]


def base_weight(db, chat_id, voter_id, target_id, value, now, auth):
    """Вес до смягчений и лимитов: ((доверие + бонус) с потолком + BASE_WEIGHT_BONUS) × новичок × пара."""
    weight = trust_for(db, chat_id, voter_id, now) + bonus_for(auth)
    weight = min(VOICE_MAX, weight) + BASE_WEIGHT_BONUS
    weight *= newbie_factor(db, chat_id, voter_id, now)
    return weight * pair_factor(db, chat_id, voter_id, target_id, value, now)
''',
    marker="def newbie_factor",
)

# 8. Обработчик оценок: отказ для супругов и недавно разведённых.
R.sub(
    '''        voter_name = getattr(voter, "first_name", None) or "Пользователь"
''',
    '''        voter_name = getattr(voter, "first_name", None) or "Пользователь"

        blocked = vote_block_reason(chat_id, voter_id, target_id)
        if blocked:
            log.info("Оценка заблокирована (%s -> %s)", voter_name, target_name)
            await say(event, blocked.format(name=voter_name))
            return
''',
    marker="blocked = vote_block_reason(",
)

# 9. /repforgive не трогает ручные и брачные начисления.
R.sub(
    "WHERE chat_id = ? AND voter_id = 0 AND target_id = ? AND value = -1\n",
    "WHERE chat_id = ? AND voter_id = 0 AND target_id = ? AND value = -1\n"
    "                  AND (source IS NULL OR source = 'penalty')\n",
    marker="source IS NULL OR source = 'penalty'",
)

# 10. /форсреп (если установлена) идёт через grant().
R.sub(
    '''        if amount > 0:
            grant_bonus(chat, user.id, amount)
        else:
            with connect() as db:
                db.execute(
                    "INSERT INTO vote_events(chat_id, voter_id, target_id, value, created_at, weight, flagged) "
                    "VALUES (?, 0, ?, -1, ?, ?, 0)",
                    (chat, user.id, int(time.time()), -amount),
                )
''',
    '''        grant(chat, user.id, amount, source="admin", reason="форсреп")
''',
    marker='source="admin", reason="форсреп"',
    optional=True,
)

# ═══════════════════════ fun_commands/predictions.py ═══════════════════════
P = Edit("fun_commands/predictions.py")
P.sub(
    '''        positive, negative = get_stats(chat_id, user_id)
        return positive - negative
''',
    '''        from fun_commands.reputation import get_balance
        return get_balance(chat_id, user_id)
''',
    marker="return get_balance(chat_id, user_id)",
)

# ═══════════════════════ fun_commands/marriage.py ═══════════════════════
M = Edit("fun_commands/marriage.py")

M.rx(r"^INCEST_BASE = \{[^}]*\}", "INCEST_BASE = {3: 20, 2: 20, 1: 20}", marker="INCEST_BASE = {3: 20, 2: 20, 1: 20}")

M.sub(
    '''    try:
        from fun_commands.reputation import get_stats
        positive, negative = get_stats(chat_id, user_id)
        return float(positive) - float(negative)
    except Exception:''',
    '''    try:
        from fun_commands.reputation import get_balance
        return float(get_balance(chat_id, user_id))
    except Exception:''',
    marker="return float(get_balance(chat_id, user_id))",
)
M.sub(
    '''def give_reputation(chat_id, user_id, amount):
    """Бонус к репутации через модуль reputation; False при сбое."""
    try:
        from fun_commands.reputation import grant_bonus
        grant_bonus(chat_id, user_id, amount)
        return True''',
    '''def give_reputation(chat_id, user_id, amount, source="marriage", reason=""):
    """Начисление (amount < 0 — списание) через интерфейс репутации; False при сбое."""
    try:
        from fun_commands.reputation import grant
        grant(chat_id, user_id, amount, source=source, reason=reason)
        return True''',
    marker='def give_reputation(chat_id, user_id, amount, source="marriage"',
)

BLOCK = r'''# ═══════════ Репутация и браки: голоса супругов и недели брака ═══════════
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
'''
M.sub("def register_marriage(client):\n", BLOCK, marker="def vote_blocker(")

# ═══════════════════════ main.py ═══════════════════════
T = Edit("main.py")
T.sub(
    "    start_site_sync()\n",
    '''    start_site_sync()

    # Недели брака: общий список юбиляров каждый день в 10:30 МСК.
    try:
        from fun_commands.marriage import start_anniversaries
        start_anniversaries(client)
    except Exception:
        log.warning("Недели брака не запущены", exc_info=True)
''',
    marker="start_anniversaries(client)",
)

if problems:
    print()
    print("ПАТЧ НЕ ПРИМЕНЁН. Ни один файл не изменён:")
    for p in problems:
        print("  -", p)
    sys.exit(1)
for edit in EDITS:
    edit.save()
print("Готово.")
