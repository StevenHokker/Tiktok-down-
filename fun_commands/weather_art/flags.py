"""Флаги стран для шапки: маленькие растровые наклейки (Pillow). Рисуются поверх SVG-слоя на этапе сборки."""
import math

INK = (14, 10, 26)
WHITE = (255, 255, 255)
K = 1


def _P(pts):
    return [(x * K, y * K) for x, y in pts]


def _P4(x0, y0, x1, y1):
    return (x0 * K, y0 * K, x1 * K, y1 * K)


_RED, _BLUE = (206, 17, 38), (0, 57, 166)
FLAGS = {
    "RU": ("h", [(WHITE, 1), ((0, 57, 166), 1), ((213, 43, 30), 1)]), "UA": ("h", [((0, 87, 183), 1), ((255, 215, 0), 1)]),
    "BY": ("h", [((200, 49, 62), 2), ((0, 135, 81), 1)]), "DE": ("h", [((0, 0, 0), 1), ((221, 0, 0), 1), ((255, 206, 0), 1)]),
    "FR": ("v", [((0, 85, 164), 1), (WHITE, 1), ((239, 65, 53), 1)]), "IT": ("v", [((0, 146, 70), 1), (WHITE, 1), ((206, 43, 55), 1)]),
    "NL": ("h", [((174, 28, 40), 1), (WHITE, 1), ((33, 70, 139), 1)]), "PL": ("h", [(WHITE, 1), ((220, 20, 60), 1)]),
    "AT": ("h", [((237, 41, 57), 1), (WHITE, 1), ((237, 41, 57), 1)]), "HU": ("h", [((205, 42, 62), 1), (WHITE, 1), ((67, 111, 77), 1)]),
    "BG": ("h", [(WHITE, 1), ((0, 150, 110), 1), ((214, 38, 18), 1)]), "RO": ("v", [((0, 43, 127), 1), ((252, 209, 22), 1), ((206, 17, 38), 1)]),
    "LT": ("h", [((253, 185, 19), 1), ((0, 106, 68), 1), ((193, 39, 45), 1)]), "LV": ("h", [((158, 48, 57), 2), (WHITE, 1), ((158, 48, 57), 2)]),
    "EE": ("h", [((0, 114, 206), 1), ((0, 0, 0), 1), (WHITE, 1)]), "IE": ("v", [((22, 155, 98), 1), (WHITE, 1), ((255, 136, 62), 1)]),
    "BE": ("v", [((0, 0, 0), 1), ((253, 218, 36), 1), ((239, 51, 64), 1)]), "ES": ("h", [((170, 21, 27), 1), ((241, 191, 0), 2), ((170, 21, 27), 1)]),
    "PT": ("v", [((0, 102, 0), 2), ((255, 0, 0), 3)]), "AM": ("h", [((217, 0, 18), 1), ((0, 51, 160), 1), ((242, 168, 0), 1)]),
    "MD": ("v", [((0, 43, 127), 1), ((252, 209, 22), 1), ((204, 9, 47), 1)]), "RS": ("h", [((198, 54, 60), 1), ((12, 64, 118), 1), (WHITE, 1)]),
    "LU": ("h", [((237, 41, 57), 1), (WHITE, 1), ((0, 163, 224), 1)]),
    "SE": ("cross", (0, 106, 167), (254, 204, 0), None), "FI": ("cross", WHITE, (0, 47, 108), None),
    "DK": ("cross", (200, 16, 46), WHITE, None), "NO": ("cross", (186, 12, 47), WHITE, (0, 32, 91)),
    "GB": ("gb",), "US": ("us",), "JP": ("jp",), "CN": ("cn",), "TR": ("tr",), "IN": ("in",), "BR": ("br",),
    "KZ": ("kz",), "CZ": ("cz",), "CA": ("ca",), "CH": ("ch",),
}


def _star_pts(cx, cy, r, n=5, inner=0.4):
    return [(cx + math.cos(math.pi * i / n - math.pi / 2) * r * (1 if i % 2 == 0 else inner),
             cy + math.sin(math.pi * i / n - math.pi / 2) * r * (1 if i % 2 == 0 else inner)) for i in range(n * 2)]


def _paint_flag(d, spec, w, h):
    """Рисует флаг в прямоугольнике w × h (координаты «на картинке»)."""
    def R(x0, y0, x1, y1, fill):
        d.rectangle((round(x0 * K), round(y0 * K), round(x1 * K) - 1, round(y1 * K) - 1), fill=fill)

    def C(cx, cy, r, fill):
        d.ellipse(_P4(cx - r, cy - r, cx + r, cy + r), fill=fill)
    kind = spec[0]
    if kind in ("h", "v"):
        total, pos = sum(wt for _, wt in spec[1]), 0
        for col, wt in spec[1]:
            a, b = pos / total, (pos + wt) / total
            R(0, h * a, w, h * b, col) if kind == "h" else R(w * a, 0, w * b, h, col)
            pos += wt
    elif kind == "cross":
        _, field, cr, inner = spec
        R(0, 0, w, h, field)
        for t, col in ((h * (0.3 if inner else 0.2), cr), (h * 0.15, inner)):
            if col:
                R(0, h / 2 - t / 2, w, h / 2 + t / 2, col)
                R(w * 0.36 - t / 2, 0, w * 0.36 + t / 2, h, col)
    elif kind == "gb":
        R(0, 0, w, h, (1, 33, 105))
        for width, col in ((h * 0.26, WHITE), (h * 0.1, (200, 16, 46))):
            for pts in (((0, 0), (w, h)), ((0, h), (w, 0))):
                d.line(_P(pts), fill=col, width=int(width * K))
        R(w / 2 - h * 0.16, 0, w / 2 + h * 0.16, h, WHITE)
        R(0, h / 2 - h * 0.16, w, h / 2 + h * 0.16, WHITE)
        R(w / 2 - h * 0.09, 0, w / 2 + h * 0.09, h, (200, 16, 46))
        R(0, h / 2 - h * 0.09, w, h / 2 + h * 0.09, (200, 16, 46))
    elif kind == "us":
        for i in range(13):
            R(0, h * i / 13, w, h * (i + 1) / 13, (190, 30, 45) if i % 2 == 0 else WHITE)
        R(0, 0, w * 0.42, h * 7 / 13, (60, 59, 110))
        for i in range(3):
            for j in range(4):
                C(w * (0.06 + j * 0.095), h * (0.12 + i * 0.14), h * 0.028, WHITE)
    elif kind == "jp":
        R(0, 0, w, h, WHITE)
        C(w / 2, h / 2, h * 0.3, (188, 0, 45))
    elif kind == "cn":
        R(0, 0, w, h, (222, 41, 16))
        d.polygon(_P(_star_pts(w * 0.22, h * 0.32, h * 0.22)), fill=(255, 222, 0))
    elif kind == "tr":
        R(0, 0, w, h, (227, 10, 23))
        C(w * 0.4, h / 2, h * 0.26, WHITE)
        C(w * 0.46, h / 2, h * 0.21, (227, 10, 23))
        d.polygon(_P(_star_pts(w * 0.62, h / 2, h * 0.11)), fill=WHITE)
    elif kind == "in":
        for i, col in enumerate(((255, 153, 51), WHITE, (19, 136, 8))):
            R(0, h * i / 3, w, h * (i + 1) / 3, col)
        d.ellipse(_P4(w / 2 - h * 0.14, h / 2 - h * 0.14, w / 2 + h * 0.14, h / 2 + h * 0.14), outline=(0, 0, 128), width=2 * K)
    elif kind == "br":
        R(0, 0, w, h, (0, 155, 58))
        d.polygon(_P([(w * 0.5, h * 0.1), (w * 0.9, h * 0.5), (w * 0.5, h * 0.9), (w * 0.1, h * 0.5)]), fill=(254, 223, 0))
        C(w / 2, h / 2, h * 0.22, (0, 39, 118))
    elif kind == "kz":
        R(0, 0, w, h, (0, 175, 202))
        C(w / 2, h / 2, h * 0.22, (255, 199, 44))
    elif kind == "cz":
        R(0, 0, w, h / 2, WHITE)
        R(0, h / 2, w, h, (215, 20, 26))
        d.polygon(_P([(0, 0), (w * 0.45, h / 2), (0, h)]), fill=(17, 69, 126))
    elif kind == "ca":
        R(0, 0, w, h, (216, 6, 33))
        R(w * 0.25, 0, w * 0.75, h, WHITE)
        d.polygon(_P(_star_pts(w / 2, h / 2, h * 0.3, 8, 0.55)), fill=(216, 6, 33))
    elif kind == "ch":
        R(0, 0, w, h, (218, 41, 28))
        R(w / 2 - h * 0.1, h * 0.19, w / 2 + h * 0.1, h * 0.81, WHITE)
        R(w / 2 - h * 0.31, h / 2 - h * 0.1, w / 2 + h * 0.31, h / 2 + h * 0.1, WHITE)


def flag_sprite(cc, w=60, h=40):
    """Флаг страны в наклейке с обводкой и жёсткой тенью. Неизвестную страну обозначает код буквами."""
    from PIL import Image, ImageDraw
    o = 4
    L = Image.new("RGBA", (int((w + 2 * o + 10) * K), int((h + 2 * o + 10) * K)), INK + (0,))
    d = ImageDraw.Draw(L)
    d.rectangle(_P4(8, 8, 8 + w + 2 * o, 8 + h + 2 * o), fill=INK)
    d.rectangle(_P4(0, 0, w + 2 * o, h + 2 * o), fill=INK)
    img = Image.new("RGB", (int(w * K), int(h * K)), (88, 96, 128))
    spec = FLAGS.get(cc)
    if spec:
        _paint_flag(ImageDraw.Draw(img), spec, w, h)
    L.paste(img, (int(o * K), int(o * K)))
    d = ImageDraw.Draw(L)
    if not spec:
        from fun_commands.stats import chat_stats as cs
        d.text((o + w / 2, o + h / 2), (cc or "?")[:3], font=cs._font(22, True), fill=WHITE, anchor="mm")
    return L
