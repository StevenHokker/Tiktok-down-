# -*- coding: utf-8 -*-
"""Детали схемы древа: карточки людей, аватарки, знаки браков, полосы поколений.

Каждая функция возвращает кусок SVG-разметки. Раскладку (кто где стоит) считает tree_site/image.py,
здесь только внешний вид. TREE_DEFS и TREE_CSS лежат внутри самого SVG, поэтому попадают и в PNG.
"""
import re
from xml.sax.saxutils import escape as _esc

NOTE_SIZE = 13        # кегль подписи брака («с 2026»); по нему же image.py меряет ширину

ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
         (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def roman(n):
    """1 → I, 2 → II… (поколения считаются сверху вниз, старшее — I)."""
    n, out = max(1, int(n)), ""
    for value, sign in ROMAN:
        while n >= value:
            out += sign
            n -= value
    return out


def gen_label(idx, total, num=None):
    """Подпись полосы: «I · СТАРШЕЕ ПОКОЛЕНИЕ», «II · ПОКОЛЕНИЕ», «III · МЛАДШЕЕ ПОКОЛЕНИЕ».

    idx и total — место ряда в семье (верхний ряд — «старшее»), num — номер поколения по времени браков."""
    if total <= 1:
        word = "ПОКОЛЕНИЕ"
    elif idx == 0:
        word = "СТАРШЕЕ ПОКОЛЕНИЕ"
    elif idx == total - 1:
        word = "МЛАДШЕЕ ПОКОЛЕНИЕ"
    else:
        word = "ПОКОЛЕНИЕ"
    return "%s · %s" % (roman(num or idx + 1), word)


def initials(name):
    """«Александр Ветров» → «АВ»; одно слово — одна буква."""
    out = ""
    for word in str(name).split():
        for ch in word:
            if ch.isalnum():
                out += ch.upper()
                break
        if len(out) == 2:
            break
    return out or "?"


def _x(text):
    return _esc(str(text))


_HEX8 = re.compile(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})(?![0-9a-fA-F])")


def compat_colors(css):
    """#rrggbbaa → rgba(r,g,b,a): 8-значный hex не знают Chrome/WebView до 62 и старый Samsung Internet
    (панели становятся прозрачными). rgba() понимают все."""
    def conv(m):
        r, g, b, a = (int(m.group(i), 16) for i in range(1, 5))
        return "rgba(%d,%d,%d,%s)" % (r, g, b, ("%.3f" % (a / 255.0)).rstrip("0").rstrip("."))
    return _HEX8.sub(conv, css)


# ───────────────────────── разметка элементов схемы ─────────────────────────

def band(x, y, w, h, label, text_y):
    """Полоса поколения с подписью слева сверху."""
    return ('<rect class="gen" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="18"/>'
            '<text class="gt" x="%.1f" y="%.1f">%s</text>' % (x, y, w, h, x + 22, text_y, _x(label)))


def gen_line(x1, x2, y):
    """Тонкий пунктир в просвете между поколениями."""
    return '<path class="gln" d="M%.1f %.1fH%.1f"/>' % (x1, y, x2)


def card(x, y, w, h, *, lines, size, meta, ini, focus, adopt, victim_text, victim_w, kin, kin_row,
         photo="", uid="", shine=0):
    """Карточка человека: тень, свечение, плашка, блик, аватар (фото или инициалы), имя, строка «роль · поколение».

    photo — data:-ссылка на фото профиля (пусто → в кружке инициалы), uid — id человека (для clipPath),
    shine — номер переливающегося градиента (0, 1, 2), чтобы блики на соседних карточках не совпадали.
    Плашка .card всегда есть в группе: скрипты берут по ней размеры карточки.
    """
    o = []
    o.append('<rect class="sh2" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="16"/>' % (x - 3, y + 11, w + 6, h))
    o.append('<rect class="sh1" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="14"/>' % (x - 1, y + 6, w + 2, h))
    o.append('<rect class="gl" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="17"/>' % (x - 4, y - 4, w + 8, h + 8))
    o.append('<rect class="card" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="13"/>' % (x, y, w, h))
    o.append('<rect class="shn" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="13" fill="url(#shn%s)"/>'
             % (x, y, w, h, "ABC"[int(shine) % 3]))
    o.append(avatar(x + 34, y + 34, 21, ini, photo, uid))
    tx = x + 66
    if len(lines) == 1:
        ys, meta_y = [y + 30], y + 49
    else:
        ys = [y + 23 + k * size * 1.2 for k in range(len(lines))]
        meta_y = ys[-1] + 17
    for ln, ly in zip(lines, ys):
        o.append('<text class="nm" x="%.1f" y="%.1f" font-size="%s">%s</text>' % (tx, ly, size, _x(ln)))
    o.append('<text class="mta" x="%.1f" y="%.1f">%s</text>' % (tx, meta_y, _x(meta)))
    right = x + w
    if focus:
        o.append('<circle class="sd" cx="%.1f" cy="%.1f" r="4"/>' % (right - 18, y + 14))
    if adopt:
        ax = right - (41 if focus else 23)
        o.append('<g class="am"><path d="M%.1f %.1fl8 0 0 8"/>'
                 '<path class="st" d="M%.1f %.1fl1.5 3.5 3.5 1.5 -3.5 1.5 -1.5 3.5 -1.5 -3.5 -3.5 -1.5 3.5 -1.5z"/></g>'
                 % (ax, y + 9, ax + 4, y + 20.5))
    if victim_text:
        cy = y + 70 + 22 * 0
        o.append('<g class="v"><rect class="vt" x="%.1f" y="%.1f" width="%d" height="16" rx="6"/>'
                 '<text class="vtx" x="%.1f" y="%.1f">%s</text></g>'
                 % (tx, cy - 8, victim_w, tx + victim_w / 2, cy + 3.4, _x(victim_text)))
    if kin:
        cy = y + 70 + 22 * kin_row
        o.append('<g class="kn"><text class="kt" x="%.1f" y="%.1f">%s</text></g>' % (tx, cy + 4, _x(kin)))
    # строка «кем приходится» внутри карточки: пустая, заполняет и красит её скрипт страницы
    o.append('<g class="rs"><rect x="%.1f" y="%.1f" width="%.1f" height="18" rx="7"/>'
             '<text x="%.1f" y="%.1f"></text></g>' % (x + 8, y + h - 24, w - 16, x + w / 2, y + h - 11))
    return "".join(o)


def avatar(cx, cy, r, ini, photo="", uid=""):
    """Кружок-аватар. С фото: подложка, обрезанная по кругу картинка и кольцо поверх; инициалы остаются
    в разметке скрытыми (по ним скрипт подписывает досье, если фото не загрузится)."""
    o = ['<circle class="av" cx="%.1f" cy="%.1f" r="%s"/>' % (cx, cy, r)]
    if photo:
        cid = "ac" + re.sub(r"[^0-9A-Za-z_-]", "", str(uid or "%d_%d" % (cx, cy)))
        o.append('<clipPath id="%s"><circle cx="%.1f" cy="%.1f" r="%s"/></clipPath>' % (cid, cx, cy, r))
        o.append('<image class="avi" href="%s" x="%.1f" y="%.1f" width="%d" height="%d" '
                 'preserveAspectRatio="xMidYMid slice" clip-path="url(#%s)"/>'
                 % (_x(photo), cx - r, cy - r, 2 * r, 2 * r, cid))
        o.append('<circle class="avr" cx="%.1f" cy="%.1f" r="%s"/>' % (cx, cy, r))
    o.append('<text class="avt%s" x="%.1f" y="%.1f">%s</text>'
             % (" ph" if photo else "", cx, cy + 5, _x(ini)))
    return "".join(o)


_HEART = "M0 7C-1 6 -13 -1 -13 -8C-13 -13 -9 -15 -6 -15C-3 -15 -1 -13 0 -11C1 -13 3 -15 6 -15C9 -15 13 -13 13 -8C13 -1 1 6 0 7Z"


def marker(cx, cy, kind, inc=False):
    """Знак брака на линии между супругами: светло-розовое сердце.

    У кровосмесительного брака сердце ярко-красное с белым «!», у бывшего — серое и перечёркнутое.
    """
    o = ['<path class="hr" transform="translate(%.1f %.1f)" d="%s"/>' % (cx, cy + 4, _HEART)]
    if inc and kind != "x":
        o.append('<text class="hx" x="%.1f" y="%.1f">!</text>' % (cx, cy + 5.5))
    if kind == "x":
        o.append('<path class="sl" d="M%.1f %.1fL%.1f %.1f"/>' % (cx - 8, cy + 8, cx + 8, cy - 8))
    return "".join(o)


def note(cx, cy, text):
    """Подпись над парой («с 2026», «2024–2025»)."""
    return '<text class="mn" x="%.1f" y="%.1f">%s</text>' % (cx, cy + 4.5, _x(text))


# ───────────────────────── стили схемы (лежат внутри SVG) ─────────────────────────

def _sheen(name, begin, dur, cols):
    """Градиент-блик для «листьев»: узкая светлая полоса пробегает по карточке слева направо и отдыхает,
    а её цвет медленно переливается (золото → голубой → розовый). Один градиент на все карточки с этим
    номером — анимация SMIL, ни JS, ни кадров на каждую карточку. На 0 и в конце полоса вне карточки."""
    return ('<linearGradient id="shn%s" x1="0" y1="0" x2="1" y2="0.4" gradientTransform="translate(-1.3 0)">'
            '<stop offset="0.3" stop-color="%s" stop-opacity="0"/>'
            '<stop offset="0.5" stop-color="%s" stop-opacity="0.2">'
            '<animate attributeName="stop-color" values="%s" dur="%ss" begin="%ss" repeatCount="indefinite"/></stop>'
            '<stop offset="0.7" stop-color="%s" stop-opacity="0"/>'
            '<animateTransform attributeName="gradientTransform" type="translate" '
            'values="-1.3 0;1.3 0;1.3 0" keyTimes="0;0.45;1" dur="%ss" begin="%ss" repeatCount="indefinite"/>'
            '</linearGradient>' % (name, cols[0], cols[0], ";".join(cols), dur * 2, begin, cols[0], dur, begin))


TREE_DEFS = (
    '<defs>'
    '<linearGradient id="cardFill" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0" stop-color="#303d49"/><stop offset="1" stop-color="#202a34"/></linearGradient>'
    '<radialGradient id="bgGrad" cx="0.5" cy="0" r="1.05">'
    '<stop offset="0" stop-color="#283443"/><stop offset="0.42" stop-color="#171e27"/>'
    '<stop offset="1" stop-color="#10141a"/></radialGradient>'
    + "".join(_sheen(name, begin, dur, cols) for name, begin, dur, cols in (
        ("A", 0.0, 7.0, ("#f0d49a", "#8fd0ed", "#eaa9bf", "#f0d49a")),
        ("B", 2.3, 8.5, ("#8fd0ed", "#eaa9bf", "#f0d49a", "#8fd0ed")),
        ("C", 4.7, 10.0, ("#eaa9bf", "#f0d49a", "#8fd0ed", "#eaa9bf"))))
    + '</defs>')

TREE_CSS = r"""
svg{touch-action:none;user-select:none;-webkit-user-select:none;-webkit-tap-highlight-color:transparent}
.panel{fill:#ffffff05;stroke:#ffffff12;stroke-width:1.5}
.gen{fill:#ffffff05;stroke:#ffffff0d;stroke-width:1.5}
.gt{fill:#93a1af;font-size:12px;letter-spacing:2px;font-weight:700}
.gln{fill:none;stroke:#ffffff12;stroke-width:1;stroke-dasharray:3 9}
.p,.e,.m,.pp{transition:opacity .2s}
.p{cursor:pointer}
.e{opacity:.72}.e.long{opacity:.5}
.e polyline{fill:none;stroke:#83909d;stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:none}
.e.ad polyline{stroke:#79b9d7;stroke-dasharray:7 8}
.e.hl{opacity:1}.e.hl polyline{stroke:#e4c27e}.e.ad.hl polyline{stroke:#8fd0ed}
.m polyline{fill:none;stroke:#eaa9bf;stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:none}
.m.far polyline{stroke-dasharray:7 7;opacity:.8}
.m[data-i="1"] polyline{stroke:#ff3b4f}
.m[data-k="x"] polyline{stroke:#82909b;stroke-dasharray:3 7;opacity:.5}
.hr{fill:#f6bdd0;stroke:#fff1f5;stroke-width:1.2;stroke-linejoin:round}
.hx{fill:#fff;font-size:14px;font-weight:800;text-anchor:middle}
.sl{fill:none;stroke:#c3ccd5;stroke-width:2;stroke-linecap:round}
.m[data-i="1"] .hr{fill:#ff1f3a;stroke:#ffd3d9}
.m[data-k="x"] .hr{fill:#3b4553;stroke:#8190a0;stroke-width:1.4}
.m.hl .hr{stroke:#fff}
.mn{fill:#9ba9b8;font-size:13px;text-anchor:middle}
.wn path{fill:#ff7a85}.wn text{fill:#fff;font-size:15px;font-weight:700;text-anchor:middle}
.sh1{fill:#000;opacity:.2}.sh2{fill:#000;opacity:.1}
.gl{fill:none;stroke:#e4c27e;stroke-width:5;opacity:0;transition:opacity .2s}
.card{fill:url(#cardFill);stroke:#677482;stroke-width:1.4}
.p[data-f="1"]>.card{stroke:#b89a5a;stroke-width:1.8}
.p[data-v="1"]>.card{stroke:#b9525e}
.p.hl>.card{stroke:#8dc6df;stroke-width:2}
.p.sel>.card{stroke:#f0d49a;stroke-width:2.8}
.p.sel>.gl{opacity:.3}
.p.rb>.card{stroke:#d9b36c;stroke-width:2.4;stroke-dasharray:9 5}
.p.rm>.card{stroke:#79b9d7;stroke-width:2.4;stroke-dasharray:3 4}
.av{fill:#354452;stroke:#91a1af;stroke-width:1}
.avr{fill:none;stroke:#91a1af;stroke-width:1.6;pointer-events:none}
.p[data-g="m"] .av,.p[data-g="m"] .avr{stroke:#79b9d7}.p[data-g="f"] .av,.p[data-g="f"] .avr{stroke:#d99aa7}
.avt{fill:#eaf0f5;font-weight:700;font-size:14px;text-anchor:middle}
.avt.ph{display:none}
.avi{pointer-events:none}
.shn{pointer-events:none}
.nm{fill:#f1f3f5;font-weight:700}
.p[data-v="1"] .nm{fill:#ff9aa3}
.mta{fill:#aeb9c4;font-size:11px}
.sd{fill:#8bc5a0}
.am path{fill:none;stroke:#8fd0ed;stroke-width:2}.am .st{fill:#8fd0ed;stroke:none}
.vt{fill:#4a1d27;stroke:#b9525e;stroke-width:.8}
.vtx{fill:#ffb3ba;font-size:9px;font-weight:700;letter-spacing:.6px;text-anchor:middle}
.kt{fill:#c4d0d9;font-size:11px}
.gone{display:none}
.rs{display:none;pointer-events:none}.rs.on{display:inline}
.rs text{font-size:11px;font-weight:700;text-anchor:middle}
.rs.b rect{fill:#4a3b1c;stroke:#d9b36c;stroke-width:1}.rs.b text{fill:#ffe3a6}
.rs.n rect{fill:#173a4b;stroke:#79b9d7;stroke-width:1}.rs.n text{fill:#bfe8fb}
/* жертва инцеста: красные свечение и рамка при любом выделении */
.p[data-v="1"]>.gl{stroke:#ff1f3a;stroke-width:7;opacity:.55}
.p.p[data-v="1"]>.card{stroke:#ff3b4f;stroke-width:2.4}
/* живые эффекты: «сок» по ветвям, рост линий, листья распускаются, блик на карточках */
.fl{fill:none;stroke:#f0d49a;stroke-width:2.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none;opacity:.9;animation:sap 6s linear infinite;animation-fill-mode:backwards}
.m .fl{stroke:#ffd9e5}
.m[data-i="1"] .fl{stroke:#ff9aa3;stroke-width:3.2}
.e.ad .fl{stroke:#c4eafa}
@keyframes sap{0%{stroke-dashoffset:var(--a)}60%{stroke-dashoffset:var(--b)}100%{stroke-dashoffset:var(--b)}}
.gr{animation:grow .9s ease-out both}
@keyframes grow{to{stroke-dashoffset:0}}
.live .p{animation:leaf .6s ease-out backwards}
@keyframes leaf{from{opacity:0;transform:translateY(8px) scale(.96)}to{opacity:1;transform:none}}
.live .p{transform-box:fill-box;transform-origin:center}
/* вне экрана «сок» стоит на паузе */
.fl.xoff{animation-play-state:paused}
body.still .fl,body.still .shn{display:none}
body.still .live .p,body.still .gr{animation:none}
@media (prefers-reduced-motion:reduce){.fl,.shn{display:none}.live .p,.gr{animation:none}}
@media (hover:hover){.p:hover>.card{stroke:#c8b17e;stroke-width:2}.p.sel:hover>.card{stroke:#f0d49a}}
"""

TREE_CSS = compat_colors(TREE_CSS)
