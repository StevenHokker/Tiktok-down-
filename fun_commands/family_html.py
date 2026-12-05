# -*- coding: utf-8 -*-
"""HTML-страница семейного древа: интерфейс, стили оформления и скрипты.

Страница одна, без внешних файлов и сети. Внутри: поиск, панель кнопок (картинка,
помощь), карточка человека, поиск связи между людьми. Оформление одно — «Бездна», анимации лежат в family_fx.py.
Участники кровосмесительного брака получают красный ник и подпись «ЖЕРТВА ИНЦЕСТА» (family_image.py).
"""

import json

from fun_commands.family_bio import BIO_CSS, BIO_JS, BIO_UI
from fun_commands.family_fx import FX_CSS, FX_JS, FX_UI

PAGE_CSS = r"""
:root{--bg:#fbf7ef;--card:#fff;--tx:#2b2b2b;--mu:#7a705e;--bd:#c9b99a;--ac:#e0a800;--chip:#efe6d2;--dg:#d32f2f;--hot:#a85f00}
html,body{margin:0;height:100%;overflow:hidden;background:var(--bg);color:var(--tx);font-family:system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif}
button{font:inherit;color:inherit;cursor:pointer}
#wrap{position:fixed;inset:0}#wrap svg{display:block;width:100%;height:100%}
#top{position:fixed;left:8px;right:8px;top:8px;z-index:6;display:flex;gap:6px;flex-wrap:wrap;pointer-events:none;max-width:720px;margin:0 auto}
#top>*{pointer-events:auto}
#sb{position:relative;flex:1 1 100%}
#sb .ic{position:absolute;left:14px;top:11px;font-size:16px;opacity:.7}
#q{width:100%;box-sizing:border-box;padding:11px 14px 11px 40px;border-radius:24px;border:1px solid var(--bd);background:var(--card);color:var(--tx);font-size:16px;box-shadow:0 2px 8px #0003}
#res{position:absolute;left:0;right:0;top:100%;margin-top:4px;border-radius:14px;overflow:hidden;box-shadow:0 4px 14px #0004}
#res .it{background:var(--card);color:var(--tx);padding:12px 14px;border-bottom:1px solid var(--bd);font-size:15px;cursor:pointer}
.mu,#res small{color:var(--mu)}.bad{color:var(--dg)!important;font-weight:700}
.tb{flex:1;display:flex;align-items:center;justify-content:center;gap:6px;padding:9px 6px;border-radius:20px;border:1px solid var(--bd);background:var(--card);box-shadow:0 1px 5px #0003;font-size:14px}
.tb:active,.go:active{transform:scale(.97)}
#ctl{position:fixed;right:8px;bottom:104px;z-index:5;display:flex;flex-direction:column;gap:8px}
#ctl button{width:42px;height:42px;border-radius:21px;border:1px solid var(--bd);background:var(--card);font-size:24px;line-height:1;box-shadow:0 1px 5px #0003;padding:0}
#hint{position:fixed;left:8px;right:8px;bottom:10px;max-width:560px;margin:0 auto;z-index:5;font-size:14px;line-height:1.4;background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:9px 12px;box-shadow:0 1px 6px #0003}
#bn{display:none;position:fixed;left:8px;right:8px;top:112px;max-width:560px;margin:0 auto;z-index:7;background:var(--ac);color:#222;font-weight:600;font-size:14px;border-radius:12px;padding:10px 12px;box-shadow:0 2px 10px #0005;cursor:pointer;text-align:center}
#pan{display:none;position:fixed;left:8px;right:8px;bottom:8px;max-width:640px;margin:0 auto;z-index:5;max-height:44vh;overflow:auto;background:var(--card);color:var(--tx);border:1px solid var(--bd);border-radius:16px;padding:12px 14px;box-shadow:0 3px 14px #0005;font-size:14px}
#pan .pn{font-size:18px;font-weight:700;padding-right:34px;cursor:pointer}
#pan .vic{display:inline-block;margin:4px 0 2px;padding:2px 10px;border-radius:10px;background:var(--dg);color:#fff;font-weight:700;font-size:12px;letter-spacing:.5px}
#pan .pr{color:var(--mu);margin:2px 0 4px}
#pan .x{position:absolute;right:8px;top:6px;width:34px;height:34px;border-radius:17px;border:0;background:var(--chip);font-size:22px;line-height:1;padding:0}
#pan .row{margin:6px 0;line-height:1.9}
#pan.mini .row,#pan.mini .go,#pan.mini .pr{display:none}
.chip{display:inline-block;background:var(--chip);border-radius:14px;padding:2px 11px;margin:0 4px 3px 0;cursor:pointer}
.chip.on{background:var(--ac);color:#222;font-weight:700}
#pan .go{margin-top:6px;padding:10px 14px;border-radius:18px;border:1px solid var(--bd);background:var(--chip);font-size:14px;width:100%}
#pan .lg span{display:inline-block;padding:0 8px;margin:0 4px;border-radius:6px;font-size:12px;background:var(--card)}
#pan .k1{border:2px dashed #e0a800}#pan .k2{border:2px dotted #27a3c9}
svg.dim .p.rx{opacity:.8}
.p.rb>rect{stroke:#f2c14e;stroke-width:3;stroke-dasharray:9 5}
.p.rm>rect{stroke:#4cc9f0;stroke-width:3;stroke-dasharray:3 4}
.p[data-v="1"] text,.v text{font-weight:700}
.p.sel>rect{stroke:var(--ac)}
.sheet{display:none;position:fixed;inset:0;background:#0009;z-index:30;align-items:flex-end;justify-content:center}
.sheet.open{display:flex}
.sheet .box{background:var(--card);color:var(--tx);width:100%;max-width:560px;max-height:84vh;overflow:auto;border-radius:20px 20px 0 0;padding:16px 16px 22px;box-sizing:border-box}
.sheet h2{margin:0 0 10px;font-size:19px}
.sheet .box p,.sheet .box li{line-height:1.5;font-size:15px}.sheet ol{padding-left:22px;margin:6px 0}
.sheet .cl{display:block;width:100%;margin-top:12px;padding:12px;border-radius:18px;border:1px solid var(--bd);background:var(--chip);font-size:15px}
.ov{position:fixed;inset:0;background:#000d;z-index:40;overflow:auto;text-align:center}
.ov img{max-width:96%;margin:64px auto 20px;background:#fff}
.ovb{position:fixed;top:0;left:0;right:0;background:#222;color:#fff;padding:12px;font-size:14px;z-index:41}
.ovb a,.ovb span{margin:0 10px;color:#fff}.ovb a{text-decoration:underline}
"""

PAGE_UI = r"""<div id="top">
<div id="sb"><span class="ic">🔍</span><input id="q" placeholder="Найти человека по имени" autocomplete="off"><div id="res"></div></div>
<button class="tb" id="png" title="Сохранить схему картинкой"><span>⬇️</span>Картинка</button>
<button class="tb" id="bHelp" title="Как пользоваться"><span>❔</span>Помощь</button>
</div>
<div id="bn"></div>
<div id="pan"></div>
<div id="hint">👆 Нажмите на человека, чтобы увидеть его родню. Масштаб: кнопки +/− справа внизу, щипок или колёсико. Двойное нажатие — весь вид.</div>
<div id="ctl"><button onclick="treeApi.zoom(1/1.4)" title="Приблизить" aria-label="Приблизить">+</button><button onclick="treeApi.zoom(1.4)" title="Отдалить" aria-label="Отдалить">&minus;</button><button onclick="treeApi.reset()" title="Показать всё древо" aria-label="Показать всё древо">&#8962;</button></div>
<div class="sheet" id="help"><div class="box"><h2>Как пользоваться</h2>
<ol><li><b>Нажмите на человека</b> — подсветится его родня, внизу появится карточка, а на схеме подписи, кем остальные ему приходятся.</li>
<li><b>Поиск</b> сверху: начните вводить имя и выберите человека из списка.</li>
<li><b>Связь между людьми:</b> в карточке нажмите «Показать связь…», затем на втором человеке.</li>
<li><b>Масштаб и сдвиг:</b> кнопки «+» и «−», щипок двумя пальцами или колёсико мыши; тянуть схему можно пальцем. «⌂» — показать всё древо.</li>
<li><b>Поколения:</b> кнопки «▲» и «▼» перемещают камеру к соседнему поколению. «✦» выключает анимации.</li>
<li><b>Картинка:</b> кнопка «⬇️» собирает схему в PNG.</li></ol>
<p><b>Обозначения.</b> ❤ — брак, 💔 — развод, ⚠ — кровосмесительный брак. Участники такого брака отмечены красным ником и подписью «ЖЕРТВА ИНЦЕСТА». Золотой пунктир вокруг карточки — кровные родственники, голубой точечный — родня по браку, пунктирная линия — приёмный родитель.</p>
<button class="cl">Понятно</button></div></div>
"""

PAGE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>__TITLE__</title>
<style>__CSS__</style></head><body>
<div id="wrap">__SVG__</div>
__UI__
<script>__SVGJS__</script>
<script>__JS__</script>
</body></html>
"""

PAGE_JS = r"""(function(){
var svg=document.getElementById('tree'),api=window.treeApi,NS='http://www.w3.org/2000/svg',HV=svg.getAttribute('viewBox');
var THEMES=__THEMES__;
var P={},NM={},RL={},VIC={},par={},kid={},step={},sp={},ex={},inc={},KIN={},E=[],M=[],hasFocus=false,GO={};
function ls(k,v){try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v);}catch(e){}return null;}
try{GO=JSON.parse(ls('ftg')||'{}')||{};}catch(e){GO={};}
function W(v){return(v||'').split(' ').filter(Boolean);}
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
function add(o,k,v){(o[k]=o[k]||{})[v]=1;}
function K(o,x){return Object.keys(o[x]||{});}
function G(g,m,f,n){return g==='m'?m:g==='f'?f:n;}
function gen(id){return GO[id]||P[id]||'';}
function isStep(c,p){return !!(step[c]&&step[c][p]);}
svg.querySelectorAll('.p').forEach(function(g){
  var id=g.getAttribute('data-id'),role='',nm=[];
  [].slice.call(g.querySelectorAll('text')).forEach(function(t){
    if(t.closest('.rt'))role=t.textContent;else if(!t.closest('.v')&&!t.closest('.kn'))nm.push(t.textContent);});
  P[id]=g.getAttribute('data-g')||'';NM[id]=nm.join(' ');RL[id]=role;VIC[id]=g.getAttribute('data-v')==='1';
  if(g.getAttribute('data-f')==='1')hasFocus=true;});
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
var tagFor=null,lastK=0,sel=null;
function scaleK(){var v=svg.getAttribute('viewBox').split(/[ ,]+/).map(Number),r=svg.getBoundingClientRect();return Math.max(v[2]/r.width,v[3]/r.height)||1;}
function clearTags(){svg.querySelectorAll('.rl').forEach(function(t){t.parentNode.removeChild(t);});
  svg.querySelectorAll('.rx,.rb,.rm').forEach(function(e){e.classList.remove('rx');e.classList.remove('rb');e.classList.remove('rm');});}
function hit(a,b){return a[0]<b[2]&&b[0]<a[2]&&a[1]<b[3]&&b[1]<a[3];}
function draw(F){
  clearTags();tagFor=F;if(!F)return;
  var R=roles(F),L=R.L,C=R.C,bg=svg.querySelector('rect').getAttribute('fill')||'#16181e',
      n=parseInt(bg.slice(1),16),lt=((n>>16)&255)+((n>>8)&255)+(n&255)>384,k=scaleK(),fs=Math.min(30,Math.max(16,14*k));lastK=k;
  var placed=[],items=[];
  svg.querySelectorAll('.p').forEach(function(g){var id=g.getAttribute('data-id');if(id===F||!(id in L))return;
    var r=g.querySelector('rect');items.push({g:g,id:id,x:+r.getAttribute('x'),y:+r.getAttribute('y'),w:+r.getAttribute('width'),h:+r.getAttribute('height')});});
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
    e.setAttribute('font-size',fs);e.setAttribute('fill',cat==='m'?(lt?'#00657f':'#6fd3f0'):(lt?'#8a5200':'#f2c14e'));
    e.setAttribute('stroke',bg);e.setAttribute('stroke-width',fs/4);e.setAttribute('paint-order','stroke');
    e.setAttribute('style','pointer-events:none');e.textContent=t;svg.appendChild(e);});
}
/* ── карточка человека ── */
var pan=$('pan'),hint=$('hint'),bn=$('bn'),linkFrom=null,lastId=null;
function chips(box,ids){ids.forEach(function(i){var c=el('span','chip'+(VIC[i]?' bad':''),NM[i]);c.onclick=function(){go(i);};box.appendChild(c);});}
function row(t,ids){if(!ids.length)return;var r=el('div','row');r.appendChild(el('b',null,t+': '));chips(r,ids);pan.appendChild(r);}
function go(id){api.pick(id);api.focus(id);}
function sibsOf(id){var r=[];K(par,id).forEach(function(p){r=r.concat(K(kid,p));});return r.filter(function(v,i,a){return a.indexOf(v)===i&&v!==id;});}
function cancelLink(){var was=linkFrom;linkFrom=null;bn.style.display='none';if(was&&lastId===was)show(was);}
function head(title,sub,vic){pan.innerHTML='';pan.className='';pan.style.display='block';hint.style.display='none';
  var x=el('button','x','×');x.title='Закрыть карточку';x.onclick=function(){cancelLink();api.reset();};pan.appendChild(x);
  var h=el('div','pn'+(vic?' bad':''),title);h.title='Нажмите, чтобы свернуть или развернуть карточку';h.onclick=function(){pan.classList.toggle('mini');};pan.appendChild(h);
  if(vic)pan.appendChild(el('div','vic','ЖЕРТВА ИНЦЕСТА'));
  if(sub)pan.appendChild(el('div','pr',sub));}
function show(id){
  if(!id){pan.style.display='none';hint.style.display='';return;}
  head(NM[id],RL[id]?'Роль в древе: '+RL[id]:'',VIC[id]);
  row('Родители',K(par,id));row('Супруг(а)',K(sp,id));row('Бывшие супруги',K(ex,id));row('Дети',K(kid,id));row('Братья и сёстры',sibsOf(id));
  row('Кровосмесительный брак с',K(inc,id));
  K(inc,id).forEach(function(o){if(!KIN[id+'|'+o])return;var bx=el('div','kin');
    bx.appendChild(el('b',null,'Кем супруги приходятся друг другу'));
    bx.appendChild(el('div',null,NM[id]+' — '+KIN[id+'|'+o]+' участника «'+NM[o]+'»'));
    bx.appendChild(el('div',null,NM[o]+' — '+KIN[o+'|'+id]+' участника «'+NM[id]+'»'));pan.appendChild(bx);});
  pan.appendChild(el('div','row mu','Предков: '+Object.keys(walk(id,par)).length+' · потомков: '+Object.keys(walk(id,kid)).length));
  var gr=el('div','row');gr.appendChild(el('b',null,'Пол для подписей: '));
  [['m','мужской'],['f','женский'],['n','нейтральный']].forEach(function(o){
    var c=el('span','chip'+((gen(id)||'')===o[0]?' on':''),o[1]);
    c.onclick=function(){if(GO[id]===o[0])delete GO[id];else GO[id]=o[0];ls('ftg',JSON.stringify(GO));show(id);draw(id);};gr.appendChild(c);});
  pan.appendChild(gr);
  var lg=el('div','row lg');lg.innerHTML='Рамки: <span class="k1">кровные родственники</span> <span class="k2">родня по браку</span>';pan.appendChild(lg);
  var b=el('button','go','🔗 Показать связь с другим человеком');
  b.onclick=function(){linkFrom=id;pan.style.display='none';bn.textContent='🔗 Нажмите на второго человека на схеме · отмена: нажать сюда';bn.style.display='block';};
  pan.appendChild(b);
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
var WAY={p:'⬆ на поколение вверх: к родителю',c:'⬇ на поколение вниз: к ребёнку',s:'❤ в сторону: через брак',x:'💔 в сторону: через бывший брак'};
function showPath(a,b){
  var s=path(a,b,false),viaEx=false;if(!s){s=path(a,b,true);viaEx=!!s;}
  head(NM[a]+' → '+NM[b]);
  if(!s){pan.appendChild(el('div','row','Связи в этом древе нет'));return;}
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
    if(KIN[v+'|'+u])r.appendChild(el('div','bad','⚠ Кровосмесительный брак: '+NM[v]+' ещё и '+KIN[v+'|'+u]+' участника «'+NM[u]+'»'));
    pan.appendChild(r);});
  draw(a);
}
function onSel(){
  var s=svg.querySelector('.p.sel'),id=s?s.getAttribute('data-id'):null;
  if(id===lastId)return;lastId=id;
  if(linkFrom&&id&&id!==linkFrom){var a=linkFrom;cancelLink();showPath(a,id);return;}
  cancelLink();show(id);if(!hasFocus)draw(id);
}
new MutationObserver(onSel).observe(svg,{attributes:true,attributeFilter:['class'],subtree:true});
bn.onclick=cancelLink;
document.addEventListener('keydown',function(e){if(e.key==='Escape'){cancelLink();}});
var rq=0;
new MutationObserver(function(){syncArt();if(hasFocus||!tagFor||rq||window.treeFlying)return;rq=requestAnimationFrame(function(){rq=0;
  var k=scaleK();if(Math.abs(k-lastK)/lastK>0.06)draw(tagFor);});}).observe(svg,{attributes:true,attributeFilter:['viewBox']});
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
/* ── стили оформления ── */
var HF=svg.getAttribute('font-family'),curStyle=null,art=document.createElementNS(NS,'svg');
art.setAttribute('id','art');art.setAttribute('preserveAspectRatio','xMidYMid slice');art.setAttribute('viewBox','0 0 1000 600');art.style.pointerEvents='none';
var bgRect=svg.querySelector('rect');svg.insertBefore(art,bgRect.nextSibling);
var BASE=((bgRect.getAttribute('fill')||'').toLowerCase()===THEMES.dark.bg)?'dark':'light',ROLEMAP={};
Object.keys(THEMES[BASE]).forEach(function(r){ROLEMAP[THEMES[BASE][r]]=r;});
function rng(s){return function(){s|=0;s=s+0x6D2B79F5|0;var t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296;};}
function hex2hsl(h){var r=parseInt(h.substr(1,2),16)/255,g=parseInt(h.substr(3,2),16)/255,b=parseInt(h.substr(5,2),16)/255,
  mx=Math.max(r,g,b),mn=Math.min(r,g,b),l=(mx+mn)/2,s=0,hh=0,d=mx-mn;
  if(d){s=l>.5?d/(2-mx-mn):d/(mx+mn);hh=mx===r?(g-b)/d+(g<b?6:0):mx===g?(b-r)/d+2:(r-g)/d+4;hh/=6;}return[hh,s,l];}
function hsl2hex(h,s,l){function f(n){var k=(n+h*12)%12,a=s*Math.min(l,1-l),v=l-a*Math.max(-1,Math.min(k-3,9-k,1));
  return('0'+Math.round(255*v).toString(16)).slice(-2);}return'#'+f(0)+f(8)+f(4);}
var SC={};
var STYLES=[
{id:'abyss',name:'Бездна',ico:'🫀',dark:true,eL:.55,eS:.4,art:'abyss',bio:true,font:"Georgia,'Noto Serif','DejaVu Serif',serif",
 c:{bg:'#0a0507',panel_fill:'#15090e',panel_line:'#3d1a25',box_fill:'#210d14',box_line:'#7e2733',focus_fill:'#3c1420',focus_line:'#e6a3ae',text:'#f2e1dc',muted:'#b0949c',edge:'#8e4a52',heart:'#d4455c',danger:'#ff5763',ex:'#6c768c',pair_fill:'#2b131c',pair_line:'#5d2a37'}}
];
function syncArt(){
  var m=svg.getScreenCTM();if(!m)return;var i=m.inverse(),pt=svg.createSVGPoint(),r=document.documentElement;
  pt.x=0;pt.y=0;var a=pt.matrixTransform(i);pt.x=r.clientWidth;pt.y=r.clientHeight;var b=pt.matrixTransform(i);
  [art,bgRect].forEach(function(e){e.setAttribute('x',a.x);e.setAttribute('y',a.y);e.setAttribute('width',b.x-a.x);e.setAttribute('height',b.y-a.y);});
}
function applyStyle(id){
  var S=STYLES.filter(function(x){return x.id===id;})[0]||STYLES[BASE==='dark'?1:0];curStyle=S;
  svg.querySelectorAll('rect,text,polyline,polygon,circle').forEach(function(e){
    if(e.closest('#art')||e.closest('defs')||e.classList.contains('rl')||e.classList.contains('bx'))return;
    ['fill','stroke'].forEach(function(a){
      var k='data-o'+a;
      if(!e.hasAttribute(k)){var v=e.getAttribute(a);if(!v||v.charAt(0)!=='#')return;e.setAttribute(k,v.toLowerCase());}
      var o=e.getAttribute(k),r=ROLEMAP[o],n;
      if(e.tagName==='text'&&o==='#ffffff')return;
      if(r){n=S.c[r];if(r==='panel_fill'&&a==='fill')e.setAttribute('fill-opacity',S.art==='none'?'1':'.7');}
      else if(S.bio){var h=hex2hsl(o);n=(e.tagName==='rect'&&a==='fill')?'#251019':BIOPAL[Math.floor(h[0]*BIOPAL.length)%BIOPAL.length];}
      else{var h=hex2hsl(o);n=(e.tagName==='rect'&&a==='fill')?hsl2hex(h[0],.3,S.dark?.24:.88):hsl2hex(h[0],S.eS,S.eL);}
      e.setAttribute(a,n);});});
  art.innerHTML=(SC[S.art]||SC.none)();
  svg.setAttribute('font-family',S.font||HF);
  var c=S.c,st=document.documentElement.style;
  st.setProperty('--bg',c.bg);st.setProperty('--card',c.box_fill);st.setProperty('--tx',c.text);st.setProperty('--mu',c.muted);
  st.setProperty('--bd',c.box_line);st.setProperty('--ac',c.focus_line);st.setProperty('--chip',c.pair_fill);st.setProperty('--dg',c.danger);
  st.setProperty('--hot',S.dark?'#ffd54a':'#a85f00');
  document.body.style.background=c.bg;
  dress(S);
  syncArt();if(tagFor)draw(tagFor);
}
var hlp=$('help');
function sheet(s,on){s.classList.toggle('open',on);}
$('bHelp').onclick=function(){sheet(hlp,true);};
document.querySelectorAll('.sheet').forEach(function(s){s.onclick=function(e){if(e.target===s||e.target.classList.contains('cl'))sheet(s,false);};});
document.addEventListener('click',function(e){if(!e.target.closest('#sb'))res.innerHTML='';});
/* ── PNG: картинка поверх страницы, её можно сохранить долгим нажатием ── */
$('png').onclick=function(){
  var c=svg.cloneNode(true);c.setAttribute('viewBox',HV);
  c.classList.remove('dim');
  var v=HV.split(' ');
  [c.querySelector('#art'),c.querySelector('rect')].forEach(function(e){e.setAttribute('x',v[0]);e.setAttribute('y',v[1]);e.setAttribute('width',v[2]);e.setAttribute('height',v[3]);});
  c.querySelectorAll('.fxs').forEach(function(t){t.parentNode.removeChild(t);});
  c.querySelectorAll('.live,.br').forEach(function(e){e.classList.remove('live');e.classList.remove('br');});
  c.querySelectorAll('.rl').forEach(function(t){t.parentNode.removeChild(t);});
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
window.addEventListener('resize',syncArt);
__BIO__
applyStyle('abyss');
__FX__
intro(function(){fx.enter();if(ls('ftseen')===null){ls('ftseen','1');sheet(hlp,true);}});
})();
"""


def build_page(title, svg_markup, svg_js, themes):
    """Собирает страницу. themes: {"light": {роль: "#hex"}, "dark": {...}} из family_image.THEMES."""
    js = PAGE_JS.replace("__BIO__", BIO_JS).replace("__FX__", FX_JS).replace("__THEMES__", json.dumps(themes))
    return (PAGE_TEMPLATE.replace("__TITLE__", title).replace("__CSS__", PAGE_CSS + BIO_CSS + FX_CSS)
            .replace("__SVG__", svg_markup).replace("__UI__", PAGE_UI + BIO_UI + FX_UI)
            .replace("__SVGJS__", svg_js).replace("__JS__", js))
