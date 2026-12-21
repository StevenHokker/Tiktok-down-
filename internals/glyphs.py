"""Расширенные символы на картинках: эмодзи, фигурные буквы, иероглифы, значки.

Если в основном шрифте знака нет, он ищется в системных шрифтах. Если нет нигде, фигурная буква
заменяется обычной (𝓐 -> A), а совсем неизвестный знак пропускается (без «квадратиков»).
"""
import unicodedata
from functools import lru_cache
from pathlib import Path

FONT_DIRS = (
    "/system/fonts",                                        # Android / Termux
    "/data/data/com.termux/files/usr/share/fonts",
    "/usr/share/fonts",
)
EMOJI_FILE = "NotoColorEmoji.ttf"
PREFERRED = ("DejaVuSans", "NotoSansMath", "NotoSansSymbols", "NotoSansCJK", "DroidSansFallback", "Roboto")
MAX_MARKS = 2                                               # защита от «zalgo»-ников
_KEEP_FORMAT = ("\u200d",)


def is_emoji(ch):
    o = ord(ch)
    return (0x1F300 <= o <= 0x1FAFF or 0x1F1E6 <= o <= 0x1F1FF or 0x2600 <= o <= 0x27BF
            or 0x2B00 <= o <= 0x2BFF or o in (0x231A, 0x231B, 0x23F0, 0x23F3))


def tokens(text):
    """Неделимые куски строки: [(текст, это_эмодзи)]."""
    text = unicodedata.normalize("NFC", text or "")
    out, i, n = [], 0, len(text)
    while i < n:
        ch, j = text[i], i + 1
        if is_emoji(ch):
            if 0x1F1E6 <= ord(ch) <= 0x1F1FF and j < n and 0x1F1E6 <= ord(text[j]) <= 0x1F1FF:
                j += 1
            while j < n:
                if text[j] == "\ufe0f" or 0x1F3FB <= ord(text[j]) <= 0x1F3FF:
                    j += 1
                elif text[j] == "\u200d" and j + 1 < n:
                    j += 2
                else:
                    break
            out.append((text[i:j], True))
        elif unicodedata.category(ch)[0] == "M":            # знак без основы или лишний
            if out and not out[-1][1] and len(out[-1][0]) <= MAX_MARKS and ch != "\ufe0f":
                out[-1] = (out[-1][0] + ch, False)
        elif ch in "\n\t ":
            out.append((ch, False))
        elif unicodedata.category(ch)[0] != "C" or ch in _KEEP_FORMAT:
            out.append((ch, False))
        i = j
    return out


def clean(text):
    """Убирает управляющие знаки (в том числе разворот текста) и нагромождения значков."""
    return "".join(t for t, _ in tokens(text)).strip()


@lru_cache(maxsize=1)
def _font_files():
    files = []
    for folder in FONT_DIRS:
        root = Path(folder)
        if root.is_dir():
            files += [p for p in root.rglob("*") if p.suffix.lower() in (".ttf", ".otf", ".ttc")]

    def rank(p):
        first = next((i for i, name in enumerate(PREFERRED) if p.name.startswith(name)), len(PREFERRED))
        plain = 0 if any(w in p.stem for w in ("Regular", "Sans")) else 1
        return first, plain, len(p.name), p.name

    return tuple(str(p) for p in sorted(files, key=rank) if "Emoji" not in p.name)


@lru_cache(maxsize=512)
def _load(path, size):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return None


@lru_cache(maxsize=4096)
def _has(path, ch):
    font = _load(path, 20)
    if font is None:
        return False
    try:
        mask, missing = font.getmask(ch), font.getmask("\U0010ffff")
        return mask.size != missing.size or tuple(mask) != tuple(missing)
    except Exception:
        return False


@lru_cache(maxsize=4096)
def _fallback(ch):
    return next((p for p in _font_files() if _has(p, ch)), None)


@lru_cache(maxsize=8192)
def _resolve(token, primary):
    """-> (что рисовать, путь к запасному шрифту или None для основного)."""
    if token.isspace() or token == "\u200d" or _has(primary, token[0]):
        return token, None
    path = _fallback(token[0])
    if path:
        return token, path
    plain = unicodedata.normalize("NFKC", token)
    if plain != token and all(_has(primary, c) for c in plain):
        return plain, None
    return "", None


def runs(text, font):
    """Куски одной строки с общим шрифтом: [(текст, шрифт или None для эмодзи)]."""
    primary = getattr(font, "path", None)
    if not isinstance(primary, str):
        return [(text, font)]
    out = []
    for token, emoji in tokens(text.replace("\n", " ")):
        if emoji and _emoji_font() is not None:
            out.append((token, None))
            continue
        token, path = _resolve(token, primary)
        used = (_load(path, int(font.size)) or font) if path else font
        if not token:
            continue
        if out and out[-1][1] is used:
            out[-1] = (out[-1][0] + token, used)
        else:
            out.append((token, used))
    return out


def length(font, text):
    return sum(font.size * 1.15 if used is None else used.getlength(part) for part, used in runs(text, font))


@lru_cache(maxsize=1)
def _emoji_font():
    from PIL import ImageFont
    for folder in FONT_DIRS:
        root = Path(folder)
        for path in (root.rglob(EMOJI_FILE) if root.is_dir() else ()):
            try:
                return ImageFont.truetype(str(path), 109)   # единственный размер цветного Noto
            except OSError:
                continue
    return None


@lru_cache(maxsize=256)
def _emoji_tile(cluster, side):
    from PIL import Image, ImageDraw
    for attempt in (cluster, cluster[0]):
        tile = Image.new("RGBA", (600, 160))
        ImageDraw.Draw(tile).text((0, 0), attempt, font=_emoji_font(), embedded_color=True)
        box = tile.getbbox()
        if box and (box[2] - box[0] <= 200 or attempt != cluster):   # связка склеилась
            piece = tile.crop(box)
            piece.thumbnail((side, side), Image.LANCZOS)
            return piece
    return None


@lru_cache(maxsize=1)
def _draw_class():
    from PIL import ImageDraw

    class Draw(ImageDraw.ImageDraw):
        def __init__(self, image):
            super().__init__(image)
            self.target = image

        def textlength(self, text, font=None, **kw):
            if font is None:
                return super().textlength(text, font=font, **kw)
            return length(font, text)

        def _layout(self, xy, text, font, anchor):
            anchor = anchor or "la"
            parts = runs(text, font)
            total = length(font, text)
            ascent, descent = font.getmetrics()
            x = xy[0] - {"l": 0, "m": total / 2, "r": total}[anchor[0]]
            base = xy[1] + {"s": 0, "a": ascent, "m": (ascent - descent) / 2}.get(anchor[1], 0)
            return parts, x, base

        def textbbox(self, xy, text, font=None, anchor=None, **kw):
            if font is None or runs(text, font) == [(text, font)]:
                return super().textbbox(xy, text, font=font, anchor=anchor, **kw)
            parts, x, base = self._layout(xy, text, font, anchor)
            ascent, descent = font.getmetrics()
            pad = kw.get("stroke_width", 0)
            return (int(x) - pad, int(base - ascent) - pad,
                    int(x + length(font, text)) + 1 + pad, int(base + descent) + pad)

        def text(self, xy, text, fill=None, font=None, anchor=None, **kw):
            if font is None or runs(text, font) == [(text, font)]:     # обычный текст: как раньше
                return super().text(xy, text, fill=fill, font=font, anchor=anchor, **kw)
            parts, x, base = self._layout(xy, text, font, anchor)
            for part, used in parts:
                if used is None:
                    piece = _emoji_tile(part, int(font.size * 1.05))
                    if piece is not None:
                        pos = (int(x), int(base - font.size * 0.88))
                        if self.target.mode == "RGBA":
                            self.target.alpha_composite(piece, pos)
                        else:
                            self.target.paste(piece, pos, piece)
                    x += font.size * 1.15
                else:
                    super().text((x, base), part, fill=fill, font=used, anchor="ls", **kw)
                    x += used.getlength(part)

    return Draw


def draw_on(image):
    """ImageDraw, который понимает расширенные символы."""
    return _draw_class()(image)
