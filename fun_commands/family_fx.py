# -*- coding: utf-8 -*-
"""Анимации страницы древа: атмосфера, карточки, связи, интерфейс, окна.

Бережём телефон: фон двигается только через transform/opacity, частицы — один холст с низкой
частотой кадров, карточки и линии «оживают» только видимые на экране (с лимитом) и выбранные.
Кнопка «✦» выключает всё разом.
"""

FX_UI = r"""<div id="bg" aria-hidden="true">
<div class="plx" data-d=".015"><div class="art breathe"></div></div>
<div class="plx" data-d=".03"><div class="fog f1"></div><div class="fog f2"></div></div>
<div class="plx" data-d=".05"><div class="spot s1"></div><div class="spot s2"></div><div class="spot s3"></div>
<svg class="spin w1" viewBox="-100 -100 200 200"></svg><svg class="spin w2" viewBox="-100 -100 200 200"></svg></div>
<div class="plx" data-d=".08"><svg class="fibers" viewBox="0 0 400 800" preserveAspectRatio="none"></svg></div>
<div class="lamp"></div><div class="flash"></div></div>
<canvas id="dust" aria-hidden="true"></canvas>
<div id="shade" aria-hidden="true"><i></i></div>
"""

FX_CSS = r"""
#bg,#dust,#shade{position:fixed;inset:0;pointer-events:none;overflow:hidden}
#bg{z-index:0;background:#0a0507}#wrap{z-index:1}#dust{z-index:2;width:100%;height:100%}#shade{z-index:2}
#wrap #tree>rect:first-of-type,#wrap #art{visibility:hidden}
.plx{position:absolute;inset:-9%}
.art,.art svg{position:absolute;inset:0;width:100%;height:100%}
.breathe{animation:inhale 11s ease-in-out infinite}
.fog{position:absolute;width:150%;height:70%;left:-25%;background:radial-gradient(ellipse 34% 40% at 30% 50%,#6a4a6030,transparent 70%),radial-gradient(ellipse 30% 34% at 72% 55%,#4a5a782c,transparent 70%)}
.f1{top:2%;animation:drift 26s ease-in-out infinite alternate}.f2{bottom:0;animation:drift 34s ease-in-out infinite alternate-reverse}
.spot{position:absolute;border-radius:50%;background:radial-gradient(circle,#8f1c3455,transparent 68%);animation:swell 9s ease-in-out infinite}
.s1{width:70vmin;height:70vmin;left:-12vmin;top:18%}.s2{width:54vmin;height:54vmin;right:-8vmin;top:55%;animation-delay:-3s;background:radial-gradient(circle,#40537a4a,transparent 68%)}.s3{width:40vmin;height:40vmin;left:42%;top:4%;animation-delay:-6s}
.spin{position:absolute;opacity:.2;fill:none;stroke:#a0495a;animation:turn 90s linear infinite}
.w1{width:80vmin;height:80vmin;right:-24vmin;top:8%}.w2{width:58vmin;height:58vmin;left:-18vmin;bottom:4%;stroke:#66799c;animation-duration:130s;animation-direction:reverse}
.fibers{position:absolute;inset:0;width:100%;height:100%;fill:none;stroke:#a5525e;stroke-width:.8;opacity:.28}
.fibers{animation:sway 18s ease-in-out infinite alternate}
.lamp{position:absolute;inset:0;background:radial-gradient(ellipse at 50% 42%,#a3182f40,transparent 62%);animation:breathe 6s ease-in-out infinite}
.flash{position:absolute;inset:0;opacity:0;background:radial-gradient(circle at var(--fx,30%) var(--fy,40%),#c2213c66,transparent 45%);animation:flash 17s ease-in-out infinite}
#shade i{position:absolute;inset:-40%;background:radial-gradient(ellipse 22% 30% at 30% 40%,#0007,transparent 70%),radial-gradient(ellipse 26% 20% at 70% 68%,#0006,transparent 70%);animation:drift 23s ease-in-out infinite alternate}
@keyframes inhale{50%{transform:scale(1.07)}}
@keyframes drift{from{transform:translate3d(-9%,0,0)}to{transform:translate3d(9%,3%,0)}}
@keyframes swell{50%{transform:scale(1.28);opacity:.6}}
@keyframes turn{to{transform:rotate(360deg)}}
@keyframes sway{to{transform:translate(9px,-7px) skewX(3deg) scaleX(1.04)}}
@keyframes flash{0%,70%,100%{opacity:0}80%{opacity:.22}}
/* карточки */
svg .p>.skin,svg .p>.inner,svg .p>.vein,svg .p>.aura{transform-box:fill-box;transform-origin:center}
svg .p{transition:opacity .35s}
svg .e,svg .m,svg .pp{transition:opacity .35s}
svg .inner{opacity:0;pointer-events:none}svg .aura{opacity:.0;fill:#9fd6dc;pointer-events:none}
@media (hover:hover){svg .p:hover>.skin{stroke:#e6a3ae}}
.ring{fill:none;stroke:#bfe4ea;stroke-width:2;pointer-events:none;transform-box:fill-box;transform-origin:center;animation:ring 2.4s ease-out infinite;vector-effect:non-scaling-stroke}
@keyframes ring{from{transform:scale(.8);opacity:.85}to{transform:scale(1.7);opacity:0}}
/* связи */
svg .spark{fill:none;stroke:#ffd9de;stroke-width:4;stroke-linecap:round;stroke-dasharray:7 200;stroke-dashoffset:7;pointer-events:none;animation:spark 2.6s linear infinite;animation-delay:var(--d)}
@keyframes spark{0%{stroke-dashoffset:7}70%,100%{stroke-dashoffset:-100}}
svg.dim .br{opacity:1!important}svg.dim .e.br>polyline.glow{stroke-opacity:.55}
.twig{fill:none;stroke:#c4707c;stroke-width:1.4;pointer-events:none}
/* интерфейс */
#pan .x{z-index:3}
.chip{position:relative}
button,.chip{transition:transform .45s cubic-bezier(.3,2.2,.5,1),box-shadow .35s,filter .35s,border-radius .6s,opacity .3s}
body.bio button:active,body.bio .chip:active{transform:scale(.92,.88)!important;transition-duration:.08s;box-shadow:inset 0 5px 14px #000e!important}
body.bio .held{box-shadow:0 0 24px #ff6b7e,inset 0 0 18px #ff6b7e66!important;filter:brightness(1.35)}
#enter{animation:throb 4s ease-in-out infinite}
@keyframes throb{50%{opacity:.82}}
body.bio #intro .heart{animation:none}body.bio #intro .org{animation:beat 3.6s ease-in-out infinite}
.plx>*,.plx,.lamp,.flash,#shade i,#intro .org{will-change:transform,opacity;backface-visibility:hidden}
.wave,.print{position:fixed;pointer-events:none;z-index:70;border-radius:50%;transform:translate(-50%,-50%)}
.wave{width:90px;height:90px;border:2px solid #f0b0ba;animation:wave .6s ease-out forwards}
.print{width:46px;height:40px;border-radius:46% 54% 38% 62%/58% 44% 56% 42%;background:radial-gradient(circle,#0009 20%,#a8333f55 55%,transparent 72%);animation:print .7s ease-out forwards}
@keyframes wave{from{transform:translate(-50%,-50%) scale(.1);opacity:.9}to{transform:translate(-50%,-50%) scale(1);opacity:0}}
@keyframes print{from{transform:translate(-50%,-50%) scale(.5);opacity:1}to{transform:translate(-50%,-50%) scale(1.3) rotate(25deg);opacity:0}}
#ctl #bAnim{border-radius:50%!important;background:#5d1c2a!important}
body.still #ctl #bAnim{border-radius:30% 70% 70% 30%!important;background:#170a0f!important;transform:rotate(-90deg)}
.shake{animation:shake .4s linear!important}
@keyframes shake{20%{translate:-5px 0}40%{translate:4px 1px}60%{translate:-3px -1px}80%{translate:2px 0}}
#res .it,.chip.on{animation:appear .45s ease-out}
/* появление и растворение элементов и окон */
body.bio #pan,body.bio #bn,body.bio .sheet .box{animation:fogin .28s ease-out}
body.bio #pan.swap>*:not(.x){animation:page .25s ease-out}
@keyframes fogin{from{opacity:0;transform:translateY(14px)}}
@keyframes page{from{opacity:0;transform:translateX(14px)}}
@keyframes appear{from{opacity:0}}
.ov{animation:appear .5s}
body.still #dust,body.still .flash,body.still .spark,body.still .ring,body.still .twig,body.still .wave,body.still .print{display:none}
body.still .plx{transform:none!important}
"""

# Выполняется внутри скрипта страницы после applyStyle
FX_JS = r"""
var fx=(function(){
function off(){return document.body.classList.contains('still');}
function all(q){return[].slice.call(svg.querySelectorAll(q));}
var bg=$('bg'),r=rng(31),i,s;
bg.querySelector('.art').innerHTML='<svg viewBox="0 0 1000 600" preserveAspectRatio="xMidYMid slice">'+SC.abyss()+'</svg>';
[].forEach.call(bg.querySelectorAll('.spin'),function(w,n){var v=[];for(i=0;i<7;i++)branch(r,0,0,i*.898+n,30,3.2,2,v);
  s='<circle r="64" stroke-dasharray="3 9"/><circle r="88" stroke-width=".7"/>';v.forEach(function(p){s+='<path d="'+p[0]+'" stroke-width="'+p[1].toFixed(1)+'"/>';});w.innerHTML=s;});
s='';for(i=0;i<9;i++){var x=r()*400;s+='<path style="animation-delay:'+(-r()*14).toFixed(1)+'s" d="M'+x.toFixed(0)+' -20C'+(r()*400|0)+' 220 '+(r()*400|0)+' 520 '+(r()*400|0)+' 820"/>';}
bg.querySelector('.fibers').innerHTML=s;
var fl=bg.querySelector('.flash');fl.addEventListener('animationiteration',function(){fl.style.setProperty('--fx',(10+Math.random()*80|0)+'%');fl.style.setProperty('--fy',(10+Math.random()*80|0)+'%');});

/* частицы, пыль, мерцание и распад карточек — один холст, ~30 кадров в секунду */
var cv=$('dust'),cx=cv.getContext('2d'),W=0,H=0,R=1,P2=[],bits=[],last=0,run=0,cards=[],lines=[],hot=[],pairs=[],chosen=null,born=0;
function size(){R=Math.min(2,window.devicePixelRatio||1);W=innerWidth;H=innerHeight;cv.width=Math.round(W*R);cv.height=Math.round(H*R);P2=[];
  for(var i=0;i<80;i++)P2.push({k:i<22?0:i<56?1:2,x:Math.random()*W,y:Math.random()*H,vx:0,vy:0,r:.6+Math.random()*1.5,t:Math.random()*9});}
function box(g){var c=g.querySelector('rect.bx');return{x:+c.getAttribute('x'),y:+c.getAttribute('y'),w:+c.getAttribute('width'),h:+c.getAttribute('height'),g:g};}
function path(g){var l=g.querySelector('polyline.core')||g.querySelector('polyline:not(.bio-x)');if(!l)return null;
  var p=l.getAttribute('points').trim().split(/\s+/).map(function(a){return a.split(',').map(Number);}),n=[0];
  for(var i=1;i<p.length;i++)n.push(n[i-1]+Math.hypot(p[i][0]-p[i-1][0],p[i][1]-p[i-1][1]));return{p:p,n:n,g:g};}
function at2(L,k){var d=k*L.n[L.n.length-1],i=1;while(i<L.n.length-1&&L.n[i]<d)i++;var q=(d-L.n[i-1])/((L.n[i]-L.n[i-1])||1);
  return[L.p[i-1][0]+(L.p[i][0]-L.p[i-1][0])*q,L.p[i-1][1]+(L.p[i][1]-L.p[i-1][1])*q];}
function glow(x,y,r,c,a){var g=cx.createRadialGradient(x,y,0,x,y,r);g.addColorStop(0,'rgba('+c+','+a.toFixed(3)+')');g.addColorStop(1,'rgba('+c+',0)');cx.fillStyle=g;cx.fillRect(x-r,y-r,r*2,r*2);}
function round(x,y,w,h,r){cx.beginPath();cx.moveTo(x+r,y);cx.arcTo(x+w,y,x+w,y+h,r);cx.arcTo(x+w,y+h,x,y+h,r);cx.arcTo(x,y+h,x,y,r);cx.arcTo(x,y,x+w,y,r);cx.closePath();}
function comet(L,k,a){for(var j=0;j<5;j++){var q=k-j*.025;if(q<0)break;var p=at2(L,q);glow(p[0],p[1],11-j*1.6,'255,205,212',a*(1-j*.18));}}
function scene(t){var m=svg.getScreenCTM();if(!m)return;cx.save();cx.setTransform(R*m.a,0,0,R*m.d,R*m.e,R*m.f);
  var dim=svg.classList.contains('dim');
  cards.forEach(function(c,n){if(dim&&c.g!==chosen)return;var s=(Math.sin(t*1.15+n*.9)+1)/2,e=2+s*3;
    /* дыхание, окантовка, внутреннее свечение, свет за именем, прожилки */
    cx.strokeStyle='rgba(214,104,122,'+(.08+s*.2).toFixed(3)+')';cx.lineWidth=2;round(c.x-e,c.y-e,c.w+e*2,c.h+e*2,18+s*5);cx.stroke();
    glow(c.x+c.w/2,c.y+c.h*.55,c.w*.5,'232,86,106',.03+(1-s)*.08);
    glow(c.x+c.w/2,c.y+22,c.w*.3,'159,214,220',.02+.07*Math.pow((Math.sin(t*.7+n*2)+1)/2,3));
    cx.setLineDash([9,7]);cx.lineDashOffset=-t*7;cx.strokeStyle='rgba(196,112,124,.28)';cx.lineWidth=1;cx.beginPath();
    cx.moveTo(c.x+7,c.y+c.h-9);cx.bezierCurveTo(c.x+c.w*.3,c.y+c.h-22+s*7,c.x+c.w*.65,c.y+c.h+2-s*8,c.x+c.w-7,c.y+c.h-12);cx.stroke();cx.setLineDash([]);});
  if(!dim)lines.forEach(function(L,n){var k=(t*.28+n*.37)%2.2;if(k<=1)comet(L,k,.32);});
  hot.forEach(function(h){var k=(t*.45-h.d)%1.8;if(k>=0&&k<=1)comet(h.L,k,.75);});
  if(chosen){pairs.forEach(function(L){var k=(t*.4)%1.5;if(k<=1){comet(L,k*.5,.7);var p=at2(L,1-k*.5);glow(p[0],p[1],10,'255,205,212',.7);}});
    var c=box(chosen),x=c.x+c.w/2,y=c.y+c.h/2;
    for(var i=0;i<3;i++){var q=((t-born)*.38+i/3)%1;cx.strokeStyle='rgba(191,228,234,'+((1-q)*.45).toFixed(3)+')';cx.lineWidth=2;cx.beginPath();cx.ellipse(x,y,c.w*(.58+q*.45),c.h*(.65+q*.6),0,0,7);cx.stroke();}}
  cx.restore();}
function frame(now){run=requestAnimationFrame(frame);if(now-last<30)return;var dt=Math.min(3,(now-last)/33);last=now;
  cx.setTransform(R,0,0,R,0,0);cx.clearRect(0,0,W,H);
  scene(now/1000);
  P2.forEach(function(p){p.t+=.03*dt;var a;
    if(p.k===0){p.vx=Math.max(-.6,Math.min(.6,p.vx+(Math.random()-.5)*.12));p.vy=Math.max(-.6,Math.min(.6,p.vy+(Math.random()-.5)*.12));p.x=(p.x+p.vx*dt+W)%W;p.y=(p.y+p.vy*dt+H)%H;
      cx.fillStyle='rgba(168,222,228,.1)';cx.beginPath();cx.arc(p.x,p.y,p.r*3,0,7);cx.fill();cx.fillStyle='rgba(205,240,244,.55)';}
    else if(p.k===1){p.y+=(.18+p.r*.09)*dt;p.x+=Math.sin(p.t)*.15;a=Math.max(0,1-p.y/H);if(p.y>H*.97){p.y=-4;p.x=Math.random()*W;}cx.fillStyle='rgba(180,130,118,'+(a*.55).toFixed(2)+')';}
    else{a=Math.pow((Math.sin(p.t*.8)+1)/2,4)*.6;cx.fillStyle='rgba(255,232,238,'+a.toFixed(2)+')';}
    cx.beginPath();cx.arc(p.x,p.y,p.r,0,7);cx.fill();});
  bits=bits.filter(function(b){b.l-=.025*dt;if(b.l<=0)return false;var k=b.into?1-b.l:b.l;
    var x=b.into?b.sx+(b.x-b.sx)*k:b.x+(b.sx-b.x)*(1-k),y=b.into?b.sy+(b.y-b.sy)*k:b.y+(b.sy-b.y)*(1-k);
    cx.fillStyle='rgba(222,116,130,'+Math.min(1,b.l*1.6).toFixed(2)+')';cx.fillRect(x,y,2.4,2.4);return true;});}
function loop(){cancelAnimationFrame(run);run=0;if(!off()&&!document.hidden)run=requestAnimationFrame(frame);else cx.clearRect(0,0,cv.width,cv.height);}
function burst(g,into){if(off())return;var b=g.getBoundingClientRect();if(b.bottom<0||b.top>H||b.right<0||b.left>W||bits.length>400)return;
  for(var i=0;i<18;i++){var x=b.left+Math.random()*b.width,y=b.top+Math.random()*b.height;
    bits.push({x:x,y:y,sx:x+(Math.random()-.5)*110,sy:y+(Math.random()-.5)*110,l:1,into:into});}}

/* подготовка древа */
var defs=svg.querySelector('defs.bio-x'),g=mk('radialGradient',{id:'bgI'});
g.appendChild(mk('stop',{offset:0,'stop-color':'#e8566a','stop-opacity':.55}));g.appendChild(mk('stop',{offset:1,'stop-color':'#e8566a','stop-opacity':0}));defs.appendChild(g);
all('.p').forEach(function(p,n){var rc=p.querySelector('rect.bx'),sk=p.querySelector('.skin'),vn=sk.nextSibling;vn.classList.add('vein');
  var x=+rc.getAttribute('x'),y=+rc.getAttribute('y'),w=+rc.getAttribute('width'),h=+rc.getAttribute('height');
  p.style.setProperty('--d',(-(n%11)*.63).toFixed(2)+'s');
  p.insertBefore(mk('ellipse',{'class':'bio-x inner',cx:x+w/2,cy:y+h/2,rx:w*.46,ry:h*.44,fill:'url(#bgI)'}),vn.nextSibling);
  p.insertBefore(mk('ellipse',{'class':'bio-x aura',cx:x+w/2,cy:y+30,rx:w*.34,ry:20}),vn.nextSibling);});
all('.e,.m').forEach(function(e,n){var l=[].slice.call(e.querySelectorAll('polyline'));if(!l.length)return;
  e.style.setProperty('--d',(-(n%9)*.5).toFixed(2)+'s');if(e.classList.contains('e')){l[0].classList.add('glow');l[l.length-1].classList.add('core');}});

/* какие карточки и линии сейчас на экране: только их рисуем на холсте */
function live(){cards=[];lines=[];if(off())return;
  function seen(e){var b=e.getBoundingClientRect();return b.width>6&&b.bottom>0&&b.top<innerHeight&&b.right>0&&b.left<innerWidth;}
  all('.p').some(function(p){if(seen(p)&&p.getBoundingClientRect().width>34)cards.push(box(p));return cards.length>=16;});
  all('.e').some(function(e){if(seen(e)){var L=path(e);if(L)lines.push(L);}return lines.length>=14;});}

/* линии: прорастание, разветвление, импульсы */
function sparks(g,delay){var L=path(g);if(L&&hot.length<30)hot.push({L:L,d:delay});}
function twig(l,delay){if(!l.getTotalLength)return;var n=l.getTotalLength();if(n<40)return;var p=l.getPointAtLength(n*.55),v=[];
  branch(rng(n|0),p.x,p.y,(n|0)%2?.5:2.6,13,1.4,1,v);
  var t=mk('path',{'class':'twig fxs',d:v.map(function(a){return a[0];}).join('')});l.parentNode.appendChild(t);
  if(t.animate)t.animate([{opacity:0},{opacity:.9,offset:.35},{opacity:0}],{duration:2600,delay:delay,fill:'both'}).onfinish=function(){if(t.parentNode)t.parentNode.removeChild(t);};}
function grow(list,step,twigs){if(off())return;list.slice(0,60).forEach(function(g,n){var d=Math.min(n*step,2200);
  [].forEach.call(g.querySelectorAll('polyline:not(.spark)'),function(l){if(!l.animate)return;
    if(l.getAttribute('stroke-dasharray')){l.animate([{opacity:0},{opacity:1}],{duration:700,delay:d,fill:'backwards'});return;}
    l.setAttribute('pathLength',100);var a=l.animate([{strokeDasharray:'100 100',strokeDashoffset:100},{strokeDasharray:'100 100',strokeDashoffset:0}],{duration:800,delay:d,fill:'backwards',easing:'ease-out'});
    a.onfinish=a.oncancel=function(){l.removeAttribute('pathLength');};});
  if(twigs&&n<10){var c=g.querySelector('polyline.core');if(c)twig(c,d+500);}});}

/* выбор участника: ветвь, волны, кольца, распад остальных */
function clean(){hot=[];pairs=[];chosen=null;all('.fxs').forEach(function(e){e.parentNode.removeChild(e);});all('.br').forEach(function(e){e.classList.remove('br');});}
var prev=null,wasPath='';
function selected(){
  var sel=svg.querySelector('.p.sel'),id=sel?sel.getAttribute('data-id'):null;if(id===prev)return;prev=id;clean();
  if(!id)return;
  chosen=sel;born=performance.now()/1000;
  var up=walk(id,par),down=walk(id,kid),dist={};dist[id]=0;
  Object.keys(up).forEach(function(k){dist[k]=up[k];});Object.keys(down).forEach(function(k){dist[k]=down[k];});
  all('.p').forEach(function(p){var i=p.getAttribute('data-id');if(i in dist)p.classList.add('br');});
  var n=0;E.forEach(function(e){if(e.c in dist&&e.ps.some(function(p){return p in dist;})){e.el.classList.add('br');if(n++<40)sparks(e.el,Math.max(0,(dist[e.c]||1)-1)*.45);}});
  M.forEach(function(m){if((m.a===id||m.b===id)&&m.el.classList.contains('m')){sparks(m.el,0);merge(m.el);}});
  grow(E.filter(function(e){return e.el.classList.contains('hl');}).map(function(e){return e.el;}),130,true);
  n=0;all('.p:not(.hl):not(.br)').some(function(p){var b=p.getBoundingClientRect();if(b.width>30&&b.bottom>0&&b.top<innerHeight){burst(p,false);n++;}return n>=3;});
}
/* слияние: две нити от супругов сходятся в одну точку */
function merge(g){var L=path(g);if(L)pairs.push(L);}
/* найденный путь: импульс идёт от первого человека ко второму, связь формируется по шагам */
function route(){var steps=pan.querySelectorAll('.row.step').length,key=steps?pan.querySelector('.pn').textContent:'';
  if(!steps){wasPath='';return;}if(key===wasPath)return;wasPath=key;clean();
  var lines=all('.e.hl,.m.hl');lines.forEach(function(g,n){sparks(g,n*.4);});grow(lines,320,true);}

var pan=$('pan'),shown='';
new MutationObserver(function(){var t=pan.querySelector('.pn');if(!t)return;
  var changed=shown&&shown!==t.textContent;shown=t.textContent;pan.classList.toggle('swap',!!changed);
  setTimeout(route,0);}).observe(pan,{childList:true});
new MutationObserver(function(){if(pan.style.display==='none')shown='';}).observe(pan,{attributes:true,attributeFilter:['style']});
new MutationObserver(selected).observe(svg,{attributes:true,attributeFilter:['class']});

/* параллакс и обновление «живых» */
var home=HV.split(' ').map(Number),wait=0;
function moved(){if(!off()){var v=treeApi.box(),dx=(v[0]+v[2]/2-home[2]/2)/v[2],dy=(v[1]+v[3]/2-home[3]/2)/v[3],z=Math.log(home[2]/v[2]);
    [].forEach.call(bg.querySelectorAll('.plx'),function(p){var d=+p.getAttribute('data-d'),m=d*100;
      p.style.transform='translate3d('+(-Math.tanh(dx*.6)*m).toFixed(2)+'%,'+(-Math.tanh(dy*.6)*m).toFixed(2)+'%,0) scale('+(1+Math.max(-.2,z)*d*.8).toFixed(3)+')';});}
  clearTimeout(wait);wait=setTimeout(live,300);}
new MutationObserver(moved).observe(svg,{attributes:true,attributeFilter:['viewBox']});

/* касания: волна, отпечаток, удержание, дрожь */
var hold=0,held=null;
function drop(c,x,y){var e=el('div',c);e.style.left=x+'px';e.style.top=y+'px';document.body.appendChild(e);setTimeout(function(){document.body.removeChild(e);},750);}
var at=null;
function release(){clearTimeout(hold);if(held){held.classList.remove('held');var k=held.querySelector('.held');if(k)k.classList.remove('held');held=null;}}
document.addEventListener('pointermove',function(e){if(at&&Math.abs(e.clientX-at[0])+Math.abs(e.clientY-at[1])>8)release();},true);
document.addEventListener('pointerdown',function(e){release();at=[e.clientX,e.clientY];if(off())return;
  var b=e.target.closest&&e.target.closest('button,.chip,#res .it');if(!b)return;drop('wave',e.clientX,e.clientY);drop('print',e.clientX,e.clientY);
  release();hold=setTimeout(function(){held=b;b.classList.add('held');if(b.classList.contains('p'))b.querySelector('.skin').classList.add('held');},420);},true);
['pointerup','pointercancel'].forEach(function(n){document.addEventListener(n,release,true);});
function shake(e){if(off())return;e.classList.remove('shake');void e.offsetWidth;e.classList.add('shake');}
$('q').addEventListener('input',function(){setTimeout(function(){var m=$('res').querySelector('.it.mu');if(m)shake($('q'));},0);});
new MutationObserver(function(){if($('bn').style.display==='block')shake($('bn'));}).observe($('bn'),{attributes:true,attributeFilter:['style']});

/* переход между поколениями */
function generation(dir){var rows={};all('.p>rect.bx').forEach(function(c){var y=Math.round(+c.getAttribute('y'));(rows[y]=rows[y]||[]).push(+c.getAttribute('x')+c.getAttribute('width')/2);});
  var v=treeApi.box(),mid=v[1]+v[3]/2,mx=v[0]+v[2]/2,ys=Object.keys(rows).map(Number).sort(function(a,b){return a-b;});
  if(v[2]>home[2]*.55){mid=dir>0?-1e9:1e9;}
  var next=(dir>0?ys.filter(function(y){return y+40>mid+25;}):ys.filter(function(y){return y+40<mid-25;}).reverse())[0];
  if(next===undefined){shake($('ctl'));return;}
  treeApi.go(rows[next].sort(function(a,b){return Math.abs(a-mx)-Math.abs(b-mx);})[0],next+40);}
[['▲','Поколение выше',-1],['▼','Поколение ниже',1]].forEach(function(o){var b=el('button',null,o[0]);b.title=o[1];b.setAttribute('aria-label',o[1]);b.style.fontSize='15px';b.onclick=function(){generation(o[2]);};$('ctl').insertBefore(b,$('bAnim'));});

function toggle(){clean();loop();live();moved();}
new MutationObserver(function(){var o=off();if(o!==toggle.was){toggle.was=o;toggle();}}).observe(document.body,{attributes:true,attributeFilter:['class']});
toggle.was=off();
document.addEventListener('visibilitychange',loop);window.addEventListener('resize',function(){size();live();});
size();loop();live();
return{enter:function(){live();if(off())return;var n=0;all('.p').forEach(function(p){if(n<40&&p.animate){
  var b=p.getBoundingClientRect();if(b.bottom<0||b.top>innerHeight)return;if(n<20)burst(p,true);
  p.animate([{opacity:0},{opacity:1}],{duration:600,delay:n*35,fill:'backwards'});n++;}});
  grow(E.map(function(e){return e.el;}),70,true);}};
})();
"""
