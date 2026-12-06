# -*- coding: utf-8 -*-
"""HTML-страница семейного древа: оформление «Хроники рода», интерфейс и скрипты.

Страница одна, без внешних файлов и сети. Внутри: верхняя панель (название, поиск, режимы, картинка,
помощь), схема с полосами поколений, карточки с аватарами и знаками брака, досье человека
(родня, статистика, поиск связи между людьми), легенда и кнопки масштаба.

Данные не меняются: раскладку и группы <g class="p|e|m"> с data-атрибутами по-прежнему даёт
fun_commands/family_image.py. Этот модуль отвечает только за внешний вид: разметка карточек и знаков
(card, marker, band…), CSS схемы (TREE_CSS живёт внутри самого SVG, поэтому попадает и в PNG),
CSS и разметка страницы, скрипт досье.

Страница лёгкая для телефона: без фильтров SVG, размытия фона, canvas и requestAnimationFrame — тень карточки
рисуется двумя полупрозрачными прямоугольниками, свечение выбранной — обводкой.

Живые эффекты (все дешёвые и отключаемые кнопкой «✦», сами выключаются при prefers-reduced-motion):
  • ветви: при входе линии «вырастают», по ним бежит светлый импульс («сок»);
  • листья: по карточкам скользит переливающийся блик (общие градиенты с SMIL-анимацией);
  • аватарки: фото профиля в кружке (если оно есть в кэше fun_commands/avatars.py), иначе инициалы.
На время перетаскивания и масштабирования анимации ставятся на паузу.
"""

import base64
import functools
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape as _esc

NOTE_SIZE = 13        # кегль подписи брака («с 2026»); по нему же family_image меряет ширину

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


def warn_icon(cx, cy):
    """Красный треугольник с «!» рядом с подписью кровосмесительного брака."""
    return ('<g class="wn"><path d="M%.1f %.1fL%.1f %.1fH%.1fZ"/><text x="%.1f" y="%.1f">!</text></g>'
            % (cx, cy - 14, cx + 14, cy + 10.5, cx - 14, cx, cy + 8))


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
/* живые эффекты: «сок» по ветвям, рост линий, листья распускаются, блик на карточках */
.fl{fill:none;stroke:#f0d49a;stroke-width:2.8;stroke-linecap:round;stroke-linejoin:round;pointer-events:none;opacity:.9;animation:sap 6s linear infinite}
.m .fl{stroke:#ffd9e5}
.m[data-i="1"] .fl{stroke:#ff9aa3;stroke-width:3.2}
.e.ad .fl{stroke:#c4eafa}
@keyframes sap{0%{stroke-dashoffset:var(--a)}60%{stroke-dashoffset:var(--b)}100%{stroke-dashoffset:var(--b)}}
.gr{animation:grow .9s ease-out both}
@keyframes grow{to{stroke-dashoffset:0}}
.live .p{animation:leaf .6s ease-out backwards}
@keyframes leaf{from{opacity:0;transform:translateY(8px) scale(.96)}to{opacity:1;transform:none}}
.live .p{transform-box:fill-box;transform-origin:center}
svg.busy .fl{animation-play-state:paused}
body.still .fl,body.still .shn{display:none}
body.still .live .p,body.still .gr{animation:none}
@media (prefers-reduced-motion:reduce){.fl,.shn{display:none}.live .p,.gr{animation:none}}
@media (hover:hover){.p:hover>.card{stroke:#c8b17e;stroke-width:2}.p.sel:hover>.card{stroke:#f0d49a}}
"""

# ───────────────────────── стили страницы ─────────────────────────

PAGE_CSS = r"""
:root{color-scheme:dark;--bg:#11151b;--panel:#1b222c;--panel2:#202a35;--line:#46515f;--text:#edf1f5;--muted:#9ba9b8;--gold:#d9b36c;--gold2:#f0d49a;--blue:#79b9d7;--green:#8bc5a0;--rose:#d99aa7;--red:#ff8d97;--shadow:0 12px 30px #0007;--ph:0px}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--text);font:14px/1.4 Inter,system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
body{background:radial-gradient(ellipse at 50% 0%,#283443 0,#171e27 42%,#10141a 100%)}
button{font:inherit;color:inherit;cursor:pointer}
#wrap{position:fixed;top:0;left:0;right:0;bottom:0}
#wrap svg{display:block;width:100%;height:100%}
#wrap #tree>.bgr{display:none}
svg.dim .hl{opacity:1!important}
body.focus svg.dim .p{opacity:.17}
body.focus svg.dim .e,body.focus svg.dim .m,body.focus svg.dim .pp{opacity:.1}
body.focus svg.dim .hl{opacity:1!important}

/* верхняя панель */
.topbar{position:fixed;z-index:6;left:16px;right:16px;top:calc(14px + env(safe-area-inset-top,0px));display:flex;align-items:center;gap:12px;pointer-events:none}
.brand,.tools,.search{pointer-events:auto;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow)}
.brand{padding:10px 14px;border-radius:14px;display:flex;align-items:center;gap:10px;min-width:0}
.sigil{flex:none;width:30px;height:30px;border-radius:9px;display:grid;place-items:center;background:linear-gradient(145deg,#5b4b32,#292e36);color:var(--gold2);font-size:17px;border:1px solid #c9a96b66}
.brand b{font-size:13px;letter-spacing:.11em;text-transform:uppercase;white-space:nowrap}
.brand small{display:block;color:var(--muted);font-size:11px;letter-spacing:.03em;max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.search{position:relative;margin-left:auto;display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:13px;width:min(290px,38vw)}
.search>span{color:var(--muted)}
.search input{width:100%;min-width:0;background:transparent;border:0;outline:0;color:var(--text);font:inherit;font-size:14px}
.search input::placeholder{color:#7f8c99}
#res{position:absolute;left:0;right:0;top:calc(100% + 6px);border-radius:13px;overflow:hidden;background:#18212bf7;border:1px solid #5361717a;box-shadow:var(--shadow)}
#res:empty{display:none}
#res .it{padding:10px 14px;border-bottom:1px solid #ffffff0d;cursor:pointer;font-size:14px}
#res .it:last-child{border-bottom:0}
#res .it:hover,#res .it:active{background:#ffffff0d}
#res small,.mu{color:var(--muted)}
.bad{color:var(--red)!important}
.tools{display:flex;padding:5px;border-radius:13px;gap:4px}
.tools button,.zoom button{border:0;background:transparent;color:var(--text);border-radius:9px;padding:8px 10px;min-width:34px;height:34px;line-height:1;display:grid;place-items:center}
.tools button:hover,.zoom button:hover{background:#ffffff12}
.tools button:active,.zoom button:active{background:#ffffff1c}
.tools .active{background:#d9b36c22;color:var(--gold2)}
.tools svg{width:16px;height:16px;display:block;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.footer{position:fixed;left:50%;top:calc(72px + env(safe-area-inset-top,0px));transform:translateX(-50%);z-index:3;color:#718090;font-size:10px;letter-spacing:.13em;text-transform:uppercase;white-space:nowrap;pointer-events:none}

/* легенда, масштаб, подсказка */
.legend{position:fixed;left:16px;bottom:16px;z-index:5;display:flex;gap:13px;flex-wrap:wrap;padding:11px 14px;border-radius:13px;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow);color:var(--muted);font-size:11px}
.legend:empty{display:none}
.key{display:flex;align-items:center;gap:6px}
.sample{width:22px;height:0;border-top:2px solid #9aa8b5}
.sample.pink{border-color:#eaa9bf}
.sample.dashed{border-top-style:dashed;border-color:var(--blue)}
.sample.dot{border-top-style:dotted;border-color:#82909b}
.sample.red{border-color:#ff3b4f}
.zoom{position:fixed;right:16px;bottom:18px;z-index:5;display:flex;flex-direction:column;gap:5px;padding:5px;border-radius:13px;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow)}
.zoom button{font-size:18px;width:34px;padding:0}
.zoom .sm{font-size:12px}
.hint{position:fixed;right:68px;bottom:25px;z-index:4;color:#8f9ba8;font-size:11px;pointer-events:none}
#bn{display:none;position:fixed;left:50%;top:calc(110px + env(safe-area-inset-top,0px));transform:translateX(-50%);width:min(560px,calc(100% - 16px));z-index:7;background:var(--gold);color:#1d1608;font-weight:600;font-size:13px;border-radius:12px;padding:10px 12px;box-shadow:var(--shadow);cursor:pointer;text-align:center}

/* досье человека */
.info{position:fixed;right:16px;top:calc(78px + env(safe-area-inset-top,0px));z-index:5;width:300px;max-height:calc(100% - 170px);overflow:auto;padding:16px;border-radius:16px;background:linear-gradient(145deg,#202a35f7,#151c25f7);border:1px solid #63708088;box-shadow:var(--shadow);transform:translateX(calc(100% + 24px));visibility:hidden;transition:transform .25s,visibility 0s .25s;overscroll-behavior:contain}
.info.open{transform:translateX(0);visibility:visible;transition:transform .25s}
.infoHead{display:flex;gap:11px;align-items:center;margin-bottom:12px;padding-right:30px;cursor:pointer}
.bigAvatar{flex:none;width:46px;height:46px;border-radius:14px;display:grid;place-items:center;background:linear-gradient(145deg,#465b6b,#263542);border:1px solid #8da1b3;color:#f1f5f8;font-size:18px;font-weight:800}
.bigAvatar.bad{border-color:#b9525e;background:linear-gradient(145deg,#5a2a33,#2c1a20)}
.bigAvatar.photo{border-radius:50%;background-size:cover;background-position:center;background-repeat:no-repeat;font-size:0}
.info h2{font-size:16px;margin:0 0 2px;line-height:1.25;word-break:break-word}
.info .sub{font-size:11px;color:var(--muted)}
.badges{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:12px}
.badge{display:inline-block;padding:4px 8px;border-radius:7px;background:#d9b36c20;border:1px solid #d9b36c55;color:var(--gold2);font-size:10px;font-weight:700;letter-spacing:.04em}
.badge.bad{background:#b9525e30;border-color:#b9525e;color:#ffb3ba}
.badge.blue{background:#79b9d720;border-color:#79b9d766;color:#a8d8ec}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-bottom:12px}
.stat{padding:9px;border-radius:9px;background:#ffffff08;border:1px solid #ffffff0d}
.stat b{display:block;font-size:16px;color:var(--gold2)}
.stat small{color:var(--muted);font-size:10px}
.close{position:absolute;right:10px;top:10px;width:30px;height:30px;border:0;border-radius:9px;background:transparent;color:#aab5bf;font-size:20px;line-height:1;padding:0}
.close:hover{background:#ffffff12}
.row{margin:10px 0;line-height:1.7}
.row>b{display:block;margin-bottom:3px;color:var(--muted);font-size:10px;letter-spacing:.07em;text-transform:uppercase}
.chip{display:inline-block;padding:3px 11px;margin:0 5px 5px 0;border-radius:999px;background:#ffffff0a;border:1px solid #ffffff14;font-size:12px;cursor:pointer}
.chip:hover{background:#ffffff14}
.chip.on{background:#d9b36c22;border-color:#d9b36c77;color:var(--gold2);font-weight:700}
.info .k1,.info .k2{display:inline-block;padding:0 8px;margin:0 4px 4px 0;border-radius:6px;font-size:11px;background:#ffffff08}
.info .k1{border:2px dashed var(--gold)}.info .k2{border:2px dotted var(--blue)}
.kin{margin:10px 0;padding:9px 11px;border:1px solid #b9525e;border-radius:11px;background:#b9525e1a;font-size:12px;line-height:1.5}
.sum{margin:8px 0;font-weight:700;line-height:1.45;font-size:13px}
.pr{color:var(--muted);margin:4px 0;font-size:12px}
.chain{margin:6px 0 10px;padding:8px 10px;border-radius:10px;background:#ffffff08;border:1px solid #ffffff0d;line-height:1.5;font-size:12px}
.row.step{border-left:2px solid var(--gold);padding-left:10px;font-size:13px}
.go{display:block;width:100%;margin-top:6px;padding:10px 14px;border-radius:11px;border:1px solid #d9b36c55;background:#d9b36c18;color:var(--gold2);font-weight:600;font-size:13px}
.go:active{transform:scale(.98)}
.info.mini .badges,.info.mini .stats,.info.mini .row,.info.mini .go,.info.mini .kin,.info.mini .sum,.info.mini .chain,.info.mini .pr{display:none}
.info.mini .infoHead{margin-bottom:0}

/* справка и картинка */
.sheet{display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:#05080cc8;z-index:30;align-items:flex-end;justify-content:center}
.sheet.open{display:flex}
.sheet .box{background:linear-gradient(160deg,#212b37,#151c25);color:var(--text);border:1px solid #63708088;width:100%;max-width:560px;max-height:86%;overflow:auto;border-radius:20px 20px 0 0;padding:18px 18px 24px}
.sheet h2{margin:0 0 10px;font-size:18px}
.sheet .box p,.sheet .box li{line-height:1.55;font-size:14px;color:#cdd6de}
.sheet ol{padding-left:22px;margin:6px 0}
.sheet b{color:var(--text)}
.sheet .cl{display:block;width:100%;margin-top:14px;padding:12px;border-radius:12px;border:1px solid #d9b36c55;background:#d9b36c22;color:var(--gold2);font-size:15px;font-weight:600}
.ov{position:fixed;top:0;left:0;right:0;bottom:0;background:#070a0ef5;z-index:40;overflow:auto;text-align:center}
.ov img{max-width:96%;margin:64px auto 20px;background:#10141a}
.ovb{position:fixed;top:0;left:0;right:0;background:#1b222c;color:#fff;padding:12px;font-size:14px;z-index:41}
.ovb a,.ovb span{margin:0 10px;color:#fff}.ovb a{text-decoration:underline}

@media(max-width:700px){
.topbar{left:8px;right:8px;top:calc(8px + env(safe-area-inset-top,0px));gap:6px;flex-wrap:wrap}
.brand{padding:7px 9px;min-width:0;flex:1 1 0}
.brand b{font-size:10px}
.brand small{font-size:9px;max-width:34vw}
.sigil{width:26px;height:26px}
.search{order:3;width:100%;margin-left:0;padding:7px 10px}
.search input{font-size:16px}
.tools{margin-left:auto}
.tools button{padding:7px;min-width:32px;height:32px}
.info{top:auto;left:8px;right:8px;bottom:8px;width:auto;max-height:46%;transform:translateY(calc(100% + 24px))}
.info.open{transform:translateY(0)}
.legend{left:8px;bottom:8px;max-width:calc(100% - 65px);gap:8px;padding:8px;font-size:9px}
body.sel .legend{display:none}
.zoom{right:8px;bottom:calc(8px + var(--ph))}
.hint{display:none}
.footer{top:calc(116px + env(safe-area-inset-top,0px));font-size:8px}
#bn{top:calc(120px + env(safe-area-inset-top,0px))}
}
#intro{position:fixed;top:0;left:0;right:0;bottom:0;z-index:60;display:flex;align-items:center;justify-content:center;box-sizing:border-box;padding:calc(24px + env(safe-area-inset-top,0px)) 24px calc(24px + env(safe-area-inset-bottom,0px));text-align:center;background:radial-gradient(ellipse at 50% 0%,#283443 0,#171e27 46%,#10141a 100%);transition:opacity .45s,visibility 0s .45s}
#intro.gone{opacity:0;visibility:hidden;pointer-events:none}
.introBox{width:100%;max-width:420px}
.introSigil{width:76px;height:76px;margin:0 auto 22px;border-radius:22px;display:grid;place-items:center;background:linear-gradient(145deg,#5b4b32,#292e36);color:var(--gold2);font-size:40px;border:1px solid #c9a96b88;box-shadow:var(--shadow)}
.introBox h1{margin:0 0 8px;font-size:26px;letter-spacing:.14em;text-transform:uppercase}
.introBox p{margin:0 0 30px;color:var(--muted);font-size:14px;letter-spacing:.04em;overflow-wrap:anywhere}
#enter{min-width:210px;padding:14px 34px;border-radius:14px;border:1px solid #d9b36c88;background:#d9b36c24;color:var(--gold2);font-size:17px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;box-shadow:var(--shadow)}
#enter{outline:0}
#enter:focus-visible{box-shadow:0 0 0 3px #d9b36c66,var(--shadow)}
#enter:active{background:#d9b36c44}
.introNote{margin-top:16px;color:#718090;font-size:11px}
.tools button.off{opacity:.45}
#fx{font-size:15px}
@media(prefers-reduced-motion:reduce){#intro{transition:none}}
@media(max-height:560px){.zoom .sm{display:none}}
@media(prefers-reduced-motion:reduce){.info,.info.open{transition:none}}
"""

PAGE_CSS = compat_colors(PAGE_CSS) + "\nhtml:not(.js) #intro{display:none}\n"
TREE_CSS = compat_colors(TREE_CSS)

PAGE_UI = r"""<div class="topbar" id="top">
<div class="brand"><div class="sigil">✥</div><div><b>Хроники рода</b><small id="brandSub">Семейное древо</small></div></div>
<div class="search" id="sb"><span>⌕</span><input id="q" placeholder="Найти участника…" autocomplete="off"><div id="res"></div></div>
<div class="tools"><button id="mAll" class="active" title="Показать всё" aria-label="Показать всё">◈</button><button id="mFocus" title="Режим связей: остальные тускнеют" aria-label="Режим связей">⌖</button><button id="reset" title="Сбросить вид" aria-label="Сбросить вид">↺</button><button id="png" title="Сохранить схему картинкой" aria-label="Сохранить картинкой"><svg viewBox="0 0 16 16"><path d="M8 2v8M4.5 7 8 10.5 11.5 7M3 13.5h10"/></svg></button><button id="fx" title="Эффекты: выключить" aria-label="Эффекты">✦</button><button id="snd" title="Звук: выключить" aria-label="Звук">♪</button><button id="bHelp" title="Как пользоваться" aria-label="Как пользоваться"><svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="6"/><path d="M6.2 6.2a1.9 1.9 0 1 1 2.6 1.8c-.5.3-.8.6-.8 1.3M8 11.6v.1"/></svg></button></div>
</div>
<div id="intro"><div class="introBox"><div class="introSigil">✥</div><h1>Хроники рода</h1><p id="introSub">Семейное древо</p><button id="enter" type="button">Войти</button><div class="introNote">Со звуком · выключить можно кнопкой ♪ сверху</div></div></div>
<div class="footer" id="foot"></div>
<div id="bn"></div>
<aside class="info" id="info" aria-live="polite"></aside>
<div class="legend" id="legend"></div>
<div class="hint">Перетаскивайте · колесо мыши — масштаб · нажмите на карточку</div>
<div class="zoom" id="ctl"><button id="zin" title="Приблизить" aria-label="Приблизить">+</button><button id="zout" title="Отдалить" aria-label="Отдалить">&minus;</button><button id="home" title="Показать всё древо" aria-label="Показать всё древо">&#8962;</button><button id="gUp" class="sm" title="Поколение выше" aria-label="Поколение выше">▲</button><button id="gDown" class="sm" title="Поколение ниже" aria-label="Поколение ниже">▼</button></div>
<div class="sheet" id="help"><div class="box"><h2>Как пользоваться</h2>
<ol><li><b>Нажмите на карточку</b> — справа (на телефоне снизу) откроется досье: родители, супруги, дети, братья и сёстры. На схеме подсветится родня, а подписи покажут, кем остальные приходятся выбранному человеку.</li>
<li><b>Поиск</b> сверху: начните вводить имя и выберите человека из списка.</li>
<li><b>Связь между людьми:</b> в досье нажмите «Показать связь…», затем на втором человеке.</li>
<li><b>Масштаб и сдвиг:</b> кнопки «+» и «−», щипок двумя пальцами или колёсико мыши; схему можно тянуть пальцем. «⌂» — показать всё древо, «▲» и «▼» — перейти к соседнему поколению.</li>
<li><b>Звук:</b> фоновая музыка и щелчки включаются при входе; кнопка «♪» сверху выключает и включает звук.</li>
<li><b>Режимы:</b> «◈» — все карточки видны всегда, «⌖» — при выборе остальные тускнеют. «↺» сбрасывает вид.</li>
<li><b>Пол:</b> по умолчанию ни у кого не задан, подписи нейтральные. В досье выберите «мужской», «женский» или «нейтральный»: подписи поменяются сразу. Пол запоминается для каждого человека отдельно, пока открыта страница, и нигде не записывается; «сбросить всё» возвращает нейтральные подписи.</li>
<li><b>Картинка:</b> кнопка со стрелкой вниз собирает схему в PNG.</li></ol>
<p><b>Обозначения.</b> Светло-розовое сердце — брак, серое перечёркнутое — прежний брак, ярко-красное с белым «!» — кровосмесительный брак (участники такого брака отмечены красной меткой «ЖЕРТВА ИНЦЕСТА»). Рядом с сердцем — полная дата брака. Поколения считаются внутри каждой семьи сверху вниз: I — верхний ряд, где самые ранние браки. Голубой пунктир — приёмный родитель, значок ✧ на карточке — усыновлённый. Золотая обводка — выбранный человек, голубая — его ближайшая родня, золотой пунктир — кровные родственники, голубой точечный — родня по браку. Зелёная точка — человек, от которого строится древо.</p>
<button class="cl">Понятно</button></div></div>
"""

PAGE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="theme-color" content="#11151b">
<link rel="icon" href="data:,">
<title>__TITLE__</title>
<script>document.documentElement.className+=' js';setTimeout(function(){if(window.__ftReady)return;var i=document.getElementById('intro');if(i)i.style.display='none';},4000);</script>
<style>__CSS__</style></head><body>
<div id="wrap">__SVG__</div>
__UI__
<script>__SVGJS__</script>
<script>__JS__</script>
</body></html>
"""

PAGE_JS = r"""(function(){
var svg=document.getElementById('tree'),api=window.treeApi,NS='http://www.w3.org/2000/svg',HV=svg.getAttribute('viewBox');
var META=__META__;
var P={},NM={},RL={},GI={},INI={},PH={},VIC={},ADO={},par={},kid={},step={},sp={},ex={},inc={},KIN={},E=[],M=[],hasFocus=false,FOC='',GO={};
function ls(k,v){try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v);}catch(e){}return null;}
try{localStorage.removeItem('ftg');}catch(e){}
function W(v){return(v||'').split(' ').filter(Boolean);}
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
function add(o,k,v){(o[k]=o[k]||{})[v]=1;}
function K(o,x){return Object.keys(o[x]||{});}
function G(g,m,f,n){return g==='m'?m:g==='f'?f:n;}
var IGN=false;
/* пол нигде не определяется сам: только то, что выбрали вручную в досье (по человеку) */
function gen(id){return(IGN?'':GO[id])||'';}
function isStep(c,p){return !!(step[c]&&step[c][p]);}
svg.querySelectorAll('.p').forEach(function(g){
  var id=g.getAttribute('data-id'),av=g.querySelector('.avt');
  P[id]='';NM[id]=g.getAttribute('data-n')||'';RL[id]=g.getAttribute('data-r')||'';
  GI[id]=g.getAttribute('data-gi')||'';INI[id]=av?av.textContent:'?';var im=g.querySelector('.avi');PH[id]=im?(im.getAttribute('href')||''):'';VIC[id]=g.getAttribute('data-v')==='1';ADO[id]=g.getAttribute('data-a')==='1';
  if(g.getAttribute('data-f')==='1'){hasFocus=true;FOC=id;}});
svg.querySelectorAll('.e').forEach(function(e){var c=e.getAttribute('data-c');E.push({el:e,c:c,ps:W(e.getAttribute('data-p'))});
  W(e.getAttribute('data-p')).forEach(function(p){if(c in P&&p in P){add(par,c,p);add(kid,p,c);}});
  W(e.getAttribute('data-s')).forEach(function(p){add(step,c,p);});});
svg.querySelectorAll('.m').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');
  if(!(a in P&&b in P))return;var x=m.getAttribute('data-k')==='x';M.push({el:m,a:a,b:b});
  if(m.getAttribute('data-i')==='1'){add(inc,a,b);add(inc,b,a);
    if(m.getAttribute('data-ra')){KIN[a+'|'+b]=m.getAttribute('data-ra');KIN[b+'|'+a]=m.getAttribute('data-rb');}}
  if(x){add(ex,a,b);add(ex,b,a);}else{add(sp,a,b);add(sp,b,a);}});
svg.querySelectorAll('.pp').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');if(a in P&&b in P)M.push({el:m,a:a,b:b});});
function walk(F,rel){var out={},seen={},fr=[F],d=0;seen[F]=1;
  while(fr.length&&d<8){d++;var nx=[];fr.forEach(function(u){K(rel,u).forEach(function(v){if(!seen[v]){seen[v]=1;out[v]=d;nx.push(v);}});});fr=nx;}
  return out;}
var GEN={};
function roles(F){
  var L={},C={};
  function put(id,t,c){if(id!==F&&id in P&&!(id in L)){L[id]=t;C[id]=c||'b';}}
  function pw(x){return G(gen(x),'муж','жена','супруг(а)');}
  var ss=K(sp,F),fg=gen(F);
  ss.forEach(function(s){put(s,G(gen(s),'муж','жена','супруг(а)'),'m');});
  K(ex,F).forEach(function(x){put(x,G(gen(x),'бывший муж','бывшая жена','бывший(ая) супруг(а)'),'m');});
  var anc=walk(F,par),desc=walk(F,kid);
  Object.keys(anc).sort(function(a,b){return anc[a]-anc[b];}).forEach(function(a){
    var d=anc[a],g=gen(a),t;
    if(d===1)t=isStep(F,a)?G(g,'отчим','мачеха','приёмный родитель'):G(g,'отец','мать','родитель');
    else if(d===2)t=G(g,'дедушка','бабушка','дедушка/бабушка');
    else if(d===3)t=G(g,'прадедушка','прабабушка','прадед/прабабушка');
    else t='предок ('+d+'-е колено)';
    put(a,t);});
  Object.keys(desc).sort(function(a,b){return desc[a]-desc[b];}).forEach(function(k){
    var d=desc[k],g=gen(k),t;
    if(d===1)t=isStep(k,F)?G(g,'пасынок','падчерица','приёмный ребёнок'):G(g,'сын','дочь','ребёнок');
    else if(d===2)t=G(g,'внук','внучка','внук/внучка');
    else if(d===3)t=G(g,'правнук','правнучка','правнук/правнучка');
    else t='потомок ('+d+'-е колено)';
    put(k,t);});
  var mine=K(par,F),mm=mine.filter(function(x){return !isStep(F,x);}),sibs=[];
  Object.keys(P).forEach(function(o){
    if(o===F)return;var th=K(par,o);
    if(!th.some(function(x){return mine.indexOf(x)>=0;}))return;
    sibs.push(o);
    var mt=th.filter(function(x){return !isStep(o,x);});
    var full=mm.length>0&&mt.length===mm.length&&mm.every(function(x){return mt.indexOf(x)>=0;});
    put(o,full?G(gen(o),'брат','сестра','брат/сестра'):G(gen(o),'сводный брат','сводная сестра','сводный брат/сестра'));});
  K(kid,F).forEach(function(k){K(par,k).forEach(function(co){if(co!==F)put(co,G(gen(co),'отец ребёнка','мать ребёнка','второй родитель'),'m');});});
  Object.keys(desc).forEach(function(k){var p=K(sp,k)[0];if(p&&desc[k]===1)put(p,G(gen(p),'муж ребёнка','жена ребёнка','супруг(а) ребёнка'),'m');});
  ss.forEach(function(s){
    var spp=K(par,s);
    spp.forEach(function(p){put(p,fg==='m'?G(gen(p),'отец жены','мать жены','родитель жены'):fg==='f'?G(gen(p),'отец мужа','мать мужа','родитель мужа'):G(gen(p),'родитель супруга','родитель супруги','родитель супруга(и)'),'m');});
    Object.keys(P).forEach(function(o){
      if(o===F||ss.indexOf(o)>=0)return;
      if(!K(par,o).some(function(x){return spp.indexOf(x)>=0;}))return;
      var t=fg==='m'?G(gen(o),'брат жены','сестра жены','брат/сестра жены'):fg==='f'?G(gen(o),'брат мужа','сестра мужа','брат/сестра мужа'):G(gen(o),'брат супруга(и)','сестра супруга(и)','брат/сестра супруга(и)');
      put(o,t,'m');
      K(kid,o).forEach(function(n){put(n,G(gen(n),'племянник','племянница','племянник/племянница')+' '+(fg==='m'?'жены':fg==='f'?'мужа':'супруга(и)'),'m');});
      var q=K(sp,o)[0];
      if(q)put(q,(fg==='m'&&gen(o)==='f'&&gen(q)==='m')?'муж сестры жены':pw(q)+' '+(GEN[t]||t),'m');});});
  sibs.forEach(function(s){var p=K(sp,s)[0];
    if(p)put(p,G(gen(p),'муж брата/сестры','жена брата/сестры','супруг(а) брата/сестры'),'m');
    K(kid,s).forEach(function(n){put(n,G(gen(n),'племянник','племянница','племянник/племянница'));
      K(kid,n).forEach(function(gn){put(gn,G(gen(gn),'внучатый племянник','внучатая племянница','внучатый племянник/племянница'));});});});
  mm.forEach(function(pr){K(par,pr).forEach(function(gp){
    K(par,gp).forEach(function(gg){K(kid,gg).forEach(function(u){
      if(u!==gp)put(u,G(gen(u),'двоюродный дедушка','двоюродная бабушка','двоюродный дедушка/бабушка'));});});
    K(kid,gp).forEach(function(u){
      if(u===pr||u===F||mine.indexOf(u)>=0)return;
      put(u,G(gen(u),'дядя','тётя','дядя/тётя'));
      var p=K(sp,u)[0];if(p&&mine.indexOf(p)<0)put(p,G(gen(p),'дядя','тётя','дядя/тётя'),'m');
      K(kid,u).forEach(function(c){put(c,G(gen(c),'двоюродный брат','двоюродная сестра','двоюродный брат/сестра'));
        K(kid,c).forEach(function(cc){put(cc,G(gen(cc),'двоюродный племянник','двоюродная племянница','двоюродный племянник/племянница'));});});});});});
  Object.keys(desc).forEach(function(k){var p=K(sp,k)[0];if(!p)return;
    if(desc[k]===1){K(par,p).forEach(function(x){if(x!==F&&ss.indexOf(x)<0)put(x,G(gen(x),'отец супруга ребёнка','мать супруга ребёнка','родитель супруга ребёнка'),'m');});}
    else if(desc[k]===2){var kg=gen(k);put(p,pw(p)+' '+(kg==='m'?'внука':kg==='f'?'внучки':'внука/внучки'),'m');}});
  return {L:L,C:C};
}
/* ── подписи и подсветка дальней родни ── */
var tagFor=null,lastK=0;
function scaleK(){var v=svg.getAttribute('viewBox').split(/[ ,]+/).map(Number),r=svg.getBoundingClientRect();return Math.max(v[2]/r.width,v[3]/r.height)||1;}
function clearTags(){svg.querySelectorAll('.rl').forEach(function(t){t.parentNode.removeChild(t);});
  svg.querySelectorAll('.rx,.rb,.rm').forEach(function(e){e.classList.remove('rx');e.classList.remove('rb');e.classList.remove('rm');});}
function hit(a,b){return a[0]<b[2]&&b[0]<a[2]&&a[1]<b[3]&&b[1]<a[3];}
function draw(F){
  clearTags();tagFor=F;if(!F)return;
  var R=roles(F),L=R.L,C=R.C,bg='#10141a',k=scaleK(),fs=Math.min(30,Math.max(16,14*k));lastK=k;
  var placed=[],items=[];
  svg.querySelectorAll('.p').forEach(function(g){var id=g.getAttribute('data-id');if(id===F||!(id in L))return;
    var r=g.querySelector('.card');items.push({g:g,id:id,x:+r.getAttribute('x'),y:+r.getAttribute('y'),w:+r.getAttribute('width'),h:+r.getAttribute('height')});});
  items.sort(function(a,b){return a.y-b.y||a.x-b.x;});
  items.forEach(function(it){
    var cat=C[it.id],t=L[it.id],w=t.length*fs*0.56+10,h=fs+4,cx=it.x+it.w/2;
    if(!it.g.classList.contains('hl'))it.g.classList.add('rx',cat==='m'?'rm':'rb');
    var ys=[it.y-6,it.y+it.h+h,it.y-6-h,it.y+it.h+2*h,it.y-6-2*h,it.y+it.h+3*h],y=ys[0];
    for(var i=0;i<ys.length;i++){var bb=[cx-w/2,ys[i]-h,cx+w/2,ys[i]];
      if(!placed.some(function(p){return hit(p,bb);})){y=ys[i];break;}}
    placed.push([cx-w/2,y-h,cx+w/2,y]);
    var e=document.createElementNS(NS,'text');
    e.setAttribute('class','rl');e.setAttribute('x',cx);e.setAttribute('y',y);e.setAttribute('text-anchor','middle');
    e.setAttribute('font-size',fs);e.setAttribute('font-weight','700');e.setAttribute('fill',cat==='m'?'#8fd0ed':'#f0d49a');
    e.setAttribute('stroke',bg);e.setAttribute('stroke-width',fs/4);e.setAttribute('paint-order','stroke');
    e.setAttribute('style','pointer-events:none');e.textContent=t;svg.appendChild(e);});
}
/* ── досье человека ── */
var pan=$('info'),bn=$('bn'),linkFrom=null,lastId=null,narrow=window.matchMedia?window.matchMedia('(max-width:700px)'):{matches:false};
function dock(){document.documentElement.style.setProperty('--ph',(pan.classList.contains('open')&&narrow.matches?pan.offsetHeight+16:0)+'px');}
function setOpen(on){pan.classList.toggle('open',on);document.body.classList.toggle('sel',on);dock();}
function applyGender(){svg.querySelectorAll('.p').forEach(function(g){g.setAttribute('data-g',gen(g.getAttribute('data-id')));});}
var META0={},RL0={},ROOM={};
svg.querySelectorAll('.p').forEach(function(g){var id=g.getAttribute('data-id'),t=g.querySelector('.mta'),c=g.querySelector('.card');
  META0[id]=t?t.textContent:'';RL0[id]=RL[id]||'';ROOM[id]=c?(+c.getAttribute('width'))-82:0;});
function cap(s){return s?s.charAt(0).toUpperCase()+s.slice(1):s;}
function metaFor(id,lab,g){var a=[];
  if(id===FOC)a.push('Центр древа');else if(lab)a.push(cap(lab));
  a.push(GI[id]+' поколение');
  if(ADO[id])a.push(g==='m'?'усыновлён':g==='f'?'усыновлена':'приёмный');
  return a.join(' · ');}
function fitMeta(t,s,room){t.textContent=s;t.style.fontSize='';
  if(!room||!t.getComputedTextLength)return;
  var fs=11;while(fs>9&&t.getComputedTextLength()>room){fs-=0.5;t.style.fontSize=fs+'px';}
  var n=s.length;while(n>1&&t.getComputedTextLength()>room){n--;t.textContent=s.slice(0,n).replace(/\s+$/,'')+'…';}}
function refresh(){
  applyGender();
  var R=null,B=null;
  if(hasFocus&&Object.keys(GO).length){R=roles(FOC).L;IGN=true;try{B=roles(FOC).L;}finally{IGN=false;}}
  svg.querySelectorAll('.p').forEach(function(g){var id=g.getAttribute('data-id'),t=g.querySelector('.mta');
    var lab=RL0[id];if(R&&id!==FOC&&(R[id]||'')!==(B[id]||''))lab=R[id]||'';
    if(id!==FOC)RL[id]=lab;
    if(!t)return;
    if(lab===RL0[id]&&gen(id)===P[id]){t.textContent=META0[id];t.style.fontSize='';}else fitMeta(t,metaFor(id,lab,gen(id)),ROOM[id]);});}
function setGender(id,v){
  if(v&&v!=='n')GO[id]=v;else delete GO[id];
  refresh();
  var st=pan.scrollTop;show(id);pan.scrollTop=st;
  if(!hasFocus)draw(id);}
function resetGenders(id){GO={};refresh();var st=pan.scrollTop;show(id);pan.scrollTop=st;if(!hasFocus)draw(id);}
function chips(box,ids){ids.forEach(function(i){var c=el('span','chip'+(VIC[i]?' bad':''),NM[i]);c.onclick=function(){go(i);};box.appendChild(c);});}
function row(t,ids){if(!ids.length)return;var r=el('div','row');r.appendChild(el('b',null,t));chips(r,ids);pan.appendChild(r);}
function go(id){api.pick(id);api.focus(id);}
function sibsOf(id){var r=[];K(par,id).forEach(function(p){r=r.concat(K(kid,p));});return r.filter(function(v,i,a){return a.indexOf(v)===i&&v!==id;});}
function cancelLink(){var was=linkFrom;linkFrom=null;bn.style.display='none';if(was&&lastId===was)show(was);}
function head(title,sub,vic,av,ph){pan.innerHTML='';pan.classList.remove('mini');setOpen(true);
  var x=el('button','close','×');x.title='Закрыть';x.setAttribute('aria-label','Закрыть');x.onclick=function(){cancelLink();api.pick(null);};pan.appendChild(x);
  var h=el('div','infoHead');h.title='Нажмите, чтобы свернуть или развернуть';h.onclick=function(){pan.classList.toggle('mini');dock();};
  var ba=el('div','bigAvatar'+(vic?' bad':'')+(ph?' photo':''),ph?'':(av||'?'));if(ph)ba.style.backgroundImage='url("'+ph+'")';h.appendChild(ba);
  var t=el('div');t.appendChild(el('h2',vic?'bad':null,title));if(sub)t.appendChild(el('div','sub',sub));h.appendChild(t);pan.appendChild(h);}
function show(id){
  if(!id){setOpen(false);return;}
  var lead=id===FOC?'Центр древа':RL[id];
  head(NM[id],(lead?lead+' · ':'')+GI[id]+' поколение',VIC[id],INI[id],PH[id]);
  var bd=el('div','badges');
  if(VIC[id])bd.appendChild(el('span','badge bad','ЖЕРТВА ИНЦЕСТА'));
  bd.appendChild(el('span','badge',(lead||'участник древа').toUpperCase()));
  if(ADO[id])bd.appendChild(el('span','badge blue',G(gen(id),'УСЫНОВЛЁН','УСЫНОВЛЕНА','ПРИЁМНЫЙ')));
  pan.appendChild(bd);
  var rel={};[K(par,id),K(kid,id),K(sp,id),K(ex,id),sibsOf(id)].forEach(function(a){a.forEach(function(x){rel[x]=1;});});
  var st=el('div','stats');
  [[Object.keys(rel).length,'семейные связи'],[GI[id],'поколение'],[Object.keys(walk(id,par)).length,'предков'],[Object.keys(walk(id,kid)).length,'потомков']].forEach(function(s){
    var d=el('div','stat');d.appendChild(el('b',null,String(s[0])));d.appendChild(el('small',null,s[1]));st.appendChild(d);});
  pan.appendChild(st);
  row('Родители',K(par,id));row('Супруг(а)',K(sp,id));row('Бывшие супруги',K(ex,id));row('Дети',K(kid,id));row('Братья и сёстры',sibsOf(id));
  row('Кровосмесительный брак с',K(inc,id));
  K(inc,id).forEach(function(o){if(!KIN[id+'|'+o])return;var bx=el('div','kin');
    bx.appendChild(el('b',null,'Кем супруги приходятся друг другу'));
    bx.appendChild(el('div',null,NM[id]+' — '+KIN[id+'|'+o]+' участника «'+NM[o]+'»'));
    bx.appendChild(el('div',null,NM[o]+' — '+KIN[o+'|'+id]+' участника «'+NM[id]+'»'));pan.appendChild(bx);});
  var gr=el('div','row');gr.appendChild(el('b',null,'Пол для подписей'));
  [['m','мужской'],['f','женский'],['n','нейтральный']].forEach(function(o){
    var c=el('span','chip'+((gen(id)||'n')===o[0]?' on':''),o[1]);
    c.onclick=function(){setGender(id,o[0]);};gr.appendChild(c);});
  if(Object.keys(GO).length){var rs=el('span','chip','сбросить всё');rs.title='Вернуть всем нейтральные подписи';rs.onclick=function(){resetGenders(id);};gr.appendChild(rs);}
  pan.appendChild(gr);
  var lg=el('div','row');lg.appendChild(el('b',null,'Рамки на схеме'));lg.appendChild(el('span','k1','кровные'));lg.appendChild(el('span','k2','по браку'));pan.appendChild(lg);
  var b=el('button','go','Показать связь с другим человеком');
  b.onclick=function(){linkFrom=id;setOpen(false);bn.textContent='Нажмите на второго человека на схеме · отмена: нажать сюда';bn.style.display='block';};
  pan.appendChild(b);dock();
}
function path(a,b,useEx){
  var prev={};prev[a]=null;var q=[a];
  function nbr(u){var r=[];K(par,u).forEach(function(v){r.push([v,'p']);});K(kid,u).forEach(function(v){r.push([v,'c']);});K(sp,u).forEach(function(v){r.push([v,'s']);});
    if(useEx)K(ex,u).forEach(function(v){r.push([v,'x']);});return r;}
  while(q.length){var u=q.shift();if(u===b)break;nbr(u).forEach(function(x){if(!(x[0] in prev)){prev[x[0]]=[u,x[1]];q.push(x[0]);}});}
  if(!(b in prev))return null;var s=[],v=b;while(prev[v]){s.unshift([prev[v][0],v,prev[v][1]]);v=prev[v][0];}return s;
}
/* кем v приходится u на переходе типа t */
function stepRole(u,v,t){var g=gen(v);
  if(t==='p')return isStep(u,v)?G(g,'отчим','мачеха','приёмный родитель'):G(g,'отец','мать','родитель');
  if(t==='c')return isStep(v,u)?G(g,'пасынок','падчерица','приёмный ребёнок'):G(g,'сын','дочь','ребёнок');
  if(t==='s')return G(g,'муж','жена','супруг(а)');
  return G(g,'бывший муж','бывшая жена','бывший(ая) супруг(а)');}
var WAY={p:'▲ на поколение вверх: к родителю',c:'▼ на поколение вниз: к ребёнку',s:'♥ в сторону: через брак',x:'⊘ в сторону: через бывший брак'};
function showPath(a,b){
  var s=path(a,b,false),viaEx=false;if(!s){s=path(a,b,true);viaEx=!!s;}
  head(NM[a]+' → '+NM[b],'Связь между людьми',false,'→');
  if(!s){pan.appendChild(el('div','row','Связи в этом древе нет'));dock();return;}
  var who=KIN[b+'|'+a]?G(gen(b),'муж','жена','супруг(а)')+' и одновременно '+KIN[b+'|'+a]:roles(a).L[b];
  if(who)pan.appendChild(el('div','sum','Итог: '+NM[b]+' — '+who+' участника «'+NM[a]+'»'));
  pan.appendChild(el('div','pr','Всего шагов: '+s.length+(viaEx?' (через бывший брак)':'')+'. Начинаем с «'+NM[a]+'»:'));
  pan.appendChild(el('div','chain',s.map(function(st){return stepRole(st[0],st[1],st[2]);}).join(' → ')));
  svg.querySelectorAll('.hl').forEach(function(e){e.classList.remove('hl');});
  s.forEach(function(st,i){
    var u=st[0],v=st[1],t=st[2];
    svg.querySelector('.p[data-id="'+u+'"]').classList.add('hl');svg.querySelector('.p[data-id="'+v+'"]').classList.add('hl');
    if(t==='s'||t==='x')M.forEach(function(m){if((m.a===u&&m.b===v)||(m.a===v&&m.b===u))m.el.classList.add('hl');});
    else E.forEach(function(e){if((e.c===v&&e.ps.indexOf(u)>=0)||(e.c===u&&e.ps.indexOf(v)>=0))e.el.classList.add('hl');});
    var r=el('div','row step');r.appendChild(el('div','mu','Шаг '+(i+1)+' из '+s.length+' · '+WAY[t]));
    var line=el('div');var c=el('span','chip'+(VIC[v]?' bad':''),NM[v]);c.onclick=function(){api.focus(v);};line.appendChild(c);
    line.appendChild(document.createTextNode(' — '+stepRole(u,v,t)+' участника «'+NM[u]+'»'));r.appendChild(line);
    if(KIN[v+'|'+u])r.appendChild(el('div','bad','Кровосмесительный брак: '+NM[v]+' ещё и '+KIN[v+'|'+u]+' участника «'+NM[u]+'»'));
    pan.appendChild(r);});
  draw(a);dock();
}
function onSel(){
  var s=svg.querySelector('.p.sel'),id=s?s.getAttribute('data-id'):null;
  if(id===lastId)return;lastId=id;
  if(linkFrom&&id&&id!==linkFrom){var a=linkFrom;cancelLink();showPath(a,id);return;}
  click();cancelLink();show(id);if(!hasFocus)draw(id);
}
new MutationObserver(onSel).observe(svg,{attributes:true,attributeFilter:['class'],subtree:true});
bn.onclick=cancelLink;
document.addEventListener('keydown',function(e){if(e.key==='Escape'){cancelLink();}});
var rq=0;
new MutationObserver(function(){if(hasFocus||!tagFor||window.treeFlying)return;clearTimeout(rq);rq=setTimeout(function(){
  var k=scaleK();if(Math.abs(k-lastK)/lastK>0.06)draw(tagFor);},140);}).observe(svg,{attributes:true,attributeFilter:['viewBox']});
if(window.addEventListener)window.addEventListener('resize',dock);
/* ── поиск ── */
var qi=$('q'),res=$('res');
function runSearch(pick){res.innerHTML='';var v=qi.value.trim().toLowerCase();if(!v)return;
  var f=Object.keys(P).filter(function(i){return NM[i].toLowerCase().indexOf(v)>=0;}).slice(0,6);
  if(!f.length){res.appendChild(el('div','it mu','Никого не нашли'));return;}
  if(pick){res.innerHTML='';qi.value='';qi.blur();go(f[0]);return;}
  f.forEach(function(i){var d=el('div','it'+(VIC[i]?' bad':''),NM[i]);if(RL[i]){d.appendChild(el('small',null,' · '+RL[i]));}
    d.onclick=function(){res.innerHTML='';qi.value='';go(i);};res.appendChild(d);});}
qi.oninput=function(){runSearch(false);};
qi.onkeydown=function(e){if(e.key==='Enter')runSearch(true);};
document.addEventListener('click',function(e){if(!e.target.closest('#sb'))res.innerHTML='';});
/* ── шапка, подвал, легенда ── */
function pl(n,f){var a=n%100,b=n%10;return n+' '+(a>10&&a<20?f[2]:b===1?f[0]:b>1&&b<5?f[1]:f[2]);}
$('brandSub').textContent=META.title||'Семейное древо';
$('foot').textContent='родословная · '+pl(META.gens,['поколение','поколения','поколений'])+' · '+pl(META.people,['человек','человека','человек'])+(META.hidden?' · не показано: '+META.hidden:'');
(function(){var lg=$('legend'),L=META.legend||[];
  [['solid','','Родство'],['heart','pink','Брак'],['dashed','dashed','Усыновление'],['broken','dot','Прежняя связь'],['warn','red','Кровосмесительный брак']].forEach(function(o){
    if(L.indexOf(o[0])<0)return;var k=el('span','key');k.appendChild(el('i','sample '+o[1]));k.appendChild(document.createTextNode(o[2]));lg.appendChild(k);});})();
/* ── режимы, масштаб, поколения ── */
var hlp=$('help');
function sheet(s,on){s.classList.toggle('open',on);}
function setMode(f){document.body.classList.toggle('focus',f);$('mAll').classList.toggle('active',!f);$('mFocus').classList.toggle('active',f);ls('ftm',f?'focus':'all');}
$('mAll').onclick=function(){setMode(false);};$('mFocus').onclick=function(){setMode(true);};
$('reset').onclick=function(){cancelLink();api.reset();};
$('zin').onclick=function(){api.zoom(1/1.4);};$('zout').onclick=function(){api.zoom(1.4);};$('home').onclick=function(){api.reset();};
var home=HV.split(' ').map(Number);
function generation(dir){var rows={};svg.querySelectorAll('.p>.card').forEach(function(c){var y=Math.round(+c.getAttribute('y'));(rows[y]=rows[y]||[]).push(+c.getAttribute('x')+c.getAttribute('width')/2);});
  var v=api.box(),mid=v[1]+v[3]/2,mx=v[0]+v[2]/2,ys=Object.keys(rows).map(Number).sort(function(a,b){return a-b;});
  if(v[2]>home[2]*.55){mid=dir>0?-1e9:1e9;}
  var next=(dir>0?ys.filter(function(y){return y+40>mid+25;}):ys.filter(function(y){return y+40<mid-25;}).reverse())[0];
  if(next===undefined)return;
  api.go(rows[next].sort(function(a,b){return Math.abs(a-mx)-Math.abs(b-mx);})[0],next+40);}
$('gUp').onclick=function(){generation(-1);};$('gDown').onclick=function(){generation(1);};
$('bHelp').onclick=function(){sheet(hlp,true);};
document.querySelectorAll('.sheet').forEach(function(s){s.onclick=function(e){if(e.target===s||e.target.classList.contains('cl'))sheet(s,false);};});
/* ── PNG: картинка поверх страницы, её можно сохранить долгим нажатием ── */
$('png').onclick=function(){
  var c=svg.cloneNode(true);c.setAttribute('viewBox',HV);
  c.classList.remove('dim');c.classList.remove('live');c.classList.remove('busy');
  var v=HV.split(' '),bgr=c.querySelector('.bgr');
  [bgr].forEach(function(e){e.setAttribute('x',v[0]);e.setAttribute('y',v[1]);e.setAttribute('width',v[2]);e.setAttribute('height',v[3]);});
  c.querySelectorAll('.rl,.fl,.shn').forEach(function(t){t.parentNode.removeChild(t);});
  c.querySelectorAll('.gr,.live').forEach(function(e){e.classList.remove('gr');e.classList.remove('live');e.style.strokeDasharray='';e.style.strokeDashoffset='';e.style.animation='none';});
  c.querySelectorAll('.hl,.sel,.rx,.rb,.rm').forEach(function(e){['hl','sel','rx','rb','rm'].forEach(function(n){e.classList.remove(n);});});
  var sc=Math.min(2,8000/Math.max(+v[2],+v[3])),w=Math.round(v[2]*sc),h=Math.round(v[3]*sc);
  c.setAttribute('width',w);c.setAttribute('height',h);
  var img=new Image();
  img.onload=function(){var cv=document.createElement('canvas');cv.width=w;cv.height=h;cv.getContext('2d').drawImage(img,0,0);
    var url;try{url=cv.toDataURL('image/png');}catch(e){alert('Не удалось сохранить картинку');return;}
    var ov=el('div','ov'),im=el('img');im.src=url;
    var bar=el('div','ovb'),a=el('a',null,'Скачать');a.href=url;a.download='family_tree.png';
    var cl=el('span',null,'Закрыть ✕');cl.onclick=function(){document.body.removeChild(ov);};
    bar.appendChild(el('span',null,'Зажмите картинку, чтобы сохранить'));bar.appendChild(a);bar.appendChild(cl);
    ov.appendChild(bar);ov.appendChild(im);document.body.appendChild(ov);};
  img.onerror=function(){alert('Не удалось собрать картинку');};
  img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(c));
};
/* ── живые эффекты: рост ветвей, «сок», пауза при жестах, кнопка ✦ ── */
var fxOn=ls('ftfx')!=='off',fxBuilt=false;
function lines(){return Array.prototype.slice.call(svg.querySelectorAll('.e polyline,.m polyline'));}
function plen(p){try{return p.getTotalLength();}catch(e){return 0;}}
function buildFx(){
  if(fxBuilt)return;fxBuilt=true;
  var vb=HV.split(' ').map(Number),H=vb[3]||1,n=0;
  lines().forEach(function(pl){
    var L=plen(pl);if(!(L>12))return;n++;
    var g=pl.parentNode,dashed=pl.getAttribute('stroke-dasharray')&&g.classList.contains('far')||g.classList.contains('ad')||g.getAttribute('data-k')==='x';
    var yy=pl.points&&pl.points.numberOfItems?pl.points.getItem(0).y:0,delay=Math.max(0,Math.min(1,(yy-vb[1])/H))*0.9;
    if(g.getAttribute('data-k')==='x')return;
    if(!dashed){
      pl.style.strokeDasharray=L+' '+L;pl.style.strokeDashoffset=L;pl.style.animationDelay=delay+'s';pl.classList.add('gr');
      pl.addEventListener('animationend',function(){pl.classList.remove('gr');pl.style.strokeDasharray='';pl.style.strokeDashoffset='';pl.style.animationDelay='';},{once:true});
    }
    var f=document.createElementNS(NS,'path'),pulse=Math.max(14,Math.min(34,L*0.12));
    f.setAttribute('d','M'+(pl.getAttribute('points')||'').trim().replace(/\s+/g,'L'));
    f.setAttribute('class','fl');
    f.style.setProperty('--a',pulse+'px');f.style.setProperty('--b',(-L)+'px');
    f.style.strokeDasharray=pulse+' '+(L+pulse);
    f.style.animationDuration=Math.max(3.6,Math.min(12,L/70/0.6))+'s';
    f.style.animationDelay=(1.6+delay+(n*0.53)%4)+'s';
    g.appendChild(f);
  });
  svg.querySelectorAll('.p').forEach(function(g,i){
    var c=g.querySelector('.card'),y=c?+c.getAttribute('y'):0;
    g.style.animationDelay=(Math.max(0,Math.min(1,(y-vb[1])/H))*0.7+(i%4)*0.05)+'s';});
}
function fxApply(){
  document.body.classList.toggle('still',!fxOn||!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches));
  var b=$('fx');b.classList.toggle('off',!fxOn);b.title=fxOn?'Эффекты: выключить':'Эффекты: включить';
  try{if(fxOn)svg.unpauseAnimations();else svg.pauseAnimations();}catch(e){}}
function fxStart(){if(fxOn){buildFx();svg.classList.add('live');}fxApply();}
$('fx').onclick=function(){fxOn=!fxOn;ls('ftfx',fxOn?'on':'off');if(fxOn&&!fxBuilt)buildFx();fxApply();};
(function(){var t=0;function on(){if(!fxOn)return;svg.classList.add('busy');try{svg.pauseAnimations();}catch(e){}clearTimeout(t);}
  function off(){clearTimeout(t);t=setTimeout(function(){svg.classList.remove('busy');try{if(fxOn)svg.unpauseAnimations();}catch(e){}},350);}
  svg.addEventListener('pointerdown',on);svg.addEventListener('wheel',function(){on();off();},{passive:true});
  window.addEventListener('pointerup',off);window.addEventListener('pointercancel',off);})();
/* ── запуск ── */
if(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches)document.body.classList.add('still');
setMode(ls('ftm')==='focus');
/* ── звук: фоновая музыка и щелчок; включаются кнопкой «Войти» ── */
var SND=__SND__,entered=false,sndOn=ls('ftsnd')!=='off',lastClk=0;
function mkAudio(src,vol,loop){if(!src)return null;try{var a=new Audio(src);a.preload='auto';a.volume=vol;a.loop=!!loop;return a;}catch(e){return null;}}
var bgm=null,clk=null;
function initAudio(){if(bgm||clk)return;bgm=mkAudio(SND.bg,0.35,true);clk=mkAudio(SND.click,0.8,false);}
function playBg(){if(!bgm||!sndOn||!entered||document.hidden)return;try{var p=bgm.play();if(p&&p.catch)p.catch(function(){});}catch(e){}}
function click(){if(!clk||!sndOn)return;var n=Date.now();if(n-lastClk<120)return;lastClk=n;
  try{clk.currentTime=0;var p=clk.play();if(p&&p.catch)p.catch(function(){});}catch(e){}}
function sndUi(){var b=$('snd');b.classList.toggle('off',!sndOn);b.title=sndOn?'Звук: выключить':'Звук: включить';}
$('snd').onclick=function(){sndOn=!sndOn;ls('ftsnd',sndOn?'on':'off');sndUi();if(sndOn){playBg();}else if(bgm){bgm.pause();}};
if(!SND.bg&&!SND.click)$('snd').style.display='none';
sndUi();
document.addEventListener('click',function(e){var t=e.target;if(t&&t.closest&&t.closest('button,.chip,.it,a,#bn'))click();},true);
document.addEventListener('visibilitychange',function(){if(document.hidden){if(bgm)bgm.pause();}else playBg();});
$('introSub').textContent=META.title||'Семейное древо';
function enter(){if(entered)return;entered=true;$('intro').classList.add('gone');initAudio();playBg();fxStart();
  if(ls('ftseen')===null){ls('ftseen','1');sheet(hlp,true);}
  setTimeout(function(){var i=$('intro');if(i&&i.parentNode)i.parentNode.removeChild(i);},600);}
$('enter').onclick=enter;
try{$('enter').focus();}catch(e){}
fxApply();
window.__ftReady=true;
})();
"""


ASSETS = Path(__file__).with_name("assets")
SOUND_FILES = {"bg": ("hymn_to_zagreus.mp3", "audio/mpeg"), "click": ("click.mp3", "audio/mpeg")}


def sound_urls(base):
    """Звуки на хостинге: <base>/assets/<файл> (грузятся только после «Войти», страница остаётся лёгкой)."""
    base = str(base).rstrip("/")
    return {key: "%s/assets/%s" % (base, name) for key, (name, _mime) in SOUND_FILES.items()}


@functools.lru_cache(maxsize=1)
def sounds():
    """Звуки страницы как data:-ссылки (страница остаётся одним файлом). Нет файла — звука нет, страница работает."""
    out = {}
    for key, (name, mime) in SOUND_FILES.items():
        try:
            out[key] = "data:%s;base64,%s" % (mime, base64.b64encode((ASSETS / name).read_bytes()).decode("ascii"))
        except OSError:
            out[key] = ""
    return out


def _json_for_script(data):
    """JSON, который безопасно лежит внутри <script> (без «</»)."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def build_page(title, svg_markup, svg_js, themes=None, meta=None, sound_base=None):
    """Собирает страницу. title уже экранирован; svg_markup — готовый <svg>.

    themes оставлен ради совместимости со старым вызовом: оформление одно, цвета лежат в CSS.
    meta — сведения для шапки и легенды (family_image кладёт их в SvgCanvas.meta).
    """
    # сначала звуки (в base64 нет «__»), потом сведения о людях: имена не должны подменяться как метки
    snd = sound_urls(sound_base) if sound_base else sounds()
    js = PAGE_JS.replace("__SND__", _json_for_script(snd)).replace("__META__", _json_for_script(meta or {}))
    parts = {"TITLE": title, "CSS": PAGE_CSS, "SVG": svg_markup, "UI": PAGE_UI, "SVGJS": svg_js, "JS": js}
    # один проход: имена людей внутри svg_markup не должны подменяться как шаблонные метки
    return re.sub(r"__(TITLE|CSS|SVG|UI|SVGJS|JS)__", lambda m: parts[m.group(1)], PAGE_TEMPLATE)
