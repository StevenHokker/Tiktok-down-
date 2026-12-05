# -*- coding: utf-8 -*-
"""Лёгкие эффекты страницы древа: статичный арт-фон, подсветка выбранной карточки, переходы по поколениям.

Раньше здесь были холст на 30 кадров в секунду, параллакс из пяти больших слоёв и анимации линий —
из-за них на телефоне тормозил зум и «мигали» куски схемы. Теперь фон рисуется один раз и не двигается,
единственная постоянная анимация — слабое мерцание бирюзовых глаз (только opacity, один слой).
Кнопка «✦» выключает и её.
"""

FX_UI = r"""<div id="bg" aria-hidden="true"><div id="bgA"></div><div id="bgG"></div></div>
"""

FX_CSS = r"""
@keyframes shake{20%{translate:-5px 0}40%{translate:4px 1px}60%{translate:-3px -1px}80%{translate:2px 0}}
.shake{animation:shake .4s linear!important}
body.bio #pan,body.bio #bn,body.bio .sheet .box{animation:appear .2s ease-out}
#res .it{animation:appear .2s ease-out}
.ov{animation:appear .3s}
"""

# Выполняется внутри скрипта страницы после applyStyle
FX_JS = r"""
var fx=(function(){
function all(q){return[].slice.call(svg.querySelectorAll(q));}
/* фон: рисуется один раз под ориентацию экрана и больше не пересобирается при зуме и сдвиге */
var A=$('bgA'),Gl=$('bgG'),ori='';
function paint(){var o=innerHeight>innerWidth?'p':'l';if(o===ori)return;ori=o;
  var w=o==='p'?600:1200,h=o==='p'?1100:700,vb='<svg viewBox="0 0 '+w+' '+h+'" preserveAspectRatio="xMidYMid slice">';
  A.innerHTML=vb+artBase(w,h)+'</svg>';Gl.innerHTML=vb+artGlints(w,h)+'</svg>';}
paint();window.addEventListener('resize',paint);

/* выбор участника: ореол вокруг карточки и светлая родня (остальные тускнеют через svg.dim) */
var prev=null;
function selected(){
  var sel=svg.querySelector('.p.sel'),id=sel?sel.getAttribute('data-id'):null;if(id===prev)return;prev=id;
  all('.halo').forEach(function(e){e.parentNode.removeChild(e);});
  all('.br').forEach(function(e){e.classList.remove('br');});
  if(!id)return;
  var sk=sel.querySelector('.skin');
  if(sk)sel.insertBefore(mk('path',{'class':'bio-x halo',d:sk.getAttribute('d')}),sk);
  var up=walk(id,par),down=walk(id,kid),dist={};dist[id]=0;
  Object.keys(up).forEach(function(k){dist[k]=1;});Object.keys(down).forEach(function(k){dist[k]=1;});
  all('.p').forEach(function(p){if(p.getAttribute('data-id') in dist)p.classList.add('br');});
  E.forEach(function(e){if(e.c in dist&&e.ps.some(function(p){return p in dist;}))e.el.classList.add('br');});
}
new MutationObserver(selected).observe(svg,{attributes:true,attributeFilter:['class']});

/* короткая дрожь при ошибке (CSS-анимация, без постоянной работы) */
function shake(e){if(document.body.classList.contains('still'))return;e.classList.remove('shake');void e.offsetWidth;e.classList.add('shake');}
$('q').addEventListener('input',function(){setTimeout(function(){var m=$('res').querySelector('.it.mu');if(m)shake($('q'));},0);});
new MutationObserver(function(){if($('bn').style.display==='block')shake($('bn'));}).observe($('bn'),{attributes:true,attributeFilter:['style']});

/* переход между поколениями */
var home=HV.split(' ').map(Number);
function generation(dir){var rows={};all('.p>rect.bx').forEach(function(c){var y=Math.round(+c.getAttribute('y'));(rows[y]=rows[y]||[]).push(+c.getAttribute('x')+c.getAttribute('width')/2);});
  var v=treeApi.box(),mid=v[1]+v[3]/2,mx=v[0]+v[2]/2,ys=Object.keys(rows).map(Number).sort(function(a,b){return a-b;});
  if(v[2]>home[2]*.55){mid=dir>0?-1e9:1e9;}
  var next=(dir>0?ys.filter(function(y){return y+40>mid+25;}):ys.filter(function(y){return y+40<mid-25;}).reverse())[0];
  if(next===undefined){shake($('ctl'));return;}
  treeApi.go(rows[next].sort(function(a,b){return Math.abs(a-mx)-Math.abs(b-mx);})[0],next+40);}
[['▲','Поколение выше',-1],['▼','Поколение ниже',1]].forEach(function(o){var b=el('button',null,o[0]);b.title=o[1];b.setAttribute('aria-label',o[1]);b.style.fontSize='15px';b.onclick=function(){generation(o[2]);};$('ctl').insertBefore(b,$('bAnim'));});

return{enter:function(){var w=$('wrap');if(!document.body.classList.contains('still'))w.classList.add('in');}};
})();
"""
