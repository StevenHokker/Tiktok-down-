# -*- coding: utf-8 -*-
"""Патч сайта древа: «Это я», ползунок времени, миникарта, лента событий, статика в assets/.

Запуск из папки проекта:  python patch_tree_site.py
Повторный запуск безопасен: если уже установлено, ничего не меняет. Копии: *.bak_site.
"""
import shutil
import sys
from pathlib import Path

MARK = "TREE_SITE_V1"

# ───────────────────────── marriage.py: события для ленты и ползунка ─────────────────────────

EVENTS_FUNC = r'''def tree_events(db, chat_id, shown):
    """События для ленты и ползунка времени на странице древа (TREE_SITE_V1).

    Список [время, вид, [id…]], старые первыми. Виды: «m» брак (a, b), «x» развод (a, b),
    «a» усыновление (ребёнок, затем родители). Берутся только события тех, кто есть на схеме.
    """
    shown = set(shown)
    events, married = [], set()
    for row in db.execute(
        "SELECT user_a, user_b, married_at, divorced_at FROM marriage_history WHERE chat_id=?",
        (chat_id,),
    ).fetchall():
        a, b = row["user_a"], row["user_b"]
        if a in shown and b in shown:
            events.append([int(row["married_at"]), "m", [a, b]])
            married.add((a, b, int(row["married_at"])))
            if row["divorced_at"]:
                events.append([int(row["divorced_at"]), "x", [a, b]])
    for row in db.execute(
        "SELECT user_a, user_b, since FROM marriages WHERE chat_id=?", (chat_id,)
    ).fetchall():
        a, b = row["user_a"], row["user_b"]
        if a in shown and b in shown and (a, b, int(row["since"])) not in married:
            events.append([int(row["since"]), "m", [a, b]])
    adoptions = {}
    for row in db.execute(
        "SELECT child_id, parent_id, since FROM parents WHERE chat_id=? ORDER BY since, parent_id",
        (chat_id,),
    ).fetchall():
        if row["child_id"] in shown and row["parent_id"] in shown:
            adoptions.setdefault((row["child_id"], int(row["since"])), []).append(row["parent_id"])
    for (child, since), plist in adoptions.items():
        events.append([since, "a", [child] + plist])
    order = {"m": 0, "a": 1, "x": 2}
    events.sort(key=lambda e: (e[0], order[e[1]], e[2]))
    return events[-1000:]


'''

# ───────────────────────── JS: «Это я», миникарта, лента, время ─────────────────────────

NEW_JS = r'''/* ── TREE_SITE_V1: «Это я», миникарта, лента событий, ползунок времени ── */
var MEKEY='ftme:'+(location.pathname||'').replace(/[^\/]*$/,''),ME=ls(MEKEY)||'',nt=0;
function notice(t){bn.textContent=t;bn.style.display='block';clearTimeout(nt);nt=setTimeout(function(){if(!linkFrom)bn.style.display='none';},3500);}
function paintMe(){svg.querySelectorAll('.p').forEach(function(g){g.classList.toggle('me',!!ME&&g.getAttribute('data-id')===ME);});}
function setMe(id){ME=id||'';try{if(ME)localStorage.setItem(MEKEY,ME);else localStorage.removeItem(MEKEY);}catch(e){}paintMe();}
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
}
$('meBtn').onclick=function(){
  if(!ME){notice('Нажмите на свою карточку и выберите «это я»');return;}
  if(ME in P){go(ME);return;}
  var onIndex=/(^|\/)(index\.html)?$/.test(location.pathname);
  if(!/^https?:/.test(location.protocol)||onIndex){notice('Вас нет на этой схеме');return;}
  location.href='index.html#me';
};
if(location.hash==='#me'&&ME&&ME in P)setTimeout(function(){go(ME);},900);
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
  if(!hasFocus&&tagFor)draw(tagFor);mmSoon();}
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
  var c='mmc'+(g.classList.contains('sel')?' s':g.classList.contains('me')?' me':g.classList.contains('hl')?' h':'')+(g.classList.contains('tlh')?' x':'');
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
if(!EV.length){$('feedBtn').style.display='none';$('tlBtn').style.display='none';}
'''

# ───────────────────────── CSS ─────────────────────────

NEW_CSS = r'''
/* TREE_SITE_V1: «это я», миникарта, ползунок времени, лента */
#tree .tlh{display:none}
#tree .p.me:not(.sel)>.card{stroke:#5ccf8f;stroke-width:3.5}
.badge.green{background:#5ccf8f22;border-color:#5ccf8f66;color:#a9efc8}
#meBtn{font-weight:800;font-size:13px}
.t2 button{font-size:15px}
.mm{display:none;position:fixed;left:16px;bottom:76px;z-index:5;border-radius:11px;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow);overflow:hidden;touch-action:none;cursor:pointer}
.mm.on{display:block}
.mm svg{display:block;width:100%;height:100%}
.mm .mmc{fill:#7f8c99;opacity:.75}
.mm .mmc.h{fill:#79b9d7;opacity:1}
.mm .mmc.me{fill:#5ccf8f;opacity:1}
.mm .mmc.s{fill:#e0a800;opacity:1}
.mm .mmc.x{opacity:.12}
.mm .mmv{fill:#d9b36c22;stroke:#f0d49a;stroke-width:1.5;vector-effect:non-scaling-stroke}
#tlBar{display:none;position:fixed;left:16px;right:72px;bottom:16px;z-index:6;align-items:center;gap:10px;padding:9px 12px;border-radius:13px;background:#18212bf5;border:1px solid #5361717a;box-shadow:var(--shadow)}
body.tlon #tlBar{display:flex}
body.tlon .legend,body.tlon .hint{display:none}
body.tlon .mm{bottom:84px}
#tlBar button{flex:none;width:34px;height:34px;border:0;border-radius:9px;background:#ffffff10;color:var(--text);font-size:14px;padding:0}
#tlBar .tlMid{flex:1;min-width:0}
#tlRange{display:block;width:100%;margin:0;accent-color:var(--gold)}
#tlCap{margin-top:3px;font-size:12px;line-height:1.3;color:var(--muted);max-height:2.7em;overflow:hidden}
.ev{padding:9px 0;border-bottom:1px solid #ffffff10;cursor:pointer;font-size:14px;color:#cdd6de}
.ev small{display:block;color:var(--muted);font-size:11px}
#feed .chip{margin-top:10px}
@media(max-width:700px){
.search{flex:1 1 140px;width:auto;min-width:0}
.t2{order:4;margin-left:0}
.mm{left:8px;bottom:56px}
body.sel .mm{bottom:calc(var(--ph,0px) + 12px)}
#tlBar{left:8px;right:56px;bottom:calc(8px + var(--ph,0px))}
body.tlon .mm,body.tlon.sel .mm{bottom:calc(var(--ph,0px) + 76px)}
}
'''

# ───────────────────────── разметка ─────────────────────────

TOOLS2 = (
    '<div class="tools t2"><button id="meBtn" title="Это я: найти себя на схеме" aria-label="Это я">Я</button>'
    '<button id="feedBtn" title="Лента событий" aria-label="Лента событий">≡</button>'
    '<button id="tlBtn" title="Ползунок времени" aria-label="Ползунок времени">◷</button></div>\n'
)
UI_ANCHOR = '<div class="tools"><button id="mAll"'

BARS = (
    '<div class="mm" id="mm"><svg id="mmSvg" aria-label="Миникарта"></svg></div>\n'
    '<div id="tlBar"><button id="tlPlay" title="Проиграть" aria-label="Проиграть">▶</button>'
    '<div class="tlMid"><input type="range" id="tlRange" min="0" max="0" value="0" aria-label="Время"><div id="tlCap"></div></div>'
    '<button id="tlClose" title="Закрыть" aria-label="Закрыть">×</button></div>\n'
)
LEGEND_ANCHOR = '<div class="legend" id="legend"></div>\n'

FEED_SHEET = (
    '<div class="sheet" id="feed"><div class="box"><h2>Лента событий</h2><div id="feedList"></div>'
    '<button class="cl">Закрыть</button></div></div>\n'
)
HELP_END = '<button class="cl">Понятно</button></div></div>\n'

HELP_OLD = '<li><b>Картинка:</b> кнопка со стрелкой вниз собирает схему в PNG.</li></ol>'
HELP_NEW = (
    '<li><b>Это я:</b> откройте свою карточку и нажмите «это я» (запоминается в этом браузере). Кнопка «Я» сверху '
    'находит вас, а в досье и поиске появляется «кем приходится вам».</li>\n'
    '<li><b>Лента (≡)</b> показывает браки, разводы и усыновления от новых к старым; нажатие на запись ведёт к человеку.</li>\n'
    '<li><b>Время (◷):</b> тяните ползунок или нажмите ▶, чтобы увидеть, как древо росло. Картинка (PNG) сохраняет '
    'то, что показано на ползунке.</li>\n'
    '<li><b>Миникарта</b> появляется слева внизу, когда схема приближена: нажмите или потяните, чтобы переместиться.</li>\n'
    + HELP_OLD
)


def need_one(s, anchor, what):
    if s.count(anchor) != 1:
        raise SystemExit("не нашёл место (%s), ничего не менял: файл другой версии" % what)


def main():
    ma_p = Path("fun_commands/marriage.py")
    fi_p = Path("fun_commands/family_image.py")
    fh_p = Path("fun_commands/family_html.py")
    sp_p = Path("tools/site_publish.py")
    tp_p = Path("fun_commands/tree_pages.py")
    files = {p: p.read_text(encoding="utf-8").replace("\r\n", "\n") for p in (ma_p, fi_p, fh_p, sp_p, tp_p)}
    ma, fi, fh, sp, tp = (files[p] for p in (ma_p, fi_p, fh_p, sp_p, tp_p))

    if MARK in fh:
        print("уже установлено, ничего не делаю")
        return
    for blk, name in ((NEW_JS, "JS"), (NEW_CSS, "CSS")):
        if "'''" in blk:
            raise SystemExit("внутренняя ошибка патча (%s)" % name)

    # ── marriage.py ──
    need_one(ma, "def incest_kin(db, chat_id, shown):", "incest_kin")
    if ma.count('        "marriage_ts": marriage_times(db, chat_id, shown),\n') != 2:
        raise SystemExit("не нашёл места в collect_family / collect_chat_family, ничего не менял")
    ma = ma.replace("def incest_kin(db, chat_id, shown):", EVENTS_FUNC + "def incest_kin(db, chat_id, shown):", 1)
    ma = ma.replace(
        '        "marriage_ts": marriage_times(db, chat_id, shown),\n',
        '        "marriage_ts": marriage_times(db, chat_id, shown),\n        "events": tree_events(db, chat_id, shown),\n')

    # ── family_image.py ──
    meta_old = '"adopt": bool(adopt), "hidden": int(graph.get("hidden") or 0),'
    need_one(fi, meta_old, "meta страницы")
    fi = fi.replace(meta_old, meta_old + '\n            "events": graph.get("events") or [],', 1)
    api_old = "box:function(){return vb.slice();},"
    need_one(fi, api_old, "treeApi")
    fi = fi.replace(api_old, api_old + "set:function(v){halt();vb=v.slice();setVB();},", 1)

    # ── family_html.py ──
    need_one(fh, "import functools\n", "import functools")
    fh = fh.replace("import functools\n", "import functools\nimport hashlib\n", 1)

    css_line = 'PAGE_CSS = compat_colors(PAGE_CSS) + "\\nhtml:not(.js) #intro{display:none}\\n"'
    need_one(fh, css_line, "PAGE_CSS")
    fh = fh.replace(css_line, 'PAGE_CSS += r"""' + NEW_CSS + '"""\n' + css_line, 1)

    need_one(fh, UI_ANCHOR, "панель кнопок")
    fh = fh.replace(UI_ANCHOR, TOOLS2 + UI_ANCHOR, 1)
    la = LEGEND_ANCHOR
    need_one(fh, la, "легенда")
    fh = fh.replace(la, la + BARS, 1)
    he = HELP_END
    need_one(fh, he, "конец справки")
    fh = fh.replace(he, he + FEED_SHEET, 1)
    need_one(fh, HELP_OLD, "справка")
    fh = fh.replace(HELP_OLD, HELP_NEW, 1)

    # шаблон страницы: данные страницы отдельным тегом, чтобы скрипт и стили можно было вынести в файлы
    old_tpl = "<script>__SVGJS__</script>\n<script>__JS__</script>\n</body></html>"
    need_one(fh, old_tpl, "шаблон страницы")
    fh = fh.replace(old_tpl, "<script>window.__FT=__FT__;</script>\n" + old_tpl, 1)

    for old, new, what in (
        ("var META=__META__;", "var FT=window.__FT||{},META=FT.meta||{};", "META"),
        ("var SND=__SND__,entered=false,", "var SND=FT.snd||{},entered=false,", "SND"),
        ("  pan.appendChild(bd);\n", "  pan.appendChild(bd);meBlock(id);\n", "досье"),
        ("svg.querySelectorAll('.p').forEach(function(g){var id=g.getAttribute('data-id');if(id===F||!(id in L))return;",
         "svg.querySelectorAll('.p').forEach(function(g){var id=g.getAttribute('data-id');if(id===F||!(id in L)||g.classList.contains('tlh'))return;",
         "подписи"),
        ("  f.forEach(function(i){var d=el('div','it'+(VIC[i]?' bad':''),NM[i]);if(RL[i]){d.appendChild(el('small',null,' · '+RL[i]));}",
         "  var MY=meRoles();\n  f.forEach(function(i){var d=el('div','it'+(VIC[i]?' bad':''),NM[i]);var lb=MY[i]||RL[i];if(lb){d.appendChild(el('small',null,' · '+(MY[i]?'вам: ':'')+lb));}",
         "поиск"),
        ("  c.querySelectorAll('.rl,.fl,.shn').forEach(function(t){t.parentNode.removeChild(t);});\n",
         "  c.querySelectorAll('.rl,.fl,.shn').forEach(function(t){t.parentNode.removeChild(t);});\n"
         "  c.querySelectorAll('.tlh').forEach(function(t){t.parentNode.removeChild(t);});\n", "PNG"),
        ("/* ── запуск ── */\n", NEW_JS + "/* ── запуск ── */\n", "запуск"),
    ):
        need_one(fh, old, what)
        fh = fh.replace(old, new, 1)

    tail = fh.find("    # сначала звуки (в base64 нет")
    if tail < 0 or "def build_page(" not in fh[:tail]:
        raise SystemExit("не нашёл build_page, ничего не менял")
    fh = fh[:tail] + BUILD_TAIL
    fh = fh.replace(
        "def build_page(title, svg_markup, svg_js, themes=None, meta=None, sound_base=None):",
        SITE_ASSETS_FUNC + "def build_page(title, svg_markup, svg_js, themes=None, meta=None, sound_base=None):", 1)

    # ── tools/site_publish.py ──
    stale = '    for old in out.glob("*.mp3"):\n        if old.name not in ASSET_FILES:\n            old.unlink()\n'
    need_one(sp, stale, "site_publish._sync_assets")
    sp = sp.replace(stale, stale + SP_ADD, 1)

    # ── tree_pages.py ──
    tp_old = "    _assets_done = True\n"
    need_one(tp, tp_old, "tree_pages.ensure_assets")
    tp = tp.replace(tp_old, TP_ADD + tp_old, 1)

    test_p = Path("tests/test_tree_site_features.py")
    if Path("tests").is_dir() and not test_p.exists():
        test_p.write_text(TEST_FILE, encoding="utf-8")
    for path, text in ((ma_p, ma), (fi_p, fi), (fh_p, fh), (sp_p, sp), (tp_p, tp)):
        shutil.copy2(path, str(path) + ".bak_site")
        path.write_text(text, encoding="utf-8")
    print("готово: сайт древа обновлён (Это я, время, миникарта, лента, assets). Перезапусти бота.")


TEST_FILE = r'''# -*- coding: utf-8 -*-
"""Сайт древа: события, «это я»/лента/время/миникарта, статика в assets/ (TREE_SITE_V1)."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401

from fun_commands import family_html as fh
from fun_commands import marriage as m

try:
    from fun_commands import family_image as fi
    HAVE = fi.find_font_path() is not None
except ImportError:                       # pragma: no cover
    HAVE = False

CHAT = 7


class TreeEvents(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = m.DB
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вера"), (4, "Глеб")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)
            m.create_marriage(db, CHAT, 3, 4, False)

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def test_events_kinds_and_filter(self):
        with m.session() as db:
            all_events = m.tree_events(db, CHAT, {1, 2, 3, 4})
            part = m.tree_events(db, CHAT, {1, 2})
            kinds = [e[1] for e in all_events]
            self.assertEqual(kinds.count("m"), 2)
            self.assertEqual(kinds.count("a"), 1)
            self.assertEqual(sorted(e[0] for e in all_events), [e[0] for e in all_events])
            self.assertEqual([e[1] for e in part], ["m"])             # без Веры нет ни усыновления, ни её брака
            adopt = next(e for e in all_events if e[1] == "a")
            self.assertEqual(adopt[2][0], 3)                          # первым идёт ребёнок
            self.assertCountEqual(adopt[2][1:], [1, 2])

    def test_events_after_erase(self):
        with m.session() as db:
            m.erase_person(db, CHAT, 3) if hasattr(m, "erase_person") else None
            events = m.tree_events(db, CHAT, {1, 2, 3, 4})
            if hasattr(m, "erase_person"):
                self.assertFalse(any(3 in e[2] for e in events))


@unittest.skipUnless(HAVE, "нет Pillow или шрифта")
class SitePages(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = m.DB
        m.DB = Path(self._tmp.name) / "marriage.db"
        m.init_db()
        with m.session() as db:
            for uid, name in ((1, "Анна"), (2, "Борис"), (3, "Вера")):
                m.remember(db, CHAT, uid, name)
            m.create_marriage(db, CHAT, 1, 2, False)
            m.create_adoption(db, CHAT, 1, 2, 3)
            self.graph = m.collect_chat_family(db, CHAT)

    def tearDown(self):
        m.DB = self._old
        self._tmp.cleanup()

    def test_graph_carries_events_into_page(self):
        self.assertTrue(self.graph["events"])
        page = fi.build_html(self.graph)
        self.assertIn("window.__FT=", page)
        self.assertIn('"events"', page)
        for el in ("meBtn", "feedBtn", "tlBtn", "tlBar", 'id="mm"', 'id="feed"'):
            self.assertIn(el, page)

    def test_site_page_uses_shared_assets(self):
        base = "https://own.github.io/site"
        page = fi.build_html(self.graph, sound_base=base)
        names = fh.site_assets()
        css = next(n for n in names if n.endswith(".css"))
        js = next(n for n in names if n.endswith(".js"))
        self.assertIn('href="%s/assets/%s"' % (base, css), page)
        self.assertIn('src="%s/assets/%s"' % (base, js), page)
        self.assertNotIn("function roles(", page)                    # скрипт вынесен из страницы
        self.assertIn("function roles(", names[js])
        self.assertIn("treeApi", names[js])                          # и управление схемой тоже
        self.assertLess(len(page), 60 * 1024)
        self.assertEqual(set(names), set(fh.site_assets()))          # имена стабильны

    def test_inline_page_stays_self_contained(self):
        page = fi.build_html(self.graph)
        self.assertIn("function roles(", page)
        self.assertNotRegex(page, r'(?:src|href)="https?://')

    def test_asset_name_changes_with_content(self):
        a = fh.site_assets("var a=1;")
        b = fh.site_assets("var a=2;")
        self.assertNotEqual(sorted(a), sorted(b))

    @unittest.skipUnless(shutil.which("node"), "нет node")
    def test_bundled_js_is_valid(self):
        js = next(v for k, v in fh.site_assets().items() if k.endswith(".js"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tree.js"
            path.write_text(js, encoding="utf-8")
            res = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr[:400])


if __name__ == "__main__":
    unittest.main()
'''


SITE_ASSETS_FUNC = r'''PAGE_TEMPLATE_SITE = (
    PAGE_TEMPLATE.replace("<style>__CSS__</style>", '<link rel="stylesheet" href="__CSSURL__">')
    .replace("<script>__SVGJS__</script>\n<script>__JS__</script>", '<script src="__JSURL__"></script>')
)


def _hash8(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:8]


def site_assets(svg_js=None):
    """Общие CSS и JS страницы для хостинга: {имя файла: текст}. В имени хеш содержимого (кэш не мешает).

    Страницы сайта подключают их из <сайт>/assets/ и несут в себе только данные древа.
    """
    if svg_js is None:
        from fun_commands.family_image import SVG_JS as svg_js
    js = svg_js + "\n" + PAGE_JS
    return {"tree-%s.css" % _hash8(PAGE_CSS): PAGE_CSS, "tree-%s.js" % _hash8(js): js}


'''

BUILD_TAIL = r'''    # сначала звуки (в base64 нет «__»), потом сведения о людях: имена не должны подменяться как метки
    snd = sound_urls(sound_base) if sound_base else sounds()
    ft = _json_for_script({"meta": meta or {}, "snd": snd})
    parts = {"TITLE": title, "SVG": svg_markup, "UI": PAGE_UI, "FT": ft}
    if sound_base:
        base = str(sound_base).rstrip("/") + "/assets/"
        names = site_assets(svg_js)
        parts["CSSURL"] = base + next(n for n in names if n.endswith(".css"))
        parts["JSURL"] = base + next(n for n in names if n.endswith(".js"))
        template = PAGE_TEMPLATE_SITE
    else:
        parts.update({"CSS": PAGE_CSS, "SVGJS": svg_js, "JS": PAGE_JS})
        template = PAGE_TEMPLATE
    # один проход: имена людей внутри svg_markup не должны подменяться как шаблонные метки
    return re.sub(r"__(TITLE|CSSURL|JSURL|CSS|SVGJS|SVG|UI|JS|FT)__", lambda m: parts[m.group(1)], template)
'''

SP_ADD = r'''    from fun_commands import family_html
    wanted = family_html.site_assets()          # общие CSS и JS страниц (TREE_SITE_V1)
    for name, text in wanted.items():
        path = out / name
        data = text.encode("utf-8")
        if not (path.is_file() and path.read_bytes() == data):
            path.write_bytes(data)
    for old in out.glob("tree-*"):
        if old.name not in wanted:
            old.unlink()
'''

TP_ADD = r'''    from fun_commands import family_html
    for name, text in family_html.site_assets().items():      # общие CSS и JS страниц (TREE_SITE_V1)
        put_file("assets/" + name, text.encode("utf-8"), "assets: " + name, s)
'''

if __name__ == "__main__":
    main()
