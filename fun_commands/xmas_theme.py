"""Новогоднее оформление поверх основной страницы древа (тема 1).

Раскладка, карточки и кнопки остаются прежними: меняются цвета, добавляются
гирлянды, снег и сани Санты за древом. Кнопка «✦» (body.still) выключает движение.
"""

import base64
import hashlib

MUSIC_FILE = "santa_claus.mp3"


def music(assets, base=None):
    """Адрес новогодней музыки: ссылка для хостинга или data: для файла. Нет файла — пусто."""
    try:
        data = (assets / MUSIC_FILE).read_bytes()
    except OSError:
        return ""
    if base:
        return "%s/assets/%s?v=%s" % (str(base).rstrip("/"), MUSIC_FILE, hashlib.md5(data).hexdigest()[:8])
    return "data:audio/mpeg;base64," + base64.b64encode(data).decode("ascii")


CSS = """
:root:root{--bg:#0b1f17;--panel:#12291f;--panel2:#183527;--line:#3f6b52;--gold:#e8c170;--gold2:#ffe3a3;--green:#7fd09a;--rose:#f09aa0}
html body{background:radial-gradient(ellipse at 50% 0%,#6e1b24 0,#16382a 45%,#081810 100%)}
#wrap .gen{fill:#2f8f5514;stroke:#ff4d5e;stroke-width:7;stroke-linecap:round;stroke-dasharray:.1 30;animation:xl 2.4s steps(1) infinite}
#wrap .gt{fill:#f4c7c9}
#wrap .e:where(:not(.hl,.ad)) polyline{stroke:#4fae72}
#wrap .p:where(:not(.sel,.hl,.rb,.rm,[data-v="1"]))>.card{stroke:#c9404c;stroke-width:2}
#wrap .p:nth-of-type(even):where(:not(.sel,.hl,.rb,.rm,[data-v="1"]))>.card{stroke:#3fa766}
#wrap #cardFill stop:first-child{stop-color:#23432f}
#wrap #cardFill stop:last-child{stop-color:#14281d}
@keyframes xl{0%{stroke:#ff4d5e}33%{stroke:#52e07f}66%{stroke:#ffd35c}}
#xsky,#xgar{position:fixed;left:0;right:0;pointer-events:none;overflow:hidden}
#xsky{top:0;bottom:0}
#xgar{top:0;height:34px;z-index:8;display:flex;justify-content:space-around;border-top:2px solid #2f7d49;padding-top:env(safe-area-inset-top,0)}
#xgar i{width:10px;height:15px;margin-top:3px;border-radius:50%;color:#ff4d5e;background:currentColor;box-shadow:0 0 10px 3px currentColor;animation:xb 1.6s ease-in-out infinite}
#xgar i:nth-child(even){color:#52e07f;margin-top:11px;animation-delay:.8s}
@keyframes xb{50%{opacity:.35}}
.xf{position:absolute;top:-12px;border-radius:50%;background:#fff;animation:xs linear infinite}
@keyframes xs{to{transform:translate(40px,110vh)}}
#xsl{position:absolute;top:17%;left:0;width:min(330px,70vw);animation:xr 18s linear infinite}
@keyframes xr{0%{transform:translate(-110%,20px)}35%{transform:translate(50vw,-14px)}70%,100%{transform:translate(110vw,10px)}}
body.still .xf,body.still #xsl{display:none}
body.still #xgar i,body.still #wrap .gen{animation:none}
@media(prefers-reduced-motion:reduce){.xf,#xsl{display:none}#xgar i,#wrap .gen{animation:none}}
"""

# олень рисуется один раз и повторяется
_SLEIGH = (
    '<svg id="xsl" viewBox="0 0 330 90" aria-hidden="true">'
    '<g id="xdeer" fill="#b9814f"><ellipse cx="205" cy="52" rx="20" ry="11"/>'
    '<path d="M216 48l9-20 13 3-2 8-9 1-3 13z"/>'
    '<path d="M228 28l-6-14m3 7l-8-3m13 10l5-15m-3 8l8-4" stroke="#e8c170" stroke-width="2.5" fill="none"/>'
    '<path d="M192 58l-10 18m18-15l-3 18m17-19l8 17m-2-20l15 12" stroke="#b9814f" stroke-width="3.5" fill="none"/></g>'
    '<use href="#xdeer" x="68" y="-6"/><circle cx="306" cy="26" r="3.5" fill="#ff3b4f"/>'
    '<path d="M95 48Q150 66 190 50L260 45" stroke="#e8c170" stroke-width="1.5" fill="none"/>'
    '<circle cx="34" cy="38" r="16" fill="#2f8f55"/>'
    '<path d="M54 55q0-27 14-27t15 27z" fill="#d6303f"/><circle cx="69" cy="24" r="9" fill="#f2c2a0"/>'
    '<path d="M60 26q9 22 18 0z" fill="#fff"/><path d="M60 20q8-18 24-6l-6 7z" fill="#d6303f"/>'
    '<circle cx="85" cy="15" r="4" fill="#fff"/>'
    '<path d="M12 34q10 24 30 18h42l14-14q4 36-24 36H40Q8 70 12 34z" fill="#c4232f"/>'
    '<path d="M14 82h72q18 0 18-16M32 73v9m40-9v9" stroke="#e8c170" stroke-width="4" fill="none"/></svg>'
)


def _flakes(count=60):
    # без random: страница должна собираться одинаково, иначе сайт перезаливается зря
    out = []
    for i in range(count):
        size = 2 + i * 7 % 5
        out.append('<b class="xf" style="left:%d%%;width:%dpx;height:%dpx;opacity:.%d;'
                   'animation-duration:%ds;animation-delay:-%ds"></b>'
                   % (i * 37 % 100, size, size, 4 + i % 5, 8 + i * 11 % 10, i * 13 % 17))
    return "".join(out)


def apply(page):
    """Добавляет оформление в готовую страницу (и самодостаточную, и для хостинга)."""
    sky = '<div id="xsky" aria-hidden="true">%s%s</div><div id="xgar" aria-hidden="true">%s</div>\n' % (
        _flakes(), _SLEIGH, "<i></i>" * 18)
    page = page.replace("</head>", "<style>%s</style></head>" % CSS, 1)
    # слой неба стоит перед #wrap, поэтому снег и сани идут за древом
    return page.replace('<div id="wrap">', sky + '<div id="wrap">', 1)
