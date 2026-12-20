# -*- coding: utf-8 -*-
"""Смена аккаунта юзербота командой /сменаакк. Только владелец и только в «Избранном».

Как это работает:
  1. Вход в новый аккаунт идёт в ОТДЕЛЬНУЮ временную сессию (<сессия>_pending.session).
     Рабочая сессия и бот при этом не трогаются: если что-то пошло не так, ничего не сломано.
  2. После успешного входа рядом кладётся маркер (<сессия>_pending.json) и бот перезапускается.
  3. В начале следующего запуска (до создания клиента) apply_pending_swap() переименовывает
     старую сессию в резервную (<сессия>.session-prev-<время>), а временную делает рабочей.
  4. Белый список лежит в whitelist.db и от сессии не зависит: он сохраняется как есть.
     Новый аккаунт должен состоять в чатах из списка: после запуска бот пришлёт в Избранное отчёт,
     каких чатов у нового аккаунта нет.

Команды:
  /сменаакк +79991234567    начать: Telegram пришлёт код на НОВЫЙ аккаунт
  /сменаакк код 1-2-3-4-5   код пиши через дефисы, иначе Telegram его сожжёт
  /сменаакк пароль ...      облачный пароль (если включена двухэтапная защита)
  /сменаакк отмена          прервать вход
  /сменаакк статус          на каком этапе вход и какие резервные сессии есть
  /сменаакк откат           вернуться на прежний аккаунт (из резервной сессии)
"""
import asyncio
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from telethon import events, errors

from administration.bot_logging import get_logger

log = get_logger("account_switch")

COMMAND = "/сменаакк"
FLOW_TTL = 600          # сколько секунд живёт начатый вход
KEEP_BACKUPS = 3        # сколько резервных сессий хранить
RESTART_DELAY = 3       # пауза перед перезапуском, чтобы ответ успел уйти

_PHONE_RE = re.compile(r"^\+?\d{10,15}$")


# ═══════════ ПУТИ И ФАЙЛЫ СЕССИИ (без Telegram, легко тестируется) ═══════════

def session_file(session_name):
    """Путь к файлу сессии так же, как его строит Telethon."""
    name = str(session_name)
    return Path(name if name.endswith(".session") else name + ".session")


def _base(session_name):
    name = str(session_name)
    return name[:-len(".session")] if name.endswith(".session") else name


def pending_base(session_name):
    """Имя временной сессии (без .session): его передаём в TelegramClient."""
    return _base(session_name) + "_pending"


def pending_file(session_name):
    return session_file(pending_base(session_name))


def marker_file(session_name):
    return Path(pending_base(session_name) + ".json")


def report_file(session_name):
    return Path(_base(session_name) + "_switch_report.json")


def _siblings(path):
    """Сам файл и его служебные хвосты sqlite, если они есть."""
    out = [path]
    for tail in ("-journal", "-wal", "-shm"):
        extra = path.with_name(path.name + tail)
        if extra.exists():
            out.append(extra)
    return out


def _remove_session(path):
    for p in _siblings(path):
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def list_backups(session_name):
    """Резервные сессии от новых к старым."""
    active = session_file(session_name)
    found = list(active.parent.glob(glob_escape(active.name) + "-prev-*"))
    found = [p for p in found if re.fullmatch(r".*-prev-\d{8}-\d{6}(?:-\d+)?", p.name)]
    return sorted(found, key=lambda p: p.name, reverse=True)


def glob_escape(text):
    return re.sub(r"([\[\]*?])", r"[\1]", text)


def prune_backups(session_name, keep=KEEP_BACKUPS):
    for old in list_backups(session_name)[keep:]:
        _remove_session(old)
        log.info("Удалена старая резервная сессия %s", old.name)


def _backup_path(session_name, now):
    active = session_file(session_name)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    path = active.with_name(active.name + "-prev-" + stamp)
    n = 1
    while path.exists():
        n += 1
        path = active.with_name("%s-prev-%s-%d" % (active.name, stamp, n))
    return path


def write_marker(session_name, me, kind="switch", now=None):
    data = {
        "kind": kind,
        "id": getattr(me, "id", None),
        "first_name": getattr(me, "first_name", None),
        "username": getattr(me, "username", None),
        "created": int(now if now is not None else time.time()),
    }
    marker_file(session_name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def clear_pending(session_name):
    _remove_session(pending_file(session_name))
    try:
        marker_file(session_name).unlink()
    except FileNotFoundError:
        pass


def apply_pending_swap(session_name, now=None):
    """Вызывается в самом начале запуска, пока клиент ещё не создан и файлы никто не держит.

    Возвращает данные маркера, если сессию сменили, иначе None.
    Если на полпути что-то сломалось, рабочая сессия возвращается на место.
    """
    marker = marker_file(session_name)
    pending = pending_file(session_name)
    if not marker.exists():
        return None
    if not pending.exists():
        # Маркер без сессии: остаток прерванного входа, убираем.
        clear_pending(session_name)
        return None

    try:
        info = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        clear_pending(session_name)
        log.warning("Маркер смены аккаунта повреждён, смена отменена")
        return None

    now = now if now is not None else time.time()
    active = session_file(session_name)
    backup = None
    try:
        if active.exists():
            backup = _backup_path(session_name, now)
            os.replace(active, backup)
            for extra in _siblings(active)[1:]:
                os.replace(extra, backup.with_name(backup.name + extra.name[len(active.name):]))
        os.replace(pending, active)
        for extra in _siblings(pending)[1:]:
            os.replace(extra, active.with_name(active.name + extra.name[len(pending.name):]))
    except OSError:
        log.exception("Не удалось подменить сессию, возвращаю прежнюю")
        if backup is not None and backup.exists() and not active.exists():
            os.replace(backup, active)
        return None

    try:
        marker.unlink()
    except FileNotFoundError:
        pass
    report_file(session_name).write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    prune_backups(session_name)
    log.info("Сессия подменена: новый аккаунт id %s", info.get("id"))
    return info


def prepare_rollback(session_name, current_id=None, now=None):
    """Кладёт самую свежую резервную сессию как «ожидающую». Возвращает (путь, ошибка)."""
    backups = list_backups(session_name)
    if not backups:
        return None, "Резервных сессий нет, откатываться некуда."
    src = backups[0]
    clear_pending(session_name)
    shutil.copyfile(src, pending_file(session_name))
    write_marker(session_name, _Info(None, "прежний аккаунт", None), kind="rollback", now=now)
    return src, None


class _Info:
    def __init__(self, id, first_name, username):
        self.id, self.first_name, self.username = id, first_name, username


# ═══════════ ПРОВЕРКА ДОСТУПА К ЧАТАМ БЕЛОГО СПИСКА ═══════════

async def _resolvable(client, chat_ids):
    async def check(cid):
        try:
            await client.get_input_entity(cid)
            return True
        except Exception:
            return False

    # Чаты проверяются одновременно: при холодном кэше каждая проверка может ходить в сеть.
    results = await asyncio.gather(*(check(cid) for cid in chat_ids))
    ok = [cid for cid, found in zip(chat_ids, results) if found]
    missing = [cid for cid, found in zip(chat_ids, results) if not found]
    return ok, missing


async def warm_whitelist_access(client, allowed_chats):
    """Проверяет, видит ли текущий аккаунт чаты из белого списка.

    У свежей сессии нет кэша чатов (у каждого аккаунта свои access_hash), поэтому бот не смог бы
    писать в чат по ID, пока там не появится новое сообщение. Если кого-то не нашли,
    один раз подгружаем диалоги и проверяем снова. Белый список при этом НЕ меняется.

    Возвращает (доступны, недоступны): списки ID групповых чатов.
    """
    groups = sorted(c for c in allowed_chats if isinstance(c, int) and c < 0)
    ok, missing = await _resolvable(client, groups)
    if missing:
        try:
            await client.get_dialogs()
        except Exception:
            log.warning("Не удалось подгрузить список диалогов", exc_info=True)
        ok, missing = await _resolvable(client, groups)
    if missing:
        log.warning("Аккаунт не видит %d чат(ов) из белого списка: %s", len(missing), missing)
    return ok, missing


def format_report(info, ok, missing, total):
    who = info.get("first_name") or "без имени"
    if info.get("username"):
        who += " (@%s)" % info["username"]
    if info.get("kind") == "rollback":
        head = "↩️ Вернул прежний аккаунт: %s." % who
    else:
        head = "✅ Аккаунт бота сменён: %s." % who
    lines = [
        head,
        "🆔 ID: %s" % info.get("id"),
        "",
        "🔐 Белый список сохранён: %d чат(ов)." % total,
    ]
    if total and not missing:
        lines.append("Новый аккаунт видит все групповые чаты из списка.")
    if missing:
        lines.append("")
        lines.append("⚠️ Этого аккаунта нет в %d чат(ах) из списка, там бот молчит:" % len(missing))
        lines += ["• %s" % cid for cid in missing]
        lines.append("Добавь аккаунт в эти чаты и перезапусти бота. Из списка они не удалены.")
    lines += [
        "",
        "Управлять ботом теперь можно только с этого аккаунта.",
        "Вернуться назад: /сменаакк откат",
    ]
    return "\n".join(lines)


async def announce_switch(client, session_name, ok, missing, total):
    """Если запуск идёт после смены аккаунта, шлёт отчёт в Избранное."""
    path = report_file(session_name)
    if not path.exists():
        return False
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    try:
        me = await client.get_me()
        # Данные берём у самого аккаунта: они точнее маркера.
        info["id"] = me.id
        info["first_name"] = getattr(me, "first_name", None)
        info["username"] = getattr(me, "username", None)
    except Exception:
        log.warning("Не удалось получить данные аккаунта для отчёта", exc_info=True)
    try:
        await client.send_message("me", format_report(info, ok, missing, total), parse_mode=None)
    except Exception:
        log.warning("Не удалось отправить отчёт о смене аккаунта", exc_info=True)
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    return True


# ═══════════ РАЗБОР КОМАНДЫ ═══════════

def normalize_phone(text):
    cleaned = re.sub(r"[\s\-()]", "", text or "")
    if not _PHONE_RE.match(cleaned):
        return None
    return cleaned if cleaned.startswith("+") else "+" + cleaned


def extract_code(text):
    """Код входа из любой записи: «1-2-3-4-5», «12 345», «12345»."""
    digits = re.sub(r"\D", "", text or "")
    return digits if 4 <= len(digits) <= 8 else None


def parse_command(text):
    """-> (действие, аргумент). Действия: help, phone, code, password, cancel, status, rollback."""
    parts = (text or "").strip().split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""
    if not arg:
        return "help", ""
    head, _, rest = arg.partition(" ")
    word = head.lower()
    if word in ("код", "code"):
        return "code", rest.strip()
    if word in ("пароль", "password", "pass"):
        # Пароль может содержать пробелы: берём всё после слова как есть.
        return "password", rest.strip()
    if word in ("отмена", "cancel"):
        return "cancel", ""
    if word in ("статус", "status"):
        return "status", ""
    if word in ("откат", "rollback"):
        return "rollback", ""
    return "phone", arg


HELP = (
    "🔁 Смена аккаунта бота\n\n"
    "1. /сменаакк +79991234567 (номер НОВОГО аккаунта)\n"
    "2. Telegram пришлёт код на новый аккаунт. Пришли его сюда через дефисы:\n"
    "   /сменаакк код 1-2-3-4-5\n"
    "   (если написать код слитно, Telegram может счесть его утёкшим и отозвать)\n"
    "3. Если включена двухэтапная защита: /сменаакк пароль ...\n\n"
    "После входа бот сам перезапустится на новом аккаунте. Белый список чатов сохранится.\n"
    "Другие действия: /сменаакк статус · /сменаакк отмена · /сменаакк откат"
)

PRIVATE_ONLY = "🔒 Эту команду пиши только в «Избранном» (чат с самим собой): там безопасно присылать код."


# ═══════════ ПРОЦЕСС ВХОДА ═══════════

class _Flow:
    def __init__(self, client, phone, phone_hash, now):
        self.client = client
        self.phone = phone
        self.phone_hash = phone_hash
        self.stage = "code"
        self.started = now


class AccountSwitcher:
    """Весь процесс входа в новый аккаунт. Каждый метод возвращает текст ответа."""

    def __init__(self, session_name, make_client, current_id, restart, now=time.time):
        self.session_name = session_name
        self.make_client = make_client    # make_client(имя_сессии) -> TelegramClient
        self.current_id = current_id      # функция: ID текущего аккаунта
        self.restart = restart            # async-функция перезапуска процесса
        self.now = now
        self.flow = None
        self._restart_task = None

    # ── служебное ──

    async def _drop(self):
        flow, self.flow = self.flow, None
        if flow is not None:
            try:
                await flow.client.disconnect()
            except Exception:
                log.debug("Не удалось закрыть временный клиент", exc_info=True)
        clear_pending(self.session_name)

    async def _expire_if_stale(self):
        if self.flow is not None and self.now() - self.flow.started > FLOW_TTL:
            await self._drop()
            return True
        return False

    @property
    def restarting(self):
        return self._restart_task is not None

    # ── шаги ──

    async def start(self, raw_phone):
        phone = normalize_phone(raw_phone)
        if phone is None:
            return "❌ Не похоже на номер. Пример: /сменаакк +79991234567"
        if self.restarting:
            return "⏳ Бот уже перезапускается."
        await self._drop()
        client = self.make_client(pending_base(self.session_name))
        try:
            await client.connect()
            sent = await client.send_code_request(phone)
        except errors.PhoneNumberInvalidError:
            await self._close(client)
            return "❌ Telegram не принял этот номер."
        except errors.FloodWaitError as e:
            await self._close(client)
            return "⏳ Telegram просит подождать %s с. Попробуй позже." % getattr(e, "seconds", "?")
        except errors.ApiIdInvalidError:
            await self._close(client)
            return "❌ API_ID/API_HASH в config.py не подходят."
        except Exception as e:
            log.exception("Не удалось запросить код входа")
            await self._close(client)
            return "❌ Не удалось запросить код: %s: %s" % (type(e).__name__, e)
        self.flow = _Flow(client, phone, getattr(sent, "phone_code_hash", None), self.now())
        return (
            "📨 Код отправлен в Telegram на новый аккаунт (чат «Telegram»).\n"
            "Пришли его через дефисы, например:\n/сменаакк код 1-2-3-4-5\n"
            "Время на ввод: %d мин. Сообщение с кодом я сразу удалю." % (FLOW_TTL // 60)
        )

    async def _close(self, client):
        try:
            await client.disconnect()
        except Exception:
            pass
        clear_pending(self.session_name)

    async def code(self, raw):
        if await self._expire_if_stale() or self.flow is None:
            return "ℹ️ Вход не начат или время вышло. Начни заново: /сменаакк +номер"
        if self.flow.stage != "code":
            return "ℹ️ Сейчас нужен облачный пароль: /сменаакк пароль ..."
        digits = extract_code(raw)
        if digits is None:
            return "❌ Не вижу код. Пример: /сменаакк код 1-2-3-4-5"
        flow = self.flow
        try:
            await flow.client.sign_in(phone=flow.phone, code=digits, phone_code_hash=flow.phone_hash)
        except errors.SessionPasswordNeededError:
            flow.stage = "password"
            return "🔑 Включена двухэтапная защита. Пришли облачный пароль:\n/сменаакк пароль ..."
        except errors.PhoneCodeInvalidError:
            return "❌ Код неверный. Проверь и пришли ещё раз."
        except (errors.PhoneCodeExpiredError, errors.PhoneCodeEmptyError):
            await self._drop()
            return (
                "⌛ Код просрочен или отозван. Так бывает, если он был написан слитно в сообщении.\n"
                "Начни заново (/сменаакк +номер) и пришли код через дефисы."
            )
        except errors.FloodWaitError as e:
            return "⏳ Слишком много попыток, подожди %s с." % getattr(e, "seconds", "?")
        except Exception as e:
            log.exception("Ошибка входа по коду")
            await self._drop()
            return "❌ Вход не удался: %s: %s" % (type(e).__name__, e)
        return await self._finish()

    async def password(self, pwd):
        if await self._expire_if_stale() or self.flow is None:
            return "ℹ️ Вход не начат или время вышло. Начни заново: /сменаакк +номер"
        if self.flow.stage != "password":
            return "ℹ️ Пароль пока не нужен: сначала пришли код."
        if not pwd:
            return "❌ Пароль пустой. Пример: /сменаакк пароль мойпароль"
        try:
            await self.flow.client.sign_in(password=pwd)
        except errors.PasswordHashInvalidError:
            return "❌ Пароль неверный. Пришли ещё раз."
        except errors.FloodWaitError as e:
            return "⏳ Слишком много попыток, подожди %s с." % getattr(e, "seconds", "?")
        except Exception as e:
            log.exception("Ошибка входа по паролю")
            await self._drop()
            return "❌ Вход не удался: %s: %s" % (type(e).__name__, e)
        return await self._finish()

    async def _finish(self):
        flow = self.flow
        try:
            me = await flow.client.get_me()
        except Exception as e:
            log.exception("Не удалось получить данные нового аккаунта")
            await self._drop()
            return "❌ Вошёл, но не смог прочитать аккаунт: %s: %s" % (type(e).__name__, e)
        if me is None:
            await self._drop()
            return "❌ Вход не завершился. Начни заново."
        if me.id == self.current_id():
            await self._drop()
            return "ℹ️ Это тот же аккаунт, под которым бот уже работает. Ничего не менял."
        # Закрываем соединение: так Telethon сохраняет сессию на диск.
        try:
            await flow.client.disconnect()
        except Exception:
            log.debug("Ошибка при закрытии временного клиента", exc_info=True)
        self.flow = None
        write_marker(self.session_name, me, kind="switch", now=self.now())
        log.info("Новый аккаунт принят (id %s), перезапуск", me.id)
        self._schedule_restart()
        name = getattr(me, "first_name", None) or "без имени"
        return (
            "✅ Вошёл как %s (id %s).\n"
            "Перезапускаюсь через %d с и продолжаю уже с нового аккаунта. "
            "Белый список чатов сохранится, отчёт пришлю в Избранное нового аккаунта.\n"
            "Если бот не поднялся сам, запусти его вручную: python main.py"
            % (name, me.id, RESTART_DELAY)
        )

    def _schedule_restart(self):
        async def later():
            await asyncio.sleep(RESTART_DELAY)
            await self.restart()
        self._restart_task = asyncio.ensure_future(later())

    async def cancel(self):
        had = self.flow is not None or pending_file(self.session_name).exists()
        await self._drop()
        return "🛑 Вход отменён, бот остался на прежнем аккаунте." if had else "ℹ️ Отменять нечего."

    def status(self):
        lines = []
        if self.flow is not None:
            left = max(0, int(FLOW_TTL - (self.now() - self.flow.started)))
            what = "жду код" if self.flow.stage == "code" else "жду облачный пароль"
            lines.append("⏳ Вход начат: %s (осталось %d с)." % (what, left))
        else:
            lines.append("Вход не начат.")
        backups = list_backups(self.session_name)
        lines.append("Резервных сессий: %d." % len(backups) if backups else "Резервных сессий нет.")
        return "\n".join(lines)

    async def rollback(self):
        if self.restarting:
            return "⏳ Бот уже перезапускается."
        await self._drop()
        src, err = prepare_rollback(self.session_name, self.current_id(), self.now())
        if err:
            return "ℹ️ " + err
        self._schedule_restart()
        return (
            "↩️ Возвращаю прежний аккаунт из резервной сессии. Перезапуск через %d с.\n"
            "Если бот не поднялся сам, запусти его вручную: python main.py" % RESTART_DELAY
        )


# ═══════════ ПОДКЛЮЧЕНИЕ К БОТУ ═══════════

def make_restart(client):
    """Перезапуск процесса на месте. Работает, пока бот запущен как `python main.py`."""
    async def restart():
        log.info("Перезапуск процесса для смены аккаунта")
        try:
            await client.disconnect()
        except Exception:
            log.debug("Ошибка при отключении перед перезапуском", exc_info=True)
        try:
            import logging
            logging.shutdown()
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except OSError:
            log.exception("Не удалось перезапустить процесс: запусти бота вручную")
            os._exit(0)
    return restart


def register_account_switch(client, original_add_event_handler, is_owner_event,
                            session_name, make_client, current_id, restart=None):
    """Регистрирует /сменаакк. Обработчик подключён в обход общей проверки команд:
    так текст с кодом и паролем не попадает в журнал команд (/cmdlog)."""
    switcher = AccountSwitcher(session_name, make_client, current_id, restart or make_restart(client))

    async def entry(event):
        # Чужим не отвечаем вообще: команда служебная, её существование не раскрываем.
        if not is_owner_event(event):
            return
        action, arg = parse_command(event.raw_text)
        sensitive = action in ("code", "password", "phone")

        # Только «Избранное»: в чужой личке или группе ответ и код увидели бы другие.
        if event.chat_id != current_id():
            if sensitive:
                try:
                    await event.delete()
                except Exception:
                    pass
            await event.reply(PRIVATE_ONLY)
            return

        # Номер, код и пароль не должны оставаться в переписке.
        if sensitive:
            try:
                await event.delete()
            except Exception:
                log.debug("Не удалось удалить сообщение с данными входа", exc_info=True)

        if action == "help":
            text = HELP
        elif action == "phone":
            text = await switcher.start(arg)
        elif action == "code":
            text = await switcher.code(arg)
        elif action == "password":
            text = await switcher.password(arg)
        elif action == "cancel":
            text = await switcher.cancel()
        elif action == "status":
            text = switcher.status()
        else:
            text = await switcher.rollback()

        # Ответ шлём в тот же чат, а не реплаем на удалённое сообщение.
        await client.send_message(event.chat_id, text, parse_mode=None)

    original_add_event_handler(
        entry,
        events.NewMessage(
            incoming=True, outgoing=True,
            pattern=r"(?i)^/сменаакк(?:@\w+)?(?:\s+[\s\S]*)?$",
        ),
    )
    return switcher
