"""Новогоднее оформление поверх основной страницы древа (тема 1).

Раскладка, карточки и кнопки остаются прежними: меняются цвета, добавляются
гирлянды, снег и сани Санты за древом. Кнопка «✦» (body.still) выключает движение.
"""

import base64
import functools
import hashlib
import json
import re

MUSIC_FILE = "santa_claus.mp3"
SLEIGH_FILE = "sleigh.mp3"      # звук по нажатию на сани


@functools.lru_cache(maxsize=6)
def _encode(path, mtime, size, base):
    data = open(path, "rb").read()
    name = path.rsplit("/", 1)[-1]
    if base:
        return "%s/assets/%s?v=%s" % (str(base).rstrip("/"), name, hashlib.md5(data).hexdigest()[:8])
    return "data:audio/mpeg;base64," + base64.b64encode(data).decode("ascii")


def _url(assets, name, base=None):
    """Адрес звука: ссылка для хостинга или data: для файла. Нет файла — пусто.
    Результат кешируется по mtime/размеру файла: страница собирается заново для каждого чата."""
    try:
        path = assets / name
        st = path.stat()
        return _encode(str(path).replace("\\", "/"), st.st_mtime_ns, st.st_size, base)
    except OSError:
        return ""


def version():
    """Короткий хеш кода темы: правки xmas.py меняют отпечаток, и опубликованные страницы перезаливаются."""
    try:
        with open(__file__, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()[:8]
    except OSError:
        return ""


def music(assets, base=None):
    """Адрес новогодней музыки. Нет файла — пусто."""
    return _url(assets, MUSIC_FILE, base)


def sleigh_sound(assets, base=None):
    """Адрес звука саней Санты. Нет файла — пусто."""
    return _url(assets, SLEIGH_FILE, base)


CSS = """
:root:root{--bg:#0c2118;--panel:#143325;--panel2:#1b4030;--line:#9c4a4a;--text:#fdf6ec;--muted:#b9d3c1;--gold:#e5bd68;--gold2:#ffe2a0}
html body{background:radial-gradient(ellipse at 50% 0%,#3a1c22 0,#123022 45%,#0a1b13 100%)}
html body :is(.brand,.tools,.search,.zoom,.mm,.flt,.legend,.info,.sheet .box,.ovb,#res,#tlBar){background:rgba(20,51,37,0.96);border-color:#a94650;color:var(--text)}
html body :is(.zoom,.tools) button{color:var(--gold2)}
html body .zg{border-bottom-color:#3f7d5a}
html body #res{background:#143325}
html body :is(.sigil,.introSigil){background:#8f2430;color:var(--gold2);border-color:var(--gold)}
html body :is(.stat,.chip,.chain,.info .k1,.info .k2,#tlBar button,#pickQ){background:#1f4a36;border-color:#3f7d5a;color:var(--text)}
html body :is(.tools .active,.zoom .active,.flt button.active,.chip.on,.go,.sheet .cl,#enter,#bn,.badge:not(.bad,.blue,.green)){background:#8f2430;border-color:var(--gold);color:#fff1cc}
html body .flt button{color:#e4f2e8}
html body .flt button.active{color:#fff}
html body :is(.close,.search input::placeholder){color:#e7b9bd}
html body #intro{background:radial-gradient(ellipse at 50% 0%,#5a1f29 0,#123022 50%,#0a1b13 100%)}
#wrap .gen{fill:rgba(255,255,255,0.02);stroke:rgba(63,125,90,0.33)}
#wrap .gt{fill:#e9c9a0}
#wrap .e:where(:not(.hl,.ad)) polyline{stroke:#5b9c74}
#wrap .p:where(:not(.sel,.hl,.rb,.rm,[data-v="1"]))>.card{stroke:#a94650;stroke-width:1.8}
#wrap .p:nth-of-type(even):where(:not(.sel,.hl,.rb,.rm,[data-v="1"]))>.card{stroke:#438a60}
#wrap #cardFill stop:first-child{stop-color:#214532}
#wrap #cardFill stop:last-child{stop-color:#15301f}
#wrap .fl{stroke:#ffe2a0}
#wrap .m .fl{stroke:#ffb3ba}
#wrap .m[data-i="1"] .fl{stroke:#ff5a5f}
#wrap .e.ad .fl{stroke:#b9f0cd}
#wrap .rs.b rect{fill:#1c4a33;stroke:#b6f5c4}
#wrap .rs.b text{fill:#b6f5c4}
#wrap .rs.n rect{fill:#2c4338;stroke:#fff}
#wrap .rs.n text{fill:#fff}
#wrap .p.rb:where(:not([data-v="1"]))>.card{stroke:#b6f5c4}
#wrap .p.rm:where(:not([data-v="1"]))>.card{stroke:#fff}
html body :is(.flt [data-f="b"],.chip.kb,.info span.k1){color:#b6f5c4;border-color:#b6f5c4}
html body :is(.flt [data-f="n"],.chip.kn,.info span.k2){color:#fff;border-color:#fff}
html body .flt button:is([data-f="b"],[data-f="n"]){border-color:transparent}
html body .flt button.active[data-f="b"]{color:#b6f5c4}
html body .row.fam:has(.chip.kb)>b{color:#b6f5c4}
html body .row.fam:has(.chip.kn)>b{color:#fff}
#wrap .xg{pointer-events:none}
#wrap .xb.xd{fill-opacity:.55}
#wrap .live .p{animation:xin .9s cubic-bezier(.2,1.4,.4,1) backwards}
@keyframes xin{from{opacity:0;transform:translateY(-22px)}}
html body .info.open{animation:xpop .45s ease-out}
@keyframes xpop{from{opacity:0;scale:.92}}
html body :is(.brand,.tools,.search){animation:xdown .7s ease-out backwards}
@keyframes xdown{from{opacity:0;transform:translate3d(0,-18px,0)}}
#xsky{position:fixed;inset:0;z-index:0;contain:layout paint;pointer-events:none;overflow:hidden}
.xf{position:absolute;top:-24px;font-style:normal;font-weight:400;color:#e8f3ff;animation:xfall linear infinite}
@keyframes xfall{25%{transform:translate3d(22px,27vh,0) rotate(90deg)}50%{transform:translate3d(-14px,54vh,0) rotate(180deg)}75%{transform:translate3d(18px,81vh,0) rotate(270deg)}100%{transform:translate3d(0,110vh,0) rotate(360deg)}}
.xp{position:absolute;top:-34px;opacity:.6;animation:xdrop linear infinite}
@keyframes xdrop{25%{transform:translate3d(18px,27vh,0) rotate(40deg)}50%{transform:translate3d(-12px,54vh,0) rotate(-35deg)}75%{transform:translate3d(16px,81vh,0) rotate(30deg)}100%{transform:translate3d(0,112vh,0) rotate(80deg)}}
#xsl{position:absolute;top:24%;left:0;width:min(150px,34vw);animation:xfly 24s linear infinite}
@keyframes xfly{0%{transform:translate3d(-170px,60px,0) rotate(-9deg)}18%{transform:translate3d(28vw,-8px,0) rotate(-3deg)}32%{transform:translate3d(55vw,6px,0) rotate(4deg)}50%,100%{transform:translate3d(calc(100vw + 20px),-70px,0) rotate(-12deg)}}
#wrap .fl.xoff{animation-play-state:paused}
body.xclk #wrap .fl{animation-play-state:paused}
#wrap .shn.xoff{display:none}
body.still .xf,body.still .xp,body.still #xsl{display:none}
body.still #wrap .live .p,body.still .info.open,body.still :is(.brand,.tools,.search){animation:none}
body.still #wrap .xb.xd{fill-opacity:1}
@media(prefers-reduced-motion:reduce){.xf,.xp,#xsl{display:none}html body *,#wrap .live .p{animation:none!important}#wrap .xb.xd{fill-opacity:1}}
"""

# олень рисуется один раз и повторяется
_SLEIGH = (
    '<svg id="xsl" viewBox="0 0 330 90" aria-hidden="true">'
    '<g id="xdeer" fill="#b9814f"><ellipse cx="205" cy="52" rx="20" ry="11"/>'
    '<path d="M216 48l9-20 13 3-2 8-9 1-3 13z"/>'
    '<path d="M228 28l-6-14m3 7l-8-3m13 10l5-15m-3 8l8-4" stroke="#e8c170" stroke-width="2.5" fill="none"/>'
    '<path d="M192 58l-10 18m18-15l-3 18m17-19l8 17m-2-20l15 12" stroke="#b9814f" stroke-width="3.5" fill="none"/></g>'
    '<use href="#xdeer" x="68" y="-6"/><circle cx="306" cy="26" r="3.5" fill="#ff3b4f"/>'
    '<path d="M95 48Q150 66 190 50L260 45" stroke="#e8c170" stroke-width="1.5" fill="none"/>'
    '<circle cx="34" cy="38" r="16" fill="#2f8f55"/>'
    '<path d="M54 55q0-27 14-27t15 27z" fill="#d6303f"/><circle cx="69" cy="24" r="9" fill="#f2c2a0"/>'
    '<path d="M60 26q9 22 18 0z" fill="#fff"/><path d="M60 20q8-18 24-6l-6 7z" fill="#d6303f"/>'
    '<circle cx="85" cy="15" r="4" fill="#fff"/>'
    '<path d="M12 34q10 24 30 18h42l14-14q4 36-24 36H40Q8 70 12 34z" fill="#c4232f"/>'
    '<path d="M14 82h72q18 0 18-16M32 73v9m40-9v9" stroke="#e8c170" stroke-width="4" fill="none"/></svg>'
)


# цвета бликов на карточках: те же три градиента основной темы (золото, голубой, розовый), но в новогодних тонах
_SHEEN = re.compile(r'<linearGradient id="shn[ABC]".*?</linearGradient>', re.S)
_SHEEN_COLORS = {"#f0d49a": "#ffe2a0", "#8fd0ed": "#7fe0a4", "#eaa9bf": "#ff8f9a"}


def _sheen(match):
    return re.sub(r"#[0-9a-fA-F]{6}", lambda c: _SHEEN_COLORS.get(c.group(0).lower(), c.group(0)), match.group(0))


BULBS = ("#ff5a5f", "#ffc94d", "#58d68d", "#4db8ff", "#c58bff", "#ff8fc7")
_BAND = re.compile(r'<rect class="gen" x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)" height="[\d.]+" rx="18"/>')


def _garland(match):
    """Гирлянда по верхнему краю полосы поколения: внутри древа, кнопки не закрывает."""
    x, y, w = map(float, match.groups())
    count = max(1, int((w - 36) // 90))
    step = (w - 36) / count
    wire = "M%.1f %.1f" % (x + 18, y) + ("q%.1f 16 %.1f 0" % (step / 2, step)) * count
    groups = [[], [], []]        # мигают три группы, а не каждая лампочка: так страница не тормозит
    for i in range(count * 2):
        left = x + 18 + step * (i // 2) + step * (0.3 if i % 2 == 0 else 0.7)
        groups[i % 3].append('<circle cx="%.1f" cy="%.1f" r="4.5" fill="%s"/>' % (left, y + 11, BULBS[i % len(BULBS)]))
    bulbs = "".join('<g class="xb xb%d">%s</g>' % (n, "".join(g)) for n, g in enumerate(groups))
    return '%s<g class="xg"><path d="%s" fill="none" stroke="#3f7d5a" stroke-width="2"/>%s</g>' % (
        match.group(0), wire, bulbs)


def _flakes(count=20):
    # без random: страница должна собираться одинаково, иначе сайт перезаливается зря
    return "".join(
        '<i class="xf" style="left:%d%%;font-size:%dpx;opacity:.%d;animation-duration:%ds;'
        'animation-delay:-%ds">&#10053;</i>'
        % (i * 37 % 100, 8 + i * 7 % 11, 3 + i % 5, 13 + i * 11 % 12, i * 13 % 23)
        for i in range(count))


GIFTS = ("#d6303f", "#2f8f55", "#4db8ff", "#c58bff", "#ffb347", "#ff8fc7")
_ROPE = 'd="M8 21.8V9.5a4.5 4.5 0 0 1 9 0" fill="none" stroke-width="4.2"'
_PROP_DEFS = (
    '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>'
    '<symbol id="xhat" viewBox="0 0 32 28"><path d="M4 21Q5 6 18 4Q27 3 28.5 13L29 21Z" fill="#d6303f" '
    'stroke="#7a1222" stroke-width="1.1" stroke-linejoin="round"/>'
    '<rect x="2" y="19" width="29" height="7" rx="3.5" fill="#fff3d6" stroke="#7a1222" stroke-width="1.1"/>'
    '<circle cx="28.5" cy="13.5" r="3.8" fill="#fff3d6" stroke="#7a1222" stroke-width="1.1"/></symbol>'
    '<symbol id="xgift" viewBox="0 0 24 24"><rect x="3" y="10" width="18" height="12" rx="1.5" fill="currentColor"/>'
    '<rect x="2" y="7" width="20" height="4.5" rx="1.2" fill="currentColor"/>'
    '<rect x="2" y="10.5" width="20" height="1" fill="#000" opacity=".18"/>'
    '<rect x="10.5" y="7" width="3" height="15" fill="#ffe2a0"/>'
    '<path d="M12 7C7 0 3 5 8.5 7M12 7C17 0 21 5 15.5 7" fill="none" stroke="#ffe2a0" stroke-width="1.8" stroke-linecap="round"/></symbol>'
    '<symbol id="xcane" viewBox="0 0 24 24"><path %s stroke="#fff" stroke-linecap="round"/>'
    '<path %s stroke="#d6303f" stroke-dasharray="3 3.1"/></symbol></defs></svg>' % (_ROPE, _ROPE)
)


def _props(count=12):
    """Подарки и леденцы-трости падают медленно: по одному слою на штуку, без скриптов и без random."""
    out = []
    for i in range(count):
        gift = i % 2 == 0
        size = 18 + i * 5 % 9
        out.append(
            '<svg class="xp" viewBox="0 0 24 24" style="left:%d%%;width:%dpx;height:%dpx;color:%s;'
            'animation-duration:%ds;animation-delay:-%ds"><use href="#%s"/></svg>'
            % ((i * 29 + 7) % 94, size, size, GIFTS[i // 2 % len(GIFTS)], 17 + i * 5 % 11, i * 7 % 23,
               "xgift" if gift else "xcane"))
    return "".join(out)


# Гирлянды мигают ступеньками (лампочка либо ярче, либо тусклее) раз в 2,25 с: три группы с разным сдвигом.
# Раньше это была CSS-анимация fill-opacity с бесконечным повтором: такую браузер считает на главном потоке
# и ради неё гонит кадры 60 раз в секунду, пересчитывая стили сотен лампочек, даже когда на экране ничего не
# меняется. Теперь класс xd переключает таймер раз в 0,75 с (все смены попадают на кратные 0,75 с): вид тот же,
# страница в покое спит. На паузе, в фоне и в режиме «✦» таймер ничего не делает.
_BLINK_JS = (
    "var bl=d.querySelectorAll('#wrap .xb'),B0=performance.now(),"
    "bk=function(){if(d.hidden||b.classList.contains('still'))return;var s=(performance.now()-B0)/1e3;"
    "for(var i=0;i<bl.length;i++){var c=bl[i].classList;"
    "c.toggle('xd',(s+(c.contains('xb1')?1.5:c.contains('xb2')?3:0))%4.5>=2.25)}};"
    "if(bl.length){bk();setInterval(bk,750)}"
)

# Блики вне экрана не рисуются: IntersectionObserver ставит им класс xoff, пока они за краем. «Сок» по веткам
# (.fl) уже наблюдает основной скрипт страницы (buildFx), второй наблюдатель за ним только удваивал работу.
_VIS_JS = (
    "var d=document,b=d.body,io=window.IntersectionObserver&&new IntersectionObserver(function(l){"
    "l.forEach(function(e){e.target.classList.toggle('xoff',!e.isIntersecting)})},{rootMargin:'60px'}),"
    "ob=function(n){if(!io||n.nodeType!==1)return;if(n.matches('.shn'))io.observe(n);"
    "n.querySelectorAll('.shn').forEach(function(x){io.observe(x)})},w=d.getElementById('wrap');"
    "if(io&&w){ob(w);new MutationObserver(function(m){m.forEach(function(r){r.addedNodes.forEach(ob)})})"
    ".observe(w,{childList:true,subtree:true})}"
)

# «Сок» по веткам и блики на карточках двигает один общий счётчик вместо сотни анимаций, которые браузер
# пересчитывает на каждом кадре. Скорость и фазы те же, вид прежний: оба эффекта медленные.
# Счётчик не крутится вхолостую: следующий шаг ставится таймером, а сам шаг выполняется в кадре отрисовки
# (requestAnimationFrame), поэтому обновление и отрисовка делят один кадр и между шагами страница спит.
# Частота подстраивается под телефон: цена кадра шага замеряется (MessageChannel срабатывает после отрисовки),
# и пауза выбирается так, чтобы декор занимал не больше ~40% времени: на быстром устройстве это 30 кадров/с,
# на слабом реже, но страница остаётся отзывчивой. Пока палец на экране (жест), шаги ещё реже.
# Не обновляется то, что стоит на месте: «сок» до своей задержки и в паузе после прохода, блики, пока полоса
# не на карточках. Список анимаций кешируется: getAnimations перечисляет все анимации страницы и сбрасывает стили.
_CLOCK_JS = (
    "var cv=w&&w.querySelector('svg');"
    "if(cv&&cv.getAnimations&&cv.setCurrentTime&&cv.getCurrentTime&&window.requestAnimationFrame&&window.MessageChannel){"
    "var T0=0,S0=0,ci=0,rq=0,tm=0,L=null,lc='',lt=0,ls=-9e3,cs=0,fp=0,mc=new MessageChannel(),"
    "G=[].map.call(cv.querySelectorAll('linearGradient[id^=\"shn\"] animateTransform'),function(a){"
    "return[parseFloat(a.getAttribute('begin'))||0,parseFloat(a.getAttribute('dur'))||0]}).filter(function(g){return g[1]>0}),"
    "vis=function(S){return!G.length||G.some(function(g){if(S<g[0])return 0;var p=(S-g[0])%g[1]/g[1];return p>.06&&p<.43})},"
    "sap=function(now){if(L&&lc===b.className&&now-lt<4e3)return L;"
    "L=cv.getAnimations({subtree:true}).filter(function(a){return a.animationName==='sap'&&a.effect}).map(function(a){"
    "var c=a.effect.getComputedTiming();return{a:a,e:a.effect.target,dl:c.delay,du:c.duration,r:-1}});lc=b.className;lt=now;return L},"
    "off=function(){return d.hidden||b.classList.contains('still')},"
    "nx=function(w){tm=setTimeout(function(){tm=0;rq=requestAnimationFrame(tk)},w)},"
    "tk=function(now){rq=0;if(off())return;var p0=performance.now(),t=now-T0,S=S0+t/1000;"
    "if(vis(S)||p0-ls>1e3){ls=p0;try{if(!cv.animationsPaused())cv.pauseAnimations();cv.setCurrentTime(S)}catch(x){}}"
    "sap(now).forEach(function(o){if(!o.du||o.e.classList.contains('xoff'))return;"
    "var z=t<o.dl?1:(t-o.dl)%o.du/o.du>=.6?2:0;if(z&&o.r===z)return;o.r=z;o.a.currentTime=t});"
    "mc.port2.postMessage(p0)},"
    "st=function(){if(ci&&!rq&&!tm&&!off())nx(0)},"
    "go=function(){if(ci||!cv.classList.contains('live'))return;ci=1;T0=performance.now();S0=cv.getCurrentTime();"
    "b.classList.add('xclk');try{cv.pauseAnimations()}catch(x){}st()};"
    "mc.port1.onmessage=function(e){var c=performance.now()-e.data;cs=cs?cs*.7+c*.3:c;"
    "if(!off())nx(Math.max(0,Math.max(fp?90:0,Math.min(250,Math.max(33,cs/.4)))-c))};"
    "new MutationObserver(go).observe(cv,{attributes:true,attributeFilter:['class']});"
    "new MutationObserver(st).observe(b,{attributes:true,attributeFilter:['class']});"
    "d.addEventListener('visibilitychange',st);"
    "d.addEventListener('pointerdown',function(){fp=1},{capture:true,passive:true});"
    "['pointerup','pointercancel'].forEach(function(n){d.addEventListener(n,function(){fp=0},{capture:true,passive:true})});go()}"
)


CSS += """
.xh,.xa{pointer-events:none;filter:drop-shadow(0 1px 1.5px rgba(0,0,0,.6))}
.xa{display:none}
.xa.on{display:inline;animation:xantl .35s ease-out}
@keyframes xantl{from{opacity:0;scale:.3}}
.xh.off{animation:xhdrop .9s ease-in forwards}
@keyframes xhdrop{to{translate:14px 70px;rotate:50deg;opacity:0}}
#xsky .xbm{position:absolute;margin-left:-13px;animation:xbomb .9s cubic-bezier(.45,0,.9,.6) forwards}
@keyframes xbomb{from{transform:translate3d(0,0,0) rotate(-25deg)}to{transform:translate3d(0,var(--d),0) rotate(12deg)}}
#xsky .xbx{position:absolute;width:0;height:0}
#xsky .xbx>*{position:absolute;pointer-events:none}
.xfl{left:-130px;top:-130px;width:260px;height:260px;border-radius:50%;background:radial-gradient(#fff 0,#ffd36b 30%,rgba(255,120,30,0) 68%);animation:xflash .8s ease-out both}
@keyframes xflash{0%{opacity:0;transform:scale(.1)}20%{opacity:1}100%{opacity:0;transform:scale(1.7)}}
.xsw{left:-110px;top:-22px;width:220px;height:44px;border-radius:50%;border:3px solid rgba(255,233,176,.75);animation:xwave 1.4s ease-out both}
@keyframes xwave{from{opacity:.9;transform:scale(.1)}to{opacity:0;transform:scale(2.4)}}
.xst{left:-14px;top:-80px;width:28px;height:80px;border-radius:14px 14px 0 0;background:linear-gradient(#e8742a,#6b4b3a);transform-origin:50% 100%;animation:xstalk 2.6s ease-out both}
@keyframes xstalk{0%{transform:scale(1,0);opacity:1}35%{transform:scale(1,1);opacity:1}100%{transform:scale(1.15,1);opacity:0}}
.xcp{left:-55px;top:-150px;width:110px;height:76px;border-radius:50%;background:radial-gradient(circle at 50% 65%,#ffd27a 0,#e8742a 42%,#5a4540 80%);transform-origin:50% 100%;animation:xcap 2.8s ease-out both}
@keyframes xcap{0%{transform:translate3d(0,80px,0) scale(.1);opacity:1}35%{transform:translate3d(0,0,0) scale(1);opacity:1}100%{transform:translate3d(0,-12px,0) scale(1.3);opacity:0}}
.xbah{left:-60px;top:-215px;width:120px;text-align:center;font:900 30px sans-serif;color:#ffe9b0;text-shadow:2px 2px 0 #b3261e;animation:xbah 1.6s ease-out both}
@keyframes xbah{0%{opacity:0;transform:scale(.3)}20%{opacity:1;transform:scale(1.25)}100%{opacity:0;transform:scale(1)}}
body.still .xbm,body.still .xbx{display:none}
#xfx .xrf{position:absolute;width:76px;height:20px;pointer-events:none;transform-origin:16px 8px;opacity:0}
#xfx .xmf{position:absolute;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;background:radial-gradient(#fff 0,#ffd36b 35%,rgba(255,120,30,0) 70%);pointer-events:none;opacity:0}
#xfx .xtr{position:absolute;width:26px;height:3px;border-radius:2px;background:linear-gradient(90deg,rgba(255,244,170,0),#fff6c4);pointer-events:none}
body.still #xfx{display:none}
"""

_BOMB = ('<svg viewBox="0 0 24 44" width="26" height="44"><path d="M4 28L0 38h6zM20 28l4 10h-6z" fill="#d6303f"/>'
         '<path d="M12 2c6 5 8 14 8 22 0 5-3 9-8 9s-8-4-8-9C4 16 6 7 12 2z" fill="#3a3f47"/>'
         '<rect x="9" y="33" width="6" height="9" fill="#d6303f"/><circle cx="12" cy="20" r="5" fill="#ffd23f"/>'
         '<circle cx="12" cy="20" r="1.6" fill="#222"/></svg>')

_FUN_JS = r"""
var s=d.getElementById('xsl'),sk=d.getElementById('xsky'),x0=0,y0=0,busy=0,BOMB=__BOMB__,tp=0,tl=0,rf=0,bn=null,bo=null,bt=0,fx=null,NS='http://www.w3.org/2000/svg',
RIFLE='<svg viewBox="0 0 76 20" width="76" height="20"><path d="M1 9l13-3 3 8-4 5-9-2z" fill="#8a5a2b" stroke="#4a2c12" stroke-width="1"/><rect x="14" y="6" width="52" height="4.6" rx="1" fill="#4b525a" stroke="#22262b" stroke-width=".8"/><rect x="20" y="10.4" width="24" height="3.4" rx="1" fill="#8a5a2b"/><rect x="26" y="2.4" width="17" height="3" rx="1.5" fill="#22262b"/><rect x="64" y="5.2" width="11" height="6" rx="1" fill="#2c3036"/></svg>';
d.addEventListener('pointerdown',function(e){x0=e.clientX;y0=e.clientY},true);
function fxe(c,h){if(!fx){fx=d.createElement('div');fx.id='xfx';fx.style.cssText='position:fixed;top:0;left:0;right:0;bottom:0;z-index:3;pointer-events:none';b.appendChild(fx)}
var n=d.createElement('div');n.className=c;if(h)n.innerHTML=h;fx.appendChild(n);return n}
function pickCard(){var ok=function(g){if(g.getAttribute('data-xk'))return 0;var r=g.getBoundingClientRect();return r.width>8&&r.left>0&&r.right<innerWidth&&r.top>70&&r.bottom<innerHeight-30},
me=d.querySelector('#wrap .p.me:not(.gone)');if(me&&ok(me))return me;
var l=[].filter.call(d.querySelectorAll('#wrap .p:not(.gone)'),ok);return l.length?l[Math.floor(Math.random()*l.length)]:null}
function mkNail(g,cx,cy,k){var n=d.createElementNS(NS,'g');n.setAttribute('class','xnl');
n.innerHTML='<ellipse cx="'+(cx+1.5*k)+'" cy="'+(cy+3*k)+'" rx="'+7*k+'" ry="'+3*k+'" fill="#000" opacity=".35"/><circle cx="'+cx+'" cy="'+cy+'" r="'+7*k+'" fill="#9aa3ad" stroke="#3b4148" stroke-width="'+1.5*k+'"/><circle cx="'+(cx-2*k)+'" cy="'+(cy-2*k)+'" r="'+2.4*k+'" fill="#f1f5f9"/>';
n.style.transformBox='fill-box';n.style.transformOrigin='center';n.style.visibility='hidden';g.appendChild(n);return n}
function rifle(r){
if(rf)return;var g=pickCard();if(!g)return;
rf=1;clearTimeout(bt);if(bn){bn.remove();bn=null}if(bo){bo.remove();bo=null}busy=0;
s.style.animationPlayState='paused';
var c=g.querySelector('.card'),x=+c.getAttribute('x'),y=+c.getAttribute('y'),w=+c.getAttribute('width'),k=Math.max(1,Math.min(3.4,5/(7*(g.getBoundingClientRect().width/w||1)))),px=x+22*k,py=y+11*k,
nl=mkNail(g,px,py,k),nr=mkNail(g,x+w-22*k,py,k);
[nl,nr].forEach(function(n){n.animate([{transform:'scale(0)'},{transform:'scale(1.5)',offset:.6},{transform:'scale(1)'}],{duration:260,easing:'ease-out'})});
var hx=r.left+r.width*.27,hy=r.top+r.height*.42,nb=nr.getBoundingClientRect(),tx=nb.left+nb.width/2,ty=nb.top+nb.height/2,
a=Math.atan2(ty-hy,tx-hx),dg=a*180/Math.PI,fl=Math.cos(a)<0?' scale(1,-1)':'',base='rotate('+dg+'deg)'+fl,
gun=fxe('xrf',RIFLE);gun.style.cssText='left:'+(hx-16)+'px;top:'+(hy-8)+'px';
gun.animate([{opacity:0,transform:base+' translate(-20px,4px) scale(.3)'},{opacity:1,transform:base}],{duration:300,easing:'ease-out',fill:'forwards'});
setTimeout(function(){
var mx=hx+58*Math.cos(a),my=hy+58*Math.sin(a),mf=fxe('xmf'),tr=fxe('xtr'),T=Math.max(90,Math.min(260,Math.hypot(tx-mx,ty-my)*.6));
mf.style.cssText='left:'+mx+'px;top:'+my+'px';
mf.animate([{opacity:1,transform:'scale(.5)'},{opacity:0,transform:'scale(1.6)'}],{duration:180,easing:'ease-out',fill:'forwards'});
gun.animate([{transform:base},{transform:base+' translate(-7px,0)',offset:.25},{transform:base}],{duration:260});
if(typeof snd=='function')snd();
tr.style.cssText='left:'+(mx-26)+'px;top:'+(my-1.5)+'px;transform-origin:100% 50%';
tr.animate([{transform:'translate(0,0) rotate('+dg+'deg)'},{transform:'translate('+(tx-mx)+'px,'+(ty-my)+'px) rotate('+dg+'deg)'}],{duration:T,easing:'linear',fill:'forwards'});
setTimeout(function(){
tr.remove();mf.remove();
var sp=fxe('xmf');sp.style.cssText='left:'+tx+'px;top:'+ty+'px;width:24px;height:24px;margin:-12px 0 0 -12px';
sp.animate([{opacity:1,transform:'scale(.4)'},{opacity:0,transform:'scale(1.5)'}],{duration:200,easing:'ease-out',fill:'forwards'}).onfinish=function(){sp.remove()};
nr.animate([{transform:'translate(0,0) rotate(0deg)',opacity:1},{transform:'translate('+w*.25+'px,'+(-w*.5)+'px) rotate(720deg)',opacity:0}],{duration:650,easing:'ease-out',fill:'forwards'}).onfinish=function(){nr.remove()};
g.setAttribute('data-xk','1');g.style.transformBox='view-box';g.style.transformOrigin=px+'px '+py+'px';
var sw=g.animate([{transform:'rotate(0deg)',easing:'ease-in'},{transform:'rotate(106deg)',offset:.32,easing:'ease-in-out'},{transform:'rotate(80deg)',offset:.52,easing:'ease-in-out'},{transform:'rotate(96deg)',offset:.7,easing:'ease-in-out'},{transform:'rotate(87deg)',offset:.85,easing:'ease-in-out'},{transform:'rotate(90deg)'}],{duration:1700,fill:'forwards'});
sw.onfinish=function(){g.style.transform='rotate(90deg)';sw.cancel()}},T)},800);
setTimeout(function(){gun.animate([{opacity:1},{opacity:0}],{duration:240,fill:'forwards'}).onfinish=function(){gun.remove()};s.style.animationPlayState='';rf=0},2900)}
d.addEventListener('pointerup',function(e){var q=e.target;
if(!s||!sk||b.classList.contains('still')||!q.closest||!q.closest('#wrap')||q.closest('.p,.e,.m'))return;
if(Math.abs(e.clientX-x0)>8||Math.abs(e.clientY-y0)>8)return;
var r=s.getBoundingClientRect();
if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom){tp=0;return}
var t=Date.now();tp=t-tl<700?tp+1:1;tl=t;
if(tp>=3){tp=0;rifle(r);return}
if(busy||rf)return;
busy=1;if(typeof snd=='function')snd();var x=r.left+r.width*.32,y=r.top+r.height*.75,h=Math.max(80,Math.min(innerHeight*.5,380,innerHeight-y-110)),n=d.createElement('div');
n.className='xbm';n.style.cssText='left:'+x+'px;top:'+y+'px;--d:'+h+'px';n.innerHTML=BOMB;sk.appendChild(n);bn=n;
bt=setTimeout(function(){n.remove();bn=null;var o=d.createElement('div');o.className='xbx';o.style.cssText='left:'+x+'px;top:'+(y+h+44)+'px';
o.innerHTML='<i class="xfl"></i><i class="xsw"></i><i class="xst"></i><i class="xcp"></i><b class="xbah">БАХ!</b>';
sk.appendChild(o);bo=o;bt=setTimeout(function(){o.remove();bo=null;busy=0},3000)},900)},true);
var lt=0,lf=0,lx=0,ly=0;
d.addEventListener('pointerdown',function(e){lf=0;clearTimeout(lt);lt=0;var q=e.target,p=q.closest&&q.closest('.av,.avi,.avr,.avt')&&q.closest('.p');
if(!p||b.classList.contains('still'))return;lx=e.clientX;ly=e.clientY;
lt=setTimeout(function(){lt=0;var h=p.querySelector('.xh'),a=p.querySelector('.xa');if(!h||!a)return;lf=1;
var on=!a.classList.contains('on');a.classList.toggle('on',on);h.classList.toggle('off',on)},600)},true);
d.addEventListener('pointermove',function(e){if(lt&&(Math.abs(e.clientX-lx)>8||Math.abs(e.clientY-ly)>8)){clearTimeout(lt);lt=0}},true);
['pointerup','pointercancel'].forEach(function(t){d.addEventListener(t,function(){clearTimeout(lt);lt=0},true)});
d.addEventListener('click',function(e){if(lf){lf=0;e.stopPropagation();e.preventDefault()}},true);
d.addEventListener('contextmenu',function(e){if(lf)e.preventDefault()},true);
""".replace("__BOMB__", json.dumps(_BOMB))


def _script(url=""):
    """Скрипт темы: остановка бликов вне экрана, бомба с саней по нажатию, шапка/рога по долгому нажатию на аватарку.

    Сани летят за древом и сами нажатий не получают: по касанию пустого места проверяем, попало ли оно в сани.
    Если есть звук (url), он играет при нажатии на сани вместе с бомбой.
    """
    snd = ""
    if url:
        snd = ("var a;function snd(){try{if(!a)a=new Audio(%s);a.currentTime=0;var q=a.play();"
               "if(q&&q.catch)q.catch(function(){})}catch(x){}}" % json.dumps(url))
    return "<script>(function(){%s%s%s%s%s})();</script>\n" % (_VIS_JS, _BLINK_JS, _CLOCK_JS, snd, _FUN_JS)


# пояснения в справке: цвета подписей родства названы по-новому
_HELP = (("Кровные (золотые подписи)", "Кровные (светло-зелёные подписи)"),
         ("не кровные (голубые)", "не кровные (белые)"),
         ("золотой пунктир — кровные родственники, голубой точечный — родня по браку",
          "светло-зелёный пунктир — кровные родственники, белый точечный — родня по браку"))


# шары, шапки и снег на карточках, счётчик и подарок
_XCARD = re.compile(r'<rect class="card" x="([-\d.]+)" y="([-\d.]+)" width="([\d.]+)" height="[\d.]+" rx="13"/>')


def _caps(m):
    x, y, w = map(float, m.groups())
    k = w / 140.0
    def p(d):    # координаты в долях карточки: x растягивается по ширине
        n = iter(d.split())
        return " ".join(t if t.isalpha() else "%.1f,%.1f" % (x + float(t) * k, y + float(next(n))) for t in n)
    snow = p("M 3 11 C 1 3 7 -2 16 -2 C 24 -7 40 -7 50 -3 C 62 -6 76 -5 86 -2 C 100 -6 122 -5 131 -1 "
             "C 138 1 140 6 137 10 C 133 7 131 4 124 3 C 114 2 112 4 104 3 C 98 3 99 10 94 10 C 89 10 91 3 84 2 "
             "C 70 0 62 5 50 3 C 42 2 40 2 34 4 C 29 5 30 15 25 15 C 20 15 22 6 17 5 C 10 3 7 5 3 11 Z")
    return ('%s<g class="xg"><path d="%s" fill="#f7fbff" stroke="#b9d4ee" stroke-width=".8"/>'
            '</g>' % (m.group(0), snow))


# шапка Санты прямо на аватарке: ставится после кружка, чтобы лежать поверх фото
_XAV = re.compile(r'<text class="avt(?: ph)?" x="([-\d.]+)" y="([-\d.]+)">[^<]*</text>')


def _hat(m):
    import math
    cx, cy, r = float(m.group(1)), float(m.group(2)) - 5, 21.0
    a = math.radians(-100)
    px, py = cx + r * math.cos(a), cy + r * math.sin(a) + 1

    def horn(k):
        f = lambda dx, dy: "%.1f %.1f" % (cx + k * dx, cy + dy)
        return "M%s Q%s %s M%s L%s M%s L%s" % (f(8, -19), f(12, -28), f(15, -36), f(11.5, -26), f(18, -28),
                                               f(13.5, -31), f(13.5, -39))
    return ('%s<g class="xg xh"><use href="#xhat" width="32" height="28" '
            'transform="translate(%.1f %.1f) rotate(-12) scale(1.2) translate(-16.5 -22.5)"/></g>'
            '<g class="xg xa"><path d="%s %s" fill="none" stroke="#a8743a" stroke-width="2.6" '
            'stroke-linecap="round"/></g>' % (m.group(0), px, py, horn(-1), horn(1)))


def _balls():
    """Еловые ветки в верхних углах поверх шапки: шары мелкие, чтобы не закрывать кнопки.

    Каждый шар лежит в своём лёгком <svg> поверх ветки (тот же viewBox, тот же размер) и качается через
    CSS transform: такую анимацию браузер гонит на видеокарте, а вращение внутри SVG грузило бы процессор.
    """
    needles = "".join("M%d %.1fl%d 5M%d %.1fl%d -3" % (i, 2 + i * .04, 3 + i % 3, i, 2 + i * .04, 4)
                      for i in range(0, 130, 4))
    balls = ""
    for n, (cx, top, r, c) in enumerate(((52, 4, 4.5, "#d6303f"), (86, 5, 4, "#e5a93c"), (118, 6, 3.5, "#3f8fd0"))):
        cy = top + 2 + r
        balls += ('<svg class="xball" viewBox="0 0 140 20" style="transform-origin:%.3f%% %.3f%%;animation-delay:-%ds">'
                  '<rect x="%d" y="%d" width="4" height="2.5" rx="1" fill="#d9b45e"/>'
                  '<circle cx="%d" cy="%.1f" r="%s" fill="%s"/><circle cx="%d" cy="%.1f" r="%s" fill="url(#xshine)"/></svg>'
                  % (cx / 1.4, top * 5, n * 2, cx - 2, top, cx, cy, r, c, cx, cy, r))
    art = ('<path d="M-4 2Q70 3 136 8" stroke="#5a3a22" stroke-width="2" fill="none"/>'
           '<path d="%s" stroke="#2f7d4f" stroke-width="1.6" stroke-linecap="round" fill="none"/>' % needles)
    shine = ('<defs><radialGradient id="xshine" cx=".35" cy=".3" r=".75"><stop offset="0" stop-color="#fff" stop-opacity=".9"/>'
             '<stop offset=".25" stop-color="#fff" stop-opacity=".15"/><stop offset="1" stop-color="#000" stop-opacity=".45"/>'
             '</radialGradient></defs>')
    return "".join('<div class="xbranch %s"><svg viewBox="0 0 140 20">%s%s</svg>%s</div>'
                   % (side, shine if side == "l" else "", art, balls) for side in ("l", "r"))


_EXTRA = """<div id="xcount"></div>
<script>(function(){var d=document,c=d.getElementById('xcount');
function count(){var n=new Date(),m=n.getMonth(),day=n.getDate();
if(m==11&&day==31||m==0&&day==1){c.textContent='С Новым годом! 🎉';return}
var left=Math.round((Date.UTC(n.getFullYear()+1,0,1)-Date.UTC(n.getFullYear(),m,day))/864e5),a=left%10,h=left%100;
c.textContent='До Нового года '+left+' '+(a==1&&h!=11?'день':a>1&&a<5&&(h<12||h>14)?'дня':'дней')}
count();setInterval(count,60000);
})();</script>
"""


CSS += """
#xtop{position:fixed;left:0;right:0;top:env(safe-area-inset-top,0px);height:0;z-index:9;pointer-events:none}
.xbranch{position:absolute;top:0;width:min(178px,46vw)}
.xbranch>svg{display:block;width:100%}
.xbranch.l{left:0}
.xbranch.r{right:0;transform:scaleX(-1)}
.xbranch>.xball{position:absolute;left:0;top:0;animation:xsway 5s ease-in-out infinite alternate}
@keyframes xsway{from{transform:rotate(-4deg)}to{transform:rotate(4deg)}}
#xcount{position:fixed;top:17%;left:50%;translate:-50% 0;z-index:0;white-space:nowrap;pointer-events:none;color:#ffe2a0;background:#8f2430;border:1px solid #e5bd68;border-radius:20px;padding:6px 14px;font:600 14px sans-serif}
body.still .xball{animation:none}
@media(prefers-reduced-motion:reduce){.xball{animation:none!important}}
"""




def apply(page, sleigh_url=""):
    """Добавляет оформление в готовую страницу (и самодостаточную, и для хостинга)."""
    page = _BAND.sub(_garland, page)
    page = _XCARD.sub(_caps, page)
    page = _XAV.sub(_hat, page)
    page = _SHEEN.sub(_sheen, page)
    for old, new in _HELP:
        page = page.replace(old, new)
    sky = '<div id="xsky" aria-hidden="true">%s%s%s%s</div>\n' % (_flakes(), _PROP_DEFS, _props(), _SLEIGH)
    page = page.replace("</head>", "<style>%s</style></head>" % CSS, 1)
    # слой неба (z-index:0) стоит перед #wrap в разметке и под ним в наложении: снег, подарки и сани идут за карточками
    page = page.replace('<div id="wrap">', sky + '<div id="wrap">', 1)
    top = '<div id="xtop" aria-hidden="true">%s</div>\n' % _balls()
    return page.replace("</body>", top + _EXTRA + _script(sleigh_url) + "</body>", 1)
