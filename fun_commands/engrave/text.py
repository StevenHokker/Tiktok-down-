"""TextLayer: слой 3. Все цифры, заголовки и списки через Pillow ImageDraw поверх гравюры, с тёмной обводкой
stroke_width=2, чтобы мелкий текст не смешивался со штриховкой. Запоминает рамки текста для проверки наложений."""
import re
from pathlib import Path

from fun_commands.engrave.core import ASH, BLACK, BONE

_DIR = Path(__file__).resolve().parent.parent / "fonts"
_FILES = {"black": "FiraSans-Black.ttf", "bold": "FiraSans-Bold.ttf", "med": "FiraSans-Bold.ttf", "forum": "Forum-Regular.ttf"}
_FALLBACK = {
    "black": ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf"],
    "bold": ["DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "Roboto-Bold.ttf"],
    "med": ["DejaVuSans.ttf", "NotoSans-Regular.ttf", "Roboto-Regular.ttf"],
    "forum": ["DejaVuSerif.ttf", "NotoSerif-Regular.ttf", "DejaVuSans.ttf"],
}
_FALLBACK_DIRS = ["/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/", "/data/data/com.termux/files/usr/share/fonts/TTF/",
                  "/data/data/com.termux/files/usr/share/fonts/dejavu/", "/data/data/com.termux/files/usr/share/fonts/",
                  "/usr/share/fonts/truetype/noto/", "/system/fonts/"]
_fonts = {}
_EMOJI_RE = re.compile("[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f\u200d]")
STROKE = 3                      # тёмная обводка вокруг букв: на телефоне текст не тонет в штриховке
_THIN = ("Forum", "DejaVuSerif", "NotoSerif")   # тонкие гарнитуры: утолщаем заливкой на 1 px


def font(role, size):
    from PIL import ImageFont
    key = (role, int(size))
    if key in _fonts:
        return _fonts[key]
    found = None
    for p in [_DIR / _FILES[role]] + [Path(d) / n for d in _FALLBACK_DIRS for n in _FALLBACK[role]]:
        if p.exists():
            try:
                found = ImageFont.truetype(str(p), int(size))
                break
            except Exception:
                found = None
    if found is None:
        try:
            found = ImageFont.load_default(int(size))
        except TypeError:
            found = ImageFont.load_default()
    _fonts[key] = found
    return found


def clean(text):
    from internals import glyphs
    return glyphs.clean(text)


def num(n):
    return f"{int(n):,}".replace(",", " ")


def times(n):
    n = abs(int(n))
    return "раза" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "раз"


def days_text(n):
    n = abs(int(n))
    word = "дня" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else ("день" if n % 10 == 1 and n % 100 != 11 else "дней")
    return f"за {n} {word}"


class TextLayer:
    """Очередь надписей: сначала раскладываем (знаем рамки), потом рисуем одним проходом по готовой гравюре."""

    def __init__(self):
        from PIL import Image, ImageDraw
        from internals import glyphs
        self._d = glyphs.draw_on(Image.new("L", (4, 4)))
        self.ops = []
        self.boxes = []

    def tw(self, s, f):
        return self._d.textlength(s, font=f)

    def fit(self, text, max_w, size, min_size, role="bold", upper=False):
        text = clean(text) or "?"
        if upper:
            text = text.upper()
        s = int(size)
        while s > min_size and self.tw(text, font(role, s)) > max_w:
            s -= 2
        f = font(role, s)
        if self.tw(text, f) > max_w:
            while len(text) > 1 and self.tw(text + "…", f) > max_w:
                text = text[:-1]
            text += "…"
        return text, f

    def wrap(self, text, max_w, size, min_size, role="black", max_lines=2, upper=False):
        text = clean(text) or "?"
        if upper:
            text = text.upper()
        words = text.split()
        s = int(size)
        while True:
            f = font(role, s)
            lines, cur = [], ""
            for w in words:
                trial = (cur + " " + w).strip()
                if not cur or self.tw(trial, f) <= max_w:
                    cur = trial
                else:
                    lines.append(cur)
                    cur = w
            lines.append(cur)
            if (len(lines) <= max_lines and all(self.tw(x, f) <= max_w for x in lines)) or s <= min_size:
                break
            s -= 2
        lines = lines[:max_lines]
        if len(" ".join(words)) > len(" ".join(lines)):
            lines[-1] += "…"
        for i, ln in enumerate(lines):
            while len(ln) > 1 and self.tw(ln, f) > max_w:
                ln = ln[:-2] + "…" if ln.endswith("…") else ln[:-1] + "…"
            lines[i] = ln
        return lines, f, s

    def t(self, x, y, s, f, fill=BONE, align="l"):
        """Надпись по базовой линии (y это низ букв без хвостиков). Возвращает рамку."""
        anchor = {"l": "ls", "r": "rs", "m": "ms"}[align]
        bb = self._d.textbbox((x, y), s, font=f, anchor=anchor, stroke_width=STROKE)
        self.ops.append((x, y, s, f, tuple(fill), anchor))
        self.boxes.append(tuple(int(v) for v in bb))
        return bb

    def tt(self, x, y, s, f, fill=ASH, sp=2.0, align="l"):
        """Подпись с разрядкой: каждая буква отдельно."""
        w = sum(self.tw(c, f) for c in s) + sp * max(0, len(s) - 1)
        x0 = x if align == "l" else (x - w if align == "r" else x - w / 2)
        cx = x0
        for c in s:
            self.ops.append((cx, y, c, f, tuple(fill), "ls"))
            cx += self.tw(c, f) + sp
        bb = self._d.textbbox((x0, y), s, font=f, anchor="ls", stroke_width=STROKE)
        bb = (int(bb[0]), int(bb[1]), int(x0 + w) + STROKE + 1, int(bb[3]))
        self.boxes.append(bb)
        return bb

    def draw(self, im):
        from PIL import ImageDraw
        from internals import glyphs
        d = glyphs.draw_on(im)
        for x, y, s, f, fill, anchor in self.ops:
            d.text((x, y), s, font=f, fill=fill, anchor=anchor, stroke_width=STROKE, stroke_fill=BLACK)
            if any(k in str(getattr(f, "path", "")) for k in _THIN):
                d.text((x, y), s, font=f, fill=fill, anchor=anchor, stroke_width=1, stroke_fill=fill)
        return im
