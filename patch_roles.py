#!/usr/bin/env python3
# Патч: подписи родства в HTML-древе для ЛЮБОГО человека (в том числе в /родословная).
# Нажимаешь на человека, и над карточками остальных появляются подписи: отец, тёща,
# отчим, дядя, шурин, сват, внучка... Нужны patch_tree.py и patch_relatives.py (уже установленные).
# Запуск из папки бота:  python patch_roles.py
import shutil, sys

FI = "fun_commands/family_image.py"
MA = "fun_commands/marriage.py"
MARK = "HTML_ROLES_JS"

ROLES_BLOCK = '''

HTML_ROLES_JS = """
(function(){
var svg=document.getElementById('tree'),NS='http://www.w3.org/2000/svg';
var P={},par={},step={},sp={},ex={},kid={},hasFocus=false;
function W(v){return(v||'').split(' ').filter(Boolean);}
function add(o,k,v){(o[k]=o[k]||{})[v]=1;}
function K(o,x){return Object.keys(o[x]||{});}
function G(g,m,f,n){return g==='m'?m:g==='f'?f:n;}
function isStep(c,p){return !!(step[c]&&step[c][p]);}
svg.querySelectorAll('.p').forEach(function(g){P[g.getAttribute('data-id')]=g.getAttribute('data-g')||'';if(g.getAttribute('data-f')==='1')hasFocus=true;});
if(hasFocus)return;
svg.querySelectorAll('.e').forEach(function(e){var c=e.getAttribute('data-c');
  W(e.getAttribute('data-p')).forEach(function(p){if(c in P&&p in P){add(par,c,p);add(kid,p,c);}});
  W(e.getAttribute('data-s')).forEach(function(p){add(step,c,p);});});
svg.querySelectorAll('.m').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');
  if(!(a in P&&b in P))return;
  if(m.getAttribute('data-k')==='x'){add(ex,a,b);add(ex,b,a);}else{add(sp,a,b);add(sp,b,a);}});
function walk(F,rel){var out={},seen={},fr=[F],d=0;seen[F]=1;
  while(fr.length&&d<8){d++;var nx=[];fr.forEach(function(u){K(rel,u).forEach(function(v){if(!seen[v]){seen[v]=1;out[v]=d;nx.push(v);}});});fr=nx;}
  return out;}
function roles(F){
  var L={};
  function put(id,t){if(id!==F&&id in P&&!(id in L))L[id]=t;}
  var s0=K(sp,F)[0];
  if(s0)put(s0,G(P[s0],'муж','жена','супруг(а)'));
  K(ex,F).forEach(function(x){put(x,G(P[x],'бывший муж','бывшая жена','бывший(ая) супруг(а)'));});
  var anc=walk(F,par),desc=walk(F,kid);
  Object.keys(anc).sort(function(a,b){return anc[a]-anc[b];}).forEach(function(a){
    var d=anc[a],g=P[a],t;
    if(d===1)t=isStep(F,a)?G(g,'отчим','мачеха','приёмный родитель'):G(g,'отец','мать','родитель');
    else if(d===2)t=G(g,'дедушка','бабушка','дедушка/бабушка');
    else if(d===3)t=G(g,'прадедушка','прабабушка','прадед/прабабушка');
    else t='предок ('+d+'-е колено)';
    put(a,t);});
  Object.keys(desc).sort(function(a,b){return desc[a]-desc[b];}).forEach(function(k){
    var d=desc[k],g=P[k],t;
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
    put(o,full?G(P[o],'брат','сестра','брат/сестра'):G(P[o],'сводный брат','сводная сестра','сводный брат/сестра'));});
  K(kid,F).forEach(function(k){K(par,k).forEach(function(co){if(co!==F)put(co,G(P[co],'отец ребёнка','мать ребёнка','второй родитель'));});});
  Object.keys(desc).forEach(function(k){var p=K(sp,k)[0];if(!p)return;
    if(desc[k]===1){put(p,G(P[p],'зять','невестка','супруг(а) ребёнка'));}});
  var fg=P[F];
  if(s0){
    var spp=K(par,s0);
    spp.forEach(function(p){
      put(p,fg==='m'?G(P[p],'тесть','тёща','родитель жены'):fg==='f'?G(P[p],'свёкор','свекровь','родитель мужа'):G(P[p],'родитель супруга','родитель супруги','родитель супруга(и)'));});
    Object.keys(P).forEach(function(o){
      if(o===F||o===s0)return;
      if(!K(par,o).some(function(x){return spp.indexOf(x)>=0;}))return;
      put(o,fg==='m'?G(P[o],'шурин','свояченица','брат/сестра жены'):fg==='f'?G(P[o],'деверь','золовка','брат/сестра мужа'):G(P[o],'брат супруга(и)','сестра супруга(и)','брат/сестра супруга(и)'));});
  }
  sibs.forEach(function(s){var p=K(sp,s)[0];
    if(p)put(p,G(P[p],'зять','невестка','супруг(а) брата/сестры'));
    K(kid,s).forEach(function(k){put(k,G(P[k],'племянник','племянница','племянник/племянница'));});});
  mm.forEach(function(pr){K(par,pr).forEach(function(gp){K(kid,gp).forEach(function(u){
    if(u===pr||u===F||mine.indexOf(u)>=0)return;
    put(u,G(P[u],'дядя','тётя','дядя/тётя'));
    var p=K(sp,u)[0];if(p&&mine.indexOf(p)<0)put(p,G(P[p],'дядя','тётя','дядя/тётя'));
    K(kid,u).forEach(function(c){put(c,G(P[c],'двоюродный брат','двоюродная сестра','двоюродный брат/сестра'));});});});});
  Object.keys(desc).forEach(function(k){var p=K(sp,k)[0];if(!p)return;
    if(desc[k]===1){K(par,p).forEach(function(x){if(x!==F&&x!==s0)put(x,G(P[x],'сват','сватья','сват/сватья'));});}
    else if(desc[k]===2){var kg=P[k],who=kg==='m'?'внука':kg==='f'?'внучки':'внука/внучки';
      put(p,G(P[p],'муж','жена','супруг(а)')+' '+who);}});
  return L;
}
function clearTags(){svg.querySelectorAll('.rl').forEach(function(t){t.parentNode.removeChild(t);});}
function draw(F){
  clearTags();if(!F)return;
  var L=roles(F),bg=svg.querySelector('rect').getAttribute('fill')||'#16181e',n=parseInt(bg.slice(1),16),lt=((n>>16)&255)+((n>>8)&255)+(n&255)>384;
  svg.querySelectorAll('.p').forEach(function(g){
    var id=g.getAttribute('data-id'),t=L[id];if(id===F||!t)return;
    var r=g.querySelector('rect'),e=document.createElementNS(NS,'text');
    e.setAttribute('class','rl');e.setAttribute('x',+r.getAttribute('x')+r.getAttribute('width')/2);
    e.setAttribute('y',+r.getAttribute('y')-8);e.setAttribute('text-anchor','middle');
    e.setAttribute('font-size','20');e.setAttribute('fill',lt?'#8a5200':'#f2c14e');e.setAttribute('stroke',bg);
    e.setAttribute('stroke-width','5');e.setAttribute('paint-order','stroke');
    e.setAttribute('style','pointer-events:none');
    e.setAttribute('opacity',g.classList.contains('hl')?'1':'0.75');
    e.textContent=t;svg.appendChild(e);});
}
var last=null;
new MutationObserver(function(){
  var s=svg.querySelector('.p.sel'),id=s?s.getAttribute('data-id'):null;
  if(id===last)return;last=id;draw(id);
}).observe(svg,{attributes:true,attributeFilter:['class'],subtree:true});
var h=document.getElementById('hint');
if(h)h.textContent='Нажми на человека: родня, карточка и подписи, кто кем ему приходится. Двойное нажатие — сброс.';
})();
"""
'''

fi = open(FI, encoding="utf-8").read()
ma = open(MA, encoding="utf-8").read()
if MARK in fi:
    sys.exit("Уже установлено, ничего не делаю.")
if "HTML_EXTRA_JS" not in fi:
    sys.exit("Сначала установи patch_tree.py. Ничего не менял.")

E1_OLD = 'cv.begin("e long" if is_long else "e", c=child, p=" ".join(str(m) for m in members))'
E1_NEW = ('cv.begin("e long" if is_long else "e", c=child, p=" ".join(str(m) for m in members),\n'
          '                         s=" ".join(str(m) for m in members if kinds.get((child, m)) == "step"))')
E2_OLD = 'cv.begin("m", a=a, b=b)'
E2_NEW = 'cv.begin("m", a=a, b=b, k=kind)'
E3_OLD = 'cv.begin("p", id=pid)'
E3_NEW = 'cv.begin("p", id=pid, g=(graph.get("genders") or {}).get(pid) or "", f="1" if focus else "")'
E4_OLD = '"<script>" + HTML_EXTRA_JS + "</script>'
E4_NEW = '"<script>" + HTML_EXTRA_JS + HTML_ROLES_JS + "</script>'
M1_OLD = '''        "theme": theme or normalize_tree_theme(DEFAULT_TREE_THEME),
        "hidden": hidden,'''
M1_NEW = '''        "genders": {p: gender_of(db, chat_id, p) for p in shown},
        "theme": theme or normalize_tree_theme(DEFAULT_TREE_THEME),
        "hidden": hidden,'''
M2_OLD = '''        "labels": labels,
        "theme": theme or tree_theme(db, user_id),'''
M2_NEW = '''        "labels": labels,
        "genders": {pid: gender(pid) for pid in level},
        "theme": theme or tree_theme(db, user_id),'''

checks = [(fi, E1_OLD, 1), (fi, E2_OLD, 2), (fi, E3_OLD, 1), (fi, E4_OLD, 1),
          (ma, M1_OLD, 1), (ma, M2_OLD, 1)]
for text, old, n in checks:
    if text.count(old) != n:
        sys.exit("Не нашёл нужное место (другая версия файла или не стоят прошлые патчи). Ничего не менял.")

shutil.copy(FI, FI + ".bak_roles")
shutil.copy(MA, MA + ".bak_roles")
fi = fi.replace(E1_OLD, E1_NEW).replace(E2_OLD, E2_NEW).replace(E3_OLD, E3_NEW).replace(E4_OLD, E4_NEW)
fi = fi.replace("\n\ndef _hex(color):", ROLES_BLOCK + "\n\ndef _hex(color):", 1)
ma = ma.replace(M1_OLD, M1_NEW).replace(M2_OLD, M2_NEW)
open(FI, "w", encoding="utf-8").write(fi)
open(MA, "w", encoding="utf-8").write(ma)
print("Готово. Копии старых файлов: *.bak_roles. Перезапусти бота.")
