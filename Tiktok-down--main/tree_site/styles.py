# -*- coding: utf-8 -*-
"""CSS страницы древа: тёмная графитовая палитра с золотом, верхняя панель, досье, окна, ползунок времени."""
from tree_site.cards import compat_colors

PAGE_CSS = r"""
:root{color-scheme:dark;--bg:#11151b;--panel:#1b222c;--panel2:#202a35;--line:#46515f;--text:#edf1f5;--muted:#9ba9b8;--gold:#d9b36c;--gold2:#f0d49a;--blue:#79b9d7;--green:#8bc5a0;--rose:#d99aa7;--red:#ff8d97;--shadow:0 12px 30px #0007;--ph:0px}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:var(--bg);color:var(--text);font:14px/1.4 Inter,system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
body{background:radial-gradient(ellipse at 50% 0%,#283443 0,#171e27 42%,#10141a 100%)}
button{font:inherit;color:inherit;cursor:pointer}
#wrap{position:fixed;top:0;left:0;right:0;bottom:0}
#wrap svg{display:block;width:100%;height:100%}
#wrap #tree>.bgr{display:none}
svg.dim .hl{opacity:1!important}

/* верхняя панель */
.topbar{position:fixed;z-index:8;left:16px;right:16px;top:calc(14px + env(safe-area-inset-top,0px));display:flex;align-items:center;gap:12px;pointer-events:none}
.brand,.tools,.search{pointer-events:auto;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow)}
.brand{padding:10px 14px;border-radius:14px;display:flex;align-items:center;gap:10px;min-width:0}
.sigil{flex:none;width:30px;height:30px;border-radius:9px;display:grid;place-items:center;background:linear-gradient(145deg,#5b4b32,#292e36);color:var(--gold2);font-size:17px;border:1px solid #c9a96b66}
.brand b{font-size:13px;letter-spacing:.11em;text-transform:uppercase;white-space:nowrap}
.brand>div:last-child{min-width:0;overflow:hidden}
.brand b{display:block;overflow:hidden;text-overflow:ellipsis}
.brand small{display:block;color:var(--muted);font-size:11px;letter-spacing:.03em;max-width:260px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.search{position:relative;margin-left:auto;display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:13px;width:min(290px,38vw)}
.search>span{color:var(--muted)}
.search input{width:100%;min-width:0;background:transparent;border:0;outline:0;color:var(--text);font:inherit;font-size:14px;text-overflow:ellipsis}
.search input::placeholder{color:#7f8c99}
#res{position:absolute;z-index:2;left:0;right:0;top:calc(100% + 6px);border-radius:13px;overflow:hidden;background:#18212bfc;border:1px solid #5361717a;box-shadow:var(--shadow)}
#res:empty{display:none}
#res .it{padding:10px 14px;border-bottom:1px solid #ffffff0d;cursor:pointer;font-size:14px;line-height:1.3;overflow-wrap:anywhere}
#res .it:last-child{border-bottom:0}
#res .it:hover,#res .it:active{background:#ffffff0d}
#res small,.mu{color:var(--muted)}
#res small::before{content:' · '}
.bad{color:var(--red)!important}
.tools{display:flex;padding:5px;border-radius:13px;gap:4px}
.tools button,.zoom button{border:0;background:transparent;color:var(--text);border-radius:9px;padding:8px 10px;min-width:34px;height:34px;line-height:1;display:grid;place-items:center}
.tools button:hover,.zoom button:hover{background:#ffffff12}
.tools button:active,.zoom button:active{background:#ffffff1c}
.tools .active{background:#d9b36c22;color:var(--gold2)}
.tools svg{width:16px;height:16px;display:block;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.footer{position:fixed;left:50%;top:calc(72px + env(safe-area-inset-top,0px));transform:translateX(-50%);z-index:3;color:#718090;font-size:10px;letter-spacing:.13em;text-transform:uppercase;white-space:nowrap;pointer-events:none}

/* легенда, масштаб, подсказка */
.legend{position:fixed;left:16px;bottom:16px;z-index:5;display:flex;gap:13px;flex-wrap:wrap;padding:11px 14px;border-radius:13px;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow);color:var(--muted);font-size:11px}
.legend:empty{display:none}
.key{display:flex;align-items:center;gap:6px}
.sample{width:22px;height:0;border-top:2px solid #9aa8b5}
.sample.pink{border-color:#eaa9bf}
.sample.dashed{border-top-style:dashed;border-color:var(--blue)}
.sample.dot{border-top-style:dotted;border-color:#82909b}
.sample.red{border-color:#ff3b4f}
.zoom{position:fixed;right:16px;bottom:18px;z-index:5;display:flex;flex-direction:column;gap:5px;padding:5px;border-radius:13px;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow);transition:opacity .28s ease,bottom .28s ease,visibility 0s}
.zg{display:flex;flex-direction:column;gap:5px;padding-bottom:6px;border-bottom:1px solid #ffffff1f}
.zoom .zg button{font-size:16px}
.zoom .active{background:#d9b36c22;color:var(--gold2)}
.zoom button{font-size:18px;width:34px;padding:0}
.zoom .sm{font-size:12px}
.hint{position:fixed;right:68px;bottom:25px;z-index:4;color:#8f9ba8;font-size:11px;pointer-events:none}
#bn{display:none;position:fixed;left:50%;top:calc(110px + env(safe-area-inset-top,0px));transform:translateX(-50%);width:min(560px,calc(100% - 16px));z-index:7;background:var(--gold);color:#1d1608;font-weight:600;font-size:13px;border-radius:12px;padding:10px 12px;box-shadow:var(--shadow);cursor:pointer;text-align:center}

/* досье человека */
.info{position:fixed;right:16px;top:calc(78px + env(safe-area-inset-top,0px));z-index:5;width:300px;max-height:calc(100% - 170px);overflow:auto;padding:16px;border-radius:16px;background:linear-gradient(145deg,#202a35f7,#151c25f7);border:1px solid #63708088;box-shadow:var(--shadow);transform:translateX(calc(100% + 24px));visibility:hidden;transition:transform .25s,visibility 0s .25s;overscroll-behavior:contain}
.info.open{transform:translateX(0);visibility:visible;transition:transform .25s}
.infoHead{display:flex;gap:11px;align-items:center;margin-bottom:12px;padding-right:66px;cursor:pointer}
.bigAvatar{flex:none;width:46px;height:46px;border-radius:14px;display:grid;place-items:center;background:linear-gradient(145deg,#465b6b,#263542);border:1px solid #8da1b3;color:#f1f5f8;font-size:18px;font-weight:800}
.bigAvatar.bad{border-color:#b9525e;background:linear-gradient(145deg,#5a2a33,#2c1a20)}
.bigAvatar.photo{border-radius:50%;background-size:cover;background-position:center;background-repeat:no-repeat;font-size:0}
.info h2{font-size:16px;margin:0 0 2px;line-height:1.25;word-break:break-word}
.info .sub{font-size:11px;color:var(--muted)}
.badges{display:flex;flex-wrap:wrap;gap:5px;margin-bottom:12px}
.badge{display:inline-block;padding:4px 8px;border-radius:7px;background:#d9b36c20;border:1px solid #d9b36c55;color:var(--gold2);font-size:10px;font-weight:700;letter-spacing:.04em}
.badge.bad{background:#b9525e30;border-color:#b9525e;color:#ffb3ba}
.badge.blue{background:#79b9d720;border-color:#79b9d766;color:#a8d8ec}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-bottom:12px}
.stat{padding:9px;border-radius:9px;background:#ffffff08;border:1px solid #ffffff0d}
.stat b{display:block;font-size:16px;color:var(--gold2)}
.stat small{color:var(--muted);font-size:10px}
.close{position:absolute;right:10px;top:10px;width:30px;height:30px;border:0;border-radius:9px;background:transparent;color:#aab5bf;font-size:20px;line-height:1;padding:0}
.close:hover{background:#ffffff12}
.fold{position:absolute;right:44px;top:10px;width:30px;height:30px;border:0;border-radius:9px;background:transparent;color:#aab5bf;font-size:18px;line-height:1;padding:0}
.fold:hover{background:#ffffff12}
.row{margin:10px 0;line-height:1.7}
.row>b{display:block;margin-bottom:3px;color:var(--muted);font-size:10px;letter-spacing:.07em;text-transform:uppercase}
.chip{display:inline-block;padding:3px 11px;margin:0 5px 5px 0;border-radius:999px;background:#ffffff0a;border:1px solid #ffffff14;font-size:12px;cursor:pointer}
.chip:hover{background:#ffffff14}
.chip.on{background:#d9b36c22;border-color:#d9b36c77;color:var(--gold2);font-weight:700}
.info .k1,.info .k2{display:inline-block;padding:0 8px;margin:0 4px 4px 0;border-radius:6px;font-size:11px;background:#ffffff08}
.info .k1{border:2px dashed var(--gold)}.info .k2{border:2px dotted var(--blue)}
.kin{margin:10px 0;padding:9px 11px;border:1px solid #b9525e;border-radius:11px;background:#b9525e1a;font-size:12px;line-height:1.5}
.sum{margin:8px 0;font-weight:700;line-height:1.45;font-size:13px}
.pr{color:var(--muted);margin:4px 0;font-size:12px}
.chain{margin:6px 0 10px;padding:8px 10px;border-radius:10px;background:#ffffff08;border:1px solid #ffffff0d;line-height:1.5;font-size:12px}
.row.step{border-left:2px solid var(--gold);padding-left:10px;font-size:13px}
.go{display:block;width:100%;margin-top:6px;padding:10px 14px;border-radius:11px;border:1px solid #d9b36c55;background:#d9b36c18;color:var(--gold2);font-weight:600;font-size:13px}
.go:active{transform:scale(.98)}
.info.mini .fam,.info.mini .badges,.info.mini .stats,.info.mini .row,.info.mini .go,.info.mini .kin,.info.mini .sum,.info.mini .chain,.info.mini .pr{display:none}
.info.mini .infoHead{margin-bottom:0}

/* справка и картинка */
.sheet{display:none;position:fixed;top:0;left:0;right:0;bottom:0;background:#05080cc8;z-index:30;align-items:flex-end;justify-content:center}
.sheet.open{display:flex}
.sheet .box{background:linear-gradient(160deg,#212b37,#151c25);color:var(--text);border:1px solid #63708088;width:100%;max-width:560px;max-height:86%;overflow:auto;border-radius:20px 20px 0 0;padding:18px 18px 24px}
.sheet h2{margin:0 0 10px;font-size:18px}
.sheet .box p,.sheet .box li{line-height:1.55;font-size:14px;color:#cdd6de}
.sheet ol{padding-left:22px;margin:6px 0}
.sheet b{color:var(--text)}
.sheet .cl{display:block;width:100%;margin-top:14px;padding:12px;border-radius:12px;border:1px solid #d9b36c55;background:#d9b36c22;color:var(--gold2);font-size:15px;font-weight:600}
.ov{position:fixed;top:0;left:0;right:0;bottom:0;background:#070a0ef5;z-index:40;overflow:auto;text-align:center}
.ov img{max-width:96%;margin:64px auto 20px;background:#10141a}
.ovb{position:fixed;top:0;left:0;right:0;background:#1b222c;color:#fff;padding:12px;font-size:14px;z-index:41}
.ovb a,.ovb span{margin:0 10px;color:#fff}.ovb a{text-decoration:underline}

@media(max-width:700px){
.topbar{left:8px;right:8px;top:calc(8px + env(safe-area-inset-top,0px));gap:6px;flex-wrap:wrap}
.brand{padding:7px 9px;gap:8px;min-width:150px;flex:1 1 0;overflow:hidden}
.brand b{font-size:10px;letter-spacing:.05em}
.brand small{font-size:9px;max-width:100%}
.sigil{width:26px;height:26px}
.search{order:3;margin-left:0;padding:7px 10px}
.search input{font-size:16px}
.tools{margin-left:auto}
.tools button{padding:7px;min-width:32px;height:32px}
.info{top:auto;left:8px;right:8px;bottom:8px;width:auto;max-height:46%;transform:translateY(calc(100% + 24px))}
.info.open{transform:translateY(0)}
.legend{left:8px;bottom:8px;max-width:calc(100% - 65px);gap:8px;padding:8px;font-size:9px}
body.sel .legend{display:none}
.zoom{right:8px;bottom:calc(8px + var(--ph))}
.hint{display:none}
.flt button{padding:7px 8px;font-size:11px}
.footer{top:calc(116px + env(safe-area-inset-top,0px));font-size:8px}
#bn{top:calc(120px + env(safe-area-inset-top,0px))}
}
#intro{position:fixed;top:0;left:0;right:0;bottom:0;z-index:60;display:flex;align-items:center;justify-content:center;box-sizing:border-box;padding:calc(24px + env(safe-area-inset-top,0px)) 24px calc(24px + env(safe-area-inset-bottom,0px));text-align:center;background:radial-gradient(ellipse at 50% 0%,#283443 0,#171e27 46%,#10141a 100%);transition:opacity .45s,visibility 0s .45s}
#intro.gone{opacity:0;visibility:hidden;pointer-events:none}
.introBox{width:100%;max-width:420px}
.introSigil{width:76px;height:76px;margin:0 auto 22px;border-radius:22px;display:grid;place-items:center;background:linear-gradient(145deg,#5b4b32,#292e36);color:var(--gold2);font-size:40px;border:1px solid #c9a96b88;box-shadow:var(--shadow)}
.introBox h1{margin:0 0 8px;font-size:26px;letter-spacing:.14em;text-transform:uppercase}
.introBox p{margin:0 0 30px;color:var(--muted);font-size:14px;letter-spacing:.04em;overflow-wrap:anywhere}
#enter{min-width:210px;padding:14px 34px;border-radius:14px;border:1px solid #d9b36c88;background:#d9b36c24;color:var(--gold2);font-size:17px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;box-shadow:var(--shadow)}
#enter{outline:0}
#enter:focus-visible{box-shadow:0 0 0 3px #d9b36c66,var(--shadow)}
#enter:active{background:#d9b36c44}
.introNote{margin-top:16px;color:#718090;font-size:11px}
.tools button.off{opacity:.45}
#fx{font-size:15px}
@media(prefers-reduced-motion:reduce){#intro{transition:none}}
@media(max-height:560px){.zoom .sm{display:none}}
@media(prefers-reduced-motion:reduce){.info,.info.open{transition:none}}
"""

PAGE_CSS += r"""
/* TREE_SITE_V1: «это я», миникарта, ползунок времени, лента */
#tree .tlh{display:none}
#tree .p.me:not(.sel)>.card{stroke:#5ccf8f;stroke-width:3.5}
.badge.green{background:#5ccf8f22;border-color:#5ccf8f66;color:#a9efc8}
#meBtn{font-weight:800;font-size:13px}
.t2 button{font-size:15px}
#meBtn{white-space:nowrap;color:var(--gold2)}
.flt{display:none;position:fixed;z-index:6;left:50%;top:80px;transform:translateX(-50%);gap:4px;padding:4px;border-radius:12px;background:#18212bf5;border:1px solid #5361717a;box-shadow:var(--shadow);white-space:nowrap}
.flt.on{display:flex}
.flt{transition:opacity .2s ease,visibility 0s}
body.srch .flt{opacity:0;visibility:hidden;pointer-events:none;transition:opacity .2s ease,visibility 0s .2s}
.flt button{border:0;border-radius:9px;padding:7px 11px;background:transparent;font-size:12px}
.flt button.active{background:#ffffff1c;font-weight:700}
.flt [data-f="b"]{color:#ffe3a6}.flt [data-f="n"]{color:#bfe8fb}
body.flton .footer{display:none}
.chip.kb{border-color:#d9b36c;color:#ffe3a6}.chip.kn{border-color:#79b9d7;color:#bfe8fb}
#pickQ,#gateQ{width:100%;padding:11px 12px;border-radius:11px;border:1px solid #63708088;background:#10141a;color:var(--text);font:inherit;font-size:16px}
.mm{display:block;opacity:0;visibility:hidden;pointer-events:none;position:fixed;left:16px;bottom:calc(16px + var(--lgh,0px) + 16px);z-index:5;transition:opacity .28s ease,bottom .28s ease,visibility 0s .28s;border-radius:11px;background:#18212bf0;border:1px solid #5361717a;box-shadow:var(--shadow);overflow:hidden;touch-action:none;cursor:pointer}
.mm.on{opacity:1;visibility:visible;pointer-events:auto;transition:opacity .28s ease,bottom .28s ease,visibility 0s}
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
body.tlon .mm{bottom:calc(16px + var(--tlh,60px) + 16px)}
#tlBar button{flex:none;width:34px;height:34px;border:0;border-radius:9px;background:#ffffff10;color:var(--text);font-size:14px;padding:0}
#tlBar .tlMid{flex:1;min-width:0}
#tlRange{display:block;width:100%;margin:0;accent-color:var(--gold)}
#tlCap{margin-top:3px;font-size:12px;line-height:1.3;color:var(--muted);max-height:2.7em;overflow:hidden}
.ev{padding:9px 0;border-bottom:1px solid #ffffff10;cursor:pointer;font-size:14px;color:#cdd6de}
.ev small{display:block;color:var(--muted);font-size:11px}
#feed .chip{margin-top:10px}
@media(max-width:700px){
.search{flex:0 0 calc(44% - 3px);width:auto;min-width:0}
.t2{order:4;flex:1 1 0;min-width:0;margin-left:0;gap:2px}
.t2 button{flex:1 1 0;min-width:0;padding:5px 3px;font-size:12.5px;line-height:1.12;text-align:center;white-space:normal;overflow-wrap:anywhere}
#meBtn{font-size:12.5px;font-weight:700;white-space:normal;overflow-wrap:anywhere}
#res small{display:block;font-size:11px}
#res small::before{content:none}
.mm{left:8px;bottom:calc(8px + var(--lgh,0px) + 14px)}
body.sel .mm{bottom:calc(var(--ph,0px) + 12px)}
#tlBar{left:8px;right:56px;bottom:calc(8px + var(--ph,0px))}
body.tlon .mm,body.tlon.sel .mm{bottom:calc(var(--ph,0px) + var(--tlh,60px) + 8px + 14px)}
}
"""
PAGE_CSS += r"""
/* досье развёрнуто (body.dos): миникарта и правая панель плавно гаснут, но остаются в странице; свернули или закрыли — возвращаются */
body.dos .zoom,body.dos .mm,body.dos .mm.on{opacity:0;visibility:hidden;pointer-events:none;transition:opacity .28s ease,bottom .28s ease,visibility 0s .28s}
@media(prefers-reduced-motion:reduce){.zoom,.mm,.mm.on,body.dos .zoom,body.dos .mm,body.dos .mm.on,.flt,body.srch .flt{transition:none}}
"""
PAGE_CSS = compat_colors(PAGE_CSS) + "\nhtml:not(.js) #intro,html.ftauto #intro{display:none}\n"
