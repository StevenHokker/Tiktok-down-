# -*- coding: utf-8 -*-
"""Добавляет /стереть: полностью убирает человека из родословной чата. Запуск из папки проекта."""
import shutil
from pathlib import Path

M = Path("fun_commands/marriage.py")
MAIN = Path("main.py")

FUNC = '''def erase_person(db, chat_id, user_id):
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


'''

HANDLER = '''    @client.on(events.NewMessage(
        pattern=r"^/стереть(?:@\\w+)?(?:\\s+(?:@([A-Za-z0-9_]+)|(\\d{5,})))?\\s*$"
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
                    "👑 Укажи одного участника: ответом на сообщение, @username или числовым id.\\n"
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
            text += "\\n🗑 Убрано — " + ", ".join(parts) + "."
        await say(event, text)

'''

DOC_ANCHOR = "  /разусыновить      только создатель: снять с участника всех родителей (брак остаётся)\n"
DOC_LINE = "  /стереть           только создатель: полностью стереть участника из родословной чата\n"
FUNC_ANCHOR = "# ═══════════ Приют (добровольное сиротство) ═══════════\n"
HANDLER_ANCHOR = '    @client.on(events.NewMessage(\n        pattern=r"^/форсусыновить'
OWNER_OLD = '"/разусыновить", "/форсусыновить"'
OWNER_NEW = '"/разусыновить", "/стереть", "/форсусыновить"'


def need_one(s, anchor, what):
    if s.count(anchor) != 1:
        raise SystemExit("не нашёл место (%s), ничего не менял: код другой" % what)


s = M.read_text(encoding="utf-8").replace("\r\n", "\n")
m = MAIN.read_text(encoding="utf-8").replace("\r\n", "\n")

if "def erase_person(" in s:
    raise SystemExit("уже подключено")
if "\nimport shutil\n" not in s:
    if s.count("\nimport sqlite3\n") != 1:
        raise SystemExit("не нашёл, куда добавить import shutil: ничего не менял")
    s = s.replace("\nimport sqlite3\n", "\nimport shutil\nimport sqlite3\n", 1)

need_one(s, FUNC_ANCHOR, "блок приюта")
need_one(s, HANDLER_ANCHOR, "/форсусыновить")
need_one(m, OWNER_OLD, "OWNER_ONLY_COMMANDS в main.py")

s = s.replace(FUNC_ANCHOR, FUNC + FUNC_ANCHOR, 1)
s = s.replace(HANDLER_ANCHOR, HANDLER + HANDLER_ANCHOR, 1)
if s.count(DOC_ANCHOR) == 1:
    s = s.replace(DOC_ANCHOR, DOC_ANCHOR + DOC_LINE, 1)
m = m.replace(OWNER_OLD, OWNER_NEW, 1)

shutil.copy2(M, str(M) + ".bak_erase")
shutil.copy2(MAIN, str(MAIN) + ".bak_erase")
M.write_text(s, encoding="utf-8")
MAIN.write_text(m, encoding="utf-8")
print("готово: команда /стереть добавлена (только для владельца), перезапусти бота")
