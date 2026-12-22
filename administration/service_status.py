# -*- coding: utf-8 -*-
"""Состояние автобэкапа и мусоросборника из Telegram (только владелец).

  /сервис               состояние
  /сервис бэкап         бэкап данных сейчас   (/сервис бэкап полный — весь проект + в «Избранное»)
  /сервис чистка        проход мусоросборника (/сервис чистка проверка — без удаления)
  /сервис список        архивы бэкапов
  /сервис файл          прислать свежий полный бэкап в «Избранное»
"""
import asyncio
import time
from pathlib import Path

from telethon import events

from administration.bot_logging import chunk_text, get_logger
from permissions.rights_view import _Doc, to_entities, utf16_len
from tools import auto_backup as ab
from tools import maintenance as M
from tools import trash_service as ts

log = get_logger("service")
ROOT = M.ROOT

HELP = ("🛠 СЕРВИС\n\n/сервис — состояние\n/сервис бэкап [полный] — сделать бэкап\n"
        "/сервис чистка [проверка] — запустить мусоросборник\n/сервис список — архивы\n"
        "/сервис файл — свежий полный бэкап в Избранное")


def _when(ts_):
    return time.strftime("%d.%m %H:%M", time.localtime(ts_))


def _tree(path):
    total = 0
    for cur, _d, files in __import__("os").walk(path):
        for f in files:
            try:
                total += (Path(cur) / f).stat().st_size
            except OSError:
                pass
    return total


def project_sizes(root):
    import os
    names = {".git": ".git", "auto_backups": "бэкапы", ".trash": "корзина",
             str(M.config_value(root, "DOWNLOAD_DIR", "downloads")): "загрузки", "logs": "логи"}
    own, extra = 0, {v: 0 for v in names.values()}
    for e in os.scandir(root):
        try:
            if e.is_symlink():
                continue
            size = e.stat().st_size if e.is_file() else _tree(e.path)
        except OSError:
            continue
        if e.name in names:
            extra[names[e.name]] += size
        else:
            own += size
    return own, extra


def _clock(ts_, now):
    """«сегодня в 18:10», «завтра в 04:00», иначе дата."""
    day = time.strftime("%d.%m", time.localtime(ts_))
    for shift, word in ((0, "сегодня"), (-86400, "вчера"), (86400, "завтра")):
        if day == time.strftime("%d.%m", time.localtime(now + shift)):
            return f"{word} в {time.strftime('%H:%M', time.localtime(ts_))}"
    return _when(ts_)


def _last_archive(kind, info):
    """Запись о последнем архиве; если состояние потеряно, берём данные с диска."""
    files = [p for _k, p in ab.list_backups(kind)]
    if info and (not files or ab.parse_name(files[-1].name)[1] <= info["ts"] + 60):
        return info
    if not files:
        return None
    try:
        return {"name": files[-1].name, "ts": ab.parse_name(files[-1].name)[1],
                "size": files[-1].stat().st_size}
    except OSError:
        return info


def _backup_lines(root, st, now):
    bk = st.get("backup") or {}
    lines, problems, skipped = [], [], []
    about = {"data": ("🗂 Данные", "только базы и json"),
             "full": ("📀 Полный", "весь проект, без config.py, cookies и сессии")}
    for kind, (title, what) in about.items():
        info = _last_archive(kind, bk.get(kind))
        left = ab.seconds_until_due(kind)
        files = [p for _k, p in ab.list_backups(kind)]
        total = 0
        for f in files:
            try:
                total += f.stat().st_size
            except OSError:
                pass
        lines += [f"{title} (раз в {ab._interval(kind):g} ч)", f"  Что внутри: {what}"]
        if info:
            count = f", файлов: {info['files']}" if info.get("files") else ""
            lines += [f"  Последний: {_clock(info['ts'], now)} ({M.fmt_age(now - info['ts'])})",
                      f"  Размер: {M.fmt_size(info['size'])}{count}"]
            problems += info.get("problems", [])
            skipped += info.get("skipped", [])
        else:
            covered = kind == "data" and ab.list_backups("full")
            lines.append("  Последний: отдельного ещё не было, данные есть в полном архиве"
                         if covered else "  Последний: ещё не делался")
        lines.append(f"  Архивов на диске: {len(files)} из {ab._keep(kind)}, вместе {M.fmt_size(total)}")
        lines.append("  Следующий: " + ("пора, запустится в ближайшее время" if not left else
                                        f"через {M.fmt_span(left)} ({_clock(now + left, now)})"))
        lines.append("")
    if problems:
        lines.append("⚠️ Проблемы с базами: " + "; ".join(x[:100] for x in problems[:3]))
    else:
        lines.append("✅ Базы проверены, повреждений нет" if bk else "Базы ещё не проверялись")
    if skipped:
        lines.append(f"⚠️ Пропущено файлов ({len(skipped)}): " + "; ".join(x[:80] for x in skipped[:3]))
    ext, tg = st.get("external") or {}, st.get("telegram") or {}
    lines += ["", "Копии вне папки проекта:"]
    if ext.get("dir"):
        lines.append(("⚠️" if ext.get("error") else "✅") + f" Телефон: {ext['dir']}")
    if tg.get("error"):
        lines.append(f"⚠️ Избранное: {tg['error'][:80]}")
    elif tg.get("ts"):
        lines.append(f"✅ Избранное: отправлено {_clock(tg['ts'], now)}")
    else:
        lines.append("⏳ Избранное: ещё не отправлялось. Туда уходит только полный архив; "
                     "отправить свежий вручную: /сервис файл")
    if (st.get("last_error") or {}).get("text"):
        e = st["last_error"]
        lines.append(f"⚠️ Последняя ошибка ({_when(e['ts'])}): {e['text']}")
    return lines


def _trash_lines(root, st, now):
    trash = st.get("trash") or {}
    every = max(10, float(M.config_value(root, "TRASH_INTERVAL_MIN", ts.INTERVAL_MIN)))
    lines = []
    if trash.get("ts"):
        lines.append(f"Последний проход: {_clock(trash['ts'], now)} ({M.fmt_age(now - trash['ts'])})")
        lines.append(f"Убрано: {M.fmt_size(trash.get('freed', 0))}, объектов: {trash.get('count', 0)}")
        for cat, (num, size) in (trash.get("cats") or {}).items():
            lines.append(f"  · {ts.tc.LABELS.get(cat, cat)}: {num} шт, {M.fmt_size(size)}")
        due = trash["ts"] + every * 60
        lines.append(f"Следующий: {_clock(due, now) if due > now else 'ожидается'} "
                     f"(каждые {M.fmt_span(every * 60)})")
        runs, total = trash.get("runs", 0), trash.get("total", 0)
        lines += ["", f"За всё время: {M.fmt_size(total)} за проходов: {runs}"]
        if runs:
            lines.append(f"В среднем за проход: {M.fmt_size(total / runs)}")
    else:
        lines.append("Проходов ещё не было")
    if trash.get("db"):
        d = trash["db"]
        lines += ["", f"Обслуживание баз (раз в {ts.DB_EVERY_DAYS} дней): {_clock(trash['db_ts'], now)}",
                  f"  · проверено баз: {d['checked']}",
                  f"  · сжато баз: {d['vacuumed']}, выиграно {M.fmt_size(d.get('saved', 0))}",
                  f"  · удалено старых записей журнала команд: {d['pruned']}"]
        if d.get("errors"):
            lines.append(f"  · ⚠️ ошибок: {d['errors']}")
    lines.append("")
    tdir = root / ".trash"
    keep = float(M.config_value(root, "TRASH_KEEP_HOURS", ts.tc.TRASH_KEEP_H))
    lines.append(f"Корзина .trash: {M.fmt_size(_tree(tdir) if tdir.is_dir() else 0)} "
                 f"(хранится {keep:g} ч, потом удаляется)")
    free = M.free_bytes(root)
    if free is not None:
        low = " ⚠️ мало, чистка усилена" if trash.get("low_disk") else ""
        lines.append(f"Свободно на диске: {M.fmt_size(free)}{low}")
    if trash.get("error"):
        lines.append(f"⚠️ Ошибка: {trash['error']}")
    return lines


def _project_lines(root):
    own, extra = project_sizes(root)
    about = {".git": "история версий git", "бэкапы": "служебные файлы в папке проекта",
             "корзина": "удалённое сборщиком, ждёт очистки", "загрузки": "скачанные видео и файлы",
             "логи": "журналы работы бота"}
    known = {".git", "auto_backups", ".trash", "logs",
             str(M.config_value(root, "DOWNLOAD_DIR", "downloads"))}
    top = []
    for e in root.iterdir():
        try:
            if e.name in known or e.is_symlink():
                continue
            top.append((e.stat().st_size if e.is_file() else _tree(e), e.name + ("/" if e.is_dir() else "")))
        except OSError:
            pass
    top.sort(reverse=True)
    lines = [f"Всего в папке: {M.fmt_size(own + sum(extra.values()))}", "",
             f"Сам проект (код, базы, картинки): {M.fmt_size(own)}"]
    lines += [f"  · {name}: {M.fmt_size(size)}" for size, name in top[:5]]
    if top[5:]:
        lines.append(f"  · остальное: {M.fmt_size(sum(s for s, _ in top[5:]))}")
    lines += ["", f"Служебное: {M.fmt_size(sum(extra.values()))}"]
    lines += [f"  · {k}: {M.fmt_size(v)} ({about[k]})" for k, v in extra.items()]
    ext = ab.BACKUP_DIR
    if root.resolve() not in ext.resolve().parents:
        count = len(ab.list_backups())
        lines += ["", f"Архивы бэкапов во внешней папке: {M.fmt_size(_tree(ext))}, архивов: {count}",
                  f"  · {ext}", "  · в «всего в папке» не входят"]
    return lines


def build_report(root=None):
    """Текст состояния и пролёты оформления: заголовки и свёрнутые цитаты."""
    root = Path(root or ROOT)
    st = M.load_state(root)
    now = time.time()
    doc = _Doc()
    doc.styled("bold", f"🛠 СЕРВИС · {_when(now)}")
    doc.add("\nНажми на цитату, чтобы раскрыть.\n")
    doc.block("💾 Автобэкап", _backup_lines(root, st, now))
    doc.block("🧹 Мусоросборник", _trash_lines(root, st, now))
    doc.block("📦 Проект", _project_lines(root))
    return doc.result()


def build_status(root=None):
    return build_report(root)[0]


def build_list():
    rows = [f"{'полный' if k == 'full' else 'данные'} · {_when(ab.parse_name(p.name)[1])} · "
            f"{M.fmt_size(p.stat().st_size)}" for k, p in reversed(ab.list_backups())]
    return "💾 АРХИВЫ\n\n" + ("\n".join(rows) if rows else "Архивов пока нет.")


async def handle(event, is_owner_event):
    if not is_owner_event(event):
        return
    client = event.client
    # кто вызвал, тому и отправляем: свои сообщения в Избранное, второму аккаунту в личку
    dest = "me" if getattr(event, "out", True) else event.sender_id
    args = (event.raw_text or "").lower().split()[1:]
    me = await client.get_me()
    send = getattr(client, "send_human_message", None) or client.send_message

    async def say(text):
        for part in chunk_text(text):
            await send(dest, part, parse_mode=None)
        if event.chat_id not in (me.id, getattr(event, "sender_id", me.id)):
            await send(event.chat_id, "✅ Ответил в личку.", reply_to=event.id, parse_mode=None)

    async def say_status(prefix=""):
        text, spans = await asyncio.to_thread(build_report)
        shift = utf16_len(prefix)
        if shift + utf16_len(text) > 4096:  # не влезло в одно сообщение: без оформления, частями
            await say(prefix + text)
            return
        spans = [(kind, offset + shift, length) for kind, offset, length in spans]
        await send(dest, prefix + text, formatting_entities=to_entities(spans), parse_mode=None)
        if event.chat_id not in (me.id, getattr(event, "sender_id", me.id)):
            await send(event.chat_id, "✅ Ответил в личку.", reply_to=event.id, parse_mode=None)

    cmd = args[0] if args else "статус"
    rest = args[1:]
    try:
        if cmd in ("статус", "status"):
            await say_status()
        elif cmd in ("список", "list"):
            await say(build_list())
        elif cmd in ("бэкап", "backup", "бекап"):
            kind = "full" if rest and rest[0] in ("полный", "full") else "data"
            await say(f"⏳ Делаю бэкап ({'полный' if kind == 'full' else 'данные'})…")
            path, tg_err = await ab.run_backup(kind, client)
            tail = f"\n⚠️ В Избранное не ушёл: {tg_err[:80]}" if tg_err else ""
            await say_status(f"✅ Готово: {M.fmt_size(path.stat().st_size)}{tail}\n\n")
        elif cmd in ("чистка", "clean"):
            dry = bool(rest and rest[0] in ("проверка", "dry"))
            await say("⏳ " + ("Проверяю мусор…" if dry else "Чищу…"))
            res = await asyncio.to_thread(ts.pass_once, ROOT, dry)
            if res is None:
                await say("⏳ Сейчас идёт другая служебная операция, повтори позже.")
            else:
                freed = 0 if dry else ts.record(res)
                body = res["text"].strip() or "Мусора нет."
                await say(("🔎 Проверка:\n" if dry else f"✅ Убрано {M.fmt_size(freed)}\n") + body[-2500:])
        elif cmd in ("файл", "file", "скачать"):
            fulls = [p for k, p in ab.list_backups("full")]
            if not fulls:
                await say("📭 Полных архивов пока нет.")
            else:
                await client.send_file(dest, str(fulls[-1]), caption=f"💾 {fulls[-1].name}")
        else:
            await say(HELP)
    except Exception as error:
        log.exception("Ошибка команды /сервис")
        await say(f"❌ {type(error).__name__}: {error}")


def register_service(client, original_add_event_handler, is_owner_event):
    async def entry(event):
        await handle(event, is_owner_event)

    original_add_event_handler(
        entry,
        events.NewMessage(incoming=True, outgoing=True,
                          pattern=r"^/(?:сервис|service)(?:@\w+)?(?:\s+.*)?$"),
    )
