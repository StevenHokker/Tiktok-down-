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


def build_status(root=None):
    root = Path(root or ROOT)
    st = M.load_state(root)
    now = time.time()
    bk, trash = st.get("backup") or {}, st.get("trash") or {}
    lines = [f"🛠 СЕРВИС · {_when(now)}", "", "💾 Автобэкап"]
    problems = []
    for kind, title in (("data", "данные"), ("full", "полный")):
        info = bk.get(kind)
        left = ab.seconds_until_due(kind)
        nxt = "пора" if left == 0 else f"через {M.fmt_span(left)}"
        if info:
            lines.append(f"• {title}: {M.fmt_age(now - info['ts'])}, {M.fmt_size(info['size'])}, "
                         f"хранится {len(ab.list_backups(kind))} · следующий {nxt}")
            problems += info.get("problems", [])
        else:
            lines.append(f"• {title}: ещё не делался · следующий {nxt}")
    lines.append("• базы: " + ("✅ все проверены" if bk and not problems else
                              "⚠️ " + "; ".join(problems[:3]) if problems else "ещё не проверялись"))
    skipped = sum(len((bk.get(k) or {}).get("skipped", [])) for k in ("data", "full"))
    if skipped:
        lines.append(f"• ⚠️ пропущено больших/нечитаемых файлов: {skipped}")
    ext, tg = st.get("external") or {}, st.get("telegram") or {}
    copies = []
    if ext.get("dir"):
        copies.append("телефон " + ("⚠️" if ext.get("error") else "✅"))
    copies.append("Избранное " + (f"⚠️ {tg['error'][:60]}" if tg.get("error") else
                                  f"✅ {_when(tg['ts'])}" if tg.get("ts") else "ещё не отправлялось"))
    lines.append("• копии вне проекта: " + " · ".join(copies))
    if (st.get("last_error") or {}).get("text"):
        e = st["last_error"]
        lines.append(f"• ⚠️ последняя ошибка ({_when(e['ts'])}): {e['text']}")

    lines += ["", "🧹 Мусоросборник"]
    if trash.get("ts"):
        lines.append(f"• последний проход: {M.fmt_age(now - trash['ts'])}, убрано "
                     f"{M.fmt_size(trash.get('freed', 0))} ({trash.get('count', 0)} шт)")
        lines.append(f"• всего убрано: {M.fmt_size(trash.get('total', 0))} за {trash.get('runs', 0)} проходов")
    else:
        lines.append("• проходов ещё не было")
    if trash.get("db"):
        d = trash["db"]
        lines.append(f"• базы ({_when(trash['db_ts'])}): проверено {d['checked']}, сжато {d['vacuumed']}, "
                     f"старых записей аудита убрано {d['pruned']}")
    tdir = root / ".trash"
    if tdir.is_dir():
        lines.append(f"• корзина: {M.fmt_size(_tree(tdir))}")
    if trash.get("error"):
        lines.append(f"• ⚠️ ошибка: {trash['error']}")
    free = M.free_bytes(root)
    if free is not None:
        low = " ⚠️ мало, чистка усилена" if trash.get("low_disk") else ""
        lines.append(f"• свободно на диске: {M.fmt_size(free)}{low}")
    own, extra = project_sizes(root)
    lines += ["", "📦 Проект", f"• сам по себе: {M.fmt_size(own)} (код, базы, картинки)",
              "• служебное: " + " · ".join(f"{k} {M.fmt_size(v)}" for k, v in extra.items()),
              f"• всего в папке: {M.fmt_size(own + sum(extra.values()))}"]
    return "\n".join(lines)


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

    cmd = args[0] if args else "статус"
    rest = args[1:]
    try:
        if cmd in ("статус", "status"):
            await say(await asyncio.to_thread(build_status))
        elif cmd in ("список", "list"):
            await say(build_list())
        elif cmd in ("бэкап", "backup", "бекап"):
            kind = "full" if rest and rest[0] in ("полный", "full") else "data"
            await say(f"⏳ Делаю бэкап ({'полный' if kind == 'full' else 'данные'})…")
            path, tg_err = await ab.run_backup(kind, client)
            tail = f"\n⚠️ В Избранное не ушёл: {tg_err[:80]}" if tg_err else ""
            await say(f"✅ Готово: {M.fmt_size(path.stat().st_size)}{tail}\n\n" + await asyncio.to_thread(build_status))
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
