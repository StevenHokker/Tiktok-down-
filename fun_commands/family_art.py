# -*- coding: utf-8 -*-
"""Графика оформления «Бездна»: статичный арт-фон, орнаменты рамок, кожа карточек.

Всё рисуется один раз (SVG и CSS-градиенты), без фильтров, без canvas и без постоянной анимации:
слой фона не двигается и не перерисовывается при зуме, поэтому телефон не греется.
Палитра взята с референса: бордовый, малиновый, красный, фиолетовый и бирюзовые вспышки.
"""

from urllib.parse import quote


def _uri(svg):
    """SVG-строка -> url("data:...") для CSS."""
    return 'url("data:image/svg+xml,%s")' % quote(svg.replace("\n", ""), safe="/:=;,() '-")


# Угловой орнамент рамки: коготь, жилки и бирюзовый глаз-самоцвет (левый верхний угол)
_CORNER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<path d="M2 62C2 30 14 10 40 3C26 14 18 30 18 62Z" fill="#3d0a1c" stroke="#e0405f" stroke-width="1.4"/>'
    '<path d="M2 40C10 34 14 26 16 14M2 28C8 24 10 18 12 10" fill="none" stroke="#ff7d92" stroke-width=".9" opacity=".7"/>'
    '<path d="M40 3C52 2 60 5 62 8C54 8 46 10 40 14Z" fill="#7a1f9e" stroke="#c07bff" stroke-width="1"/>'
    '<path d="M18 22l7-3-3 7zM18 34l8-2-4 7z" fill="#ffd9d0" opacity=".85"/>'
    '<circle cx="30" cy="12" r="4.2" fill="#2de6d6"/><circle cx="30" cy="12" r="6.5" fill="none" stroke="#2de6d6" stroke-opacity=".4"/>'
    '<ellipse cx="30" cy="12" rx="1" ry="3.4" fill="#04141a"/></svg>')

# Правый нижний угол: то же, повёрнутое на 180°
_CORNER_BR = _CORNER.replace('viewBox="0 0 64 64">', 'viewBox="0 0 64 64"><g transform="rotate(180 32 32)">') + ''
_CORNER_BR = _CORNER_BR.replace("</svg>", "</g></svg>")

# Полоса клыков (повторяется по горизонтали)
_TEETH = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="9" viewBox="0 0 22 9">'
    '<path d="M0 0H22L19 0C17 3 15 6 13 9C11 6 10 3 9 0L6 0C5 2 4 5 3 7C2 5 1 2 0 0Z" fill="#f3c6bb" opacity=".9"/>'
    '<path d="M0 0H22V1.4H0Z" fill="#7b1228"/></svg>')

# Полоса клыков снизу (кнопки)
_TEETH_UP = _TEETH.replace('viewBox="0 0 22 9">', 'viewBox="0 0 22 9"><g transform="translate(0 9) scale(1 -1)">').replace("</svg>", "</g></svg>")

# Тонкая сеть сосудов для плиток панелей
_VEINS = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120">'
    '<path d="M0 90C30 80 40 50 70 46S110 20 120 0M60 120C58 96 74 84 84 66M20 0C26 22 14 38 30 58" '
    'fill="none" stroke="#a52346" stroke-width="1" opacity=".35"/>'
    '<path d="M70 46C76 60 96 62 120 74M30 58C44 62 52 72 52 92" fill="none" stroke="#6d3bd0" stroke-width=".8" opacity=".3"/>'
    '</svg>')

CSS_URIS = {
    "__CORNER__": _uri(_CORNER),
    "__CORNERB__": _uri(_CORNER_BR),
    "__TEETH__": _uri(_TEETH),
    "__TEETHUP__": _uri(_TEETH_UP),
    "__VEINS__": _uri(_VEINS),
}


def dress_css(css):
    for k, v in CSS_URIS.items():
        css = css.replace(k, v)
    return css


# ───────────────────────── арт-фон (выполняется в браузере один раз) ─────────────────────────
# Вставляется в скрипт страницы. Даёт: artBase(w,h) и artGlints(w,h) — разметка двух слоёв;
# SC.abyss(w,h) — внутренняя разметка для PNG (фон схемы).
ART_JS = r"""
var BIOPAL=['#ff4f73','#c23ad0','#8b7bff','#2de6d6','#ff8a5c','#e0408f','#6aa8ff','#e8506a'];
function branch(r,x,y,a,len,w,d,out){
  var x2=x+Math.cos(a)*len,y2=y+Math.sin(a)*len,mx=(x+x2)/2+(r()-.5)*len*.7,my=(y+y2)/2+(r()-.5)*len*.7;
  out.push(['M'+x.toFixed(1)+' '+y.toFixed(1)+'Q'+mx.toFixed(1)+' '+my.toFixed(1)+' '+x2.toFixed(1)+' '+y2.toFixed(1),w]);
  if(d>0){branch(r,x2,y2,a-.25-r()*.55,len*.76,w*.62,d-1,out);branch(r,x2,y2,a+.25+r()*.55,len*.72,w*.58,d-1,out);}}
function f1(n){return(Math.round(n*10)/10).toString();}
/* ряд изогнутых клыков вдоль кривой Безье P0..P3; side=±1 — в какую сторону растут */
function fangs(r,p,n,len,side,fill){
  var s='',i;
  function pt(t){var u=1-t;return[u*u*u*p[0][0]+3*u*u*t*p[1][0]+3*u*t*t*p[2][0]+t*t*t*p[3][0],u*u*u*p[0][1]+3*u*u*t*p[1][1]+3*u*t*t*p[2][1]+t*t*t*p[3][1]];}
  for(i=0;i<n;i++){
    var t=(i+.5)/n,a=pt(t-.5/n*.7),b=pt(t+.5/n*.7),c=pt(t),dx=b[0]-a[0],dy=b[1]-a[1],l=Math.hypot(dx,dy)||1,nx=-dy/l*side,ny=dx/l*side,
        L=len*(.55+r()*.7),bend=(r()-.5)*L*.7,tx=c[0]+nx*L+dx/l*bend,ty=c[1]+ny*L+dy/l*bend;
    s+='<path d="M'+f1(a[0])+' '+f1(a[1])+'Q'+f1(c[0]+nx*L*.55-dx/l*4)+' '+f1(c[1]+ny*L*.55-dy/l*4)+' '+f1(tx)+' '+f1(ty)+'Q'+f1(c[0]+nx*L*.45+dx/l*5)+' '+f1(c[1]+ny*L*.45+dy/l*5)+' '+f1(b[0])+' '+f1(b[1])+'Z" fill="'+fill+'" stroke="#3a0716" stroke-width="1.1"/>';
    s+='<path d="M'+f1(c[0])+' '+f1(c[1])+'Q'+f1(c[0]+nx*L*.5)+' '+f1(c[1]+ny*L*.5)+' '+f1(tx)+' '+f1(ty)+'" fill="none" stroke="#fff3ec" stroke-opacity=".55" stroke-width=".9"/>';}
  return s;}
/* челюсть: дёсны (тёмно-красная плоть) + клыки */
function jaw(r,p,thick,side,n,len){
  var d='M'+f1(p[0][0])+' '+f1(p[0][1])+'C'+f1(p[1][0])+' '+f1(p[1][1])+' '+f1(p[2][0])+' '+f1(p[2][1])+' '+f1(p[3][0])+' '+f1(p[3][1]);
  var back='L'+f1(p[3][0]-side*thick*1.4)+' '+f1(p[3][1]+(side>0?-1:1)*0)+'C'+f1(p[2][0]-side*thick*1.6)+' '+f1(p[2][1])+' '+f1(p[1][0]-side*thick*1.6)+' '+f1(p[1][1])+' '+f1(p[0][0]-side*thick*1.4)+' '+f1(p[0][1])+'Z';
  return '<path d="'+d+back+'" fill="url(#gum)" stroke="#e0405f" stroke-width="1.6" stroke-opacity=".7"/>'
    +'<path d="'+d+'" fill="none" stroke="#ff8fa0" stroke-opacity=".45" stroke-width="1" transform="translate('+(-side*4)+' 0)"/>'+fangs(r,p,n,len,side,'url(#fang)');}
/* гребень с шипами (фиолетово-синяя чешуя), шипы подсвечены розовым с одной стороны */
function ridge(r,p,thick,n,len){
  var s='',i;
  function pt(t){var u=1-t;return[u*u*u*p[0][0]+3*u*u*t*p[1][0]+3*u*t*t*p[2][0]+t*t*t*p[3][0],u*u*u*p[0][1]+3*u*u*t*p[1][1]+3*u*t*t*p[2][1]+t*t*t*p[3][1]];}
  var d='M'+f1(p[0][0])+' '+f1(p[0][1])+'C'+f1(p[1][0])+' '+f1(p[1][1])+' '+f1(p[2][0])+' '+f1(p[2][1])+' '+f1(p[3][0])+' '+f1(p[3][1]);
  s+='<path d="'+d+'" fill="none" stroke="#1d0f52" stroke-width="'+f1(thick)+'" stroke-linecap="round"/>';
  s+='<path d="'+d+'" fill="none" stroke="url(#scale)" stroke-width="'+f1(thick*.82)+'" stroke-linecap="round"/>';
  s+='<path d="'+d+'" fill="none" stroke="#7fb2ff" stroke-opacity=".55" stroke-width="1.2" stroke-dasharray="2 7" stroke-linecap="round" transform="translate(0 '+f1(-thick*.18)+')"/>';
  for(i=0;i<n;i++){var t=(i+.5)/n,a=pt(t-.02),b=pt(t+.02),c=pt(t),dx=b[0]-a[0],dy=b[1]-a[1],l=Math.hypot(dx,dy)||1,nx=dy/l,ny=-dx/l,L=len*(.6+r()*.7);
    var tx=c[0]+nx*L+dx/l*L*.35,ty=c[1]+ny*L+dy/l*L*.35,w=thick*.28;
    s+='<path d="M'+f1(c[0]-dx/l*w)+' '+f1(c[1]-dy/l*w)+'L'+f1(tx)+' '+f1(ty)+'L'+f1(c[0]+dx/l*w)+' '+f1(c[1]+dy/l*w)+'Z" fill="#4a2aa8" stroke="#1d0f52" stroke-width="1"/>'
      +'<path d="M'+f1(c[0]-dx/l*w)+' '+f1(c[1]-dy/l*w)+'L'+f1(tx)+' '+f1(ty)+'" stroke="#ff7ab8" stroke-opacity=".85" stroke-width="1.4" fill="none"/>';}
  return s;}
function artDefs(){
  return '<defs>'
   +'<linearGradient id="base" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2a0616"/><stop offset=".5" stop-color="#3b0a1e"/><stop offset="1" stop-color="#16030c"/></linearGradient>'
   +'<radialGradient id="gum" cx="50%" cy="50%" r="70%"><stop offset="0" stop-color="#b3203f"/><stop offset="1" stop-color="#4a0a1e"/></radialGradient>'
   +'<linearGradient id="fang" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe3d8"/><stop offset="1" stop-color="#d86a80"/></linearGradient>'
   +'<linearGradient id="scale" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b2aa0"/><stop offset=".55" stop-color="#6b2bd1"/><stop offset="1" stop-color="#c23ad0"/></linearGradient>'
   +'<radialGradient id="gland" cx="35%" cy="30%" r="75%"><stop offset="0" stop-color="#ff9aa8"/><stop offset=".45" stop-color="#c8203f"/><stop offset="1" stop-color="#5a0a20"/></radialGradient>'
   +'<radialGradient id="gA"><stop offset="0" stop-color="#c8153b" stop-opacity=".62"/><stop offset="1" stop-color="#c8153b" stop-opacity="0"/></radialGradient>'
   +'<radialGradient id="gB"><stop offset="0" stop-color="#6b2bd1" stop-opacity=".6"/><stop offset="1" stop-color="#6b2bd1" stop-opacity="0"/></radialGradient>'
   +'<radialGradient id="gC"><stop offset="0" stop-color="#e0408f" stop-opacity=".45"/><stop offset="1" stop-color="#e0408f" stop-opacity="0"/></radialGradient>'
   +'<radialGradient id="gT"><stop offset="0" stop-color="#2de6d6" stop-opacity=".6"/><stop offset="1" stop-color="#2de6d6" stop-opacity="0"/></radialGradient>'
   +'<radialGradient id="iris" cx="40%" cy="35%" r="70%"><stop offset="0" stop-color="#b8fff6"/><stop offset=".5" stop-color="#2de6d6"/><stop offset="1" stop-color="#0b7d86"/></radialGradient>'
   +'<radialGradient id="vig" cx="50%" cy="46%" r="75%"><stop offset=".35" stop-color="#0a0206" stop-opacity="0"/><stop offset="1" stop-color="#0a0206" stop-opacity=".78"/></radialGradient>'
   +'</defs>';}
/* слой 1: плоть, сухожилия, гребни, челюсти (статичный) */
function artBase(w,h){
  var r=rng(66),i,s=artDefs(),m=Math.min(w,h),tall=h>w;
  s+='<rect width="'+w+'" height="'+h+'" fill="url(#base)"/>';
  [[.15,.12,.7,'gA'],[.9,.28,.65,'gB'],[.62,.9,.8,'gA'],[.08,.72,.55,'gC'],[.5,.5,.6,'gB'],[.85,.78,.45,'gC']].forEach(function(b){
    s+='<circle cx="'+f1(b[0]*w)+'" cy="'+f1(b[1]*h)+'" r="'+f1(b[2]*Math.max(w,h)*.5)+'" fill="url(#'+b[3]+')"/>';});
  /* сухожилия: длинные дуги, три штриха — тёмный, красный, световой */
  var nS=tall?38:34;
  for(i=0;i<nS;i++){
    var x0=r()*w*1.2-w*.1,y0=-20+r()*h*.2,x1=x0+(r()-.5)*w*.9,y1=h*(.3+r()*.4),x2=x0+(r()-.5)*w*.9,y2=h*(.6+r()*.3),x3=x0+(r()-.5)*w,y3=h+20;
    var d='M'+f1(x0)+' '+f1(y0)+'C'+f1(x1)+' '+f1(y1)+' '+f1(x2)+' '+f1(y2)+' '+f1(x3)+' '+f1(y3),k=m*(.018+r()*.03);
    s+='<path d="'+d+'" fill="none" stroke="'+(i%5===0?'#1f0f4a':'#3d0a1c')+'" stroke-width="'+f1(k)+'" stroke-linecap="round" opacity=".9"/>'
     +'<path d="'+d+'" fill="none" stroke="'+(i%5===0?'#5a46c8':'#c8203f')+'" stroke-width="'+f1(k*.18)+'" opacity=".6" transform="translate('+f1(-k*.2)+' 0)"/>'
     +'<path d="'+d+'" fill="none" stroke="#ff8fa0" stroke-width=".8" opacity=".4" transform="translate('+f1(-k*.32)+' 0)"/>';}
  /* ветвящиеся сосуды из углов */
  var v=[];[[-10,h*.06,.45],[w+10,h*.12,2.7],[-10,h*.55,-.3],[w+10,h*.6,3.6],[w*.3,h+10,-1.55],[w*.78,-10,1.65]].forEach(function(q){branch(r,q[0],q[1],q[2],m*.2,m*.024,5,v);});
  v.forEach(function(q,n){s+='<path d="'+q[0]+'" fill="none" stroke="'+['#5a0f26','#3a0f19','#2a1f5a','#4a1020'][n%4]+'" stroke-width="'+f1(q[1])+'" stroke-linecap="round" opacity=".8"/>';
    if(q[1]>2.6)s+='<path d="'+q[0]+'" fill="none" stroke="#e0405f" stroke-width="'+f1(q[1]*.16)+'" opacity=".5"/>';});
  /* железы-пузыри */
  for(i=0;i<(tall?26:22);i++){var gr=m*(.012+r()*.022),gx=r()*w,gy=r()*h;
    s+='<circle cx="'+f1(gx)+'" cy="'+f1(gy)+'" r="'+f1(gr)+'" fill="url(#gland)" stroke="#3a0716" stroke-width="1.2" opacity=".85"/><circle cx="'+f1(gx-gr*.3)+'" cy="'+f1(gy-gr*.35)+'" r="'+f1(gr*.28)+'" fill="#ffd9de" opacity=".6"/>';}
  /* фиолетово-синие гребни со спинными шипами */
  s+=ridge(r,[[w*1.05,h*.02],[w*.7,h*.1],[w*.45,h*.05],[w*.1,h*.2]],m*.075,tall?9:13,m*.09);
  s+=ridge(r,[[-w*.05,h*.98],[w*.3,h*.86],[w*.6,h*.95],[w*1.05,h*.8]],m*.065,tall?8:12,m*.08);
  /* челюсти с клыками по краям */
  s+=jaw(r,[[0,h*.3],[w*.1,h*.38],[w*.07,h*.5],[0,h*.62]],m*.05,1,tall?7:9,m*.07);
  s+=jaw(r,[[w,h*.12],[w*.9,h*.2],[w*.93,h*.34],[w,h*.44]],m*.05,-1,tall?7:9,m*.07);
  s+=jaw(r,[[w*.2,h],[w*.35,h*.93],[w*.55,h*.94],[w*.72,h]],m*.05,1,tall?7:10,m*.06);
  s+='<rect width="'+w+'" height="'+h+'" fill="#0a0206" opacity=".3"/><rect width="'+w+'" height="'+h+'" fill="url(#vig)"/>';
  return s;}
/* слой 2: бирюзовые глаза и искры (единственное, что слегка пульсирует) */
function artGlints(w,h){
  var r=rng(12),m=Math.min(w,h),s=artDefs(),i;
  [[.2,.16,1],[.82,.46,.8],[.12,.78,.62],[.7,.07,.5],[.55,.93,.55]].forEach(function(e){
    var x=e[0]*w,y=e[1]*h,k=e[2]*m*.0016;
    s+='<g transform="translate('+f1(x)+' '+f1(y)+') scale('+f1(k*100)+') rotate(-14)"><circle r=".9" fill="url(#gT)"/>'
     +'<path d="M-.42 0Q0-.28 .42 0Q0 .28-.42 0Z" fill="#0a1a22" stroke="#7a2236" stroke-width=".05"/>'
     +'<circle r=".15" fill="url(#iris)"/><ellipse rx=".03" ry=".12" fill="#031014"/><circle cx="-.04" cy="-.05" r=".03" fill="#eafffd"/></g>';});
  for(i=0;i<46;i++){s+='<circle cx="'+f1(r()*w)+'" cy="'+f1(r()*h)+'" r="'+f1(.5+r()*1.4)+'" fill="'+(i%3?'#9ff7ee':'#ffd9de')+'" opacity="'+(.25+r()*.5).toFixed(2)+'"/>';}
  return s;}
SC.abyss=function(w,h){return artBase(w||1000,h||600)+artGlints(w||1000,h||600).replace(/<defs>.*?<\/defs>/,'');};
"""


# Кожа карточки и орнаменты (подключаются в dress(), вставляются в скрипт страницы)
SKIN_JS = r"""
/* контур карточки — «пластина»: срезанные когтевые углы и слегка вогнутые стороны */
function skinPath(x,y,w,h,seed,ins){
  var r=rng(seed),i=ins||0,c=Math.min(14,h*.3,w*.16),cut=c*(.8+r()*.5);
  x+=i;y+=i;w-=2*i;h-=2*i;
  function j(){return(r()-.5)*3;}
  var X2=x+w,Y2=y+h,mx=x+w/2;
  return 'M'+(x+cut).toFixed(1)+' '+y.toFixed(1)
   +'Q'+(mx*.7+x*.3).toFixed(1)+' '+(y-2.2+j()).toFixed(1)+' '+(mx).toFixed(1)+' '+(y+1.2).toFixed(1)
   +'Q'+(mx*.7+X2*.3).toFixed(1)+' '+(y-2+j()).toFixed(1)+' '+(X2-c*.5).toFixed(1)+' '+y.toFixed(1)
   +'L'+X2.toFixed(1)+' '+(y+c*1.1).toFixed(1)
   +'Q'+(X2+2.4).toFixed(1)+' '+(y+h/2).toFixed(1)+' '+X2.toFixed(1)+' '+(Y2-cut).toFixed(1)
   +'L'+(X2-cut).toFixed(1)+' '+Y2.toFixed(1)
   +'Q'+(mx*.7+X2*.3).toFixed(1)+' '+(Y2+2.2+j()).toFixed(1)+' '+mx.toFixed(1)+' '+(Y2-1).toFixed(1)
   +'Q'+(mx*.7+x*.3).toFixed(1)+' '+(Y2+2+j()).toFixed(1)+' '+(x+c*.5).toFixed(1)+' '+Y2.toFixed(1)
   +'L'+x.toFixed(1)+' '+(Y2-c*1.1).toFixed(1)
   +'Q'+(x-2.4).toFixed(1)+' '+(y+h/2).toFixed(1)+' '+x.toFixed(1)+' '+(y+cut).toFixed(1)+'Z';}
/* зубки вдоль верхней кромки одним путём */
function teethPath(x,y,w,seed){
  var r=rng(seed),n=Math.max(2,Math.round(w/26)),d='',i,s=w/n;
  for(i=0;i<n;i++){var a=x+i*s+s*.22,b=x+i*s+s*.78,t=(a+b)/2+(r()-.5)*s*.2;
    d+='M'+a.toFixed(1)+' '+(y+.4).toFixed(1)+'Q'+(t-1).toFixed(1)+' '+(y+3).toFixed(1)+' '+t.toFixed(1)+' '+(y+4.6+r()*1.8).toFixed(1)+'Q'+(t+1).toFixed(1)+' '+(y+3).toFixed(1)+' '+b.toFixed(1)+' '+(y+.4).toFixed(1)+'Z';}
  return d;}
"""
