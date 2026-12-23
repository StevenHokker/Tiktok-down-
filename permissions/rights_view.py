"""Вывод /cmdrights: команды по группам, каждая группа в сворачиваемой цитате Telegram.

Модуль ничего не знает про Telethon и базу: получает готовые наборы команд и отдаёт текст с «пролётами»
форматирования (вид, смещение, длина в UTF-16). В сущности Telegram их превращает to_entities().
"""

OPEN, CLOSED = "🟢", "🔒"

# Группы по смыслу. Команда, которой здесь нет (новая, найденная автоматически), попадёт в «Прочее».
GROUPS = (
    ("🎭 Развлечения", ("/pidor", "/судьба", "/апокалипсис", "/проклятие", "/угостить", "/fakenews", "/warcrime", "/амелиус", "/q", "/qq", "/mog", "/go", "/aura", "/auratop", "/looksmax")),
    ("💍 Семья", ("/брак", "/браки", "/мойбрак", "/да", "/нет", "/развод", "/усыновить", "/приют", "/сирота",
                  "/несирота", "/пол", "/родословная")),
    ("⭐ Репутация", ("/rep", "/repvote", "/reptop", "/repcase")),
    ("📊 Статистика", ("/стата", "/слова", "/часы", "/я")),
    ("⚖️ Суд", ("/суд",)),
    ("🐾 Питомец", ("/питомец", "/покормить", "/погладить", "/поиграть", "/кладбище", "/graveyard")),
    ("🌐 Сервис", ("/погода", "/download")),
)
COURT_TITLE = "⚖️ Суд"

# Управление белым списком нельзя менять через права.
MANAGE = ("/addchat", "/removechat", "/chats")

# Эти команды в коде отвечают только создателю (тема, ресурсы), права на них не настраиваются.
CREATOR_BY_CODE = ("/тема", "/темасписок", "/ресурсы", "/сменаакк")

HELP_RIGHTS = (
    "/cmdallow /команда: открыть всем\n"
    "/cmddeny /команда: только создателю\n"
    "/cmdreset /команда: вернуть стандартные права\n"
    "Вся группа сразу: вместо /команда напиши её название без «/», например /cmddeny семья"
)
HELP_BLOCK = (
    "/cmdblock (ответом или @user)\n"
    "/cmdunblock (ответом или @user)\n"
    "/cmdblocked: список заблокированных"
)


def utf16_len(text):
    """Telegram считает позиции форматирования в единицах UTF-16."""
    return len(text.encode("utf-16-le")) // 2


def effective_denied(commands, rows, restricted):
    """Какие команды закрыты в чате. rows: {команда: 'allow'|'deny'} из базы для этого чата.
    Явное allow/deny главнее стандартных прав (та же логика, что у command_is_denied)."""
    return {
        c for c in commands
        if (rows[c] == "deny" if c in rows else c in restricted)
    }


class _Doc:
    """Собирает текст и запоминает, какие куски надо оформить (жирный, сворачиваемая цитата)."""

    def __init__(self):
        self.parts = []
        self.pos = 0
        self.spans = []

    def add(self, text):
        self.parts.append(text)
        self.pos += utf16_len(text)

    def styled(self, kind, text):
        start = self.pos
        self.add(text)
        self.spans.append((kind, start, self.pos - start))

    def block(self, head, lines, hint=""):
        """Жирный заголовок и под ним свёрнутая цитата со списком."""
        self.add("\n")
        self.styled("bold", head)
        self.add("\n")
        if hint:
            self.add(hint + "\n")
        self.styled("quote", "\n".join(lines))
        self.add("\n")

    def result(self):
        # Хвостовой перевод строки убираем: Telegram всё равно срежет его вместе с цитатой.
        text = "".join(self.parts)
        stripped = text.rstrip("\n")
        return stripped, self.spans


def _label(cmd):
    return "+ / −" if cmd == "/repvote" else cmd


def _mark(cmd, denied):
    return "%s %s" % (CLOSED if cmd in denied else OPEN, _label(cmd))


def split_commands(known, owner_only, court_words=()):
    """Раскладывает известные команды: группы, слова суда, служебные, «Прочее»."""
    known = set(known)
    creator = list(owner_only)
    creator += [c for c in CREATOR_BY_CODE if c in known and c not in creator]

    fixed = set(creator) | set(MANAGE)
    for _title, commands in GROUPS:
        fixed.update(commands)
    court = sorted(w for w in court_words if w in known and w not in fixed)

    sections = [[title, [c for c in commands if c in known]] for title, commands in GROUPS]
    rest = sorted(known - fixed - set(court))
    if rest:
        sections.append(["📦 Прочее", rest])
    return sections, court, creator


def group_key(title):
    """«💍 Семья» -> «семья»: этим словом группу называют в /cmdallow и /cmddeny."""
    return title.split(" ", 1)[1].lower()


def group_targets(name, known, owner_only, court_words=()):
    """(заголовок, команды) группы по названию или None. Только настраиваемые команды."""
    sections, court, creator = split_commands(known, owner_only, court_words)
    locked = set(creator) | set(MANAGE)
    for title, items in sections:
        if group_key(title) != name.lower():
            continue
        commands = items + (court if title == COURT_TITLE else [])
        commands = [c for c in commands if c not in locked]
        return (title, commands) if commands else None
    return None


def render_rights(known, denied, owner_only, court_words=()):
    """known: все команды; denied: закрытые в этом чате; owner_only: команды только для создателя;
    court_words: игровые слова суда (с «/», доступны участникам, пока суд открыт).
    Возвращает (текст, пролёты)."""
    denied = set(denied)
    sections, court, creator = split_commands(known, owner_only, court_words)

    configurable = [c for _title, items in sections for c in items] + court
    closed = sum(1 for c in configurable if c in denied)
    doc = _Doc()
    doc.styled("bold", "⚙️ ПРАВА ДОСТУПА")
    doc.add("\n%s всем: %d · %s только создатель: %d\nНажми на группу, чтобы раскрыть.\n"
            % (OPEN, len(configurable) - closed, CLOSED, closed))

    for title, items in sections:
        words = court if title == COURT_TITLE else []
        if not items and not words:
            continue
        shut = sum(1 for c in items + words if c in denied)
        head = "%s · %d" % (title, len(items) + len(words))
        if shut:
            head += " · %s %d" % (CLOSED, shut)
        lines = [_mark(c, denied) for c in items]
        # Слова игры суда одной строкой на статус: 34 отдельные строки заслонили бы остальное.
        for mark, group in ((OPEN, [w for w in words if w not in denied]),
                            (CLOSED, [w for w in words if w in denied])):
            if group:
                lines.append("%s слова игры: %s" % (mark, ", ".join(w.lstrip("/") for w in group)))
        doc.block(head, lines, "группа: %s" % group_key(title))

    doc.block("👑 Управление ботом · не настраивается", ["%s %s" % (CLOSED, c) for c in MANAGE])
    doc.block("📋 Служебные · только создатель", ["%s %s" % (CLOSED, c) for c in creator])
    doc.block("⚙️ Управление правами", HELP_RIGHTS.split("\n"))
    doc.block("🚫 Блокировка участника", HELP_BLOCK.split("\n"))
    return doc.result()


def to_entities(spans):
    """Пролёты -> сущности Telethon: жирный и сворачиваемая цитата (blockquote collapsed)."""
    from telethon.tl.types import MessageEntityBlockquote, MessageEntityBold

    entities = []
    for kind, offset, length in spans:
        if kind == "bold":
            entities.append(MessageEntityBold(offset=offset, length=length))
        else:
            entities.append(MessageEntityBlockquote(offset=offset, length=length, collapsed=True))
    return entities
