# -*- coding: utf-8 -*-
"""HTML-разметка страницы древа: панель, окна справки, шаблон страницы (целиком и лёгкий, для сайта)."""

PAGE_UI = r"""<div class="topbar" id="top">
<div class="brand"><div class="sigil">✥</div><div><b>Хроники рода</b><small id="brandSub">Семейное древо</small></div></div>
<div class="search" id="sb"><span>⌕</span><input id="q" placeholder="Найти участника…" autocomplete="off"><div id="res"></div></div>
<div class="tools t2"><button id="meBtn" title="Показать всех моих родственников" aria-label="Моя семья">Моя семья</button><button id="findBtn" title="Найти себя на схеме" aria-label="Найти себя">Найти себя</button><button id="allBtn" title="Общее древо чата" aria-label="Всё древо" style="display:none">Всё древо</button></div>
<div class="tools"><button id="home" title="Показать всё древо" aria-label="Показать всё древо"><svg viewBox="0 0 16 16"><path d="M2.4 7.6 8 2.8l5.6 4.8M3.9 6.7V13.2h8.2V6.7M6.6 13.2V9.4h2.8v3.8"/></svg></button><button id="png" title="Сохранить схему картинкой" aria-label="Сохранить картинкой"><svg viewBox="0 0 16 16"><path d="M8 2v8M4.5 7 8 10.5 11.5 7M3 13.5h10"/></svg></button><button id="fx" title="Эффекты: выключить" aria-label="Эффекты">✦</button><button id="snd" title="Звук: выключить" aria-label="Звук">♪</button><button id="bHelp" title="Как пользоваться" aria-label="Как пользоваться"><svg viewBox="0 0 16 16"><circle cx="8" cy="8" r="6"/><path d="M6.2 6.2a1.9 1.9 0 1 1 2.6 1.8c-.5.3-.8.6-.8 1.3M8 11.6v.1"/></svg></button></div>
</div>
<div id="intro"><div class="introBox"><div class="introSigil">✥</div><h1>Хроники рода</h1><p id="introSub">Семейное древо</p><button id="enter" type="button">Войти</button><div class="introNote">Со звуком · выключить можно кнопкой ♪ сверху</div></div></div>
<div class="footer" id="foot"></div>
<div class="flt" id="flt"><button data-f="all" class="active">Все родственники</button><button data-f="b">Кровные</button><button data-f="n">Не кровные</button></div>
<div id="bn"></div>
<aside class="info" id="info" aria-live="polite"></aside>
<div class="legend" id="legend"></div>
<div class="mm" id="mm"><svg id="mmSvg" aria-label="Миникарта"></svg></div>
<div id="tlBar"><button id="tlPlay" title="Проиграть" aria-label="Проиграть">▶</button><div class="tlMid"><input type="range" id="tlRange" min="0" max="0" value="0" aria-label="Время"><div id="tlCap"></div></div><button id="tlClose" title="Закрыть" aria-label="Закрыть">×</button></div>
<div class="hint">Перетаскивайте · колесо мыши — масштаб · нажмите на карточку</div>
<div class="zoom" id="ctl"><div class="zg" id="zev"><button id="feedBtn" title="Лента событий" aria-label="Лента событий">≡</button><button id="tlBtn" title="История древа: ползунок времени" aria-label="Ползунок времени">◷</button></div><button id="zin" title="Приблизить" aria-label="Приблизить">+</button><button id="zout" title="Отдалить" aria-label="Отдалить">&minus;</button><button id="gUp" class="sm" title="Поколение выше" aria-label="Поколение выше">▲</button><button id="gDown" class="sm" title="Поколение ниже" aria-label="Поколение ниже">▼</button></div>
<div class="sheet" id="help"><div class="box"><h2>Как пользоваться</h2>
<ol><li><b>Нажмите на карточку</b> — справа (на телефоне снизу) откроется досье: родители, супруги, дети, братья и сёстры. На схеме останется только его родня, а внутри карточек появится, кем каждый ему приходится. Нажмите на пустое место, чтобы вернуть всех. Стрелка ▾ (или нажатие на шапку) сворачивает досье. Пока досье развёрнуто, миникарта и правая панель кнопок плавно прячутся; свернёте или закроете досье — вернутся.</li>
<li><b>Поиск</b> сверху: начните вводить имя и выберите человека из списка.</li>
<li><b>Связь между людьми:</b> в досье нажмите «Показать связь…», затем на втором человеке.</li>
<li><b>Масштаб и сдвиг:</b> кнопки «+» и «−», щипок двумя пальцами или колёсико мыши; схему можно тянуть пальцем. «▲» и «▼» — перейти к соседнему поколению. «⌂» в верхней строке показывает всё древо и сбрасывает выбор.</li>
<li><b>Звук:</b> фоновая музыка и щелчки включаются при входе; кнопка «♪» сверху выключает и включает звук.</li>
<li><b>Фильтр:</b> когда выбран человек, сверху можно оставить всех родственников, только кровных или только не кровных. Кровные (золотые подписи) связаны через родителей и детей, включая усыновление первой парой; не кровные (голубые) — это супруги кровных родственников (родня этих супругов не показывается). «⌂» сверху сбрасывает вид.</li>
<li><b>Пол:</b> по умолчанию ни у кого не задан, подписи нейтральные. В досье выберите «мужской», «женский» или «нейтральный»: подписи поменяются сразу. Пол запоминается для каждого человека отдельно, пока открыта страница, и нигде не записывается; «сбросить всё» возвращает нейтральные подписи. Свой пол спрашивается один раз; позже его можно указать в своём профиле (нажмите на свою карточку, строка «Мой пол»).</li>
<li><b>Моя семья:</b> кнопка сверху показывает всех ваших родственников в любом колене и их список. В первый раз выберите себя (запоминается в этом браузере), а в досье и поиске появляется «кем приходится вам». На странице вашей собственной династии эта кнопка скрыта: остаются «Найти себя» и «Всё древо»; на чужой она остаётся. Кнопка «Найти себя» приближает схему к вашей карточке, а «Показать семью этого человека» в досье любого участника показывает его родню.</li>
<li><b>Лента (≡)</b> в правой панели показывает браки, разводы и усыновления от новых к старым; нажатие на запись ведёт к человеку.</li>
<li><b>Время (◷)</b> тоже в правой панели: тяните ползунок или нажмите ▶, чтобы увидеть, как древо росло. Картинка (PNG) сохраняет то, что показано на ползунке.</li>
<li><b>Миникарта</b> появляется слева внизу, когда схема приближена: нажмите или потяните, чтобы переместиться.</li>
<li><b>Картинка:</b> кнопка со стрелкой вниз собирает схему в PNG.</li></ol>
<p><b>Обозначения.</b> Светло-розовое сердце — брак, серое перечёркнутое — прежний брак, ярко-красное с белым «!» — кровосмесительный брак (участники такого брака отмечены красной меткой «ЖЕРТВА ИНЦЕСТА»). Рядом с сердцем — полная дата брака. Поколения считаются внутри каждой семьи сверху вниз: I — верхний ряд, где самые ранние браки. Голубой пунктир — приёмный родитель, значок ✧ на карточке — усыновлённый. Золотая обводка — выбранный человек, голубая — его ближайшая родня, золотой пунктир — кровные родственники, голубой точечный — родня по браку. Зелёная точка — человек, от которого строится древо.</p>
<button class="cl">Понятно</button></div></div>
<div class="sheet" id="pick"><div class="box"><h2>Кто вы на схеме?</h2><input id="pickQ" placeholder="Введите своё имя…" autocomplete="off"><div id="pickList"></div><button class="cl">Отмена</button></div></div>
<div class="sheet" id="gate"><div class="box"></div></div>
<div class="sheet" id="feed"><div class="box"><h2>Лента событий</h2><div id="feedList"></div><button class="cl">Закрыть</button></div></div>
"""

PAGE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="theme-color" content="#11151b">
<link rel="icon" href="data:,">
<title>__TITLE__</title>
<script>document.documentElement.className+=' js';try{if((location.hash==='#me'||location.hash==='#all'||location.hash==='#fam')&&sessionStorage.getItem('ftin')==='1')document.documentElement.className+=' ftauto';}catch(e){}setTimeout(function(){if(window.__ftReady)return;var i=document.getElementById('intro');if(i)i.style.display='none';},4000);</script>
<style>__CSS__</style></head><body>
<div id="wrap">__SVG__</div>
__UI__
<script>window.__FT=__FT__;</script>
<script>__SVGJS__</script>
<script>__JS__</script>
</body></html>
"""

PAGE_TEMPLATE_SITE = (
    PAGE_TEMPLATE.replace("<style>__CSS__</style>", '<link rel="stylesheet" href="__CSSURL__">')
    .replace("<script>__SVGJS__</script>\n<script>__JS__</script>", '<script src="__JSURL__"></script>')
)
