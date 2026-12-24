"""Военная карточка «диванного штаба»: камуфляж, карта, трафарет и печати. Фото не изменяется."""
import io
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from fun_commands.tamagotchi import gfx

W, H = 900, 1200
PHOTO = Path(__file__).parents[1] / "tamagotchi" / "assets" / "girkin" / "adult_healthy.png"
OLIVE, DARK, PAPER, INK = (78, 86, 52), (30, 34, 24), (214, 201, 160), (38, 36, 28)
RED, AMBER, SAND = (160, 44, 34), (214, 158, 52), (196, 180, 132)
TITLES = {None: "ОБСТАНОВКА", "feed": "ПАЁК ДОСТАВЛЕН", "pet": "ИНТЕРВЬЮ", "play": "РЕКОНСТРУКЦИЯ"}


def _camo(rnd):
    img = Image.new("RGB", (W, H), OLIVE)
    d = ImageDraw.Draw(img)
    for color in ((55, 63, 38), (112, 104, 68), DARK, (139, 130, 88)):
        for _ in range(55):
            x, y = rnd.randrange(W), rnd.randrange(H)
            for _ in range(5):
                x, y = x + rnd.randint(-35, 35), y + rnd.randint(-22, 22)
                rx, ry = rnd.randint(18, 55), rnd.randint(10, 32)
                d.ellipse((x - rx, y - ry, x + rx, y + ry), fill=color)
    return img.filter(ImageFilter.ModeFilter(5))


def _map(rnd):
    """Выдуманная штабная карта: сетка, горизонтали и стрелки в никуда."""
    img = Image.new("RGB", (820, 610), PAPER)
    d = ImageDraw.Draw(img)
    for cx, cy in ((110, 120), (700, 180), (650, 520)):
        for r in range(30, 170, 26):
            d.ellipse((cx - r * 1.4, cy - r, cx + r * 1.4, cy + r), outline=(168, 140, 96), width=2)
    for x in range(0, 820, 82):
        d.line((x, 0, x, 610), fill=(150, 140, 108))
    for y in range(0, 610, 76):
        d.line((0, y, 820, y), fill=(150, 140, 108))
    for pts, color in (([(40, 520), (90, 400), (190, 330)], RED), ([(790, 420), (720, 330), (640, 300)], (44, 76, 130))):
        d.line(pts, fill=color, width=12, joint="curve")
        (ax, ay), (bx, by) = pts[-2], pts[-1]
        k = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
        ux, uy = (bx - ax) / k, (by - ay) / k
        d.polygon([(bx + ux * 34, by + uy * 34), (bx - uy * 22, by + ux * 22), (bx + uy * 22, by - ux * 22)], fill=color)
    for x, y, label in ((60, 60, "ДИВАН"), (640, 70, "КУХНЯ"), (660, 540, "ОБОЗ")):
        d.rectangle((x, y, x + 110, y + 38), fill=PAPER, outline=INK, width=3)
        d.text((x + 55, y + 19), label, font=gfx.font(22), fill=INK, anchor="mm")
    return img


def _stamp(img, text, xy, angle, size):
    f = gfx.font(size)
    w = int(f.getlength(text)) + 36
    st = Image.new("RGBA", (w, size + 30))
    d = ImageDraw.Draw(st)
    d.rectangle((2, 2, w - 3, size + 27), outline=RED + (230,), width=5)
    d.text((w // 2, (size + 30) // 2), text, font=f, fill=RED + (230,), anchor="mm")
    st = st.rotate(angle, resample=Image.BICUBIC, expand=True)
    img.paste(st, (xy[0] - st.width // 2, xy[1] - st.height // 2), st)


def draw(food, mood, bond, rank, next_need, action=None):
    """PNG-байты готовой карточки."""
    rnd = random.Random(2015)
    img = _camo(rnd)
    d = ImageDraw.Draw(img)

    # шапка
    d.rectangle((40, 34, 860, 150), fill=DARK, outline=SAND, width=4)
    d.text((450, 76), "ГИРКИН · 2015", font=gfx.font(58), fill=SAND, anchor="mm")
    d.text((450, 125), "ДИВАННЫЙ ШТАБ · " + TITLES[action], font=gfx.font(26), fill=AMBER, anchor="mm")

    # карта и фото поверх неё
    img.paste(_map(rnd), (40, 170))
    d.rectangle((40, 170, 860, 780), outline=DARK, width=8)
    photo = Image.open(PHOTO).convert("RGBA")
    photo.thumbnail((600, 500), Image.LANCZOS)
    img.paste(photo, (450 - photo.width // 2, 776 - photo.height), photo)
    d.text((848, 766), "пародия", font=gfx.font(16), fill=INK, anchor="rs")
    _stamp(img, "СОВ. СЕКРЕТНО", (450, 225), -5, 30)

    # приборная панель
    d.rectangle((40, 800, 860, 1052), fill=(52, 58, 36), outline=SAND, width=4)
    rows = (("ПАЁК", food / 100, f"{int(food)}/100", AMBER),
            ("БОЕВОЙ ДУХ", mood / 100, f"{int(mood)}/100", (188, 72, 52)),
            ("АВТОРИТЕТ", bond / next_need, f"{bond}/{next_need}", (146, 168, 92)))
    for i, (label, share, value, color) in enumerate(rows):
        y = 840 + i * 56
        d.text((66, y), label, font=gfx.font(26), fill=SAND, anchor="lm")
        for n in range(20):
            x = 270 + n * 21
            d.rectangle((x, y - 16, x + 16, y + 16), fill=color if n < round(min(1, share) * 20) else DARK)
        d.text((834, y), value, font=gfx.font(28), fill=PAPER, anchor="rm")
    d.text((450, 1020), "ЗВАНИЕ: " + rank.upper(), font=gfx.font(26), fill=AMBER, anchor="mm")

    # команды
    for i, (label, key) in enumerate((("ПАЁК", "feed"), ("ИНТЕРВЬЮ", "pet"), ("МАНЁВРЫ", "play"))):
        x = 40 + i * 280
        active = key == action
        d.rectangle((x, 1076, x + 260, 1160), fill=AMBER if active else DARK, outline=SAND, width=4)
        d.text((x + 130, 1118), label, font=gfx.font(30), fill=DARK if active else SAND, anchor="mm")

    out = io.BytesIO()
    img.save(out, "PNG", compress_level=3)
    return out.getvalue()
