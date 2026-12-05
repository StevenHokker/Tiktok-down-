#!/usr/bin/env python3
# Патч: новые подписи родства (тёща, свёкор, шурин, деверь, дядя, двоюродный брат,
# племянник, сват...) и показ этой родни в /семья.
# Запуск из папки бота:  python patch_relatives.py
import shutil, sys

PATH = "fun_commands/marriage.py"
MARK = "MAX_EXTRA_RELATIVES"

A1_OLD = "def role_labels(focus, parents, kinds, spouse, exes, gender, shown, spouses=None):"
A1_NEW = "MAX_EXTRA_RELATIVES = 30   # сколько родственников по браку и боковых веток добавлять в /семья\n\n\n" + A1_OLD

A2_OLD = '''            put(partner, _by_gender(gender(partner), "зять", "невестка", "супруг(а) ребёнка"))
    return labels
'''
A2_NEW = '''            put(partner, _by_gender(gender(partner), "зять", "невестка", "супруг(а) ребёнка"))

    # ── Родня по браку и боковые ветви (то, что уже названо выше, не перезаписывается) ──
    fg = gender(focus)
    mine_set = set(mine)
    sp_parents = set(parents.get(spouse, ())) if spouse is not None else set()
    if spouse is not None:
        for par in sorted(sp_parents, key=str):
            if fg == "m":
                text = _by_gender(gender(par), "тесть", "тёща", "родитель жены")
            elif fg == "f":
                text = _by_gender(gender(par), "свёкор", "свекровь", "родитель мужа")
            else:
                text = _by_gender(gender(par), "родитель супруга", "родитель супруги",
                                  "родитель супруга(и)")
            put(par, text)
        for sib in sorted(shown, key=str):
            if sib in (focus, spouse) or not (sp_parents & set(parents.get(sib, ()))):
                continue
            g = gender(sib)
            if fg == "m":
                text = _by_gender(g, "шурин", "свояченица", "брат/сестра жены")
            elif fg == "f":
                text = _by_gender(g, "деверь", "золовка", "брат/сестра мужа")
            else:
                text = _by_gender(g, "брат супруга(и)", "сестра супруга(и)", "брат/сестра супруга(и)")
            put(sib, text)

    sibs = {o for o in shown if o != focus and mine_set & set(parents.get(o, ()))}
    for s in sorted(sibs, key=str):
        partner = (spouses or {}).get(s)
        if partner is not None:
            put(partner, _by_gender(gender(partner), "зять", "невестка", "супруг(а) брата/сестры"))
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
                    put(par, _by_gender(gender(par), "сват", "сватья", "сват/сватья"))
        elif depth == 2:
            kg = gender(kid)
            who = "внука" if kg == "m" else "внучки" if kg == "f" else "внука/внучки"
            put(partner, _by_gender(gender(partner), "муж", "жена", "супруг(а)") + " " + who)
    return labels
'''

A3_OLD = '''    for pid in list(level):
        info = spouse_of(db, chat_id, pid)
        if info:
            level.setdefault(info[0], level[pid])
'''
A3_NEW = '''    # Родня по браку и боковые ветви: родители и братья/сёстры супруга(и), дяди/тёти,
    # двоюродные, племянники. Нужны для подписей (тёща, шурин, дядя...).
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
'''

src = open(PATH, encoding="utf-8").read()
if MARK in src:
    sys.exit("Уже установлено, ничего не делаю.")
for old in (A1_OLD, A2_OLD, A3_OLD):
    if src.count(old) != 1:
        sys.exit("Не нашёл нужное место в marriage.py (другая версия файла). Ничего не менял.")
shutil.copy(PATH, PATH + ".bak_rel")
src = src.replace(A1_OLD, A1_NEW, 1).replace(A2_OLD, A2_NEW, 1).replace(A3_OLD, A3_NEW, 1)
open(PATH, "w", encoding="utf-8").write(src)
print("Готово. Копия старого файла: " + PATH + ".bak_rel. Перезапусти бота.")
