# -*- coding: utf-8 -*-
"""Интерактивное обучение на странице древа: смайлик-проводник и рука, которая показывает, куда нажать.

Что делает
  • Проходит по всем разделам страницы: поиск, карточка и досье, пол, связь между людьми, фильтр, «⌂» (всё древо),
    масштаб и поколения (правая панель), миникарта, «Моя семья» (её нет на странице своей династии), лента и ползунок
    времени (тоже в правой панели), легенда, эффекты, звук, картинка, помощь.
  • Шаги с заданием ждут, пока человек сам нажмёт на нужное, и идут дальше сами; у любого шага есть «Дальше»,
    а у всего обучения «Пропустить». Шаги, которых на этой странице нет (например, ленты без событий),
    пропускаются сами.
  • Запускается сам при каждом входе, пока человек не прошёл его до конца (запоминается в браузере; «Пропустить» откладывает до следующего открытия) и в любой момент кнопкой «Пройти обучение»
    в окне «Как пользоваться».

Почему это не нагружает телефон
  • Ничего не создаётся, пока обучение не запущено: DOM, картинки и слушатели появляются при старте и убираются
    при выходе. До этого на странице лежит только текст скрипта.
  • Нет requestAnimationFrame, setInterval, canvas, фильтров, размытия и will-change. Движение — короткие CSS-анимации
    только через transform, translate, scale и opacity: покачивание смайлика, «тычок» рукой, плавный переезд руки,
    кружок под пальцем, всплытие подсказки, подскок смайлика на выполненном шаге, конфетти
    в конце (36 деталей на 2,7 секунды). Листает досье браузер (scrollTo с behavior:'smooth' только там, где листает само обучение;
    обычные присвоения pan.scrollTop на странице остаются мгновенными), скрипт только задаёт цель.
    При prefers-reduced-motion и в режиме «эффекты выключены» всё это отключается, а прокрутка мгновенная.
  • Положение руки считается один раз на шаг (и ещё раз после анимации панели) и при смене размера окна.
  • Затемнения экрана нет, но касания вне подсказки и нужной кнопки блокируются (window-capture), а у шага с заданием
    нет «Дальше»: его нужно выполнить. Нажатие на сани и пустое место схемы обучение больше не сбивает.
    Окна (выбор себя, пол, лента) открываются сами и работают как обычно. «Пропустить» убирается ALLOW_SKIP=false.
  • Картинки — две PNG на 3 и 7 КБ (tree_site/assets/tour_emoji.png, tour_hand.png), вшитые в скрипт.
"""

import base64
import json
from pathlib import Path

ASSETS = Path(__file__).with_name("assets")

# «кончик пальца» на tour_hand.png (180×174), показывается в половину: 90×87
HAND_TIP = (89.5, 12.5)
HAND_SIZE = (90, 87)


# Короткие реплики смайлика (tree_site/assets/tour_say_1..5.mp3, ~140 КБ всего): играют случайно
SAY_FILES = tuple("tour_say_%d.mp3" % i for i in range(1, 6))


def _says():
    """Реплики как data:-ссылки. Нет файла — он пропускается, нет ни одного — смайлик молчит."""
    out = []
    for name in SAY_FILES:
        try:
            raw = (ASSETS / name).read_bytes()
        except OSError:
            continue
        out.append("data:audio/mpeg;base64," + base64.b64encode(raw).decode("ascii"))
    return out


def _data_uri(name):
    try:
        raw = (ASSETS / name).read_bytes()
    except OSError:
        return ""                      # нет файла — обучение работает без картинки
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


CSS = r"""
.tuB{position:fixed;left:50%;transform:translateX(-50%);width:min(94vw,410px);box-sizing:border-box;z-index:35;display:flex;gap:10px;align-items:flex-start;padding:12px 14px 12px 10px;border-radius:16px;background:linear-gradient(150deg,#26313e,#161d26);border:1px solid rgba(217,179,108,.55);box-shadow:var(--shadow);color:var(--text)}
.tuB.tu-b{bottom:calc(10px + var(--ph,0px) + env(safe-area-inset-bottom,0px))}
.tuB.tu-t{top:96px}
.tuB.hid,.tuH.hid{display:none}
.tuB[data-cp]{padding:8px 12px 8px 8px;align-items:center}
.tuB[data-cp] .tuK,.tuB[data-cp] .tuS,.tuB[data-cp] .tuF{display:none}
.tuB[data-cp] .tuM{width:38px;margin:0}
.tuB[data-kb]{padding:8px 12px 8px 8px;align-items:center}
.tuB[data-kb] .tuK,.tuB[data-kb] .tuS,.tuB[data-kb] .tuN,.tuB[data-kb] .tuQ{display:none}
.tuB[data-kb] .tuM{width:38px;margin:0}
.tuB[data-kb] .tuX{font-size:13px}
.tuB[data-kb] .tuF{margin-top:6px}
.tuB[data-cp] .tuX{font-size:13px}
.tuM{cursor:pointer;flex:none;width:58px;height:auto;margin-top:2px;animation:tuBob 2.6s ease-in-out infinite;transform-origin:50% 90%}
.tuC{flex:1;min-width:0}
.tuK{font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:var(--gold2);margin:0 0 3px}
.tuX{margin:0;font-size:14px;line-height:1.45;color:#dbe3ea}
.tuS{margin:7px 0 0;font-size:12px;color:var(--gold2);min-height:16px}
.tuF{display:flex;align-items:center;gap:8px;margin-top:9px}
.tuN{margin-right:auto;font-size:11px;color:var(--muted)}
.tuB button{border:1px solid rgba(217,179,108,.4);background:rgba(217,179,108,.14);color:var(--gold2);border-radius:10px;padding:8px 13px;font-size:13px;font-weight:600;min-height:34px}
.tuB button.tuQ{border-color:transparent;background:transparent;color:var(--muted);font-weight:400;padding:8px 6px}
.tuB button:active{background:rgba(217,179,108,.28)}
.tuH{position:fixed;left:0;top:0;width:90px;height:87px;pointer-events:none;z-index:36;transform-origin:89.5px 12.5px}
.tuH img{display:block;width:90px;height:87px;animation:tuPoke .8s ease-in-out infinite alternate}
.tuOn{outline:2px solid #d9b36c;outline-offset:2px}
body.tuLk .info{overflow:hidden!important;touch-action:none;overscroll-behavior:none}
.tuH{transition:transform .5s cubic-bezier(.2,.8,.2,1)}
.tuR{position:fixed;left:0;top:0;width:40px;height:40px;pointer-events:none;z-index:35}
.tuR.hid{display:none}
.tuR i{display:block;width:100%;height:100%;border-radius:inherit;border:2px solid #f0d49a;box-sizing:border-box;animation:tuRip 1.5s ease-out infinite}
.tuPop{animation:tuPopA .38s cubic-bezier(.2,.9,.3,1.15)}
.tuM.jump{animation:tuJump .6s ease-out}
.tuCf{position:fixed;left:0;top:0;width:11px;height:16px;margin:-8px 0 0 -5px;border-radius:2px;z-index:60;pointer-events:none;opacity:0;animation:tuConf 2.4s cubic-bezier(.2,.6,.4,1) forwards}
.tuCf.em{width:auto;height:auto;margin:-12px 0 0 -11px;font-size:22px;line-height:1}
.card.tuOn{stroke:#f0d49a;stroke-width:3;outline:0}
.tuBtn{display:block;width:100%;margin-top:14px;padding:12px;border-radius:12px;border:1px solid rgba(217,179,108,.7);background:rgba(217,179,108,.2);color:var(--gold2);font-size:15px;font-weight:600}
@keyframes tuBob{0%,100%{transform:rotate(-4deg)}50%{transform:rotate(4deg) translateY(-2px)}}
@keyframes tuPoke{from{transform:translate(-10px,4px)}to{transform:translate(0,0)}}
@keyframes tuRip{0%{transform:scale(var(--rsx,.94),var(--rsy,.94));opacity:.95}100%{transform:scale(var(--rex,1.22),var(--rey,1.22));opacity:0}}
@keyframes tuPopA{from{opacity:0;transform:translateY(14px) scale(.95)}to{opacity:1;transform:none}}
@keyframes tuJump{0%{transform:translateY(0) scale(1)}30%{transform:translateY(-14px) scale(1.1,.94) rotate(-8deg)}60%{transform:translateY(0) scale(.94,1.06)}100%{transform:translateY(0) scale(1)}}
@keyframes tuConf{0%{transform:translate(var(--sx),var(--sy)) rotate(0deg);opacity:1}40%{transform:translate(var(--x),var(--p)) rotate(var(--r));opacity:1}85%{opacity:1}100%{transform:translate(var(--x2),var(--y)) rotate(var(--r2));opacity:0}}
body.still .tuM,body.still .tuH img,body.still .tuPop,body.still .tuR i{animation:none}
body.still .tuH,body.still .tuR,body.still .info{transition:none}
body.still .tuCf,body.still .tuR{display:none}
@media (prefers-reduced-motion:reduce){.tuM,.tuH img,.tuPop,.tuR i{animation:none}.tuH,.tuR{transition:none}.tuCf,.tuR{display:none}}
@media(max-width:700px){.tuB{padding:10px 12px 10px 8px}.tuM{width:48px}.tuX{font-size:13px}}
"""

HELP_BUTTON = '<button class="tuBtn" id="tuGo" type="button">Пройти обучение со смайликом</button>\n'

JS = r"""
/* ── обучение: смайлик-проводник и рука (создаётся только при запуске) ── */
(function(){
var IMG_E='__TU_EMOJI__',IMG_H='__TU_HAND__',SAYS=__TU_SAYS__,TX=__TU_TX__,TY=__TU_TY__,HW=__TU_HW__,HH=__TU_HH__,ROT=22;
var lastSay=-1,sayA=null,shownN=0,offering=false,resuming=false,wt=false,mo=null,acted=false,pTo=0,kt=0,rid='';
var ALLOW_SKIP=true;   /* false: убрать «Пропустить», тогда обучение пройти можно только до конца */
var LOCK=['pointerdown','pointerup','mousedown','mouseup','touchstart','touchend','click','dblclick','contextmenu','keydown','keyup','keypress','wheel'];
var rip=null,scrolling=false,scT=0,dT=[],homed=false;
var box=null,hand=null,bub=null,idx=-1,arm=null,tmr=0,tmr2=0,fin=false,tlOpened=false,wasQ='';
function lsg(k){try{return localStorage.getItem(k);}catch(e){return null;}}
function lss(k,v){try{localStorage.setItem(k,v);}catch(e){}}
function Q(s){return document.querySelector(s);}
function shown(n){if(!n)return false;var r=n.getBoundingClientRect(),v='';try{v=getComputedStyle(n).visibility;}catch(e){}return r.width>0&&r.height>0&&v!=='hidden';}
function still(){return document.body.classList.contains('still')||!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches);}
function hh(on){if(hand)hand.classList.toggle('hid',on);if(rip)rip.classList.toggle('hid',on);}   /* рука и кружок под пальцем прячутся вместе */
function pop(n){if(!n||still())return;n.classList.remove('tuPop');void n.offsetWidth;n.classList.add('tuPop');}
/* плавная прокрутка досье к элементу (или к числу): сам человек листать не может, листает обучение.
   Движение делает браузер (scrollTo smooth), скрипт только задаёт цель; возвращает оценку времени в мс (0 — ехать некуда).
   Глобального scroll-behavior нет: обычные pan.scrollTop=… страницы (после выбора пола, «это я» и т.п.) остаются мгновенными */
function pscroll(t){
  var to=t,pr,r,d;
  if(typeof t!=='number'){if(!t)return 0;pr=pan.getBoundingClientRect();r=t.getBoundingClientRect();to=pan.scrollTop+(r.top-pr.top)-Math.max(8,(pan.clientHeight-r.height)/2);}
  to=Math.max(0,Math.min(to,pan.scrollHeight-pan.clientHeight));d=Math.abs(to-pan.scrollTop);pTo=to;
  if(d<3)return 0;
  if(still()){pan.scrollTop=to;return 0;}
  try{pan.scrollTo({top:to,behavior:'smooth'});}catch(e){pan.scrollTop=to;return 0;}
  return Math.min(900,320+d*1.1);}
/* ждём, пока досье доедет до to и остановится (проверка раз в 90 мс, без кадров); на медленном телефоне рука не обгоняет прокрутку */
function settle(to,cb){
  var last=-1,same=0,n=0;
  (function w(){
    var v=Math.round(pan.scrollTop);
    if(v===last)same++;else{same=0;last=v;}
    if(Math.abs(v-to)<2||(n>2&&same>=3)||++n>22){dT.push(setTimeout(cb,40));return;}
    dT.push(setTimeout(w,90));})();}
function clr(){clearTimeout(scT);dT.forEach(clearTimeout);dT=[];
  if(scrolling){try{pan.scrollTo({top:pan.scrollTop,behavior:'instant'});}catch(e){try{pan.scrollTop=pan.scrollTop;}catch(e2){}}}   /* начатая прокрутка не доезжает уже на следующем шаге */
  scrolling=false;if(hand)hand.style.transition='';}
function scrollTo2(t){   /* прокрутить досье к элементу, пока идёт движение, рука спрятана */
  var ms=pscroll(t);if(!ms)return;
  scrolling=true;hh(true);
  settle(pTo,function(){scrolling=false;place();});}
function tuList(name,def,sep){   /* список из CSS-переменной темы (через запятую или пробел); нет переменной — список по умолчанию */
  var v='';try{v=getComputedStyle(document.documentElement).getPropertyValue(name)||'';}catch(e){}
  v=v.replace(/["']/g,'').split(sep).map(function(x){return x.replace(/^\s+|\s+$/g,'');}).filter(Boolean);
  return v.length?v:def;}
function burst(){   /* конфетти в конце: две «хлопушки» с краёв экрана, 36 деталей, только transform и opacity, через 2,7 с убираются */
  if(still()||!box)return;
  var W=window.innerWidth,H=window.innerHeight,r=box.getBoundingClientRect(),sy=Math.round(Math.max(150,Math.min(r.top-10,H*0.62))),
      cols=tuList('--tu-conf',['#d9b36c','#f0d49a','#e0505f','#79b9d7','#7fd49a','#ffffff'],','),em=tuList('--tu-emo',['🎉','✨','🎄','❄️','🎁'],' '),i,p,L,sx,dir,x,pk,fl,rr;
  for(i=0;i<36;i++){
    L=i%2===0;sx=L?8:W-8;dir=L?1:-1;
    p=el('span',i%6===5?'tuCf em':'tuCf',i%6===5?em[Math.floor(i/6)%em.length]:'');
    if(i%6!==5)p.style.background=cols[i%cols.length];
    x=sx+dir*(50+Math.random()*W*0.62);pk=-Math.min(sy-70,130+Math.random()*230);fl=Math.min(H-40,sy+pk+190+Math.random()*230);rr=Math.round(Math.random()*540-270);
    p.style.setProperty('--sx',sx+'px');p.style.setProperty('--sy',sy+'px');
    p.style.setProperty('--x',Math.round(x)+'px');p.style.setProperty('--p',Math.round(sy+pk)+'px');
    p.style.setProperty('--x2',Math.round(x+dir*(20+Math.random()*30))+'px');p.style.setProperty('--y',Math.round(fl)+'px');
    p.style.setProperty('--r',rr+'deg');p.style.setProperty('--r2',(rr*2)+'deg');
    p.style.animationDelay=Math.round(Math.random()*160)+'ms';
    document.body.appendChild(p);}
  setTimeout(function(){var o=document.querySelectorAll('.tuCf'),j;for(j=0;j<o.length;j++)if(o[j].parentNode)o[j].parentNode.removeChild(o[j]);},2700);}
function kbOn(){var q=$('q');return !!q&&(document.activeElement===q||q.value.length>0);}   /* идёт набор в поиске: клавиатура закрывает низ экрана */
function kbPlace(s){   /* подсказка сжимается в строку и встаёт под список результатов, наверх: клавиатура её не закроет, а набираемый текст не пропадает */
  var sb=$('sb'),rs=$('res'),b=(rs&&rs.firstChild?rs:sb).getBoundingClientRect().bottom,lo=sb.getBoundingClientRect().bottom+8,
      vv=window.visualViewport,vh=vv?vv.height:window.innerHeight,h;
  box.className='tuB tu-t';box.style.left=box.style.width=box.style.transform='';
  box.setAttribute('data-kb','1');box.removeAttribute('data-cp');
  bub.x.textContent=(acted&&s.dx)?s.dx:s.kx;
  h=box.getBoundingClientRect().height||64;
  box.style.top=Math.round(Math.max(lo,Math.min(b+8,vh-h-8)))+'px';
  mark(true,sb);hh(true);}
function sheetOpen(){return !!document.querySelector('.sheet.open,.ov');}
function isOpen(){return pan.classList.contains('open');}
function isDossier(){return isOpen()&&!pan.querySelector('.stats.fam');}   /* досье человека, а не окно «Моя семья» */
function goBtn(re){var b=pan.querySelectorAll('.go'),i;for(i=0;i<b.length;i++)if(re.test(b[i].textContent))return b[i];return null;}
function genRow(){var rs=pan.querySelectorAll('.row'),i,b;for(i=0;i<rs.length;i++){b=rs[i].firstChild;if(b&&b.textContent==='Пол для подписей')return rs[i];}return null;}
function randIds(){   /* кого можно показать: не вы, карточка на странице есть и не скрыта (например, лентой времени) */
  var cs=svg.querySelectorAll('.p:not(.gone):not(.tlh)'),out=[],i,id;
  for(i=0;i<cs.length;i++){id=cs[i].getAttribute('data-id');if(id&&id!==ME&&id in P&&cs[i].querySelector('.card'))out.push(id);}
  return out;}
function pickRandom(){   /* вместо «найдите карточку»: само приближаем схему к случайному участнику (не вам), а нажать на него просим человека */
  var a=randIds(),t=window.treeApi;
  rid='';
  if(!a.length||!t)return;
  rid=a[Math.floor(Math.random()*a.length)];
  try{t.focus(rid);}catch(e){rid='';return;}
  scrolling=true;hh(true);   /* пока схема летит к карточке, рука спрятана: покажем её, когда движение закончится */
  dT.push(setTimeout(function(){scrolling=false;place();},1000));}
function ridCard(){return rid?svg.querySelector('.p[data-id="'+rid+'"]>.card'):null;}
function onRid(e){var p=e.target&&e.target.closest&&e.target.closest('.p');return !!p&&!!rid&&p.getAttribute('data-id')===rid;}   /* нажата выбранная карточка */
function selCard(){   /* выбранная карточка, если она на экране и не закрыта досье (подсказку на время проверки прячем) */
  var c=ridCard(),r,e,hv;
  if(!c||!box)return c;
  r=c.getBoundingClientRect();hv=box.style.visibility;box.style.visibility='hidden';
  try{e=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);}finally{box.style.visibility=hv;}
  return e&&c.parentNode.contains(e)?c:null;}
function ownDossier(){return !!pan.querySelector('.badge.green');}   /* открыто досье самого человека (метка «ЭТО ВЫ») */
function meMode(){return !ME?'ask':(ME in P?(ownDossier()?'own':'other'):'away');}   /* ask — себя ещё не выбрали; away — выбранного человека на этой странице нет */
function meChip(){   /* рука показывает на «это я» только тому, кто себя ещё не выбрал: иначе нажатие подменило бы его на чужого человека; в остальных случаях — шапка досье */
  var cs=pan.querySelectorAll('.chip'),i;
  if(meMode()==='ask')for(i=0;i<cs.length;i++)if(/^это\s/.test(cs[i].textContent)&&shown(cs[i]))return cs[i];
  return Q('#info .infoHead')||Q('#info');}
function dossierText(){
  var m=meMode(),base='Это досье: родители, супруги, дети, братья и сёстры. На схеме остаётся только его родня, а в карточках видно, кем каждый ему приходится. ';
  if(m==='ask')return base+'Если открыта ваша карточка, нажмите «это я»: подписи родства станут точными. Чужую не отмечайте, просто жмите «Дальше».';
  if(m==='own')return base+'Это ваша карточка: подписи родства считаются от вас, а свой пол можно указать в этом же профиле.';
  if(m==='other')return base+'Вы уже отмечены на схеме, поэтому «это я» на чужой карточке нажимать не нужно: подписи родства считаются от вас.';
  return base+'Вашей карточки на этой странице нет, поэтому «это я» здесь не нажимайте.';}
function dossierAl(e){   /* в досье можно нажимать родню, но «это я / это не я» только тому, кто себя ещё не выбрал */
  var c=e.target&&e.target.closest&&e.target.closest('#info .chip');
  return !!c&&(!/^это\s/.test(c.textContent)||!ME);}
function unfold(){if(pan.classList.contains('mini')){pan.classList.remove('mini');try{syncFold();dock();}catch(e){}}}
function must(s,t){return !!(s.on&&!acted&&t&&!(s.soft&&s.soft()));}   /* шаг с заданием, которое обязательно выполнить; soft — задание, которое не у каждого получится */
function clearQ(){var q=$('q');if(q&&q.value){q.value='';try{q.dispatchEvent(new Event('input',{bubbles:true}));}catch(e){}}try{q.blur();}catch(e){}}
function tgt(s){var t=s.sh&&sheetOpen()?s.sh:(typeof s.sel==='function'?s.sel():s.sel);if(typeof t==='string')t=Q(t);return t&&shown(t)?t:null;}
function clickIn(e,sel){return !!(e.target&&e.target.closest&&e.target.closest(sel));}

var S=[
{k:'Привет!',x:'Я проведу вас по всем разделам страницы за пару минут. Делайте то, на что показывает рука, или жмите «Дальше».',start:1},
{k:'Поиск',x:'Нажмите на строку поиска и начните вводить имя участника: список подскажет, а выбор перенесёт к карточке.',kx:'Введите любое имя или первые буквы: список появится ниже.',dx:'Отлично, поиск работает: список подсказывает участников, а выбор переносит к карточке. Жмите «Дальше».',sel:'#sb',ring:1,lift:14,kb:1,manual:1,on:['input'],ok:function(e){return e.target&&e.target.id==='q'&&e.target.value.length>0;},leave:clearQ},
{k:'Карточка',x:'Я приблизил случайного участника. Нажмите на его карточку, чтобы открыть досье.',sel:selCard,al:onRid,on:['click','pointerup'],ok:onRid,chk:isDossier,skip:function(){return (isDossier()&&!ownDossier())||!randIds().length;},enter:pickRandom},
{k:'Досье',x:dossierText,ring:1,sel:meChip,al:dossierAl,skip:function(){return !isDossier();},enter:function(){pan.scrollTop=0;}},
{k:'Пол для подписей',x:'Выберите пол — и подписи родства станут точными («брат», «сестра»…). Нажмите на любой вариант. Это видно только вам.',sel:function(){var r=genRow();return r&&r.querySelector('.chip');},al:function(e){var r=genRow();return !!(r&&r.contains(e.target)&&e.target.classList&&e.target.classList.contains('chip'));},on:['click'],ok:function(e){var r=genRow();return !!(r&&r.contains(e.target)&&e.target.classList&&e.target.classList.contains('chip'));},skip:function(){return !genRow();},enter:function(){scrollTo2(genRow());}},
{k:'Связь между людьми',ring:1,x:'Кнопка «Показать связь…» в досье показывает цепочку родства между двумя людьми: потом сами нажмёте её, выберете второго человека.',sel:function(){return goBtn(/^Показать связь/);},skip:function(){return !goBtn(/^Показать связь/);},enter:function(){scrollTo2(goBtn(/^Показать связь/));}},
{k:'Семья человека',ring:1,x:'«Показать семью этого человека» открывает родню любого участника так же, как «Моя семья»: если у него есть своя страница династии, я приведу туда. Попробуете сами после обучения.',sel:function(){return goBtn(/^(Показать семью|Моя семья)/);},skip:function(){return !goBtn(/^(Показать семью|Моя семья)/);},enter:function(){scrollTo2(goBtn(/^(Показать семью|Моя семья)/));}},
{k:'Свернуть досье',x:'Стрелка ▾ сворачивает досье, чтобы оно не закрывало схему; нажатие на шапку делает то же самое. Пока досье развёрнуто, миникарта и правая панель кнопок прячутся, а свернёте или закроете его — вернутся. Нажмите ▾.',sel:'#info .fold',al:'#info .fold,#info .infoHead',on:['click'],ok:function(e){return clickIn(e,'#info .fold,#info .infoHead');},chk:function(){return pan.classList.contains('mini');},skip:function(){return !isOpen();},enter:function(){unfold();scrollTo2(0);},leave:function(){if(pan.classList.contains('mini')){var f=Q('#info .fold');if(f)try{f.click();}catch(e){}}}},
{k:'Фильтр',ring:1,x:'Сверху можно оставить всех родственников, только кровных или только не кровных. Выберите вариант.',sel:'#flt',on:['click'],ok:function(e){return clickIn(e,'#flt button');},skip:function(){return !$('flt').classList.contains('on');}},
{k:'Вернуть всех',x:'Нажмите «⌂» в верхней строке: досье закроется и на схеме снова будут все.',sel:'#home',on:['click'],ok:function(e){if(clickIn(e,'#home')){homed=true;return true;}return false;},chk:function(){return !isOpen();},skip:function(){return !isOpen();}},
{k:'Масштаб',x:'В правой панели «+» и «−» меняют масштаб. Ещё можно щипком двумя пальцами или колёсиком мыши, а схему — тянуть пальцем. Сейчас нажмите «+».',sel:'#zin',al:'#zin,#zout',wheel:1,on:['click','wheel'],ok:function(e){return e.type==='wheel'||clickIn(e,'#zin,#zout');}},
{k:'Поколения',x:'В правой панели «▲» и «▼» переносят к соседнему поколению. Нажмите одну из них.',sel:'#gUp',al:'#gUp,#gDown',on:['click'],ok:function(e){return clickIn(e,'#gUp,#gDown');},skip:function(){return !shown($('gUp'));}},
{k:'Всё древо',x:'«⌂» в верхней строке показывает всё древо целиком и сбрасывает выбор. Нажмите «⌂».',sel:'#home',al:'#home',on:['click'],ok:function(e){return clickIn(e,'#home');},skip:function(){return homed;}},
{k:'Найти себя',x:'Кнопка «Найти себя» приближает схему до предела на вашей карточке. Нажмите её. Если вас на этой странице нет, я перенесу вас на вашу.',sel:'#findBtn',on:['click'],ok:function(e){return clickIn(e,'#findBtn');},nav:1,soft:function(){return !ME;},after:1,skip:function(){return !shown($('findBtn'));}},
{k:'Миникарта',x:function(){return $('mm').classList.contains('on')?'Миникарта слева внизу: по ней можно быстро переместиться. Она стоит над легендой и прячется, пока развёрнуто досье.':'Когда схема приближена, слева внизу появляется миникарта: по ней можно быстро переместиться. Пока развёрнуто досье, она прячется.';},sel:function(){return $('mm').classList.contains('on')&&shown($('mm'))?'#mm':null;}},
{k:'Моя семья',x:'«Моя семья» показывает всех ваших родственников в любом колене. Нажмите её: если откроется страница вашей династии, я продолжу рассказ там. На странице вашей собственной династии этой кнопки нет: там остаются «Найти себя» и «Всё древо».',sel:'#meBtn',on:['click'],ok:function(e){return clickIn(e,'#meBtn');},nav:1,soft:function(){return !ME;},after:1,skip:function(){return !shown($('meBtn'));}},
{k:'Общее древо чата',x:'«Всё древо» возвращает со страницы династии на общее древо чата, где видны все участники.',sel:'#allBtn',skip:function(){return !shown($('allBtn'));}},
{k:'Лента событий',x:'«≡» в правой панели — браки, разводы и усыновления от новых к старым. Нажмите её.',sx:'Это лента событий. Посмотрите и нажмите «Закрыть».',sel:'#feedBtn',sh:'#feed .cl',on:['click'],ok:function(e){return clickIn(e,'#feedBtn');},after:1,skip:function(){return !shown($('feedBtn'));}},
{k:'Время',x:'«◷» в правой панели показывает историю древа: как оно росло. Нажмите её.',sel:'#tlBtn',on:['click'],ok:function(e){return clickIn(e,'#tlBtn');},chk:function(){return document.body.classList.contains('tlon');},skip:function(){return !shown($('tlBtn'));},leave:function(){if(document.body.classList.contains('tlon'))tlOpened=true;}},
{k:'Ползунок времени',x:'Тяните ползунок или нажмите ▶: древо будет расти по событиям. Подпись под ним говорит, что случилось.',sel:'#tlRange',al:'#tlRange,#tlPlay',on:['input','click'],ok:function(e){return clickIn(e,'#tlRange,#tlPlay');},skip:function(){return !document.body.classList.contains('tlon');}},
{k:'Закрыть время',x:'Закройте ползунок кнопкой «×», чтобы вернуть обычный вид.',sel:'#tlClose',on:['click'],ok:function(e){return clickIn(e,'#tlClose');},chk:function(){return !document.body.classList.contains('tlon');},skip:function(){return !document.body.classList.contains('tlon');},leave:function(){tlOpened=false;}},
{k:'Легенда',x:'Легенда объясняет линии и значки: родство, брак, усыновление, прежние связи.',sel:'#legend',skip:function(){return !shown($('legend'));}},
{k:'Эффекты',x:'«✦» включает и выключает живые эффекты: рост ветвей и блики. Если устройство тормозит, выключите.',sel:'#fx',skip:function(){return !shown($('fx'));}},
{k:'Звук',x:'«♪» включает и выключает музыку и щелчки.',sel:'#snd',skip:function(){return !shown($('snd'));}},
{k:'Картинка',x:'Кнопка со стрелкой собирает схему в картинку: сохраняется то, что сейчас показано.',sel:'#png',skip:function(){return !shown($('png'));}},
{k:'Помощь',x:'Здесь полная справка, а кнопка «Пройти обучение» в ней запустит меня снова.',sel:'#bHelp'},
{k:'Готово!',x:'Теперь вы знаете все разделы. Приятного пользования!',end:1}
];

/* ── блокировка: пока идёт обучение, работает только то, на что показывает рука (и кнопки смайлика) ── */
function allowed(e){
  var t=e.target,s=S[idx],el;
  if(!t||!t.closest||!s)return true;
  if(t.closest('.tuB,.tuH'))return true;
  if(sheetOpen())return true;            /* окно (выбор себя, пол, лента) открыто само: им можно пользоваться */
  if(e.type==='wheel'&&!t.closest('#tree,#wrap'))return true;   /* лист панелей колёсиком не блокируем */
  if(e.type==='wheel')return !!s.wheel;
  if(s.al){if(typeof s.al==='function'){if(s.al(e))return true;}else if(t.closest(s.al))return true;}
  if(s.on){el=tgt(s);if(el&&el.contains(t))return true;}
  return false;
}
function guard(e){
  if(fin||idx<0||!box||allowed(e))return;
  e.stopImmediatePropagation();
  var k=e.type;
  if(e.cancelable&&(k==='click'||k==='dblclick'||k==='contextmenu'||k==='wheel'||k==='mousedown'||k.indexOf('key')===0))e.preventDefault();
}
function lockOn(){LOCK.forEach(function(t){window.addEventListener(t,guard,true);});}
function lockOff(){LOCK.forEach(function(t){window.removeEventListener(t,guard,true);});}
function say(){   /* случайная реплика смайлика, подряд одна и та же не играет; выключенный «♪» её тоже глушит */
  if(!SAYS.length||lsg('ftsnd')==='off')return;
  var i=Math.floor(Math.random()*SAYS.length);if(SAYS.length>1&&i===lastSay)i=(i+1)%SAYS.length;lastSay=i;
  try{if(sayA)sayA.pause();sayA=new Audio(SAYS[i]);sayA.volume=1;var p=sayA.play();if(p&&p.catch)p.catch(function(){});}catch(e){}
}
function saveGo(k){try{sessionStorage.setItem('fttourgo',Date.now()+','+shownN+','+k);}catch(e){}}   /* «Моя семья» и «Найти себя» могут открыть другую страницу: там продолжим со следующего шага */
function cmp(on){   /* шаг с окном (лента): вместо скрытия подсказка сжимается в одну строку наверху и рука показывает на «Закрыть» */
  var s=S[idx];if(!box||!s)return;
  if(on)box.setAttribute('data-cp','1');else box.removeAttribute('data-cp');
  bub.x.textContent=on?s.sx:(typeof s.x==='function'?s.x():s.x);}
function hold(){   /* окно открыто: подсказка прячется или, если у шага есть своё окно, сжимается */
  var s=S[idx];
  if(s&&s.sh&&Q(s.sh)){box.classList.remove('hid');cmp(true);place();}
  else{box.classList.add('hid');hh(true);}}
function release(){if(box.hasAttribute('data-cp'))cmp(false);if(box.classList.contains('hid')){box.classList.remove('hid');}place();}
function sync(){   /* окно (выбор себя, пол, справка) открыто: подсказку прячем, чтобы не закрывала кнопки окна */
  if(!box||fin)return;
  if(sheetOpen())hold();
  else if(box.classList.contains('hid')||box.hasAttribute('data-cp'))release();
}
function mk(){
  if(box)return;
  document.body.classList.add('tuLk');   /* досье во время обучения листать нельзя: прокручивает только обучение */
  box=el('div','tuB tu-b');box.setAttribute('role','dialog');box.setAttribute('aria-live','polite');
  if(IMG_E){var m=el('img','tuM');m.alt='';m.width=58;m.height=52;m.src=IMG_E;m.onclick=say;box.appendChild(m);}
  var c=el('div','tuC');c.appendChild(el('p','tuK'));c.appendChild(el('p','tuX'));c.appendChild(el('p','tuS'));
  var f=el('div','tuF');f.appendChild(el('span','tuN'));
  var q=el('button','tuQ','Пропустить');q.type='button';q.onclick=function(){finish(false);};f.appendChild(q);
  var n=el('button','tuG','Дальше');n.type='button';n.onclick=function(){next();};f.appendChild(n);
  c.appendChild(f);box.appendChild(c);document.body.appendChild(box);
  if(IMG_H){hand=el('div','tuH hid');var h=el('img');h.alt='';h.src=IMG_H;hand.appendChild(h);document.body.appendChild(hand);rip=el('div','tuR hid');rip.appendChild(el('i'));document.body.appendChild(rip);}
  bub={c:c,k:c.children[0],x:c.children[1],s:c.children[2],n:f.children[0],q:q,g:n};
  try{mo=new MutationObserver(sync);document.querySelectorAll('.sheet').forEach(function(x){mo.observe(x,{attributes:true,attributeFilter:['class']});});}catch(e){mo=null;}
}
function mark(on,t){var o=document.querySelectorAll('.tuOn'),i;for(i=0;i<o.length;i++)o[i].classList.remove('tuOn');if(on&&t)t.classList.add('tuOn');}
function place(){
  if(!box||idx<0)return;
  if(scrolling){hh(true);mark(false);return;}
  var s=S[idx],t=tgt(s),W=window.innerWidth,H=window.innerHeight;
  if(bub&&s.on&&!acted)bub.g.style.display=must(s,t)?'none':'';   /* пока действие не сделано, «Дальше» нет (если цель на экране и задание обязательное) */
  if(s.kb&&kbOn()){kbPlace(s);return;}
  if(box.hasAttribute('data-kb')){box.removeAttribute('data-kb');bub.x.textContent=(acted&&s.dx)?s.dx:(typeof s.x==='function'?s.x():s.x);}
  mark(true,t);
  if(!t){box.className='tuB tu-b';box.style.left=box.style.width=box.style.transform=box.style.top='';hh(true);return;}
  var r=t.getBoundingClientRect(),cx=r.left+r.width/2,cy=r.top+r.height/2,low=cy>H*0.5,tr={l:r.left,t:r.top,r:r.right,b:r.bottom};
  function rc(x){return {l:x.left,t:x.top,r:x.right,b:x.bottom};}
  function cut(a,b,m){var w=Math.min(a.r+m,b.r)-Math.max(a.l-m,b.l),h=Math.min(a.b+m,b.b)-Math.max(a.t-m,b.t);return w>0&&h>0?w*h:0;}   /* площадь пересечения; m — запас вокруг a */
  function side(l){box.className='tuB '+(l?'tu-t':'tu-b');box.style.left=box.style.width=box.style.transform='';
    if(l){var tb=$('top');box.style.top=box.hasAttribute('data-cp')?'8px':(tb?Math.max(60,Math.round(tb.getBoundingClientRect().bottom+8)):96)+'px';}else box.style.top='';}
  function hits(){return cut(tr,rc(box.getBoundingClientRect()),6)>0;}
  function lay(flip){                           /* подсказка не должна закрывать то, на что указывает рука; flip — с другой стороны */
    if(box.hasAttribute('data-cp')){side(true);return;}   /* сжатая подсказка всегда наверху */
    side(low);
    if(hits()){side(!low);
      if(hits()){side(low);var sl=r.left-22,sr=W-r.right-22;      /* мешает с обеих сторон: сужаем и сдвигаем вбок */
        if(sl>=250){box.style.left='12px';box.style.width=sl+'px';box.style.transform='none';}
        else if(sr>=250){box.style.left=(r.right+10)+'px';box.style.width=sr+'px';box.style.transform='none';}
        else side(!low);}}
    if(flip)side(!box.classList.contains('tu-t'));
  }
  if(!hand){lay(0);return;}
  var inx=r.width>150,iny=r.height>150,X=Math.min(Math.max(cx,r.left+6),r.right-6);
  function hbox(tx,ty,a){                       /* прямоугольник повёрнутой руки: кончик пальца в (tx,ty) */
    var q=a*Math.PI/180,c=Math.cos(q),n=Math.sin(q),cs=[[0,0],[HW,0],[HW,HH],[0,HH]],l=1e9,u=1e9,rr=-1e9,bb=-1e9,i,x,y,px,py;
    for(i=0;i<4;i++){x=cs[i][0]-TX;y=cs[i][1]-TY;px=tx+x*c-y*n;py=ty+x*n+y*c;
      l=Math.min(l,px);rr=Math.max(rr,px);u=Math.min(u,py);bb=Math.max(bb,py);}
    return {l:l,t:u,r:rr,b:bb};
  }
  function pose(d){                             /* d: с какой стороны от цели рука (c — внутри высокой цели, палец вверх) */
    var tx=X,ty,a;
    if(d==='r'){tx=r.left-4+(inx?26:0);ty=Math.min(Math.max(cy,r.top+6),r.bottom-6);a=ROT;}
    else if(d==='u'){ty=r.bottom+4-(iny?26:0);a=ROT-90;}
    else if(d==='c'){ty=r.top+Math.min(r.height*0.4,90);a=ROT-90;}
    else{ty=r.top-4+(iny?26:0);a=ROT+90;}
    return {tx:tx,ty:ty,a:a,b:hbox(tx,ty,a)};
  }
  function away(b){                             /* сколько руки ушло за экран (небольшой запас допускаем) */
    var w=b.r-b.l,h=b.b-b.t,iw=Math.min(b.r,W)-Math.max(b.l,0),ih=Math.min(b.b,H)-Math.max(b.t,0);
    return Math.max(0,w*h-Math.max(0,iw)*Math.max(0,ih)-2000);
  }
  var d0=cy<H*0.3?'u':cx>W*0.7?'r':cy>H*0.55?'d':cy<H*0.5?'u':'d',ds=['u','d','r'],order=[d0],best=null,bs=1e12,k,i,p,sc,bb0;
  for(i=0;i<3;i++)if(ds[i]!==d0)order.push(ds[i]);
  if(iny)order.splice(1,0,'c');
  for(k=0;k<2&&bs>0;k++){                       /* рука не должна лежать на тексте подсказки: другая сторона руки, потом другая сторона подсказки */
    lay(k);
    if(k&&hits())break;
    bb0=rc(box.getBoundingClientRect());
    for(i=0;i<order.length;i++){
      p=pose(order[i]);sc=Math.max(0,cut(p.b,bb0,6)-600)+away(p.b);
      if(sc<bs){bs=sc;best={k:k,p:p};}
      if(!sc)break;
    }
  }
  lay(best.k);
  var px=Math.round(best.p.tx),py=Math.round(best.p.ty);
  if(s.lift)py+=py>cy?-s.lift:s.lift;   /* кончик пальца чуть ближе к самой цели */   /* рука плавно переезжает с места на место, кружок под пальцем показывает, куда нажать */
  var wasHid=hand.classList.contains('hid');   /* рука появляется сразу на месте, а не пролетает с прежнего места */
  if(wasHid)hand.style.transition='none';
  hand.style.transform='translate('+(px-TX)+'px,'+(py-TY)+'px) rotate('+best.p.a+'deg)';
  if(rip){   /* кольцо обводит саму цель; у больших целей (панели, длинные ряды) — маленькое у кончика пальца */
    var big=!s.ring&&(r.width>W*0.8||r.height>H*0.3||r.width*r.height>70000),rw=big?40:Math.round(r.width+14),rh=big?40:Math.round(r.height+14);
    rip.style.width=rw+'px';rip.style.height=rh+'px';rip.style.borderRadius=big?'50%':'14px';
    var ex=big?1.22:Math.min(1.22,1+16/rw),ey=big?1.22:Math.min(1.22,1+16/rh),sx=big?.94:Math.max(.94,1-6/rw),sy=big?.94:Math.max(.94,1-6/rh);
    rip.style.setProperty('--rsx',sx);rip.style.setProperty('--rsy',sy);rip.style.setProperty('--rex',ex);rip.style.setProperty('--rey',ey);
    rip.style.transform=big?'translate('+(px-20)+'px,'+(py-20)+'px)':'translate('+Math.round(r.left-7)+'px,'+Math.round(r.top-7)+'px)';}
  hh(false);hand.style.visibility='';if(rip)rip.style.visibility='';
  if(wasHid){void hand.offsetWidth;hand.style.transition='';}
}
function disarm(){if(arm){arm.t.forEach(function(t){document.removeEventListener(t,arm.f,true);});arm=null;}clearTimeout(tmr);}
function waitSheets(cb,n){
  if(fin||!box)return;
  if(!sheetOpen()){wt=false;if(box&&box.hasAttribute('data-cp'))cmp(false);if(box)box.classList.remove('hid');cb();return;}
  wt=true;if(box)hold();
  if((n||0)>2000){wt=false;finish(false);return;}
  setTimeout(function(){waitSheets(cb,(n||0)+1);},300);
}
function ticked(){acted=true;bub.s.textContent='✓ Отлично!';pop(bub.s);var s0=S[idx];if(s0&&s0.dx&&!box.hasAttribute('data-kb'))bub.x.textContent=s0.dx;
  var m=box&&box.querySelector('.tuM');if(m&&!still()){m.classList.add('jump');setTimeout(function(){m.classList.remove('jump');},650);}
 bub.g.textContent='Дальше';bub.g.style.display='';}
function go(i){
  if(fin||!bub)return;
  disarm();clearTimeout(tmr2);clr();mark(false);
  try{sessionStorage.removeItem('fttourgo');}catch(e){}   /* страница не сменилась: место для продолжения больше не нужно */
  var s=S[idx];if(s&&s.leave)try{s.leave();}catch(e){}
  while(i<S.length&&S[i].skip&&S[i].skip())i++;
  if(i>=S.length){finish(true);return;}
  idx=i;s=S[i];
  if(s.enter)try{s.enter();}catch(e){}
  bub.k.textContent=s.k;bub.x.textContent=typeof s.x==='function'?s.x():s.x;
  if(!s.start&&!s.end)shownN++;       /* считаем показанные шаги: часть шагов пропускается, общее число заранее неизвестно */
  bub.n.textContent=s.start||s.end?'':'Шаг '+shownN;
  acted=false;bub.g.style.display='';
  bub.s.textContent=s.on?(s.soft&&s.soft()?'Можно нажать или пропустить шаг':'Сделайте это, чтобы продолжить'):'';
  bub.q.style.display=(s.end||!ALLOW_SKIP)?'none':'';bub.q.textContent=s.start?'Не сейчас':'Пропустить';
  bub.g.textContent=s.start?'Начать':s.end?'Готово':'Дальше';
  place();tmr2=setTimeout(place,340);
  pop(bub.c);if(s.end)burst();
  say();
  if(s.on){
    var f=function(e){
      if(s.ok&&!s.ok(e))return;
      if(s.nav&&/^https?:/.test(location.protocol))saveGo(s.k);   /* кнопка может увести на другую страницу: запоминаем место до перехода */
      var fire=function(){if(idx!==i||fin||acted)return;disarm();ticked();
        if(s.manual)return;   /* шаг без автоперехода: человек сам жмёт «Дальше» */
        tmr=setTimeout(function(){var nx=function(){go(i+1);};if(s.after)waitSheets(nx);else nx();},750);};
      if(s.chk)setTimeout(function(){if(idx===i&&s.chk())fire();},320);else fire();
    };
    arm={t:s.on,f:f};s.on.forEach(function(t){document.addEventListener(t,f,true);});
  }
}
function next(){if(fin)return;var s=S[idx];if(s&&must(s,tgt(s)))return;   /* шаг с заданием пропустить нельзя */
  if(idx>=S.length-1)finish(true);else go(idx+1);}
function finish(ok){   /* ok: обучение пройдено до конца; иначе оно предложится снова при следующем входе */
  if(fin)return;fin=true;disarm();clearTimeout(tmr2);clr();
  var s=S[idx],shut=document.body.classList.contains('tlon')&&tlOpened;   /* ползунок открыли мы: закроем за собой */
  if(s&&s.leave)try{s.leave();}catch(e){}
  if(shut){try{$('tlClose').click();}catch(e){}}
  clearQ();mark(false);wt=false;
  if(mo){try{mo.disconnect();}catch(e){}mo=null;}
  try{sessionStorage.removeItem('fttourgo');}catch(e){}
  if(sayA){try{sayA.pause();}catch(e){}sayA=null;}
  lockOff();window.removeEventListener('resize',onRes);document.removeEventListener('pointerdown',onDown,true);document.removeEventListener('transitionend',onTr,true);document.removeEventListener('click',onTr,true);
  clearTimeout(kt);document.removeEventListener('focusin',onKb,true);document.removeEventListener('focusout',onKb,true);document.removeEventListener('input',onKb,true);
  if(window.visualViewport)window.visualViewport.removeEventListener('resize',onKb);
  [box,hand,rip].forEach(function(n){if(n&&n.parentNode)n.parentNode.removeChild(n);});
  document.body.classList.remove('tuLk');
  box=hand=rip=bub=null;idx=-1;window.__ftTourOn=false;
  if(ok)lss('fttour2','done');else try{sessionStorage.setItem('fttourskip','1');}catch(e){}
}
var rt=0;function onRes(){clearTimeout(rt);rt=setTimeout(place,150);}   /* и после окончания CSS-переходов панелей */
function onTr(e){if(e.target&&e.target.closest&&e.target.closest('.tuB,.tuH'))return;clearTimeout(rt);rt=setTimeout(place,60);}
function onKb(){clearTimeout(kt);kt=setTimeout(function(){place();kt=setTimeout(place,260);},60);}   /* клавиатура выехала или список изменился */
function onDown(e){if(hand&&e.target&&e.target.closest&&e.target.closest('#tree')){hand.style.visibility='hidden';if(rip)rip.style.visibility='hidden';}}
function calm(){   /* обучение запускают из любого состояния: открыт ползунок времени, идёт выбор второго человека, досье свёрнуто */
  try{if(document.body.classList.contains('tlon')){var c=$('tlClose');if(c)c.click();}}catch(e){}
  try{if(linkFrom)cancelLink();}catch(e){}
  unfold();}
function start(from,cnt){
  if(window.__ftTourOn)return;window.__ftTourOn=true;fin=false;idx=-1;tlOpened=false;homed=false;shownN=cnt||0;wt=false;resuming=false;
  calm();mk();lockOn();window.addEventListener('resize',onRes);document.addEventListener('pointerdown',onDown,true);document.addEventListener('transitionend',onTr,true);document.addEventListener('click',onTr,true);
  document.addEventListener('focusin',onKb,true);document.addEventListener('focusout',onKb,true);document.addEventListener('input',onKb,true);
  if(window.visualViewport)window.visualViewport.addEventListener('resize',onKb);
  go(from||0);
}
function idle(cb){   /* ждём, пока закроются вход и окна (до 10 минут: человек может долго выбирать себя) */
  var n=0;(function w(){if(window.__ftTourOn){resuming=false;return;}if(!sheetOpen()&&!$('intro')){cb();return;}if(++n<1200)setTimeout(w,500);else resuming=false;})();
}
function offer(){
  if(lsg('fttour2')==='done'||window.__ftTourOn||offering||resuming)return;   /* идёт продолжение после перехода на другую страницу: с начала не стартуем */   /* пока не пройдено до конца, предлагаем при каждом входе */
  try{if(sessionStorage.getItem('fttourskip')==='1')return;}catch(e){}
  offering=true;
  var n=0;(function w(){if(window.__ftTourOn){offering=false;return;}
    if(!sheetOpen()&&!$('intro')){offering=false;start();return;}
    if(++n<1200)setTimeout(w,500);else offering=false;})();   /* до 10 минут: человек может долго выбирать себя в окне «Кто вы» */
}
var gb=$('tuGo');if(gb)gb.onclick=function(){sheet(hlp,false);setTimeout(start,60);};
var rg=null;try{rg=sessionStorage.getItem('fttourgo');sessionStorage.removeItem('fttourgo');}catch(e){}
if(rg){var pr=rg.split(','),age=Date.now()-(+pr[0]);   /* пришли с «Моя семья» или «Найти себя» на другую страницу: продолжаем со следующего шага */
  if(age>=0&&age<30000&&pr[2]){resuming=true;idle(function(){var j,at=-1;for(j=0;j<S.length;j++)if(S[j].k===pr[2])at=j+1;if(at<0||at>=S.length){resuming=false;return;}start(at,+pr[1]||0);});}}
window.__ftTour={start:start,offer:offer};
})();
"""


def build_js():
    """Скрипт обучения с подставленными картинками и точкой кончика пальца."""
    return (JS.replace("__TU_EMOJI__", _data_uri("tour_emoji.png"))
            .replace("__TU_HAND__", _data_uri("tour_hand.png"))
            .replace("__TU_SAYS__", json.dumps(_says()))
            .replace("__TU_TX__", repr(HAND_TIP[0]))
            .replace("__TU_TY__", repr(HAND_TIP[1]))
            .replace("__TU_HW__", repr(HAND_SIZE[0]))
            .replace("__TU_HH__", repr(HAND_SIZE[1])))


def patch_css(css):
    return css + CSS


def patch_ui(ui):
    mark = '<button class="cl">Понятно</button>'
    if mark not in ui:
        raise RuntimeError("tree_site.tour: в справке нет кнопки «Понятно»")
    return ui.replace(mark, HELP_BUTTON + mark, 1)


def patch_js(js):
    """Вставляет обучение перед window.__ftReady и подключает запуск: из справки и один раз при первом входе."""
    pairs = (
        ("window.__ftReady=true;", build_js() + "window.__ftReady=true;"),
        ("if(s.id==='help')gateCheck();",
         "if(s.id==='help'){gateCheck();if(window.__ftTour)window.__ftTour.offer();}"),
        # при первом входе справка «Как пользоваться» сама больше не открывается (она по-прежнему по кнопке «?»);
        # вместо неё сразу идёт выбор себя и предложение обучения
        ("if(ls('ftseen')===null){ls('ftseen','1');sheet(hlp,true);}else gateCheck();",
         "ls('ftseen','1');gateCheck();if(window.__ftTour)window.__ftTour.offer();"),
        # «это я» в карточке: если у выбранного человека пол ещё не задан, сразу просим его выбрать
        # (окно «Ваш пол»; не зависит от «Меня нет в списке, просто смотрю»)
        ("c.onclick=function(){setMe(id);var st=pan.scrollTop;show(id);pan.scrollTop=st;};",
         "c.onclick=function(){setMe(id);var st=pan.scrollTop;show(id);pan.scrollTop=st;"
         "if(ME in P&&!DBG[ME]&&ls(gk())!=='m'&&ls(gk())!=='f'&&ls(gk()+'q')!=='1')gateGender();};"),
    )
    for old, new in pairs:
        if js.count(old) != 1:
            raise RuntimeError("tree_site.tour: не найдено место для вставки: " + old)
        js = js.replace(old, new, 1)
    return js
