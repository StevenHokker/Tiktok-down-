#!/usr/bin/env python3
# Патч: поиск, карточка человека, «найти связь» и PNG в HTML-древе бота.
# Запуск из папки бота:  python patch_tree.py
import shutil, sys

PATH = "fun_commands/family_image.py"
MARK = "HTML_EXTRA_JS"

EXTRA = '''

# ── Расширения HTML-древа: поиск, карточка, связь между людьми, PNG ──
HTML_EXTRA_CSS = """<style>
#sb{position:fixed;left:12px;top:12px;width:min(70vw,320px);z-index:5}
#q{width:100%;box-sizing:border-box;padding:10px 14px;border-radius:22px;border:1px solid #c9b99a;background:#fffffff0;font-size:16px;color:#2b2b2b}
#res .it{background:#fffffff5;color:#2b2b2b;padding:10px 14px;border-bottom:1px solid #e6dcc6;font-size:15px}
#pan{display:none;position:fixed;left:12px;right:72px;bottom:14px;max-height:42vh;overflow:auto;background:#fffffff5;color:#2b2b2b;border-radius:14px;padding:12px 14px;box-shadow:0 2px 8px #0004;font-size:14px}
#pan .pn{font-size:18px;font-weight:bold;padding-right:24px}#pan .pr{color:#7a705e;margin-bottom:6px}
#pan .x{position:absolute;right:12px;top:6px;font-size:24px;color:#7a705e}
#pan .row{margin:5px 0;line-height:1.9}#pan .hot{color:#b36b00;font-weight:bold}
.chip{display:inline-block;background:#efe6d2;border-radius:12px;padding:2px 10px;margin:0 4px 2px 0}
#pan .go{margin-top:6px;padding:8px 14px;border-radius:18px;border:1px solid #c9b99a;background:#fff;font-size:14px}
</style>
"""

HTML_EXTRA_UI = """<div id="sb"><input id="q" placeholder="Поиск по имени" autocomplete="off"><div id="res"></div></div>
<div id="pan"></div>
"""

HTML_EXTRA_JS = """
(function(){
var svg=document.getElementById('tree'),api=window.treeApi,HV=svg.getAttribute('viewBox');
var P={},A={},E=[];
function link(a,b,t){(A[a]=A[a]||[]).push([b,t]);}
function W(v){return(v||'').split(' ').filter(Boolean);}
function $(i){return document.getElementById(i);}
function el(tag,cls,txt){var e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e;}
svg.querySelectorAll('.p').forEach(function(g){var t=[].map.call(g.querySelectorAll('text'),function(x){return x.textContent;});var r=t.length>1?t.pop():'';P[g.getAttribute('data-id')]={el:g,name:t.join(' '),role:r};});
svg.querySelectorAll('.e').forEach(function(e){var c=e.getAttribute('data-c'),ps=W(e.getAttribute('data-p'));E.push({el:e,c:c,ps:ps});ps.forEach(function(p){if(P[p]&&P[c]){link(p,c,'c');link(c,p,'p');}});});
svg.querySelectorAll('.m,.pp').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');if(P[a]&&P[b]){link(a,b,'s');link(b,a,'s');}});
var LBL={c:'ребёнок',p:'родитель',s:'супруг(а)'};
function uniq(a){return a.filter(function(v,i){return a.indexOf(v)===i;});}
function nb(id,t){return uniq((A[id]||[]).filter(function(x){return x[1]===t;}).map(function(x){return x[0];}));}
function reach(id,t){var seen={},st=[id],n=0;while(st.length){var u=st.pop();nb(u,t).forEach(function(v){if(!seen[v]){seen[v]=1;n++;st.push(v);}});}return n;}
function sibs(id){var r=[];nb(id,'p').forEach(function(p){r=r.concat(nb(p,'c'));});return uniq(r).filter(function(x){return x!==id;});}
function go(id){api.pick(id);api.focus(id);}
var pan=$('pan'),hint=$('hint'),linkFrom=null,lastId=null;
function chips(box,ids){ids.forEach(function(i){var c=el('span','chip',P[i].name);c.onclick=function(){go(i);};box.appendChild(c);});}
function row(t,ids){if(!ids.length)return;var r=el('div','row');r.appendChild(el('b',null,t+': '));chips(r,ids);pan.appendChild(r);}
function show(id){
  pan.innerHTML='';
  if(!id){pan.style.display='none';hint.style.display='';return;}
  pan.style.display='block';hint.style.display='none';
  var p=P[id],x=el('span','x','×');x.onclick=function(){api.reset();};pan.appendChild(x);
  pan.appendChild(el('div','pn',p.name));pan.appendChild(el('div','pr',p.role));
  row('Родители',nb(id,'p'));row('Супруг(а)',nb(id,'s'));row('Дети',nb(id,'c'));row('Братья/сёстры',sibs(id));
  pan.appendChild(el('div','row','Предков в древе: '+reach(id,'p')+' · потомков: '+reach(id,'c')));
  var b=el('button','go','Найти связь с…');b.onclick=function(){linkFrom=id;pan.appendChild(el('div','row hot','Нажми на второго человека'));b.style.display='none';};
  pan.appendChild(b);
}
function path(a,b){
  var prev={};prev[a]=null;var q=[a];
  while(q.length){var u=q.shift();if(u===b)break;(A[u]||[]).forEach(function(x){if(!(x[0] in prev)){prev[x[0]]=[u,x[1]];q.push(x[0]);}});}
  if(!(b in prev))return null;var s=[],v=b;while(prev[v]){s.unshift([prev[v][0],v,prev[v][1]]);v=prev[v][0];}return s;
}
function showPath(a,b){
  var s=path(a,b);pan.innerHTML='';pan.style.display='block';hint.style.display='none';
  var x=el('span','x','×');x.onclick=function(){api.reset();};pan.appendChild(x);
  pan.appendChild(el('div','pn',P[a].name+' → '+P[b].name));
  if(!s){pan.appendChild(el('div','row','Связи в этом древе нет'));return;}
  pan.appendChild(el('div','pr','Шагов: '+s.length));
  svg.querySelectorAll('.hl').forEach(function(e){e.classList.remove('hl');});
  s.forEach(function(st,i){
    var u=st[0],v=st[1],t=st[2];P[u].el.classList.add('hl');P[v].el.classList.add('hl');
    if(t==='s'){svg.querySelectorAll('.m,.pp').forEach(function(m){var ma=m.getAttribute('data-a'),mb=m.getAttribute('data-b');if((ma===u&&mb===v)||(ma===v&&mb===u))m.classList.add('hl');});}
    else E.forEach(function(e){if((e.c===v&&e.ps.indexOf(u)>=0)||(e.c===u&&e.ps.indexOf(v)>=0))e.el.classList.add('hl');});
    var r=el('div','row',(i+1)+'. '+P[u].name+' — '+LBL[t]+' → ');var c=el('span','chip',P[v].name);c.onclick=function(){api.focus(v);};r.appendChild(c);pan.appendChild(r);
  });
}
new MutationObserver(function(){
  var s=svg.querySelector('.p.sel'),id=s?s.getAttribute('data-id'):null;
  if(id===lastId)return;lastId=id;
  if(linkFrom&&id&&id!==linkFrom){var a=linkFrom;linkFrom=null;showPath(a,id);return;}
  linkFrom=null;show(id);
}).observe(svg,{attributes:true,attributeFilter:['class'],subtree:true});
/* поиск */
var qi=$('q'),res=$('res');
qi.oninput=function(){res.innerHTML='';var v=qi.value.trim().toLowerCase();if(!v)return;
  Object.keys(P).filter(function(i){return P[i].name.toLowerCase().indexOf(v)>=0;}).slice(0,6).forEach(function(i){
    var d=el('div','it',P[i].name+(P[i].role?' · '+P[i].role:''));d.onclick=function(){res.innerHTML='';qi.value='';go(i);};res.appendChild(d);});};
/* PNG */
$('png').onclick=function(){
  var c=svg.cloneNode(true);c.setAttribute('viewBox',HV);c.classList.remove('dim');
  c.querySelectorAll('.hl,.sel').forEach(function(e){e.classList.remove('hl');e.classList.remove('sel');});
  var w=HV.split(' ')[2]*2,h=HV.split(' ')[3]*2;c.setAttribute('width',w);c.setAttribute('height',h);
  var img=new Image();img.onload=function(){var cv=document.createElement('canvas');cv.width=w;cv.height=h;cv.getContext('2d').drawImage(img,0,0);
    cv.toBlob(function(b){var a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='family_tree.png';a.click();});};
  img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(c));
};
})();
"""


def _extend_html(page):
    page = page.replace('<div id="ctl">', HTML_EXTRA_UI + '<div id="ctl">', 1)
    page = page.replace('<button onclick="treeApi.reset()">&#8634;</button>',
                        '<button onclick="treeApi.reset()">&#8634;</button><button id="png">&#8681;</button>', 1)
    return page.replace("</body>", HTML_EXTRA_CSS + "<script>" + HTML_EXTRA_JS + "</script>\\n</body>", 1)
'''

NEW_API = ("window.treeApi={pick:function(i){if(cur!==i)pick(i);},cur:function(){return cur;},"
           "focus:function(id){var r=svg.querySelector('.p[data-id=\"'+id+'\"] rect');if(!r)return;"
           "var cx=+r.getAttribute('x')+r.getAttribute('width')/2,cy=+r.getAttribute('y')+r.getAttribute('height')/2,"
           "k=vb[3]/vb[2];vb[2]=home[2]/3;vb[3]=vb[2]*k;vb[0]=cx-vb[2]/2;vb[1]=cy-vb[3]/2;setVB();},"
           "zoom:function(f)")

src = open(PATH, encoding="utf-8").read()
if MARK in src:
    sys.exit("Уже установлено, ничего не делаю.")

old_api = "window.treeApi={zoom:function(f)"
old_ret = '''            return HTML_PAGE % {"title": _xml(title), "bg": _hex(self.bg), "svg": inner + "</svg>",
                                "js": SVG_JS}'''
new_ret = '''            return _extend_html(HTML_PAGE % {"title": _xml(title), "bg": _hex(self.bg),
                                             "svg": inner + "</svg>", "js": SVG_JS})'''
old_hint = "Нажми на человека, чтобы увидеть его родню."
for s in (old_api, old_ret):
    if s not in src:
        sys.exit("Не нашёл нужное место в family_image.py, файл другой версии. Ничего не менял.")

shutil.copy(PATH, PATH + ".bak_tree")
src = src.replace(old_api, NEW_API, 1)
src = src.replace(old_ret, new_ret, 1)
src = src.replace(old_hint, "Нажми на человека — родня и карточка, или найди по имени.", 1)
src = src.replace("\n\ndef _hex(color):", EXTRA + "\n\ndef _hex(color):", 1)
open(PATH, "w", encoding="utf-8").write(src)
print("Готово. Копия старого файла: " + PATH + ".bak_tree. Перезапусти бота.")
