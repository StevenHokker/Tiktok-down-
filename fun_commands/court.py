"""Суд чата: четыре раунда, прокурор, адвокат, подсудимый, свидетели и присяжные.

Это только слой Telegram: разбор команд, таймеры, доставка сообщений, файл
protocol.txt и восстановление заседания после перезапуска бота. Вся механика
(кубик d20, поправки, очки, присяжные, голосование) живёт в court_engine.py и
не знает про сеть, поэтому tools/court_sim.py и тесты гоняют сотни заседаний
без Telegram.

Дежурных нет: суд начинается, только когда прокурора и адвоката заняли люди. Каждый вывод
(ход, бросок, решение судьи) уходит в чат отдельным сообщением (court_data.SPLIT_OUTPUT).

Запуск: владелец отвечает на сообщение командой /суд или пишет /суд @username.
Дальше играют все, а список команд текущей фазы показывает /суд помощь:

  набор ролей      /суд прокурор · /суд адвокат
  раунд 1          /суд обвинение · /суд оправдываюсь | отказаться | признаю · /суд защита
  раунд 2          /суд давление | экспертиза <предмет> · /суд дожать
                   /суд оспорить | апелляция | защита | экспертиза <предмет>
  раунд 3          /суд свидетель @имя · /суд принять | отказаться · /суд показание
                   /суд допрос · /суд возражение · /суд пропустить
  раунд 4          /суд заключение · последнее слово подсудимого
  в любой момент   /суд улика <текст> · /суд противоречие <текст>
  присяжные        /суд лидер обвинения | оправдания · /суд убедить N | сомнение N
                   /суд объединить | порядок · /суд голос виновен | невиновен | недостаточно
  владелец         /суд отмена — оборвать заседание без вердикта

В чат идёт только игровая подача: ход процесса, броски, решения судьи, вердикт.
Подробный разбор расчётов простым языком суд присылает файлом protocol.txt
после вердикта.

Во время игры суд сообщения не удаляет. Когда вердикт и протокол уже в чате,
через CLEANUP_DELAY секунд суд стирает всё заседание (свои сообщения и команды
игроков), кроме карточки дела (сообщения о начале суда), вердикта и protocol.txt.
Команды игроков Telegram позволяет удалить только администратору: без прав
они остаются, и это не ошибка. Отключается флагом CLEANUP = False.

Состояние заседания хранится в court_state.db после каждого шага: перезапуск
бота не обрывает суд, заседание продолжается с того же места.
"""
import asyncio
import io
import random
import re
import sqlite3
import sys
import time
from pathlib import Path

from telethon import events

from administration.bot_logging import get_logger
from fun_commands import court_data as D
from fun_commands import court_engine as E

log = get_logger("court")

STATE_DB = Path(__file__).with_name("court_state.db")
CLEANUP = True               # после вердикта стереть заседание, кроме карточки, вердикта и протокола
CLEANUP_DELAY = 5.0          # пауза перед уборкой: дать прочитать вердикт, секунды
TICK = 1.0                   # как часто проверять таймеры, секунды
MAX_FAILS = 5                # подряд ошибок тика, после которых заседание закрывается
USERNAME = re.compile(r"@[A-Za-z0-9_]{5,32}")
CANCEL_WORDS = ("отмена", "отменить")   # /суд отмена: владелец обрывает заседание без вердикта

SESSIONS = {}                # chat_id -> Session


# ───────────── Хранилище ─────────────

class Store:
    """Одна строка на чат: заседание целиком в JSON. Пока суд идёт, строка есть."""

    def __init__(self, path):
        self.path = Path(path)
        self._ready = False

    def _conn(self):
        conn = sqlite3.connect(self.path)
        if not self._ready:
            conn.execute("CREATE TABLE IF NOT EXISTS court_trials "
                         "(chat_id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL)")
            self._ready = True
        return conn

    def save(self, trial):
        try:
            conn = self._conn()
            with conn:
                conn.execute("INSERT OR REPLACE INTO court_trials VALUES (?, ?, ?)",
                             (trial.chat_id, E.to_json(trial), time.time()))
            conn.close()
        except Exception:
            log.exception("Не удалось сохранить состояние суда")

    def delete(self, chat_id):
        try:
            conn = self._conn()
            with conn:
                conn.execute("DELETE FROM court_trials WHERE chat_id = ?", (chat_id,))
            conn.close()
        except Exception:
            log.exception("Не удалось удалить состояние суда")

    def load_all(self):
        out = []
        try:
            conn = self._conn()
            rows = conn.execute("SELECT chat_id, data FROM court_trials").fetchall()
            conn.close()
        except Exception:
            log.exception("Не удалось прочитать состояние суда")
            return out
        for chat_id, data in rows:
            try:
                out.append(E.from_json(data))
            except Exception:
                log.exception("Заседание в чате %s повреждено, пропускаю", chat_id)
                self.delete(chat_id)
        return out


STORE = Store(STATE_DB)


class Session:
    def __init__(self, trial=None):
        self.trial = trial
        self.lock = asyncio.Lock()
        self.task = None
        self.fails = 0


# ───────────── Отправка ─────────────

async def say(client, chat_id, text, reply_to=None):
    sender = getattr(client, "send_human_message", None) or client.send_message
    return await sender(chat_id, text, parse_mode="html", link_preview=False, reply_to=reply_to)


def msg_id(message):
    """ID отправленного сообщения или None (клиент мог вернуть что угодно)."""
    value = getattr(message, "id", None)
    if value is None and isinstance(message, (list, tuple)) and message:
        value = getattr(message[0], "id", None)
    return value if isinstance(value, int) else None


def remember(trial, message_id, kind="junk"):
    """Запоминает сообщение для уборки после вердикта. kind: junk (сообщения суда),
    cmds (команды игроков) или keep (то, что остаётся в чате)."""
    if message_id is None:
        return
    bucket = getattr(trial, kind)
    if message_id not in bucket:
        bucket.append(message_id)


async def send_protocol(client, trial):
    """protocol.txt в UTF-8 после вердикта. Возвращает ID сообщения с файлом.
    Файл не ушёл: вердикт в чате уже есть, суд закрывается без него."""
    document = io.BytesIO(trial.protocol.encode("utf-8"))
    document.name = E.PROTOCOL_NAME
    try:
        sent = await client.send_file(
            trial.chat_id, document, force_document=True,
            caption="📎 Протокол заседания: подробный разбор расчётов простым языком.",
        )
        return msg_id(sent)
    except Exception:
        log.warning("Не удалось отправить protocol.txt", exc_info=True)
        try:
            await say(client, trial.chat_id, "⚠️ Протокол не удалось приложить файлом. Вердикт выше остаётся в силе.")
        except Exception:
            pass
    return None


async def deliver(client, session, reply_to=None):
    """Отправляет накопленные сообщения суда. Состояние сохраняется до отправки:
    после перезапуска уже показанное повторно не уходит."""
    trial = session.trial
    messages = E.take_outbox(trial)
    STORE.save(trial)
    for item in messages:
        try:
            sent = await say(client, trial.chat_id, item["text"], reply_to=reply_to if item["reply"] else None)
        except Exception:
            log.warning("Сообщение суда не отправлено", exc_info=True)
            continue
        mid = msg_id(sent)
        if not trial.card_id and item["text"].startswith("⚖️ <b>Дело №"):
            trial.card_id = mid or 0          # сообщение о начале суда остаётся навсегда
        elif trial.verdict_text and item["text"] == trial.verdict_text:
            remember(trial, mid, "keep")
        else:
            remember(trial, mid, "junk")
    if messages and trial.phase != "done":
        STORE.save(trial)
    if trial.phase == "done":
        await finalize(client, session)


async def purge(client, trial):
    """Стирает заседание, кроме карточки дела, вердикта и protocol.txt. Сначала свои
    сообщения суда (они удаляются всегда), потом команды игроков (для них нужны права
    администратора: без них Telegram откажет, и это не ошибка)."""
    keep = set(trial.keep) | {trial.card_id}
    for bucket in (trial.junk, trial.cmds):
        ids = [i for i in dict.fromkeys(bucket) if i not in keep]
        for start in range(0, len(ids), 100):
            try:
                await client.delete_messages(trial.chat_id, ids[start:start + 100])
            except Exception:
                log.warning("Не удалось удалить часть сообщений суда", exc_info=True)
    trial.junk, trial.cmds = [], []
    trial.cleaned = True


async def finalize(client, session):
    trial = session.trial
    if trial.protocol and not trial.sent:
        trial.sent = True
        remember(trial, await send_protocol(client, trial), "keep")
    if CLEANUP and trial.result and not trial.cleaned:
        STORE.save(trial)                      # список сообщений переживёт перезапуск до уборки
        await asyncio.sleep(CLEANUP_DELAY)
        await purge(client, trial)
    STORE.delete(trial.chat_id)
    if SESSIONS.get(trial.chat_id) is session:
        SESSIONS.pop(trial.chat_id, None)


# ───────────── Таймеры ─────────────

async def run_ticker(client, session):
    trial = session.trial
    try:
        while True:
            await asyncio.sleep(TICK)
            async with session.lock:
                if SESSIONS.get(trial.chat_id) is not session:
                    return
                try:
                    E.tick(trial, time.time(), random)
                    session.fails = 0
                except Exception:
                    session.fails += 1
                    log.exception("Ошибка тика суда (%s из %s)", session.fails, MAX_FAILS)
                    if session.fails < MAX_FAILS:
                        continue
                    trial.phase = "done"
                    trial.protocol = ""
                    E.say(trial, "❌ Суд остановлен из-за внутренней ошибки. Подробности в журнале.", solo=True)
                    E.flush_out(trial)
                await deliver(client, session)
                if trial.phase == "done":
                    return
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("Таймер суда остановлен")
        SESSIONS.pop(trial.chat_id, None)


def start_ticker(client, session):
    session.task = asyncio.ensure_future(run_ticker(client, session))


async def resume_trials(client):
    """Вызывается при старте бота: возобновляет заседания, которые не успели закончиться."""
    for trial in STORE.load_all():
        if trial.chat_id in SESSIONS:
            continue
        session = Session(trial)
        SESSIONS[trial.chat_id] = session
        try:
            async with session.lock:
                E.resume(trial, time.time(), random)
                await deliver(client, session)
            if trial.phase != "done":
                start_ticker(client, session)
            log.info("Суд в чате %s возобновлён", trial.chat_id)
        except Exception:
            log.exception("Не удалось возобновить суд в чате %s", trial.chat_id)
            SESSIONS.pop(trial.chat_id, None)


# ───────────── Разбор команд ─────────────

def split_command(rest):
    """«улика текст» -> ('улика', 'текст'). Текст после слова команды остаётся как есть,
    включая переводы строк: суд ничего в нём не правит."""
    parts = rest.split(None, 1)
    if not parts:
        return "", ""
    return parts[0], (parts[1] if len(parts) > 1 else "")


def canonical_verb(verb, arg):
    """Слово команды с учётом записи «/суд действие давление»."""
    canon = D.ALIASES.get((verb or "").strip().lower())
    if canon == "действие":
        word, _ = split_command(arg or "")
        return D.ALIASES.get(word.lower()) if word else None
    return canon


async def resolve_user(client, event, arg):
    """Участник для /суд свидетель: @username в тексте или автор сообщения, на которое ответили."""
    try:
        match = USERNAME.search(arg or "")
        if match:
            user = await client.get_entity(match.group(0))
        else:
            reply = await event.get_reply_message()
            if not reply:
                return None
            user = await reply.get_sender()
        if user is None or getattr(user, "deleted", False):
            return None
        info = E.person(user)
        info["bot"] = bool(getattr(user, "bot", False))
        return info
    except Exception:
        log.info("Не удалось определить участника для /суд свидетель", exc_info=True)
        return None


async def start_trial(client, event, username):
    chat_id = event.chat_id
    session = Session()
    SESSIONS[chat_id] = session  # место занято сразу, до любых await
    try:
        reply_target = event.id
        if username:
            accused = await client.get_entity(username)
        else:
            reply = await event.get_reply_message()
            if not reply:
                await say(client, chat_id,
                          "⚖️ Ответь на сообщение участника командой /суд или используй /суд @username.",
                          reply_to=event.id)
                SESSIONS.pop(chat_id, None)
                return
            accused = await reply.get_sender()
            reply_target = reply.id
        if not accused or getattr(accused, "bot", False) or getattr(accused, "deleted", False):
            await say(client, chat_id, "❌ Не удалось определить подсудимого.", reply_to=event.id)
            SESSIONS.pop(chat_id, None)
            return
        trial = E.new_trial(chat_id, accused, time.time(), random)
        remember(trial, event.id, "cmds")
        session.trial = trial
        async with session.lock:
            await deliver(client, session, reply_to=reply_target)
        start_ticker(client, session)
    except Exception:
        log.exception("Ошибка /суд")
        SESSIONS.pop(chat_id, None)
        try:
            await say(client, chat_id, "❌ Ошибка суда. Подробности в журнале ошибок.", reply_to=event.id)
        except Exception:
            pass


async def play_command(client, event, session, rest, verb=None, arg=None):
    """Игровая команда /суд <слово> [текст]. Свободный текст идёт в движок дословно."""
    if session.trial is None:
        return
    if verb is None:
        verb, arg = split_command(rest)
    target = None
    if canonical_verb(verb, arg) == "свидетель":
        target = await resolve_user(client, event, arg)
    sender = await event.get_sender()
    user = E.person(sender) if sender is not None else {"id": event.sender_id, "name": "Участник"}
    async with session.lock:
        if SESSIONS.get(event.chat_id) is not session or session.trial.phase == "done":
            return
        remember(session.trial, event.id, "cmds")
        E.handle(session.trial, user, verb, arg, time.time(), random, msg_id=event.id, target=target)
        await deliver(client, session, reply_to=event.id)


# ───────────── Отмена заседания ─────────────

def is_owner(event):
    """Владелец бота: как в main.py (исходящие сообщения userbot или OWNER_ID)."""
    for name in ("__main__", "main"):
        check = getattr(sys.modules.get(name), "is_owner_event", None)
        if check:
            try:
                return bool(check(event))
            except Exception:
                return False
    return bool(getattr(event, "out", False))


async def cancel_trial(client, event, session):
    """/суд отмена: убивает заседание. Без вердикта и протокола; сообщения суда стираются
    так же, как после обычного суда (кроме карточки дела), состояние удаляется из базы."""
    chat_id = event.chat_id
    if not is_owner(event):
        await say(client, chat_id, "⛔ Отменить заседание может только владелец.", reply_to=event.id)
        return
    if session is None:
        await say(client, chat_id, "⚖️ Сейчас заседания нет, отменять нечего.", reply_to=event.id)
        return
    if session.trial is None:
        await say(client, chat_id, "⏳ Заседание ещё открывается. Повторите /суд отмена через секунду.",
                  reply_to=event.id)
        return
    trial = session.trial
    async with session.lock:
        if SESSIONS.get(chat_id) is session:
            SESSIONS.pop(chat_id, None)
        if session.task is not None and session.task is not asyncio.current_task():
            session.task.cancel()
        number = trial.number
        trial.phase = "done"
        trial.result = None
        trial.protocol = ""
        trial.sent = True
        trial.pending, trial.outbox = [], []
        remember(trial, event.id, "cmds")
        if CLEANUP:
            await purge(client, trial)
        STORE.delete(chat_id)
    await say(client, chat_id, f"🛑 Заседание по делу № {number} отменено владельцем. Вердикта не будет.",
              reply_to=event.id)


# ───────────── Регистрация ─────────────

def register_court(client):

    @client.on(events.NewMessage(pattern=r"(?is)^/суд(?:@\w+)?(?:\s+(.*))?$"))
    async def court_handler(event):
        if not event.is_group:
            return
        chat_id = event.chat_id
        rest = (event.pattern_match.group(1) or "").strip()
        session = SESSIONS.get(chat_id)
        username = rest if USERNAME.fullmatch(rest) else ""

        if rest.lower() in CANCEL_WORDS:
            await cancel_trial(client, event, session)
            return

        if rest == "" or username:
            if session is None:
                await start_trial(client, event, username)
            elif rest == "" and session.trial is not None:
                await play_command(client, event, session, "статус", "статус", "")
            else:
                reply = await say(client, chat_id,
                                  "⚖️ В зале уже идёт заседание. Новое дело начнётся после вердикта.",
                                  reply_to=event.id)
                if session.trial is not None:
                    remember(session.trial, event.id, "cmds")
                    remember(session.trial, msg_id(reply), "junk")
            return

        verb, arg = split_command(rest)
        if session is None:
            if canonical_verb(verb, arg) is not None:
                await say(client, chat_id,
                          "⚖️ Сейчас заседания нет. Владелец начинает дело командой /суд (ответом на сообщение).",
                          reply_to=event.id)
            return
        await play_command(client, event, session, rest, verb, arg)

    async def court_leave_handler(event):
        if not (getattr(event, "user_left", False) or getattr(event, "user_kicked", False)):
            return
        session = SESSIONS.get(event.chat_id)
        if session is None or session.trial is None:
            return
        ids = set(getattr(event, "user_ids", None) or [])
        if getattr(event, "user_id", None):
            ids.add(event.user_id)
        async with session.lock:
            for uid in ids:
                E.leave(session.trial, uid, time.time(), random)
            await deliver(client, session)

    # События входа и выхода идут мимо обёртки main.py: она проверяет владельца и
    # белый список по сообщениям (sender_id, текст) и на таких событиях падает.
    # Сам обработчик ничего не делает, если в чате нет идущего суда.
    register = getattr(type(client), "add_event_handler", None)
    if register is not None:
        register(client, court_leave_handler, events.ChatAction)
    else:
        client.on(events.ChatAction)(court_leave_handler)
