# -*- coding: utf-8 -*-
"""Оформление «манга-нуар / секретный архив» поверх основной страницы древа (тема 2).

Как и новогодняя тема, это только внешний слой: раскладка, данные, скрипты и разметка с id/классами
остаются прежними. Меняются цвета, рамки, шрифты и добавляется пара тихих эффектов.
Внешних шрифтов и картинок нет (страница должна открываться без сети): гарнитуры берутся из системных,
«шум» бумаги — крошечная data:-плитка, которая рисуется один раз. Кнопка «✦» (body.still) гасит движение.
"""
import re

from tree_site.cards import compat_colors
from tree_site.xmas import _url

MUSIC_FILE = "rumble.mp3"      # Paledusk — RUMBLE (96 кбит/с, чтобы страница и репозиторий не раздувались)


def music(assets, base=None):
    """Адрес музыки темы: ссылка для хостинга или data:. Нет файла — пусто (играет обычная музыка)."""
    return _url(assets, MUSIC_FILE, base)

_FONT_DISPLAY = 'Oswald,"Bebas Neue","Roboto Condensed","Arial Narrow","Helvetica Neue",Arial,sans-serif'
_FONT_TYPE = '"Special Elite","Courier New",Courier,"Liberation Mono",monospace'

# плитка шума 120×120: один раз растеризуется и повторяется, слой неподвижный
_NOISE = ("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120'%3E"
          "%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E"
          "%3CfeColorMatrix values='0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 0 0 0 .55 0'/%3E%3C/filter%3E"
          "%3Crect width='120' height='120' filter='url(%23n)'/%3E%3C/svg%3E")

CSS = r"""
:root:root{--bg:#111;--panel:#0d0d0d;--panel2:#171717;--line:#555;--text:#f0eee8;--muted:#a9a7a4;
--gold:#c90019;--gold2:#ff4a5c;--blue:#d9d6cf;--green:#f0eee8;--rose:#ff4a5c;--red:#ff4a5c;
--shadow:5px 5px 0 #4a0008;--nred:#c90019;--ndeep:#76000c;--npaper:#f0eee8;--nink:#101010;
--ndisp:__DISP__;--ntype:__TYPE__}
html body{background:#111;font-family:var(--ndisp);font-size:15px;letter-spacing:.02em}
html body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:-1;background:
radial-gradient(ellipse at 15% 18%,rgba(90,0,11,.55),transparent 38%),
radial-gradient(ellipse at 88% 85%,rgba(60,60,60,.7),transparent 44%),
repeating-linear-gradient(130deg,rgba(255,255,255,.025) 0 1px,transparent 1px 5px)}
html body::after{content:"";position:fixed;inset:0;pointer-events:none;z-index:2;opacity:.07;background:url("__NOISE__")}
html body :is(button,input,select){font-family:var(--ndisp)}
html body :is(button,input){border-radius:0}

/* панели: чёрные, резкие, без скруглений */
html body :is(.brand,.tools,.search,.zoom,.mm,.flt,.legend,#res,#tlBar){background:rgba(9,9,9,.94);border:1px solid rgba(240,238,232,.28);border-radius:0;box-shadow:4px 4px 0 rgba(0,0,0,.6)}
html body .brand{border-left:5px solid var(--nred);box-shadow:5px 5px 0 var(--ndeep)}
html body .brand b{font-family:var(--ntype);font-size:15px;font-weight:400;letter-spacing:.2em;text-shadow:2px 1px var(--nred)}
html body .brand small{font-family:var(--ntype);letter-spacing:.14em;text-transform:uppercase;font-size:10px;color:#8c8a87}
html body :is(.sigil,.introSigil){border-radius:0;background:var(--nred);color:var(--npaper);border:2px solid var(--npaper);box-shadow:3px 3px 0 #000}
html body :is(.tools,.zoom) button,html body #tlBar button{border-radius:0;color:var(--npaper);transition:background .15s}
html body :is(.tools,.zoom) button:hover,html body #tlBar button:hover,html body :is(.tools,.zoom) button:active{background:var(--nred);color:#fff}
html body .tools .active{background:var(--ndeep);color:#fff;box-shadow:inset 0 -2px var(--nred)}
html body :is(#meBtn,#findBtn,#allBtn){text-transform:uppercase;letter-spacing:.08em;font-size:12px;color:var(--npaper)}
html body .search>span{color:var(--nred)}
html body .search input::placeholder{color:#777;font-family:var(--ntype);font-size:13px}
html body #res .it{border-bottom:1px dashed rgba(240,238,232,.18);font-family:var(--ntype);font-size:13px}
html body #res .it:hover,html body #res .it:active{background:var(--nred);color:#fff}
html body #res .it:hover small{color:#ffd0d5}
html body .footer{font-family:var(--ntype);color:#6d6b69;letter-spacing:.22em}
html body .hint{font-family:var(--ntype);color:#76746f}
html body .legend{border-style:dashed;font-family:var(--ntype);font-size:11px;color:#b5b2ad}
html body .sample{border-top-color:#9a9794}
html body .sample.pink{border-color:var(--npaper)}
html body .sample.dashed{border-color:var(--npaper)}
html body .sample.dot{border-color:#8c8a87}
html body .sample.red{border-color:#ff1f3a}
html body #bn{background:var(--nred);color:#fff;border-radius:0;box-shadow:5px 5px 0 #000;font-family:var(--ntype);letter-spacing:.04em}
html body .mm .mmc{fill:#777}.mm .mmc.h{fill:var(--npaper)}.mm .mmc.me{fill:#fff}.mm .mmc.s{fill:#ff1f3a}
html body .mm .mmv{fill:rgba(201,0,25,.18);stroke:#ff4a5c}
html body .flt button{border-radius:0;text-transform:uppercase;letter-spacing:.08em;font-size:12px;color:#d9d6cf}
html body .flt button.active{background:var(--nred);color:#fff}
html body .flt [data-f="b"]{color:#ff8f9a}html body .flt [data-f="n"]{color:#fff}
html body .flt button.active[data-f="b"],html body .flt button.active[data-f="n"]{color:#fff}
html body #tlRange{accent-color:var(--nred)}
html body #tlCap{font-family:var(--ntype);color:#b5b2ad}

/* досье: карточка дела с красной кромкой */
html body .info{background:rgba(10,10,10,.96);border:1px solid rgba(240,238,232,.3);border-top:6px solid var(--nred);border-radius:0;box-shadow:8px 8px 0 var(--ndeep)}
html body .info::before{content:"КОНФИДЕНЦИАЛЬНО // СЕМЕЙНОЕ ДЕЛО";display:block;margin:0 0 12px;padding:0 66px 7px 0;border-bottom:1px dashed #666;font:10px/1.3 var(--ntype);letter-spacing:.14em;color:#ff4a5c}
html body .info.mini::before{display:none}
html body .info h2{text-transform:uppercase;letter-spacing:.04em;font-size:19px}
html body .info .sub{font-family:var(--ntype);color:#9b9894}
html body .bigAvatar{border-radius:0;background:var(--npaper);color:var(--nink);border:3px solid var(--nink);outline:1px dashed #bbb;outline-offset:2px;box-shadow:4px 4px 0 var(--ndeep)}
html body .bigAvatar.bad{background:var(--nred);color:#fff;border-color:var(--nink)}
html body .bigAvatar.photo{border-radius:0;background-size:cover}
html body .badge{border-radius:0;background:transparent;border:1px solid var(--nred);color:#ff4a5c;font-family:var(--ntype);font-weight:400;letter-spacing:.1em}
html body .badge.bad{background:var(--nred);border-color:var(--nred);color:#fff}
html body .badge.blue{border-color:#d9d6cf;color:#d9d6cf}
html body .badge.green{border-color:#fff;color:#fff}
html body .stat{border-radius:0;background:rgba(255,255,255,.03);border:1px solid rgba(240,238,232,.18);border-left:3px solid var(--nred)}
html body .stat b{color:var(--npaper);font-size:20px}
html body .row>b{font-family:var(--ntype);font-weight:400;letter-spacing:.14em;color:#8c8a87}
html body .chip{border-radius:0;background:rgba(255,255,255,.04);border:1px solid rgba(240,238,232,.25);font-size:13px}
html body .chip:hover{background:var(--nred);border-color:var(--nred);color:#fff}
html body .chip.on{background:var(--nred);border-color:var(--nred);color:#fff}
html body .chip.kb,html body .info span.k1,html body .info .k1{border:2px dashed #ff4a5c;color:#ff8f9a;border-radius:0}
html body .chip.kn,html body .info span.k2,html body .info .k2{border:2px dotted #f0eee8;color:#f0eee8;border-radius:0}
html body .row.fam:has(.chip.kb)>b{color:#ff8f9a}html body .row.fam:has(.chip.kn)>b{color:#f0eee8}
html body .kin{border-radius:0;border:1px solid var(--nred);border-left-width:5px;background:rgba(201,0,25,.14)}
html body .chain{border-radius:0;background:rgba(255,255,255,.04);border:1px dashed rgba(240,238,232,.25);font-family:var(--ntype)}
html body .row.step{border-left:3px solid var(--nred)}
html body .go{border-radius:0;border:1px solid var(--nred);background:transparent;color:var(--npaper);text-transform:uppercase;letter-spacing:.1em}
html body .go:hover,html body .go:active{background:var(--nred);color:#fff}
html body :is(.close,.fold){border-radius:0;color:#bdbab5}
html body :is(.close,.fold):hover{background:var(--nred);color:#fff}

/* окна, ввод, вход */
html body .sheet{background:rgba(0,0,0,.82)}
html body .sheet .box{background:#0d0d0d;border:1px solid rgba(240,238,232,.3);border-top:6px solid var(--nred);border-radius:0;box-shadow:0 -6px 0 rgba(0,0,0,.4)}
html body .sheet h2{font-family:var(--ntype);font-weight:400;text-transform:uppercase;letter-spacing:.14em;font-size:17px;color:var(--npaper);text-shadow:2px 1px var(--nred)}
html body .sheet .box :is(p,li){color:#c3c0bd}
html body .sheet .cl{border-radius:0;border:1px solid var(--nred);background:var(--nred);color:#fff;text-transform:uppercase;letter-spacing:.14em}
html body :is(#pickQ,#gateQ){border-radius:0;background:#171717;border:1px solid #555;color:var(--text)}
html body .ev{border-bottom:1px dashed rgba(240,238,232,.18);color:#d9d6cf}
html body .ov{background:rgba(5,5,5,.97)}
html body .ovb{background:#0d0d0d;border-bottom:3px solid var(--nred)}
html body #intro{background:radial-gradient(ellipse at 12% 18%,rgba(90,0,11,.7),transparent 42%),radial-gradient(ellipse at 90% 88%,rgba(70,70,70,.7),transparent 46%),#0e0e0e}
html body .introBox{text-align:left;max-width:460px;border:2px dashed #aaa;padding:30px 26px 24px;background:rgba(9,9,9,.8);position:relative}
html body .introBox::before{content:"CONFIDENTIAL / FAMILY RECORD";position:absolute;top:8px;right:12px;font:10px var(--ntype);color:#777;letter-spacing:.1em}
html body .introSigil{margin:0 0 18px;width:56px;height:56px;font-size:30px}
html body .introBox h1{font-family:var(--ntype);font-weight:400;font-size:clamp(30px,9vw,46px);line-height:1;letter-spacing:.08em;text-shadow:3px 2px var(--nred)}
html body .introBox p{font-family:var(--ntype);color:#b5b2ad;margin-bottom:22px}
html body .nkick{font:12px var(--ntype);letter-spacing:.2em;color:#ff4a5c;margin-bottom:10px}
html body .ntag{margin:0 0 24px;font-size:clamp(20px,6vw,28px);line-height:1.05;text-transform:uppercase;font-weight:700}
html body .ntag span{color:var(--nred);text-shadow:2px 2px #eee}
html body #enter{border-radius:0;background:var(--nred);border:2px solid var(--npaper);color:#fff;box-shadow:6px 6px 0 #000;transition:transform .15s,box-shadow .15s}
html body #enter:hover{transform:translate(-2px,-2px);box-shadow:8px 8px 0 #000}
html body #enter:active{transform:none;box-shadow:3px 3px 0 #000;background:var(--ndeep)}
html body .introNote{font-family:var(--ntype);color:#76746f}

/* схема: сначала фон поколений */
#wrap .gen{fill:rgba(9,9,9,.62);stroke:rgba(240,238,232,.34);stroke-width:1.5;stroke-dasharray:9 7;rx:0;ry:0}
#wrap .gt{fill:#ff4a5c;font-family:var(--ntype);font-weight:400;letter-spacing:.14em;font-size:12px}
#wrap .gln{stroke:rgba(240,238,232,.14)}
#wrap .panel{fill:rgba(9,9,9,.5);stroke:rgba(240,238,232,.2)}

/* связи: жёсткие углы, красный при выделении */
#wrap .e polyline{stroke:#8f8c88;stroke-width:2.5;stroke-linecap:butt;stroke-linejoin:miter}
#wrap .e.ad polyline{stroke:#d9d6cf;stroke-dasharray:7 8}
#wrap .e.hl polyline{stroke:#ff3348;stroke-width:3}
#wrap .e.ad.hl polyline{stroke:#fff}
#wrap .m polyline{stroke:#e8e4dc;stroke-width:2.5;stroke-linecap:butt;stroke-linejoin:miter}
#wrap .m[data-i="1"] polyline{stroke:#ff1f3a;stroke-width:3.4}
#wrap .m[data-k="x"] polyline{stroke:#6f6d6a}
#wrap .hr{fill:#f0eee8;stroke:#c90019;stroke-width:1.8}
#wrap .m[data-i="1"] .hr{fill:#ff1f3a;stroke:#101010;stroke-width:5.5;paint-order:stroke;stroke-linejoin:round}
#wrap .m[data-i="1"] .hx{font-size:16px}
#wrap .m[data-k="x"] .hr{fill:#262626;stroke:#777}
#wrap .m.hl .hr{stroke:#ff1f3a}
#wrap .m.hl[data-i="1"] .hr{stroke:#101010}
#wrap .hx{fill:#fff}
#wrap .sl{stroke:#bdbab5}
#wrap .mn{fill:#b5b2ad;font-family:var(--ntype)}
#wrap .fl{stroke:#ff3348;stroke-width:2.6}
#wrap .m .fl{stroke:#fff}
#wrap .m[data-i="1"] .fl{stroke:#ff1f3a}
#wrap .e.ad .fl{stroke:#fff}

/* карточки: бумажное досье с жёсткой красной тенью */
#wrap .sh2,#wrap .shn{display:none}
#wrap .sh1{fill:#85000e;opacity:1;rx:0;ry:0;transform:translate(9px,2px);transition:fill .2s}
#wrap .gl{rx:0;ry:0;stroke:#ff1f3a;stroke-width:3}
#wrap .card{fill:#f0eee8;stroke:#101010;stroke-width:3;rx:0;ry:0;transition:stroke .2s}
#wrap .nf{fill:#c90019;pointer-events:none}
#wrap .p[data-f="1"]>.card{stroke:#101010;stroke-width:3.6}
#wrap .p.hl>.sh1{fill:#c90019}
#wrap .p.hl>.card{stroke:#101010;stroke-width:3}
#wrap .p.sel>.sh1{fill:#ff1f3a}
#wrap .p.sel>.card{stroke:#ff1f3a;stroke-width:4}
#wrap .p.sel>.gl{opacity:.35}
#wrap .p.rb:where(:not([data-v="1"]))>.card{stroke:#c90019;stroke-width:3.4;stroke-dasharray:10 5}
#wrap .p.rm:where(:not([data-v="1"]))>.card{stroke:#101010;stroke-width:3.4;stroke-dasharray:3 4}
#wrap .p.rm>.sh1{fill:#4d4d4d}
#wrap #tree .p.me:not(.sel)>.card{stroke:#fff;stroke-width:4.5}
#wrap .p[data-v="1"]>.card,#wrap .p.p[data-v="1"]>.card{stroke:#ff1f3a;stroke-width:4}
#wrap .p[data-v="1"]>.sh1{fill:#5c000a}
#wrap .p[data-v="1"]>.gl{stroke:#ff1f3a;opacity:.28}
/* «приподнимание» как в архиве-референсе: карточка уезжает на (-3,-4), тень остаётся на месте и становится длиннее */
#wrap .p{transition:opacity .2s,transform .18s cubic-bezier(.2,.9,.3,1)}
#wrap .p>.sh1{transition:fill .2s,transform .18s cubic-bezier(.2,.9,.3,1)}
#wrap .p:active,#wrap .p.sel{transform:translate(-3px,-4px)}
#wrap .p:active>.sh1,#wrap .p.sel>.sh1{transform:translate(12px,6px)}
#wrap .p:active>.sh1{fill:#ff1f3a}
#wrap .p:active>.card{stroke:#c90019}
@media(hover:hover){
#wrap .p:hover{transform:translate(-3px,-4px)}
#wrap .p:hover>.sh1{fill:#ff1f3a;transform:translate(12px,6px)}
#wrap .p:hover>.card{stroke:#c90019;stroke-width:3.4}
#wrap .p.sel:hover>.card{stroke:#ff1f3a}
}
#wrap .av{fill:#101010;stroke:#101010}
#wrap .avr{stroke:#101010;stroke-width:2.4}
#wrap .p[data-g="m"] .av,#wrap .p[data-g="m"] .avr{stroke:#101010}
#wrap .p[data-g="f"] .av,#wrap .p[data-g="f"] .avr{stroke:#c90019}
#wrap .avt{fill:#f0eee8;font-family:var(--ndisp)}
#wrap .nm{fill:#101010;font-family:var(--ndisp);font-weight:700}
#wrap .p[data-v="1"] .nm{fill:#c90019}
#wrap .mta{fill:#4d4b49;font-family:var(--ntype);font-size:10.5px}
#wrap .kt{fill:#4d4b49;font-family:var(--ntype)}
#wrap .sd{fill:#c90019;animation:nblink 2.4s ease-in-out infinite}
@keyframes nblink{50%{opacity:.3}}
#wrap .am path{stroke:#101010}#wrap .am .st{fill:#c90019}
#wrap .vt{fill:#c90019;stroke:#101010;stroke-width:1;rx:0;ry:0}
#wrap .vtx{fill:#fff;font-family:var(--ndisp)}
#wrap .rs rect{rx:0;ry:0}
#wrap .rs.b rect{fill:#c90019;stroke:#101010;stroke-width:1.2}
#wrap .rs.b text{fill:#fff;font-family:var(--ndisp);letter-spacing:.04em}
#wrap .rs.n rect{fill:#101010;stroke:#101010;stroke-width:1.2}
#wrap .rs.n text{fill:#f0eee8;font-family:var(--ndisp);letter-spacing:.04em}
#wrap #cardFill stop:first-child,#wrap #cardFill stop:last-child{stop-color:#f0eee8}

/* окно обучения (смайлик и рука) в той же стилистике */
html body .tuB{background:#0d0d0d;border:1px solid rgba(240,238,232,.3);border-left:5px solid var(--nred);border-radius:0;box-shadow:6px 6px 0 var(--ndeep)}
html body .tuK{font-family:var(--ntype);letter-spacing:.14em;color:#ff4a5c}
html body .tuX{color:#d9d6cf}
html body .tuS{color:#ff4a5c;font-family:var(--ntype)}
html body .tuB button{border-radius:0;background:transparent;border:1px solid var(--nred);color:var(--npaper);text-transform:uppercase;letter-spacing:.08em}
html body .tuB button:hover,html body .tuB button:active{background:var(--nred);color:#fff}
html body .tuB button.tuQ{border-color:transparent;color:#8c8a87}
html body .tuBtn{border-radius:0;background:var(--nred);border:1px solid var(--nred);color:#fff;text-transform:uppercase;letter-spacing:.14em}
html body .tuOn{outline-color:#ff1f3a}
#wrap .card.tuOn{stroke:#ff1f3a;stroke-width:4}
#wrap .panel{rx:0;ry:0;stroke-dasharray:2 6}

/* появление: штамп, а не плавное всплытие; только при загрузке и только если движение не выключено */
#wrap .live .p{animation:nstamp .45s cubic-bezier(.2,.9,.3,1) backwards}
@keyframes nstamp{from{opacity:0;transform:scale(1.08)}}
html body .info.open{animation:nslide .3s ease-out}
@keyframes nslide{from{opacity:.4;translate:14px 0}}
html body :is(.brand,.tools,.search){animation:ndrop .5s ease-out backwards}
@keyframes ndrop{from{opacity:0;translate:0 -10px}}
html body #intro:not(.gone) #enter{animation:nbeat 2.2s ease-in-out infinite}
@keyframes nbeat{50%{box-shadow:6px 6px 0 #000,0 0 20px rgba(224,0,45,.8)}}
body.still #wrap .p,body.still #wrap .p>.sh1{transition:none}
body.still #wrap .sd,body.still #wrap .live .p,body.still .info.open,body.still :is(.brand,.tools,.search),body.still #enter{animation:none!important}
@media(prefers-reduced-motion:reduce){html body *,#wrap *{animation:none!important}}

@media(max-width:700px){
html body .brand b{font-size:12px;letter-spacing:.12em}
html body .brand{border-left-width:4px}
html body .info{box-shadow:0 -4px 0 var(--ndeep)}
html body .introBox{padding:24px 18px 20px}
html body::after{opacity:.05}
}
"""
CSS = compat_colors(CSS.replace("__DISP__", _FONT_DISPLAY).replace("__TYPE__", _FONT_TYPE).replace("__NOISE__", _NOISE))

# пояснения в справке: цвета подписей родства названы по-новому
_HELP = (
    ("Кровные (золотые подписи)", "Кровные (красные подписи)"),
    ("не кровные (голубые)", "не кровные (белые)"),
    ("Светло-розовое сердце — брак", "Светлое сердце с красным контуром — брак"),
    ("Голубой пунктир — приёмный родитель", "Белый пунктир — приёмный родитель"),
    ("Золотая обводка — выбранный человек, голубая — его ближайшая родня",
     "Красная обводка — выбранный человек, белая — его ближайшая родня"),
    ("золотой пунктир — кровные родственники, голубой точечный — родня по браку",
     "красный пунктир — кровные родственники, белый точечный — родня по браку"),
    ("Зелёная точка — человек", "Красная точка — человек"),
)

_CARD = re.compile(r'<rect class="card" x="([-\d.]+)" y="([-\d.]+)" width="[\d.]+" height="[\d.]+" rx="13"/>')
_INTRO = ('<div class="introBox"><div class="introSigil">✥</div><h1>Хроники рода</h1>',
          '<div class="introBox"><div class="introSigil">✥</div><div class="nkick">UNEARTH THE TRUTH // ДЕЛО № 001</div>'
          '<h1>Хроники рода</h1>')
_INTRO_TAG = ('<button id="enter" type="button">',
              '<div class="ntag">В каждой семье есть <span>тёмная сторона.</span></div><button id="enter" type="button">')


def _tab(match):
    """Красный уголок на карточке (слева сверху, там пусто: аватар и значки — справа и ниже)."""
    x, y = float(match.group(1)), float(match.group(2))
    return match.group(0) + '<path class="nf" d="M%.1f %.1fh15l-15 15z"/>' % (x, y)


def apply(page):
    """Добавляет оформление в готовую страницу (и самодостаточную, и для хостинга)."""
    for old, new in _HELP:
        page = page.replace(old, new)
    page = _CARD.sub(_tab, page)
    page = page.replace(*_INTRO, 1).replace(*_INTRO_TAG, 1)
    page = page.replace('content="#11151b"', 'content="#111111"', 1)
    return page.replace("</head>", "<style>%s</style></head>" % CSS, 1)
