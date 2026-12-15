"""/погода город: погода картинкой с оформлением под погоду и время суток.

Данные: Open-Meteo.com (бесплатно, без ключа, нужна ссылка на источник; она есть внизу картинки).
На картинке: температура и «ощущается как», местное время и дата, восход и закат с дугой солнца,
прогноз на сегодня и два следующих дня.
"""
import asyncio
import datetime
import math
import random
import time

from telethon import events

from administration.bot_logging import get_logger
from fun_commands import chat_stats as cs

log = get_logger("weather")

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 600
HTTP_TIMEOUT = 12
_cache = {}                     # город -> (когда, данные)

DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
DAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]

# код погоды WMO -> (описание, категория картинки)
CODES = {
    0: ("Ясно", "clear"), 1: ("Почти ясно", "clear"), 2: ("Переменная облачность", "partly"),
    3: ("Пасмурно", "cloudy"), 45: ("Туман", "fog"), 48: ("Изморозь", "fog"),
    51: ("Слабая морось", "rain"), 53: ("Морось", "rain"), 55: ("Сильная морось", "rain"),
    56: ("Ледяная морось", "rain"), 57: ("Ледяная морось", "rain"),
    61: ("Небольшой дождь", "rain"), 63: ("Дождь", "rain"), 65: ("Сильный дождь", "rain"),
    66: ("Ледяной дождь", "rain"), 67: ("Ледяной дождь", "rain"),
    71: ("Небольшой снег", "snow"), 73: ("Снег", "snow"), 75: ("Сильный снег", "snow"),
    77: ("Снежная крупа", "snow"), 80: ("Небольшой ливень", "rain"), 81: ("Ливень", "rain"),
    82: ("Сильный ливень", "rain"), 85: ("Снегопад", "snow"), 86: ("Сильный снегопад", "snow"),
    95: ("Гроза", "thunder"), 96: ("Гроза с градом", "thunder"), 99: ("Гроза с градом", "thunder"),
}

# фон: категория -> (верх, низ) днём и ночью
THEMES = {
    "clear": ((40, 124, 224), (104, 178, 240)), "partly": ((58, 116, 200), (140, 184, 226)),
    "cloudy": ((92, 106, 128), (150, 164, 184)), "fog": ((116, 126, 138), (176, 184, 192)),
    "rain": ((52, 68, 98), (104, 124, 148)), "snow": ((104, 136, 172), (196, 216, 236)),
    "thunder": ((38, 34, 66), (86, 76, 116)),
}
NIGHT_THEMES = {
    "clear": ((8, 12, 38), (36, 38, 94)), "partly": ((14, 18, 48), (48, 54, 98)),
    "cloudy": ((22, 26, 38), (54, 60, 78)), "fog": ((34, 38, 46), (68, 74, 82)),
    "rain": ((12, 18, 32), (34, 46, 68)), "snow": ((26, 36, 62), (78, 94, 128)),
    "thunder": ((20, 18, 40), (50, 44, 76)),
}


def describe(code):
    return CODES.get(code, ("Без данных", "cloudy"))


def fmt_temp(t):
    if t is None:
        return "—"
    n = round(t)
    return "0°" if n == 0 else (f"+{n}°" if n > 0 else f"−{-n}°")


# ───────────────────────── данные ─────────────────────────

def _get_json(url, params):
    import requests
    r = requests.get(url, params=params, timeout=HTTP_TIMEOUT,
                     headers={"User-Agent": "chat-bot-weather/1.0"})
    r.raise_for_status()
    return r.json()


def fetch_weather(city, get_json=_get_json):
    """Возвращает словарь с погодой или None, если город не найден."""
    key = city.strip().lower()
    cached = _cache.get(key)
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return cached[1]
    geo = get_json(GEOCODE_URL, {"name": city, "count": 1, "language": "ru", "format": "json"})
    results = geo.get("results") or []
    if not results:
        return None
    place = results[0]
    data = get_json(FORECAST_URL, {
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
        "current": "temperature_2m,apparent_temperature,weather_code,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,"
                 "precipitation_probability_max",
        "forecast_days": 3,
    })
    result = parse_weather(place, data)
    _cache[key] = (time.time(), result)
    return result


def _dt(text):
    try:
        return datetime.datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def parse_weather(place, data, now_utc=None):
    cur, daily = data["current"], data["daily"]
    now_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
    local = now_utc.replace(tzinfo=None) + datetime.timedelta(seconds=data.get("utc_offset_seconds", 0))
    days = []
    for i in range(min(3, len(daily["time"]))):
        pick = lambda name: (daily.get(name) or [None] * 3)[i]
        days.append({"date": datetime.date.fromisoformat(daily["time"][i]), "code": pick("weather_code") or 0,
                     "max": pick("temperature_2m_max"), "min": pick("temperature_2m_min"),
                     "rain": pick("precipitation_probability_max"),
                     "sunrise": _dt(pick("sunrise")), "sunset": _dt(pick("sunset"))})
    region = ", ".join(x for x in (place.get("admin1"), place.get("country")) if x and x != place.get("name"))
    return {"city": place.get("name", "?"), "region": region, "local": local,
            "temp": cur.get("temperature_2m"), "feels": cur.get("apparent_temperature"),
            "code": cur.get("weather_code") or 0, "night": cur.get("is_day") == 0, "days": days}


# ───────────────────────── рисование ─────────────────────────

def _cloud(d, cx, cy, w, fill):
    """Облако из кругов и плоского основания; w ширина всего облака."""
    h = w * 0.55
    d.ellipse((cx - w * 0.30, cy - h * 0.55, cx + w * 0.12, cy + h * 0.2 + h * 0.0), fill=fill)
    d.ellipse((cx - w * 0.08, cy - h * 0.85, cx + w * 0.36, cy + h * 0.2), fill=fill)
    d.ellipse((cx - w * 0.5, cy - h * 0.2, cx - w * 0.1, cy + h * 0.35), fill=fill)
    d.ellipse((cx + w * 0.1, cy - h * 0.25, cx + w * 0.5, cy + h * 0.35), fill=fill)
    d.rounded_rectangle((cx - w * 0.36, cy - h * 0.1, cx + w * 0.36, cy + h * 0.35), radius=h * 0.25, fill=fill)


def _sun(d, cx, cy, r, glow=True):
    for i in range(12):
        a = math.radians(i * 30)
        d.line((cx + math.cos(a) * r * 1.35, cy + math.sin(a) * r * 1.35,
                cx + math.cos(a) * r * 1.75, cy + math.sin(a) * r * 1.75), fill=(255, 214, 90, 255),
               width=max(2, int(r * 0.14)))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 205, 70, 255))
    d.ellipse((cx - r * 0.78, cy - r * 0.78, cx + r * 0.78, cy + r * 0.78), fill=(255, 224, 110, 255))


def _moon(d, cx, cy, r):
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(244, 240, 214, 255))
    d.ellipse((cx - r * 0.35, cy - r * 1.15, cx + r * 1.55, cy + r * 0.85), fill=(0, 0, 0, 0))   # вырез: месяц
    d.ellipse((cx - r * 0.55, cy + r * 0.1, cx - r * 0.3, cy + r * 0.35), fill=(220, 214, 186, 255))


def _bolt(d, cx, cy, s):
    pts = [(0.10, -0.50), (-0.25, 0.08), (-0.02, 0.08), (-0.16, 0.55), (0.28, -0.12), (0.04, -0.12), (0.20, -0.50)]
    d.polygon([(cx + x * s, cy + y * s) for x, y in pts], fill=(255, 218, 70, 255))


def draw_icon(im, cx, cy, size, cat, night):
    """Иконка погоды, нарисованная кодом. size: сторона квадрата на итоговой картинке."""
    from PIL import Image, ImageDraw
    S = int(size * 2)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    c = S / 2
    white, grey, dark = (250, 252, 255, 255), (206, 214, 226, 255), (112, 120, 140, 255)
    body = {"cloudy": grey, "fog": grey, "rain": (196, 206, 222, 255), "snow": white, "thunder": dark,
            "partly": white}.get(cat, white)
    if cat == "clear":
        (_moon if night else _sun)(d, c, c, S * (0.26 if night else 0.2))
    elif cat == "partly":
        (_moon if night else _sun)(d, c - S * 0.16, c - S * 0.16, S * (0.17 if night else 0.13))
        _cloud(d, c + S * 0.05, c + S * 0.1, S * 0.78, body)
    else:
        _cloud(d, c, c - S * 0.08, S * 0.8, body)
    if cat == "rain":
        for i in range(5):
            x = c - S * 0.26 + i * S * 0.13
            d.line((x + S * 0.04, c + S * 0.2, x - S * 0.03, c + S * 0.36), fill=(92, 160, 255, 255), width=max(3, int(S * 0.028)))
    elif cat == "snow":
        for i, (dx, dy) in enumerate([(-0.24, 0.24), (0.0, 0.34), (0.24, 0.24), (-0.12, 0.42), (0.12, 0.44)]):
            r = S * 0.028
            d.ellipse((c + dx * S - r, c + dy * S - r, c + dx * S + r, c + dy * S + r), fill=(255, 255, 255, 255))
    elif cat == "thunder":
        _bolt(d, c, c + S * 0.3, S * 0.5)
    elif cat == "fog":
        for i in range(3):
            y = c + S * (0.2 + i * 0.1)
            d.rounded_rectangle((c - S * (0.34 - i * 0.04), y, c + S * (0.34 - i * 0.02), y + S * 0.04),
                                radius=S * 0.02, fill=(236, 240, 246, 255))
    layer = layer.resize((int(size), int(size)), Image.LANCZOS)
    im.alpha_composite(layer, (int(cx - size / 2), int(cy - size / 2)))


# ───────────────────────── постер-пейзаж ─────────────────────────

def _hm(dt):
    return f"{dt:%H:%M}" if dt else "—"


W_, H_ = 1080, 1600
HORIZON, ARC_AMP, ARC_X0, ARC_X1 = 800, 350, 110, 970

SKY_KEYS = [                    # (высота солнца, верх неба, низ неба)
    (-1.0, (5, 9, 32), (22, 26, 70)),
    (-0.45, (38, 28, 88), (168, 84, 120)),
    (0.0, (62, 86, 168), (255, 150, 84)),
    (0.3, (70, 132, 226), (236, 196, 160)),
    (1.0, (44, 126, 228), (150, 206, 250)),
]
MUTE = {"clear": (0.0, 0.0), "partly": (0.2, 0.03), "cloudy": (0.55, 0.1), "fog": (0.6, 0.0),
        "rain": (0.65, 0.22), "snow": (0.35, 0.0), "thunder": (0.7, 0.38)}


def _lerp(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def sky_colors(p, cat):
    """Цвета неба по высоте солнца p (−1 ночь … 1 полдень) и погоде."""
    p = max(-1.0, min(1.0, p))
    for (a, ta, ba), (b, tb, bb) in zip(SKY_KEYS, SKY_KEYS[1:]):
        if p <= b:
            t = (p - a) / (b - a)
            top, bottom = _lerp(ta, tb, t), _lerp(ba, bb, t)
            break
    grey, dark = MUTE[cat]
    out = []
    for c in (top, bottom):
        lum = int(c[0] * 0.3 + c[1] * 0.59 + c[2] * 0.11)
        out.append(_lerp(_lerp(c, (lum, lum, lum), grey), (0, 0, 0), dark))
    return out[0], out[1]


def sun_state(w):
    """(доля пути по небу 0..1, высота p, 'sun' или 'moon'). Ночью путь луны: закат → следующий восход."""
    loc, today = w["local"], w["days"][0]
    rise, sset = today["sunrise"], today["sunset"]
    day = datetime.timedelta(days=1)
    if not (rise and sset):
        return 0.5, (-1.0 if w["night"] else 1.0), ("moon" if w["night"] else "sun")
    if rise <= loc <= sset:
        frac = (loc - rise) / (sset - rise)
        return frac, math.sin(math.pi * frac), "sun"
    if loc < rise:
        prev = sset - day
        mins = (rise - loc).total_seconds() / 60
        frac = (loc - prev) / (rise - prev)
    else:
        nxt = (w["days"][1]["sunrise"] if len(w["days"]) > 1 else None) or rise + day
        mins = (loc - sset).total_seconds() / 60
        frac = (loc - sset) / (nxt - sset)
    return min(1.0, max(0.0, frac)), -min(1.0, mins / 50), "moon"


def _arc_xy(frac):
    return ARC_X0 + (ARC_X1 - ARC_X0) * frac, HORIZON - ARC_AMP * math.sin(math.pi * frac)


def _ridge(rnd, base, amp, width=W_, step=6):
    ph = [rnd.uniform(0, 6.28) for _ in range(3)]
    return [(x, base + amp * (0.5 * math.sin(x / 170 + ph[0]) + 0.3 * math.sin(x / 70 + ph[1])
                              + 0.2 * math.sin(x / 310 + ph[2]))) for x in range(0, width + step, step)]


def _ridge_y(pts, x):
    return pts[min(len(pts) - 1, max(0, int(x // 6)))][1]


def _pine(d, x, base, h, color, snow):
    w = h * 0.34
    d.rectangle((x - h * 0.025, base - h * 0.08, x + h * 0.025, base + 6), fill=color)
    for i in range(4):
        top = base - h * (0.12 + i * 0.22) - h * 0.34
        bot = base - h * (0.12 + i * 0.22) + h * 0.06
        half = w * (1 - i * 0.2) * 0.5
        d.polygon([(x, top), (x + half, bot), (x - half, bot)], fill=color)
        if snow:
            d.polygon([(x, top), (x + half * 0.55, top + (bot - top) * 0.5),
                       (x - half * 0.55, top + (bot - top) * 0.5)], fill=(246, 250, 255, 255))


def _soft_text(im, xy, text, font, fill=(255, 255, 255, 255), anchor="la", shadow=130):
    """Текст с мягкой тенью, чтобы читался на любом фоне."""
    from PIL import Image, ImageDraw, ImageFilter
    probe = ImageDraw.Draw(im)
    l, t, r, b = probe.textbbox(xy, text, font=font, anchor=anchor)
    pad = 24
    layer = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ox, oy = xy[0] - l + pad, xy[1] - t + pad
    ld.text((ox + 3, oy + 5), text, font=font, fill=(0, 0, 0, shadow), anchor=anchor)
    layer = layer.filter(ImageFilter.GaussianBlur(5))
    ImageDraw.Draw(layer).text((ox, oy), text, font=font, fill=fill, anchor=anchor)
    im.alpha_composite(layer, (int(l - pad), int(t - pad)))


def _pill(im, box, fill=(6, 12, 28, 110)):
    from PIL import Image, ImageDraw
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(box, radius=(box[3] - box[1]) / 2, fill=fill)
    im.alpha_composite(layer)


def _flag(im, cx, top, angle, day, label, date_text):
    """Флажок гирлянды с прогнозом одного дня; цвет по погоде дня."""
    from PIL import Image, ImageDraw
    fw, fh, notch = 292, 404, 56
    _txt, cat = describe(day["code"])
    c_top, c_bot = THEMES[cat]
    layer = Image.new("RGBA", (fw + 40, fh + 40), (0, 0, 0, 0))
    S = 3
    mask = Image.new("L", (fw * S, fh * S), 0)
    pts = [(0, 0), (fw, 0), (fw, fh), (fw / 2, fh - notch), (0, fh)]
    ImageDraw.Draw(mask).polygon([(x * S, y * S) for x, y in pts], fill=255)
    mask = mask.resize((fw, fh), Image.LANCZOS)
    body = cs._gradient(fw, fh, _lerp(c_top, (255, 255, 255), 0.12), _lerp(c_bot, (20, 30, 60), 0.15)).convert("RGBA")
    layer.paste(body, (20, 20), mask)
    d = ImageDraw.Draw(layer)
    d.line([(20, 20 + 5), (20 + fw, 20 + 5)], fill=(255, 255, 255, 90), width=3)
    cx0 = 20 + fw / 2
    cs._center(d, cx0, 20 + 20, label, cs._font(38, True), (255, 255, 255))
    cs._center(d, cx0, 20 + 66, date_text, cs._font(23), (235, 242, 255))
    draw_icon(layer, cx0, 20 + 150, 118, cat, False)
    d = ImageDraw.Draw(layer)
    desc, f = cs._fit(d, _txt, fw - 30, 24, 15)
    cs._center(d, cx0, 20 + 208, desc, f, (240, 246, 255))
    cs._center(d, cx0, 20 + 234, fmt_temp(day["max"]), cs._font(62, True), (255, 255, 255))
    low = fmt_temp(day["min"]) + (f"  ·  {day['rain']}% осадков" if day["rain"] is not None else "")
    low, f = cs._fit(d, low, fw - 36, 24, 14)
    cs._center(d, cx0, 20 + 308, low, f, (236, 242, 255))
    for x in (60, 20 + fw - 40):                     # прищепки
        d.rounded_rectangle((x, 8, x + 22, 46), radius=6, fill=(214, 168, 112, 255), outline=(140, 98, 56, 255), width=2)
    layer = layer.rotate(angle, resample=Image.BICUBIC, expand=True)
    im.alpha_composite(layer, (int(cx - layer.width / 2), int(top - 14)))


def render_weather(w):
    """Постер 1080 × 1600: небо по реальному времени, солнце или луна на своей дуге, холмы, город,
    огромная температура за хребтом и гирлянда флажков с прогнозом."""
    from PIL import Image, ImageDraw, ImageFilter
    W, H = W_, H_
    label, cat = describe(w["code"])
    frac, p, body = sun_state(w)
    night = p < 0
    rnd = random.Random(sum(map(ord, w["city"])) + w["local"].day)
    top_c, bot_c = sky_colors(p, cat)
    im = cs._gradient(W, 1000, top_c, bot_c).convert("RGBA")
    canvas = Image.new("RGBA", (W, H), _lerp(bot_c, (6, 10, 18), 0.8) + (255,))
    canvas.alpha_composite(im, (0, 0))
    im = canvas
    dark_p = (p < 0.15)

    def layer():
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # звёзды
    if p < 0.1 and cat in ("clear", "partly", "cloudy", "snow", "fog"):
        st = layer()
        sd = ImageDraw.Draw(st)
        amount = int(170 * min(1, (0.1 - p) / 0.6) * (0.4 if cat in ("cloudy", "fog") else 1))
        for _ in range(amount):
            x, y, r = rnd.randint(0, W), rnd.randint(0, 640), rnd.choice((1, 1, 2, 2, 3))
            sd.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 240, rnd.randint(110, 240)))
        for _ in range(7):
            x, y, r = rnd.randint(40, W - 40), rnd.randint(30, 520), rnd.randint(9, 15)
            sd.line((x - r, y, x + r, y), fill=(255, 255, 235, 200), width=2)
            sd.line((x, y - r, x, y + r), fill=(255, 255, 235, 200), width=2)
        im.alpha_composite(st)

    # сияние вокруг солнца или луны
    bx, by = _arc_xy(frac)
    if by < HORIZON + 40 and cat not in ("thunder",):
        gl = layer()
        gcol = (200, 214, 255, 70) if body == "moon" else _lerp((255, 120, 60), (255, 236, 170), min(1, max(0, p) * 2)) + (110,)
        rad = 210 if body == "moon" else 300
        ImageDraw.Draw(gl).ellipse((bx - rad, by - rad, bx + rad, by + rad), fill=gcol)
        im.alpha_composite(gl.filter(ImageFilter.GaussianBlur(60)))

    # пунктир дуги солнца
    ar = layer()
    ad = ImageDraw.Draw(ar)
    for i in range(0, 84):
        x, y = _arc_xy(i / 83)
        ad.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(255, 255, 255, 70))
    im.alpha_composite(ar)

    if cat not in ("thunder", "rain", "cloudy"):
        draw_icon(im, bx, by, 210, "clear", body == "moon")
    if cat in ("clear", "partly") and body == "sun":
        bd = ImageDraw.Draw(im)
        for k in range(4):                                        # птицы
            x, y = bx + rnd.randint(-330, 330), by + rnd.randint(-190, -40)
            for sgn in (-1, 1):
                bd.line((x, y, x + sgn * 14, y - 9, x + sgn * 28, y), fill=(24, 34, 56, 210), width=3)

    # облака
    counts = {"clear": 0, "partly": 4, "cloudy": 10, "fog": 3, "rain": 9, "snow": 6, "thunder": 9}[cat]
    cl = layer()
    cd = ImageDraw.Draw(cl)
    base_col = {"rain": (84, 94, 112), "thunder": (58, 52, 82), "cloudy": (176, 186, 202),
                "snow": (214, 224, 238)}.get(cat, (255, 255, 255))
    if dark_p:
        base_col = _lerp(base_col, (70, 80, 120), 0.6)
    for _ in range(counts):
        _cloud(cd, rnd.randint(-40, W + 40), rnd.randint(70, 560), rnd.randint(280, 600),
               base_col + (rnd.randint(120, 205),))
    im.alpha_composite(cl.filter(ImageFilter.GaussianBlur(2.5)))

    # молния
    if cat == "thunder":
        lg = layer()
        ld = ImageDraw.Draw(lg)
        x, y = rnd.randint(300, 800), 150
        pts = [(x, y)]
        while y < 700:
            x += rnd.randint(-70, 70)
            y += rnd.randint(50, 90)
            pts.append((x, y))
        ld.line(pts, fill=(255, 240, 160, 255), width=10)
        glow = lg.filter(ImageFilter.GaussianBlur(14))
        im.alpha_composite(glow)
        im.alpha_composite(glow)
        ld.line(pts, fill=(255, 255, 255, 255), width=4)
        im.alpha_composite(lg)
        fl = layer()
        ImageDraw.Draw(fl).rectangle((0, 0, W, 900), fill=(255, 255, 255, 22))
        im.alpha_composite(fl)

    # температура: огромные цифры, нижняя часть прячется за хребтом
    temp = fmt_temp(w["temp"])
    probe = ImageDraw.Draw(im)
    size = 400
    while size > 160 and probe.textlength(temp, font=cs._font(size, True)) > W - 100:
        size -= 10
    _soft_text(im, (52, 716), temp, cs._font(size, True), (255, 255, 255, 245), anchor="ls", shadow=190)

    # холмы, туман, город
    ground = _lerp(bot_c, (6, 12, 20), 0.82)
    if cat == "snow":
        ground = _lerp(ground, (206, 220, 236), 0.75 if not dark_p else 0.35)
    ridges = []
    for base, amp, k in ((700, 55, 0.35), (800, 48, 0.55), (965, 26, 0.84)):
        col = _lerp(bot_c, (8, 16, 26), k)
        if cat == "snow":
            col = _lerp(col, (216, 228, 242), 0.55 if not dark_p else 0.25)
        pts = _ridge(rnd, base, amp)
        ridges.append((pts, col))
    def hills(pts, col):
        hl = layer()
        ImageDraw.Draw(hl).polygon(pts + [(W, H), (0, H)], fill=col + (255,))
        im.alpha_composite(hl)
    def fog(y, a):
        fg = layer()
        fd = ImageDraw.Draw(fg)
        for _ in range(4):
            yy = y + rnd.randint(-40, 40)
            fd.rounded_rectangle((rnd.randint(-300, 100), yy, rnd.randint(800, 1400), yy + rnd.randint(50, 100)),
                                 radius=50, fill=(240, 244, 250, a))
        im.alpha_composite(fg.filter(ImageFilter.GaussianBlur(22)))
    hills(*ridges[0])
    fog(740, 110 if cat == "fog" else (36 if cat in ("rain", "thunder", "snow") else 0))
    hills(*ridges[1])
    fog(840, 130 if cat == "fog" else (28 if cat in ("rain", "thunder") else 0))

    town = layer()
    td = ImageDraw.Draw(town)
    tcol = _lerp(ridges[1][1], (4, 8, 14), 0.5)
    win_p = 0.55 if p < -0.2 else (0.3 if p < 0.15 else 0.0)
    x = 130
    tower_at = rnd.randint(520, 700)
    while x < 960:
        bw, bh = rnd.randint(34, 84), rnd.randint(38, 120)
        top = 906 - bh
        if abs(x - tower_at) < 50:
            bw, bh, top = 50, 190, 906 - 190
            td.polygon([(x, top - 55), (x + bw, top), (x, top)], fill=tcol + (255,))
            td.polygon([(x + bw / 2 - 25, top), (x + bw / 2, top - 78), (x + bw / 2 + 25, top)], fill=tcol + (255,))
        td.rectangle((x, top, x + bw, 910), fill=tcol + (255,))
        if rnd.random() < 0.5:
            td.polygon([(x - 4, top), (x + bw / 2, top - rnd.randint(18, 34)), (x + bw + 4, top)], fill=tcol + (255,))
        for wy in range(int(top) + 12, 892, 20):
            for wx in range(int(x) + 8, int(x + bw) - 10, 18):
                if rnd.random() < win_p:
                    td.rectangle((wx, wy, wx + 8, wy + 11), fill=(255, 208, 120, 255))
        x += bw + rnd.randint(4, 22)
    im.alpha_composite(town)
    hills(*ridges[2])

    # земля и ёлки по краям
    gl = layer()
    ImageDraw.Draw(gl).rectangle((0, 985, W, H), fill=ground + (255,))
    im.alpha_composite(gl)
    tr = layer()
    td = ImageDraw.Draw(tr)
    tree_col = _lerp(ground, (5, 22, 16), 0.55) if cat != "snow" else (24, 56, 48)
    for xx, hh in ((20, 300), (115, 210), (1060, 310), (965, 215), (-50, 200), (1130, 190)):
        _pine(td, xx, 1000 + (hh // 40), hh, tree_col, cat == "snow" or (w["temp"] is not None and w["temp"] < -1))
    im.alpha_composite(tr)

    # осадки поверх сцены
    pr = layer()
    pd = ImageDraw.Draw(pr)
    if cat in ("rain", "thunder"):
        for _ in range(260):
            x, y, n = rnd.randint(-60, W), rnd.randint(0, 1000), rnd.randint(34, 78)
            near = n > 58
            pd.line((x, y, x - n * 0.22, y + n), fill=(206, 224, 255, 110 if near else 55), width=3 if near else 2)
    if cat == "snow":
        for _ in range(190):
            x, y, r = rnd.randint(0, W), rnd.randint(0, 1000), rnd.choice((2, 3, 4, 5, 7))
            pd.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rnd.randint(110, 230)))
    im.alpha_composite(pr)
    if cat == "snow":
        big = layer()
        bd = ImageDraw.Draw(big)
        for _ in range(16):
            x, y, r = rnd.randint(0, W), rnd.randint(0, 1000), rnd.randint(10, 18)
            bd.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 150))
        im.alpha_composite(big.filter(ImageFilter.GaussianBlur(4)))

    # подписи: город, время, погода
    d = ImageDraw.Draw(im)
    t, f = cs._fit(d, w["city"], W - 110, 88, 44, True)
    _soft_text(im, (54, 50), t, f)
    if w["region"]:
        t, f = cs._fit(d, w["region"], W - 110, 32, 20)
        _soft_text(im, (58, 150), t, f, (240, 246, 255, 255))
    loc = w["local"]
    line = f"{DAYS[loc.weekday()]}, {loc.day} {MONTHS[loc.month - 1]}  ·  {loc:%H:%M}"
    t, f = cs._fit(d, line, W - 150, 38, 22, True)
    pw = d.textlength(t, font=f) + 56
    _pill(im, (54, 204, 54 + pw, 270))
    ImageDraw.Draw(im).text((54 + 28, 237), t, font=f, fill=(255, 255, 255), anchor="lm")
    t, f = cs._fit(d, label, W - 110, 60, 30, True)
    _soft_text(im, (56, 300), t, f)
    t, f = cs._fit(d, f"ощущается как {fmt_temp(w['feels'])}", W - 110, 36, 22)
    _soft_text(im, (58, 372), t, f, (238, 245, 255, 255))

    # восход и закат: таблички на холмах
    today = w["days"][0]
    for side, name, when in (("l", "восход", today["sunrise"]), ("r", "закат", today["sunset"])):
        txt = f"{name} {_hm(when)}"
        f = cs._font(34, True)
        tw = ImageDraw.Draw(im).textlength(txt, font=f)
        x0 = 54 if side == "l" else W - 54 - tw - 44
        _pill(im, (x0, 848, x0 + tw + 44, 908), fill=(4, 10, 24, 150))
        ImageDraw.Draw(im).text((x0 + 22, 878), txt, font=f, fill=(255, 226, 150), anchor="lm")

    # гирлянда флажков
    sx0, sx1, sy, sag = 20, W - 20, 1030, 70
    pts = [(sx0 + (sx1 - sx0) * t / 60, sy + sag * 4 * (t / 60) * (1 - t / 60)) for t in range(61)]
    sd = ImageDraw.Draw(im)
    sd.line(pts, fill=(236, 226, 204, 255), width=5)
    names = ["Сегодня", "Завтра", DAYS[w["days"][2]["date"].weekday()].capitalize()] if len(w["days"]) > 2 else \
        ["Сегодня", "Завтра"]
    for i, day in enumerate(w["days"][:3]):
        tpos = (0.17, 0.5, 0.83)[i]
        cx = sx0 + (sx1 - sx0) * tpos
        ty = sy + sag * 4 * tpos * (1 - tpos)
        slope = math.degrees(math.atan(sag * 4 * (1 - 2 * tpos) / (sx1 - sx0)))
        _flag(im, cx, ty + 4, -slope * 0.3 + (1.5, -1.5, 1.8)[i], day, names[i],
              f"{day['date'].day} {MONTHS[day['date'].month - 1]}")

    lum = ground[0] * 0.3 + ground[1] * 0.59 + ground[2] * 0.11
    ImageDraw.Draw(im).text((54, H - 50), "Погода: Open-Meteo.com", font=cs._font(24),
                            fill=(235, 241, 252) if lum < 140 else (30, 40, 60))
    return cs._to_png(im.convert("RGB"))


# ───────────────────────── команда ─────────────────────────

def register_weather(client):
    @client.on(events.NewMessage(pattern=r"(?i)^/погода(?:@\w+)?(?:\s+(.+?))?\s*$"))
    @cs.one_at_a_time
    async def weather_cmd(event):
        city = event.pattern_match.group(1)
        send = event.client.send_human_message
        if not city:
            await send(event.chat_id, "Напиши город: /погода Москва", reply_to=event.id)
            return
        try:
            loop = asyncio.get_running_loop()
            data = await loop.run_in_executor(None, fetch_weather, city)
            if data is None:
                await send(event.chat_id, "Не нашёл такой город.", reply_to=event.id)
                return
            png = await loop.run_in_executor(None, render_weather, data)
            await cs._send_png(event, png)
        except ImportError:
            await send(event.chat_id, "Для картинки нужен Pillow: pkg install python-pillow", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /погода %s", city, exc_info=True)
            await send(event.chat_id, "Погоду сейчас получить не вышло, попробуй позже.", reply_to=event.id)
