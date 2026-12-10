# -*- coding: utf-8 -*-
"""JavaScript страницы древа: поиск, досье человека, связь между людьми, фильтры, лента, время, звук."""

PAGE_JS = r"""(function(){
var svg=document.getElementById('tree'),api=window.treeApi,NS='http://www.w3.org/2000/svg',HV=svg.getAttribute('viewBox');
var FT=window.__FT||{},META=FT.meta||{};
var P={},NM={},RL={},GI={},INI={},PH={},VIC={},ADO={},par={},kid={},step={},sp={},ex={},inc={},KIN={},E=[],M=[],hasFocus=false,FOC='',GO={},DBG={};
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
  var dg=g.getAttribute('data-g');DBG[id]=dg==='m'||dg==='f'?dg:'';if(DBG[id])GO[id]=DBG[id];P[id]=DBG[id];NM[id]=g.getAttribute('data-n')||'';RL[id]=g.getAttribute('data-r')||'';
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
  while(fr.length){d++;var nx=[];fr.forEach(function(u){K(rel,u).forEach(function(v){if(!seen[v]){seen[v]=1;out[v]=d;nx.push(v);}});});fr=nx;}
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
/* ── родня: кто остаётся на схеме, подписи внутри карточек ── */
var tagFor=null,FLT='all',famMode=false,pathMode=false,CARD={};
svg.querySelectorAll('.p').forEach(function(g){CARD[g.getAttribute('data-id')]=g;});
/* {id:'b' кровный | 'n' не кровный}: кровные без ограничения по коленам и только их браки
   (супруг(а) без своей родни). Бывшие супруги берутся только свои. */
function family(F){
  var up={},bl={},out={};
  function spread(start,rel,into){var st=[start];into[start]=1;
    while(st.length){var u=st.pop();K(rel,u).forEach(function(v){
      var c=rel===par?u:v,p=rel===par?v:u;
      if(!into[v]&&!isStep(c,p)){into[v]=1;st.push(v);}});}}
  spread(F,par,up);
  Object.keys(up).forEach(function(a){spread(a,kid,bl);});
  Object.keys(bl).forEach(function(v){
    if(v!==F&&v in P)out[v]='b';
    K(sp,v).forEach(function(s){if(s!==F&&s in P&&!bl[s])out[s]='n';});});
  K(ex,F).forEach(function(v){if(v in P&&!bl[v])out[v]='n';});
  return out;}
function clearTags(){
  svg.querySelectorAll('.gone').forEach(function(e){e.classList.remove('gone');});
  svg.querySelectorAll('.rb,.rm').forEach(function(e){e.classList.remove('rb');e.classList.remove('rm');});
  svg.querySelectorAll('.rs.on').forEach(function(t){t.setAttribute('class','rs');var id=t.parentNode.getAttribute('data-id'),m=t.parentNode.querySelector('.mta');
    if(m&&hasFocus)fitMeta(m,metaFor(id,RL[id],gen(id)),ROOM[id]);});}
function fitText(t,s,room){t.textContent=s;t.style.fontSize='';
  if(!t.getComputedTextLength)return;
  var fs=11;while(fs>8.5&&t.getComputedTextLength()>room){fs-=0.5;t.style.fontSize=fs+'px';}
  var n=s.length;while(n>1&&t.getComputedTextLength()>room){n--;t.textContent=s.slice(0,n)+'…';}}
function badge(id,text,cat){var g=CARD[id],b=g&&g.querySelector('.rs');if(!b)return;
  b.setAttribute('class','rs on '+cat);
  fitText(b.querySelector('text'),text,+b.querySelector('rect').getAttribute('width')-8);
  var m=g.querySelector('.mta');if(m&&hasFocus)fitMeta(m,metaFor(id,'',gen(id)),ROOM[id]);}
function nameRole(L,id,cat){return L[id]||(cat==='b'?'кровный родственник':'родня по браку');}
function posFlt(){var f=$('flt');if(!f.classList.contains('on'))return;var t=$('top').getBoundingClientRect();f.style.top=(t.bottom+6)+'px';}
function filterBar(on){var f=$('flt');f.classList.toggle('on',on);document.body.classList.toggle('flton',on);if(on)posFlt();}
if(window.ResizeObserver)try{new ResizeObserver(posFlt).observe($('top'));}catch(e){}
/* F — выбранный человек (null: вернуть всех); keep — кого не скрывать (цепочка связи) */
function draw(F,keep){
  clearTags();tagFor=F;filterBar(!!F&&!keep);
  var c=F||(hasFocus?FOC:null);if(!c)return;
  var fam=family(c),L=roles(c).L,vis={};vis[c]=1;
  Object.keys(fam).forEach(function(id){
    var cat=fam[id];if(F&&!keep&&FLT!=='all'&&FLT!==cat)return;
    vis[id]=1;badge(id,nameRole(L,id,cat),cat);
    if(F)CARD[id].classList.add(cat==='b'?'rb':'rm');});
  if(!F)return;
  if(keep)keep.forEach(function(id){vis[id]=1;});
  Object.keys(CARD).forEach(function(id){CARD[id].classList.toggle('gone',!vis[id]);});
  E.forEach(function(e){e.el.classList.toggle('gone',!(vis[e.c]&&e.ps.some(function(p){return vis[p];})));});
  M.forEach(function(m){m.el.classList.toggle('gone',!(vis[m.a]&&vis[m.b]));});
  mmSoon();}
document.querySelectorAll('#flt button').forEach(function(btn){btn.onclick=function(){
  FLT=btn.getAttribute('data-f');
  document.querySelectorAll('#flt button').forEach(function(x){x.classList.toggle('active',x===btn);});
  if(tagFor){draw(tagFor);if(famMode){var mn=pan.classList.contains('mini'),st=pan.scrollTop;
    showFamily();pan.classList.toggle('mini',mn);syncFold();pan.scrollTop=st;dock();fitView();}}};});
/* ── досье человека ── */
var pan=$('info'),bn=$('bn'),linkFrom=null,lastId=null,narrow=window.matchMedia?window.matchMedia('(max-width:700px)'):{matches:false};
function dock(){document.documentElement.style.setProperty('--ph',(pan.classList.contains('open')&&narrow.matches?pan.offsetHeight+16:0)+'px');}
/* полностью развёрнутое досье закрывает правую панель и миникарту: на это время они плавно гаснут (стили в body.dos) */
function dosSync(){document.body.classList.toggle('dos',pan.classList.contains('open')&&!pan.classList.contains('mini'));}
if(window.MutationObserver)new MutationObserver(dosSync).observe(pan,{attributes:true,attributeFilter:['class']});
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
  clearTags();refresh();
  var st=pan.scrollTop;show(id);pan.scrollTop=st;
  draw(id);}
function resetGenders(id){GO={};clearTags();refresh();var st=pan.scrollTop;show(id);pan.scrollTop=st;draw(id);}
function chips(box,ids){ids.forEach(function(i){var c=el('span','chip'+(VIC[i]?' bad':''),NM[i]);c.onclick=function(){go(i);};box.appendChild(c);});}
function row(t,ids){if(!ids.length)return;var r=el('div','row');r.appendChild(el('b',null,t));chips(r,ids);pan.appendChild(r);}
function go(id){api.pick(id);api.focus(id);}
function sibsOf(id){var r=[];K(par,id).forEach(function(p){r=r.concat(K(kid,p));});return r.filter(function(v,i,a){return a.indexOf(v)===i&&v!==id;});}
function cancelLink(){var was=linkFrom;linkFrom=null;bn.style.display='none';if(was&&lastId===was){show(was);draw(was);}}
function syncFold(){var b=pan.querySelector('.fold');if(!b)return;var m=pan.classList.contains('mini'),t=m?'Развернуть профиль':'Свернуть профиль';
  b.textContent=m?'▴':'▾';b.title=t;b.setAttribute('aria-label',t);}
function head(title,sub,vic,av,ph){pan.innerHTML='';pan.classList.remove('mini');setOpen(true);
  var x=el('button','close','×');x.title='Закрыть';x.setAttribute('aria-label','Закрыть');x.onclick=function(){cancelLink();api.pick(null);};pan.appendChild(x);
  var fb=el('button','fold','▾');fb.onclick=function(e){e.stopPropagation();pan.classList.toggle('mini');syncFold();dock();};pan.appendChild(fb);syncFold();
  var h=el('div','infoHead');h.title='Нажмите, чтобы свернуть или развернуть';h.onclick=function(){pan.classList.toggle('mini');syncFold();dock();};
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
  pan.appendChild(bd);meBlock(id);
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
  var lg=el('div','row');lg.appendChild(el('b',null,'Рамки на схеме'));lg.appendChild(el('span','k1','кровные'));lg.appendChild(el('span','k2','не кровные'));pan.appendChild(lg);
  var b=el('button','go','Показать связь с другим человеком');
  b.onclick=function(){linkFrom=id;famMode=false;setOpen(false);draw(null);bn.textContent='Нажмите на второго человека на схеме · отмена: нажать сюда';bn.style.display='block';};
  pan.appendChild(b);
  var fb2=el('button','go',id===ME?'Моя семья':'Показать семью этого человека');fb2.onclick=function(){openOther(id);};pan.appendChild(fb2);dock();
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
function upDepth(F){var d={},fr=[F],n=0;d[F]=0;
  while(fr.length){n++;var nx=[];fr.forEach(function(u){K(par,u).forEach(function(p){if(!(p in d)&&!isStep(u,p)){d[p]=n;nx.push(p);}});});fr=nx;}
  return d;}
function kinCompare(a,b){
  var da=upDepth(a),db=upDepth(b),best=1e9,L=[];
  Object.keys(da).forEach(function(x){if(x in db){var t=da[x]+db[x];if(t<best){best=t;L=[x];}else if(t===best)L.push(x);}});
  if(!L.length)return 'Общих предков нет: родство только через браки.';
  var x=L[0],d1=da[x],d2=db[x],m=Math.min(d1,d2),df=Math.abs(d1-d2),gb=gen(b);
  var up=function(n){return pl(n,['поколение','поколения','поколений']);};
  if(d1===0)return '«'+NM[b]+'» — потомок «'+NM[a]+'», '+up(d2)+' вниз.';
  if(d2===0)return '«'+NM[b]+'» — предок «'+NM[a]+'», '+up(d1)+' вверх.';
  var base=['','','двоюродн','троюродн','четвероюродн','пятиюродн','шестиюродн'][m+0]||(m-1)+'-юродн',rel;
  if(df===0)rel=m===1?(L.length<2?G(gb,'брат','сестра','брат/сестра')+' по одному родителю':G(gb,'брат','сестра','брат/сестра')):base+G(gb,'ый брат','ая сестра','ые родственники');
  else if(m===1&&df===1)rel=d1<d2?G(gb,'племянник','племянница','племянник/племянница'):G(gb,'дядя','тётя','дядя/тётя');
  else if(m===1&&df===2)rel=d1<d2?G(gb,'внучатый племянник','внучатая племянница','внучатый племянник/внучатая племянница'):G(gb,'двоюродный дед','двоюродная бабушка','двоюродный дед/бабушка');
  else rel=(m>1?base+G(gb,'ый','ая','ое')+' родство':'дальнее родство')+', разница '+up(df);
  var names=L.slice(0,3).map(function(i){return '«'+NM[i]+'»';}).join(', ')+(L.length>3?' и ещё '+(L.length-3):'');
  var out='По предкам: «'+NM[b]+'» — '+rel+' участника «'+NM[a]+'». Общий предок: '+names+' ('+up(d1)+' вверх от «'+NM[a]+'», '+up(d2)+' от «'+NM[b]+'»).';
  if(df)out+=' «'+NM[a]+'» на '+up(df)+(d1<d2?' выше':' ниже')+'.';
  return out;}
function showPath(a,b){
  var s=path(a,b,false),viaEx=false;if(!s){s=path(a,b,true);viaEx=!!s;}
  head(NM[a]+' → '+NM[b],'Связь между людьми',false,'→');
  if(!s){draw(null);pan.appendChild(el('div','row','Связи в этом древе нет'));dock();return;}
  var who=KIN[b+'|'+a]?G(gen(b),'муж','жена','супруг(а)')+' и одновременно '+KIN[b+'|'+a]:roles(a).L[b];
  if(who)pan.appendChild(el('div','sum','Итог: '+NM[b]+' — '+who+' участника «'+NM[a]+'»'));
  pan.appendChild(el('div','sum',kinCompare(a,b)));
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
  var keep=[a,b];s.forEach(function(st){keep.push(st[1]);});
  pathMode=true;draw(a,keep);dock();
}
function onSel(){
  var s=svg.querySelector('.p.sel'),id=s?s.getAttribute('data-id'):null;
  if(id===lastId)return;lastId=id;
  if(linkFrom&&id&&id!==linkFrom){var a=linkFrom;cancelLink();showPath(a,id);return;}
  if(id!==(FAMID||ME))famMode=false;pathMode=false;
  click();cancelLink();show(id);draw(id);
}
new MutationObserver(onSel).observe(svg,{attributes:true,attributeFilter:['class'],subtree:true});
bn.onclick=cancelLink;
document.addEventListener('keydown',function(e){if(e.key==='Escape'){cancelLink();}});
if(window.addEventListener)window.addEventListener('resize',function(){dock();measure();filterBar($('flt').classList.contains('on'));});
/* ── поиск ── */
var qi=$('q'),res=$('res');
function runSearch(pick){res.innerHTML='';var v=qi.value.trim().toLowerCase();if(!v)return;
  var f=Object.keys(P).filter(function(i){return NM[i].toLowerCase().indexOf(v)>=0;}).slice(0,6);
  if(!f.length){res.appendChild(el('div','it mu','Никого не нашли'));return;}
  if(pick){res.innerHTML='';qi.value='';qi.blur();go(f[0]);return;}
  var MY=meRoles();
  f.forEach(function(i){var d=el('div','it'+(VIC[i]?' bad':''),NM[i]);var lb=MY[i]||RL[i];if(lb){d.appendChild(el('small',null,(MY[i]?'вам: ':'')+lb));}
    d.onclick=function(){res.innerHTML='';qi.value='';go(i);};res.appendChild(d);});}
qi.oninput=function(){runSearch(false);};
qi.onkeydown=function(e){if(e.key==='Enter')runSearch(true);};
document.addEventListener('click',function(e){if(!e.target.closest('#sb'))res.innerHTML='';});
if(window.MutationObserver)new MutationObserver(function(){document.body.classList.toggle('srch',!!res.firstChild);}).observe(res,{childList:true});
/* ── шапка, подвал, легенда ── */
function pl(n,f){var a=n%100,b=n%10;return n+' '+(a>10&&a<20?f[2]:b===1?f[0]:b>1&&b<5?f[1]:f[2]);}
$('brandSub').textContent=META.title||'Семейное древо';
$('foot').textContent='родословная · '+pl(META.gens,['поколение','поколения','поколений'])+' · '+pl(META.people,['человек','человека','человек'])+(META.hidden?' · не показано: '+META.hidden:'');
(function(){var lg=$('legend'),L=META.legend||[];
  [['solid','','Родство'],['heart','pink','Брак'],['dashed','dashed','Усыновление'],['broken','dot','Прежняя связь'],['warn','red','Кровосмесительный брак']].forEach(function(o){
    if(L.indexOf(o[0])<0)return;var k=el('span','key');k.appendChild(el('i','sample '+o[1]));k.appendChild(document.createTextNode(o[2]));lg.appendChild(k);});})();
function measure(){var r=document.documentElement.style;r.setProperty('--lgh',$('legend').offsetHeight+'px');r.setProperty('--tlh',($('tlBar').offsetHeight||60)+'px');}
if(window.ResizeObserver)try{var mro=new ResizeObserver(measure);mro.observe($('legend'));mro.observe($('tlBar'));}catch(e){}
measure();
/* ── режимы, масштаб, поколения ── */
var hlp=$('help');
function sheet(s,on){s.classList.toggle('open',on);}
$('zin').onclick=function(){api.zoom(1/1.4);};$('zout').onclick=function(){api.zoom(1.4);};$('home').onclick=function(){cancelLink();api.reset();};
var home=HV.split(' ').map(Number);
function generation(dir){var rows={};svg.querySelectorAll('.p:not(.gone)>.card').forEach(function(c){var y=Math.round(+c.getAttribute('y'));(rows[y]=rows[y]||[]).push(+c.getAttribute('x')+c.getAttribute('width')/2);});
  var v=api.box(),mid=v[1]+v[3]/2,mx=v[0]+v[2]/2,ys=Object.keys(rows).map(Number).sort(function(a,b){return a-b;});
  if(v[2]>home[2]*.55){mid=dir>0?-1e9:1e9;}
  var next=(dir>0?ys.filter(function(y){return y+40>mid+25;}):ys.filter(function(y){return y+40<mid-25;}).reverse())[0];
  if(next===undefined)return;
  api.go(rows[next].sort(function(a,b){return Math.abs(a-mx)-Math.abs(b-mx);})[0],next+40);}
$('gUp').onclick=function(){generation(-1);};$('gDown').onclick=function(){generation(1);};
$('bHelp').onclick=function(){sheet(hlp,true);};
document.querySelectorAll('.sheet').forEach(function(s){s.onclick=function(e){if(s.id==='gate')return;if(e.target===s||e.target.classList.contains('cl')){sheet(s,false);if(s.id==='help')gateCheck();}};});
/* ── PNG: картинка поверх страницы, её можно сохранить долгим нажатием ── */
$('png').onclick=function(){
  var c=svg.cloneNode(true);c.setAttribute('viewBox',HV);
  c.classList.remove('dim');c.classList.remove('live');c.classList.remove('busy');
  var v=HV.split(' '),bgr=c.querySelector('.bgr');
  [bgr].forEach(function(e){e.setAttribute('x',v[0]);e.setAttribute('y',v[1]);e.setAttribute('width',v[2]);e.setAttribute('height',v[3]);});
  c.querySelectorAll('.rs,.gone,.fl,.shn').forEach(function(t){t.parentNode.removeChild(t);});
  c.querySelectorAll('.tlh').forEach(function(t){t.parentNode.removeChild(t);});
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
  var vb=HV.split(' ').map(Number),H=vb[3]||1,n=0,
    io=window.IntersectionObserver&&new IntersectionObserver(function(l){l.forEach(function(e){e.target.classList.toggle('xoff',!e.isIntersecting);});},{rootMargin:'60px'});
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
    g.appendChild(f);if(io)io.observe(f);
  });
  svg.querySelectorAll('.p').forEach(function(g,i){
    var c=g.querySelector('.card'),y=c?+c.getAttribute('y'):0;
    g.style.animationDelay=(Math.max(0,Math.min(1,(y-vb[1])/H))*0.7+(i%4)*0.05)+'s';
    /* появление карточки играет один раз: иначе при каждом показе из .gone (фильтр, время) оно запускалось бы заново */
    g.addEventListener('animationend',function(e){if(e.target===g){g.style.animation='none';g.style.animationDelay='';}});});
}
function fxApply(){
  document.body.classList.toggle('still',!fxOn||!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches));
  var b=$('fx');b.classList.toggle('off',!fxOn);b.title=fxOn?'Эффекты: выключить':'Эффекты: включить';
  try{if(fxOn)svg.unpauseAnimations();else svg.pauseAnimations();}catch(e){}}
function fxStart(){if(fxOn){buildFx();svg.classList.add('live');}fxApply();}
$('fx').onclick=function(){fxOn=!fxOn;ls('ftfx',fxOn?'on':'off');if(fxOn&&!fxBuilt)buildFx();fxApply();};
/* ── TREE_SITE_V1: «Это я», миникарта, лента событий, ползунок времени ── */
var MEKEY='ftme:'+(location.pathname||'').replace(/[^\/]*$/,''),ME=ls(MEKEY)||'',nt=0,FAMID='',afterPick=null;
function notice(t){bn.textContent=t;bn.style.display='block';clearTimeout(nt);nt=setTimeout(function(){if(!linkFrom)bn.style.display='none';},3500);}
function paintMe(){svg.querySelectorAll('.p').forEach(function(g){g.classList.toggle('me',!!ME&&g.getAttribute('data-id')===ME);});}
function setMe(id){ME=id||'';try{if(ME)localStorage.setItem(MEKEY,ME);else localStorage.removeItem(MEKEY);}catch(e){}paintMe();syncMeBtn();}
function meRoles(){return ME&&ME in P?roles(ME).L:{};}
function meBlock(id){
  var r=el('div','row');
  if(ME===id){r.appendChild(el('span','badge green','ЭТО ВЫ'));
    var u=el('span','chip','это не я');u.onclick=function(){setMe('');var st=pan.scrollTop;show(id);pan.scrollTop=st;};r.appendChild(u);}
  else{
    var L=meRoles()[id];
    if(L){r.appendChild(el('b',null,'Кем приходится вам'));r.appendChild(el('span','chip on',L));}
    var c=el('span','chip',ME&&ME in P?'это я (сменить)':'это я');
    c.onclick=function(){setMe(id);var st=pan.scrollTop;show(id);pan.scrollTop=st;};r.appendChild(c);}
  pan.appendChild(r);
  if(ME===id&&id in P)ownGenderRow(id);
}
function ownGenderRow(id){   /* свой пол: спрашивается один раз при входе, дальше только здесь */
  var r=el('div','row');r.appendChild(el('b',null,'Мой пол'));
  if(DBG[id]){r.appendChild(el('span','chip on',gen(id)==='m'?'мужской':gen(id)==='f'?'женский':'нейтральный'));r.appendChild(el('span','sub','записан в общей базе'));}
  else{var cur=ls(gk());[['m','мужской'],['f','женский']].forEach(function(o){var c=el('span','chip'+(cur===o[0]?' on':''),o[1]);
    c.onclick=function(){ownGender(o[0]);var st=pan.scrollTop;show(id);pan.scrollTop=st;};r.appendChild(c);});}
  pan.appendChild(r);}
/* ── «Моя семья»: только моя родня (в любом колене) и профиль семьи ── */
function fitView(){
  var b=null;svg.querySelectorAll('.p:not(.gone):not(.tlh)>.card').forEach(function(c){
    var x=+c.getAttribute('x'),y=+c.getAttribute('y'),X=x+(+c.getAttribute('width')),Y=y+(+c.getAttribute('height'));
    b=b?[Math.min(b[0],x),Math.min(b[1],y),Math.max(b[2],X),Math.max(b[3],Y)]:[x,y,X,Y];});
  if(!b)return;
  var r=svg.getBoundingClientRect(),top=$('flt').getBoundingClientRect().bottom+8,right=r.width-8,bottom=r.height-8;
  if(pan.classList.contains('open')){if(narrow.matches)bottom=r.height-pan.offsetHeight-16;else right=r.width-pan.offsetWidth-32;}
  var aw=Math.max(80,right-8),ah=Math.max(80,bottom-top),k=Math.max((b[2]-b[0])/aw,(b[3]-b[1])/ah,0.8);
  api.set([(b[0]+b[2])/2-(8+aw/2)*k,(b[1]+b[3])/2-(top+ah/2)*k,r.width*k,r.height*k]);}
function showFamily(){
  var F=FAMID||ME,mine=F===ME,fam=family(F),L=roles(F).L,ids=Object.keys(fam);
  head(mine?'Моя семья':'Семья: '+NM[F],mine?NM[F]:'Кто кем приходится: '+NM[F],VIC[F],INI[F],PH[F]);
  var n={b:0,n:0};ids.forEach(function(i){n[fam[i]]++;});
  var st=el('div','stats fam');
  [[ids.length,'родственников'],[Object.keys(walk(F,kid)).length,'потомков'],[n.b,'кровных'],[n.n,'не кровных']].forEach(function(s){
    var d=el('div','stat');d.appendChild(el('b',null,String(s[0])));d.appendChild(el('small',null,s[1]));st.appendChild(d);});
  pan.appendChild(st);
  [['b','Кровные'],['n','Не кровные']].forEach(function(o){
    if(FLT!=='all'&&FLT!==o[0])return;
    var list=ids.filter(function(i){return fam[i]===o[0];});if(!list.length)return;
    var r=el('div','row fam');r.appendChild(el('b',null,o[1]));
    list.forEach(function(i){var c=el('span','chip k'+o[0],NM[i]+' · '+nameRole(L,i,o[0]));c.onclick=function(){go(i);};r.appendChild(c);});
    pan.appendChild(r);});
  if(!ids.length)pan.appendChild(el('div','row fam','Родственников пока нет'));
  var b=el('button','go',mine?'Это не я — выбрать другого':(ME&&ME in P?'Вернуться к моей семье':'Закрыть'));
  b.onclick=mine?openPick:(ME&&ME in P?function(){openFamily(ME);}:function(){api.pick(null);});pan.appendChild(b);dock();}
function openFamily(id){   /* без аргумента — моя семья; с id — семья выбранного человека */
  var F=typeof id==='string'?id:ME;if(!F||!(F in P))return;FAMID=F;
  if(tlOn)tlToggle(false);cancelLink();famMode=true;pathMode=false;
  FLT='all';document.querySelectorAll('#flt button').forEach(function(x){x.classList.toggle('active',x.getAttribute('data-f')==='all');});
  lastId=F;
  api.pick(F);
  draw(F);showFamily();fitView();}
/* «Найти себя»: убрать фильтры и приблизить схему до предела на своей карточке */
function findMe(){
  if(!ME){openPick();afterPick=findMe;return;}
  if(!(ME in P)){if(!goDyn(ME))notice('Вас нет на этой схеме');return;}
  if(tlOn)tlToggle(false);cancelLink();famMode=false;pathMode=false;FAMID='';
  FLT='all';document.querySelectorAll('#flt button').forEach(function(x){x.classList.toggle('active',x.getAttribute('data-f')==='all');});
  api.pick(null);api.max(ME);}
$('findBtn').onclick=findMe;
function fillPick(){var box=$('pickList'),v=$('pickQ').value.trim().toLowerCase();box.innerHTML='';
  Object.keys(P).filter(function(i){return NM[i].toLowerCase().indexOf(v)>=0;}).sort(function(a,b){return NM[a].localeCompare(NM[b]);}).slice(0,50).forEach(function(i){
    var d=el('div','ev',NM[i]);d.onclick=function(){setMe(i);sheet($('pick'),false);
      if(afterPick){var f=afterPick;afterPick=null;f();gateCheck();return;}
      if(!goDyn(i)){openFamily();gateCheck();}};box.appendChild(d);});}
function openPick(){afterPick=null;$('pickQ').value='';fillPick();sheet($('pick'),true);}
$('pickQ').oninput=fillPick;

/* ── вход: обязательно выбрать себя (хранится только в этом браузере) и свой пол (уходит в общую базу командой /пол) ── */
function gk(){return 'ftmeg:'+(location.pathname||'').replace(/[^\/]*$/,'')+ME;}
(function(){var g=ME&&ls(gk());if(ME&&ME in P&&!DBG[ME]&&(g==='m'||g==='f')){GO[ME]=g;refresh();}})();
function gateBox(title,build){var b=$('gate').querySelector('.box');b.innerHTML='';b.appendChild(el('h2',null,title));build(b);sheet($('gate'),true);}
function gateCheck(){
  try{if(sessionStorage.getItem('ftskip')==='1')return;}catch(e){}
  if(!ME){gatePick();return;}
  if(!(ME in P))return;
  var g=ls(gk());
  if(!DBG[ME]&&g!=='m'&&g!=='f'&&ls(gk()+'q')!=='1')gateGender();}   /* спрашиваем один раз; дальше — в своём профиле */
function gatePick(){
  gateBox('Кто вы на схеме?',function(b){
    b.appendChild(el('p',null,'Выберите себя: от вас будет считаться родство. Выбор запоминается только в этом браузере.'));
    var q=el('input');q.id='gateQ';q.placeholder='Введите своё имя…';q.setAttribute('autocomplete','off');b.appendChild(q);
    var box=el('div');b.appendChild(box);
    function fill(){var v=q.value.trim().toLowerCase();box.innerHTML='';
      Object.keys(P).filter(function(i){return NM[i].toLowerCase().indexOf(v)>=0;}).sort(function(a,c){return NM[a].localeCompare(NM[c]);}).slice(0,50).forEach(function(i){
        var d=el('div','ev',NM[i]);d.onclick=function(){setMe(i);sheet($('gate'),false);gateCheck();};box.appendChild(d);});}
    q.oninput=fill;fill();
    var sk=el('button','cl','Меня нет в списке, просто смотрю');
    sk.onclick=function(){try{sessionStorage.setItem('ftskip','1');}catch(e){}sheet($('gate'),false);};b.appendChild(sk);});}
function gateGender(){ls(gk()+'q','1');
  gateBox('Ваш пол',function(b){
    b.appendChild(el('p',null,'Нужно, чтобы подписи родства (муж или жена, брат или сестра и так далее) были правильными. Спрашиваю один раз. Не хотите сейчас — нажмите «Позже»: пол можно указать в своём профиле (нажмите на свою карточку).'));
    [['m','Мужской'],['f','Женский']].forEach(function(o){var x=el('button','cl',o[1]);x.onclick=function(){ownGender(o[0]);};b.appendChild(x);});
    var lt=el('button','cl','Позже');lt.onclick=function(){sheet($('gate'),false);};b.appendChild(lt);});}
function copyText(t,done){var ok=false;
  try{if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t);ok=true;}}catch(e){}
  if(!ok){try{var ta=el('textarea');ta.value=t;ta.style.cssText='position:fixed;opacity:0';document.body.appendChild(ta);ta.select();ok=document.execCommand('copy');document.body.removeChild(ta);}catch(e){}}
  done(ok);}
function ownGender(v){
  ls(gk(),v);GO[ME]=v;clearTags();refresh();
  var cmd='/пол '+(v==='m'?'м':'ж');
  gateBox('Запишите пол в общую базу',function(b){
    b.appendChild(el('p',null,'Пол уже учтён на вашей странице. Чтобы он запомнился для всех участников, отправьте в чат с ботом команду:'));
    var c=el('p');c.appendChild(el('b',null,cmd));b.appendChild(c);
    var a=el('a','cl','Открыть Telegram и отправить');a.href='tg://msg?text='+encodeURIComponent(cmd);a.target='_self';a.rel='noopener';a.style.cssText='text-decoration:none;text-align:center';b.appendChild(a);
    var cp=el('button','cl','Скопировать команду');cp.onclick=function(){copyText(cmd,function(ok){cp.textContent=ok?'Скопировано ✓':'Не вышло скопировать, введите вручную';});};b.appendChild(cp);
    var dn=el('button','cl','Готово');dn.onclick=function(){sheet($('gate'),false);};b.appendChild(dn);});}
/* ── DYNASTY_V1: «Моя семья» открывает готовую лёгкую страницу вашей династии (кровные и супруги).
   Раскладку считает бот заранее, телефон ничего не пересчитывает: только грузит маленькую страницу. ── */
var DYN=META.dyn||{},DYNPAGE=META.dynpage||'';
var SVER=(function(){try{var q=document.querySelectorAll('script[src]'),i,m;for(i=0;i<q.length;i++){m=/tree-([0-9a-f]{8})\.js/.exec(q[i].getAttribute('src')||'');if(m)return m[1];}}catch(e){}return '';})();
function pgUrl(n,h){return n+'.html'+(SVER?'?v='+SVER:'')+'#'+h;}   /* адрес другой страницы сайта: новая версия сайта = новый адрес, кэш не мешает */
function goDyn(id,h){var f=DYN[id];if(!f||f===DYNPAGE)return false;
  if(!/^https?:/.test(location.protocol))return false;   /* файл из Telegram (content://, file://): страниц рядом нет, переход плодит пустые вкладки */
  try{sessionStorage.setItem('ftin','1');}catch(e){}
  location.replace(pgUrl(f,h||'me'));return true;}
function openMine(){if(goDyn(ME))return;if(ME&&ME in P)openFamily();else openPick();}
/* «Показать семью этого человека»: тот же путь, что у «Моя семья» — готовая страница династии этого человека, а если она та же или её нет, семья открывается здесь */
function openOther(id){
  if(id===ME){openMine();return;}
  if(DYN[id]&&DYN[id]!==DYNPAGE&&/^https?:/.test(location.protocol)){try{sessionStorage.setItem('ftfam',id);}catch(e){}if(goDyn(id,'fam'))return;}
  if(id in P)openFamily(id);}
$('meBtn').onclick=function(){
  if(ME&&(DYN[ME]||ME in P)){openMine();return;}
  var onIndex=/(^|\/)(index\.html)?$/.test(location.pathname);
  if(ME&&/^https?:/.test(location.protocol)&&!onIndex){location.replace(pgUrl('index','me'));return;}
  openPick();
};
/* на странице собственной династии «Моя семья» не нужна: остаются «Найти себя» и «Всё древо»; на чужой династии кнопка остаётся */
function syncMeBtn(){$('meBtn').style.display=(DYNPAGE&&ME&&DYN[ME]===DYNPAGE)?'none':'';}
syncMeBtn();
if(DYNPAGE&&/^https?:/.test(location.protocol)){var ab=$('allBtn');ab.style.display='';ab.onclick=function(){try{sessionStorage.setItem('ftin','1');}catch(e){}location.replace(pgUrl('index','all'));};}
if(location.hash==='#me'&&ME&&ME in P)setTimeout(openFamily,900);
if(location.hash==='#fam'){var ftf='';try{ftf=sessionStorage.getItem('ftfam')||'';sessionStorage.removeItem('ftfam');}catch(e){}
  if(ftf&&ftf in P)setTimeout(function(){openFamily(ftf);},900);}
/* ── события: лента и ползунок времени ── */
var ORD={m:0,a:1,x:2},EV=[];
(META.events||[]).forEach(function(e){
  if(!e||e.length<3)return;var ids=e[2].map(String),k=e[1];
  if(k==='a'){if(!(ids[0] in P))return;var ps=ids.slice(1).filter(function(i){return i in P;});if(!ps.length)return;ids=[ids[0]].concat(ps);}
  else if(!(ids[0] in P&&ids[1] in P))return;
  EV.push([+e[0],k,ids]);});
EV.sort(function(a,b){return a[0]-b[0]||(ORD[a[1]]||0)-(ORD[b[1]]||0);});
function pk(a,b){return +a<+b?a+'|'+b:b+'|'+a;}
var FIRST={},PAIR={},ADOP={},PG=[];
EV.forEach(function(e,i){
  e[2].forEach(function(id){if(!(id in FIRST))FIRST[id]=i;});
  if(e[1]==='m'){var k=pk(e[2][0],e[2][1]);if(!(k in PAIR))PAIR[k]=i;}
  if(e[1]==='a'){e[2].slice(1).forEach(function(p){var k=e[2][0]+'>'+p;if(!(k in ADOP))ADOP[k]=i;});}});
svg.querySelectorAll('.p').forEach(function(g){PG.push([g,g.getAttribute('data-id')]);});
function f2(n){return n<10?'0'+n:''+n;}
function dateStr(t){var d=new Date(t*1000);return f2(d.getDate())+'.'+f2(d.getMonth()+1)+'.'+d.getFullYear();}
function evText(e){var ids=e[2],n=function(i){return NM[i]||'?';};
  if(e[1]==='m')return '💍 '+n(ids[0])+' и '+n(ids[1])+' заключили брак';
  if(e[1]==='x')return '💔 '+n(ids[0])+' и '+n(ids[1])+' расторгли брак';
  return '👶 '+n(ids[0])+' '+G(gen(ids[0]),'усыновлён','усыновлена','усыновлён(а)')+': '+ids.slice(1).map(n).join(' и ');}
var tlOn=false,tlT=0,rng=$('tlRange');
function tlStop(){if(tlT){clearInterval(tlT);tlT=0;}$('tlPlay').textContent='▶';}
function tlApply(k){
  var all=k>=EV.length,sh={};
  function ok(id){return sh[id]!==false;}
  PG.forEach(function(p){var f=FIRST[p[1]],v=all||f===undefined||f<k;sh[p[1]]=v;p[0].classList.toggle('tlh',!v);});
  E.forEach(function(e){var v=all||(ok(e.c)&&e.ps.every(function(x){var i=ADOP[e.c+'>'+x];return ok(x)&&(i===undefined||i<k);}));e.el.classList.toggle('tlh',!v);});
  M.forEach(function(m){var i=PAIR[pk(m.a,m.b)],v=all||(ok(m.a)&&ok(m.b)&&(i===undefined||i<k));m.el.classList.toggle('tlh',!v);});
}
function tlCap(k){if(k>=EV.length)return 'Сейчас · '+pl(EV.length,['событие','события','событий']);
  if(k<1)return 'До первых событий';var e=EV[k-1];return dateStr(e[0])+' · '+evText(e);}
function tlSet(k){rng.value=k;tlApply(k);$('tlCap').textContent=tlCap(k);
  if(tagFor&&!pathMode)draw(tagFor);mmSoon();}
function tlToggle(on){tlOn=on===undefined?!tlOn:on;document.body.classList.toggle('tlon',tlOn);$('tlBtn').classList.toggle('active',tlOn);
  tlStop();rng.max=EV.length;tlSet(EV.length);}
$('tlBtn').onclick=function(){tlToggle();};
$('tlClose').onclick=function(){tlToggle(false);};
rng.oninput=function(){tlStop();tlSet(+rng.value);};
$('tlPlay').onclick=function(){
  if(tlT){tlStop();return;}
  var k=+rng.value;if(k>=EV.length)k=0;tlSet(k);
  var dt=Math.max(150,Math.min(900,20000/Math.max(1,EV.length)));
  $('tlPlay').textContent='❚❚';
  tlT=setInterval(function(){k++;tlSet(k);if(k>=EV.length)tlStop();},dt);};
var FD=0,FEED_N=40;
function feedOpen(more){var box=$('feedList');if(!more)FD=FEED_N;box.innerHTML='';
  EV.slice().reverse().slice(0,FD).forEach(function(e){
    var r=el('div','ev');r.appendChild(el('small',null,dateStr(e[0])));r.appendChild(el('div',null,evText(e)));
    r.onclick=function(){sheet($('feed'),false);if(tlOn)tlToggle(false);go(e[2][0]);};box.appendChild(r);});
  if(EV.length>FD){var mo=el('span','chip','показать ещё');mo.onclick=function(){FD+=FEED_N;feedOpen(true);};box.appendChild(mo);}
  sheet($('feed'),true);}
$('feedBtn').onclick=function(){feedOpen(false);};
/* ── миникарта: видна, когда схема приближена; нажатие и перетаскивание двигают вид ── */
var mm=$('mm'),mmS=$('mmSvg'),mmR=null,mmDots={},mmRaf=0,mmDrag=false;
function mmBuild(){
  var h=HV.split(/[ ,]+/).map(Number);if(!(h[2]>0&&h[3]>0))return;
  var ht=Math.max(54,Math.min(130,150*h[3]/h[2]));mm.style.width='150px';mm.style.height=ht+'px';
  mmS.setAttribute('viewBox',HV);mmS.setAttribute('preserveAspectRatio','xMidYMid meet');
  svg.querySelectorAll('.p').forEach(function(g){var c=g.querySelector('.card');if(!c)return;
    var r=document.createElementNS(NS,'rect');
    ['x','y','width','height'].forEach(function(a){r.setAttribute(a,c.getAttribute(a));});
    r.setAttribute('class','mmc');mmS.appendChild(r);mmDots[g.getAttribute('data-id')]=r;});
  mmR=document.createElementNS(NS,'rect');mmR.setAttribute('class','mmv');mmS.appendChild(mmR);}
function mmUpdate(){
  if(!mmR)return;var b=api.box(),on=b[2]<home[2]*0.9||b[3]<home[3]*0.9;
  mm.classList.toggle('on',on);if(!on)return;
  mmR.setAttribute('x',b[0]);mmR.setAttribute('y',b[1]);mmR.setAttribute('width',b[2]);mmR.setAttribute('height',b[3]);
}
function mmMarks(){PG.forEach(function(p){var d=mmDots[p[1]],g=p[0];if(!d)return;
  var c='mmc'+(g.classList.contains('sel')?' s':g.classList.contains('me')?' me':g.classList.contains('hl')?' h':'')+(g.classList.contains('tlh')||g.classList.contains('gone')?' x':'');
  if(d.getAttribute('class')!==c)d.setAttribute('class',c);});}
function mmSoon(){if(mmRaf)return;
  var run=function(){mmRaf=0;mmUpdate();mmMarks();};
  mmRaf=window.requestAnimationFrame?requestAnimationFrame(run):setTimeout(run,30);}
function mmPoint(e){var r=mmS.getBoundingClientRect(),s=Math.min(r.width/home[2],r.height/home[3]),
  ox=(r.width-home[2]*s)/2,oy=(r.height-home[3]*s)/2;
  return [home[0]+(e.clientX-r.left-ox)/s,home[1]+(e.clientY-r.top-oy)/s];}
function mmGo(e){var p=mmPoint(e),b=api.box();if(api.set)api.set([p[0]-b[2]/2,p[1]-b[3]/2,b[2],b[3]]);else api.go(p[0],p[1]);}
mm.addEventListener('pointerdown',function(e){e.preventDefault();mmDrag=true;try{mm.setPointerCapture(e.pointerId);}catch(x){}mmGo(e);});
mm.addEventListener('pointermove',function(e){if(mmDrag)mmGo(e);});
function mmEnd(){mmDrag=false;}
mm.addEventListener('pointerup',mmEnd);mm.addEventListener('pointercancel',mmEnd);
new MutationObserver(mmSoon).observe(svg,{attributes:true,attributeFilter:['viewBox','class'],subtree:true});
paintMe();mmBuild();mmSoon();
if(!EV.length){$('feedBtn').style.display='none';$('tlBtn').style.display='none';$('zev').style.display='none';}
/* ── запуск ── */
if(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches)document.body.classList.add('still');
draw(null);
/* ── звук: фоновая музыка и щелчок; включаются кнопкой «Войти» ── */
var SND=FT.snd||{},entered=false,sndOn=ls('ftsnd')!=='off',lastClk=0;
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
function enter(){if(entered)return;entered=true;try{sessionStorage.setItem('ftin','1');}catch(e){}$('intro').classList.add('gone');initAudio();playBg();fxStart();
  if(ls('ftseen')===null){ls('ftseen','1');sheet(hlp,true);}else gateCheck();
  setTimeout(function(){var i=$('intro');if(i&&i.parentNode)i.parentNode.removeChild(i);},600);}
$('enter').onclick=enter;
try{$('enter').focus();}catch(e){}
var autoIn=false;try{autoIn=(location.hash==='#me'||location.hash==='#all'||location.hash==='#fam')&&sessionStorage.getItem('ftin')==='1';}catch(e){}
if(autoIn){enter();var again=function(){playBg();document.removeEventListener('pointerdown',again,true);};
  document.addEventListener('pointerdown',again,true);}   /* музыку браузер даёт включить только по касанию */
fxApply();
window.__ftReady=true;
})();
"""
