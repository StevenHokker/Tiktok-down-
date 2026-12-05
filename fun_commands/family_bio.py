# -*- coding: utf-8 -*-
"""Оформление «Бездна»: авторский арт-интерфейс в духе референса (плоть, клыки, гребни, бирюзовые глаза).

Только внешний вид страницы древа. Всё статично: SVG-арт рисуется один раз, рамки и кнопки — CSS-градиенты
и встроенные SVG-орнаменты. Ни фильтров, ни backdrop-filter, ни постоянного 3D.
"""

from fun_commands.family_art import ART_JS, SKIN_JS

BIO_UI = r"""<div id="intro" role="dialog" aria-label="Приглашение">
<svg class="org" viewBox="-160 -160 320 320" aria-hidden="true"><g class="veins"></g>
<g class="heart"><path class="lid" d="M-92 2C-60-62 48-70 94-4C52 60-50 66-92 2Z"/><circle class="iris" r="34"/><ellipse class="slit" rx="7" ry="29"/><circle cx="-11" cy="-13" r="5" fill="#e9fbff" opacity=".85"/></g></svg>
<h1>Древо крови</h1><p class="who"></p>
<p>Оно помнит каждый союз и каждую ветвь. Подойди ближе и посмотри, кто с кем сплетён.</p>
<button id="enter">Войти в древо</button></div>
"""

BIO_CSS = r"""
#intro{display:none}
#ctl #bAnim{font-size:18px}
@media (max-height:700px){#ctl{gap:6px}#ctl button{width:38px!important;height:38px!important;font-size:20px}}
@media (max-height:620px){#ctl{flex-direction:column;flex-wrap:wrap-reverse;max-height:96px}}
#ctl.row{flex-direction:row;flex-wrap:wrap;justify-content:flex-end;max-width:calc(100vw - 16px);right:8px}
#pan .kin{margin:8px 0;padding:8px 11px;border:1px solid var(--dg);border-radius:12px;line-height:1.5}
#pan .sum{margin:6px 0;font-weight:700;line-height:1.45}
#pan .chain{margin:4px 0 8px;padding:7px 10px;border-radius:12px;background:var(--chip);line-height:1.5}
#pan .row.step{border-left:3px solid var(--ac);padding-left:10px;line-height:1.7}
#pan.mini .kin,#pan.mini .sum,#pan.mini .chain{display:none}

/* ── вход ── */
#intro{position:fixed;inset:0;z-index:50;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:20px;box-sizing:border-box;overflow:auto;color:#fbe9e4;font-family:Georgia,'Noto Serif',serif;
 background:__CORNER__ no-repeat 6px 6px/84px 84px,__CORNERB__ no-repeat calc(100% - 6px) calc(100% - 6px)/84px 84px,
  radial-gradient(ellipse at 50% 38%,#5a0f2eb0 0,#1c0610d8 46%,#09020ff0 88%);transition:opacity .6s,visibility .6s}
#intro.open{display:flex}#intro.gone{opacity:0;visibility:hidden}
#intro .org{width:min(74vw,300px);height:auto;flex:0 1 auto;max-height:44vh}
#intro .veins path{fill:none;stroke:#b02a4a;stroke-linecap:round}
#intro .veins path:nth-child(3n){stroke:#6d3bd0}#intro .veins path:nth-child(4n){stroke:#7a2240}
#intro .lid{fill:#1c0610;stroke:#ff5a78;stroke-width:5}#intro .iris{fill:#2de6d6;stroke:#b8fff6;stroke-width:2.5}#intro .slit{fill:#031014}
#intro h1{margin:14px 0 6px;font-size:clamp(28px,9vw,46px);font-weight:400;letter-spacing:3px;color:#ffe9e4;text-shadow:0 2px 0 #5a0a20,0 0 22px #e0405f}
#intro p{max-width:420px;margin:6px 0;line-height:1.55;color:#e0b9c0}
#enter{margin-top:20px}
@keyframes beat{0%,100%{transform:scale(1)}10%{transform:scale(1.045)}20%{transform:scale(1)}30%{transform:scale(1.025)}}
@keyframes glint{from{opacity:.5}to{opacity:1}}
@keyframes appear{from{opacity:0}}
#intro .heart{animation:beat 3.6s ease-in-out infinite;transform-box:fill-box;transform-origin:center}

body.introing #wrap,body.introing #top,body.introing #ctl,body.introing #hint{visibility:hidden}
/* ── общий вид ── */
body.bio{font-family:Georgia,'Noto Serif',serif}
#bg{position:fixed;inset:0;z-index:0;overflow:hidden;background:#12040a;pointer-events:none;contain:strict}
#bg>div,#bg svg{position:absolute;inset:0;width:100%;height:100%;display:block}
#bgG{animation:glint 7s ease-in-out infinite alternate}
#wrap{z-index:1}
#wrap #tree>rect:first-of-type,#wrap #art{visibility:hidden}
#wrap.in{animation:appear .5s ease-out}

/* поиск */
body.bio #q{border:1px solid #b02a4a;border-radius:26px 12px 28px 14px/16px 26px 14px 24px;color:#fbe9e4;
 background:linear-gradient(#2a0914,#14040a);box-shadow:0 3px 12px #000c,inset 0 0 14px #7a1a3a88,inset 0 1px 0 #ff9aa833}
body.bio #q::placeholder{color:#b88a96}
body.bio #q:focus{outline:0;border-color:#2de6d6;box-shadow:0 0 0 2px #2de6d655,0 3px 12px #000c,inset 0 0 14px #7a1a3a88}
#res:empty{display:none}
body.bio #res{border:1px solid #8a2a45;border-radius:16px 8px 18px 10px;box-shadow:0 6px 16px #000d}
body.bio #res .it{background:#1c0710;color:#fbe9e4;border-bottom:1px solid #4a1228}
body.bio #res .it:active{background:#3a0f24}

/* кнопки-пасти: глянцевая мякоть с рядом клыков */
body.bio .tb,body.bio #pan .go,body.bio .sheet .cl,body.bio #enter{position:relative;overflow:hidden;color:#fbe9e4;font-weight:600;letter-spacing:.3px;text-shadow:0 1px 2px #000;
 border:1px solid #d0425f;border-radius:24px 10px 26px 12px/14px 26px 12px 24px;
 background:radial-gradient(120% 90% at 20% 0,#ff7d9244,transparent 55%),linear-gradient(#7a1232,#34081a 72%,#220510);
 box-shadow:0 3px 10px #000b,inset 0 1px 0 #ffb0bc55,inset 0 -6px 10px #0006}
body.bio .tb::after,body.bio #pan .go::after,body.bio .sheet .cl::after,body.bio #enter::after{content:"";position:absolute;left:10px;right:10px;bottom:0;height:7px;
 background:__TEETHUP__ repeat-x 0 0/20px 7px;opacity:.7;pointer-events:none}
body.bio .tb{min-height:44px}
body.bio .tb:nth-of-type(2){border-radius:12px 26px 10px 26px/26px 12px 24px 14px}
body.bio #pan .go,body.bio .sheet .cl{padding-bottom:14px}
body.bio #enter{padding:16px 40px 20px;font-size:18px;border-radius:30px 14px 32px 16px/18px 32px 16px 28px;border-color:#2de6d6;
 box-shadow:0 0 0 2px #2de6d633,0 4px 16px #000c,inset 0 1px 0 #ffb0bc55,inset 0 -6px 10px #0006}
body.bio .tb:active,body.bio #pan .go:active,body.bio .sheet .cl:active,body.bio #enter:active{transform:scale(.97);filter:brightness(1.2)}

/* кнопки управления — самоцветы в костяной оправе */
body.bio #ctl button{width:44px;height:44px;border-radius:50%;border:1.5px solid #ff7a92;color:#fff2ee;padding:0;
 background:radial-gradient(circle at 34% 26%,#ffb4c0 0,#e0405f 14%,#8c1535 46%,#2a0612 100%);
 box-shadow:0 3px 8px #000c,inset 0 -5px 8px #0008,0 0 0 3px #1a050c,0 0 0 4px #8a2442}
body.bio #ctl button:active{transform:scale(.92)}
body.bio #ctl #bAnim{border-color:#9ff7ee;background:radial-gradient(circle at 34% 26%,#d8fffb 0,#2de6d6 18%,#0b7d86 58%,#06242a 100%)}
body.still #ctl #bAnim{border-color:#6b4a56;background:radial-gradient(circle at 34% 26%,#6b4a56 0,#2a1a22 60%,#14080e 100%)}

/* панели: рамка-пасть с угловыми когтями, клыками сверху и сетью сосудов */
body.bio #hint,body.bio #pan,body.bio .sheet .box{color:#fbe9e4;border:1px solid #a02a48;
 background:__CORNER__ no-repeat 0 0/44px 44px,__CORNERB__ no-repeat 100% 100%/44px 44px,__TEETH__ repeat-x 0 0/18px 6px,__VEINS__ 0 0/120px 120px,
  radial-gradient(ellipse at 14% 0,#701c40a0,transparent 60%),radial-gradient(ellipse at 96% 110%,#34206faa,transparent 55%),linear-gradient(#200a14,#13050b);
 box-shadow:0 6px 20px #000d,inset 0 0 22px #7a1a3a55,inset 0 1px 0 #ffa0b030;
 border-radius:30px 14px 28px 16px/18px 30px 16px 26px}
body.bio #hint{font-size:13.5px;color:#e0b9c0;padding:13px 18px 11px 24px;
 background:__CORNER__ no-repeat 0 0/30px 30px,__CORNERB__ no-repeat 100% 100%/30px 30px,__TEETH__ repeat-x 0 0/18px 5px,
  radial-gradient(ellipse at 14% 0,#701c40a0,transparent 60%),linear-gradient(#200a14,#13050b)}
body.bio #pan{padding:18px 18px 15px}
body.bio .sheet .box{padding-top:20px;border-radius:44px 26px 0 0/30px 40px 0 0}
body.bio .sheet{background:#050204d0}
body.bio #pan .pn{font-weight:400;font-size:21px;color:#ffe9e4;text-shadow:0 1px 0 #5a0a20,0 0 12px #e0405f99}
body.bio #pan .pn.bad{color:#ff6a78}
body.bio #pan .pr,body.bio .mu{color:#c9a0aa}
body.bio #pan .vic{background:linear-gradient(#c01a30,#7a0a1c);border:1px solid #ff6a78;border-radius:40% 60% 45% 55%/60% 40% 60% 40%;box-shadow:0 0 10px #ff304666}
body.bio #pan .x{width:36px;height:36px;border:1.5px solid #ff7a92;border-radius:50%;color:#fff2ee;
 background:radial-gradient(circle at 34% 26%,#ffb4c0 0,#e0405f 14%,#8c1535 50%,#2a0612 100%);box-shadow:0 2px 6px #000c}
body.bio .chip{border:1px solid #8a2a45;border-radius:55% 45% 50% 50%/60% 50% 50% 40%;background:linear-gradient(#4a1230,#2a0a1a);padding:3px 13px;box-shadow:0 1px 4px #0008,inset 0 1px 0 #ff9aa833}
body.bio .chip:active{filter:brightness(1.3)}
body.bio .chip.on{background:linear-gradient(#17808a,#0b3f4a);border-color:#2de6d6;color:#eafffd;box-shadow:0 0 10px #2de6d655,inset 0 1px 0 #b8fff655}
body.bio .chip.bad{color:#ff6a78}
body.bio #pan .k1{border-color:#ffb27a}body.bio #pan .k2{border-color:#8b7bff}
body.bio #pan .lg span{background:#14060c}
body.bio #bn{background:linear-gradient(#8a1a38,#4a0c20);color:#fff2ee;border:1px solid #2de6d6;border-radius:28px 14px 26px 16px;box-shadow:0 0 0 2px #2de6d633,0 4px 14px #000c}
body.bio .ov{background:#070305f5}body.bio .ov img{background:#0a0507}body.bio .ovb{background:#210c13}

/* карточки на схеме */
body.bio svg .p>rect.bx{fill-opacity:0;stroke-opacity:0}
body.bio svg .p>.skin{stroke-linejoin:round}
body.bio svg .p.sel>.skin{stroke:#2de6d6;stroke-width:3.6}
body.bio svg .p.sel>.rim{stroke:#9ff7ee;opacity:.7}
body.bio svg .p.rb>.skin{stroke:#ffb27a;stroke-width:2.8;stroke-dasharray:9 5}
body.bio svg .p.rm>.skin{stroke:#8b7bff;stroke-width:2.8;stroke-dasharray:3 4}
svg .halo{fill:none;stroke:#2de6d6;stroke-width:10;stroke-opacity:.26;stroke-linejoin:round;pointer-events:none}
body.bio svg .rl.rl{font-style:italic}
body.bio #tree>text{paint-order:stroke;stroke:#12030a;stroke-width:3px;stroke-linejoin:round}
body.bio #tree>g:not(.p):not(.e):not(.m):not(.pp)>text{paint-order:stroke;stroke:#12030a;stroke-width:3px;stroke-linejoin:round}
svg.dim .br{opacity:1!important}

body.still *,body.still *:before,body.still *:after{animation:none!important;transition:none!important}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}

/* ── ABYSS / арт-дирекшн v2: органическая оболочка интерфейса ── */
:root{--bg:#090209;--card:#1b0611;--tx:#fff0ed;--mu:#d5a5b2;--bd:#a92850;--ac:#45f5e4;--chip:#351027;--dg:#ff526f;--hot:#ffbd75}
html,body{background:#090209}
#bg{background:radial-gradient(ellipse at 48% 42%,#40102b 0,#180713 46%,#080208 100%)}
#bg:after{content:"";position:absolute;inset:0;pointer-events:none;opacity:.22;background:repeating-linear-gradient(118deg,transparent 0 34px,#8d1740 35px,#8d1740 36px,transparent 37px 76px),repeating-linear-gradient(28deg,transparent 0 61px,#47206d 62px,#47206d 63px,transparent 64px 112px);mask-image:radial-gradient(ellipse at center,#000 0,transparent 82%)}
body.bio #top{max-width:760px;gap:8px}
body.bio #sb{filter:none}
body.bio #q{min-height:46px;padding-left:44px;border:1px solid #d34468;border-radius:18px 7px 19px 8px;background:linear-gradient(145deg,#390d22,#170611 72%);box-shadow:inset 0 0 0 1px #ff8ca51c,inset 0 -8px 18px #070108,0 5px 16px #000b}
body.bio #q:before{content:""}
body.bio .tb{min-height:43px;border:1px solid #d64b6c;border-radius:13px 5px 15px 7px;background:linear-gradient(150deg,#8c1740 0,#4c0c2b 48%,#200719 100%);box-shadow:inset 0 1px #ffc0ca55,inset 0 -5px 9px #080108aa,0 4px 10px #000b,0 0 0 1px #30091b;letter-spacing:.15px}
body.bio .tb:before{content:"";position:absolute;inset:3px;border:1px solid #ff8ba533;border-radius:inherit;pointer-events:none}
body.bio .tb:after,body.bio #pan .go:after,body.bio .sheet .cl:after,body.bio #enter:after{height:5px;opacity:.5}
body.bio #ctl{gap:9px}
body.bio #ctl button{border-radius:13px 5px 15px 7px;border:1px solid #ff829b;background:linear-gradient(145deg,#b92b59 0,#681333 48%,#210817 100%);box-shadow:inset 0 1px #ffd0d866,inset 0 -5px 9px #080108aa,0 4px 12px #000c,0 0 0 2px #260817,0 0 0 3px #8e2850;font-family:Georgia,serif}
body.bio #ctl #bAnim{border-color:#9cfff6;background:linear-gradient(145deg,#a8fff6 0,#168c91 38%,#07323d 100%);color:#eaffff;text-shadow:0 1px 3px #00191d}
body.still #ctl #bAnim{background:linear-gradient(145deg,#735a68,#24131f)}
body.bio #hint,body.bio #pan,body.bio .sheet .box{position:relative;isolation:isolate;border:1px solid #c33b60;border-radius:19px 7px 21px 9px;background:linear-gradient(135deg,#3b0d25eF,#1b0714 45%,#10050f 100%);box-shadow:inset 0 0 0 1px #ff9aaf22,inset 0 0 24px #8d164733,0 9px 26px #000e}
body.bio #hint:before,body.bio #pan:before,body.bio .sheet .box:before{content:"";position:absolute;z-index:-1;inset:4px;border:1px solid #792044;border-radius:15px 5px 17px 7px;pointer-events:none;background:linear-gradient(115deg,transparent 0 20%,#a51d4820 20.2%,transparent 21% 76%,#552b8b20 76.2%,transparent 77%)}
body.bio #hint{padding:12px 16px 12px 21px;color:#edc4ce;border-left:3px solid #35dccc}
body.bio #pan{padding:18px 17px 15px;max-height:48vh;overscroll-behavior:contain}
body.bio #pan .pn{font-size:22px;letter-spacing:.25px;text-shadow:0 0 14px #f0447890,0 1px #210511}
body.bio #pan .row{padding-bottom:5px;border-bottom:1px solid #7d234122}
body.bio .chip{border-radius:9px 4px 11px 5px;background:linear-gradient(135deg,#57132f,#26091d);border-color:#a9365a;box-shadow:inset 0 1px #ffb4c333,0 2px 5px #0008}
body.bio .chip.on{background:linear-gradient(135deg,#1d9291,#07404b);border-color:#72fff0}
body.bio #res{border:1px solid #c13b60;border-radius:13px 5px 15px 7px;background:#170611}
body.bio #res .it{background:linear-gradient(100deg,#310b20,#180713);border-bottom-color:#70203e}
body.bio #bn{border-radius:12px 5px 14px 6px;background:linear-gradient(110deg,#8d1740,#350b26);box-shadow:inset 0 0 0 1px #ffb0c044,0 0 0 2px #2de6d633,0 6px 18px #000d}
body.bio .sheet{background:#050108e8}
body.bio .sheet .box{border-radius:22px 8px 0 0;padding-top:22px}
body.bio .sheet h2{color:#ffe8ed;text-shadow:0 0 12px #d52c68}
body.bio .sheet .cl{border-radius:12px 5px 14px 6px}
body.bio #intro{background:radial-gradient(ellipse at 50% 40%,#5d1237 0,#26091b 40%,#090209 82%);}
body.bio #intro:before,body.bio #intro:after{content:"";position:absolute;width:42vw;height:42vw;max-width:300px;max-height:300px;border:1px solid #b12b58;border-radius:48% 52% 38% 62%;transform:rotate(32deg);opacity:.28;pointer-events:none}
body.bio #intro:after{transform:rotate(-32deg) scale(.78);border-color:#563b9b}
body.bio #intro h1{font-weight:600;letter-spacing:2px;text-shadow:0 2px #37071e,0 0 24px #f02d78}
body.bio #enter{border-radius:15px 5px 17px 7px;background:linear-gradient(145deg,#a52250,#4a0b2a 62%,#1b0613);box-shadow:inset 0 1px #ffd0d866,0 0 0 2px #2de6d633,0 8px 22px #000c}
body.bio .ovb{background:linear-gradient(90deg,#31091e,#12050e);border-bottom:1px solid #a92c50}
body.bio svg .p.sel>.skin{stroke:#65fff0;stroke-width:4}
body.bio svg .p.sel>.rim{stroke:#c3fff9;opacity:.95}
body.bio svg .p.rb>.skin{stroke:#ffb36e;stroke-width:3;stroke-dasharray:8 4}
body.bio svg .p.rm>.skin{stroke:#b38aff;stroke-width:3;stroke-dasharray:2 4}
body.bio svg .e polyline{stroke-linecap:round;stroke-linejoin:round}
body.bio svg .rl{font-family:Georgia,serif;font-weight:700;letter-spacing:.1px}
@media(max-width:420px){body.bio #top{left:6px;right:6px;top:6px;gap:6px}body.bio .tb{font-size:13px;padding:8px 5px;min-height:41px}body.bio #hint{font-size:12px;line-height:1.35;bottom:calc(8px + env(safe-area-inset-bottom,0px));}body.bio #pan{left:6px;right:6px;bottom:calc(6px + env(safe-area-inset-bottom,0px));max-height:48vh;padding:15px 13px}body.bio #ctl{right:7px;bottom:calc(100px + env(safe-area-inset-bottom,0px))}body.bio #ctl button{width:40px;height:40px}}
@media(prefers-reduced-motion:no-preference){body.bio .tb,body.bio #ctl button,body.bio .chip{transition:transform .16s ease,border-color .16s ease,background-color .16s ease}body.bio .tb:active,body.bio #ctl button:active{transform:translateY(1px) scale(.96)}}

"""

# Вставляется внутрь скрипта страницы: видит svg, art, SC, rng, el, ls, $, NS, P
BIO_JS = ART_JS + SKIN_JS + r"""
function mk(tag,at){var e=document.createElementNS(NS,tag);for(var k in at)e.setAttribute(k,at[k]);return e;}
function dress(S){
  document.body.classList.toggle('bio',!!S.bio);
  svg.querySelectorAll('.bio-x').forEach(function(e){e.parentNode.removeChild(e);});
  svg.querySelectorAll('.p>rect.bx').forEach(function(e){e.classList.remove('bx');e.removeAttribute('opacity');});
  if(!S.bio)return;
  var defs=mk('defs',{'class':'bio-x'});
  [['bgN','#4e1232','#1c0712'],['bgF','#74184a','#1b0a30'],['bgV','#8c0f20','#2a040b']].forEach(function(g){
    var l=mk('linearGradient',{id:g[0],x1:'0',y1:'0',x2:'.6',y2:'1'});l.appendChild(mk('stop',{offset:0,'stop-color':g[1]}));l.appendChild(mk('stop',{offset:1,'stop-color':g[2]}));defs.appendChild(l);});
  svg.insertBefore(defs,svg.firstChild.nextSibling);
  /* связи: тёмная «стенка сосуда» под линией */
  svg.querySelectorAll('.e').forEach(function(g){
    [].slice.call(g.querySelectorAll('polyline')).forEach(function(l){var u=l.cloneNode(false);u.setAttribute('class','bio-x bx');
      u.setAttribute('stroke','#12030a');u.setAttribute('stroke-width',(+l.getAttribute('stroke-width')||3)+4);u.setAttribute('stroke-opacity','.8');u.removeAttribute('stroke-dasharray');g.insertBefore(u,g.firstChild);});});
  var n=0;
  svg.querySelectorAll('.p').forEach(function(g){var rc=g.querySelector('rect');if(!rc)return;n++;
    var x=+rc.getAttribute('x'),y=+rc.getAttribute('y'),w=+rc.getAttribute('width'),h=+rc.getAttribute('height'),
      vic=g.getAttribute('data-v')==='1',foc=g.getAttribute('data-f')==='1',seed=n*97+13,
      line=vic?'#ff4a5c':foc?'#2de6d6':'#c23558';
    var skin=mk('path',{'class':'bio-x skin',d:skinPath(x,y,w,h,seed),fill:'url(#'+(vic?'bgV':foc?'bgF':'bgN')+')',stroke:line,'stroke-width':2});
    var rim=mk('path',{'class':'bio-x rim',d:skinPath(x,y,w,h,seed,4.5),fill:'none',stroke:line,'stroke-width':.8,opacity:.35});
    var teeth=mk('path',{'class':'bio-x',d:teethPath(x+8,y+2,w-16,seed),fill:'#f1c1b6',opacity:.6});
    var r=rng(n*31),v=[];branch(r,x+w-3,y+h-4,3.5+r()*.5,w*.12,1.8,2,v);branch(r,x+3,y+h-5,-.3-r()*.4,w*.08,1.3,1,v);
    var vein=mk('path',{'class':'bio-x',d:v.map(function(p){return p[0];}).join(''),fill:'none',stroke:'#e0506e','stroke-width':1,'stroke-opacity':'.45'});
    var gem=mk('circle',{'class':'bio-x',cx:x+w-12,cy:y+12,r:3.4,fill:vic?'#ff4a5c':'#2de6d6',stroke:'#0a1a22','stroke-width':1}),
        slit=mk('ellipse',{'class':'bio-x',cx:x+w-12,cy:y+12,rx:.8,ry:2.6,fill:'#031014'});
    [skin,rim,teeth,vein,gem,slit].forEach(function(e){g.insertBefore(e,rc);});
    rc.classList.add('bx');rc.setAttribute('opacity','0');});
}
function intro(done){
  var box=$('intro'),r=rng(9),v=[],i;
  for(i=0;i<9;i++){var a=i*.698;branch(r,Math.cos(a)*54,Math.sin(a)*40,a,38,7,3,v);}
  var g=box.querySelector('.veins');v.forEach(function(p){g.appendChild(mk('path',{d:p[0],'stroke-width':p[1].toFixed(1)}));});
  box.querySelector('.who').textContent=(svg.querySelector('title')||{}).textContent+' · душ в древе: '+Object.keys(P).length;
  box.classList.add('open');document.body.classList.add('introing');
  $('enter').onclick=function(){box.classList.add('gone');setTimeout(function(){box.classList.remove('open');document.body.classList.remove('introing');done();},document.body.classList.contains('still')?0:600);};
}
(function(){var b=el('button',null,'✦');b.id='bAnim';
  function set(off){document.body.classList.toggle('still',off);b.style.opacity=off?'.6':'1';b.title=off?'Включить анимации':'Выключить анимации';b.setAttribute('aria-label',b.title);b.setAttribute('aria-pressed',off?'true':'false');}
  b.onclick=function(){var off=!document.body.classList.contains('still');ls('ftanim',off?'off':'on');set(off);};
  $('ctl').appendChild(b);set(ls('ftanim')?ls('ftanim')==='off':!!(window.matchMedia&&matchMedia('(prefers-reduced-motion:reduce)').matches));})();
/* кнопки масштаба поднимаются над карточкой; если места мало — встают в ряд */
(function(){var c=$('ctl'),p=$('pan');
  function fit(){var h=p.style.display==='block'?p.offsetHeight:0;c.style.bottom=h?Math.max(104,h+16)+'px':'';
    c.classList.toggle('row',!!h&&innerHeight-h-16<c.scrollHeight+130);}
  new MutationObserver(fit).observe(p,{attributes:true,childList:true});
  new MutationObserver(function(){p.scrollTop=0;}).observe(p,{childList:true});
  window.addEventListener('resize',fit);})();
"""
