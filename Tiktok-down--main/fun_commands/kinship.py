# -*- coding: utf-8 -*-
"""Кем приходятся друг другу супруги в кровосмесительном браке (по линиям родитель → ребёнок)."""


def _up(parents, start):
    """{предок: (колено, шёл ли путь через приёмную связь)}; сам человек — колено 0."""
    parents_of, kinds = parents
    found, frontier, depth = {start: (0, False)}, [start], 0
    while frontier and depth < 8:
        depth += 1
        nxt = []
        for person in frontier:
            for p in sorted(parents_of.get(person, ()), key=str):
                if p not in found:
                    found[p] = (depth, found[person][1] or kinds.get((person, p)) == "step")
                    nxt.append(p)
        frontier = nxt
    return found


def role_of(parents_of, kinds, who, other, gender):
    """Кем who приходится other («сестра», «дядя»…) или None, если общей родни нет."""
    def g(male, female, neutral):
        return male if gender == "m" else female if gender == "f" else neutral

    mine, theirs = _up((parents_of, kinds), who), _up((parents_of, kinds), other)
    if who in theirs:                       # who — предок other
        d, step = theirs[who]
        if d == 1:
            return g("отчим", "мачеха", "приёмный родитель") if step else g("отец", "мать", "родитель")
        names = {2: g("дедушка", "бабушка", "дедушка/бабушка"),
                 3: g("прадедушка", "прабабушка", "прадед/прабабушка")}
        return names.get(d, "предок (%d-е колено)" % d)
    if other in mine:                       # who — потомок other
        d, step = mine[other]
        if d == 1:
            return g("пасынок", "падчерица", "приёмный ребёнок") if step else g("сын", "дочь", "ребёнок")
        names = {2: g("внук", "внучка", "внук/внучка"), 3: g("правнук", "правнучка", "правнук/правнучка")}
        return names.get(d, "потомок (%d-е колено)" % d)
    common = set(mine) & set(theirs)
    if not common:
        return None
    best = min(common, key=lambda c: (mine[c][0] + theirs[c][0], str(c)))
    a, b = mine[best][0], theirs[best][0]
    if (a, b) == (1, 1):
        own = {p for p in parents_of.get(who, ()) if kinds.get((who, p)) != "step"}
        his = {p for p in parents_of.get(other, ()) if kinds.get((other, p)) != "step"}
        if own and own == his:
            return g("брат", "сестра", "брат/сестра")
        return g("сводный брат", "сводная сестра", "сводный брат/сестра")
    table = {
        (1, 2): g("дядя", "тётя", "дядя/тётя"),
        (2, 1): g("племянник", "племянница", "племянник/племянница"),
        (2, 2): g("двоюродный брат", "двоюродная сестра", "двоюродный брат/сестра"),
        (1, 3): g("двоюродный дедушка", "двоюродная бабушка", "двоюродный дед/бабушка"),
        (3, 1): g("внучатый племянник", "внучатая племянница", "внучатый племянник"),
        (2, 3): g("двоюродный дядя", "двоюродная тётя", "двоюродный дядя/тётя"),
        (3, 2): g("двоюродный племянник", "двоюродная племянница", "двоюродный племянник"),
        (3, 3): g("троюродный брат", "троюродная сестра", "троюродный брат/сестра"),
    }
    return table.get((a, b), g("дальний родственник", "дальняя родственница", "дальняя родня"))


def pair_kin(parents_of, kinds, a, b, gender):
    """(кем a приходится b, кем b приходится a). gender — функция id → "m" | "f" | None."""
    unknown = "родня (связь в древе не найдена)"
    return (role_of(parents_of, kinds, a, b, gender(a)) or unknown,
            role_of(parents_of, kinds, b, a, gender(b)) or unknown)
