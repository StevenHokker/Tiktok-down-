# -*- coding: utf-8 -*-
"""HTML-страница семейного древа: интерфейс, стили оформления и скрипты.

Страница одна, без внешних файлов и сети. Внутри: поиск, панель кнопок (стиль, картинка,
помощь), карточка человека, поиск связи между людьми, 9 стилей оформления («Бездна» по умолчанию, светлая, тёмная и
тематические с рисунками, нарисованными прямо в SVG). Участники кровосмесительного брака
получают красный ник и подпись «ЖЕРТВА ИНЦЕСТА» (рисуется в family_image.py).
"""

import json

from fun_commands.family_bio import BIO_CSS, BIO_JS, BIO_UI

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
.tb:active,.go:active,.sw:active{transform:scale(.97)}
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
#sgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.sw{border:2px solid transparent;border-radius:14px;background:var(--chip);padding:8px;text-align:left;display:flex;flex-direction:column;gap:6px;font-size:15px}
.sw.on{border-color:var(--ac)}
.sw .prev{height:46px;border-radius:9px;border:2px solid}
.ov{position:fixed;inset:0;background:#000d;z-index:40;overflow:auto;text-align:center}
.ov img{max-width:96%;margin:64px auto 20px;background:#fff}
.ovb{position:fixed;top:0;left:0;right:0;background:#222;color:#fff;padding:12px;font-size:14px;z-index:41}
.ovb a,.ovb span{margin:0 10px;color:#fff}.ovb a{text-decoration:underline}
"""

PAGE_UI = r"""<div id="top">
<div id="sb"><span class="ic">🔍</span><input id="q" placeholder="Найти человека по имени" autocomplete="off"><div id="res"></div></div>
<button class="tb" id="bStyle" title="Сменить оформление"><span>🎨</span>Стиль</button>
<button class="tb" id="png" title="Сохранить схему картинкой"><span>⬇️</span>Картинка</button>
<button class="tb" id="bHelp" title="Как пользоваться"><span>❔</span>Помощь</button>
</div>
<div id="bn"></div>
<div id="pan"></div>
<div id="hint">👆 Нажмите на человека, чтобы увидеть его родню. Масштаб: кнопки +/− справа внизу, щипок или колёсико. Двойное нажатие — весь вид.</div>
<div id="ctl"><button onclick="treeApi.zoom(1/1.4)" title="Приблизить" aria-label="Приблизить">+</button><button onclick="treeApi.zoom(1.4)" title="Отдалить" aria-label="Отдалить">&minus;</button><button onclick="treeApi.reset()" title="Показать всё древо" aria-label="Показать всё древо">&#8962;</button></div>
<div class="sheet" id="sty"><div class="box"><h2>🎨 Стиль оформления</h2><div id="sgrid"></div><button class="cl">Готово</button></div></div>
<div class="sheet" id="help"><div class="box"><h2>Как пользоваться</h2>
<ol><li><b>Нажмите на человека</b> — подсветится его родня, внизу появится карточка, а на схеме подписи, кем остальные ему приходятся.</li>
<li><b>Поиск</b> сверху: начните вводить имя и выберите человека из списка.</li>
<li><b>Связь между людьми:</b> в карточке нажмите «Показать связь…», затем на втором человеке.</li>
<li><b>Масштаб и сдвиг:</b> кнопки «+» и «−», щипок двумя пальцами или колёсико мыши; тянуть схему можно пальцем. «⌂» — показать всё древо.</li>
<li><b>Стиль:</b> кнопка «🎨» меняет оформление (светлое, тёмное и тематические с рисунками). Выбор запоминается.</li>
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
new MutationObserver(function(){syncArt();if(hasFocus||!tagFor||rq)return;rq=requestAnimationFrame(function(){rq=0;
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
function flower(x,y,r,c1,c2){var s='';for(var i=0;i<5;i++){var a=i*1.2566+.3;s+='<circle cx="'+(x+Math.cos(a)*r*.62).toFixed(1)+'" cy="'+(y+Math.sin(a)*r*.62).toFixed(1)+'" r="'+(r*.5).toFixed(1)+'" fill="'+c1+'" stroke="'+c2+'" stroke-width="1"/>';}
  return s+'<circle cx="'+x+'" cy="'+y+'" r="'+(r*.22).toFixed(1)+'" fill="#ffd54a"/>';}
var SC={
none:function(){return'';},
parchment:function(){return'<defs><radialGradient id="a1" cx="50%" cy="45%" r="78%"><stop offset="0" stop-color="#f9f0d8"/><stop offset="1" stop-color="#d9c08a"/></radialGradient>'+
 '<pattern id="a2" width="44" height="44" patternUnits="userSpaceOnUse"><path d="M22 5L39 22L22 39L5 22Z" fill="none" stroke="#9c7a3c" stroke-opacity=".16"/><circle cx="22" cy="22" r="1.6" fill="#9c7a3c" fill-opacity=".18"/></pattern>'+
 '<radialGradient id="a3" cx="50%" cy="50%" r="72%"><stop offset=".6" stop-color="#6b4a1a" stop-opacity="0"/><stop offset="1" stop-color="#5a3c12" stop-opacity=".38"/></radialGradient></defs>'+
 '<rect width="1000" height="600" fill="url(#a1)"/><rect width="1000" height="600" fill="url(#a2)"/><rect width="1000" height="600" fill="url(#a3)"/>'+
 '<g fill="none" stroke="#8a6a35" stroke-width="3" stroke-linecap="round" opacity=".7"><path d="M24 130C24 66 66 24 130 24"/><path d="M976 130C976 66 934 24 870 24"/><path d="M24 470C24 534 66 576 130 576"/><path d="M976 470C976 534 934 576 870 576"/>'+
 '<path d="M44 110C44 74 74 44 110 44" stroke-width="1.5"/><path d="M956 110C956 74 926 44 890 44" stroke-width="1.5"/><path d="M44 490C44 526 74 556 110 556" stroke-width="1.5"/><path d="M956 490C956 526 926 556 890 556" stroke-width="1.5"/></g>';},
forest:function(){var r=rng(7),s='<defs><linearGradient id="a1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#eaf6df"/><stop offset="1" stop-color="#b5dba8"/></linearGradient>'+
 '<radialGradient id="a2"><stop offset="0" stop-color="#fffbd0" stop-opacity=".95"/><stop offset="1" stop-color="#fffbd0" stop-opacity="0"/></radialGradient></defs>'+
 '<rect width="1000" height="600" fill="url(#a1)"/><circle cx="820" cy="110" r="150" fill="url(#a2)"/><circle cx="820" cy="110" r="46" fill="#fff6b8"/>'+
 '<path d="M0 420Q180 350 380 410T760 400T1000 380V600H0Z" fill="#9fcf8e"/><path d="M0 470Q220 410 460 465T1000 450V600H0Z" fill="#7fb86f"/><path d="M0 530Q260 490 520 530T1000 520V600H0Z" fill="#5a9a52"/>';
 for(var i=0;i<22;i++){var x=r()*1000,y=470+r()*120,h=50+r()*70,w=h*.55,c=r()>.5?'#2f6b3a':'#3b7d45';
  s+='<rect x="'+(x-3)+'" y="'+y+'" width="6" height="'+h*.25+'" fill="#5b3b22"/>';
  for(var k=0;k<3;k++){var ty=y-k*h*.22;s+='<polygon points="'+x+','+(ty-h*.45)+' '+(x-w*(1-k*.18))+','+ty+' '+(x+w*(1-k*.18))+','+ty+'" fill="'+c+'"/>';}}
 for(i=0;i<18;i++){s+='<ellipse cx="'+(r()*1000).toFixed(0)+'" cy="'+(r()*420).toFixed(0)+'" rx="9" ry="4" transform="rotate('+(r()*180|0)+' '+(r()*1000|0)+' '+(r()*400|0)+')" fill="#7fb86f" opacity=".45"/>';}
 return s;},
space:function(){var r=rng(21),s='<defs><linearGradient id="a1" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#090722"/><stop offset=".6" stop-color="#1d0f4a"/><stop offset="1" stop-color="#34185e"/></linearGradient>'+
 '<radialGradient id="a2"><stop offset="0" stop-color="#7a3cff" stop-opacity=".45"/><stop offset="1" stop-color="#7a3cff" stop-opacity="0"/></radialGradient>'+
 '<radialGradient id="a3"><stop offset="0" stop-color="#ff4fa3" stop-opacity=".35"/><stop offset="1" stop-color="#ff4fa3" stop-opacity="0"/></radialGradient>'+
 '<linearGradient id="a4" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffb36b"/><stop offset="1" stop-color="#c0467d"/></linearGradient></defs>'+
 '<rect width="1000" height="600" fill="url(#a1)"/><circle cx="220" cy="180" r="260" fill="url(#a2)"/><circle cx="760" cy="420" r="300" fill="url(#a3)"/>';
 for(var i=0;i<150;i++){s+='<circle cx="'+(r()*1000).toFixed(0)+'" cy="'+(r()*600).toFixed(0)+'" r="'+(0.6+r()*1.6).toFixed(1)+'" fill="#fff" opacity="'+(0.35+r()*.65).toFixed(2)+'"/>';}
 s+='<g transform="translate(860 470)"><ellipse rx="120" ry="26" transform="rotate(-18)" fill="none" stroke="#ffd9a0" stroke-opacity=".5" stroke-width="7"/><circle r="62" fill="url(#a4)"/><ellipse rx="120" ry="26" transform="rotate(-18)" fill="none" stroke="#ffd9a0" stroke-opacity=".8" stroke-width="5" stroke-dasharray="190 400" stroke-dashoffset="-95"/></g>';
 return s+'<path transform="translate(130 110) rotate(-20)" d="M0,-42A42,42 0 1,0 0,42A31,42 0 1,1 0,-42Z" fill="#fff3c4"/>';},
sakura:function(){var r=rng(5),s='<defs><linearGradient id="a1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff3f7"/><stop offset="1" stop-color="#ffcfdf"/></linearGradient></defs><rect width="1000" height="600" fill="url(#a1)"/>'+
 '<g fill="none" stroke="#6b3f35" stroke-linecap="round"><path d="M1010 40C860 70 760 60 640 130C560 175 520 160 440 215" stroke-width="12"/><path d="M820 66C800 120 770 150 740 190" stroke-width="6"/><path d="M640 130C640 190 600 225 560 255" stroke-width="5"/><path d="M700 100C690 60 660 36 620 24" stroke-width="5"/></g>';
 var pts=[[980,50],[930,62],[880,70],[820,70],[790,110],[760,150],[740,190],[700,98],[660,40],[625,26],[660,132],[620,160],[580,180],[560,255],[520,160],[470,200],[440,214],[900,58]];
 pts.forEach(function(p,i){s+=flower(p[0],p[1],15+(i%3)*3,'#ffc4d8','#ff93b8');});
 for(var i=0;i<36;i++){var x=r()*1000|0,y=r()*600|0;s+='<ellipse cx="'+x+'" cy="'+y+'" rx="9" ry="5" transform="rotate('+(r()*180|0)+' '+x+' '+y+')" fill="#ffb7cf" opacity="'+(0.45+r()*.4).toFixed(2)+'"/>';}
 return s;},
sea:function(){var r=rng(11),s='<defs><linearGradient id="a1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#dff4ff"/><stop offset=".55" stop-color="#9dd5f2"/><stop offset="1" stop-color="#4aa3d8"/></linearGradient>'+
 '<radialGradient id="a2"><stop offset="0" stop-color="#fff6bf" stop-opacity=".9"/><stop offset="1" stop-color="#fff6bf" stop-opacity="0"/></radialGradient></defs><rect width="1000" height="600" fill="url(#a1)"/>'+
 '<circle cx="200" cy="120" r="140" fill="url(#a2)"/><circle cx="200" cy="120" r="44" fill="#fff3a8"/>'+
 '<g fill="#fff" opacity=".85"><ellipse cx="620" cy="110" rx="80" ry="22"/><ellipse cx="670" cy="96" rx="52" ry="22"/><ellipse cx="840" cy="190" rx="70" ry="18"/><ellipse cx="880" cy="178" rx="42" ry="18"/></g>';
 function wave(y,a,f,ph,c,o){var d='M0 600L0 '+y;for(var x=0;x<=1000;x+=10){d+='L'+x+' '+(y+Math.sin(x*f+ph)*a).toFixed(1);}return'<path d="'+d+'L1000 600Z" fill="'+c+'" opacity="'+o+'"/>';}
 s+=wave(400,14,.012,0,'#5fb4e6',.55)+'<g transform="translate(560 372)"><path d="M0 0L60 0L48 18L12 18Z" fill="#7a4b2a"/><path d="M30 -4L30 -70L-2 -8Z" fill="#fff"/><path d="M34 -4L34 -56L58 -8Z" fill="#ffd2d9"/></g>'+
 wave(450,16,.016,1.5,'#3f98d0',.7)+wave(510,14,.02,3,'#2a78b4',.85);
 for(var i=0;i<14;i++){s+='<circle cx="'+(r()*1000|0)+'" cy="'+(430+r()*160|0)+'" r="'+(2+r()*5).toFixed(1)+'" fill="none" stroke="#fff" stroke-opacity=".5"/>';}
 return s;},
neon:function(){var r=rng(3),s='<defs><linearGradient id="a1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d0025"/><stop offset=".6" stop-color="#2d0a52"/><stop offset="1" stop-color="#5a1257"/></linearGradient>'+
 '<linearGradient id="a2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe14a"/><stop offset="1" stop-color="#ff3fa0"/></linearGradient></defs><rect width="1000" height="600" fill="url(#a1)"/>';
 for(var i=0;i<50;i++){s+='<circle cx="'+(r()*1000|0)+'" cy="'+(r()*300|0)+'" r="'+(0.6+r()*1.2).toFixed(1)+'" fill="#fff" opacity="'+(0.3+r()*.6).toFixed(2)+'"/>';}
 s+='<circle cx="500" cy="330" r="130" fill="url(#a2)"/>';
 for(i=0;i<6;i++){s+='<rect x="360" y="'+(350+i*20)+'" width="280" height="'+(3+i*2)+'" fill="#2a0a52"/>';}
 var x=0;while(x<1000){var w=40+r()*60|0,h=60+r()*150|0;s+='<rect x="'+x+'" y="'+(450-h)+'" width="'+w+'" height="'+h+'" fill="#0b0220"/>';
  for(var k=0;k<Math.floor(h/26);k++){if(r()>.45)s+='<rect x="'+(x+8+(r()*(w-24)|0))+'" y="'+(450-h+10+k*22)+'" width="6" height="8" fill="'+(r()>.5?'#ff3fd0':'#3ff0ff')+'" opacity=".85"/>';}x+=w+4;}
 s+='<rect x="0" y="450" width="1000" height="150" fill="#16043a"/><g stroke="#ff3fd0" stroke-opacity=".7" stroke-width="1.5">';
 for(i=0;i<8;i++){var yy=450+Math.pow(i/7,2)*150;s+='<line x1="0" y1="'+yy.toFixed(0)+'" x2="1000" y2="'+yy.toFixed(0)+'"/>';}
 for(i=-10;i<=10;i++){s+='<line x1="500" y1="450" x2="'+(500+i*140)+'" y2="600"/>';}
 return s+'</g>';}
};
var STYLES=[
{id:'abyss',name:'Бездна',ico:'🫀',dark:true,eL:.55,eS:.4,art:'abyss',bio:true,font:"Georgia,'Noto Serif','DejaVu Serif',serif",
 c:{bg:'#0a0507',panel_fill:'#15090e',panel_line:'#3d1a25',box_fill:'#210d14',box_line:'#7e2733',focus_fill:'#3c1420',focus_line:'#e6a3ae',text:'#f2e1dc',muted:'#b0949c',edge:'#8e4a52',heart:'#d4455c',danger:'#ff5763',ex:'#6c768c',pair_fill:'#2b131c',pair_line:'#5d2a37'}},
{id:'light',name:'Светлая',ico:'☀️',dark:false,eL:.42,eS:.45,art:'none',c:THEMES.light},
{id:'dark',name:'Тёмная',ico:'🌙',dark:true,eL:.7,eS:.5,art:'none',c:THEMES.dark},
{id:'parchment',name:'Пергамент',ico:'📜',dark:false,eL:.36,eS:.42,art:'parchment',font:"Georgia,'DejaVu Serif','Times New Roman',serif",
 c:{bg:'#efe2c0',panel_fill:'#f3e8c9',panel_line:'#cdb98a',box_fill:'#fbf3dc',box_line:'#a98a4f',focus_fill:'#ffe9a8',focus_line:'#b9770e',text:'#3b2a14',muted:'#7a6240',edge:'#7b5b34',heart:'#b3261e',danger:'#c62828',ex:'#9a8e78',pair_fill:'#ecdcae',pair_line:'#c9b07a'}},
{id:'forest',name:'Лес',ico:'🌲',dark:false,eL:.32,eS:.5,art:'forest',
 c:{bg:'#cfe8c8',panel_fill:'#e4f3df',panel_line:'#8fbf86',box_fill:'#f7fff2',box_line:'#4f8a47',focus_fill:'#fff3b8',focus_line:'#d19a00',text:'#1f3a1b',muted:'#4f6f4a',edge:'#3f6f3a',heart:'#d83a5c',danger:'#d32f2f',ex:'#8a9a86',pair_fill:'#dff0d6',pair_line:'#9fcf94'}},
{id:'space',name:'Космос',ico:'🪐',dark:true,eL:.72,eS:.6,art:'space',
 c:{bg:'#0d0b2a',panel_fill:'#1a1745',panel_line:'#4b43a0',box_fill:'#1f1b52',box_line:'#7c72e8',focus_fill:'#4a3a10',focus_line:'#ffd54a',text:'#f1eeff',muted:'#b3acf0',edge:'#9d95f5',heart:'#ff6fa5',danger:'#ff5252',ex:'#8a86b5',pair_fill:'#2a2570',pair_line:'#5a52c8'}},
{id:'sakura',name:'Сакура',ico:'🌸',dark:false,eL:.44,eS:.45,art:'sakura',
 c:{bg:'#ffe3ec',panel_fill:'#fff0f5',panel_line:'#f2a7bf',box_fill:'#fffafc',box_line:'#e58aa8',focus_fill:'#fff1b8',focus_line:'#d99a00',text:'#4a2233',muted:'#8c5a70',edge:'#b0607e',heart:'#e0245e',danger:'#d32f2f',ex:'#a89aa2',pair_fill:'#ffe0ea',pair_line:'#f0a9c0'}},
{id:'sea',name:'Море',ico:'🌊',dark:false,eL:.34,eS:.55,art:'sea',
 c:{bg:'#bfe6fa',panel_fill:'#e3f4fd',panel_line:'#78b8e0',box_fill:'#f5fbff',box_line:'#3d8fc4',focus_fill:'#fff2b0',focus_line:'#d99a00',text:'#0e2f4a',muted:'#3d6585',edge:'#2f6f9f',heart:'#e8426a',danger:'#d32f2f',ex:'#8a9fb0',pair_fill:'#d6ecfa',pair_line:'#7fbbe3'}},
{id:'neon',name:'Неон',ico:'🌆',dark:true,eL:.66,eS:.9,art:'neon',
 c:{bg:'#150a30',panel_fill:'#1f1045',panel_line:'#7a2fd0',box_fill:'#231152',box_line:'#ff3fd0',focus_fill:'#3f3300',focus_line:'#ffe14a',text:'#f4eaff',muted:'#c3a8f5',edge:'#3ff0ff',heart:'#ff3fa0',danger:'#ff5c5c',ex:'#8f7fc0',pair_fill:'#321a70',pair_line:'#8a43e0'}}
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
  syncArt();if(tagFor)draw(tagFor);buildSty();
}
var sty=$('sty'),hlp=$('help');
function buildSty(){
  var g=$('sgrid');g.innerHTML='';
  STYLES.forEach(function(S){
    var b=el('button','sw'+(curStyle&&curStyle.id===S.id?' on':''));
    var sw=el('div','prev');sw.style.background='linear-gradient(135deg,'+S.c.bg+' 0%,'+S.c.box_fill+' 55%,'+S.c.heart+' 100%)';sw.style.borderColor=S.c.box_line;
    b.appendChild(sw);b.appendChild(el('span',null,S.ico+' '+S.name));
    b.onclick=function(){ls('ftstyle',S.id);applyStyle(S.id);};g.appendChild(b);});
}
function sheet(s,on){s.classList.toggle('open',on);}
$('bStyle').onclick=function(){sheet(sty,true);};
$('bHelp').onclick=function(){sheet(hlp,true);};
document.querySelectorAll('.sheet').forEach(function(s){s.onclick=function(e){if(e.target===s||e.target.classList.contains('cl'))sheet(s,false);};});
document.addEventListener('click',function(e){if(!e.target.closest('#sb'))res.innerHTML='';});
/* ── PNG: картинка поверх страницы, её можно сохранить долгим нажатием ── */
$('png').onclick=function(){
  var c=svg.cloneNode(true);c.setAttribute('viewBox',HV);
  c.classList.remove('dim');
  var v=HV.split(' ');
  [c.querySelector('#art'),c.querySelector('rect')].forEach(function(e){e.setAttribute('x',v[0]);e.setAttribute('y',v[1]);e.setAttribute('width',v[2]);e.setAttribute('height',v[3]);});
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
var saved=ls('ftstyle');applyStyle(saved||'abyss');
intro(function(){if(ls('ftseen')===null){ls('ftseen','1');sheet(hlp,true);}});
})();
"""


def build_page(title, svg_markup, svg_js, themes):
    """Собирает страницу. themes: {"light": {роль: "#hex"}, "dark": {...}} из family_image.THEMES."""
    js = PAGE_JS.replace("__BIO__", BIO_JS).replace("__THEMES__", json.dumps(themes))
    return (PAGE_TEMPLATE.replace("__TITLE__", title).replace("__CSS__", PAGE_CSS + BIO_CSS)
            .replace("__SVG__", svg_markup).replace("__UI__", PAGE_UI + BIO_UI)
            .replace("__SVGJS__", svg_js).replace("__JS__", js))
