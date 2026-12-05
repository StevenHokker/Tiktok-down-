# -*- coding: utf-8 -*-
"""Рисует семейное древо картинкой (PNG) с помощью Pillow.

Вход: словарь graph
  focus     id участника, чьё древо рисуем
  title     заголовок
  people    {id: имя}
  level     {id: поколение}: предки отрицательные, потомки положительные
  parents   {ребёнок: [родители]} (только среди показанных людей)
  marriages [(a, b, кровосмесительный?)]  действующие браки
Необязательно:
  kinds          {(ребёнок, родитель): "step"}  приёмный родитель (отчим/мачеха);
                 всё остальное считается обычным родителем
  exes           [(a, b, "2024–2025")]  бывшие браки (рисуются серым, с разбитым сердцем)
  marriage_notes {(a, b): "с 2026"}  подпись над сердцем действующего брака
  labels         {id: "жена"}  подпись роли в коробке (для /семья)
  theme          "light" | "dark"

Для Termux: pkg install python-pillow
Раскладка: поколения рядами, каждая связная семья считается отдельно и
укладывается полками (картинка получается компактной, а не километровой),
линии разных семей разного цвета и идут по разным «шинам». Супруги и бывшие
супруги ставятся в цепочку: Бывший 💔 Я ❤ Нынешний. Линия от пары идёт из её
сердечка; пунктир значит, что среди родителей есть приёмный.
Супруги — один логический блок: тесно друг к другу (SPOUSE_GAP), под парой общая
скруглённая подложка, на линии между ними сердечко; дети стоят строго по центру под
парой. Между братьями/сёстрами и соседними семьями просвет заметно больше (UNIT_GAP).
Каждая горизонтальная «шина» в просвете между рядами получает свою высоту (bus_y),
порядок шин подбирается так, чтобы вертикали разных семей их не пересекали.
Цвет линий каждой родительской пары считается через colorsys.hsv_to_rgb
(фиксированные насыщенность и яркость, оттенок по золотому сечению).
Несвязанные семьи складываются в ровную сетку: блоки в ряду одной высоты.
Текст в карточке вписывается сам: перенос только по словам, кегль 18 → 10 px,
центр строго по центру карточки (anchor="mm").
Рисуется в двойном разрешении и уменьшается (LANCZOS): линии и текст гладкие.
Шрифт берётся из папки fonts/ рядом с main.py (любой .ttf с кириллицей),
иначе DejaVuSans / NotoSans, иначе другие системные (на Android Roboto).
"""

import colorsys
import glob
import io
import math
import os
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FONT_PATTERNS = [
    str(ROOT / "fonts" / "*.ttf"),
    str(ROOT / "fonts" / "*.otf"),
    os.path.expandvars("$PREFIX/share/fonts/**/DejaVuSans.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/**/DejaVuSans.ttf",
    os.path.expandvars("$PREFIX/share/fonts/**/NotoSans-Regular.ttf"),
    "/system/fonts/NotoSans-Regular.ttf",
    "/system/fonts/NotoSans*Regular*.ttf",
    "/usr/share/fonts/**/NotoSans-Regular.ttf",
    "/system/fonts/Roboto-Regular.ttf",
    "/system/fonts/Roboto*Regular*.ttf",
    "/system/fonts/DroidSans.ttf",
    "/system/fonts/Roboto*.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]

# Внешний вид
MARGIN = 40
TITLE_H = 100
BOX_H = 76             # высота карточки: имя вписывается само (до 3 строк на мелком кегле)
BOX_H2 = BOX_H         # прежнее имя: высота теперь одна для всех
LABEL_H = 28           # добавка к высоте карточки под подпись роли («жена», «сын»…)
BOX_PAD = 12           # внутренний отступ текста от края карточки по бокам
TEXT_VPAD = 7          # внутренний отступ текста сверху и снизу
BOX_MIN_W = 136
BOX_MAX_W = 280
NAME_FONT_MAX = 22     # кегль имени: от большого к малому, пока не влезет
NAME_FONT_MIN = 10
LABEL_FONT = 17
LINE_K = 1.22          # межстрочный интервал (в кеглях)
SPOUSE_GAP = 24        # просвет между супругами: пара читается одним блоком
EX_GAP = 32            # просвет между бывшими супругами
UNIT_GAP = 70          # просвет между братьями/сёстрами и соседними семьями
PAIR_PAD = 9           # подложка пары выступает за карточки по бокам…
PAIR_VPAD = 7          # …и сверху/снизу
HEART_SIZE = 22
TOP_EXTRA = 72         # место над верхним рядом: годы брака и предупреждения
MAX_UNIQUE_LANES = 14  # столько шин в просвете у каждой свой bus_y; больше — шины переиспользуются
PARENT_W = 4           # вес центровки пары над детьми (ребёнок под парой весит 1)
GAP_MIN = 96           # минимальный просвет между рядами
GAP_PAD = 34           # отступ от рядов до первой линии-шины
LANE_STEP = 16         # расстояние между шинами разных семей в одном просвете
SRC_STEP = 18          # разнос точек входа в коробку, если у ребёнка несколько линий
PANEL_PAD = 26         # поля вокруг каждой семьи, когда семей несколько
PANEL_GAP = 32         # расстояние между семьями (ячейки сетки)
TARGET_RATIO = 1.7     # к какому соотношению ширина:высота стремится общая картинка
MAX_SIDE = 2600
TITLE_FONT = 40        # кегли заголовка, легенды и подписей над парами (в px раскладки)
LEGEND_FONT = 20
NOTE_FONT = 18
WARN_FONT = 16
MIN_LONG_SIDE = 2000   # маленькую картинку увеличиваем, чтобы текст читался (во сколько раз — ниже)
MAX_ZOOM = 2.0
SUPERSAMPLE = 2        # во сколько раз рисуем крупнее, а потом уменьшаем (сглаживание)
SS_MAX_PIXELS = 24_000_000   # если картинка в двойном размере больше — рисуем как есть
CORNER_R = 10          # скругление углов линий родства
DASH = 12              # пунктир приёмного родителя: штрих и пробел
DASH_GAP = 8

# Цвета по темам. Линии «родитель → ребёнок» у каждой семьи своего цвета: так видно, куда что идёт
THEMES = {
    "light": {
        "bg": (251, 247, 239),
        "panel_fill": (246, 240, 226),
        "panel_line": (226, 214, 190),
        "box_fill": (255, 255, 255),
        "box_line": (201, 185, 154),
        "focus_fill": (255, 243, 196),
        "focus_line": (224, 168, 0),
        "text": (43, 43, 43),
        "muted": (122, 112, 94),
        "edge": (138, 127, 106),
        "heart": (224, 66, 106),
        "danger": (211, 47, 47),
        "ex": (150, 144, 134),
        "pair_fill": (240, 231, 211),
        "pair_line": (214, 199, 168),
        "edge_sat": 0.62,
        "edge_val": 0.68,
        "edge_colors": [
            (176, 104, 74),
            (74, 117, 150),
            (98, 145, 88),
            (146, 96, 146),
            (190, 146, 52),
            (64, 138, 138),
            (168, 92, 110),
            (108, 108, 164),
        ],
    },
    "dark": {
        "bg": (22, 24, 30),
        "panel_fill": (31, 34, 43),
        "panel_line": (56, 61, 76),
        "box_fill": (43, 47, 58),
        "box_line": (88, 96, 116),
        "focus_fill": (78, 64, 20),
        "focus_line": (242, 190, 52),
        "text": (236, 236, 242),
        "muted": (150, 157, 172),
        "edge": (140, 148, 166),
        "heart": (255, 104, 144),
        "danger": (255, 96, 96),
        "ex": (128, 134, 150),
        "pair_fill": (52, 57, 72),
        "pair_line": (84, 92, 112),
        "edge_sat": 0.50,
        "edge_val": 0.95,
        "edge_colors": [
            (236, 142, 102),
            (110, 172, 222),
            (132, 200, 120),
            (196, 142, 200),
            (234, 190, 86),
            (96, 198, 198),
            (226, 132, 152),
            (152, 152, 226),
        ],
    },
}
DEFAULT_THEME = "light"

THEME_ALIASES = {
    "light": "light", "светлая": "light", "светлую": "light", "светлое": "light",
    "свет": "light", "белая": "light", "день": "light", "дневная": "light",
    "dark": "dark", "тёмная": "dark", "темная": "dark", "тёмную": "dark",
    "темную": "dark", "тёмное": "dark", "темное": "dark", "тьма": "dark",
    "ночь": "dark", "ночная": "dark", "чёрная": "dark", "черная": "dark",
}


def normalize_theme(value):
    """«тёмная», «dark»… → "dark"; «светлая», «light»… → "light"; непонятное → None."""
    if value is None:
        return None
    return THEME_ALIASES.get(str(value).strip().lower())


# Для совместимости: прежние имена цветов (светлая тема)
BG = THEMES["light"]["bg"]
TEXT = THEMES["light"]["text"]
MUTED = THEMES["light"]["muted"]
HEART = THEMES["light"]["heart"]
DANGER = THEMES["light"]["danger"]
EDGE_COLORS = THEMES["light"]["edge_colors"]

def edge_color(idx, theme=None):
    """Уникальный цвет линий пары по номеру: hsv_to_rgb с фиксированными S и V."""
    th = THEMES[normalize_theme(theme) or DEFAULT_THEME]
    hue = (0.07 + idx * 0.61803398875) % 1.0          # золотое сечение: соседи не похожи
    r, g, b = colorsys.hsv_to_rgb(hue, th["edge_sat"], th["edge_val"])
    return (int(r * 255 + 0.5), int(g * 255 + 0.5), int(b * 255 + 0.5))


def mix_color(color, base, k):
    """k — доля base: 0 даёт color, 1 даёт base."""
    return tuple(int(round(c * (1 - k) + b * k)) for c, b in zip(color, base))


_font_path = None
_font_cache = {}
_glyph_cache = {}


def _has_cyrillic(path):
    from PIL import ImageFont
    try:
        font = ImageFont.truetype(path, 24)
        return font.getmask("Яй").getbbox() is not None
    except Exception:
        return False


def find_font_path():
    global _font_path
    if _font_path:
        return _font_path
    for pattern in FONT_PATTERNS:
        for path in sorted(glob.glob(pattern, recursive=True)):
            if _has_cyrillic(path):
                _font_path = path
                return path
    return None


def get_font(size):
    from PIL import ImageFont
    font = _font_cache.get(size)
    if font is None:
        font = _font_cache[size] = ImageFont.truetype(find_font_path(), size)
    return font


def _glyph_signature(ch):
    from PIL import Image, ImageDraw
    im = Image.new("L", (64, 64), 0)
    ImageDraw.Draw(im).text((6, 6), ch, font=get_font(32), fill=255)
    return im.tobytes()


def font_has_glyph(ch):
    """True, если шрифт умеет рисовать символ (а не «квадратик» .notdef)."""
    if not find_font_path():
        return True
    ok = _glyph_cache.get(ch)
    if ok is None:
        try:
            if "missing" not in _glyph_cache:
                _glyph_cache["missing"] = _glyph_signature("\uffff")
                _glyph_cache["blank"] = _glyph_signature(" ")
            sig = _glyph_signature(ch)
            ok = sig != _glyph_cache["missing"] and sig != _glyph_cache["blank"]
        except Exception:
            ok = True
        _glyph_cache[ch] = ok
    return ok


def _is_overlay_mark(cp):
    """Комбинирующие «наложения» (зачёркивание, подчёркивание, кружки): шрифт рисует их поверх
    букв со сдвигом и получается каша, поэтому такие знаки выкидываем."""
    return (0x0334 <= cp <= 0x0338 or 0x0488 <= cp <= 0x0489 or 0x20D0 <= cp <= 0x20FF
            or 0x1AB0 <= cp <= 0x1AFF or 0x1DC0 <= cp <= 0x1DFF or 0xFE20 <= cp <= 0xFE2F)


def clean_name(name, default="Участник"):
    """Оставляет то, что шрифт реально нарисует: буквы, цифры, знаки и декоративные символы.

    Цветные эмодзи, «зальго» (стопки диакритики) и символы без глифа в шрифте убираются:
    вместо них получились бы квадраты □□.
    """
    text = unicodedata.normalize("NFC", str(name or ""))
    out, base_ok, marks = [], False, 0
    for ch in text:
        cp, cat = ord(ch), unicodedata.category(ch)
        if cp >= 0x1F000 or 0xFE00 <= cp <= 0xFE0F or cp == 0x200D:
            continue                                  # цветные эмодзи, флаги, селекторы
        if cat == "Zs":
            out.append(" ")
            base_ok, marks = False, 0
        elif cat[0] == "M":
            if _is_overlay_mark(cp) or cat == "Me":
                continue
            if base_ok and marks < 1:                 # одна диакритика на букву, не стопка
                out.append(ch)
                marks += 1
        elif cat[0] in "LNPS":
            base_ok, marks = font_has_glyph(ch), 0
            if base_ok:
                out.append(ch)
    text = " ".join("".join(out).split())
    return text or default


def fit_text(draw, text, font, max_width):
    if draw.textlength(text, font=font) <= max_width:
        return text
    while len(text) > 1 and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…"


def text_size(draw, text, font):
    """Ширина и высота надписи по draw.textbbox()."""
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    return right - left, bottom - top


def wrap_words(draw, text, font, max_w, scale=1):
    """Перенос только по словам: слово никогда не рвётся на две строки."""
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word) if cur else word
        if text_size(draw, trial, font)[0] / scale <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = word
    if cur:
        lines.append(cur)
    return lines


def ellipsize(draw, text, font, max_w, scale=1):
    if text_size(draw, text, font)[0] / scale <= max_w:
        return text
    while len(text) > 1 and text_size(draw, text + "…", font)[0] / scale > max_w:
        text = text[:-1]
    return text + "…"


def fit_text_block(draw, text, max_w, max_h, scale=1,
                   max_size=NAME_FONT_MAX, min_size=NAME_FONT_MIN):
    """Подбирает кегль: от max_size вниз до min_size, пока текст не влезет по ширине и высоте.

    Возвращает (кегль, [строки]). Строки переносятся только по словам. Если даже на
    минимальном кегле влезть нельзя (одно очень длинное слово), последняя строка обрезается «…».
    """
    text = " ".join(str(text).split()) or "?"
    for size in range(max_size, min_size - 1, -1):
        font = get_font(int(round(size * scale)))
        lines = wrap_words(draw, text, font, max_w, scale)
        if not lines:
            continue
        if any(text_size(draw, ln, font)[0] / scale > max_w for ln in lines):
            continue                                   # слово шире карточки: пробуем мельче
        if size * LINE_K * len(lines) <= max_h + 1e-6:
            return size, lines
    font = get_font(int(round(min_size * scale)))
    lines = wrap_words(draw, text, font, max_w, scale)
    room = max(1, int(max_h // (min_size * LINE_K)))
    if len(lines) > room:
        lines = lines[:room - 1] + [" ".join(lines[room - 1:])]
    return min_size, [ellipsize(draw, ln, font, max_w, scale) for ln in lines]


def draw_text_fit(cv, probe, text, box, fill, scale=None, anchor="mm",
                  max_size=NAME_FONT_MAX, min_size=NAME_FONT_MIN, pad=BOX_PAD):
    """Рисует текст внутри карточки box=(x1, y1, x2, y2): сам подбирает кегль и строки.

    Строки центрируются по центру карточки (anchor="mm").
    """
    x1, y1, x2, y2 = box
    size, lines = fit_text_block(
        probe, text, (x2 - x1) - 2 * pad, (y2 - y1) - 2 * TEXT_VPAD, scale or cv.s, max_size, min_size)
    draw_fitted_lines(cv, size, lines, ((x1 + x2) / 2, (y1 + y2) / 2), fill, anchor)
    return size, lines


def draw_fitted_lines(cv, size, lines, center, fill, anchor="mm"):
    font = get_font(int(round(size * cv.s)))
    step = size * LINE_K
    cx, cy = center
    for k, line in enumerate(lines):
        cv.text((cx, cy + (k - (len(lines) - 1) / 2) * step), line, fill=fill, font=font, anchor=anchor)


class Canvas:
    """Обёртка над ImageDraw: рисуем в обычных координатах, а на картинке всё в scale раз крупнее."""

    is_svg = False

    def __init__(self, img, scale):
        from PIL import ImageDraw
        self.d = ImageDraw.Draw(img)
        self.s = scale

    def begin(self, cls="", **data):         # группы нужны только SVG
        pass

    def end(self):
        pass

    def _p(self, pts):
        s = self.s
        return [(x * s, y * s) for x, y in pts]

    def line(self, pts, fill, width=1, joint=None):
        kw = {"fill": fill, "width": max(1, int(round(width * self.s)))}
        if joint:
            kw["joint"] = joint
        self.d.line(self._p(pts), **kw)

    def polygon(self, pts, fill):
        self.d.polygon(self._p(pts), fill=fill)

    def rounded_rectangle(self, box, radius, fill=None, outline=None, width=1):
        s = self.s
        self.d.rounded_rectangle(
            [v * s for v in box], radius=radius * s, fill=fill, outline=outline,
            width=max(1, int(round(width * s))))

    def text(self, xy, text, fill, font, anchor="mm"):
        self.d.text((xy[0] * self.s, xy[1] * self.s), text, fill=fill, font=font, anchor=anchor)


SVG_FONT_STACK = "'DejaVu Sans', 'Noto Sans', Roboto, 'Segoe UI', Arial, sans-serif"

SVG_CSS = """
svg{touch-action:none;user-select:none;-webkit-user-select:none}
.p{cursor:pointer}
.p,.e,.m,.pp{transition:opacity .15s}
.e.long{opacity:.5}
svg.dim .p,svg.dim .e,svg.dim .m,svg.dim .pp{opacity:.13}
svg.dim .hl{opacity:1 !important}
.p.sel>rect{stroke:#e0a800;stroke-width:4}
"""

SVG_JS = """
(function(){
var svg=document.getElementById('tree');
var vb=svg.getAttribute('viewBox').split(/[ ,]+/).map(Number), home=vb.slice();
function setVB(){svg.setAttribute('viewBox',vb.join(' '));}
function q(sel){return Array.prototype.slice.call(svg.querySelectorAll(sel));}
function words(v){return (v||'').split(' ').filter(Boolean);}
var cur=null;
function clear(){cur=null;svg.classList.remove('dim');q('.hl,.sel').forEach(function(e){e.classList.remove('hl');e.classList.remove('sel');});}
function pick(id){
  if(id===null||id===cur){clear();return;}
  clear();cur=id;
  var S={};S[id]=1;
  var edges=q('.e'), ms=q('.m');
  edges.forEach(function(e){var c=e.getAttribute('data-c'),p=words(e.getAttribute('data-p'));
    if(c===id){p.forEach(function(x){S[x]=1;});e.classList.add('hl');}
    else if(p.indexOf(id)>=0){S[c]=1;e.classList.add('hl');}});
  ms.forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');
    if(a===id){S[b]=1;m.classList.add('hl');}else if(b===id){S[a]=1;m.classList.add('hl');}});
  q('.p').forEach(function(e){var i=e.getAttribute('data-id');if(S[i]){e.classList.add('hl');}if(i===id){e.classList.add('sel');}});
  q('.pp').forEach(function(e){if(S[e.getAttribute('data-a')]||S[e.getAttribute('data-b')]){e.classList.add('hl');}});
  svg.classList.add('dim');
}
function toSvg(x,y){var pt=svg.createSVGPoint();pt.x=x;pt.y=y;return pt.matrixTransform(svg.getScreenCTM().inverse());}
function zoomAt(cx,cy,f){
  var nw=Math.min(Math.max(vb[2]*f,home[2]/12),home[2]*1.2);f=nw/vb[2];
  var p=toSvg(cx,cy);
  vb[0]=p.x-(p.x-vb[0])*f;vb[1]=p.y-(p.y-vb[1])*f;vb[2]*=f;vb[3]*=f;setVB();
}
var ptrs={},moved=0,down=null,pinch=0;
svg.addEventListener('wheel',function(e){e.preventDefault();zoomAt(e.clientX,e.clientY,e.deltaY>0?1.15:1/1.15);},{passive:false});
svg.addEventListener('pointerdown',function(e){
  ptrs[e.pointerId]={x:e.clientX,y:e.clientY};
  if(Object.keys(ptrs).length===1){moved=0;down=e.target;}else{moved=99;}
  pinch=0;
});
svg.addEventListener('pointermove',function(e){
  var o=ptrs[e.pointerId];if(!o)return;
  var ids=Object.keys(ptrs);
  if(ids.length===1){
    var dx=e.clientX-o.x,dy=e.clientY-o.y;moved+=Math.abs(dx)+Math.abs(dy);
    if(moved>6){var r=svg.getBoundingClientRect();var k=Math.max(vb[2]/r.width,vb[3]/r.height);
      vb[0]-=dx*k;vb[1]-=dy*k;setVB();}
    o.x=e.clientX;o.y=e.clientY;
  }else if(ids.length===2){
    o.x=e.clientX;o.y=e.clientY;
    var a=ptrs[ids[0]],b=ptrs[ids[1]];
    var d=Math.hypot(a.x-b.x,a.y-b.y);
    if(pinch){zoomAt((a.x+b.x)/2,(a.y+b.y)/2,pinch/d);}
    pinch=d;
  }
});
function up(e){
  var was=ptrs[e.pointerId];delete ptrs[e.pointerId];pinch=0;
  if(was&&moved<=6&&Object.keys(ptrs).length===0){
    var n=down;while(n&&n!==svg&&!(n.classList&&n.classList.contains('p'))){n=n.parentNode;}
    pick(n&&n!==svg?n.getAttribute('data-id'):null);
  }
}
svg.addEventListener('pointerup',up);
svg.addEventListener('pointercancel',function(e){delete ptrs[e.pointerId];pinch=0;});
function reset(){vb=home.slice();setVB();clear();}
svg.addEventListener('dblclick',reset);
window.treeApi={pick:function(i){if(cur!==i)pick(i);},cur:function(){return cur;},focus:function(id){var r=svg.querySelector('.p[data-id="'+id+'"] rect');if(!r)return;var cx=+r.getAttribute('x')+r.getAttribute('width')/2,cy=+r.getAttribute('y')+r.getAttribute('height')/2,k=vb[3]/vb[2];vb[2]=home[2]/3;vb[3]=vb[2]*k;vb[0]=cx-vb[2]/2;vb[1]=cy-vb[3]/2;setVB();},zoom:function(f){var r=svg.getBoundingClientRect();zoomAt(r.left+r.width/2,r.top+r.height/2,f);},reset:reset};
document.addEventListener('keydown',function(e){if(e.key==='Escape'){clear();}});
})();
"""


HTML_PAGE = """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>%(title)s</title>
<style>
html,body{margin:0;height:100%%;overflow:hidden;background:%(bg)s;font-family:sans-serif}
#wrap{position:fixed;inset:0}
#wrap svg{display:block;width:100%%;height:100%%}
#ctl{position:fixed;right:12px;bottom:14px;display:flex;flex-direction:column;gap:8px}
#ctl button{width:48px;height:48px;border-radius:24px;border:1px solid #c9b99a;background:#fffffff0;
 font-size:24px;line-height:1;color:#2b2b2b;box-shadow:0 1px 4px #0003}
#hint{position:fixed;left:12px;bottom:14px;max-width:60%%;font-size:13px;color:#7a705e;
 background:#fffffff0;border-radius:10px;padding:6px 10px;box-shadow:0 1px 4px #0002}
</style></head><body>
<div id="wrap">%(svg)s</div>
<div id="hint">Нажми на человека — родня и карточка, или найди по имени. Двойное нажатие — сброс.</div>
<div id="ctl"><button onclick="treeApi.zoom(1/1.4)">+</button><button onclick="treeApi.zoom(1.4)">&minus;</button><button onclick="treeApi.reset()">&#8634;</button></div>
<script>%(js)s</script>
</body></html>
"""


# ── Расширения HTML-древа: поиск, карточка, связь между людьми, PNG ──
HTML_EXTRA_CSS = """<style>
#sb{position:fixed;left:12px;top:12px;width:min(70vw,320px);z-index:5}
#q{width:100%;box-sizing:border-box;padding:10px 14px;border-radius:22px;border:1px solid #c9b99a;background:#fffffff0;font-size:16px;color:#2b2b2b}
#res .it{background:#fffffff5;color:#2b2b2b;padding:10px 14px;border-bottom:1px solid #e6dcc6;font-size:15px}
#pan{display:none;position:fixed;left:12px;right:72px;bottom:14px;max-height:34vh;overflow:auto;background:#fffffff5;color:#2b2b2b;border-radius:14px;padding:10px 12px;box-shadow:0 2px 8px #0004;font-size:13px}
#pan .pn{font-size:16px;font-weight:bold;padding-right:24px}#pan .pr{color:#7a705e;margin-bottom:4px}
#pan .x{position:absolute;right:12px;top:4px;font-size:24px;color:#7a705e}
#pan .row{margin:4px 0;line-height:1.8}#pan .hot{color:#b36b00;font-weight:bold}
#pan.mini .row,#pan.mini .go,#pan.mini .pr{display:none}
.chip{display:inline-block;background:#efe6d2;border-radius:12px;padding:1px 9px;margin:0 4px 2px 0}
.chip.on{background:#e0a800;color:#fff}
#pan .go{margin-top:4px;padding:6px 12px;border-radius:16px;border:1px solid #c9b99a;background:#fff;font-size:13px}
#pan .lg span{display:inline-block;padding:0 8px;margin-right:6px;border-radius:6px;font-size:12px;background:#fff}
#pan .k1{border:2px dashed #e0a800}#pan .k2{border:2px dotted #27a3c9}
svg.dim .p.rx{opacity:.8}
.p.rb>rect{stroke:#f2c14e;stroke-width:3;stroke-dasharray:9 5}
.p.rm>rect{stroke:#4cc9f0;stroke-width:3;stroke-dasharray:3 4}
.ov{position:fixed;inset:0;background:#000d;z-index:20;overflow:auto;text-align:center}
.ov img{max-width:96%;margin:60px auto 20px;background:#fff}
.ovb{position:fixed;top:0;left:0;right:0;background:#222;color:#fff;padding:12px;font-size:14px;z-index:21}
.ovb a,.ovb span{margin:0 10px;color:#fff}.ovb a{text-decoration:underline}
</style>
"""

HTML_EXTRA_UI = """<div id="sb"><input id="q" placeholder="Поиск по имени" autocomplete="off"><div id="res"></div></div>
<div id="pan"></div>
"""

HTML_EXTRA_JS = """
(function(){
var svg=document.getElementById('tree'),api=window.treeApi,NS='http://www.w3.org/2000/svg',HV=svg.getAttribute('viewBox');
var P={},NM={},RL={},par={},kid={},step={},sp={},ex={},E=[],M=[],hasFocus=false,GO={};
try{GO=JSON.parse(localStorage.getItem('ftg')||'{}')||{};}catch(e){GO={};}
function W(v){return(v||'').split(' ').filter(Boolean);}
function $(i){return document.getElementById(i);}
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e;}
function add(o,k,v){(o[k]=o[k]||{})[v]=1;}
function K(o,x){return Object.keys(o[x]||{});}
function G(g,m,f,n){return g==='m'?m:g==='f'?f:n;}
function gen(id){return GO[id]||P[id]||'';}
function isStep(c,p){return !!(step[c]&&step[c][p]);}
svg.querySelectorAll('.p').forEach(function(g){
  var id=g.getAttribute('data-id'),t=[].slice.call(g.querySelectorAll('text')),role='';
  if(t.length>1&&t[t.length-1].getAttribute('fill')!==t[0].getAttribute('fill'))role=t.pop().textContent;
  P[id]=g.getAttribute('data-g')||'';NM[id]=t.map(function(x){return x.textContent;}).join(' ');RL[id]=role;
  if(g.getAttribute('data-f')==='1')hasFocus=true;});
svg.querySelectorAll('.e').forEach(function(e){var c=e.getAttribute('data-c');E.push({el:e,c:c,ps:W(e.getAttribute('data-p'))});
  W(e.getAttribute('data-p')).forEach(function(p){if(c in P&&p in P){add(par,c,p);add(kid,p,c);}});
  W(e.getAttribute('data-s')).forEach(function(p){add(step,c,p);});});
svg.querySelectorAll('.m').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');
  if(!(a in P&&b in P))return;var x=m.getAttribute('data-k')==='x';M.push({el:m,a:a,b:b});
  if(x){add(ex,a,b);add(ex,b,a);}else{add(sp,a,b);add(sp,b,a);}});
svg.querySelectorAll('.pp').forEach(function(m){var a=m.getAttribute('data-a'),b=m.getAttribute('data-b');if(a in P&&b in P)M.push({el:m,a:a,b:b});});
function walk(F,rel){var out={},seen={},fr=[F],d=0;seen[F]=1;
  while(fr.length&&d<8){d++;var nx=[];fr.forEach(function(u){K(rel,u).forEach(function(v){if(!seen[v]){seen[v]=1;out[v]=d;nx.push(v);}});});fr=nx;}
  return out;}
var GEN={'шурин':'шурина','свояченица':'свояченицы','деверь':'деверя','золовка':'золовки'};
function roles(F){
  var L={},C={};
  function put(id,t,c){if(id!==F&&id in P&&!(id in L)){L[id]=t;C[id]=c||'b';}}
  function pw(x){return G(gen(x),'муж','жена','супруг(а)');}
  var ss=K(sp,F),fg=gen(F);
  ss.forEach(function(s){put(s,G(gen(s),'муж','жена','супруг(а)'),'m');});
  K(ex,F).forEach(function(x){put(x,G(gen(x),'бывший муж','бывшая жена','бывший(ая) супруг(а)'),'m');});
  var anc=walk(F,par),desc=walk(F,kid);
  Object.keys(anc).sort(function(a,b){return anc[a]-anc[b];}).forEach(function(a){
    var d=anc[a],g=gen(a),t;
    if(d===1)t=isStep(F,a)?G(g,'отчим','мачеха','приёмный родитель'):G(g,'отец','мать','родитель');
    else if(d===2)t=G(g,'дедушка','бабушка','дедушка/бабушка');
    else if(d===3)t=G(g,'прадедушка','прабабушка','прадед/прабабушка');
    else t='предок ('+d+'-е колено)';
    put(a,t);});
  Object.keys(desc).sort(function(a,b){return desc[a]-desc[b];}).forEach(function(k){
    var d=desc[k],g=gen(k),t;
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
    put(o,full?G(gen(o),'брат','сестра','брат/сестра'):G(gen(o),'сводный брат','сводная сестра','сводный брат/сестра'));});
  K(kid,F).forEach(function(k){K(par,k).forEach(function(co){if(co!==F)put(co,G(gen(co),'отец ребёнка','мать ребёнка','второй родитель'),'m');});});
  Object.keys(desc).forEach(function(k){var p=K(sp,k)[0];if(p&&desc[k]===1)put(p,G(gen(p),'зять','невестка','супруг(а) ребёнка'),'m');});
  ss.forEach(function(s){
    var spp=K(par,s);
    spp.forEach(function(p){put(p,fg==='m'?G(gen(p),'тесть','тёща','родитель жены'):fg==='f'?G(gen(p),'свёкор','свекровь','родитель мужа'):G(gen(p),'родитель супруга','родитель супруги','родитель супруга(и)'),'m');});
    Object.keys(P).forEach(function(o){
      if(o===F||ss.indexOf(o)>=0)return;
      if(!K(par,o).some(function(x){return spp.indexOf(x)>=0;}))return;
      var t=fg==='m'?G(gen(o),'шурин','свояченица','брат/сестра жены'):fg==='f'?G(gen(o),'деверь','золовка','брат/сестра мужа'):G(gen(o),'брат супруга(и)','сестра супруга(и)','брат/сестра супруга(и)');
      put(o,t,'m');
      K(kid,o).forEach(function(n){put(n,G(gen(n),'племянник','племянница','племянник/племянница')+' '+(fg==='m'?'жены':fg==='f'?'мужа':'супруга(и)'),'m');});
      var q=K(sp,o)[0];
      if(q)put(q,(fg==='m'&&gen(o)==='f'&&gen(q)==='m')?'свояк':pw(q)+' '+(GEN[t]||t),'m');});});
  sibs.forEach(function(s){var p=K(sp,s)[0];
    if(p)put(p,G(gen(p),'зять','невестка','супруг(а) брата/сестры'),'m');
    K(kid,s).forEach(function(n){put(n,G(gen(n),'племянник','племянница','племянник/племянница'));
      K(kid,n).forEach(function(gn){put(gn,G(gen(gn),'внучатый племянник','внучатая племянница','внучатый племянник/племянница'));});});});
  mm.forEach(function(pr){K(par,pr).forEach(function(gp){
    K(par,gp).forEach(function(gg){K(kid,gg).forEach(function(u){
      if(u!==gp)put(u,G(gen(u),'двоюродный дедушка','двоюродная бабушка','двоюродный дедушка/бабушка'));});});
    K(kid,gp).forEach(function(u){
      if(u===pr||u===F||mine.indexOf(u)>=0)return;
      put(u,G(gen(u),'дядя','тётя','дядя/тётя'));
      var p=K(sp,u)[0];if(p&&mine.indexOf(p)<0)put(p,G(gen(p),'дядя','тётя','дядя/тётя'),'m');
      K(kid,u).forEach(function(c){put(c,G(gen(c),'двоюродный брат','двоюродная сестра','двоюродный брат/сестра'));
        K(kid,c).forEach(function(cc){put(cc,G(gen(cc),'двоюродный племянник','двоюродная племянница','двоюродный племянник/племянница'));});});});});});
  Object.keys(desc).forEach(function(k){var p=K(sp,k)[0];if(!p)return;
    if(desc[k]===1){K(par,p).forEach(function(x){if(x!==F&&ss.indexOf(x)<0)put(x,G(gen(x),'сват','сватья','сват/сватья'),'m');});}
    else if(desc[k]===2){var kg=gen(k);put(p,pw(p)+' '+(kg==='m'?'внука':kg==='f'?'внучки':'внука/внучки'),'m');}});
  return {L:L,C:C};
}
/* ── подписи и подсветка дальней родни ── */
var tagFor=null,lastK=0,sel=null;
function scaleK(){var v=svg.getAttribute('viewBox').split(/[ ,]+/).map(Number),r=svg.getBoundingClientRect();return Math.max(v[2]/r.width,v[3]/r.height)||1;}
function clearTags(){svg.querySelectorAll('.rl').forEach(function(t){t.parentNode.removeChild(t);});
  svg.querySelectorAll('.rx,.rb,.rm').forEach(function(e){e.classList.remove('rx');e.classList.remove('rb');e.classList.remove('rm');});}
function hit(a,b){return a[0]<b[2]&&b[0]<a[2]&&a[1]<b[3]&&b[1]<a[3];}
function draw(F){
  clearTags();tagFor=F;if(!F)return;
  var R=roles(F),L=R.L,C=R.C,bg=svg.querySelector('rect').getAttribute('fill')||'#16181e',
      n=parseInt(bg.slice(1),16),lt=((n>>16)&255)+((n>>8)&255)+(n&255)>384,k=scaleK(),fs=Math.min(30,Math.max(16,14*k));lastK=k;
  var placed=[],items=[];
  svg.querySelectorAll('.p').forEach(function(g){var id=g.getAttribute('data-id');if(id===F||!(id in L))return;
    var r=g.querySelector('rect');items.push({g:g,id:id,x:+r.getAttribute('x'),y:+r.getAttribute('y'),w:+r.getAttribute('width'),h:+r.getAttribute('height')});});
  items.sort(function(a,b){return a.y-b.y||a.x-b.x;});
  items.forEach(function(it){
    var cat=C[it.id],t=L[it.id],w=t.length*fs*0.56+10,h=fs+4,cx=it.x+it.w/2;
    if(!it.g.classList.contains('hl'))it.g.classList.add('rx',cat==='m'?'rm':'rb');
    var ys=[it.y-6,it.y+it.h+h,it.y-6-h,it.y+it.h+2*h,it.y-6-2*h,it.y+it.h+3*h],y=ys[0];
    for(var i=0;i<ys.length;i++){var bb=[cx-w/2,ys[i]-h,cx+w/2,ys[i]];
      if(!placed.some(function(p){return hit(p,bb);})){y=ys[i];break;}}
    placed.push([cx-w/2,y-h,cx+w/2,y]);
    var e=document.createElementNS(NS,'text');
    e.setAttribute('class','rl');e.setAttribute('x',cx);e.setAttribute('y',y);e.setAttribute('text-anchor','middle');
    e.setAttribute('font-size',fs);e.setAttribute('fill',cat==='m'?(lt?'#00657f':'#6fd3f0'):(lt?'#8a5200':'#f2c14e'));
    e.setAttribute('stroke',bg);e.setAttribute('stroke-width',fs/4);e.setAttribute('paint-order','stroke');
    e.setAttribute('style','pointer-events:none');e.textContent=t;svg.appendChild(e);});
}
/* ── карточка ── */
var pan=$('pan'),hint=$('hint'),linkFrom=null,lastId=null;
function chips(box,ids){ids.forEach(function(i){var c=el('span','chip',NM[i]);c.onclick=function(){go(i);};box.appendChild(c);});}
function row(t,ids){if(!ids.length)return;var r=el('div','row');r.appendChild(el('b',null,t+': '));chips(r,ids);pan.appendChild(r);}
function go(id){api.pick(id);api.focus(id);}
function sibsOf(id){var r=[];K(par,id).forEach(function(p){r=r.concat(K(kid,p));});return r.filter(function(v,i,a){return a.indexOf(v)===i&&v!==id;});}
function head(title,sub){pan.innerHTML='';pan.style.display='block';hint.style.display='none';
  var x=el('span','x','×');x.onclick=function(){api.reset();};pan.appendChild(x);
  var h=el('div','pn',title);h.onclick=function(){pan.classList.toggle('mini');};pan.appendChild(h);
  if(sub)pan.appendChild(el('div','pr',sub));}
function show(id){
  if(!id){pan.style.display='none';hint.style.display='';return;}
  head(NM[id],RL[id]);
  row('Родители',K(par,id));row('Супруг(а)',K(sp,id));row('Бывшие',K(ex,id));row('Дети',K(kid,id));row('Братья/сёстры',sibsOf(id));
  pan.appendChild(el('div','row','Предков: '+Object.keys(walk(id,par)).length+' · потомков: '+Object.keys(walk(id,kid)).length));
  var gr=el('div','row');gr.appendChild(el('b',null,'Пол: '));
  [['m','муж.'],['f','жен.'],['n','нейтр.']].forEach(function(o){
    var c=el('span','chip'+((gen(id)||'')===o[0]?' on':''),o[1]);
    c.onclick=function(){if(GO[id]===o[0])delete GO[id];else GO[id]=o[0];
      try{localStorage.setItem('ftg',JSON.stringify(GO));}catch(e){}
      show(id);draw(id);};gr.appendChild(c);});
  pan.appendChild(gr);
  var lg=el('div','row lg');lg.innerHTML='<span class="k1">рамка · кровные</span> <span class="k2">рамка · по браку</span>';pan.appendChild(lg);
  var b=el('button','go','Найти связь с…');
  b.onclick=function(){linkFrom=id;pan.appendChild(el('div','row hot','Нажми на второго человека'));b.style.display='none';};
  pan.appendChild(b);
}
function path(a,b,useEx){
  var prev={};prev[a]=null;var q=[a];
  function nbr(u){var r=[];K(par,u).forEach(function(v){r.push([v,'p']);});K(kid,u).forEach(function(v){r.push([v,'c']);});K(sp,u).forEach(function(v){r.push([v,'s']);});
    if(useEx)K(ex,u).forEach(function(v){r.push([v,'x']);});return r;}
  while(q.length){var u=q.shift();if(u===b)break;nbr(u).forEach(function(x){if(!(x[0] in prev)){prev[x[0]]=[u,x[1]];q.push(x[0]);}});}
  if(!(b in prev))return null;var s=[],v=b;while(prev[v]){s.unshift([prev[v][0],v,prev[v][1]]);v=prev[v][0];}return s;
}
var LBL={c:'ребёнок',p:'родитель',s:'супруг(а)',x:'бывший(ая) супруг(а)'};
function showPath(a,b){
  var s=path(a,b,false),viaEx=false;if(!s){s=path(a,b,true);viaEx=!!s;}
  head(NM[a]+' → '+NM[b]);
  if(!s){pan.appendChild(el('div','row','Связи в этом древе нет'));return;}
  var who=roles(a).L[b];
  pan.appendChild(el('div','pr',(who?NM[b]+' — '+who+' для '+NM[a]+'. ':'')+'Шагов: '+s.length+(viaEx?' (через бывший брак)':'')));
  svg.querySelectorAll('.hl').forEach(function(e){e.classList.remove('hl');});
  s.forEach(function(st,i){
    var u=st[0],v=st[1],t=st[2];
    svg.querySelector('.p[data-id="'+u+'"]').classList.add('hl');svg.querySelector('.p[data-id="'+v+'"]').classList.add('hl');
    if(t==='s'||t==='x')M.forEach(function(m){if((m.a===u&&m.b===v)||(m.a===v&&m.b===u))m.el.classList.add('hl');});
    else E.forEach(function(e){if((e.c===v&&e.ps.indexOf(u)>=0)||(e.c===u&&e.ps.indexOf(v)>=0))e.el.classList.add('hl');});
    var r=el('div','row',(i+1)+'. '+NM[u]+' — '+LBL[t]+' → ');var c=el('span','chip',NM[v]);c.onclick=function(){api.focus(v);};r.appendChild(c);pan.appendChild(r);});
  draw(a);
}
new MutationObserver(function(){
  var s=svg.querySelector('.p.sel'),id=s?s.getAttribute('data-id'):null;
  if(id===lastId)return;lastId=id;
  if(linkFrom&&id&&id!==linkFrom){var a=linkFrom;linkFrom=null;showPath(a,id);return;}
  linkFrom=null;show(id);if(!hasFocus)draw(id);
}).observe(svg,{attributes:true,attributeFilter:['class'],subtree:true});
var rq=0;
new MutationObserver(function(){if(hasFocus||!tagFor||rq)return;rq=requestAnimationFrame(function(){rq=0;
  var k=scaleK();if(Math.abs(k-lastK)/lastK>0.06)draw(tagFor);});}).observe(svg,{attributes:true,attributeFilter:['viewBox']});
/* ── поиск ── */
var qi=$('q'),res=$('res');
qi.oninput=function(){res.innerHTML='';var v=qi.value.trim().toLowerCase();if(!v)return;
  Object.keys(P).filter(function(i){return NM[i].toLowerCase().indexOf(v)>=0;}).slice(0,6).forEach(function(i){
    var d=el('div','it',NM[i]+(RL[i]?' · '+RL[i]:''));d.onclick=function(){res.innerHTML='';qi.value='';go(i);};res.appendChild(d);});};
/* ── PNG: картинка поверх страницы, её можно сохранить долгим нажатием ── */
$('png').onclick=function(){
  var c=svg.cloneNode(true);c.setAttribute('viewBox',HV);
  c.classList.remove('dim');
  c.querySelectorAll('.rl').forEach(function(t){t.parentNode.removeChild(t);});
  c.querySelectorAll('.hl,.sel,.rx,.rb,.rm').forEach(function(e){['hl','sel','rx','rb','rm'].forEach(function(n){e.classList.remove(n);});});
  var v=HV.split(' '),sc=Math.min(2,8000/Math.max(+v[2],+v[3])),w=Math.round(v[2]*sc),h=Math.round(v[3]*sc);
  c.setAttribute('width',w);c.setAttribute('height',h);
  var img=new Image();
  img.onload=function(){var cv=document.createElement('canvas');cv.width=w;cv.height=h;cv.getContext('2d').drawImage(img,0,0);
    var url;try{url=cv.toDataURL('image/png');}catch(e){alert('Не удалось сохранить картинку');return;}
    var ov=el('div','ov'),im=el('img');im.src=url;
    var bar=el('div','ovb'),a=el('a',null,'Скачать');a.href=url;a.download='family_tree.png';
    var cl=el('span',null,'Закрыть');cl.onclick=function(){document.body.removeChild(ov);};
    bar.appendChild(el('span',null,'Зажми картинку, чтобы сохранить'));bar.appendChild(a);bar.appendChild(cl);
    ov.appendChild(bar);ov.appendChild(im);document.body.appendChild(ov);};
  img.onerror=function(){alert('Не удалось собрать картинку');};
  img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(c));
};
if(hint)hint.textContent='Нажми на человека: родня, карточка и подписи, кем остальные ему приходятся. Двойное нажатие — сброс.';
})();
"""


def _extend_html(page):
    page = page.replace('<div id="ctl">', HTML_EXTRA_UI + '<div id="ctl">', 1)
    page = page.replace('<button onclick="treeApi.reset()">&#8634;</button>',
                        '<button onclick="treeApi.reset()">&#8634;</button><button id="png">&#8681;</button>', 1)
    return page.replace("</body>", HTML_EXTRA_CSS + "<script>" + HTML_EXTRA_JS + HTML_ROLES_JS + "</script>\n</body>", 1)


HTML_ROLES_JS = ""  # HTML_POLISH_V2: всё теперь в HTML_EXTRA_JS


def _hex(color):
    return "#%02x%02x%02x" % tuple(int(c) for c in color[:3])


def _xml(text):
    from xml.sax.saxutils import escape
    return escape(str(text))


def _attr(value):
    from xml.sax.saxutils import quoteattr
    return quoteattr(str(value))


class SvgCanvas:
    """Тот же набор рисующих методов, что у Canvas, но на выходе — SVG-разметка.

    begin(cls, **data) / end() открывают и закрывают группу <g class=... data-...>: по ним
    скрипт в SVG подсвечивает родственников выбранного человека.
    """
    is_svg = True
    s = 1

    def __init__(self, width, height, bg):
        self.w, self.h, self.bg = width, height, bg
        self.parts = []
        self.depth = 0

    @staticmethod
    def _pts(pts):
        return " ".join("%.1f,%.1f" % (x, y) for x, y in pts)

    def begin(self, cls="", **data):
        attrs = "".join(" data-%s=%s" % (k, _attr(v)) for k, v in data.items())
        self.parts.append("<g%s%s>" % (' class="%s"' % cls if cls else "", attrs))
        self.depth += 1

    def end(self):
        if self.depth:
            self.depth -= 1
            self.parts.append("</g>")

    def line(self, pts, fill, width=1, joint=None):
        self.parts.append(
            '<polyline points="%s" fill="none" stroke="%s" stroke-width="%s" '
            'stroke-linecap="round" stroke-linejoin="round"/>' % (self._pts(pts), _hex(fill), width))

    def dashed_path(self, pts, color, width=3, dash=DASH, gap=DASH_GAP):
        self.parts.append(
            '<polyline points="%s" fill="none" stroke="%s" stroke-width="%s" '
            'stroke-dasharray="%s %s" stroke-linecap="butt" stroke-linejoin="round"/>'
            % (self._pts(pts), _hex(color), width, dash, gap))

    def polygon(self, pts, fill):
        self.parts.append('<polygon points="%s" fill="%s"/>' % (self._pts(pts), _hex(fill)))

    def circle(self, cx, cy, r, fill, outline=None):
        self.parts.append('<circle cx="%.1f" cy="%.1f" r="%s" fill="%s"%s/>' % (
            cx, cy, r, _hex(fill), ' stroke="%s" stroke-width="1.5"' % _hex(outline) if outline else ""))

    def rounded_rectangle(self, box, radius, fill=None, outline=None, width=1):
        x1, y1, x2, y2 = box
        self.parts.append(
            '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%s" fill="%s" stroke="%s" '
            'stroke-width="%s"/>' % (x1, y1, x2 - x1, y2 - y1, radius,
                                     _hex(fill) if fill else "none",
                                     _hex(outline) if outline else "none", width))

    def text(self, xy, text, fill, font, anchor="mm"):
        size = getattr(font, "size", 16)
        horiz = {"l": "start", "m": "middle", "r": "end"}.get(anchor[0], "middle")
        self.parts.append(
            '<text x="%.1f" y="%.1f" font-size="%s" fill="%s" text-anchor="%s">%s</text>'
            % (xy[0], xy[1] + size * 0.35, size, _hex(fill), horiz, _xml(text)))

    def to_svg(self, title="", html=False):
        head = (
            '<svg xmlns="http://www.w3.org/2000/svg" id="tree" viewBox="0 0 %d %d" '
            'width="100%%" height="100%%" preserveAspectRatio="xMidYMid meet" '
            'font-family=%s>' % (self.w, self.h, _attr(SVG_FONT_STACK)))
        body = "".join(self.parts) + "</g>" * self.depth
        inner = (head + "<title>%s</title><style>%s</style>" % (_xml(title), SVG_CSS)
                 + '<rect width="100%%" height="100%%" fill="%s"/>' % _hex(self.bg) + body)
        if html:
            return _extend_html(HTML_PAGE % {"title": _xml(title), "bg": _hex(self.bg),
                                             "svg": inner + "</svg>", "js": SVG_JS})
        return ('<?xml version="1.0" encoding="UTF-8"?>\n' + inner
                + "<script><![CDATA[" + SVG_JS + "]]></script></svg>\n")


def heart_points(cx, cy, size):
    pts = []
    for i in range(48):
        t = 2 * math.pi * i / 48
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t)
              - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * size / 34, cy + y * size / 34))
    return pts


def draw_heart(cv, cx, cy, size, color):
    cv.polygon(heart_points(cx, cy, size), fill=color)


def draw_broken_heart(cv, cx, cy, size, color, bg):
    """Разбитое сердце: сердце с «трещиной» цвета фона."""
    cv.polygon(heart_points(cx, cy, size), fill=color)
    k = size / 26.0
    crack = [(cx + 1 * k, cy - 11 * k), (cx - 4 * k, cy - 3 * k),
             (cx + 4 * k, cy + 2 * k), (cx - 1 * k, cy + 11 * k)]
    cv.line(crack, fill=bg, width=max(2.0, 2.4 * k), joint="curve")


def draw_dashed_path(cv, pts, color, width=3, dash=DASH, gap=DASH_GAP):
    """Пунктир вдоль ломаной: узор не рвётся на углах."""
    if getattr(cv, "is_svg", False):
        cv.dashed_path(pts, color, width, dash, gap)
        return
    drawing, remaining = True, dash
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = math.hypot(x2 - x1, y2 - y1)
        if seg == 0:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        t = 0.0
        while t < seg - 1e-9:
            step = min(remaining, seg - t)
            if drawing:
                cv.line([(x1 + ux * t, y1 + uy * t),
                         (x1 + ux * (t + step), y1 + uy * (t + step))],
                        fill=color, width=width)
            t += step
            remaining -= step
            if remaining <= 1e-9:
                drawing = not drawing
                remaining = dash if drawing else gap


def draw_dashed(cv, p1, p2, color, width=3, dash=10, gap=7):
    draw_dashed_path(cv, [p1, p2], color, width, dash, gap)


def round_corners(pts, radius=CORNER_R, steps=7):
    """Скругляет углы ломаной (квадратичная кривая в каждом изломе)."""
    if len(pts) < 3:
        return list(pts)
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        cross = v1[0] * v2[1] - v1[1] * v2[0]
        if abs(cross) < 1e-6 * l1 * l2:          # почти прямая: угла нет
            out.append(p1)
            continue
        r = min(radius, l1 / 2, l2 / 2)
        a = (p1[0] + v1[0] / l1 * r, p1[1] + v1[1] / l1 * r)
        b = (p1[0] + v2[0] / l2 * r, p1[1] + v2[1] / l2 * r)
        for k in range(steps + 1):
            t = k / steps
            out.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * b[0],
                        (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * b[1]))
    out.append(pts[-1])
    return out


def draw_warning(cv, cx, cy, size, font, color):
    h = size
    cv.polygon(
        [(cx, cy - h * 0.55), (cx + h * 0.55, cy + h * 0.4), (cx - h * 0.55, cy + h * 0.4)],
        fill=color,
    )
    cv.text((cx, cy + h * 0.1), "!", fill=(255, 255, 255), font=font, anchor="mm")


# ═══════════ Раскладка ═══════════

def _pav(z, w):
    """Неубывающая подгонка к z (метод PAV): минимум суммы w·(y − z)²."""
    blocks = []
    for zi, wi in zip(z, w):
        blocks.append([zi * wi, wi, 1])
        while len(blocks) > 1 and \
                blocks[-2][0] / blocks[-2][1] >= blocks[-1][0] / blocks[-1][1]:
            top = blocks.pop()
            blocks[-1][0] += top[0]
            blocks[-1][1] += top[1]
            blocks[-1][2] += top[2]
    out = []
    for s, wt, cnt in blocks:
        out.extend([s / wt] * cnt)
    return out


def split_families(graph):
    """Списки id: каждая связная семья (родство, браки и бывшие браки) отдельно, крупные первыми."""
    people = graph["people"]
    root = {p: p for p in people}

    def find(p):
        while root[p] != p:
            root[p] = root[root[p]]
            p = root[p]
        return p

    for child, plist in graph["parents"].items():
        for parent in plist:
            if child in root and parent in root:
                root[find(child)] = find(parent)
    for a, b, *_rest in list(graph["marriages"]) + list(graph.get("exes", ())):
        if a in root and b in root:
            root[find(a)] = find(b)

    families = {}
    for p in people:
        families.setdefault(find(p), []).append(p)
    return sorted(
        families.values(),
        key=lambda f: (-len(f), min(str(people[p]).lower() for p in f)),
    )


def _build_units(ids, links):
    """Цепочки людей, стоящих вплотную: Бывший 💔 Я ❤ Нынешний.

    Человек в середине цепочки уже занят с двух сторон; остальные его связи
    рисуются пунктиром поверх. Возвращает (units, unit_of).
    """
    chain_of = {}
    for a, b, _kind in links:
        ca = chain_of.setdefault(a, [a])
        cb = chain_of.setdefault(b, [b])
        if ca is cb:
            continue
        if a not in (ca[0], ca[-1]) or b not in (cb[0], cb[-1]):
            continue
        if ca[-1] != a:
            ca.reverse()
        if cb[0] != b:
            cb.reverse()
        merged = ca + cb
        for p in merged:
            chain_of[p] = merged
    units, unit_of, done = [], {}, set()
    for p in ids:
        chain = chain_of.get(p) or [p]
        if id(chain) in done:
            continue
        done.add(id(chain))
        for q in chain:
            unit_of[q] = len(units)
        units.append(chain)
    return units, unit_of


def _lane_cost(a, b):
    """Сколько пересечений даст шина a, проведённая выше шины b.

    Вертикали идут сверху вниз: «вниз от a» (bot) проходит через b, если лежит в её размахе;
    «сверху к b» (top) проходит через a — тоже.
    """
    cost = 0
    for x in a["bot"]:
        if b["x1"] - 1 <= x <= b["x2"] + 1:
            cost += 1
    for x in b["top"]:
        if a["x1"] - 1 <= x <= a["x2"] + 1:
            cost += 1
    return cost


def _order_lanes(seglist):
    """Порядок шин сверху вниз: у каждой свой bus_y, вертикали чужих семей режут шины реже всего."""
    order = sorted(seglist, key=lambda sg: ((sg["x1"] + sg["x2"]) / 2, sg["x1"]))
    for _ in range(len(order) ** 2 + 1):
        swapped = False
        for k in range(len(order) - 1):
            a, b = order[k], order[k + 1]
            if _lane_cost(b, a) < _lane_cost(a, b):
                order[k], order[k + 1] = b, a
                swapped = True
        if not swapped:
            break
    return order


def layout_block(graph, ids, box_w, bh, gaps=None):
    """Раскладка одной семьи. Координаты локальные: (0, 0) — левый верхний угол.

    gaps — {(a, b): просвет между соседями-супругами}, по умолчанию SPOUSE_GAP.
    """
    people = graph["people"]
    parents = graph["parents"]
    kinds = graph.get("kinds", {})
    gaps = gaps or {}
    ids = sorted(ids, key=lambda p: (str(people[p]).lower(), str(p)))
    idset = set(ids)

    levels = sorted({graph["level"][p] for p in ids})
    lvl = {p: levels.index(graph["level"][p]) for p in ids}
    nrows = len(levels)

    # Блоки: пара (и бывшие супруги) на одном уровне рисуются вместе, цепочкой
    links = []
    for a, b, *_rest in graph["marriages"]:
        if a in idset and b in idset and lvl[a] == lvl[b]:
            links.append((a, b, "m"))
    for a, b, *_rest in graph.get("exes", ()):
        if a in idset and b in idset and lvl[a] == lvl[b]:
            links.append((a, b, "x"))
    units, unit_of = _build_units(ids, links)
    n = len(units)
    urow = [lvl[u[0]] for u in units]

    def gap_between(a, b):
        return gaps.get((min(a, b), max(a, b)), SPOUSE_GAP)

    width = [
        sum(box_w[p] for p in u) + sum(gap_between(u[k], u[k + 1]) for k in range(len(u) - 1))
        for u in units
    ]

    up = [set() for _ in range(n)]
    down = [set() for _ in range(n)]
    side = [set() for _ in range(n)]     # браки между блоками разных рядов
    for child, plist in parents.items():
        if child not in idset:
            continue
        for parent in plist:
            if parent in idset and unit_of[parent] != unit_of[child]:
                up[unit_of[child]].add(unit_of[parent])
                down[unit_of[parent]].add(unit_of[child])
    for a, b, *_rest in list(graph["marriages"]) + list(graph.get("exes", ())):
        if a in idset and b in idset and unit_of[a] != unit_of[b]:
            side[unit_of[a]].add(unit_of[b])
            side[unit_of[b]].add(unit_of[a])

    rows = [[] for _ in range(nrows)]
    for i in range(n):
        rows[urow[i]].append(i)

    def name_key(i):
        return str(people[units[i][0]]).lower()

    # Начальная расстановка: подряд, дети под средним родителей
    ux = {}

    def pack_row(r):
        cur = 0.0
        for i in rows[r]:
            ux[i] = cur + width[i] / 2
            cur += width[i] + UNIT_GAP
        total = cur - UNIT_GAP
        for i in rows[r]:
            ux[i] -= total / 2

    rows[0].sort(key=name_key)
    pack_row(0)
    for r in range(1, nrows):
        def first_key(i):
            nb = [ux[j] for j in (up[i] | side[i]) if j in ux]
            return (sum(nb) / len(nb) if nb else 1e9, name_key(i))
        rows[r].sort(key=first_key)
        pack_row(r)

    def place(r, desired, weight):
        row = rows[r]
        off = [0.0]
        for k in range(1, len(row)):
            off.append(off[-1] + (width[row[k - 1]] + width[row[k]]) / 2 + UNIT_GAP)
        z = [desired[i] - off[k] for k, i in enumerate(row)]
        y = _pav(z, [weight[i] for i in row])
        for k, i in enumerate(row):
            ux[i] = y[k] + off[k]

    def sweep(r, kinds_):
        desired, weight = {}, {}
        for i in rows[r]:
            nb = [ux[j] for kind in kinds_ for j in kind[i]]
            if nb:
                desired[i] = sum(nb) / len(nb)
                weight[i] = len(nb)
            else:
                desired[i] = ux[i]
                weight[i] = 0.2
        rows[r].sort(key=lambda i: (desired[i], ux[i]))
        place(r, desired, weight)

    def crossings():
        total = 0
        for r in range(nrows - 1):
            pos = {i: k for k, i in enumerate(rows[r + 1])}
            edges = [(k, pos[j]) for k, i in enumerate(rows[r])
                     for j in down[i] if urow[j] == r + 1]
            for a in range(len(edges)):
                for b in range(a + 1, len(edges)):
                    if (edges[a][0] - edges[b][0]) * (edges[a][1] - edges[b][1]) < 0:
                        total += 1
        return total

    def stretch():
        return sum(abs(ux[i] - ux[j]) for i in range(n) for j in (down[i] | side[i]))

    best = None
    for _ in range(16):
        for r in range(1, nrows):
            sweep(r, (up, side))
        for r in range(nrows - 2, -1, -1):
            sweep(r, (down, side))
        score = crossings() * 100000 + stretch()
        if best is None or score < best[0] - 1e-6:
            best = (score, [list(r) for r in rows], dict(ux))
    _score, rows, ux = best

    # Порядок в цепочке: чьи родители левее, тот стоит левее (смотрим на крайних)
    for i, unit in enumerate(units):
        if len(unit) < 2:
            continue

        def pkey(p):
            ps = [unit_of[q] for q in parents.get(p, ())
                  if q in idset and unit_of[q] != i]
            return sum(ux[j] for j in ps) / len(ps) if ps else None

        ka, kb = pkey(unit[0]), pkey(unit[-1])
        swap = False
        if ka is not None and kb is not None:
            swap = ka > kb
        elif ka is not None:
            swap = ka > ux[i]
        elif kb is not None:
            swap = kb < ux[i]
        if swap:
            unit.reverse()

    # ── Центровка: пара строго над своими детьми, ребёнок строго под парой ──
    moff = {}                                   # центр карточки относительно центра блока
    for i, unit in enumerate(units):
        cur = -width[i] / 2
        for k, p in enumerate(unit):
            moff[p] = cur + box_w[p] / 2
            cur += box_w[p]
            if k + 1 < len(unit):
                cur += gap_between(p, unit[k + 1])

    def keys_of(child):
        """Источники линий ребёнка: пара соседей-родителей (из сердечка) или одиночный родитель."""
        shown = [p for p in parents.get(child, ()) if p in idset]
        shown_set = set(shown)
        covered, keys = set(), []
        for ui in sorted({unit_of[p] for p in shown}):
            u = units[ui]
            for k in range(len(u) - 1):
                if u[k] in shown_set and u[k + 1] in shown_set:
                    keys.append(("u", ui, k))
                    covered.update((u[k], u[k + 1]))
        for p in shown:
            if p not in covered:
                keys.append(("p", p))
        return keys

    def key_anchor(key):
        if key[0] == "u":
            a, b = units[key[1]][key[2]], units[key[1]][key[2] + 1]
            return key[1], (moff[a] + box_w[a] / 2 + moff[b] - box_w[b] / 2) / 2
        return unit_of[key[1]], moff[key[1]]

    as_child = [[] for _ in range(n)]
    as_parent = [{} for _ in range(n)]
    for child in ids:
        for key in keys_of(child):
            pu, po = key_anchor(key)
            if urow[pu] >= lvl[child]:
                continue
            as_child[unit_of[child]].append((pu, po, moff[child]))
            as_parent[pu].setdefault((key, po), []).append((unit_of[child], moff[child]))

    def refine(r, child_w=1.0):
        desired, weight = {}, {}
        for i in rows[r]:
            total = count = 0.0
            for pu, po, co in as_child[i]:                  # мой ребёнок-блок под сердечком пары
                total += ((ux[pu] + po) - (ux[i] + co)) * child_w
                count += child_w
            for (_key, po), kids in as_parent[i].items():   # пара над серединой детей
                xs = [ux[cu] + co for cu, co in kids]
                total += ((min(xs) + max(xs)) / 2 - (ux[i] + po)) * PARENT_W * len(kids)
                count += PARENT_W * len(kids)
            desired[i] = ux[i] + total / count if count else ux[i]
            weight[i] = count or 0.2
        place(r, desired, weight)

    for _ in range(24):                                     # порядок не меняется: пересечений не прибавится
        for r in range(1, nrows):
            refine(r)
        for r in range(nrows - 2, -1, -1):
            refine(r)
    for _ in range(3):                                      # финал: снизу вверх пара ровно над детьми
        for r in range(nrows - 2, -1, -1):
            refine(r, child_w=0.0)

    SIDE = 30
    left = min(ux[i] - width[i] / 2 for i in range(n)) - SIDE
    right = max(ux[i] + width[i] / 2 for i in range(n)) + SIDE
    block_w = right - left

    box = {}          # id -> (cx, row)
    for i, unit in enumerate(units):
        cur = ux[i] - width[i] / 2 - left
        for k, p in enumerate(unit):
            box[p] = (cur + box_w[p] / 2, urow[i])
            cur += box_w[p]
            if k + 1 < len(unit):
                cur += gap_between(p, unit[k + 1])

    row_spans = [
        [(ux[i] - left - width[i] / 2, ux[i] - left + width[i] / 2) for i in rows[r]]
        for r in range(nrows)
    ]

    # ── Источники линий: пара соседей-родителей (из сердечка) или отдельный родитель ──
    srcs, incoming, dash_of = {}, {}, {}
    for child in ids:
        for key in keys_of(child):
            if key[0] == "u":
                a, b = units[key[1]][key[2]], units[key[1]][key[2] + 1]
                row = urow[key[1]]
                ax = (box[a][0] + box_w[a] / 2 + box[b][0] - box_w[b] / 2) / 2
                members = (a, b)
            else:
                row = lvl[key[1]]
                ax = box[key[1]][0]
                members = (key[1],)
            if row >= lvl[child]:
                continue                      # родитель не выше ребёнка: линию не рисуем
            src = srcs.setdefault(key, {"key": key, "ax": ax, "row": row, "kids": []})
            src["kids"].append(child)
            incoming.setdefault(child, []).append(key)
            dash_of[(key, child)] = any(
                kinds.get((child, q)) == "step" for q in members)

    # Точки входа в коробку ребёнка: несколько линий не сливаются в одну
    attach = {}
    for child, keys in incoming.items():
        keys.sort(key=lambda k: srcs[k]["ax"])
        cx = box[child][0]
        half = max(0.0, box_w[child] / 2 - 16)
        for k, key in enumerate(keys):
            off = (k - (len(keys) - 1) / 2) * SRC_STEP
            attach[(key, child)] = cx + max(-half, min(half, off))

    used_corr = {}

    def corridor(r, target):
        """Свободный проход между блоками ряда r, ближайший к target."""
        spans = row_spans[r]
        cands = [spans[0][0] - 16, spans[-1][1] + 16]
        cands += [(spans[k][1] + spans[k + 1][0]) / 2 for k in range(len(spans) - 1)]
        c = min(cands, key=lambda v: abs(v - target) + used_corr.get((r, round(v)), 0) * 30)
        used = used_corr.get((r, round(c)), 0)
        used_corr[(r, round(c))] = used + 1
        return c + (-1) ** used * ((used + 1) // 2) * 9

    segs = [[] for _ in range(max(nrows - 1, 0))]
    plans = []
    for src in sorted(srcs.values(), key=lambda s: (s["row"], s["ax"], str(s["key"]))):
        near = [c for c in src["kids"] if lvl[c] == src["row"] + 1]
        far = [c for c in src["kids"] if lvl[c] > src["row"] + 1]
        if near:
            xs = [src["ax"]] + [attach[(src["key"], c)] for c in near]
            seg = {"x1": min(xs), "x2": max(xs), "lane": None,
                   "top": [src["ax"]], "bot": [attach[(src["key"], c)] for c in near]}
            if seg["x2"] - seg["x1"] >= 2:
                segs[src["row"]].append(seg)
            plans.append(("bus", src, near, seg))
        for c in far:
            tx = attach[(src["key"], c)]
            hs, x_prev = [], src["ax"]
            span = lvl[c] - src["row"]
            for g in range(src["row"], lvl[c]):
                if g + 1 < lvl[c]:
                    frac = (g + 1 - src["row"]) / span
                    x_next = corridor(g + 1, src["ax"] + (tx - src["ax"]) * frac)
                else:
                    x_next = tx
                seg = {"x1": min(x_prev, x_next), "x2": max(x_prev, x_next), "lane": None,
                       "top": [x_prev], "bot": [x_next]}
                segs[g].append(seg)
                hs.append((g, x_prev, x_next, seg))
                x_prev = x_next
            plans.append(("long", src, c, hs))

    # Шины: у каждой горизонтальной перекладины свой отступ по Y (bus_y), линии разных
    # семей не сливаются. Порядок сверху вниз подбирается по числу пересечений.
    gap_h, gap_lanes = [], []
    for g, seglist in enumerate(segs):
        if len(seglist) <= MAX_UNIQUE_LANES:
            for k, sg in enumerate(_order_lanes(seglist)):
                sg["lane"] = k
            count = len(seglist)
        else:                                   # очень много шин: переиспользуем при большом зазоре
            seglist.sort(key=lambda sg: (sg["x1"], sg["x2"]))
            ends = []
            for sg in seglist:
                for k, end in enumerate(ends):
                    if sg["x1"] > end + 40:
                        sg["lane"] = k
                        ends[k] = sg["x2"]
                        break
                else:
                    sg["lane"] = len(ends)
                    ends.append(sg["x2"])
            count = len(ends)
        count = max(1, count)
        gap_lanes.append(count)
        gap_h.append(max(GAP_MIN, 2 * GAP_PAD + (count - 1) * LANE_STEP))

    row_top = [float(TOP_EXTRA)]
    for g in range(nrows - 1):
        row_top.append(row_top[-1] + bh + gap_h[g])
    block_h = row_top[-1] + bh + 12

    def lane_y(g, lane):
        start = row_top[g] + bh + (gap_h[g] - (gap_lanes[g] - 1) * LANE_STEP) / 2
        return start + lane * LANE_STEP

    # Цвет один на пару-источник: все дети пары одного цвета, у одиночки свой
    def family_of(key):
        return key if key[0] == "u" else ("p", unit_of[key[1]])

    fam_x = {}
    for s in srcs.values():
        fam_x.setdefault(family_of(s["key"]), []).append(s["ax"])
    fam_order = sorted(fam_x, key=lambda f: (sum(fam_x[f]) / len(fam_x[f]), str(f)))
    fam_index = {f: k for k, f in enumerate(fam_order)}
    color_idx = {s["key"]: fam_index[family_of(s["key"])] for s in srcs.values()}

    def members_of(key):
        if key[0] == "u":
            return (units[key[1]][key[2]], units[key[1]][key[2] + 1])
        return (key[1],)

    paths, path_meta = [], []        # (номер цвета, ломаная, пунктир?) и (ребёнок, родители, дальняя?)
    for plan in plans:
        src = plan[1]
        cidx = color_idx[src["key"]]
        if src["key"][0] == "u":
            sy = row_top[src["row"]] + bh / 2 + HEART_SIZE / 2 + 2
        else:
            sy = row_top[src["row"]] + bh
        if plan[0] == "bus":
            _kind, _src, kids, seg = plan
            for c in kids:
                tx = attach[(src["key"], c)]
                ctop = row_top[lvl[c]]
                if seg["lane"] is None or abs(tx - src["ax"]) < 2:
                    pts = [(src["ax"], sy), (tx, ctop)] if abs(tx - src["ax"]) < 2 \
                        else [(src["ax"], sy), (src["ax"], ctop - 30), (tx, ctop - 30), (tx, ctop)]
                else:
                    ly = lane_y(src["row"], seg["lane"])
                    pts = [(src["ax"], sy), (src["ax"], ly), (tx, ly), (tx, ctop)]
                paths.append((cidx, pts, dash_of[(src["key"], c)]))
                path_meta.append((c, members_of(src["key"]), False))
        else:
            _kind, _src, c, hs = plan
            pts = [(src["ax"], sy)]
            for g, x_prev, x_next, seg in hs:
                ly = lane_y(g, seg["lane"])
                pts += [(x_prev, ly), (x_next, ly)]
                if g + 1 < lvl[c]:
                    pts += [(x_next, row_top[g + 1]), (x_next, row_top[g + 1] + bh)]
            pts.append((attach[(src["key"], c)], row_top[lvl[c]]))
            paths.append((cidx, pts, dash_of[(src["key"], c)]))
            path_meta.append((c, members_of(src["key"]), True))

    pair_color = {}
    for s_ in srcs.values():
        if s_["key"][0] == "u":
            u = units[s_["key"][1]]
            a, b = u[s_["key"][2]], u[s_["key"][2] + 1]
            pair_color[(min(a, b), max(a, b))] = color_idx[s_["key"]]

    boxes = {p: (cx, row_top[row]) for p, (cx, row) in box.items()}
    return {
        "boxes": boxes, "w": block_w, "h": block_h, "paths": paths, "path_meta": path_meta,
        "units": units, "unit_of": unit_of,
        "pair_color": pair_color, "n_colors": len(fam_order),
    }


def pack_grid(sizes, gap):
    """Несвязанные семьи — в ровную сетку.

    Блоки идут по убыванию высоты, поэтому в одном ряду они почти одной высоты; ячейка
    ряда берёт высоту самого высокого, колонка — ширину самого широкого (блок стоит по
    центру ячейки). Число колонок выбирается так, чтобы картинка была ближе к TARGET_RATIO
    и пустого места было меньше всего. Неполный последний ряд центруется.

    Возвращает (позиции ячеек, размеры ячеек, (общая ширина, общая высота)).
    """
    count = len(sizes)
    if count == 1:
        return [(0.0, 0.0)], [tuple(sizes[0])], tuple(sizes[0])
    order = sorted(range(count), key=lambda i: (-sizes[i][1], -sizes[i][0], i))
    used = sum(w * h for w, h in sizes)

    best = None
    for cols in range(1, count + 1):
        rows_n = math.ceil(count / cols)
        grid = [order[r * cols:(r + 1) * cols] for r in range(rows_n)]
        col_w = [max((sizes[row[c]][0] for row in grid if c < len(row)), default=0)
                 for c in range(cols)]
        row_h = [max(sizes[i][1] for i in row) for row in grid]
        total_w = sum(col_w) + gap * (cols - 1)
        total_h = sum(row_h) + gap * (rows_n - 1)
        waste = 1.0 - used / (total_w * total_h)
        score = abs(math.log(total_w / (total_h * TARGET_RATIO))) + 1.2 * waste
        if best is None or score < best[0] - 1e-9:
            best = (score, grid, col_w, row_h, total_w, total_h)

    _score, grid, col_w, row_h, total_w, total_h = best
    pos, cells = {}, {}
    y = 0.0
    for r, row in enumerate(grid):
        row_w = sum(col_w[c] for c in range(len(row))) + gap * (len(row) - 1)
        x = (total_w - row_w) / 2 if len(row) < len(col_w) else 0.0
        for c, i in enumerate(row):
            pos[i] = (x, y)
            cells[i] = (col_w[c], row_h[r])
            x += col_w[c] + gap
        y += row_h[r] + gap
    return ([pos[i] for i in range(count)], [cells[i] for i in range(count)],
            (total_w, total_h))


def pack_blocks(sizes, gap):
    """Прежний интерфейс: позиции и общий размер (раскладка теперь — сетка pack_grid)."""
    positions, _cells, total = pack_grid(sizes, gap)
    return positions, total


def _adjacent(blocks, a, b):
    """True, если a и b нарисованы рядом в одной цепочке (связь идёт прямо между коробками)."""
    for block in blocks:
        unit_of = block["unit_of"]
        if a in unit_of and b in unit_of:
            if unit_of[a] != unit_of[b]:
                return False
            unit = block["units"][unit_of[a]]
            return abs(unit.index(a) - unit.index(b)) == 1
    return False


_same_unit = _adjacent      # прежнее имя


LEGEND_ICON_W = {"heart": 30, "broken": 30, "warn": 30, "solid": 46, "dashed": 46}


def build_png(graph, max_side=None):
    """PNG-байты с древом. Бросает исключение, если нельзя нарисовать."""
    return _render(graph, max_side, "png")


def build_html(graph):
    """Одна HTML-страница с древом: открывается в любом браузере, есть кнопки масштаба,
    нажатие на человека подсвечивает его родню. Внешних файлов и сети не нужно."""
    return _render(graph, None, "html")


def build_svg(graph):
    """SVG-текст с древом: читается при любом увеличении; нажатие на человека подсвечивает
    его родителей, детей и супругов, остальное бледнеет. Нужен Pillow (только для замера шрифта)."""
    return _render(graph, None, "svg")


def _render(graph, max_side, fmt):
    from PIL import Image, ImageDraw
    svg = fmt in ("svg", "html")

    if not find_font_path():
        raise RuntimeError(
            "нет шрифта с кириллицей: положи любой .ttf в папку fonts/"
        )

    theme_name = normalize_theme(graph.get("theme")) or DEFAULT_THEME
    th = THEMES[theme_name]
    S = SUPERSAMPLE

    names = {pid: clean_name(n) for pid, n in graph["people"].items()}
    graph = dict(graph, people=names)
    marriages = list(graph["marriages"])
    exes = list(graph.get("exes", ()))
    kinds = graph.get("kinds", {})
    notes = graph.get("marriage_notes", {})

    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    def width_of(text, size):
        return text_size(probe, text, get_font(int(round(size * S))))[0] / S

    # ── Карточки: ширина по тексту, кегль подбирается сам ──
    labels = {}
    for pid, text in (graph.get("labels") or {}).items():
        if pid in names and text:
            labels[pid] = ellipsize(
                probe, clean_name(text), get_font(int(round(LABEL_FONT * S))),
                BOX_MAX_W - 2 * BOX_PAD, S)
    box_w, fitted = {}, {}
    for pid, name in names.items():
        need = width_of(name, NAME_FONT_MAX)
        if pid in labels:
            need = max(need, width_of(labels[pid], LABEL_FONT))
        box_w[pid] = int(max(BOX_MIN_W, min(BOX_MAX_W, need + 2 * BOX_PAD + 2)))
    bh = BOX_H + (LABEL_H if labels else 0)
    name_h = BOX_H - 2 * TEXT_VPAD
    for pid, name in names.items():
        fitted[pid] = fit_text_block(probe, name, box_w[pid] - 2 * BOX_PAD - 2, name_h, S)

    gaps = {}
    for a, b, *_rest in marriages:
        gaps[(min(a, b), max(a, b))] = SPOUSE_GAP
    for a, b, _span in exes:
        gaps[(min(a, b), max(a, b))] = EX_GAP

    blocks = [layout_block(graph, ids, box_w, bh, gaps) for ids in split_families(graph)]
    multi = len(blocks) > 1
    pad = PANEL_PAD if multi else 0
    positions, cells, (packed_w, packed_h) = pack_grid(
        [(b["w"] + 2 * pad, b["h"] + 2 * pad) for b in blocks], PANEL_GAP)

    # Цвета пар уникальны на всю картинку: у каждой семьи свой сдвиг номера
    color_base, base = [], 0
    for b in blocks:
        color_base.append(base)
        base += b["n_colors"]

    title = clean_name(graph.get("title") or "", "Семейное древо")
    title_w = int(width_of(title, TITLE_FONT))
    content_w = max(packed_w, title_w, 520)

    # Легенда: показываем только то, что есть на картинке; длинная переносится
    shown = set(names)
    parents = graph["parents"]
    legend = []
    if any(a in shown and b in shown for a, b, *_r in marriages):
        legend.append(("heart", "брак"))
    if any(a in shown and b in shown for a, b, *_r in exes):
        legend.append(("broken", "развод"))
    if any(len(m) > 2 and m[2] for m in marriages):
        legend.append(("warn", "кровосмесительный брак"))
    edges = [(c, p) for c, plist in parents.items() if c in shown
             for p in plist if p in shown]
    if edges:
        legend.append(("solid", "родитель"))
    if any(kinds.get(e) == "step" for e in edges):
        legend.append(("dashed", "приёмный родитель (отчим / мачеха)"))
    legend_rows, x = [[]], 0
    for kind, text in legend:
        w = LEGEND_ICON_W[kind] + 8 + int(width_of(text, LEGEND_FONT)) + 34
        if x and x + w - 34 > content_w:
            legend_rows.append([])
            x = 0
        legend_rows[-1].append((kind, text))
        x += w
    legend_h = max(56, len(legend_rows) * 40 + 18) if legend else 56

    img_w = int(content_w + 2 * MARGIN)
    img_h = int(TITLE_H + packed_h + MARGIN + legend_h)
    origin_x = MARGIN + (content_w - packed_w) / 2
    origin_y = TITLE_H

    # 2x суперсэмплинг: всё (координаты, линии, радиусы, шрифты) в scale раз крупнее,
    # в конце уменьшаем до целевого размера
    # Итоговый размер: маленькую картинку увеличиваем (чтобы текст читался), слишком большую
    # ужимаем до max_side. Рисуем в zoom·ss раз крупнее итога и уменьшаем (LANCZOS).
    longest = max(img_w, img_h)
    limit = max_side or MAX_SIDE
    target = min(limit, max(longest, min(longest * MAX_ZOOM, MIN_LONG_SIDE)))
    zoom = target / longest
    ss = S
    if img_w * img_h * (zoom * ss) ** 2 > SS_MAX_PIXELS:
        ss = 1
    rs = zoom * ss                                   # масштаб рисования
    if svg:                                          # вектор: масштаб 1, зум делает зритель
        rs = 1
        img = None
        cv = SvgCanvas(img_w, img_h, th["bg"])
    else:
        img = Image.new("RGB", (int(round(img_w * rs)), int(round(img_h * rs))), th["bg"])
        cv = Canvas(img, rs)
    f_big, f_small = get_font(int(round(TITLE_FONT * rs))), get_font(int(round(LEGEND_FONT * rs)))
    f_label, f_tiny = get_font(int(round(LABEL_FONT * rs))), get_font(int(round(NOTE_FONT * rs)))
    f_warn = get_font(int(round(WARN_FONT * rs)))
    cv.text((img_w / 2, TITLE_H / 2 + 6), title, fill=th["text"], font=f_big)
    under = th["panel_fill"] if multi else th["bg"]      # фон под сердечками (для «трещины»)

    # Ячейки сетки и положение коробок всех семей
    all_box, offsets, block_of = {}, [], {}
    for bi, (block, (px, py), (cw, ch)) in enumerate(zip(blocks, positions, cells)):
        cell_x, cell_y = origin_x + px, origin_y + py
        if multi:
            cv.rounded_rectangle(
                [cell_x, cell_y, cell_x + cw, cell_y + ch],
                radius=26, fill=th["panel_fill"], outline=th["panel_line"], width=2)
        ox = cell_x + (cw - block["w"]) / 2
        oy = cell_y + (ch - block["h"]) / 2
        offsets.append((ox, oy))
        for pid, (cx, top) in block["boxes"].items():
            all_box[pid] = (cx + ox, top + oy)
            block_of[pid] = bi

    def link_color(kind, inc):
        if kind == "x":
            return th["ex"]
        return th["danger"] if inc else th["heart"]

    all_links = [(a, b, "m", bool(rest[0]) if rest else False, notes.get((min(a, b), max(a, b)), ""))
                 for a, b, *rest in marriages]
    all_links += [(a, b, "x", False, span or "") for a, b, span in exes]

    # Подложка пары: общий скруглённый прямоугольник, оттенок берётся от цвета линий пары
    for a, b, kind, _inc, _note in all_links:
        if kind != "m" or a not in all_box or b not in all_box or not _adjacent(blocks, a, b):
            continue
        left_id, right_id = sorted((a, b), key=lambda p: all_box[p][0])
        top = all_box[left_id][1]
        bi = block_of[a]
        cidx = blocks[bi]["pair_color"].get((min(a, b), max(a, b)))
        if cidx is None:
            fill, line = th["pair_fill"], th["pair_line"]
        else:
            col = edge_color(color_base[bi] + cidx, theme_name)
            fill, line = mix_color(col, under, 0.84), mix_color(col, under, 0.55)
        cv.begin("pp", a=a, b=b)
        cv.rounded_rectangle(
            [all_box[left_id][0] - box_w[left_id] / 2 - PAIR_PAD, top - PAIR_VPAD,
             all_box[right_id][0] + box_w[right_id] / 2 + PAIR_PAD, top + bh + PAIR_VPAD],
            radius=18, fill=fill, outline=line, width=2)
        cv.end()

    # Линии «родитель → ребёнок»: цвет пары через colorsys, пунктир у приёмных
    child_colors = {}
    for bi, (block, (ox, oy)) in enumerate(zip(blocks, offsets)):
        def trunk_key(pts):
            """Общий «ствол» от сердечка пары до шины: у веера детей он один на всех."""
            if len(pts) >= 4 and abs(pts[0][0] - pts[1][0]) < 1e-6 \
                    and abs(pts[1][1] - pts[2][1]) < 1e-6:
                return (round(pts[0][0], 1), round(pts[0][1], 1), round(pts[1][1], 1))
            return None

        def stroke(line, color, dashed):
            if dashed:
                draw_dashed_path(cv, line, color, width=3)
            else:
                cv.line(line, fill=color, width=3, joint="curve")

        def shift(pts):
            return [(x + ox, y + oy) for x, y in pts]

        if svg:
            # SVG: каждая линия отдельно и со своими метками «ребёнок / родители»:
            # так по нажатию подсвечивается ровно нужное; дальние линии чуть бледнее
            for (cidx, pts, dashed), (child, members, is_long) in zip(block["paths"], block["path_meta"]):
                color = edge_color(color_base[bi] + cidx, theme_name)
                child_colors.setdefault(child, [])
                if color not in child_colors[child]:
                    child_colors[child].append(color)
                cv.begin("e long" if is_long else "e", c=child, p=" ".join(str(m) for m in members),
                         s=" ".join(str(m) for m in members if kinds.get((child, m)) == "step"))
                stroke(round_corners(shift(pts)), color, dashed)
                cv.end()
            continue

        fans = {}
        for item in block["paths"]:
            k = trunk_key(item[1])
            if k:
                fans.setdefault(k, []).append(item)
        in_fan = set()
        for items in fans.values():
            if len(items) < 2:
                continue
            # Веер детей одной пары: ствол, ОДНА шина (без стыков и «ступенек») и спуски к детям
            cidx = items[0][0]
            color = edge_color(color_base[bi] + cidx, theme_name)
            ax, sy = items[0][1][0]
            ly = items[0][1][1][1]
            stroke(shift([(ax, sy), (ax, ly + 1.5)]), color, False)
            solid = [it for it in items if not it[2]]
            if solid:
                drops = sorted((it[1][-1] for it in solid))
                lo, hi = drops[0], drops[-1]
                poly = []
                if lo[0] < ax - 0.5:
                    poly += [(lo[0], lo[1]), (lo[0], ly)]
                else:
                    poly += [(ax, ly)]
                if hi[0] > ax + 0.5:
                    poly += [(hi[0], ly), (hi[0], hi[1])]
                else:
                    poly += [(ax, ly)]
                stroke(round_corners(shift(poly)), color, False)
                for tx, ctop in drops:
                    if lo[0] + 0.5 < tx < hi[0] - 0.5:
                        stroke(shift([(tx, ly - 1.5), (tx, ctop)]), color, False)
            for it in items:
                if it[2]:                           # приёмный: пунктир своим путём
                    stroke(round_corners(shift(it[1][1:])), color, True)
                in_fan.add(id(it))
        for item in sorted(block["paths"], key=lambda p: p[2]):
            if id(item) in in_fan:
                continue
            cidx, pts, dashed = item
            color = edge_color(color_base[bi] + cidx, theme_name)
            stroke(round_corners(shift(pts)), color, dashed)

    # Связи между людьми не из одной цепочки: пунктир. В одном ряду — дугой над коробками,
    # в разных рядах — ломаной, которая идёт только по просветам между рядами и по свободным
    # проходам между карточками (коробки она не режет). Сердечко и подпись ставятся на
    # свободное место: ни на карточки, ни на чужие подписи не налезают.
    def hit(r1, r2):
        return not (r1[2] <= r2[0] or r2[2] <= r1[0] or r1[3] <= r2[1] or r2[3] <= r1[1])

    occupied = [(cx - box_w[pid] / 2 - 5, top - 5, cx + box_w[pid] / 2 + 5, top + bh + 5)
                for pid, (cx, top) in all_box.items()]
    for block, (ox_, oy_) in zip(blocks, offsets):         # цветные линии родства
        for _cidx, pts_, _dashed in block["paths"]:
            for (x1_, y1_), (x2_, y2_) in zip(pts_, pts_[1:]):
                occupied.append((min(x1_, x2_) + ox_ - 7, min(y1_, y2_) + oy_ - 7,
                                 max(x1_, x2_) + ox_ + 7, max(y1_, y2_) + oy_ + 7))
    for a_, b_, kind_, inc_, note_ in all_links:           # подписи над соседними парами
        if a_ in all_box and b_ in all_box and _adjacent(blocks, a_, b_):
            l_id, r_id = sorted((a_, b_), key=lambda p: all_box[p][0])
            mx_ = (all_box[l_id][0] + box_w[l_id] / 2 + all_box[r_id][0] - box_w[r_id] / 2) / 2
            ny_ = all_box[l_id][1] - PAIR_VPAD - 12
            tw_ = (width_of(note_, NOTE_FONT) if note_ else 0) + (26 if inc_ else 0)
            if tw_:
                occupied.append((mx_ - tw_ / 2 - 3, ny_ - 12, mx_ + tw_ / 2 + 3, ny_ + 12))

    def label_spot(path, total_w):
        """Точка на ломаной и место подписи (над или под сердечком) без наложений."""
        pts, length = [], 0.0
        for (x1, y1), (x2, y2) in zip(path, path[1:]):
            seg = math.hypot(x2 - x1, y2 - y1)
            n = max(1, int(seg // 4))
            for k in range(n + 1):
                pts.append((length + seg * k / n,
                            x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n))
            length += seg
        pts.sort(key=lambda t: abs(t[0] - length / 2))
        hs = HEART_SIZE / 2 + 3
        for _s, x, y in pts:
            rect_h = (x - hs, y - hs, x + hs, y + hs)
            if any(hit(rect_h, r) for r in occupied):
                continue
            for side in (-1, 1):
                ny = y + side * (HEART_SIZE / 2 + 15)
                if not total_w:
                    return x, y, ny
                rect_n = (x - total_w / 2 - 3, ny - 12, x + total_w / 2 + 3, ny + 12)
                if not any(hit(rect_n, r) for r in occupied):
                    return x, y, ny
        _s, x, y = pts[0] if pts else (0, 0, 0)
        return x, y, y - HEART_SIZE / 2 - 15

    side_geo, arcs, used_cx = {}, {}, {}
    for a, b, kind, inc, note in all_links:
        if a not in all_box or b not in all_box or _adjacent(blocks, a, b):
            continue
        if all_box[a][1] > all_box[b][1] + 1:               # a — верхний
            a, b = b, a
        (ax, at), (bx, bt) = all_box[a], all_box[b]
        if abs(at - bt) < 1:
            k = arcs.get(at, 0)
            arcs[at] = k + 1
            h = 24 + 9 * (k % 3)
            sign = 1 if bx > ax else -1
            sa = ax + sign * min(box_w[a] / 2 - 16, 34)
            sb = bx - sign * min(box_w[b] / 2 - 16, 34)
            path = [(sa, at), (sa, at - h), (sb, at - h), (sb, at)]
        else:
            k = arcs.get((at, bt), 0)
            arcs[(at, bt)] = k + 1
            a_bot, b_top = at + bh, bt
            l1 = a_bot + 16 + 8 * k
            mids = [pid for pid, (_cx, top) in all_box.items()
                    if block_of[pid] == block_of[a] and at + 1 < top < bt - 1]
            if not mids:
                path = [(ax, a_bot), (ax, l1), (bx, l1), (bx, b_top)]
            else:
                l2 = b_top - 16 - 8 * k
                blocked = sorted((all_box[p][0] - box_w[p] / 2 - PAIR_PAD - 10,
                                  all_box[p][0] + box_w[p] / 2 + PAIR_PAD + 10) for p in mids)
                merged = []
                for lo, hi in blocked:
                    if merged and lo <= merged[-1][1]:
                        merged[-1][1] = max(merged[-1][1], hi)
                    else:
                        merged.append([lo, hi])
                cands = [merged[0][0] - 6, merged[-1][1] + 6]
                cands += [(merged[i][1] + merged[i + 1][0]) / 2 for i in range(len(merged) - 1)]
                cands += [v for v in (ax, bx) if not any(lo <= v <= hi for lo, hi in merged)]
                cx_ = min(cands, key=lambda v: abs(v - ax) + abs(v - bx)
                          + 40 * used_cx.get(round(v), 0))
                used_cx[round(cx_)] = used_cx.get(round(cx_), 0) + 1
                path = [(ax, a_bot), (ax, l1), (cx_, l1), (cx_, l2), (bx, l2), (bx, b_top)]
        total_w = (width_of(note, NOTE_FONT) if note else 0) + (26 if inc else 0)
        mx, my, ny = label_spot(path, total_w)
        occupied.append((mx - HEART_SIZE / 2 - 3, my - HEART_SIZE / 2 - 3,
                         mx + HEART_SIZE / 2 + 3, my + HEART_SIZE / 2 + 3))
        if total_w:
            occupied.append((mx - total_w / 2 - 3, ny - 12, mx + total_w / 2 + 3, ny + 12))
        side_geo[(min(a, b), max(a, b), kind)] = (path, (mx, my), ny)
        cv.begin("m", a=a, b=b, k=kind)
        draw_dashed_path(cv, round_corners(path), link_color(kind, inc), width=3)
        cv.end()

    # Карточки: текст вписан в карточку и стоит строго по её центру
    for pid, (cx, top) in all_box.items():
        w = box_w[pid]
        focus = pid == graph.get("focus")
        cv.begin("p", id=pid, g=(graph.get("genders") or {}).get(pid) or "", f="1" if focus else "")
        cv.rounded_rectangle(
            [cx - w / 2, top, cx + w / 2, top + bh], radius=14,
            fill=th["focus_fill"] if focus else th["box_fill"],
            outline=th["focus_line"] if focus else th["box_line"],
            width=4 if focus else 2,
        )
        size, lines = fitted[pid]
        name_cy = top + BOX_H / 2
        draw_fitted_lines(cv, size, lines, (cx, name_cy), th["text"])
        if pid in labels:
            cv.text((cx, top + BOX_H + LABEL_H / 2 - 4), labels[pid],
                    fill=th["muted"], font=f_label, anchor="mm")
        if svg:                                    # цветные точки: от какой пары ребёнок
            for k, col in enumerate(child_colors.get(pid, ())):
                cv.circle(cx - w / 2 + 13 + k * 15, top + 13, 6, col, th["box_fill"])
        cv.end()

    # Сердечки (целые и разбитые) на линии между супругами, годы и предупреждения над парой
    for a, b, kind, inc, note in all_links:
        if a not in all_box or b not in all_box:
            continue
        color = link_color(kind, inc)
        cv.begin("m", a=a, b=b, k=kind)
        if _adjacent(blocks, a, b):
            left_id, right_id = sorted((a, b), key=lambda p: all_box[p][0])
            x1 = all_box[left_id][0] + box_w[left_id] / 2
            x2 = all_box[right_id][0] - box_w[right_id] / 2
            y = all_box[left_id][1] + bh / 2
            mx, my = (x1 + x2) / 2, y - 1
            top = all_box[left_id][1]
            if kind == "x":
                draw_dashed(cv, (x1, y), (x2, y), color, width=3)
            else:
                cv.line([(x1, y), (x2, y)], fill=color, width=3)
            note_y = top - PAIR_VPAD - 12
        else:
            _path, (mx, my), note_y = side_geo[(min(a, b), max(a, b), kind)]
        if kind == "x":
            draw_broken_heart(cv, mx, my, HEART_SIZE, color, under)
        else:
            draw_heart(cv, mx, my, HEART_SIZE, color)
        note_w = width_of(note, NOTE_FONT) if note else 0
        warn_w = 26 if inc else 0
        total = note_w + warn_w + (6 if note and inc else 0)
        sx = mx - total / 2
        if inc:
            draw_warning(cv, sx + 13, note_y, 26, f_warn, th["danger"])
        if note:
            cv.text((sx + warn_w + (6 if inc else 0) + note_w / 2, note_y), note,
                    fill=th["muted"], font=f_tiny)
        cv.end()

    # Легенда
    top_y = img_h - legend_h + 18
    for r, row in enumerate(legend_rows):
        cy = top_y + r * 40
        lx = MARGIN
        for kind, text in row:
            icon_w = LEGEND_ICON_W[kind]
            if kind == "heart":
                draw_heart(cv, lx + 13, cy, 24, th["heart"])
            elif kind == "broken":
                draw_broken_heart(cv, lx + 13, cy, 24, th["ex"], th["bg"])
            elif kind == "warn":
                draw_warning(cv, lx + 13, cy, 22, f_warn, th["danger"])
            elif kind == "solid":
                cv.line([(lx, cy), (lx + 40, cy)], fill=th["edge"], width=3)
            else:
                draw_dashed_path(cv, [(lx, cy), (lx + 40, cy)], th["edge"], width=3)
            cv.text((lx + icon_w + 8, cy), text, fill=th["muted"], font=f_small, anchor="lm")
            lx += icon_w + 8 + int(width_of(text, LEGEND_FONT)) + 34

    if svg:
        return cv.to_svg(title, html=(fmt == "html"))
    final = (max(1, int(round(img_w * zoom))), max(1, int(round(img_h * zoom))))
    if img.size != final:
        img = img.resize(final, Image.Resampling.LANCZOS)

    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
