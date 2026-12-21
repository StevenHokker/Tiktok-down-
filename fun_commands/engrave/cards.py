"""Карточки статистики в гравюре: people_card, words_card, hours_card, me_card (те же аргументы, что у stat_cards).

Принцип: быстро считывается. Один заголовок, одна плита на раздел, крупные цифры (от 24 px), один алый акцент на экран.
Гравюра живёт в черепе-эмблеме, портретах, обелисках и астролябии, а не в рамках и фоне.
Слои: 1) background + Scene → CairoSVG, 2) press.press (NumPy), 3) портреты, 4) TextLayer (Pillow, stroke 2).
"""
import io
import math

from fun_commands.engrave import background, charts, frames, photo, sigils
from fun_commands.engrave.core import ASH, BLACK, BLOOD, BONE, CARMINE, CRIMSON, SEAL, W, Scene
from fun_commands.engrave.engine import EngravingEngine
from fun_commands.engrave.press import press
from fun_commands.engrave.skull import ram_skull
from fun_commands.engrave.text import TextLayer, clean, days_text, font, num, times

PAD = 36
IW = W - 2 * PAD
GAP = 22
INNER = 30                      # отступ текста от края плиты
last_boxes = []


class Card:
    """Холст карточки: гравюра (Scene), надписи (TextLayer), портреты. Раскладка идёт сверху вниз по y."""

    def __init__(self, seed, est_h=2000):
        self.seed = int(seed) % 100000
        self.sc = Scene(W, est_h)
        self.eng = EngravingEngine(self.sc, self.seed)
        self.tx = TextLayer()
        self.photos = []
        self._av = {}

    def panel(self, y0, y1, x0=PAD, x1=W - PAD):
        frames.panel(self.eng, x0, y0, x1, y1)

    def avatar(self, photo_bytes, name, cx, cy, d, hot=False):
        """Камея: резное кольцо в сцене и гравюрный растр-портрет отдельным слоем."""
        r = d / 2
        frames.cameo_ring(self.eng, cx, cy, r, hot, True)
        key = (id(photo_bytes) if photo_bytes else None, name, int(d))
        img = self._av.get(key)
        if img is None:
            img = photo.colour(photo_bytes, int(d), int(d), name, hot, period=max(2.4, d / 26))
            if not photo_bytes:
                photo.placeholder_letter(img, name, font("bold", int(d * 0.5)))
            img = photo.masked(img, photo.circle_mask(int(d), 1))
            self._av[key] = img
        self.photos.append((img, int(cx - d / 2), int(cy - d / 2)))

    def portrait(self, photo_bytes, name, x, y, w, h):
        """Портрет в стрельчатом окне: чёрное окно в раме, сверху растр по контуру окна."""
        inner = frames.lancet_frame(self.eng, x, y, w, h, 16, True)
        img = photo.colour(photo_bytes, int(w), int(h), name, True, period=max(2.8, w / 60))
        if not photo_bytes:
            photo.placeholder_letter(img, name, font("bold", int(w * 0.45)))
        self.photos.append((photo.masked(img, photo.poly_mask((int(w), int(h)), inner, (x, y))), int(x), int(y)))

    def emblem(self, cx, cy, size):
        ram_skull(self.eng, cx, cy, size)

    def header(self, title, period="", note="", y0=34):
        """Тонкая арка, крупный заголовок, одна строка с периодом."""
        yb = frames.slim_header(self.eng, y0)
        lines, f, s = self.tx.wrap(title, 960, 64, 34, "forum", 2)
        lh = int(s * 1.1)
        sub = " · ".join(x for x in (clean(period), clean(note)) if x)
        h = 14 + len(lines) * lh + (56 if sub else 10)
        frames.solid(self.eng, PAD, yb - 4, W - PAD, yb + h)
        y = yb + 14 + int(s * 0.72)
        for ln in lines:
            self.tx.t(W / 2, y, ln, f, BONE, "m")
            y += lh
        if sub:
            t, f2 = self.tx.fit(sub, 980, 32, 22, "med")
            self.tx.t(W / 2, y - lh + int(s * 0.3) + 38, t, f2, ASH, "m")
        return yb + h + GAP - 6

    def facts(self, y, items, big=76):
        """Одна плита с тремя числами в ряд."""
        items = list(items)[:3]
        if not items:
            return y
        n = len(items)
        h = 156
        self.panel(y, y + h)
        cw = IW / n
        for i, (val, lab) in enumerate(items):
            x0 = PAD + i * cw
            if i:
                self.eng.burin([(x0, y + 22), (x0, y + h / 2), (x0, y + h - 22)], 1.6, CARMINE, 0.9, "lens", 0.2)
            t, f = self.tx.fit(str(val), cw - 36, big, 38, "forum")
            self.tx.t(x0 + cw / 2, y + 30 + int(f.size * 0.72), t, f, BONE, "m")
            lt, lf = self.tx.fit(lab, cw - 24, 32, 20, "med")
            self.tx.t(x0 + cw / 2, y + h - 24, lt, lf, ASH, "m")
        return y + h + GAP

    def footer(self, y, left="Статистика чата"):
        self.eng.burin([(300, y + 14), (540, y + 14), (780, y + 14)], 1.4, CARMINE, 0.9, "lens", 0.2)
        self.eng.sc.dot(540, y + 14, 4, CRIMSON)
        self.tx.tt(W / 2, y + 54, left.upper(), font("bold", 30), ASH, 4.0, "m")
        return y + 76

    def finish(self, end_y):
        global last_boxes
        h = int(end_y)
        self.sc.h = h
        bg = background.make(W, h, self.seed)
        art = Scene(W, h)
        art.items = bg.items + self.sc.items
        art.count = bg.count + self.sc.count
        im = press(art.render(), self.seed, 0.55)
        for img, x, y in self.photos:
            im.paste(img, (x, y), img)
        self.tx.draw(im)
        last_boxes = list(self.tx.boxes)
        buf = io.BytesIO()
        im.save(buf, "PNG", compress_level=2)
        self.elements = art.count
        return buf.getvalue()


def _hero_frame(c, y, photo_bytes, name, hh=420):
    """Плита героя: портрет слева, эмблема-череп справа, текст между ними. → (x0 текста, ширина, y низа плиты)."""
    c.panel(y, y + hh)
    c.portrait(photo_bytes, name, PAD + 24, y + 24, 292, hh - 48)
    c.emblem(W - PAD - 100, y + hh / 2 + 6, 196)
    tx0 = PAD + 24 + 292 + 34
    return tx0, W - PAD - 190 - tx0, y + hh


# ───────────────────────── топ участников ─────────────────────────

def people_card(title, period, items, rows, photos, note="", kicker="Статистика чата"):
    n = len(rows)
    c = Card(n * 7 + 1, 1500 + 100 * n)
    y = c.header(title, period, note)
    if items:
        y = c.facts(y, items[:3])
    lead = rows[0]
    tx0, iw, bot = _hero_frame(c, y, photos.get(lead["uid"]), lead["name"])
    c.tx.tt(tx0, y + 66, "№ 1  ЛИДЕР", font("bold", 34), BLOOD, 4.0)
    lines, nf, ns = c.tx.wrap(lead["name"], iw, 64, 38, "forum", 2)
    ny = y + 134
    for ln in lines:
        c.tx.t(tx0, ny, ln, nf, BONE)
        ny += int(ns * 1.12)
    vt, vf = c.tx.fit(num(lead["value"]), iw + 120, 156, 70, "forum")
    c.tx.t(tx0, bot - 84, vt, vf, BLOOD)
    if lead.get("sub"):
        st, sf = c.tx.fit(lead["sub"] + " всех сообщений" if lead["sub"].endswith("%") else lead["sub"], iw + 120, 38, 24, "med")
        c.tx.t(tx0, bot - 32, st, sf, ASH)
    y = bot + GAP
    peak = lead["value"] or 1
    body = rows[1:]
    if body:
        rh = 128
        c.panel(y, y + rh * len(body) + 16)
        yy = y + 8
        for i, r in enumerate(body, 2):
            mid = yy + rh / 2
            if i > 2:
                frames.rule(c.eng, PAD + 24, W - PAD - 24, yy, CARMINE, False)
            c.tx.t(PAD + 46, mid + 16, str(i), font("forum", 48), BLOOD if i <= 3 else ASH, "m")
            c.avatar(photos.get(r["uid"]), r["name"], PAD + 138, mid, 92, hot=i <= 3)
            xn = PAD + 214
            vt = num(r["value"])
            vf = font("forum", 54)
            sub = r.get("sub") or ""
            sf = font("med", 36)
            sw = c.tx.tw(sub, sf) if sub else 0
            xv = W - PAD - 28 - (sw + 26 if sub else 0)
            vw = c.tx.tw(vt, vf)
            t, f = c.tx.fit(r["name"], xv - vw - 28 - xn, 48, 30, "forum")
            c.tx.t(xn, mid - 4, t, f, BONE)
            c.tx.t(xv, mid - 4, vt, vf, BONE, "r")
            if sub:
                c.tx.t(W - PAD - 28, mid - 4, sub, sf, ASH, "r")
            charts.bar(c.eng, xn, W - PAD - 30, mid + 30, 14, r["value"] / peak)
            yy += rh
        y = yy + 8 + GAP
    return c.finish(c.footer(y))


# ───────────────────────── топ слов ─────────────────────────

def words_card(title, period, items, rows, photos, section_title="Слова и кто чаще всех их говорит", note="",
               kicker="Статистика чата"):
    n = len(rows)
    c = Card(n * 5 + 2, 1500 + 200 * n)
    y = c.header(title, period, note)
    if items:
        y = c.facts(y, items[:3])
    peak = (rows[0]["total"] if rows else 1) or 1
    x0, xr = PAD + INNER, W - PAD - INNER
    # высоты считаем заранее: плита нужна до текста
    plan = []
    total = 16
    for i, r in enumerate(rows, 1):
        size = (110, 78, 66)[i - 1] if i <= 3 else 58
        leaders = r.get("leaders", ())[:3]
        top = total
        base = top + 12 + int(size * 0.74)
        bar = base + 24
        ly = bar + 22
        h = (ly + (88 if leaders else 0) + 16) - top
        plan.append((r, i, size, top, base, bar, ly))
        total += h
    c.panel(y, y + total + 6)
    for r, i, size, top, base, bar, ly in plan:
        frac = r["total"] / peak
        hot = i == 1
        if i > 1:
            frames.rule(c.eng, PAD + 24, W - PAD - 24, y + top - 4, CARMINE, False)
        cnt = num(r["total"])
        cf = font("forum", 76 if hot else 54)
        cw_ = c.tx.tw(cnt, cf)
        t, f = c.tx.fit(r["word"], xr - x0 - 56 - cw_ - 30, size, 36, "forum")
        c.tx.t(x0, y + base, str(i), font("forum", 42), BLOOD if hot else ASH)
        c.tx.t(x0 + 56, y + base, t, f, BLOOD if hot else BONE)
        c.tx.t(xr, y + base, cnt, cf, BLOOD if hot else BONE, "r")
        charts.bar(c.eng, x0 + 56, xr, y + bar, 16 if hot else 13, frac, hot=hot)
        chip = (xr - x0 - 56) / 3
        for j, (uid, name, cn) in enumerate(r.get("leaders", ())[:3]):
            cx0 = x0 + 56 + chip * j
            c.avatar(photos.get(uid), name, cx0 + 36, y + ly + 44, 66, hot=hot and j == 0)
            tx = cx0 + 84
            nums = str(num(cn))
            t2, f2 = c.tx.fit(name, chip - 84 - 8, 34, 22, "forum")
            c.tx.t(tx, y + ly + 38, t2, f2, BONE)
            c.tx.t(tx, y + ly + 76, nums, font("med", 36), BLOOD if hot and j == 0 else ASH)
    y += total + 6 + GAP
    return c.finish(c.footer(y))


# ───────────────────────── когда чат живёт ─────────────────────────

def _astro_labels(c, cx, cy, info, peak, hour_font=30, every=3):
    rt = info["ring_text"]
    for h in range(24):
        if h % every and h != peak:
            continue
        a = -math.pi / 2 + (h + 0.5) * 2 * math.pi / 24
        c.tx.t(cx + math.cos(a) * rt, cy + math.sin(a) * rt + hour_font * 0.34, f"{h:02d}", font("forum", hour_font),
               BLOOD if h == peak else BONE, "m")


def hours_card(data, period, days, day_names, day_full):
    c = Card(11, 2000)
    by_hour, by_day, grid = data["by_hour"], data["by_day"], data["grid"]
    total = data["total"] or 1
    peak_h = by_hour.index(max(by_hour))
    peak_d = by_day.index(max(by_day))
    night = round(data["night"] * 100 / total)
    y = c.header("Когда чат живёт", period, days_text(days))
    # астролябия слева, главные числа справа
    r_in, r_out = 70, 190
    Rend = r_out + 66 + 6
    ph = 2 * Rend + 72
    c.panel(y, y + ph)
    cx, cy = PAD + 18 + Rend, y + ph / 2
    info = charts.astrolabe(c.eng, cx, cy, r_in, r_out, by_hour, peak_h, hub_star=True, calm=True)
    _astro_labels(c, cx, cy, info, peak_h, 30, 3)
    rx = cx + Rend + 34
    ry = y + 40
    c.tx.t(rx, ry + 72, f"{peak_h:02d}:00", font("forum", 104), BLOOD)
    c.tx.t(rx, ry + 118, "самый живой час", font("med", 30), ASH)
    c.tx.t(rx, ry + 160, f"{num(by_hour[peak_h])} сообщений", font("med", 30), ASH)
    ry += 204
    for val, lab in ((day_full[peak_d], "самый живой день"), (f"{night}%", "сообщений ночью, с 0 до 6"),
                     (num(data["total"]), "сообщений за период")):
        t, f = c.tx.fit(val, W - PAD - 24 - rx, 46, 28, "forum")
        c.tx.t(rx, ry + 36, t, f, BONE)
        c.tx.t(rx, ry + 86, lab, font("med", 30), ASH)
        ry += 112
    y += ph + GAP
    # стена «день × час»
    py_, gx0 = 40, PAD + 82
    px_ = (W - PAD - 26 - gx0) / 24
    wall_h = 7 * py_
    sec_h = 64 + wall_h + 92
    c.panel(y, y + sec_h)
    c.tx.t(PAD + INNER, y + 46, "Когда пишут", font("forum", 40), BONE)
    c.tx.t(W - PAD - INNER, y + 46, "чем крупнее ромб, тем больше", font("med", 30), ASH, "r")
    wy = y + 64
    charts.lozenge_wall(c.eng, gx0, wy, px_, py_, grid, peak_d, peak_h)
    for d, nm in enumerate(day_names):
        c.tx.t(PAD + INNER, wy + (d + 0.5) * py_ + 10, nm, font("forum", 28), BLOOD if d == peak_d else BONE)
    for h in range(0, 24, 3):
        c.tx.t(gx0 + (h + 0.5) * px_, wy + wall_h + 34, f"{h:02d}", font("forum", 28), BLOOD if h == peak_h else BONE, "m")
    c.tx.t(PAD + INNER, wy + wall_h + 72, "реже → чаще", font("med", 30), ASH)
    c.tx.t(W - PAD - INNER, wy + wall_h + 72, f"максимум за час: {num(max(max(r_) for r_ in grid))}", font("med", 30), ASH, "r")
    y += sec_h + GAP
    # дни недели
    bar_h = 150
    sec_h = 60 + bar_h + 112
    c.panel(y, y + sec_h)
    c.tx.t(PAD + INNER, y + 46, "По дням недели", font("forum", 40), BONE)
    base = y + 60 + 40 + bar_h
    vmax = max(by_day) or 1
    colw = (IW - 2 * INNER) / 7
    for i, v in enumerate(by_day):
        xc = PAD + INNER + (i + 0.5) * colw
        hh = max(18.0, bar_h * v / vmax)
        hot = i == peak_d
        charts.obelisk(c.eng, xc, min(60, colw * 0.6), base, hh, hot=hot, lite=True)
        c.tx.t(xc, base - hh - 12, num(v), font("forum", 30), BLOOD if hot else BONE, "m")
        c.tx.t(xc, base + 36, day_names[i], font("forum", 32), BLOOD if hot else BONE, "m")
        c.tx.t(xc, base + 76, f"{round(v * 100 / total)}%", font("med", 30), ASH, "m")
    y += sec_h + GAP
    return c.finish(c.footer(y))


# ───────────────────────── личная карточка ─────────────────────────

def me_card(data, photo_bytes, uid, day_labels):
    seed = uid if isinstance(uid, int) else 1
    c = Card(seed, 2000)
    words, own = data["words"], data.get("own") or []
    n = num
    y = 14
    tx0, iw, bot = _hero_frame(c, y, photo_bytes, data["name"])
    c.tx.tt(tx0, y + 52, "УЧАСТНИК", font("bold", 24), ASH, 4.0)
    lines, nf, ns = c.tx.wrap(data["name"], iw, 50, 30, "forum", 2)
    ny = y + 104
    for ln in lines:
        c.tx.t(tx0, ny, ln, nf, BONE)
        ny += int(ns * 1.12)
    if data["rank30"]:
        rt = str(data["rank30"])
        rf = font("forum", 128 if c.tx.tw(rt, font("forum", 128)) < 170 else 90)
        by = bot - 74
        bb = c.tx.t(tx0, by, rt, rf, BLOOD)
        tl, tf = c.tx.fit(f"место из {data['of30']}", iw - (bb[2] - tx0) - 20, 32, 20, "bold")
        c.tx.t(bb[2] + 18, by - 44, tl, tf, BONE)
        tl, tf = c.tx.fit("по сообщениям за месяц", iw - (bb[2] - tx0) - 20, 26, 16, "med")
        c.tx.t(bb[2] + 18, by - 10, tl, tf, ASH)
    else:
        c.tx.t(tx0, bot - 90, "за месяц не писал(а)", font("bold", 32), BONE)
    sub = f"{data['share']}% всех сообщений" if data["d30"] else ""
    if data["kind"]:
        sub = (sub + " · " if sub else "") + data["kind"]
    if sub:
        t, f = c.tx.fit(sub, iw, 32, 18, "med")
        c.tx.t(tx0, bot - 26, t, f, ASH)
    y = bot + GAP
    # девять показателей одной плитой, три в ряд
    rank_all = f"{data['rank_all']} из {data['of_all']}" if data["rank_all"] else "нет"
    wk = f"{data['week_rank']} из {data['week_of']}" if data["week_rank"] else "не писал(а)"
    wk_label = "место за неделю" + (f" (было {data['week_prev']})" if data["week_prev"] else "")
    trend = data["trend"]
    cells = [(n(data["d1"]), "сообщений за сутки", BONE), (n(data["d7"]), "за неделю", BONE), (n(data["d30"]), "за месяц", BONE),
             (n(data["total"]), "сообщений всего", BONE), (n(data["streak"]), "дней подряд пишет", BONE),
             (data["wpm"], "слов в сообщении", BONE), (rank_all, "место за всё время", BONE),
             (trend, "к прошлой неделе", BLOOD if trend.startswith("-") else BONE), (wk, wk_label, BONE)]
    rh = 114
    c.panel(y, y + 3 * rh + 12)
    colw = IW / 3
    for k, (val, lab, colr) in enumerate(cells):
        cx_, ry = PAD + INNER + (k % 3) * colw, y + 12 + (k // 3) * rh
        vt, vf = c.tx.fit(str(val), colw - INNER - 14, 46, 26, "forum")
        c.tx.t(cx_, ry + 48, vt, vf, colr)
        lt, lf = c.tx.fit(lab, colw - INNER - 14, 30, 18, "med")
        c.tx.t(cx_, ry + 92, lt, lf, ASH)
    y += 3 * rh + 12 + GAP
    # сообщения по дням
    avg = round(sum(data["daily"]) / max(1, len(data["daily"])))
    bar_h = 140
    sec_h = 60 + bar_h + 70
    c.panel(y, y + sec_h)
    c.tx.t(PAD + INNER, y + 46, "По дням", font("forum", 40), BONE)
    t, f = c.tx.fit(f"28 дней, в среднем {n(avg)}", 520, 30, 18, "med")
    c.tx.t(W - PAD - INNER, y + 46, t, f, ASH, "r")
    base = y + 60 + bar_h + 6
    daily = data["daily"]
    vmax = max(daily) or 1
    cw2 = (IW - 2 * INNER) / len(daily)
    pk = daily.index(max(daily)) if max(daily) else -1
    for i, v in enumerate(daily):
        xc = PAD + INNER + (i + 0.5) * cw2
        charts.obelisk(c.eng, xc, cw2 * 0.78, base, max(8.0, bar_h * v / vmax) if v else 6.0, hot=(i == pk), lite=True)
        if (i % 3 == 0 or i == len(daily) - 1) and i < len(day_labels):
            c.tx.t(xc, base + 34, day_labels[i], font("med", 30), ASH, "m")
    if avg:
        yy = base - bar_h * avg / vmax
        for xx in range(PAD + INNER, W - PAD - INNER, 24):
            c.eng.stroke_between((xx, yy), (xx + 12, yy), 1.6, CRIMSON, 0.9, 0.0, "blunt", 0.1)
    y += sec_h + GAP
    # когда пишет + любимые слова
    peak_h = data["hours"].index(max(data["hours"])) if data["d30"] else 0
    r_in, r_out = 52, 118
    Rend = r_out + 66 + 6
    sec_h = 2 * Rend + 56
    c.panel(y, y + sec_h)
    acx, acy = PAD + 16 + Rend, y + sec_h / 2
    info = charts.astrolabe(c.eng, acx, acy, r_in, r_out, data["hours"], peak_h, hub_star=False, calm=True)
    _astro_labels(c, acx, acy, info, peak_h, 26, 3)
    c.tx.t(acx, acy + 16, f"{peak_h:02d}", font("forum", 44), BLOOD, "m")
    wx0 = acx + Rend + 34
    wy = y + 44
    c.tx.t(wx0, wy + 20, f"Пик в {peak_h:02d}:00", font("forum", 36), BLOOD)
    wy += 68
    if words:
        c.tx.t(wx0, wy + 16, "Любимые слова", font("med", 30), ASH)
        wy += 46
        peak = words[0][1] or 1
        for i, (w_, c_) in enumerate(words[:6]):
            sz = int(30 + 12 * (c_ / peak) ** 1.2)
            cnt = n(c_)
            cf = font("med", 30)
            t, f = c.tx.fit(w_, W - PAD - INNER - wx0 - c.tx.tw(cnt, cf) - 14, sz, 22, "forum")
            c.tx.t(wx0, wy + int(f.size * 0.74), t, f, BLOOD if i == 0 else BONE)
            c.tx.t(W - PAD - INNER, wy + int(f.size * 0.74), cnt, cf, BLOOD if i == 0 else ASH, "r")
            wy += int(f.size * 0.74) + 16
    y += sec_h + GAP
    if own:
        peak = max(p for _, _, p in own) or 1
        pos = []
        xx, yy, lh = PAD + INNER, 0, 0
        for i, (w_, c_, pct) in enumerate(own):
            sz = int(34 + 12 * (pct / peak) ** 1.2)
            meta = f"{n(c_)} {times(c_)}, {pct}%"
            mf = font("med", 30)
            t, f = c.tx.fit(w_, IW - 2 * INNER - c.tx.tw(meta, mf) - 20, sz, 24, "forum")
            need = c.tx.tw(t, f) + 10 + c.tx.tw(meta, mf) + 30
            if xx > PAD + INNER and xx + need > W - PAD - INNER:
                xx, yy, lh = PAD + INNER, yy + lh + 12, 0
            pos.append((t, f, meta, mf, xx, yy, i))
            xx += need
            lh = max(lh, int(f.size * 0.74) + 8)
        sec_h = 76 + yy + lh + 24
        c.panel(y, y + sec_h)
        c.tx.t(PAD + INNER, y + 46, "Фирменные слова", font("forum", 40), BONE)
        for t, f, meta, mf, px, py, i in pos:
            base_ = y + 76 + py + int(f.size * 0.74)
            c.tx.t(px, base_, t, f, BLOOD if i == 0 else BONE)
            c.tx.t(px + c.tx.tw(t, f) + 10, base_, meta, mf, ASH)
        y += sec_h + GAP
    return c.finish(c.footer(y))
