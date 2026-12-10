# -*- coding: utf-8 -*-
"""Оформление «манга-нуар / секретный архив» поверх основной страницы древа (тема 2).

Как и новогодняя тема, это только внешний слой: раскладка, данные, скрипты и разметка с id/классами
остаются прежними. Меняются цвета, рамки, шрифты и добавляется пара тихих эффектов.
Внешних шрифтов и картинок нет (страница должна открываться без сети): гарнитуры берутся из системных,
«шум» бумаги — крошечная data:-плитка, которая рисуется один раз. Кнопка «✦» (body.still) гасит движение.

Фон: растр-полутон (точки и красный муар, как в печатной манге) и 12 частиц: 8 хлопьев пепла и 4 красные искры.
Всё лежит в одном контейнере #nbg между фоном и схемой, частицы нарисованы градиентами и двигаются только
через transform и opacity. «✦», prefers-reduced-motion и скрытая вкладка останавливают движение.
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
html body::after{content:"";position:fixed;inset:0;pointer-events:none;z-index:2;opacity:.07;background:url("__NOISE__")}
html body :is(button,input,select){font-family:var(--ndisp)}
html body :is(button,input){border-radius:0}

/* ===== фон: растр-полутон + пепел и красные искры; один контейнер между фоном и схемой ===== */
#nbg{position:fixed;inset:0;z-index:0;contain:layout paint;pointer-events:none;overflow:hidden;background:#111}
#nbg .nbgr{position:absolute;inset:-12%;pointer-events:none;will-change:transform;
background:radial-gradient(circle,rgba(240,238,232,.16) 1.2px,transparent 1.6px) 0 0/9px 9px,
radial-gradient(circle,rgba(201,0,25,.22) 1.6px,transparent 2.1px) 4px 4px/18px 18px;
animation:ndrift 80s linear infinite alternate}
@keyframes ndrift{to{transform:translate3d(26px,18px,0)}}
/* статичная виньетка вместо тяжёлых масок: не анимируется */
#nbg .nvig{position:absolute;inset:0;pointer-events:none;background:radial-gradient(ellipse at 50% 45%,rgba(17,17,17,0) 30%,rgba(17,17,17,.55) 70%,rgba(17,17,17,.92) 100%),radial-gradient(ellipse at 14% 16%,rgba(90,0,11,.45),transparent 38%)}
#nbg .nfx{position:absolute;inset:0;pointer-events:none}
#nbg .nfx i{position:absolute;display:block;opacity:0;border-radius:50%}
#nbg .na{top:0;background:radial-gradient(ellipse at 40% 40%,#f0eee8 0,rgba(169,167,164,.65) 50%,rgba(169,167,164,0) 74%);animation:nashA linear infinite}
#nbg .na.g{background:radial-gradient(ellipse at 40% 40%,#a9a7a4 0,rgba(120,118,115,.6) 50%,rgba(120,118,115,0) 74%)}
#nbg .na.b{animation-name:nashB}
@keyframes nashA{0%{opacity:0;transform:translate3d(0,-5vh,0) rotate(0deg)}8%{opacity:var(--o)}25%{transform:translate3d(16px,24vh,0) rotate(30deg)}50%{transform:translate3d(-12px,50vh,0) rotate(-24deg)}75%{transform:translate3d(14px,78vh,0) rotate(26deg)}92%{opacity:var(--o)}100%{opacity:0;transform:translate3d(0,108vh,0) rotate(0deg)}}
@keyframes nashB{0%{opacity:0;transform:translate3d(0,-5vh,0) rotate(0deg)}8%{opacity:var(--o)}25%{transform:translate3d(-16px,24vh,0) rotate(-30deg)}50%{transform:translate3d(12px,50vh,0) rotate(24deg)}75%{transform:translate3d(-14px,78vh,0) rotate(-26deg)}92%{opacity:var(--o)}100%{opacity:0;transform:translate3d(0,108vh,0) rotate(0deg)}}
#nbg .ns{top:100%;background:radial-gradient(circle,#ff4a5c 0,#c90019 42%,rgba(201,0,25,0) 74%);animation:nspark linear infinite}
@keyframes nspark{0%{opacity:0;transform:translate3d(0,0,0)}10%{opacity:var(--o)}30%{opacity:.25;transform:translate3d(10px,-22vh,0)}44%{opacity:var(--o)}62%{opacity:.3;transform:translate3d(-8px,-46vh,0)}100%{opacity:0;transform:translate3d(6px,-78vh,0)}}
body.still #nbg .nbgr{animation:none}
body.still #nbg .nfx{display:none}
body.nhid #nbg :is(.nbgr,.nfx i){animation-play-state:paused}

/* панели: чёрные, резкие, без скруглений */
html body :is(.brand,.tools,.search,.zoom,.mm,.flt,.legend,#res,#tlBar){background:rgba(9,9,9,.94);border:1px solid rgba(240,238,232,.28);border-radius:0;box-shadow:4px 4px 0 rgba(0,0,0,.6)}
html body .brand{border-left:5px solid var(--nred);box-shadow:5px 5px 0 var(--ndeep)}
html body .brand b{font-family:var(--ntype);font-size:15px;font-weight:400;letter-spacing:.2em;text-shadow:2px 1px var(--nred)}
html body .brand small{font-family:var(--ntype);letter-spacing:.14em;text-transform:uppercase;font-size:10px;color:#8c8a87}
html body :is(.sigil,.introSigil){border-radius:0;background:var(--nred);color:var(--npaper);border:2px solid var(--npaper);box-shadow:3px 3px 0 #000}
html body :is(.tools,.zoom) button,html body #tlBar button{border-radius:0;color:var(--npaper);transition:background .15s}
html body :is(.tools,.zoom) button:hover,html body #tlBar button:hover,html body :is(.tools,.zoom) button:active{background:var(--nred);color:#fff}
html body :is(.tools,.zoom) .active{background:var(--ndeep);color:#fff;box-shadow:inset 0 -2px var(--nred)}
html body .zg{border-bottom:1px dashed rgba(240,238,232,.32)}
html body :is(#meBtn,#findBtn,#allBtn){text-transform:uppercase;letter-spacing:.08em;font-size:12px;color:var(--npaper)}
html body .search>span{color:var(--nred)}
html body .search input::placeholder{color:#777;font-family:var(--ntype);font-size:13px}
html body #res{background:#090909}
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
/* пульсация обучения: жёсткая красная рамка без скруглений, расходится рваными шагами, как удар в манге; снаружи белая пунктирная «монтажная» рамка мигает */
:root:root{--tu-conf:#ff1f3a,#c90019,#f0eee8,#ffffff,#8c8a87,#76000c;--tu-emo:✕ ✦ ◆ ‼ ▲}
html body .tuR{border-radius:0!important}
html body .tuR i{border:3px solid #ff1f3a;border-radius:0;box-sizing:border-box;animation:ntuRip 1.3s steps(5,end) infinite}
html body .tuR::before{content:"";position:absolute;left:-7px;top:-7px;right:-7px;bottom:-7px;border:1px dashed rgba(240,238,232,.85);animation:ntuBlink 1.3s steps(1,end) infinite}
@keyframes ntuRip{0%{transform:scale(var(--rsx,.96),var(--rsy,.96));opacity:1}100%{transform:scale(var(--rex,1.22),var(--rey,1.22));opacity:0}}
@keyframes ntuBlink{0%,55%{opacity:1}56%,100%{opacity:0}}
html body .tuH img{animation:tuPoke .6s steps(2,end) infinite alternate}
html body .tuM{animation:tuBob 2.6s steps(5,end) infinite}
html body .tuCf{border-radius:0}
html body .tuCf.em{color:#ff1f3a;font-family:var(--ntype);font-weight:700}
html body .tuB[data-kb],html body .tuB[data-cp]{border-left-width:5px}
html body .tuOn{outline:2px dashed #ff1f3a;outline-offset:3px}
#wrap .panel{rx:0;ry:0;stroke-dasharray:2 6}

/* появление: штамп, а не плавное всплытие; только при загрузке и только если движение не выключено */
#wrap .live .p{animation:nstamp .45s cubic-bezier(.2,.9,.3,1) backwards}
@keyframes nstamp{from{opacity:0;transform:scale(1.08)}}
html body :is(.brand,.tools,.search){animation:ndrop .5s ease-out backwards}
@keyframes ndrop{from{opacity:0;translate:0 -10px}}
html body #intro:not(.gone) #enter{animation:nbeat 2.2s ease-in-out infinite}
@keyframes nbeat{50%{box-shadow:6px 6px 0 #000,0 0 20px rgba(224,0,45,.8)}}
body.still #wrap .p,body.still #wrap .p>.sh1{transition:none}
body.still #wrap .sd,body.still #wrap .live .p,body.still .info.open,body.still :is(.brand,.tools,.search),body.still #enter{animation:none!important}
body.still #wrap :is(.lamp,.hb,.nsi),body.still .info.open::after,body.still .tuR::before,body.still .tuR i{animation:none!important}
@media(prefers-reduced-motion:reduce){html body *,#wrap *,html body .info::after{animation:none!important}#nbg .nfx{display:none}}

/* ── четыре «поломки архива». Анимируются только transform, translate и opacity (без теней, фильтров и размытия),
   каждая короткая и редкая; кнопка «✦» и prefers-reduced-motion их выключают. ── */

/* 1. штамп: при выборе карточки красная печать падает на неё и слегка отскакивает (один раз за нажатие) */
#wrap .nst{display:none;pointer-events:none}
#wrap .p.sel:not([data-v="1"])>.nsp,#wrap .p.sel[data-v="1"]>.nsv{display:inline}
#wrap .nst text{font-family:var(--ndisp);font-weight:700;font-size:13px;text-anchor:middle}
#wrap .nsi{transform-box:fill-box;transform-origin:center;opacity:.94}
#wrap .nsp .nsi>rect{fill:#f0eee8;stroke:#c90019;stroke-width:2.4}
#wrap .nsp .nsi>rect+rect{fill:none;stroke-width:.9}
#wrap .nsp text{fill:#c90019}
#wrap .nsv .nsi>rect{fill:#c90019;stroke:#101010;stroke-width:2}
#wrap .nsv .nsi>rect+rect{fill:none;stroke:#f0eee8;stroke-width:.9}
#wrap .nsv text{fill:#fff}
#wrap .p.sel>.nst>.nsi{animation:nseal .46s ease-out both}
@keyframes nseal{0%{opacity:0;transform:translate(0,-26px) scale(2.1)}40%{opacity:1;transform:translate(0,0) scale(.88)}58%{transform:translate(0,0) scale(1.07)}78%{transform:translate(0,0) scale(.97)}100%{opacity:.94;transform:translate(0,0) scale(1)}}

/* 2. сбой плёнки: досье выезжает с короткой тряской, а красная копия слоя на пару кадров смещается в сторону */
html body .info::after{content:"";position:absolute;left:0;right:0;top:0;bottom:0;pointer-events:none;opacity:0;background:linear-gradient(to bottom,transparent 18%,rgba(255,31,58,.34) 18%,rgba(255,31,58,.34) 23%,transparent 23%,transparent 57%,rgba(240,238,232,.2) 57%,rgba(240,238,232,.2) 59%,transparent 59%,transparent 80%,rgba(255,31,58,.28) 80%,rgba(255,31,58,.28) 83%,transparent 83%);box-shadow:inset 4px 0 0 rgba(255,31,58,.5),inset -4px 0 0 rgba(255,255,255,.16)}
html body .info.open{animation:nglitch .5s steps(1,end)}
html body .info.open::after{animation:nghost .5s steps(1,end)}
@keyframes nglitch{0%{opacity:.3;translate:-9px 0}9%{opacity:1;translate:6px 0}18%{translate:-4px 2px}27%{opacity:.7;translate:5px -1px}36%{opacity:1;translate:0 0}100%{opacity:1;translate:0 0}}
@keyframes nghost{0%{opacity:1;transform:translateX(9px)}14%{opacity:0}26%{opacity:.85;transform:translateX(-6px)}40%{opacity:0}54%{opacity:.5;transform:translateX(4px)}68%{opacity:0}100%{opacity:0}}

/* 3. лампа: подпись первого поколения раз в ~11 секунд коротко моргает, как неисправная лампа в архиве */
#wrap .gt.lamp{animation:nlamp 11s linear -6s infinite}
@keyframes nlamp{0%,86%,100%{opacity:1}87%{opacity:.12}88%{opacity:1}89%{opacity:.3}90%{opacity:.9}91%{opacity:.1}92%{opacity:1}}

/* 4. сердце жертвы: раз в ~3.6 с быстрый удар с дрожью, остальные браки спокойные */
#wrap .m[data-i="1"] .hb{transform-box:fill-box;transform-origin:50% 50%;animation:nthrob 3.6s ease-out infinite}
@keyframes nthrob{0%,30%,100%{transform:scale(1) rotate(0deg)}4%{transform:scale(1.32) rotate(-4deg)}8%{transform:scale(.94) rotate(3deg)}12%{transform:scale(1.2) rotate(-3deg)}17%{transform:scale(1) rotate(2deg)}23%{transform:scale(1) rotate(-1deg)}}

@media(max-width:700px){
html body :is(#meBtn,#findBtn,#allBtn){font-size:11px;letter-spacing:.03em}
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

_CARD = re.compile(r'(<rect class="card" x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="13"/>)'
                   r'((?:(?!<rect class="card").)*?<g class="rs">.*?</g>)?', re.S)
_LAMP = re.compile(r'<text class="gt"([^>]*>[^<]*СТАРШЕЕ ПОКОЛЕНИЕ</text>)')
_HEARTS = re.compile(r'(<path class="hr" transform="translate\([-\d.]+ [-\d.]+\)" d="[^"]*"/><text class="hx"[^>]*>!</text>)')
_INTRO = ('<div class="introBox"><div class="introSigil">✥</div><h1>Хроники рода</h1>',
          '<div class="introBox"><div class="introSigil">✥</div><div class="nkick">UNEARTH THE TRUTH // ДЕЛО № 001</div>'
          '<h1>Хроники рода</h1>')
_INTRO_TAG = ('<button id="enter" type="button">',
              '<div class="ntag">В каждой семье есть <span>тёмная сторона.</span></div><button id="enter" type="button">')


def _ash(count=8):
    """Пепел: серые и белые хлопья падают медленно и покачиваются. Без random: страница собирается одинаково."""
    lefts = (6, 19, 31, 44, 57, 69, 82, 93)
    out = []
    for i in range(count):
        w = 4 + i * 5 % 4                       # 4..7 px
        out.append(
            '<i class="na%s%s" style="left:%d%%;width:%dpx;height:%dpx;--o:.%d;animation-duration:%ds;animation-delay:-%ds"></i>'
            % (" g" if i % 3 == 1 else "", " b" if i % 2 else "", lefts[i % len(lefts)], w, w + 1 + i % 2,
               4 + i * 3 % 4, 28 + i * 7 % 17, i * 5 % 31))
    return "".join(out)


def _sparks(count=4):
    """Красные искры: тлеют, поднимаются снизу и гаснут; единственный цветной акцент фона."""
    lefts = (14, 38, 63, 87)
    out = []
    for i in range(count):
        w = 4 + i % 2                           # 4..5 px
        out.append(
            '<i class="ns" style="left:%d%%;width:%dpx;height:%dpx;--o:.%d;animation-duration:%ds;animation-delay:-%ds"></i>'
            % (lefts[i % len(lefts)], w, w, 7 + i % 3, 10 + i * 3 % 7, i * 4 % 13))
    return "".join(out)


def _bg():
    """Один контейнер: растр, виньетка и 12 частиц (8 пепла и 4 искры). Стоит перед #wrap, поэтому ниже схемы."""
    return '<div id="nbg" aria-hidden="true"><div class="nbgr"></div><div class="nvig"></div><div class="nfx">%s%s</div></div>\n' % (
        _ash(), _sparks())


# в скрытой вкладке частицы и растр ставятся на паузу (класс nhid), как и по кнопке «✦» (body.still)
_BG_JS = ("<script>(function(){var b=document.body,d=document;"
          "function f(){b.classList.toggle('nhid',!!d.hidden)}"
          "d.addEventListener('visibilitychange',f);f();})();</script>\n")


def _stamp(cls, word, cx, cy, angle):
    """Печать на карточке: рамка в рамке и слово. Скрыта, пока карточку не выбрали (CSS показывает по .sel)."""
    w = 14 + 10.4 * len(word)
    return ('<g class="nst %s" transform="translate(%.1f %.1f) rotate(%s)"><g class="nsi">'
            '<rect x="%.1f" y="-12" width="%.1f" height="24"/><rect x="%.1f" y="-9" width="%.1f" height="18"/>'
            '<text x="0" y="4.6" textLength="%.1f" lengthAdjust="spacingAndGlyphs">%s</text></g></g>'
            % (cls, cx, cy, angle, -w / 2, w, -w / 2 + 3, w - 6, w - 18, word))


def _tab(match):
    """Красный уголок на карточке (слева сверху, там пусто: аватар и значки — справа и ниже)
    и две скрытые печати («УЧАСТНИК» и «ЖЕРТВА»): они поверх остального, в конце группы карточки."""
    x, y, w, h = (float(match.group(i)) for i in (2, 3, 4, 5))
    out = match.group(1) + '<path class="nf" d="M%.1f %.1fh15l-15 15z"/>' % (x, y)
    if match.group(6):
        cy = y + h - 20
        out += (match.group(6)
                + _stamp("nsp", "УЧАСТНИК", x + w - (14 + 10.4 * 8) / 2 - 12, cy, -7)
                + _stamp("nsv", "ЖЕРТВА", x + w - (14 + 10.4 * 6) / 2 - 12, cy, 6))
    return out


def apply(page):
    """Добавляет оформление в готовую страницу (и самодостаточную, и для хостинга)."""
    for old, new in _HELP:
        page = page.replace(old, new)
    page = _CARD.sub(_tab, page)
    page = _LAMP.sub(r'<text class="gt lamp"\1', page, 1)            # моргает лампа над старшим поколением
    if "gt lamp" not in page:                                         # нет «старшего»: первая подпись любого поколения
        page = page.replace('<text class="gt"', '<text class="gt lamp"', 1)
    page = _HEARTS.sub(r'<g class="hb">\1</g>', page)                # сердце с «!» в группе: его можно пульсировать
    page = page.replace(*_INTRO, 1).replace(*_INTRO_TAG, 1)
    page = page.replace('content="#11151b"', 'content="#111111"', 1)
    page = page.replace("</head>", "<style>%s</style></head>" % CSS, 1)
    # слой фона стоит перед #wrap в разметке (z-index:0): растр и частицы идут за схемой, карточки остаются читаемыми
    page = page.replace('<div id="wrap">', _bg() + '<div id="wrap">', 1)
    return page.replace("</body>", _BG_JS + "</body>", 1)
