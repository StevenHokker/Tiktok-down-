import asyncio
import inspect
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from types import MethodType

# Логи настраиваются первыми, чтобы в них попали и ошибки запуска.
from administration.bot_logging import (
    LOG_DIR,
    get_logger,
    install_asyncio_hook,
    setup_logging,
)

from internals import banner

banner.intro()
setup_logging()
log = get_logger("main")

from telethon import TelegramClient, events
from internals import glyphs
from config import API_ID, API_HASH, SESSION_NAME
from administration.command_logging import finish_command, log_command
from administration.error_alerts import start_error_alerts
from internals import antispam
from internals import repeat_guard
from internals.randomizer import choice as randomizer_choice
from internals.human_behavior import DEFAULT_REPLY, internal_pause
from permissions import rights_view
from permissions.denial_module import send_denial
from work_commands.tiktok.downloader import download_video, download_photos
from work_commands.youtube import download_youtube

OWNER_ID = None
# Участники с правами создателя. Юзернейм один раз превращается в ID и запоминается:
# если юзернейм освободится и его займёт другой человек, права ему не достанутся.
CO_OWNER_USERNAMES = ("stevenhokker",)
CO_OWNER_IDS = set()
START_TIME = None
_STARTUP_TASKS = set()   # ссылки на фоновые задачи запуска, чтобы их не собрал сборщик мусора

import config as _config

# Данные об устройстве берутся из config.py (необязательно).
# Если их нет, Telethon использует свои значения по умолчанию.
_device = {
    arg: getattr(_config, key)
    for key, arg in (
        ("DEVICE_MODEL", "device_model"),
        ("SYSTEM_VERSION", "system_version"),
        ("APP_VERSION", "app_version"),
    )
    if getattr(_config, key, None)
}

# Смена аккаунта (/сменаакк): если на прошлом запуске вошли в новый аккаунт, подменяем файл
# сессии сейчас, пока клиент не создан и файл никто не держит. Белый список (whitelist.db) не трогаем.
from administration import account_switch

account_switch.apply_pending_swap(SESSION_NAME)


def _new_client(session):
    return TelegramClient(
        session,
        API_ID,
        API_HASH,
        lang_code="ru",
        system_lang_code="ru-RU",
        **_device,
    )


client = _new_client(SESSION_NAME)


# ═══════════ ДОСТУП: белый список, права команд, владелец ═══════════

@contextmanager
def _open_db(path, timeout=5.0):
    """Соединение с коммитом и обязательным закрытием.

    Голый `with sqlite3.connect()` только коммитит и соединение не закрывает:
    оно висело до сборки мусора (на Python 3.13+ это ещё и ResourceWarning).
    """
    conn = sqlite3.connect(path, timeout=timeout)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


WHITELIST_DB = Path(__file__).with_name("whitelist.db")

def whitelist_init():
    with _open_db(WHITELIST_DB) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("""
            CREATE TABLE IF NOT EXISTS allowed_chats (
                chat_id INTEGER PRIMARY KEY,
                added_at INTEGER NOT NULL
            )
        """)

def chat_allowed(chat_id):
    return chat_id is not None and chat_id in ALLOWED_CHATS


ALLOWED_CHATS = set()


def refresh_allowed_chats():
    with _open_db(WHITELIST_DB) as db:
        ALLOWED_CHATS.clear()
        ALLOWED_CHATS.update(
            row[0] for row in
            db.execute("SELECT chat_id FROM allowed_chats")
        )


whitelist_init()

refresh_allowed_chats()

_original_add_event_handler = client.add_event_handler


async def _fix_command_symbols(event):
    glyphs.fix_command(event.message)


# регистрируется первым: остальные обработчики видят уже чистую команду
_original_add_event_handler(_fix_command_symbols, events.NewMessage(pattern=r"^/"))

# Команды, запрещённые обычным пользователям
RESTRICTED_COMMANDS = {
    "/суд",
    "/апокалипсис",

    "/download",
    "/fakenews",
    "/warcrime",
}

# Подкоманды ограниченных команд, которыми пользуются все участники:
# владелец открывает суд, а дальше играют сами участники (роли, ходы, присяжные).
# Список слов лежит рядом с остальными настройками суда.
from fun_commands.sud.court_data import PUBLIC_COMMANDS as COURT_PUBLIC_COMMANDS

PUBLIC_SUBCOMMANDS = {"/суд": set(COURT_PUBLIC_COMMANDS)}


def is_public_subcommand(command, parts):
    return len(parts) > 1 and parts[1].lower() in PUBLIC_SUBCOMMANDS.get(command, ())

# COMMAND_RIGHTS_SYSTEM_V1

# Команды, ответы которых идут без реплая на сообщение вызвавшего.
NO_REPLY_COMMANDS = {"/pidor", "/download"}

# Только владельцу, права не настраиваются (журналы, /repforgive, /форсбрак, /форсразвод, /разусыновить).
OWNER_ONLY_COMMANDS = ("/cmdlog", "/botlog", "/сервис", "/service", "/repforgive", "/форсбрак", "/форсразвод", "/разусыновить", "/стереть", "/форсусыновить", "/форсреп", "/antispam", "/killpet", "/фразы", "/human", "/tiktok", "/тикток", "/тема", "/темасписок", "/ресурсы", "/сменаакк")

# Эти команды в журнал команд не пишутся, чтобы он не засорял сам себя.
UNLOGGED_COMMANDS = {"/cmdlog", "/botlog", "/сервис", "/service"}

# Внутренние команды, отчёт которых идёт в «Избранное»: перед ними своя пауза.
INTERNAL_PAUSE_COMMANDS = {"/cmdlog", "/botlog", "/сервис", "/service"}

# Обработчики, которым белый список не нужен (работают в любом чате).
WHITELIST_BYPASS_HANDLERS = ("handle_message", "handle_youtube_download", "handle_tiktok_toggle")

COMMAND_RIGHTS_DB = Path(__file__).with_name("command_rights.db")

KNOWN_COMMANDS = {
    "/pidor",
    "/суд",
    "/судьба",
    "/апокалипсис",
    "/проклятие",
    "/rep",
    "/repvote",
    "/reptop",
    "/addchat",
    "/removechat",
    "/chats",
    "/download",

    "/fakenews",
    "/cmdlog",
    "/botlog",
    "/сервис",
    "/warcrime",
}


# AUTO COMMAND DISCOVERY

def discover_event_commands(event):
    """Извлекает все slash-команды из regex обработчика."""

    pattern = getattr(event, "pattern", None)

    if pattern is None:
        return set()

    regex = getattr(pattern, "__self__", None)
    source = getattr(regex, "pattern", None)

    if source is None:
        source = getattr(pattern, "pattern", None)

    if not source:
        return set()

    if isinstance(source, bytes):
        source = source.decode("utf-8", errors="ignore")

    found = set()

    for match in re.finditer("/", source):
        tail = source[match.end():]

        # AUTO_DISCOVERY_V2
        # Группы: /(?:команда1|команда2) и /(команда1|команда2)
        if tail.startswith("(?:"):
            offset = 3
        elif tail.startswith("(") and not tail.startswith("(?"):
            offset = 1
        else:
            offset = None

        if offset is not None:
            closing = tail.find(")")

            if closing == -1:
                continue

            group = tail[offset:closing]

            for part in group.split("|"):
                name = re.match(
                    r"^([A-Za-zА-Яа-яЁё0-9_]+)",
                    part
                )

                if name:
                    found.add("/" + name.group(1).lower())

        else:
            name = re.match(
                r"^([A-Za-zА-Яа-яЁё0-9_]+)",
                tail
            )

            if name:
                found.add("/" + name.group(1).lower())

    return found


def update_known_commands(event):
    KNOWN_COMMANDS.update(
        discover_event_commands(event)
    )


def command_rights_init():
    with _open_db(COMMAND_RIGHTS_DB) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS command_rights (
                chat_id INTEGER NOT NULL,
                command TEXT NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('allow','deny')),
                PRIMARY KEY (chat_id, command)
            )
        """)


def normalize_command(command):
    """Приводит команду к единому виду для проверки прав."""
    command = (command or "").strip().split()[0] if command else ""
    if command.lstrip("/") in ("+", "-"):
        return "/repvote"
    return "/" + command.lstrip("/").split("@", 1)[0].lower() if command else ""


def is_owner_event(event):
    # Пока ID владельца не определён, никого не считаем владельцем.
    if OWNER_ID is None:
        return False

    # Исходящие сообщения userbot принадлежат владельцу.
    return bool(getattr(event, "out", False)) or event.sender_id == OWNER_ID or event.sender_id in CO_OWNER_IDS



def command_is_denied(chat_id, command):
    command = normalize_command(command)
    if not command:
        return False

    if command in OWNER_ONLY_COMMANDS:
        return True

    with _open_db(COMMAND_RIGHTS_DB, 10) as db:
        db.execute("PRAGMA busy_timeout=10000")
        row = db.execute(
            "SELECT mode FROM command_rights "
            "WHERE chat_id=? AND command=?",
            (chat_id, command)
        ).fetchone()

    # Явное allow/deny имеет приоритет над стандартными правами.
    if row is not None:
        return row[0] == "deny"

    return command in RESTRICTED_COMMANDS


def chat_denied_commands(chat_id, commands):
    """Закрытые в чате команды: один запрос вместо command_is_denied на каждую команду."""
    with closing(sqlite3.connect(COMMAND_RIGHTS_DB, timeout=10)) as db:
        rows = dict(db.execute(
            "SELECT command, mode FROM command_rights WHERE chat_id=?", (chat_id,)
        ))
    return rights_view.effective_denied(commands, rows, RESTRICTED_COMMANDS)


command_rights_init()

# BLOCKED_USERS_V2: заблокированных участников бот не воспринимает совсем.
# Хранилище и логика: internals/blocked_users.py

from internals import blocked_users as _blocked

BLOCKED_USERS = _blocked.BLOCKED_USERS
user_is_blocked = _blocked.is_blocked
block_user = _blocked.block
unblock_user = _blocked.unblock
list_blocked = _blocked.list_blocked

_blocked.init()
antispam.init()
repeat_guard.init()

# END COMMAND_RIGHTS_SYSTEM_V1



def _elapsed_ms(started):
    return int((time.monotonic() - started) * 1000)


BLOCK_MANAGEMENT_COMMANDS = {
    "/cmdblock", "/cmdunblock", "/cmdblocked", "/repforgive",
}

_MENTION_RE = re.compile(r"(?<![\w/])@([A-Za-z][A-Za-z0-9_]{3,31})")


async def _ignored_by_block(event, text, command):
    """True, если автор сообщения заблокирован в этом чате."""
    if getattr(event, "is_private", False):
        return False
    return user_is_blocked(event.chat_id, getattr(event, "sender_id", None))


async def _targets_blocked(event, text, command):
    """True, если команда или голос нацелены на заблокированного участника."""
    chat_id = event.chat_id
    if getattr(event, "is_private", False) or not _blocked.has_blocked(chat_id):
        return False

    is_command = command.startswith("/") or text in {"+", "-"}
    if not is_command:
        return False

    # Ответ на сообщение заблокированного.
    if getattr(event, "reply_to_msg_id", None):
        try:
            reply = await event.get_reply_message()
        except Exception:
            reply = None
        if reply is not None and user_is_blocked(chat_id, reply.sender_id):
            return True

    # @username или числовой ID заблокированного в тексте команды.
    hidden = _blocked.blocked_ids(chat_id)
    args = text.split()[1:]
    for arg in args:
        if arg.lstrip("-").isdigit() and int(arg) in hidden:
            return True

    for username in _MENTION_RE.findall(text):
        try:
            entity = await client.get_input_entity(username)
        except Exception:
            continue
        if getattr(entity, "user_id", None) in hidden:
            return True

    return False


async def _antispam_stops(event, text, command, loggable):
    """Учитывает команду в антиспаме. True: команду выполнять не надо."""
    spam = antispam.check(
        event.chat_id, getattr(event, "sender_id", None),
        getattr(event, "id", None),
    )
    if spam == antispam.WARN:
        if loggable:
            await log_command(event, text, command, status="denied")
        try:
            sender = await event.get_sender()
            name = (
                getattr(sender, "first_name", None)
                or getattr(sender, "username", None)
                or "Участник"
            )
            # PATCH_ANTISPAM_V2
            antispam.remember_name(event.chat_id, event.sender_id, name)
            strikes = antispam.strikes(event.chat_id, event.sender_id)
            pause = antispam.format_duration(
                antispam.block_seconds(event.chat_id, event.sender_id)
            )
            log.warning(
                "Антиспам: %s (id %s) в паузе %s, нарушение №%s, чат %s",
                name, event.sender_id, pause, strikes, event.chat_id,
            )
            if antispam.is_final_step(event.chat_id, event.sender_id):
                try:
                    chat_entity = await event.get_chat()
                    chat_name = getattr(chat_entity, "title", None) or event.chat_id
                    await client.send_message(
                        "me",
                        f"🛡 Антиспам: {name} (id {event.sender_id}) снова "
                        f"спамит командами в «{chat_name}». "
                        f"Нарушение №{strikes}, пауза {pause}.\n"
                        f"Снять паузу: /antispam free {event.sender_id}",
                        parse_mode=None,
                    )
                except Exception:
                    log.warning("Не удалось уведомить владельца об антиспаме", exc_info=True)
            await client.send_message(
                event.chat_id,
                antispam.warning_text(
                    name, event.chat_id, event.sender_id,
                ),
                reply_to=event.id,
                parse_mode=None,
            )
        except Exception:
            log.warning("Не удалось отправить предупреждение об антиспаме", exc_info=True)
        return True
    if spam == antispam.BLOCKED:
        return True
    if spam == antispam.BUSY:
        if antispam.busy_notice(event.chat_id):
            log.warning("Антиспам: общий лимит чата %s, команды игнорируются", event.chat_id)
            try:
                await client.send_message(
                    event.chat_id,
                    antispam.busy_text(),
                    reply_to=event.id,
                    parse_mode=None,
                )
            except Exception:
                log.warning("Не удалось отправить уведомление о перегрузке", exc_info=True)
        return True
    return False


async def _repeat_stops(event, text):
    """True: участник уже получал этот ответ недавно, команду выполнять не надо."""
    left, notify = repeat_guard.acquire(
        event.chat_id, getattr(event, "sender_id", None), text)
    if notify:
        try:
            await client.send_message(
                event.chat_id, repeat_guard.wait_text(left),
                reply_to=event.id, parse_mode=None)
        except Exception:
            log.warning("Не удалось предупредить о повторе", exc_info=True)
    return bool(left)


async def _whitelist_dispatch(callback, event, is_command=False):
    callback_name = getattr(callback, "__name__", "")

    text = (getattr(event, "raw_text", "") or "").strip()
    parts = text.split()

    command = parts[0].split("@")[0].lower() if parts else ""
    command = re.sub(r"^/q\d+$", "/q", command)

    # PATCH_VOTE_ONLY: обработчик оценок ловит все сообщения, но ему нужны
    # только «+» и «-». Иначе он первым попадает в журнал команд
    # вместо настоящего обработчика и искажает статус и время.
    if callback_name == "reputation_vote" and text not in {"+", "-"}:
        return

    # В журнал попадают только известные команды.
    loggable = command in KNOWN_COMMANDS and command not in UNLOGGED_COMMANDS

    owner = is_owner_event(event)

    # ЛИЧНЫЕ СООБЩЕНИЯ: команды там работают только у владельца. Остальным бот
    # не отвечает вообще (ни действием, ни отказом). Ссылки на скачивание не затронуты.
    if (
        getattr(event, "is_private", False)
        and not owner
        and command.startswith("/")
        and callback_name not in WHITELIST_BYPASS_HANDLERS
    ):
        return

    management = command in {
        "/addchat", "/removechat", "/chats",
        "/cmdrights", "/cmdallow", "/cmddeny", "/cmdreset",
        "/cmdblock", "/cmdunblock", "/cmdblocked"
    }

    # STRICT_WHITELIST: чаты вне белого списка (кроме личных сообщений) бот не
    # воспринимает совсем: ни ответов, ни отказов, ни скачивания ссылок.
    # Исключение: владелец может управлять списком (/addchat и др.) из любого чата.
    if (
        not getattr(event, "is_private", True)
        and not chat_allowed(event.chat_id)
        and not (management and owner)
    ):
        return

    # БЛОКИРОВКА: заблокированного участника бот не воспринимает совсем:
    # ни ответов, ни отказов, ни журнала, ни скачивания ссылок, ни голосов.
    # Владельца это не касается.
    if not owner and await _ignored_by_block(event, text, command):
        return

    # Сообщения, нацеленные на заблокированного (ответ на его сообщение или
    # его @username в команде), бот тоже не воспринимает.
    # Управление самой блокировкой и /repforgive владельцу доступны всегда.
    if (
        command not in BLOCK_MANAGEMENT_COMMANDS
        and await _targets_blocked(event, text, command)
    ):
        return

    # АНТИСПАМ: слишком частые команды участника (не владельца) → одно
    # предупреждение и временная пауза на все его команды в этом чате.
    # Во время паузы бот молчит.
    if not owner and (
        command in KNOWN_COMMANDS or (event.is_group and text in {"+", "-"})
    ):
        if await _antispam_stops(event, text, command, loggable):
            return

    # Репутационное голосование не вызывает заглушки.
    is_reputation_vote = (
        event.is_group and text in {"+", "-"}
    )

    restricted = (
        (command.startswith("/") or is_reputation_vote)
        and not is_public_subcommand(command, parts)
        and command not in ("/годжо", "/гиркин")
        and command_is_denied(event.chat_id, command)
    )

    if (
        management or restricted or command in OWNER_ONLY_COMMANDS
    ) and not owner:
        if loggable:
            await log_command(event, text, command, status="denied")

        if not is_reputation_vote:
            await send_denial(event, randomizer_choice, client=client)
        return

    # Проверка белого списка после проверки прав.
    if (
        callback_name not in WHITELIST_BYPASS_HANDLERS
        and not chat_allowed(event.chat_id)
        and not (management and owner)
    ):
        if loggable:
            await log_command(event, text, command, status="ignored")
        return

    # ПОВТОРЫ: только для обработчиков команд. Сборщики статистики тоже видят
    # эти сообщения, но они должны получать их всегда.
    if is_command and not owner and event.is_group and command.startswith("/"):
        if await _repeat_stops(event, text):
            if loggable:
                await log_command(event, text, command, status="denied")
            return

    # Итог команды пишет только её обработчик. Сборщики статистики видят то же
    # сообщение и раньше могли первыми записать «ok», скрыв ошибку самой команды.
    row_id = await log_command(event, text, command) if loggable and is_command else None
    started = time.monotonic()

    # Любая команда отвечает на сообщение вызвавшего её участника.
    # Исключения: /pidor (без реплая) и /download (команда удаляется сразу).
    # «+» и «-» не попадают сюда (это не slash-команды): их ответ на сообщение
    # цели оценки задаётся в reputation.say(). /суд и /warcrime сами указывают
    # reply_to на сообщение подсудимого.
    reply_token = None
    if command in KNOWN_COMMANDS:
        if command in NO_REPLY_COMMANDS:
            reply_token = DEFAULT_REPLY.set(None)
        else:
            reply_token = DEFAULT_REPLY.set((event.chat_id, event.id))

    try:
        if command in INTERNAL_PAUSE_COMMANDS:
            await internal_pause()

        result = callback(event)

        if inspect.isawaitable(result):
            await result

    except events.StopPropagation:
        finish_command(row_id, "ok", _elapsed_ms(started))
        raise

    except asyncio.CancelledError:
        repeat_guard.refund()
        finish_command(row_id, "interrupted", _elapsed_ms(started), "отменено")
        raise

    except Exception as exc:
        repeat_guard.refund()
        # Ошибку обработчика пишем в лог с трейсбеком и в журнал команд.
        # Бот при этом продолжает работать, как и раньше.
        log.exception(
            "Ошибка в обработчике %s (команда %s, чат %s)",
            callback_name or "?", command or "-", event.chat_id,
        )
        finish_command(
            row_id, "error", _elapsed_ms(started),
            f"{type(exc).__name__}: {exc}",
        )

    else:
        finish_command(row_id, "ok", _elapsed_ms(started))

    finally:
        repeat_guard.done()
        if reply_token is not None:
            DEFAULT_REPLY.reset(reply_token)


def _protected_add_event_handler(self, callback, event=None):

    # Автоматически регистрируем команды модуля
    if event is not None:
        update_known_commands(event)

    is_command = event is not None and bool(discover_event_commands(event))

    async def protected(event_obj):
        await _whitelist_dispatch(callback, event_obj, is_command)

    protected.__name__ = getattr(
        callback, "__name__", "protected_handler"
    )

    return _original_add_event_handler(protected, event)

client.add_event_handler = MethodType(
    _protected_add_event_handler, client
)

# =====================================


async def whitelist_commands(event):
    # Отказ не отправляем здесь:
    # его централизованно обрабатывает _whitelist_dispatch.
    if not is_owner_event(event):
        return
    _SEND_BYPASS.set(True)  # SEND_GUARD_V1

    command = (event.raw_text or "").strip().split(maxsplit=1)[0].split("@", 1)[0]

    if command == "/addchat":
        with _open_db(WHITELIST_DB) as db:
            db.execute("""
                INSERT OR IGNORE INTO allowed_chats
                (chat_id, added_at)
                VALUES (?, strftime('%s','now'))
            """, (event.chat_id,))
        ALLOWED_CHATS.add(event.chat_id)
        log.info("Доступ: чат %s добавлен в белый список", event.chat_id)

        await event.reply(
            f"✅ Чат добавлен в белый список.\n"
            f"🆔 ID: {event.chat_id}"
        )

    elif command == "/removechat":
        parts = (event.raw_text or "").strip().split(maxsplit=1)

        try:
            target_id = int(parts[1]) if len(parts) > 1 else event.chat_id
        except ValueError:
            await event.reply("❌ Неверный ID чата.")
            return

        with _open_db(WHITELIST_DB) as db:
            cursor = db.execute(
                "DELETE FROM allowed_chats WHERE chat_id=?",
                (target_id,)
            )

        ALLOWED_CHATS.discard(target_id)
        log.info("Доступ: чат %s убран из белого списка", target_id)

        # Базы статистики удалённого чата стираются.
        if cursor.rowcount:
            try:
                from fun_commands.stats.chat_stats import forget_chat as forget_chat_stats
                await forget_chat_stats(target_id)
            except Exception:
                log.warning("Не удалось стереть статистику чата %s", target_id, exc_info=True)

        # Кэш участников удалённого чата больше не нужен (репутация остаётся).
        try:
            from internals.members_cache import forget_chat
            forget_chat(target_id)
        except Exception:
            log.warning("Не удалось очистить кэш участников", exc_info=True)

        if cursor.rowcount:
            await event.reply(
                f"🗑 Чат {target_id} удалён из белого списка."
            )
        else:
            await event.reply(
                f"ℹ️ Чат {target_id} не найден в белом списке."
            )

    elif command == "/chats":
        with _open_db(WHITELIST_DB) as db:
            rows = db.execute("""
                SELECT chat_id FROM allowed_chats
                ORDER BY added_at
            """).fetchall()

        if not rows:
            await event.reply("📭 Белый список пуст.")
            return

        lines = ["🔐 Белый список", ""]

        for i, row in enumerate(rows, 1):
            chat_id = row[0]

            try:
                chat = await client.get_entity(chat_id)
                title = (
                    getattr(chat, "title", None)
                    or getattr(chat, "first_name", None)
                    or "Без названия"
                )
            except Exception:
                title = "Неизвестный чат"

            lines.append(f"{i:02d}. {title}")
            lines.append(f"🆔 {chat_id}")

        await event.reply("\n".join(lines))

# COMMAND_RIGHTS_HANDLERS_V1



def refresh_known_commands():
    """Собирает slash-команды из всех зарегистрированных обработчиков."""
    discovered = set()

    for builder, _callback in getattr(client, "_event_builders", []):
        discovered.update(discover_event_commands(builder))

    # Не показываем служебные команды управления правами
    discovered.difference_update({
        "/cmdrights",
        "/cmdallow",
        "/cmddeny",
        "/cmdreset",
        "/cmdblock",
        "/cmdunblock",
        "/cmdblocked",
    })

    discovered.discard("/repbottom")
    KNOWN_COMMANDS.discard("/repbottom")
    KNOWN_COMMANDS.update(discovered)

    return discovered


async def command_rights_commands(event):

    # Команды управления правами доступны только в белом списке
    if not chat_allowed(event.chat_id):
        return

    if not is_owner_event(event):
        return

    parts = (event.raw_text or "").strip().split(maxsplit=1)
    action = parts[0].split("@")[0].lower()

    if action == "/cmdrights":
        refresh_known_commands()
        text, spans = rights_view.render_rights(
            KNOWN_COMMANDS,
            chat_denied_commands(event.chat_id, KNOWN_COMMANDS),
            OWNER_ONLY_COMMANDS,
            {"/" + word for word in COURT_PUBLIC_COMMANDS},
        )
        await event.reply(
            text,
            formatting_entities=rights_view.to_entities(spans),
            link_preview=False,
        )
        return

    if len(parts) < 2:
        await event.reply(
            "Укажи команду или группу. Например: /cmdallow /суд или /cmddeny семья"
        )
        return

    # Название группы без «/» (семья, питомец, суд…): правим все её команды разом.
    group = None
    word = parts[1].strip().lower()
    if not word.startswith("/"):
        refresh_known_commands()
        group = rights_view.group_targets(
            word, KNOWN_COMMANDS, OWNER_ONLY_COMMANDS,
            {"/" + w for w in COURT_PUBLIC_COMMANDS},
        )
    if group:
        title, targets = group
        with _open_db(COMMAND_RIGHTS_DB) as db:
            if action == "/cmdreset":
                db.executemany(
                    "DELETE FROM command_rights WHERE chat_id=? AND command=?",
                    [(event.chat_id, c) for c in targets]
                )
                done = "♻️ стандартные права восстановлены"
            else:
                mode = "allow" if action == "/cmdallow" else "deny"
                db.executemany(
                    "INSERT INTO command_rights (chat_id, command, mode) VALUES (?, ?, ?) "
                    "ON CONFLICT(chat_id, command) DO UPDATE SET mode=excluded.mode",
                    [(event.chat_id, c, mode) for c in targets]
                )
                done = ("🟢 теперь доступна всем участникам" if mode == "allow"
                        else "🔒 теперь доступна только создателю")
        log.info("Доступ: %s группы %s, чат %s, кто %s", action, word, event.chat_id, event.sender_id)
        await event.reply(f"{title}: группа {done} (команд: {len(targets)}).")
        return

    target = normalize_command(parts[1])
    if target not in KNOWN_COMMANDS:
        await event.reply("❌ Неизвестная команда.")
        return

    if target in OWNER_ONLY_COMMANDS:
        await event.reply(
            "📋 Эта команда всегда доступна "
            "только создателю и не настраивается."
        )
        return

    if target in {"/addchat", "/removechat", "/chats", "/cmdrights", "/cmdallow",
                  "/cmddeny", "/cmdreset", "/cmdblock", "/cmdunblock", "/cmdblocked"}:
        await event.reply(
            "🔒 Команды управления доступом "
            "нельзя изменять через эту систему."
        )
        return

    log.info("Доступ: %s %s, чат %s, кто %s", action, target, event.chat_id, event.sender_id)

    if action == "/cmdreset":
        with _open_db(COMMAND_RIGHTS_DB) as db:
            cursor = db.execute(
                "DELETE FROM command_rights WHERE chat_id=? AND command=?",
                (event.chat_id, target)
            )

        await event.reply(
            "♻️ Стандартные права восстановлены."
            if cursor.rowcount
            else "ℹ️ Для этой команды уже действуют стандартные права."
        )
        return

    mode = "allow" if action == "/cmdallow" else "deny"

    if action not in {"/cmdallow", "/cmddeny"}:
        return

    with _open_db(COMMAND_RIGHTS_DB) as db:
        db.execute("""
            INSERT INTO command_rights (chat_id, command, mode)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, command)
            DO UPDATE SET mode=excluded.mode
        """, (event.chat_id, target, mode))

    if mode == "allow":
        label = "+ / - (голосование репутации)" if target == "/repvote" else target
        await event.reply(f"🟢 {label} теперь доступна всем участникам.")
    else:
        label = "+ / - (голосование репутации)" if target == "/repvote" else target
        await event.reply(f"🔒 {label} теперь доступна только создателю.")


_original_add_event_handler(
    command_rights_commands,
    events.NewMessage(
        pattern=r"^/(?:cmdrights|cmdallow|cmddeny|cmdreset)(?:@\w+)?(?:\s+.*)?$"
    )
)

# END COMMAND_RIGHTS_HANDLERS_V1

# BLOCK_COMMANDS_V1


async def user_block_commands(event):
    """/cmdblock, /cmdunblock, /cmdblocked: только создатель, только в группах из белого списка."""
    if not event.is_group or not chat_allowed(event.chat_id):
        return

    if not is_owner_event(event):
        return

    parts = (event.raw_text or "").strip().split(maxsplit=1)
    action = parts[0].split("@")[0].lower()

    if action == "/cmdblocked":
        rows = list_blocked(event.chat_id)
        if not rows:
            await event.reply("🚫 Заблокированных участников нет.")
            return
        lines = ["🚫 ЗАБЛОКИРОВАННЫЕ УЧАСТНИКИ", ""]
        for i, (user_id, name) in enumerate(rows):
            branch = "└" if i == len(rows) - 1 else "├"
            lines.append(f"{branch} {name} ({user_id})" if name else f"{branch} {user_id}")
        await event.reply("\n".join(lines))
        return

    target = None
    reply = await event.get_reply_message()
    if reply is not None:
        target = await reply.get_sender()
    elif len(parts) > 1 and parts[1].split():
        arg = parts[1].split()[0]
        try:
            target = await client.get_entity(int(arg) if arg.lstrip("-").isdigit() else arg)
        except Exception:
            await event.reply("❌ Не удалось найти участника.")
            return

    if target is None or getattr(target, "id", None) is None:
        await event.reply(f"Ответь командой на сообщение участника или укажи @username: {action} @user")
        return

    if target.id == OWNER_ID or target.id in CO_OWNER_IDS or getattr(target, "is_self", False):
        await event.reply("🙂 Себя блокировать не нужно.")
        return

    name = (
        getattr(target, "first_name", None)
        or getattr(target, "username", None)
        or getattr(target, "title", None)
        or str(target.id)
    )

    if action == "/cmdblock":
        if user_is_blocked(event.chat_id, target.id):
            await event.reply(f"ℹ️ {name} уже заблокирован.")
            return
        block_user(event.chat_id, target.id, name)
        log.info("Доступ: заблокирован %s в чате %s", target.id, event.chat_id)
        await event.reply(f"🚫 {name} заблокирован: бот больше не воспринимает его в этом чате.")
    else:
        if unblock_user(event.chat_id, target.id):
            log.info("Доступ: разблокирован %s в чате %s", target.id, event.chat_id)
            await event.reply(f"✅ {name} разблокирован: бот снова его воспринимает.")
        else:
            await event.reply(f"ℹ️ {name} не был заблокирован.")


_original_add_event_handler(
    user_block_commands,
    events.NewMessage(
        pattern=r"^/(?:cmdblock|cmdunblock|cmdblocked)(?:@\w+)?(?:\s+.*)?$"
    )
)


async def antispam_commands(event):
    """/antispam: настройка антиспама чата. Только владелец."""
    if not is_owner_event(event):
        return
    if not event.is_group or not chat_allowed(event.chat_id):
        return
    args = (event.raw_text or "").split()[1:]

    if args and args[0].lower() == "free":
        target = None
        if event.reply_to_msg_id:
            reply = await event.get_reply_message()
            target = getattr(reply, "sender_id", None)
        elif len(args) > 1 and args[1].lstrip("-").isdigit():
            target = int(args[1])
        if target is None:
            await event.reply("Ответь командой на сообщение участника или укажи ID: /antispam free 123")
        elif any([antispam.free(event.chat_id, target),
                  repeat_guard.free(event.chat_id, target)]):
            await event.reply("✅ Ограничения сняты.")
        else:
            await event.reply("ℹ️ У участника нет ограничений.")
        return

    if args and args[0].lower() == "repeat":
        await event.reply(repeat_guard.configure(event.chat_id, args[1:]))
        return
    if args and args[0].lower() == "reset":
        repeat_guard.reset_settings(event.chat_id)
    text = antispam.configure(event.chat_id, args)
    if not args or args[0].lower() in ("status", "статус"):
        text += "\n" + repeat_guard.USAGE
    await event.reply(text)


_original_add_event_handler(
    antispam_commands,
    events.NewMessage(pattern=r"^/antispam(?:@\w+)?(?:\s+.*)?$")
)


_original_add_event_handler(
    whitelist_commands,
    events.NewMessage(
        pattern=r"^/(?:addchat|chats)(?:@\w+)?$|^/removechat(?:@\w+)?(?:\s+-?\d+)?$"
    )
)


# PATCH_OWNER_GUARD: служебные команды зарегистрированы в обход
# _whitelist_dispatch, поэтому отказ чужим отправляем здесь.
async def owner_guard(event):
    if getattr(event, "out", False) or is_owner_event(event):
        return
    if getattr(event, "is_private", False):
        return
    if not chat_allowed(event.chat_id):
        return
    if user_is_blocked(event.chat_id, getattr(event, "sender_id", None)):
        return
    # Отказы тоже под антиспамом, иначе ими можно спамить бесконечно.
    command = (event.raw_text or "").split()[0].split("@")[0].lower()
    if await _antispam_stops(event, event.raw_text.strip(), command, False):
        return
    if command not in UNLOGGED_COMMANDS:
        await log_command(event, event.raw_text.strip(), command, status="denied")
    else:
        log.warning("Отказ: %s от %s в чате %s", command, event.sender_id, event.chat_id)
    try:
        await send_denial(event, randomizer_choice, client=client)
    except Exception:
        log.warning("Не удалось отправить отказ", exc_info=True)


_original_add_event_handler(
    owner_guard,
    events.NewMessage(
        incoming=True,
        pattern=(
            r"^/(?:addchat|chats|removechat|cmdrights|cmdallow|cmddeny|"
            r"cmdreset|cmdblock|cmdunblock|cmdblocked|antispam|cmdlog|botlog|сервис|service|темасписок|тема)"
            r"(?:@\w+)?(?:\s+.*)?$"
        ),
    ),
)


# ═══════════ РЕГИСТРАЦИЯ МОДУЛЕЙ ═══════════

from fun_commands.games.pidor import register_pidor
from fun_commands.games.predictions import register_predictions
from fun_commands.sud.court import register_court
from fun_commands.games.warcrime import register_warcrime
from fun_commands.social.reputation import register_reputation
from fun_commands.social.treat import register_treat
from fun_commands.family.marriage import register_marriage
from fun_commands.games.fake_news import register_fake_news
from fun_commands.stats.chat_stats import register_chat_stats

register_pidor(client)
register_predictions(client)
register_court(client)
register_warcrime(client)
register_reputation(client)
register_treat(client)
register_marriage(client)
register_fake_news(client)
register_chat_stats(client)
from internals.word_ban import register_word_ban, start_word_ban
register_word_ban(client, _original_add_event_handler, is_owner_event)
from fun_commands.games.amelius import register_amelius
register_amelius(client)
from fun_commands.stats.chat_cards import register_chat_cards
register_chat_cards(client)
from fun_commands.weather_art.command import register_weather
register_weather(client)
from fun_commands.stickers.qsticker import register_qsticker
register_qsticker(client)
from fun_commands.games.mogbattle import register_mogbattle
register_mogbattle(client, _original_add_event_handler)

# TAMAGOTCHI: общий питомец чата
try:
    from fun_commands.tamagotchi import register_tamagotchi
    register_tamagotchi(client)
except Exception:
    log.warning("Тамагочи чата не подключён", exc_info=True)

try:
    from fun_commands.gojo import register_gojo
    register_gojo(client)
except ImportError:
    log.warning("Годжо не подключён", exc_info=True)
try:
    from fun_commands.girkin import register_girkin
    register_girkin(client)
except ImportError:
    log.warning("Гиркин не подключён", exc_info=True)

from work_commands.tiktok.handler import install_tiktok_handler
from work_commands.youtube import install_youtube_handler

install_tiktok_handler(client, download_video, download_photos)
install_youtube_handler(client, download_youtube)

# Журналы: /cmdlog (команды) и /botlog (лог бота). Только владелец.
from administration.command_logging import register_command_logging
from administration.log_viewer import register_log_viewer

register_command_logging(client, _original_add_event_handler, is_owner_event)
register_log_viewer(client, _original_add_event_handler, is_owner_event)

# Состояние автобэкапа и мусоросборника: /сервис. Только владелец.
from administration.service_status import register_service
register_service(client, _original_add_event_handler, is_owner_event)

# Оформление древа: /тема и /темасписок. Только владелец.
from administration.themes import register_themes
register_themes(client, _original_add_event_handler, is_owner_event)

# /фразы и /human: идут через общий диспетчер, чужим отказ по OWNER_ONLY_COMMANDS.
from administration.bot_controls import register_bot_controls
register_bot_controls(client)

# Смена аккаунта бота: /сменаакк. Только владелец, только «Избранное».
from administration.account_switch import register_account_switch
register_account_switch(
    client, _original_add_event_handler, is_owner_event,
    SESSION_NAME, _new_client, lambda: OWNER_ID,
)

from internals.human_behavior import install_human_behavior
install_human_behavior(client)

# SEND_GUARD_V1: в чаты вне белого списка бот не пишет вообще
import contextvars as _cv
_SEND_BYPASS = _cv.ContextVar("send_bypass", default=False)


def _guard_sends(c):
    from internals.human_behavior import _peer_id
    for name in ("send_message", "send_human_message", "send_file"):
        orig = getattr(c, name, None)
        if orig is None or getattr(orig, "_wl_guard", False):
            continue

        def make(orig):
            async def guarded(*args, **kwargs):
                entity = args[0] if args else kwargs.get("entity")
                pid = None
                if entity is not None and not isinstance(entity, str):
                    pid = _peer_id(entity)
                if (isinstance(pid, int) and pid < 0 and not chat_allowed(pid)
                        and not _SEND_BYPASS.get()):
                    log.info("Чат %s вне белого списка: сообщение не отправлено", pid)
                    return None
                return await orig(*args, **kwargs)
            guarded._wl_guard = True
            return guarded

        setattr(c, name, make(orig))


_guard_sends(client)


async def load_co_owners():
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parent / "internals" / "co_owners.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    for name in CO_OWNER_USERNAMES:
        if name not in saved:
            try:
                saved[name] = (await client.get_entity(name)).id
                path.write_text(json.dumps(saved), encoding="utf-8")
            except Exception:
                log.warning("Не удалось найти @%s, права не выданы", name, exc_info=True)
                continue
        CO_OWNER_IDS.add(saved[name])
        log.info("Права создателя: @%s (ID %s)", name, saved[name])


async def main():
    global OWNER_ID, START_TIME
    START_TIME = time.monotonic()
    install_asyncio_hook()
    log.info("Запуск: подключаюсь к Telegram")
    await client.start()
    start_error_alerts(client)

    # PATCH_OWNER_FIRST: пока OWNER_ID пуст, свои команды владельца
    # считались бы чужими и получали отказ.
    me = await client.get_me()
    OWNER_ID = me.id
    await load_co_owners()

    # У каждого аккаунта свой кэш чатов: после смены аккаунта подгружаем диалоги и проверяем,
    # состоит ли новый аккаунт в чатах белого списка. Сам список не меняется.
    access_ok, access_missing = await account_switch.warm_whitelist_access(client, ALLOWED_CHATS)
    await account_switch.announce_switch(
        client, SESSION_NAME, access_ok, access_missing, len(ALLOWED_CHATS),
    )

    from internals.members_cache import start_members_refresher
    start_members_refresher(client)

    # Суд, не успевший закончиться до перезапуска, продолжается с того же места.
    # Идёт в фоне: отправка сообщений суда не должна задерживать запуск остального.
    try:
        from fun_commands.sud.court import resume_trials

        async def _resume_court():
            try:
                await resume_trials(client)
            except Exception:
                log.exception("Не удалось возобновить суд после перезапуска")

        _bg = asyncio.create_task(_resume_court())
        _STARTUP_TASKS.add(_bg)
        _bg.add_done_callback(_STARTUP_TASKS.discard)
    except Exception:
        log.exception("Не удалось возобновить суд после перезапуска")

    from tools.auto_backup import start_auto_backup
    start_auto_backup(client)
    from tools.trash_service import start_trash_collector
    start_trash_collector(client)
    from internals.keep_online import start_keep_online
    start_keep_online(client)
    from publishing.site_sync import start_site_sync
    start_site_sync()


    # Аватарки участников древа: фото профиля из Telegram кладутся в кэш и попадают в кружки на странице.
    try:
        from fun_commands.stats.avatars import start_avatar_refresher
        start_avatar_refresher(client)
    except Exception:
        log.warning("Аватарки древа не запущены", exc_info=True)

    log.info("Вход выполнен: %s (id %s)", me.first_name, me.id)

    # Статистика чата: сбор за месяц и дочитывание простоя.
    from fun_commands.stats.chat_stats import start_chat_stats
    await start_word_ban(client)
    start_chat_stats(client)
    from fun_commands.stickers.qsticker_soft import start_repaint
    start_repaint(client)

    # TAMAGOTCHI: часовой расчёт здоровья питомцев
    try:
        from fun_commands.tamagotchi import start_tamagotchi
        start_tamagotchi(client)
    except Exception:
        log.warning("Тамагочи чата не запущен", exc_info=True)

    # Чистим права на команды, которых больше нет в коде.
    try:
        from permissions.rights_cleanup import prune_stale_rights
        removed = prune_stale_rights(
            COMMAND_RIGHTS_DB,
            set(refresh_known_commands()) | set(KNOWN_COMMANDS),
        )
        for chat_id, cmd in removed:
            log.info("Удалено устаревшее право: %s (чат %s)", cmd, chat_id)
    except Exception:
        log.warning("Очистка прав пропущена", exc_info=True)

    log.info(
        "Готово: команд %d, чатов в белом списке %d",
        len(KNOWN_COMMANDS), len(ALLOWED_CHATS),
    )

    banner.ready(me.first_name, me.id, len(KNOWN_COMMANDS), len(ALLOWED_CHATS),
                 CO_OWNER_USERNAMES, LOG_DIR.name)

    from internals.resources import register as register_resources
    register_resources(client)

    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Бот остановлен пользователем (Ctrl+C)")
