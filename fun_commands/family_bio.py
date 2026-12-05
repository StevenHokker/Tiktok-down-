# -*- coding: utf-8 -*-
"""Оформление «Бездна»: живая ткань, сосуды и холодное свечение. Только внешний вид страницы древа."""

BIO_UI = r"""<div id="aura" aria-hidden="true"></div>
<div id="intro" role="dialog" aria-label="Приглашение">
<svg class="org" viewBox="-160 -160 320 320" aria-hidden="true"><g class="veins"></g>
<g class="heart"><path class="lid" d="M-92 2C-60-62 48-70 94-4C52 60-50 66-92 2Z"/><circle class="iris" r="34"/><ellipse class="slit" rx="7" ry="29"/><circle cx="-11" cy="-13" r="5" fill="#e9fbff" opacity=".8"/></g></svg>
<h1>Древо крови</h1><p class="who"></p>
<p>Оно помнит каждый союз и каждую ветвь. Подойди ближе и посмотри, кто с кем сплетён.</p>
<button id="enter">Войти в древо</button></div>
"""

BIO_CSS = r"""
#aura,#intro{display:none}
#ctl #bAnim{font-size:17px}
@media (max-height:620px){#ctl{flex-direction:column;flex-wrap:wrap-reverse;max-height:96px}}
#pan .kin{margin:8px 0;padding:8px 11px;border:1px solid var(--dg);border-radius:12px;line-height:1.5}
#pan .sum{margin:6px 0;font-weight:700;line-height:1.45}
#pan .chain{margin:4px 0 8px;padding:7px 10px;border-radius:12px;background:var(--chip);line-height:1.5}
#pan .row.step{border-left:3px solid var(--ac);padding-left:10px;line-height:1.7}
#pan.mini .kin,#pan.mini .sum,#pan.mini .chain{display:none}
#intro{display:none;position:fixed;inset:0;z-index:50;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:20px;box-sizing:border-box;overflow:auto;color:#f2e1dc;font-family:Georgia,'Noto Serif',serif;
 background:radial-gradient(ellipse at 50% 34%,#4a1220 0,#1d0810 38%,#070406 75%),#070406;transition:opacity .7s,visibility .7s}
#intro.open{display:flex}#intro.gone{opacity:0;visibility:hidden}
#intro .org{width:min(78vw,320px);height:auto;flex:0 1 auto;max-height:46vh}
#intro .veins path{fill:none;stroke:#7d2332;stroke-linecap:round}
#intro .veins path:nth-child(3n){stroke:#4a5168}#intro .veins path:nth-child(4n){stroke:#6d3a2c}
#intro .lid{fill:#2a0b13;stroke:#a8404f;stroke-width:5}#intro .iris{fill:#3f6f7c;stroke:#9fd6dc;stroke-width:2}#intro .slit{fill:#07070a}
#intro .heart{animation:beat 3.2s ease-in-out infinite}
#intro h1{margin:14px 0 6px;font-size:clamp(28px,9vw,46px);font-weight:400;letter-spacing:3px;text-shadow:0 0 22px #b3263f}
#intro p{max-width:420px;margin:6px 0;line-height:1.55;color:#c3a4a9}
#intro button{margin-top:18px;padding:15px 34px;font:inherit;font-size:18px;color:#f8e9e5;border:1px solid #c25a69;border-radius:58% 42% 55% 45%/52% 60% 40% 48%;
 background:radial-gradient(circle at 30% 25%,#8d2436,#3a0d17 70%);box-shadow:0 0 28px #a3203866,inset 0 0 18px #0009}
@keyframes beat{0%,100%{transform:scale(1)}10%{transform:scale(1.045)}20%{transform:scale(1)}30%{transform:scale(1.025)}}
@keyframes breathe{0%,100%{opacity:.35}50%{opacity:.85}}
@keyframes rise{from{transform:translateY(24px);opacity:0}to{transform:none;opacity:1}}
@keyframes flow{to{stroke-dashoffset:-60}}
body.bio{font-family:Georgia,'Noto Serif',serif}
body.bio #aura{display:block;position:fixed;inset:0;pointer-events:none;z-index:1;animation:breathe 7s ease-in-out infinite;
 background:radial-gradient(ellipse at 50% 50%,transparent 52%,#4d0a1a88 100%)}
body.bio #q,body.bio .tb,body.bio #ctl button,body.bio #hint,body.bio #pan,body.bio .sheet .box,body.bio #res .it{
 border-color:#7e2f3c;color:var(--tx);background:radial-gradient(ellipse at 18% 0,#4a182399,transparent 60%),radial-gradient(ellipse at 90% 110%,#27304699,transparent 55%),#170a0ff2;
 box-shadow:0 4px 18px #000c,inset 0 0 16px #6d172955,inset 0 1px 0 #e6a3ae22}
body.bio #q{border-radius:26px 16px 28px 18px/20px 28px 18px 26px}
body.bio #q:focus{outline:0;border-color:#9fc4d0;box-shadow:0 0 16px #6f9fb066,inset 0 0 16px #6d172955}
body.bio .tb{border-radius:46% 54% 42% 58%/62% 52% 48% 38%;min-height:42px}
body.bio .tb:nth-of-type(2){border-radius:58% 42% 52% 48%/46% 60% 40% 54%}
body.bio #ctl button{border-radius:52% 48% 40% 60%/45% 55% 45% 55%;width:44px;height:44px}
body.bio #ctl button:nth-child(even){border-radius:40% 60% 55% 45%/58% 42% 58% 42%}
body.bio #hint{border-radius:26px 12px 24px 14px/14px 24px 12px 26px;color:#c9aeb2}
body.bio #pan{border-radius:34px 18px 30px 14px/20px 34px 16px 28px;padding:15px 17px;animation:rise .35s ease-out}
body.bio #pan .pn{font-weight:400;font-size:21px;text-shadow:0 0 14px #b3263f}
body.bio .chip{border:1px solid #6b2c3a;border-radius:55% 45% 50% 50%/60% 50% 50% 40%;background:#32141d;padding:2px 13px}
body.bio .chip.on{background:#8d2d40;color:#fff2ee;border-color:#e6a3ae}
body.bio #pan .go,body.bio .sheet .cl,body.bio #pan .x{border:1px solid #a34252;background:radial-gradient(circle at 30% 20%,#75212f,#321019 75%);border-radius:48% 52% 46% 54%/60% 55% 45% 40%}
body.bio #pan .x{border-radius:50%}
body.bio #pan .vic{background:#8f1624;border-radius:40% 60% 45% 55%/60% 40% 60% 40%;box-shadow:0 0 14px #ff30466e}
body.bio #pan .k1{border-color:#d58b7c}body.bio #pan .k2{border-color:#86a9c4}
body.bio #bn{background:#6e1a29;color:#fbe9e5;border:1px solid #e6a3ae;border-radius:28px 14px 26px 16px;box-shadow:0 0 20px #b3263f88}
body.bio .sheet{background:#050204cc}
body.bio .sheet .box{border:1px solid #7e2f3c;border-radius:48px 28px 0 0/32px 46px 0 0;animation:rise .35s ease-out}
body.bio .sw{border-radius:24px 14px 22px 16px;background:#2a1119}
body.bio .ov{background:#070305f5}body.bio .ov img{background:#0a0507}body.bio .ovb{background:#210c13}
body.bio svg .p>rect.bx{fill-opacity:0;stroke-opacity:0}
body.bio svg .p.sel>.skin{stroke:#bfe4ea;stroke-width:4}
body.bio svg .p.rb>.skin{stroke:#e0a08c;stroke-width:3;stroke-dasharray:9 5}
body.bio svg .p.rm>.skin{stroke:#8fb4d0;stroke-width:3;stroke-dasharray:3 4}
body.bio svg .rl.rl{font-style:italic}
body.bio:not(.still) svg.dim .e.hl>polyline:last-child{stroke-dasharray:22 8;animation:flow 1.8s linear infinite}
body.still *,body.still *:before{animation:none!important;transition:none!important}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
"""

# Вставляется внутрь скрипта страницы: видит svg, art, SC, rng, el, ls, $, NS, P
BIO_JS = r"""
var BIOPAL=['#a8333f','#8a5a48','#66789a','#b87884','#7d2c46','#9a6a55','#5f8791','#8c5578'];
function branch(r,x,y,a,len,w,d,out){
  var x2=x+Math.cos(a)*len,y2=y+Math.sin(a)*len,mx=(x+x2)/2+(r()-.5)*len*.7,my=(y+y2)/2+(r()-.5)*len*.7;
  out.push(['M'+x.toFixed(1)+' '+y.toFixed(1)+'Q'+mx.toFixed(1)+' '+my.toFixed(1)+' '+x2.toFixed(1)+' '+y2.toFixed(1),w]);
  if(d>0){branch(r,x2,y2,a-.25-r()*.55,len*.76,w*.62,d-1,out);branch(r,x2,y2,a+.25+r()*.55,len*.72,w*.58,d-1,out);}}
SC.abyss=function(){var r=rng(66),i,s='<defs><radialGradient id="a1" cx="50%" cy="48%" r="75%"><stop offset="0" stop-color="#1c0a12"/><stop offset="1" stop-color="#060305"/></radialGradient>';
  [['a2','#6e1428',.5],['a3','#35435e',.42],['a4','#5a3324',.34],['a5','#9fd6dc',.6]].forEach(function(g){s+='<radialGradient id="'+g[0]+'"><stop offset="0" stop-color="'+g[1]+'" stop-opacity="'+g[2]+'"/><stop offset="1" stop-color="'+g[1]+'" stop-opacity="0"/></radialGradient>';});
  s+='</defs><rect class="bx" width="1000" height="600" fill="url(#a1)"/><circle cx="160" cy="130" r="300" fill="url(#a2)"/><circle cx="830" cy="190" r="280" fill="url(#a3)"/><circle cx="620" cy="580" r="320" fill="url(#a2)"/><circle cx="90" cy="520" r="220" fill="url(#a4)"/>';
  for(i=0;i<110;i++)s+='<circle cx="'+(r()*1000|0)+'" cy="'+(r()*600|0)+'" r="'+(.4+r()*1.1).toFixed(1)+'" fill="#d9c6d4" opacity="'+(.15+r()*.5).toFixed(2)+'"/>';
  var v=[];[[-20,40,.5],[1020,90,2.6],[-20,470,-.35],[1020,520,3.7],[300,640,-1.5],[720,-40,1.7]].forEach(function(p){branch(r,p[0],p[1],p[2],105,13,5,v);});
  v.forEach(function(p,n){s+='<path d="'+p[0]+'" fill="none" stroke="'+['#4d1420','#3a0f19','#2a2d40','#43221b'][n%4]+'" stroke-width="'+p[1].toFixed(1)+'" stroke-linecap="round" opacity=".75"/>';
    if(p[1]>3)s+='<path d="'+p[0]+'" fill="none" stroke="#b9545f" stroke-width="'+(p[1]*.14).toFixed(1)+'" opacity=".35"/>';});
  [[0,1],[1000,-1]].forEach(function(q){for(var k=0;k<7;k++){var y=40+k*86;s+='<path d="M'+q[0]+' '+y+'q'+q[1]*90+' '+(-10)+' '+q[1]*118+' 56q'+(-q[1]*48)+' -34 '+(-q[1]*118)+' -22Z" fill="#241016" stroke="#6a3038" stroke-opacity=".5"/>';}});
  [[112,92,1],[905,455,.75],[868,66,.5]].forEach(function(e){s+='<g transform="translate('+e[0]+' '+e[1]+') scale('+e[2]+') rotate(-14)"><circle r="44" fill="url(#a5)" opacity=".4"/><path d="M-30 0Q0-22 30 0Q0 22-30 0Z" fill="#18222a" stroke="#6d3440" stroke-width="4"/><circle r="9" fill="#8cc3ca"/><ellipse rx="2" ry="8" fill="#05070a"/></g>';});
  return s;};
function mk(tag,at){var e=document.createElementNS(NS,tag);for(var k in at)e.setAttribute(k,at[k]);return e;}
function skinPath(x,y,w,h,seed){var r=rng(seed),pts=[],i,nx=Math.max(3,Math.round(w/46)),ny=2;
  function j(){return(r()-.5)*7;}
  for(i=0;i<nx;i++)pts.push([x+w*(i+.5)/nx,y+j()*.8]);for(i=0;i<ny;i++)pts.push([x+w+j(),y+h*(i+.5)/ny]);
  for(i=nx-1;i>=0;i--)pts.push([x+w*(i+.5)/nx,y+h+j()*.8]);for(i=ny-1;i>=0;i--)pts.push([x+j(),y+h*(i+.5)/ny]);
  function c(k){return k===nx-1?[x+w+2,y-2]:k===nx+ny-1?[x+w+2,y+h+2]:k===2*nx+ny-1?[x-2,y+h+2]:k===pts.length-1?[x-2,y-2]:null;}
  var d='M'+pts[0][0].toFixed(1)+' '+pts[0][1].toFixed(1);
  for(i=0;i<pts.length;i++){var n=pts[(i+1)%pts.length],p=pts[i],q=c(i)||[(p[0]+n[0])/2+j(),(p[1]+n[1])/2+j()];
    d+='Q'+q[0].toFixed(1)+' '+q[1].toFixed(1)+' '+n[0].toFixed(1)+' '+n[1].toFixed(1);}
  return d+'Z';}
function dress(S){
  document.body.classList.toggle('bio',!!S.bio);
  svg.querySelectorAll('.bio-x').forEach(function(e){e.parentNode.removeChild(e);});
  svg.querySelectorAll('.p>rect.bx').forEach(function(e){e.classList.remove('bx');e.removeAttribute('opacity');});
  if(!S.bio)return;
  var defs=mk('defs',{'class':'bio-x'});
  [['bgN','#43202b','#1a0a11'],['bgF','#6a2535','#2a0c17'],['bgV','#5c0f1c','#1d0409']].forEach(function(g){
    var l=mk('radialGradient',{id:g[0],cx:'35%',cy:'20%',r:'90%'});l.appendChild(mk('stop',{offset:0,'stop-color':g[1]}));l.appendChild(mk('stop',{offset:1,'stop-color':g[2]}));defs.appendChild(l);});
  svg.insertBefore(defs,svg.firstChild.nextSibling);
  svg.querySelectorAll('.e').forEach(function(g){var line=g.querySelector('polyline');if(!line)return;
    [].slice.call(g.querySelectorAll('polyline')).forEach(function(l){var u=l.cloneNode(false);u.setAttribute('class','bio-x bx');u.setAttribute('stroke-width',10);u.setAttribute('stroke-opacity','.2');u.removeAttribute('stroke-dasharray');g.insertBefore(u,g.firstChild);});});
  var n=0;
  svg.querySelectorAll('.p').forEach(function(g){var rc=g.querySelector('rect');if(!rc)return;n++;
    var x=+rc.getAttribute('x'),y=+rc.getAttribute('y'),w=+rc.getAttribute('width'),h=+rc.getAttribute('height'),
      vic=g.getAttribute('data-v')==='1',foc=g.getAttribute('data-f')==='1',d=skinPath(x,y,w,h,n*97+13),
      line=vic?'#e0404f':foc?S.c.focus_line:'#8d3441';
    var glow=mk('path',{'class':'bio-x',d:d,fill:'none',stroke:line,'stroke-width':9,'stroke-opacity':vic||foc?'.3':'.14'});
    var skin=mk('path',{'class':'bio-x skin',d:d,fill:'url(#'+(vic?'bgV':foc?'bgF':'bgN')+')',stroke:line,'stroke-width':2});
    var r=rng(n*31),v=[];branch(r,x+w-3,y+h-4,3.5+r()*.5,w*.12,1.8,2,v);branch(r,x+3,y+5,.3+r()*.4,w*.08,1.3,1,v);
    var vein=mk('path',{'class':'bio-x',d:v.map(function(p){return p[0];}).join(''),fill:'none',stroke:'#b5616d','stroke-width':1,'stroke-opacity':'.38'});
    g.insertBefore(glow,rc);g.insertBefore(skin,rc);g.insertBefore(vein,rc);
    rc.classList.add('bx');rc.setAttribute('opacity','0');});
}
function intro(done){
  var box=$('intro'),r=rng(9),v=[],i;
  for(i=0;i<9;i++){var a=i*.698;branch(r,Math.cos(a)*54,Math.sin(a)*40,a,38,7,3,v);}
  var g=box.querySelector('.veins');v.forEach(function(p){g.appendChild(mk('path',{d:p[0],'stroke-width':p[1].toFixed(1)}));});
  box.querySelector('.who').textContent=(svg.querySelector('title')||{}).textContent+' · душ в древе: '+Object.keys(P).length;
  box.classList.add('open');
  $('enter').onclick=function(){box.classList.add('gone');setTimeout(function(){box.classList.remove('open');done();},document.body.classList.contains('still')?0:700);};
}
(function(){var b=el('button',null,'✦');b.id='bAnim';
  function set(off){document.body.classList.toggle('still',off);b.style.opacity=off?'.45':'1';b.title=off?'Включить анимации':'Выключить анимации';b.setAttribute('aria-label',b.title);b.setAttribute('aria-pressed',off?'true':'false');}
  b.onclick=function(){var off=!document.body.classList.contains('still');ls('ftanim',off?'off':'on');set(off);};
  $('ctl').appendChild(b);set(ls('ftanim')==='off');})();
/* кнопки масштаба поднимаются над открытой карточкой, чтобы не закрывать её */
(function(){var c=$('ctl'),p=$('pan');
  function fit(){var h=p.offsetHeight;c.style.bottom=h?Math.max(104,h+16)+'px':'';}
  new MutationObserver(function(){fit();}).observe(p,{attributes:true,childList:true});
  new MutationObserver(function(){p.scrollTop=0;}).observe(p,{childList:true});
  window.addEventListener('resize',fit);})();
"""
