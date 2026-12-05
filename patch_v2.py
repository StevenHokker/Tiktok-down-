#!/usr/bin/env python3
# Патч v2: другая подсветка дальней родни (рамка: кровные — жёлтая пунктирная,
# по браку — голубая точечная), подписи без наложений и читаемые при любом масштабе,
# бывшие супруги отдельно от действующих, ручной выбор пола в карточке,
# «найти связь» называет родство, больше видов родства, надёжное сохранение PNG.
# Нужны patch_tree.py, patch_relatives.py и patch_roles.py. Запуск из папки бота:
#   python patch_v2.py
import re, shutil, sys

FI = "fun_commands/family_image.py"
MA = "fun_commands/marriage.py"
MARK = "HTML_POLISH_V2"

NEW_JS = '''(function(){
var svg=document.getElementById('tree'),api=window.treeApi,NS='http://www.w3.org/2000/svg',HV=svg.getAttribute('viewBox');
var P={},NM={},RL={},par={},kid={},step={},sp={},ex={},E=[],M=[],hasFocus=false,GO={};
try{GO=JSON.parse(localStorage.getItem('ftg')||'{}')||{};}catch(e){GO={};}
function W(v){return(v||'').split(' ').filter(Boolean);}
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
function add(o,k,v){(o[k]=o[k]||{})[v]=1;}
function K(o,x){return Object.keys(o[x]||{});}
function G(g,m,f,n){return g==='m'?m:g==='f'?f:n;}
function gen(id){return GO[id]||P[id]||'';}
function isStep(c,p){return !!(step[c]&&step[c][p]);}
svg.querySelectorAll('.p').forEach(function(g){
  var id=g.getAttribute('data-id'),t=[].slice.call(g.querySelectorAll('text')),role='';
  if(t.length>1&&t[t.length-1].getAttribute('fill')!==t[0].getAttribute('fill'))role=t.pop().textContent;
  P[id]=g.getAttribute('data-g')||'';NM[id]=t.map(function(x){return x.textContent;}).join(' ');RL[id]=role;
  if(g.getAttribute('data-f')==='1')hasFocus=true;});
svg.querySelectorAll('.e').forEach(function(e){var c=e.getAttribute('data-c');E.push({el:e,c:c,ps:W(e.getAttribute('data-p'))});
  W(e.getAttribute('data-p')).forEach(function(p){if(c in P&&p in P){add(par,c,p);add(kid,p,c);}});
  W(e.getAttribute('data-s')).forEach(function(p){add(step,c,p);});});
svg.querySelectorAll('.m').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');
  if(!(a in P&&b in P))return;var x=m.getAttribute('data-k')==='x';M.push({el:m,a:a,b:b});
  if(x){add(ex,a,b);add(ex,b,a);}else{add(sp,a,b);add(sp,b,a);}});
svg.querySelectorAll('.pp').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');if(a in P&&b in P)M.push({el:m,a:a,b:b});});
function walk(F,rel){var out={},seen={},fr=[F],d=0;seen[F]=1;
  while(fr.length&&d<8){d++;var nx=[];fr.forEach(function(u){K(rel,u).forEach(function(v){if(!seen[v]){seen[v]=1;out[v]=d;nx.push(v);}});});fr=nx;}
  return out;}
var GEN={'шурин':'шурина','свояченица':'свояченицы','деверь':'деверя','золовка':'золовки'};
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
  Object.keys(desc).forEach(function(k){var p=K(sp,k)[0];if(p&&desc[k]===1)put(p,G(gen(p),'зять','невестка','супруг(а) ребёнка'),'m');});
  ss.forEach(function(s){
    var spp=K(par,s);
    spp.forEach(function(p){put(p,fg==='m'?G(gen(p),'тесть','тёща','родитель жены'):fg==='f'?G(gen(p),'свёкор','свекровь','родитель мужа'):G(gen(p),'родитель супруга','родитель супруги','родитель супруга(и)'),'m');});
    Object.keys(P).forEach(function(o){
      if(o===F||ss.indexOf(o)>=0)return;
      if(!K(par,o).some(function(x){return spp.indexOf(x)>=0;}))return;
      var t=fg==='m'?G(gen(o),'шурин','свояченица','брат/сестра жены'):fg==='f'?G(gen(o),'деверь','золовка','брат/сестра мужа'):G(gen(o),'брат супруга(и)','сестра супруга(и)','брат/сестра супруга(и)');
      put(o,t,'m');
      K(kid,o).forEach(function(n){put(n,G(gen(n),'племянник','племянница','племянник/племянница')+' '+(fg==='m'?'жены':fg==='f'?'мужа':'супруга(и)'),'m');});
      var q=K(sp,o)[0];
      if(q)put(q,(fg==='m'&&gen(o)==='f'&&gen(q)==='m')?'свояк':pw(q)+' '+(GEN[t]||t),'m');});});
  sibs.forEach(function(s){var p=K(sp,s)[0];
    if(p)put(p,G(gen(p),'зять','невестка','супруг(а) брата/сестры'),'m');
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
    if(desc[k]===1){K(par,p).forEach(function(x){if(x!==F&&ss.indexOf(x)<0)put(x,G(gen(x),'сват','сватья','сват/сватья'),'m');});}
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
/* ── карточка ── */
var pan=$('pan'),hint=$('hint'),linkFrom=null,lastId=null;
function chips(box,ids){ids.forEach(function(i){var c=el('span','chip',NM[i]);c.onclick=function(){go(i);};box.appendChild(c);});}
function row(t,ids){if(!ids.length)return;var r=el('div','row');r.appendChild(el('b',null,t+': '));chips(r,ids);pan.appendChild(r);}
function go(id){api.pick(id);api.focus(id);}
function sibsOf(id){var r=[];K(par,id).forEach(function(p){r=r.concat(K(kid,p));});return r.filter(function(v,i,a){return a.indexOf(v)===i&&v!==id;});}
function head(title,sub){pan.innerHTML='';pan.style.display='block';hint.style.display='none';
  var x=el('span','x','×');x.onclick=function(){api.reset();};pan.appendChild(x);
  var h=el('div','pn',title);h.onclick=function(){pan.classList.toggle('mini');};pan.appendChild(h);
  if(sub)pan.appendChild(el('div','pr',sub));}
function show(id){
  if(!id){pan.style.display='none';hint.style.display='';return;}
  head(NM[id],RL[id]);
  row('Родители',K(par,id));row('Супруг(а)',K(sp,id));row('Бывшие',K(ex,id));row('Дети',K(kid,id));row('Братья/сёстры',sibsOf(id));
  pan.appendChild(el('div','row','Предков: '+Object.keys(walk(id,par)).length+' · потомков: '+Object.keys(walk(id,kid)).length));
  var gr=el('div','row');gr.appendChild(el('b',null,'Пол: '));
  [['m','муж.'],['f','жен.'],['n','нейтр.']].forEach(function(o){
    var c=el('span','chip'+((gen(id)||'')===o[0]?' on':''),o[1]);
    c.onclick=function(){if(GO[id]===o[0])delete GO[id];else GO[id]=o[0];
      try{localStorage.setItem('ftg',JSON.stringify(GO));}catch(e){}
      show(id);draw(id);};gr.appendChild(c);});
  pan.appendChild(gr);
  var lg=el('div','row lg');lg.innerHTML='<span class="k1">рамка · кровные</span> <span class="k2">рамка · по браку</span>';pan.appendChild(lg);
  var b=el('button','go','Найти связь с…');
  b.onclick=function(){linkFrom=id;pan.appendChild(el('div','row hot','Нажми на второго человека'));b.style.display='none';};
  pan.appendChild(b);
}
function path(a,b,useEx){
  var prev={};prev[a]=null;var q=[a];
  function nbr(u){var r=[];K(par,u).forEach(function(v){r.push([v,'p']);});K(kid,u).forEach(function(v){r.push([v,'c']);});K(sp,u).forEach(function(v){r.push([v,'s']);});
    if(useEx)K(ex,u).forEach(function(v){r.push([v,'x']);});return r;}
  while(q.length){var u=q.shift();if(u===b)break;nbr(u).forEach(function(x){if(!(x[0] in prev)){prev[x[0]]=[u,x[1]];q.push(x[0]);}});}
  if(!(b in prev))return null;var s=[],v=b;while(prev[v]){s.unshift([prev[v][0],v,prev[v][1]]);v=prev[v][0];}return s;
}
var LBL={c:'ребёнок',p:'родитель',s:'супруг(а)',x:'бывший(ая) супруг(а)'};
function showPath(a,b){
  var s=path(a,b,false),viaEx=false;if(!s){s=path(a,b,true);viaEx=!!s;}
  head(NM[a]+' → '+NM[b]);
  if(!s){pan.appendChild(el('div','row','Связи в этом древе нет'));return;}
  var who=roles(a).L[b];
  pan.appendChild(el('div','pr',(who?NM[b]+' — '+who+' для '+NM[a]+'. ':'')+'Шагов: '+s.length+(viaEx?' (через бывший брак)':'')));
  svg.querySelectorAll('.hl').forEach(function(e){e.classList.remove('hl');});
  s.forEach(function(st,i){
    var u=st[0],v=st[1],t=st[2];
    svg.querySelector('.p[data-id="'+u+'"]').classList.add('hl');svg.querySelector('.p[data-id="'+v+'"]').classList.add('hl');
    if(t==='s'||t==='x')M.forEach(function(m){if((m.a===u&&m.b===v)||(m.a===v&&m.b===u))m.el.classList.add('hl');});
    else E.forEach(function(e){if((e.c===v&&e.ps.indexOf(u)>=0)||(e.c===u&&e.ps.indexOf(v)>=0))e.el.classList.add('hl');});
    var r=el('div','row',(i+1)+'. '+NM[u]+' — '+LBL[t]+' → ');var c=el('span','chip',NM[v]);c.onclick=function(){api.focus(v);};r.appendChild(c);pan.appendChild(r);});
  draw(a);
}
new MutationObserver(function(){
  var s=svg.querySelector('.p.sel'),id=s?s.getAttribute('data-id'):null;
  if(id===lastId)return;lastId=id;
  if(linkFrom&&id&&id!==linkFrom){var a=linkFrom;linkFrom=null;showPath(a,id);return;}
  linkFrom=null;show(id);if(!hasFocus)draw(id);
}).observe(svg,{attributes:true,attributeFilter:['class'],subtree:true});
var rq=0;
new MutationObserver(function(){if(hasFocus||!tagFor||rq)return;rq=requestAnimationFrame(function(){rq=0;
  var k=scaleK();if(Math.abs(k-lastK)/lastK>0.06)draw(tagFor);});}).observe(svg,{attributes:true,attributeFilter:['viewBox']});
/* ── поиск ── */
var qi=$('q'),res=$('res');
qi.oninput=function(){res.innerHTML='';var v=qi.value.trim().toLowerCase();if(!v)return;
  Object.keys(P).filter(function(i){return NM[i].toLowerCase().indexOf(v)>=0;}).slice(0,6).forEach(function(i){
    var d=el('div','it',NM[i]+(RL[i]?' · '+RL[i]:''));d.onclick=function(){res.innerHTML='';qi.value='';go(i);};res.appendChild(d);});};
/* ── PNG: картинка поверх страницы, её можно сохранить долгим нажатием ── */
$('png').onclick=function(){
  var c=svg.cloneNode(true);c.setAttribute('viewBox',HV);
  c.classList.remove('dim');
  c.querySelectorAll('.rl').forEach(function(t){t.parentNode.removeChild(t);});
  c.querySelectorAll('.hl,.sel,.rx,.rb,.rm').forEach(function(e){['hl','sel','rx','rb','rm'].forEach(function(n){e.classList.remove(n);});});
  var v=HV.split(' '),sc=Math.min(2,8000/Math.max(+v[2],+v[3])),w=Math.round(v[2]*sc),h=Math.round(v[3]*sc);
  c.setAttribute('width',w);c.setAttribute('height',h);
  var img=new Image();
  img.onload=function(){var cv=document.createElement('canvas');cv.width=w;cv.height=h;cv.getContext('2d').drawImage(img,0,0);
    var url;try{url=cv.toDataURL('image/png');}catch(e){alert('Не удалось сохранить картинку');return;}
    var ov=el('div','ov'),im=el('img');im.src=url;
    var bar=el('div','ovb'),a=el('a',null,'Скачать');a.href=url;a.download='family_tree.png';
    var cl=el('span',null,'Закрыть');cl.onclick=function(){document.body.removeChild(ov);};
    bar.appendChild(el('span',null,'Зажми картинку, чтобы сохранить'));bar.appendChild(a);bar.appendChild(cl);
    ov.appendChild(bar);ov.appendChild(im);document.body.appendChild(ov);};
  img.onerror=function(){alert('Не удалось собрать картинку');};
  img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(c));
};
if(hint)hint.textContent='Нажми на человека: родня, карточка и подписи, кем остальные ему приходятся. Двойное нажатие — сброс.';
})();'''
NEW_CSS = '''#sb{position:fixed;left:12px;top:12px;width:min(70vw,320px);z-index:5}
#q{width:100%;box-sizing:border-box;padding:10px 14px;border-radius:22px;border:1px solid #c9b99a;background:#fffffff0;font-size:16px;color:#2b2b2b}
#res .it{background:#fffffff5;color:#2b2b2b;padding:10px 14px;border-bottom:1px solid #e6dcc6;font-size:15px}
#pan{display:none;position:fixed;left:12px;right:72px;bottom:14px;max-height:34vh;overflow:auto;background:#fffffff5;color:#2b2b2b;border-radius:14px;padding:10px 12px;box-shadow:0 2px 8px #0004;font-size:13px}
#pan .pn{font-size:16px;font-weight:bold;padding-right:24px}#pan .pr{color:#7a705e;margin-bottom:4px}
#pan .x{position:absolute;right:12px;top:4px;font-size:24px;color:#7a705e}
#pan .row{margin:4px 0;line-height:1.8}#pan .hot{color:#b36b00;font-weight:bold}
#pan.mini .row,#pan.mini .go,#pan.mini .pr{display:none}
.chip{display:inline-block;background:#efe6d2;border-radius:12px;padding:1px 9px;margin:0 4px 2px 0}
.chip.on{background:#e0a800;color:#fff}
#pan .go{margin-top:4px;padding:6px 12px;border-radius:16px;border:1px solid #c9b99a;background:#fff;font-size:13px}
#pan .lg span{display:inline-block;padding:0 8px;margin-right:6px;border-radius:6px;font-size:12px;background:#fff}
#pan .k1{border:2px dashed #e0a800}#pan .k2{border:2px dotted #27a3c9}
svg.dim .p.rx{opacity:.8}
.p.rb>rect{stroke:#f2c14e;stroke-width:3;stroke-dasharray:9 5}
.p.rm>rect{stroke:#4cc9f0;stroke-width:3;stroke-dasharray:3 4}
.ov{position:fixed;inset:0;background:#000d;z-index:20;overflow:auto;text-align:center}
.ov img{max-width:96%;margin:60px auto 20px;background:#fff}
.ovb{position:fixed;top:0;left:0;right:0;background:#222;color:#fff;padding:12px;font-size:14px;z-index:21}
.ovb a,.ovb span{margin:0 10px;color:#fff}.ovb a{text-decoration:underline}'''

fi = open(FI, encoding="utf-8").read()
ma = open(MA, encoding="utf-8").read()
if MARK in fi:
    sys.exit("Уже установлено, ничего не делаю.")
if "HTML_ROLES_JS" not in fi or "MAX_EXTRA_RELATIVES" not in ma:
    sys.exit("Сначала установи patch_tree.py, patch_relatives.py и patch_roles.py. Ничего не менял.")
pats = {
    "js": re.compile(r'HTML_EXTRA_JS = """.*?"""', re.S),
    "roles": re.compile(r'HTML_ROLES_JS = """.*?"""', re.S),
    "css": re.compile(r'HTML_EXTRA_CSS = """<style>.*?</style>\n"""', re.S),
}
for p in pats.values():
    if len(p.findall(fi)) != 1:
        sys.exit("Не нашёл нужное место в family_image.py. Ничего не менял.")
if "MAX_EXTRA_RELATIVES = 30" not in ma:
    sys.exit("Не нашёл MAX_EXTRA_RELATIVES в marriage.py. Ничего не менял.")

shutil.copy(FI, FI + ".bak_v2")
shutil.copy(MA, MA + ".bak_v2")
fi = pats["js"].sub(lambda m: 'HTML_EXTRA_JS = """\n' + NEW_JS + '\n"""', fi, count=1)
fi = pats["roles"].sub(lambda m: 'HTML_ROLES_JS = ""  # ' + MARK + ': всё теперь в HTML_EXTRA_JS', fi, count=1)
fi = pats["css"].sub(lambda m: 'HTML_EXTRA_CSS = """<style>\n' + NEW_CSS + '\n</style>\n"""', fi, count=1)
ma = ma.replace("MAX_EXTRA_RELATIVES = 30", "MAX_EXTRA_RELATIVES = 60", 1)
open(FI, "w", encoding="utf-8").write(fi)
open(MA, "w", encoding="utf-8").write(ma)
print("Готово. Копии старых файлов: *.bak_v2. Перезапусти бота.")
