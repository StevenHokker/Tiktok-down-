"""Расширенные символы на картинках: эмодзи, фигурные буквы, иероглифы, значки.

Если в основном шрифте знака нет, он ищется в системных шрифтах. Если нет нигде, фигурная буква
заменяется обычной (𝓐 -> A), а совсем неизвестный знак пропускается (без «квадратиков»).
"""
import unicodedata
from functools import lru_cache
from pathlib import Path

FONT_DIRS = (
    str(Path(__file__).resolve().parents[1] / "fun_commands" / "fonts" / "symbols"),
    "/system/fonts",                                        # Android / Termux
    "/data/data/com.termux/files/usr/share/fonts",
    "/usr/share/fonts",
)
EMOJI_FILE = "NotoColorEmoji.ttf"
PREFERRED = ("DejaVuSans", "NotoSansMath", "NotoSansSymbols", "NotoSansCJK", "DroidSansFallback", "Roboto")
MAX_MARKS = 2                                               # защита от «zalgo»-ников
# из блока дингбатов эмодзи только эти; остальные (✿ ❀ ✦ ✧) рисуются обычным шрифтом
_EMOJI_DINGBATS = "✂✅✈✉✊✋✌✍✏✒✔✖✝✡✨✳✴❄❇❌❎❓❔❕❗❣❤➕➖➗➡➰➿"
_TEXT_SYMBOLS = "★☆♡♢♤♧♩♪♫♬☼☽☾"
_DECOR_MARKS = ((0x0300, 0x036F), (0x0483, 0x0489), (0x1AB0, 0x1AFF), (0x1DC0, 0x1DFF),
                (0x20D0, 0x20FF), (0xFE20, 0xFE2F))
_KEEP_FORMAT = ("\u200d",)
EMOJI_FILES = (EMOJI_FILE, "SamsungColorEmoji.ttf")

_pictures = {}          # знак или эмодзи -> (картинка, красить ли в цвет текста)
_custom_ids = {}        # id премиум-эмодзи -> знак-заместитель из частной области


def custom_char(document_id):
    return _custom_ids.get(document_id)


def add_custom(document_id, image, tint=False):
    char = _custom_ids.get(document_id) or chr(0xF0000 + len(_custom_ids))
    _pictures[char] = (image, tint)
    _custom_ids[document_id] = char
    return char


def add_emoji(token, image):
    _pictures[token] = (image, False)


def has_picture(token):
    return token in _pictures


LIBRARY = Path(__file__).resolve().parents[1] / "fun_commands" / "emoji_png"     # своя библиотека эмодзи бота


def _from_library(token):
    """Берёт картинку эмодзи из библиотеки, если она там есть."""
    if token in _pictures:
        return True
    path = LIBRARY / ("_".join(f"{ord(c):04x}" for c in token if c != "\ufe0f") + ".png")
    if not path.is_file():
        return False
    from PIL import Image
    try:
        _pictures[token] = (Image.open(path).convert("RGBA"), False)
    except OSError:
        return False
    return True

def is_emoji(ch):
    o = ord(ch)
    if 0x2700 <= o <= 0x27BF:
        return ch in _EMOJI_DINGBATS
    if ch in _TEXT_SYMBOLS:
        return False
    return (0x1F300 <= o <= 0x1FAFF or 0x1F1E6 <= o <= 0x1F1FF or 0x2600 <= o <= 0x27BF
            or 0x2B00 <= o <= 0x2BFF or o in (0x231A, 0x231B, 0x23F0, 0x23F3))


def tokens(text):
    """Неделимые куски строки: [(текст, это_эмодзи)]."""
    return list(_tokens(text or ""))                        # копия: вызывающие меняют список


@lru_cache(maxsize=8192)
def _tokens(text):
    text = unicodedata.normalize("NFC", text or "")
    out, i, n = [], 0, len(text)
    while i < n:
        ch, j = text[i], i + 1
        if ch >= "\U000F0000" and ch in _pictures:           # премиум-эмодзи
            out.append((ch, True))
        elif is_emoji(ch) or text[j:j + 1] == "\ufe0f" and ch not in "\n\t ":
            if 0x1F1E6 <= ord(ch) <= 0x1F1FF and j < n and 0x1F1E6 <= ord(text[j]) <= 0x1F1FF:
                j += 1
            while j < n:
                if text[j] in "\ufe0f\u20e3" or 0x1F3FB <= ord(text[j]) <= 0x1F3FF \
                        or 0xE0020 <= ord(text[j]) <= 0xE007F:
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
    return tuple(out)


def clean(text):
    """Убирает управляющие знаки (в том числе разворот текста) и нагромождения значков."""
    return "".join(t for t, _ in tokens(text)).strip()


def plain(text):
    """Текст для разбора, а не для показа: «м̷͢у̸х» -> «мух», «𝓐» -> «A». Буквы й и ё сохраняются."""
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(c for c in text if c != "\u034f"
                   and not any(a <= ord(c) <= b for a, b in _DECOR_MARKS))


def fix_command(message):
    """Чистит спецсимволы в самой команде («/с̷у̸д» -> «/суд»), аргументы не трогает."""
    text = getattr(message, "message", None)
    if not text or not text.startswith("/"):
        return
    word = text.split(maxsplit=1)[0]
    fixed = plain(word)
    if fixed == word or len(fixed.split()) != 1:
        return
    size = lambda s: len(s.encode("utf-16-le")) // 2        # так Telegram считает смещения
    shift = size(word) - size(fixed)
    for entity in getattr(message, "entities", None) or ():
        if entity.offset >= size(word):
            entity.offset -= shift
        elif entity.offset == 0:
            entity.length = size(fixed)
    message.message = fixed + text[len(word):]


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
    if token.isspace() or token == "\u200d" or all(_has(primary, c) for c in token):
        return token, None
    # буква и её значки должны рисоваться одним шрифтом, иначе вместо значков квадратики
    candidates = _font_files()
    if any(w in Path(primary).stem for w in ("Bold", "Black")):     # жирное имя остаётся жирным
        candidates = tuple(sorted(candidates, key=lambda p: Path(p).name != "DejaVuSans-Bold.ttf"))
    for path in candidates:
        if all(_has(path, c) for c in token):
            return token, path
    base, marks = token[0], token[1:]
    path = None if _has(primary, base) else _fallback(base)
    if path or _has(primary, base):
        return base + "".join(c for c in marks if _has(path or primary, c)), path
    normal = unicodedata.normalize("NFKC", token)
    if normal != token and all(_has(primary, c) for c in normal):
        return normal, None
    return "", None


def runs(text, font):
    """Куски одной строки с общим шрифтом: [(текст, шрифт или None для эмодзи)]."""
    primary = getattr(font, "path", None)
    if not isinstance(primary, str):
        return [(text, font)]
    out = []
    for token, emoji in tokens(text.replace("\n", " ")):
        if emoji and (_from_library(token) or _emoji_font() is not None):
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
        for path in (p for name in EMOJI_FILES if root.is_dir() for p in root.rglob(name)):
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
            scale = side / max(piece.size)                  # крупный текст: эмодзи растёт вместе с ним
            return piece.resize((max(1, round(piece.width * scale)), max(1, round(piece.height * scale))),
                                Image.LANCZOS)
    return None


def _picture_tile(key, side, fill):
    from PIL import Image
    image, tint = _pictures[key]
    scale = side / max(image.size)
    piece = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
    if tint and isinstance(fill, tuple):                    # одноцветные эмодзи красятся как текст
        colored = Image.new("RGBA", piece.size, fill[:3] + (255,))
        colored.putalpha(piece.getchannel("A"))
        return colored
    return piece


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
                    side = int(font.size * 1.05)
                    if part in _pictures:
                        piece = _picture_tile(part, side, fill)
                    else:
                        piece = _emoji_tile(part, side)
                    if piece is None:                       # совсем не рисуется: хотя бы значком
                        plain = _fallback(part[0])
                        if plain:
                            super().text((x, base), part[0], fill=fill,
                                         font=_load(plain, int(font.size)), anchor="ls")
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
