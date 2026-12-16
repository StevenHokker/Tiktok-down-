"""/погода город: погода мультяшным постером-стикером, под погоду и время суток.

Данные: Open-Meteo.com (бесплатно, без ключа, нужна ссылка на источник; она есть внизу картинки).
На картинке: герой погоды с лицом и фразой, огромная температура, «ощущается как», местное время и дата,
восход и закат с дугой, прогноз на сегодня и два следующих дня карточками-наклейками.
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


# ───────────────────────── мультяшная картинка ─────────────────────────
# Стиль «стикер-комикс»: плоские яркие цвета, толстая тёмная обводка, жёсткие тени, полутоновые точки.
# У каждой погоды свой суровый герой: солнце в очках, спящая луна, хмурая тучка, злая грозовая и так далее.
# Рисуем в удвоенном размере и сжимаем: так линии получаются гладкими.

K = 2
W_, H_ = 1080, 1600
INK = (14, 10, 26)
WHITE = (255, 255, 255)
PM = 20                                   # поле вокруг наклейки под обводку и жёсткую тень

DAY_SKY = {
    "clear": ((48, 168, 255), (150, 226, 255)), "partly": ((70, 158, 242), (170, 216, 252)),
    "cloudy": ((122, 142, 178), (196, 208, 228)), "fog": ((152, 166, 182), (218, 224, 230)),
    "rain": ((70, 92, 152), (132, 162, 208)), "snow": ((118, 170, 228), (222, 236, 252)),
    "thunder": ((64, 44, 112), (126, 88, 168)),
}
NIGHT_SKY = {
    "clear": ((22, 16, 90), (84, 54, 164)), "partly": ((26, 22, 94), (88, 66, 158)),
    "cloudy": ((38, 40, 88), (88, 94, 144)), "fog": ((52, 56, 92), (112, 116, 152)),
    "rain": ((24, 32, 82), (64, 86, 142)), "snow": ((40, 52, 112), (112, 132, 192)),
    "thunder": ((30, 16, 68), (86, 44, 120)),
}
ACCENT = {"clear": (255, 92, 150), "partly": (255, 120, 90), "cloudy": (255, 160, 60), "fog": (255, 150, 90),
          "rain": (255, 214, 70), "snow": (255, 100, 160), "thunder": (255, 226, 60)}
NIGHT_ACCENT = {"clear": (80, 230, 200), "partly": (80, 230, 200), "snow": (80, 230, 200)}

CLOUD_COL = {                             # заливка, тень, блик
    "partly": ((252, 253, 255), (188, 206, 238), (255, 255, 255)),
    "cloudy": ((208, 216, 234), (150, 164, 196), (236, 240, 250)),
    "fog": ((226, 232, 240), (172, 182, 200), (250, 252, 255)),
    "rain": ((160, 178, 212), (108, 128, 176), (204, 216, 240)),
    "snow": ((240, 247, 255), (176, 200, 232), (255, 255, 255)),
    "thunder": ((122, 102, 170), (78, 62, 124), (160, 142, 206)),
}

def _lerp(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def temp_color(t):
    """Цвет цифр температуры: от ледяного к раскалённому."""
    if t is None or t < 5:
        return (200, 240, 255)
    if t < 20:
        return (255, 236, 90)
    return (255, 176, 60) if t < 28 else (255, 112, 72)


def sky_colors(p, cat):
    """Цвета неба по высоте солнца p (−1 ночь … 1 полдень) и погоде; на закате и рассвете небо розовеет."""
    day = _smooth((p + 0.45) / 0.8)
    top = _lerp(NIGHT_SKY[cat][0], DAY_SKY[cat][0], day)
    bot = _lerp(NIGHT_SKY[cat][1], DAY_SKY[cat][1], day)
    dusk = max(0.0, 1 - abs(p) / 0.45) * (0.45 if cat in ("rain", "thunder", "cloudy", "fog") else 0.85)
    top, bot = _lerp(top, (170, 72, 150), dusk * 0.8), _lerp(bot, (255, 150, 70), dusk)
    return _lerp(top, (10, 8, 26), 0.2), _lerp(bot, (10, 8, 26), 0.12)


def _ground(p, cat):
    """Три слоя холмов: дальний, средний, передний."""
    if cat == "snow":
        d, n = ((236, 246, 255), (212, 230, 248), (188, 212, 240)), ((130, 150, 210), (104, 124, 190), (84, 100, 168))
    else:
        d, n = ((126, 214, 120), (78, 184, 104), (52, 150, 88)), ((52, 78, 140), (40, 60, 118), (30, 44, 96))
        if cat in ("rain", "thunder", "cloudy", "fog"):
            d = tuple(_lerp(c, (96, 126, 136), 0.28) for c in d)
    k = _smooth((p + 0.4) / 0.7)
    return tuple(_lerp(_lerp(a, b, k), (8, 10, 20), 0.14) for a, b in zip(n, d))


def _hm(dt):
    return f"{dt:%H:%M}" if dt else "—"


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


def _ridge(rnd, base, amp, width=W_, step=6):
    ph = [rnd.uniform(0, 6.28) for _ in range(3)]
    return [(x, base + amp * (0.62 * math.sin(x / 190 + ph[0]) + 0.38 * math.sin(x / 330 + ph[2])))
            for x in range(0, width + step, step)]


def _ridge_y(pts, x):
    return pts[min(len(pts) - 1, max(0, int(x // 6)))][1]


# ───────────── мелкие инструменты ─────────────

def _P(pts):
    return [(x * K, y * K) for x, y in pts]


def _P4(x0, y0, x1, y1):
    return (x0 * K, y0 * K, x1 * K, y1 * K)


_DIRS = [(math.cos(i * math.pi / 16), math.sin(i * math.pi / 16)) for i in range(32)]


def _grow(mask, r):
    """Раздувает маску на r пикселей: из неё получается обводка."""
    from PIL import ImageChops
    r = max(1, int(round(r)))
    out = mask
    for dx, dy in _DIRS:
        out = ImageChops.lighter(out, ImageChops.offset(mask, round(dx * r), round(dy * r)))
    return out


def _blit(dest, layer, x, y):
    """Кладёт слой с прозрачностью на RGB или RGBA; края за пределами холста обрезает."""
    x, y = int(x), int(y)
    if dest.mode == "RGB":
        dest.paste(layer, (x, y), layer)
        return
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dest.width, x + layer.width), min(dest.height, y + layer.height)
    if x1 <= x0 or y1 <= y0:
        return
    base = dest.crop((x0, y0, x1, y1))
    base.alpha_composite(layer.crop((x0 - x, y0 - y, x1 - x, y1 - y)))
    dest.paste(base, (x0, y0))


def _place(dest, layer, cx, cy, angle=0):
    """Ставит слой центром в (cx, cy) (координаты «на картинке 1080×1600»), при желании повернув."""
    from PIL import Image
    if angle:
        layer = layer.rotate(angle, resample=Image.BICUBIC, expand=True)
    _blit(dest, layer, cx * K - layer.width / 2, cy * K - layer.height / 2)


_probe = []


def _tw(s, size, stroke=0):
    from PIL import Image, ImageDraw
    if not _probe:
        _probe.append(ImageDraw.Draw(Image.new("L", (1, 1))))
    return _probe[0].textlength(s, font=cs._font(int(size * K), True)) / K + 2 * stroke


def _fit_size(s, max_w, size, min_size, stroke=0):
    while size > min_size and _tw(s, size, stroke) > max_w:
        size -= 2
    return size


def _wrap(s, max_w, size, stroke=0):
    lines, cur = [], ""
    for word in s.split():
        t = f"{cur} {word}".strip()
        if cur and _tw(t, size, stroke) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = t
    return lines + [cur] if cur else lines


def _text(dest, x, y, s, size, fill=WHITE, stroke=7, depth=0, angle=0):
    """Жирный текст с тёмной обводкой и (по желанию) глубокой тенью-выдавкой. (x, y) — центр текста."""
    from PIL import Image, ImageDraw
    f = cs._font(int(size * K), True)
    sw, dp = int(stroke * K), int(depth * K)
    l, t, r, b = _probe_box(s, f, sw)
    pad = sw + 6
    bw, bh = r - l + 2 * pad, b - t + 2 * pad
    layer = Image.new("RGBA", (bw + dp, bh + dp), INK + (0,))
    ax, ay = pad - l, pad - t
    if dp:
        mask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask).text((ax, ay), s, font=f, fill=255, stroke_width=sw, stroke_fill=255, anchor="mm")
        for i in range(dp, 0, -1):
            layer.paste(INK + (255,), (i, i), mask)
    ImageDraw.Draw(layer).text((ax, ay), s, font=f, fill=fill, stroke_width=sw, stroke_fill=INK, anchor="mm")
    if angle:
        a = math.radians(angle)
        vx, vy = ax - layer.width / 2, ay - layer.height / 2
        layer = layer.rotate(angle, resample=Image.BICUBIC, expand=True)
        ax = layer.width / 2 + vx * math.cos(a) + vy * math.sin(a)
        ay = layer.height / 2 - vx * math.sin(a) + vy * math.cos(a)
    _blit(dest, layer, x * K - ax, y * K - ay)


def _probe_box(s, f, sw):
    from PIL import Image, ImageDraw
    if not _probe:
        _probe.append(ImageDraw.Draw(Image.new("L", (1, 1))))
    return _probe[0].textbbox((0, 0), s, font=f, anchor="mm", stroke_width=sw)


def _panel(w, h, fill, r=8, o=7, shadow=(12, 14)):
    """Наклейка: цветная заливка, толстая обводка и жёсткая тень. Центр: (PM + w/2, PM + h/2)."""
    from PIL import Image, ImageDraw
    layer = Image.new("RGBA", (int((w + 2 * PM) * K), int((h + 2 * PM) * K)), INK + (0,))
    d = ImageDraw.Draw(layer)
    sx, sy = shadow
    d.rounded_rectangle(_P4(PM + sx, PM + sy, PM + w + sx, PM + h + sy), radius=r * K, fill=INK)
    d.rounded_rectangle(_P4(PM, PM, PM + w, PM + h), radius=r * K, fill=INK)
    d.rounded_rectangle(_P4(PM + o, PM + o, PM + w - o, PM + h - o), radius=max(2, r - o) * K, fill=fill)
    return layer


def _halftone(im, color, x0, x1, y0, y1, step, rmax, alpha, grow_down=True):
    """Полутоновые точки: размер растёт сверху вниз (или наоборот)."""
    from PIL import Image, ImageDraw
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    y, row, a = y0, 0, int(255 * alpha)
    while y <= y1:
        t = (y - y0) / max(1, y1 - y0)
        r = rmax * (t if grow_down else 1 - t)
        if r > 1.2:
            x = x0 - (step / 2 if row % 2 else 0)
            while x <= x1:
                d.ellipse(((x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K), fill=a)
                x += step
        y += step * 0.866
        row += 1
    im.paste(color, (0, 0), m)


def _poly_ink(d, pts, fill, w):
    """Многоугольник с ровной обводкой: заливка и замкнутая линия с круглыми стыками."""
    d.polygon(pts, fill=fill)
    if w:
        d.line(list(pts) + [pts[0], pts[1]], fill=INK, width=int(w), joint="curve")


def _drop(d, cx, cy, r, fill=(96, 184, 255), ow=3):
    """Капля с обводкой и бликом; координаты в пикселях холста."""
    pts = [(cx, cy - r * 2.0)] + [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
                                  for a in range(-20, 201, 20)]
    _poly_ink(d, pts, fill, ow)
    g = r * 0.22
    d.ellipse((cx - r * 0.45 - g, cy + r * 0.05 - g, cx - r * 0.45 + g, cy + r * 0.05 + g), fill=WHITE)


def _flake(d, cx, cy, r, ow=3):
    for width, col in ((ow * 2.6, INK), (ow * 1.0, WHITE)):
        for i in range(3):
            a = math.radians(i * 60 + 15)
            d.line((cx - r * math.cos(a), cy - r * math.sin(a), cx + r * math.cos(a), cy + r * math.sin(a)),
                   fill=col, width=int(width))
    d.ellipse((cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2), fill=WHITE)


def _spark(d, cx, cy, r, fill, ow=3):
    pts = [(0, -1), (0.24, -0.24), (1, 0), (0.24, 0.24), (0, 1), (-0.24, 0.24), (-1, 0), (-0.24, -0.24)]
    _poly_ink(d, [(cx + x * r, cy + y * r) for x, y in pts], fill, ow)


def _rivets(d, x0, y0, x1, y1, inset):
    """Четыре заклёпки по углам рамки (координаты «на картинке»)."""
    for x, y in ((x0 + inset, y0 + inset), (x1 - inset, y0 + inset), (x0 + inset, y1 - inset), (x1 - inset, y1 - inset)):
        d.ellipse(_P4(x - 4.5, y - 4.5, x + 4.5, y + 4.5), fill=(176, 182, 198), outline=INK, width=2 * K)


def _hazard(im, y0, y1):
    """Предупреждающая лента: жёлто-чёрные полосы."""
    from PIL import Image, ImageDraw
    hgt = y1 - y0
    band = Image.new("RGB", (W_ * K, hgt * K), (255, 204, 0))
    d = ImageDraw.Draw(band)
    for x in range(-hgt, W_ + hgt, 44):
        d.polygon(_P([(x, hgt), (x + 22, hgt), (x + 22 + hgt, 0), (x + hgt, 0)]), fill=INK)
    im.paste(band, (0, y0 * K))
    d = ImageDraw.Draw(im)
    d.line(_P([(0, y0), (W_, y0)]), fill=INK, width=5 * K)
    d.line(_P([(0, y1), (W_, y1)]), fill=INK, width=5 * K)


def _grunge(im, rnd):
    """Зернистость и царапины поверх всего: лёгкая «печатная» грязь."""
    from PIL import Image, ImageDraw
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    for _ in range(700):
        x, y, r = rnd.randint(0, W_), rnd.randint(0, H_), rnd.choice((1, 1, 2, 3))
        d.ellipse(_P4(x - r, y - r, x + r, y + r), fill=rnd.randint(18, 40))
    for _ in range(0):
        x, y = rnd.randint(0, W_), rnd.randint(0, H_)
        a = rnd.uniform(-0.5, 0.5) + rnd.choice((0, math.pi / 2))
        n = rnd.randint(40, 150)
        d.line(_P([(x, y), (x + n * math.cos(a), y + n * math.sin(a))]), fill=rnd.randint(40, 70), width=K)
    im.paste(INK, (0, 0), m)


def _bolt_pts(cx, cy, s):
    pts = [(0.10, -0.50), (-0.25, 0.08), (-0.02, 0.08), (-0.16, 0.55), (0.28, -0.12), (0.04, -0.12), (0.20, -0.50)]
    return [(cx + x * s, cy + y * s) for x, y in pts]


# ───────────── спрайт-герой ─────────────

class _Toon:
    """Слой героя: форма с толстой обводкой, тенью и бликом, поверх неё мелкие детали (лицо, капли).
    Координаты в долях u (u = размер героя в пикселях холста), центр спрайта = (0, 0)."""

    def __init__(self, w, h, u, cx=None, cy=None, o=4.0):
        from PIL import Image, ImageDraw
        self.w, self.h, self.u, self.o = int(w), int(h), float(u), float(o)
        self.cx = self.w / 2 if cx is None else cx
        self.cy = self.h / 2 if cy is None else cy
        self.layer = Image.new("RGBA", (self.w, self.h), INK + (0,))
        self.d = ImageDraw.Draw(self.layer)
        self.lw = max(2.0, self.u * 0.028)
        self.fw = max(2.0, self.u * 0.015)

    def xy(self, x, y):
        return self.cx + x * self.u, self.cy + y * self.u

    def bb(self, x, y, rx, ry=None):
        ry = rx if ry is None else ry
        a, b = self.xy(x, y)
        return a - rx * self.u, b - ry * self.u, a + rx * self.u, b + ry * self.u

    def body(self, fn, fill, shade=None, light=None, o=None):
        from PIL import Image, ImageChops, ImageDraw
        o = self.o if o is None else o
        m = Image.new("L", (self.w, self.h), 0)
        fn(ImageDraw.Draw(m))
        bb = m.getbbox()
        if not bb:
            return
        pad = int(o) + 4
        box = (max(0, bb[0] - pad), max(0, bb[1] - pad), min(self.w, bb[2] + pad), min(self.h, bb[3] + pad))
        mc = m.crop(box)
        at = box[:2]
        self.layer.paste(INK + (255,), at, _grow(mc, o))
        self.layer.paste(fill + (255,), at, mc)
        sd = max(2, int(self.u * 0.045))
        if shade:
            self.layer.paste(shade + (255,), at, ImageChops.subtract(mc, ImageChops.offset(mc, -sd, -sd)))
        if light:
            ld = max(2, sd // 2)
            self.layer.paste(light + (255,), at, ImageChops.subtract(mc, ImageChops.offset(mc, ld, ld)))

    def ell(self, x, y, rx, ry, fill=None, outline=INK, w=None):
        self.d.ellipse(self.bb(x, y, rx, ry), fill=fill, outline=outline,
                       width=int(w or self.lw) if outline else 0)

    def rrect(self, x0, y0, x1, y1, r, fill, outline=INK, w=None):
        a, b = self.xy(x0, y0)
        c, d = self.xy(x1, y1)
        self.d.rounded_rectangle((a, b, c, d), radius=r * self.u, fill=fill, outline=outline,
                                 width=int(w or self.lw) if outline else 0)

    def poly(self, pts, fill, outline=INK, w=None):
        _poly_ink(self.d, [self.xy(*p) for p in pts], fill, (w or self.fw * 1.6) if outline else 0)

    def line(self, pts, w=None, fill=INK):
        w = w or self.lw
        P = [self.xy(*p) for p in pts]
        self.d.line(P, fill=fill, width=int(w), joint="curve")
        r = w / 2
        for a, b in (P[0], P[-1]):
            self.d.ellipse((a - r, b - r, a + r, b + r), fill=fill)

    def arc(self, x, y, rx, ry, a0, a1, w=None, fill=INK, n=14):
        self.line([(x + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                    y + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)], w, fill)

    def eye(self, x, y, r, look=(0, 0), lid=None, lid_y=0.0, slant=0.0, sx=1, pupil=INK):
        """Глаз: белок, зрачок с бликом и (по желанию) веко цвета облака. slant > 0: сердитый скос."""
        fw = self.fw
        self.ell(x, y, r, r * 1.15, fill=WHITE, w=fw * 1.3)
        px, py = x + look[0] * r * 0.32, y + look[1] * r * 0.32
        self.ell(px, py, r * 0.62, r * 0.72, fill=pupil, outline=None)
        self.ell(px - r * 0.2, py - r * 0.24, r * 0.17, r * 0.17, fill=WHITE, outline=None)
        if lid:
            dl, dr = (lid_y - slant, lid_y + slant) if sx < 0 else (lid_y + slant, lid_y - slant)
            self.d.polygon([self.xy(x - r * 1.25, y - r * 1.8), self.xy(x + r * 1.25, y - r * 1.8),
                            self.xy(x + r * 1.25, y + dr * r), self.xy(x - r * 1.25, y + dl * r)], fill=lid)
            self.line([(x - r * 1.15, y + dl * r), (x + r * 1.15, y + dr * r)], fw * 1.7)

    def brow(self, x0, y0, x1, y1, w=None):
        self.line([(x0, y0), (x1, y1)], w or self.fw * 2.4)

    def bag(self, x, y, r):
        """Мешок под глазом: усталость."""
        self.arc(x, y + r * 1.45, r * 0.85, r * 0.3, 20, 160, self.fw * 1.1)

    def smirk(self, x, y, w, h, up=1):
        """Кривая ухмылка: один угол рта выше другого."""
        pts = []
        for i in range(15):
            t = i / 14
            bx = (1 - t) ** 2 * (x - w) + 2 * (1 - t) * t * x + t * t * (x + w)
            by = (1 - t) ** 2 * y + 2 * (1 - t) * t * (y + h * 1.3) + t * t * (y - h * 0.7 * up)
            pts.append((bx, by))
        self.line(pts, self.fw * 2.2)

    def fangs(self, x, y, rx, ry, n=4):
        """Злой оскал: тёмная пасть с белыми клыками сверху и снизу."""
        pts = [(x + rx * math.cos(math.radians(a)), y + ry * math.sin(math.radians(a))) for a in range(0, 181, 10)]
        self.poly(pts, (58, 10, 30), w=self.fw * 1.8)
        step = 2 * rx * 0.82 / n
        for k in range(n):
            cx = x - rx * 0.82 + step * (k + 0.5)
            self.poly([(cx - step * 0.5, y), (cx + step * 0.5, y), (cx, y + ry * 0.5)], WHITE, w=self.fw * 1.1)
        for sx in (-1, 1):
            cx = x + sx * rx * 0.3
            self.poly([(cx - rx * 0.12, y + ry * 0.93), (cx + rx * 0.12, y + ry * 0.93), (cx, y + ry * 0.5)],
                      WHITE, w=self.fw * 1.1)
        self.line(pts + [pts[0]], self.fw * 1.8)

    def shiver(self, x, y, w, h, n=5):
        """Дрожащий зубастый рот: зигзаг."""
        self.line([(x - w + 2 * w * i / n, y + (h if i % 2 else -h)) for i in range(n + 1)], self.fw * 2)

    def tear(self, x, y, length, r):
        self.line([(x, y), (x, y + length)], self.fw * 1.8, fill=(96, 184, 255))
        a, b = self.xy(x, y + length + r * 1.4)
        _drop(self.d, a, b, r * self.u, ow=max(2, self.fw * 1.1))

    def scar(self, x, y, s):
        """Шрам со стежками."""
        self.line([(x - s * 0.5, y - s * 0.6), (x + s * 0.5, y + s * 0.6)], self.fw * 1.8)
        for t in (-0.25, 0.1, 0.45):
            cx, cy = x + s * t, y + s * t * 1.2
            self.line([(cx - s * 0.18, cy + s * 0.12), (cx + s * 0.18, cy - s * 0.12)], self.fw * 1.4)

    def text(self, x, y, s, size, fill=WHITE):
        a, b = self.xy(x, y)
        self.d.text((a, b), s, font=cs._font(max(8, int(size * self.u)), True), fill=fill,
                    stroke_width=max(2, int(self.u * 0.014)), stroke_fill=INK, anchor="mm")


def _cloud_fn(T, x, y, s=1.0):
    """Форма облака: четыре круга и плоское основание (центр около (x, y))."""
    def fn(md):
        for cx, cy, r in ((-0.20, 0.0, 0.15), (0.0, -0.08, 0.21), (0.21, 0.01, 0.16), (-0.10, -0.13, 0.12)):
            md.ellipse(T.bb(x + cx * s, y + cy * s, r * s), fill=255)
        a, b = T.xy(x - 0.35 * s, y - 0.02 * s)
        c, d = T.xy(x + 0.37 * s, y + 0.17 * s)
        md.rounded_rectangle((a, b, c, d), radius=0.085 * s * T.u, fill=255)
    return fn


def _draw_sun(T, x, y, R, face=True):
    n = 10

    def rays(md):
        pts = []
        for i in range(n * 2):
            a = math.pi * i / n - math.pi / 2
            r = R * (1.72 if i % 2 == 0 else 1.22)
            pts.append(T.xy(x + math.cos(a) * r, y + math.sin(a) * r))
        md.polygon(pts, fill=255)
    T.body(rays, (255, 160, 40), shade=(240, 112, 30))
    T.body(lambda md: md.ellipse(T.bb(x, y, R), fill=255), (255, 222, 64), shade=(255, 176, 44), light=(255, 246, 170))
    if not face:
        return
    ly = y - 0.12 * R
    for sx in (-1, 1):                                                # очки
        cx = x + sx * 0.46 * R
        T.rrect(cx - 0.38 * R, ly - 0.26 * R, cx + 0.38 * R, ly + 0.30 * R, 0.16 * R, INK, outline=None)
        T.poly([(cx - 0.12 * R, ly - 0.2 * R), (cx + 0.04 * R, ly - 0.2 * R),
                (cx - 0.14 * R, ly + 0.16 * R), (cx - 0.30 * R, ly + 0.16 * R)], WHITE, outline=None)
        T.line([(x + sx * 0.84 * R, ly - 0.1 * R), (x + sx * 1.0 * R, ly - 0.2 * R)], T.fw * 2.4)
    T.line([(x - 0.1 * R, ly - 0.1 * R), (x + 0.1 * R, ly - 0.1 * R)], T.fw * 3)
    T.smirk(x, y + 0.42 * R, 0.42 * R, 0.1 * R)
    T.poly([(x + 0.14 * R, y + 0.47 * R), (x + 0.3 * R, y + 0.43 * R), (x + 0.24 * R, y + 0.62 * R)], WHITE, w=T.fw * 1.2)
    T.scar(x - 0.6 * R, y + 0.3 * R, 0.3 * R)


def _draw_moon(T, x, y, R, face=True):
    def fn(md):
        md.ellipse(T.bb(x, y, R), fill=255)
        md.ellipse(T.bb(x + 0.55 * R, y - 0.38 * R, 0.88 * R), fill=0)
    T.body(fn, (255, 238, 140), shade=(240, 196, 92), light=(255, 250, 200))
    if not face:
        return
    ex, ey = x - 0.52 * R, y - 0.1 * R
    T.arc(ex, ey, 0.18 * R, 0.1 * R, 15, 165, T.fw * 2.2)
    T.brow(ex - 0.24 * R, ey - 0.2 * R, ex + 0.18 * R, ey - 0.3 * R)
    T.arc(ex, ey + 0.2 * R, 0.16 * R, 0.06 * R, 20, 160, T.fw)
    T.line([(x - 0.62 * R, y + 0.42 * R), (x - 0.36 * R, y + 0.44 * R)], T.fw * 2.2)
    T.text(x + 0.45 * R, y - 0.25 * R, "z", 0.5 * R)
    T.text(x + 0.82 * R, y - 0.62 * R, "z", 0.32 * R)


def _mascot(cat, night, size):
    """Герой погоды: RGBA-спрайт размером около size (в пикселях картинки 1080×1600)."""
    n = int(size * K * 1.3)
    T = _Toon(n, n, size * K, o=max(3.5, size * K * 0.034))
    small = size < 250
    if cat == "clear":
        (_draw_moon if night else _draw_sun)(T, 0, 0, 0.30 if night else 0.27)
        return T.layer
    fill, shade, light = CLOUD_COL[cat]
    cx, cy = 0.0, (0.04 if cat == "partly" else -0.08)
    if cat == "partly":                                    # солнце или луна выглядывает из-за облака
        (_draw_moon if night else _draw_sun)(T, -0.2, -0.2, 0.19 if night else 0.15, face=False)
    if cat == "cloudy":                                    # маленький приятель сзади
        T.body(_cloud_fn(T, 0.22, -0.2, 0.55), (226, 232, 244), shade=(170, 182, 208))
    if cat == "thunder":                                   # молния торчит из-под тучи справа
        T.poly([(0.12 + x * 0.34, 0.24 + y * 0.34) for x, y in
                [(0.10, -0.50), (-0.25, 0.08), (-0.02, 0.08), (-0.16, 0.55), (0.28, -0.12), (0.04, -0.12),
                 (0.20, -0.50)]], (255, 224, 60), w=T.o * 0.5)
    T.body(_cloud_fn(T, cx, cy, 1.0), fill, shade=shade, light=light)
    ex, ey, e = 0.135, cy - 0.035, 0.062
    my = cy + 0.09
    if cat == "partly":                                    # самодовольный
        for sx in (-1, 1):
            T.eye(sx * ex, ey, e, look=(-1, -0.5), lid=fill, lid_y=-0.15, slant=0.25, sx=sx)
        T.brow(-ex - 0.07, ey - 0.1, -ex + 0.06, ey - 0.12)
        T.brow(ex - 0.06, ey - 0.15, ex + 0.07, ey - 0.12)
        T.smirk(0, my, 0.075, 0.02)
    elif cat == "cloudy":                                  # скучающий
        for sx in (-1, 1):
            T.eye(sx * ex, ey, e, look=(1, 0.2), lid=fill, lid_y=0.15, sx=sx)
            T.bag(sx * ex, ey, e)
        T.line([(-0.07, my), (0.07, my + 0.012)], T.fw * 2.2)
    elif cat == "fog":                                     # сонный
        for sx in (-1, 1):
            T.arc(sx * ex, ey, e, e * 0.6, 20, 160, T.fw * 2.2)
            T.bag(sx * ex, ey, e)
        T.ell(0, my + 0.005, 0.03, 0.036, fill=(58, 10, 30), w=T.fw * 1.4)
        T.text(0.3, cy - 0.2, "z", 0.13)
        for i, (dx, wd) in enumerate(((-0.05, 0.62), (0.07, 0.5), (-0.02, 0.56))):
            yy = 0.12 + i * 0.075
            T.rrect(dx - wd / 2, yy, dx + wd / 2, yy + 0.04, 0.02, (240, 244, 250), w=T.lw)
    elif cat == "rain":                                    # заплаканный
        for sx in (-1, 1):
            T.eye(sx * ex, ey, e * 1.12, look=(0, -0.8))
            T.brow(sx * (ex + 0.085), ey - 0.12, sx * (ex - 0.065), ey - 0.165)
            T.tear(sx * (ex + 0.01), ey + e * 1.2, 0.05, 0.016)
        T.arc(0, my + 0.05, 0.065, 0.04, 200, 340, T.fw * 2.2)
        drops = ((-0.16, 0.3), (0.0, 0.38), (0.15, 0.3)) if small else \
            ((-0.2, 0.3), (-0.07, 0.4), (0.08, 0.29), (0.2, 0.39), (-0.13, 0.52), (0.02, 0.52), (0.14, 0.52))
        for x, y in drops:
            a, b = T.xy(x, y)
            _drop(T.d, a, b, (0.04 if small else 0.032) * T.u, ow=max(2, T.fw * 1.1))
    elif cat == "snow":                                    # дрожит от холода
        for sx in (-1, 1):
            T.eye(sx * ex, ey, e, look=(0, 0.3), lid=fill, lid_y=-0.1, slant=0.3, sx=sx)
            T.brow(sx * (ex + 0.075), ey - 0.115, sx * (ex - 0.06), ey - 0.075)
        T.shiver(0, my + 0.005, 0.07, 0.014)
        T.body(lambda md: md.pieslice(T.bb(0.0, cy - 0.12, 0.17, 0.17), 180, 360, fill=255), (255, 86, 96),
               shade=(214, 52, 78), light=(255, 150, 150))
        T.body(lambda md: md.rounded_rectangle(T.bb(0.0, cy - 0.125, 0.19, 0.028), radius=0.03 * T.u, fill=255),
               (255, 255, 255), shade=(206, 222, 244))
        T.body(lambda md: md.ellipse(T.bb(0.0, cy - 0.305, 0.05), fill=255), (255, 255, 255), shade=(206, 222, 244))
        flakes = ((-0.17, 0.3, 0.06), (0.0, 0.38, 0.065), (0.16, 0.3, 0.06)) if small else \
            ((-0.2, 0.3, 0.045), (-0.05, 0.38, 0.05), (0.1, 0.29, 0.045), (0.22, 0.39, 0.045),
             (-0.14, 0.52, 0.04), (0.04, 0.52, 0.045), (0.17, 0.52, 0.035))
        for x, y, r in flakes:
            a, b = T.xy(x, y)
            _flake(T.d, a, b, r * T.u, ow=max(2, T.fw * 1.2))
    elif cat == "thunder":                                 # в ярости
        for sx in (-1, 1):
            T.eye(sx * ex, ey, e, look=(0, 0.2), lid=fill, lid_y=-0.2, slant=0.65, sx=sx, pupil=(255, 70, 60))
            T.brow(sx * (ex + 0.085), ey - 0.15, sx * (ex - 0.07), ey - 0.065, T.fw * 3)
        T.fangs(0, my - 0.005, 0.105, 0.062)
    return T.layer


# ───────────── сцена ─────────────

def _paint_sky(im, top, bot):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    n = 9
    for i in range(n):
        base = 1040 * i / n
        amp = 14 if i else 0
        pts = [(x, base + amp * math.sin(x / 95 + i * 1.7)) for x in range(0, W_ + 12, 12)]
        d.polygon(_P(pts + [(W_, H_), (0, H_)]), fill=_lerp(top, bot, i / (n - 1)))


def _rays(im, cx, cy, strength=34):
    from PIL import Image, ImageDraw
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    R, n = 2400, 18
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = a0 + math.pi / n
        d.polygon(_P([(cx, cy), (cx + R * math.cos(a0), cy + R * math.sin(a0)),
                      (cx + R * math.cos(a1), cy + R * math.sin(a1))]), fill=strength)
    im.paste(WHITE, (0, 0), m)


def _cloud_sprite(width, fill, shade, light, o=5.0):
    u = width / 0.72 * K
    pad = int(o * K + 6)
    T = _Toon(0.72 * u + 2 * pad, 0.46 * u + 2 * pad, u, cx=pad + 0.35 * u, cy=pad + 0.29 * u, o=o * K)
    T.body(_cloud_fn(T, 0, 0, 1.0), fill, shade=shade, light=light)
    return T.layer


def _backdrop(im, rnd, cat, night, top, bot):
    """Звёзды, облака и осадки позади героя."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    acc = (NIGHT_ACCENT if night else ACCENT).get(cat, ACCENT[cat])
    if night and cat in ("clear", "partly", "cloudy", "snow", "fog"):
        for _ in range(90 if cat in ("clear", "partly") else 40):
            x, y, r = rnd.randint(0, W_), rnd.randint(0, 880), rnd.choice((2, 2, 3, 4))
            d.ellipse(_P4(x - r, y - r, x + r, y + r), fill=rnd.choice(((255, 255, 240), (200, 220, 255))))
        for _ in range(7):
            _spark(d, rnd.randint(40, W_ - 40) * K, rnd.randint(300, 820) * K, rnd.randint(14, 24) * K,
                   rnd.choice(((255, 240, 150), WHITE, acc)), ow=3 * K)
    elif cat in ("clear", "partly"):
        for _ in range(7):
            _spark(d, rnd.randint(40, W_ - 40) * K, rnd.randint(300, 820) * K, rnd.randint(12, 22) * K,
                   rnd.choice(((255, 240, 120), WHITE, acc)), ow=3 * K)
        for _ in range(3):                                           # птицы
            x, y = rnd.randint(660, 1000), rnd.randint(150, 440)
            for sgn in (-1, 1):
                d.line(_P([(x, y), (x + sgn * 16, y - 12), (x + sgn * 32, y)]), fill=INK, width=5 * K, joint="curve")
    counts = {"clear": 3, "partly": 5, "cloudy": 8, "fog": 3, "rain": 8, "snow": 5, "thunder": 8}[cat]
    base = {"clear": ((255, 255, 255), (200, 226, 250)), "partly": ((255, 255, 255), (196, 216, 244)),
            "cloudy": ((214, 222, 238), (160, 172, 200)), "fog": ((232, 237, 244), (176, 186, 204)),
            "rain": ((146, 162, 202), (102, 118, 164)), "snow": ((240, 246, 255), (184, 204, 236)),
            "thunder": ((116, 96, 156), (78, 62, 120))}[cat]
    fill, shade = base
    if night:
        fill, shade = _lerp(fill, (30, 30, 90), 0.5), _lerp(shade, (20, 20, 70), 0.5)
    light = _lerp(fill, WHITE, 0.5)
    for _ in range(counts):
        wd = rnd.randint(190, 400)
        _place(im, _cloud_sprite(wd, fill, shade, light, 5), rnd.randint(-20, W_ + 20), rnd.randint(70, 470))
    if cat in ("rain", "thunder"):
        for _ in range(30 if cat == "rain" else 12):
            x, y, r = rnd.randint(0, W_), rnd.randint(30, 940), rnd.randint(8, 14)
            _drop(d, x * K, y * K, r * K, ow=3 * K)
    elif cat == "snow":
        for _ in range(40):
            x, y, r = rnd.randint(0, W_), rnd.randint(30, 940), rnd.randint(7, 20)
            if r > 13:
                _flake(d, x * K, y * K, r * K, ow=2.4 * K)
            else:
                d.ellipse(_P4(x - r * 0.6, y - r * 0.6, x + r * 0.6, y + r * 0.6), fill=WHITE, outline=INK, width=3 * K)


def _fog_bands(im, rnd):
    from PIL import Image, ImageDraw
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    for i in range(7):
        y = 640 + i * 52 + rnd.randint(-10, 10)
        x0 = rnd.randint(-300, 200)
        d.rounded_rectangle(_P4(x0, y, x0 + rnd.randint(700, 1300), y + rnd.randint(34, 52)), radius=26 * K, fill=165)
    im.paste((244, 246, 250), (0, 0), m)


def _hill(im, pts, fill, o=5):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    P = _P(pts)
    d.polygon(P + [(W_ * K, H_ * K), (0, H_ * K)], fill=fill)
    d.line(P, fill=INK, width=int(o * K * 2), joint="curve")


def _house(im, x, base, wd, ht, wall, roof, window, snow):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    ow = 4 * K
    d.rectangle(_P4(x, base - ht, x + wd, base), fill=wall, outline=INK, width=ow)
    roof_pts = [(x - 7, base - ht + 3), (x + wd / 2, base - ht - wd * 0.56), (x + wd + 7, base - ht + 3)]
    _poly_ink(d, _P(roof_pts), roof, ow)
    if snow:
        _poly_ink(d, _P([(x + wd * 0.2, base - ht - wd * 0.2), (x + wd / 2, base - ht - wd * 0.56),
                         (x + wd * 0.8, base - ht - wd * 0.2)]), WHITE, ow // 2)
    ww = max(10, wd * 0.24)
    d.rectangle(_P4(x + wd * 0.2, base - ht * 0.7, x + wd * 0.2 + ww, base - ht * 0.7 + ww), fill=window, outline=INK, width=3 * K)
    d.rectangle(_P4(x + wd * 0.6, base - ht * 0.45, x + wd * 0.6 + ww * 0.9, base), fill=(150, 98, 62), outline=INK, width=3 * K)


def _tree(im, x, base, h, crown, snow):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    ow = 4 * K
    d.rectangle(_P4(x - h * 0.05, base - h * 0.3, x + h * 0.05, base), fill=(150, 98, 62), outline=INK, width=3 * K)
    if snow:
        for i in range(3):
            yb = base - h * (0.18 + i * 0.26)
            half = h * (0.3 - i * 0.07)
            _poly_ink(d, _P([(x, yb - h * 0.4), (x + half, yb), (x - half, yb)]), crown, ow)
            d.polygon(_P([(x, yb - h * 0.4), (x + half * 0.5, yb - h * 0.2), (x - half * 0.5, yb - h * 0.2)]),
                      fill=WHITE)
    else:
        r = h * 0.3
        d.ellipse(_P4(x - r, base - h * 0.95, x + r, base - h * 0.35), fill=crown, outline=INK, width=ow)
        d.ellipse(_P4(x - r * 0.55, base - h * 0.85, x - r * 0.15, base - h * 0.65), fill=_lerp(crown, WHITE, 0.3))


def _landscape(im, rnd, cat, night, p):
    far, mid, front = _ground(p, cat)
    snow = cat == "snow"
    pf, pm, pn = _ridge(rnd, 872, 34), _ridge(rnd, 930, 24), _ridge(rnd, 990, 14)
    _hill(im, pf, far)
    _hill(im, pm, mid)
    dark = 0.5 if night else 0.0
    walls = [(255, 236, 200), (255, 204, 204), (204, 232, 255), (222, 255, 214), (255, 224, 164)]
    roofs = [(235, 80, 90), (250, 140, 60), (90, 110, 230), (150, 90, 200)]
    lit = p < 0.15
    x = rnd.randint(30, 90)
    while x < 960:
        wd, ht = rnd.randint(56, 92), rnd.randint(46, 80)
        base = _ridge_y(pm, x + wd / 2) + 30
        wall = _lerp(rnd.choice(walls), (40, 40, 110), dark)
        roof = _lerp(rnd.choice(roofs), (30, 30, 90), dark)
        window = (255, 226, 110) if lit else (176, 226, 255)
        _house(im, x, base, wd, ht, wall, roof, window, snow)
        x += wd + rnd.randint(40, 120)
    _hill(im, pn, front)
    crown = _lerp((74, 190, 96), (30, 50, 110), dark) if not snow else _lerp((40, 120, 96), (20, 40, 90), dark)
    if cat in ("rain", "thunder", "cloudy", "fog") and not snow:
        crown = _lerp(crown, (100, 130, 130), 0.3)
    for tx, th in ((44, 210), (150, 150), (1040, 220), (940, 150)):
        _tree(im, tx, _ridge_y(pn, tx) + 26, th, crown, snow)


def _card(day, name, date_txt):
    """Карточка прогноза: наклейка с героем дня, температурой и шансом осадков."""
    from PIL import Image, ImageDraw
    desc, cat = describe(day["code"])
    cw, ch, o = 300, 390, PM
    L = Image.new("RGBA", (int((cw + 2 * PM) * K), int((ch + 2 * PM) * K)), INK + (0,))
    d = ImageDraw.Draw(L)

    def R(x0, y0, x1, y1):
        return _P4(o + x0, o + y0, o + x1, o + y1)
    d.rounded_rectangle(R(14, 16, cw + 14, ch + 16), radius=14 * K, fill=INK)
    d.rounded_rectangle(R(0, 0, cw, ch), radius=14 * K, fill=INK)
    d.rounded_rectangle(R(6, 6, cw - 6, ch - 6), radius=11 * K, fill=(214, 218, 228))
    d.rounded_rectangle(R(18, 18, cw - 18, ch - 18), radius=8 * K, fill=INK)
    bw, bh = cw - 46, ch - 46
    body = Image.new("RGB", (bw * K, bh * K))
    bd = ImageDraw.Draw(body)
    tc, bc = DAY_SKY[cat]
    for i in range(6):
        pts = [(x, bh * i / 6 + (8 if i else 0) * math.sin(x / 40 + i)) for x in range(0, bw + 10, 10)]
        bd.polygon(_P(pts + [(bw, bh), (0, bh)]), fill=_lerp(tc, bc, i / 5))
    _halftone(body, WHITE, 0, bw, bh * 0.45, bh, 22, 7, 0.2)
    mask = Image.new("L", body.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw * K - 1, bh * K - 1), radius=6 * K, fill=255)
    L.paste(body, (int((o + 23) * K), int((o + 23) * K)), mask)
    d = ImageDraw.Draw(L)
    acc = ACCENT[cat]
    d.rounded_rectangle(R(36, -6, 264, 60), radius=6 * K, fill=INK)
    d.rounded_rectangle(R(42, 0, 258, 54), radius=3 * K, fill=acc)
    name = name.upper()
    _text(L, o + 150, o + 28, name, _fit_size(name, 200, 34, 18, 5), stroke=5)
    _rivets(d, o, o, cw, ch, 11)
    _text(L, o + 150, o + 84, date_txt, 24, stroke=5)
    _place(L, _mascot(cat, False, 152), o + 150, o + 172)
    _text(L, o + 150, o + 266, desc, _fit_size(desc, 236, 24, 15, 4), stroke=4)
    _text(L, o + 150, o + 305, fmt_temp(day["max"]), 60, fill=temp_color(day["max"]), stroke=8)
    d = ImageDraw.Draw(L)
    d.rounded_rectangle(R(46, 330, 254, 366), radius=5 * K, fill=INK)
    d.rounded_rectangle(R(51, 335, 249, 361), radius=2 * K, fill=WHITE)
    low = fmt_temp(day["min"])
    if day["rain"] is not None:
        _text(L, o + 108, o + 348, low, 24, fill=INK, stroke=0)
        _drop(d, (o + 168) * K, (o + 350) * K, 6 * K, ow=2 * K)
        _text(L, o + 207, o + 348, f"{day['rain']}%", 24, fill=INK, stroke=0)
    else:
        _text(L, o + 150, o + 348, low, 24, fill=INK, stroke=0)
    return L


def _tag(w):
    """Бирка «ощущается как»."""
    from PIL import ImageDraw
    L = _panel(330, 104, (255, 255, 255), r=8)
    d = ImageDraw.Draw(L)
    d.ellipse(_P4(PM + 22, PM + 42, PM + 44, PM + 64), fill=INK)
    _text(L, PM + 190, PM + 28, "ощущается как", _fit_size("ощущается как", 240, 26, 16, 0), fill=INK, stroke=0)
    _text(L, PM + 190, PM + 72, fmt_temp(w["feels"]), 44, fill=temp_color(w["feels"]), stroke=6)
    return L


def _sun_strip(im, w, frac, body, p, cat):
    """Восход и закат плашками и дуга со значком солнца или луны на своём месте пути."""
    from PIL import ImageDraw
    today = w["days"][0]
    for cx, name, when, col, up in ((190, "восход", today["sunrise"], (255, 214, 80), True),
                                    (890, "закат", today["sunset"], (255, 146, 120), False)):
        L = _panel(300, 66, col, r=8)
        d = ImageDraw.Draw(L)
        tri = [(PM + 36, PM + 22), (PM + 52, PM + 44), (PM + 20, PM + 44)] if up else \
              [(PM + 20, PM + 22), (PM + 52, PM + 22), (PM + 36, PM + 44)]
        d.polygon(_P(tri), fill=INK)
        txt = f"{name} {_hm(when)}"
        _text(L, PM + 180, PM + 34, txt, _fit_size(txt, 214, 32, 20, 0), fill=INK, stroke=0)
        _place(im, L, cx, 1085, -1.5 if up else 1.5)
    d = ImageDraw.Draw(im)
    x0, x1, yb, hgt = 392, 688, 1112, 62
    for i in range(23):
        t = i / 22
        x, y = x0 + (x1 - x0) * t, yb - hgt * math.sin(math.pi * t)
        d.ellipse(_P4(x - 5, y - 5, x + 5, y + 5), fill=WHITE, outline=INK, width=2 * K)
    mx, my = x0 + (x1 - x0) * frac, yb - hgt * math.sin(math.pi * frac)
    r = 19
    if body == "sun":
        for i in range(8):
            a = math.radians(i * 45)
            d.line(_P([(mx + math.cos(a) * r * 1.1, my + math.sin(a) * r * 1.1),
                       (mx + math.cos(a) * r * 1.6, my + math.sin(a) * r * 1.6)]), fill=INK, width=5 * K)
        d.ellipse(_P4(mx - r, my - r, mx + r, my + r), fill=(255, 222, 64), outline=INK, width=4 * K)
    else:
        d.ellipse(_P4(mx - r, my - r, mx + r, my + r), fill=(255, 238, 140), outline=INK, width=4 * K)
        d.ellipse(_P4(mx - r * 0.2, my - r * 0.9, mx + r * 1.4, my + r * 0.7), fill=_lerp((60, 50, 120), (60, 50, 120), 0))
        d.ellipse(_P4(mx - r, my - r, mx + r, my + r), outline=INK, width=4 * K)


def render_weather(w):
    """Постер 1080 × 1600 в стиле комикса: небо по реальному времени, герой погоды с фразой, огромная
    температура, восход и закат, три наклейки-карточки с прогнозом."""
    from PIL import Image, ImageDraw
    label, cat = describe(w["code"])
    frac, p, body = sun_state(w)
    night = body == "moon"
    rnd = random.Random(sum(map(ord, w["city"])) + w["local"].day)
    top, bot = sky_colors(p, cat)
    acc = (NIGHT_ACCENT if night else ACCENT).get(cat, ACCENT[cat])
    im = Image.new("RGB", (W_ * K, H_ * K), bot)
    _paint_sky(im, top, bot)
    MX, MY = 376, 566
    _rays(im, MX, MY)
    _halftone(im, WHITE, 0, W_, 250, 980, 26, 9, 0.16)
    _halftone(im, INK, 0, W_, 0, 300, 24, 9, 0.28, grow_down=False)    # тёмные точки по верху
    _backdrop(im, rnd, cat, night, top, bot)
    _landscape(im, rnd, cat, night, p)
    if cat == "fog":
        _fog_bands(im, rnd)

    _halftone(im, INK, 0, W_, 1010, H_, 30, 8, 0.1)                    # крапинки на земле
    _place(im, _mascot(cat, night, 560), MX, MY, -3)

    # шапка: город, время, регион
    city = w["city"].upper()
    city_size = _fit_size(city, 940, 124, 56, 12)
    _text(im, W_ / 2, 112, city, city_size, fill=WHITE, stroke=12, depth=14, angle=-2)
    loc = w["local"]
    line = f"{DAYS[loc.weekday()]}, {loc.day} {MONTHS[loc.month - 1]}  ·  {loc:%H:%M}".upper()
    size = _fit_size(line, 820, 38, 22)
    pill = _panel(_tw(line, size) + 70, 62, WHITE, r=8)
    _text(pill, pill.width / 2 / K, pill.height / 2 / K, line, size, fill=INK, stroke=0)
    _place(im, pill, W_ / 2, 218, 1.5)
    if w["region"]:
        _text(im, W_ / 2, 280, w["region"], _fit_size(w["region"], 900, 32, 20, 6), stroke=6)

    # правая колонка: фраза, погода словами, «ощущается как»
    stamp_lines = _wrap(label.upper(), 300, 44)[:2]
    sh = 46 + 56 * len(stamp_lines)
    stamp = _panel(350, sh, acc, r=8)
    for i, line in enumerate(stamp_lines):
        _text(stamp, PM + 175, PM + 23 + 56 * i + 28, line, _fit_size(line, 310, 44, 22, 5), stroke=6)
    _rivets(ImageDraw.Draw(stamp), PM, PM, PM + 350, PM + sh, 14)
    top_y = 340
    _place(im, stamp, 860, top_y + sh / 2, -4)
    _place(im, _tag(w), 850, top_y + sh + 22 + 52, 3)

    # температура
    temp = fmt_temp(w["temp"])
    ts = _fit_size(temp, 880, 330, 160, 16)
    _text(im, W_ / 2, 880, temp, ts, fill=temp_color(w["temp"]), stroke=16, depth=22, angle=-2)

    _sun_strip(im, w, frac, body, p, cat)

    # три карточки прогноза
    names = ["Сегодня", "Завтра", DAYS[w["days"][2]["date"].weekday()].capitalize()] if len(w["days"]) > 2 \
        else ["Сегодня", "Завтра"]
    for i, day in enumerate(w["days"][:3]):
        card = _card(day, names[i], f"{day['date'].day} {MONTHS[day['date'].month - 1]}")
        _place(im, card, (190, 540, 890)[i], 1360, (-3.5, 1.2, 3.5)[i])

    _hazard(im, 0, 16)
    _hazard(im, H_ - 18, H_)
    _text(im, W_ / 2, 1562, "Погода: Open-Meteo.com", 24, stroke=5)
    _grunge(im, rnd)
    return cs._to_png(im.resize((W_, H_), Image.LANCZOS))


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
