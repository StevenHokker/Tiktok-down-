"""/погода город: погода мультяшным постером-стикером, под погоду и время суток.

Данные: Open-Meteo.com (бесплатно, без ключа, нужна ссылка на источник; она есть внизу картинки).
На картинке: герой погоды с лицом и фразой, огромная температура, «ощущается как», местное время и дата,
восход и закат с дугой, прогноз на сегодня и два следующих дня карточками-наклейками.

Картинку рисует конвейер fun_commands/weather_art: NumPy (небо, лучи, halftone, зерно бумаги) →
CairoSVG («ручной» вектор тремя слоями) → Pillow (глубина резкости, bloom, дымка, цветокоррекция).
Здесь остаются данные, палитры и подготовка текстов (spec) для рисования.
"""
import asyncio
import datetime
import math
import time

from telethon import events

from administration.bot_logging import get_logger
from fun_commands.stats import chat_stats as cs
from fun_commands.weather_art import compose_weather_card
from fun_commands.weather_art.flags import FLAGS, flag_sprite as _flag_sprite  # noqa: F401  (FLAGS/_flag_sprite нужны тестам)
from internals import repeat_guard

log = get_logger("weather")

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_SECONDS = 600
HTTP_TIMEOUT = 12
HTTP_ATTEMPTS = 3       # на мобильной сети соединение иногда зависает, со второго раза проходит
_cache = {}                     # город -> (когда, данные)

DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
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
    for attempt in range(1, HTTP_ATTEMPTS + 1):
        try:
            r = requests.get(url, params=params, timeout=HTTP_TIMEOUT,
                             headers={"User-Agent": "chat-bot-weather/1.0"})
            break
        except (requests.ConnectionError, requests.Timeout):
            if attempt == HTTP_ATTEMPTS:
                raise
            log.info("Сервер погоды не ответил, попытка %s из %s", attempt + 1, HTTP_ATTEMPTS)
            time.sleep(attempt)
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
    return {"city": place.get("name", "?"), "region": region, "cc": (place.get("country_code") or "").upper(),
            "local": local,
            "temp": cur.get("temperature_2m"), "feels": cur.get("apparent_temperature"),
            "code": cur.get("weather_code") or 0, "night": cur.get("is_day") == 0, "days": days}


# ───────────────────────── палитры картинки ─────────────────────────
# Стиль «стикер-комикс»: плоские яркие цвета, толстая тёмная обводка, жёсткие тени, полутоновые точки.
# У каждой погоды свой суровый герой: солнце в очках, спящая луна, хмурая тучка, злая грозовая и так далее.
# Рисуем в удвоенном размере и сжимаем: так линии получаются гладкими.

K = 1
W_, H_ = 1080, 1600
INK = (14, 10, 26)
WHITE = (255, 255, 255)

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


DAY_GROUND = {
    "clear": ((140, 224, 110), (86, 196, 92), (56, 160, 76)), "partly": ((128, 214, 118), (78, 184, 100), (52, 152, 84)),
    "cloudy": ((136, 170, 140), (104, 146, 122), (78, 118, 100)), "fog": ((198, 210, 208), (174, 190, 190), (148, 166, 168)),
    "rain": ((92, 140, 150), (66, 112, 128), (46, 86, 108)), "snow": ((246, 250, 255), (226, 238, 252), (204, 224, 246)),
    "thunder": ((92, 70, 120), (66, 50, 98), (44, 34, 76)),
}
NIGHT_GROUND = {
    "clear": ((46, 60, 130), (34, 46, 108), (24, 34, 86)), "partly": ((48, 62, 132), (36, 48, 110), (26, 36, 88)),
    "cloudy": ((44, 52, 92), (34, 42, 78), (26, 32, 64)), "fog": ((78, 86, 124), (64, 72, 108), (50, 58, 92)),
    "rain": ((30, 52, 96), (24, 40, 80), (18, 30, 64)), "snow": ((150, 170, 230), (120, 142, 210), (94, 116, 190)),
    "thunder": ((50, 30, 86), (38, 22, 68), (28, 16, 52)),
}


def _ground(p, cat):
    """Три слоя холмов: дальний, средний, передний. У каждой погоды и у ночи свои цвета."""
    k = _smooth((p + 0.4) / 0.7)
    return tuple(_lerp(_lerp(a, b, k), (8, 10, 20), 0.1) for a, b in zip(NIGHT_GROUND[cat], DAY_GROUND[cat]))


def _theme(cat, night):
    """Общая палитра нижней части: стены, деревья, рамки карточек, плашки восхода и заката."""
    t = {"walls": [(255, 236, 200), (255, 204, 204), (204, 232, 255), (222, 255, 214), (255, 224, 164)],
         "roofs": [(235, 80, 90), (250, 140, 60), (90, 110, 230), (150, 90, 200)], "dark": 0.0,
         "crown": (74, 190, 96), "frame": (214, 218, 228), "sunrise": (255, 214, 80), "sunset": (255, 146, 120)}
    if cat == "snow":
        t.update(crown=(40, 120, 96), frame=(240, 247, 255), sunrise=(190, 236, 255), sunset=(255, 170, 200))
    elif cat == "rain":
        t.update(dark=0.15, crown=(52, 138, 110), frame=(156, 174, 206))
    elif cat == "thunder":
        t.update(dark=0.3, crown=(60, 70, 90), frame=(126, 106, 166), sunrise=(255, 226, 60), sunset=(255, 120, 100))
    elif cat == "cloudy":
        t.update(dark=0.08, crown=(96, 150, 110), frame=(190, 198, 214))
    elif cat == "fog":
        t.update(crown=(130, 170, 150), frame=(222, 228, 234))
    if night:
        t.update(dark=min(0.75, t["dark"] + 0.5), crown=_lerp(t["crown"], (24, 34, 90), 0.6),
                 frame=_lerp(t["frame"], (50, 56, 110), 0.55), sunrise=(130, 220, 255), sunset=(200, 160, 255))
    return t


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


# ───────────────────────── картинка ─────────────────────────

def _card_specs(w):
    names = ["Сегодня", "Завтра", DAYS[w["days"][2]["date"].weekday()].capitalize()] if len(w["days"]) > 2 \
        else ["Сегодня", "Завтра"]
    out = []
    for i, day in enumerate(w["days"][:3]):
        desc, cat = describe(day["code"])
        out.append({"name": names[i], "date_txt": f"{day['date'].day} {MONTHS[day['date'].month - 1]}", "cat": cat,
                    "desc": desc, "hi": fmt_temp(day["max"]), "hi_col": temp_color(day["max"]),
                    "lo": fmt_temp(day["min"]), "rain": day["rain"]})
    return out


def build_spec(w):
    """Всё, что нужно рисовальщику: цвета неба и земли, тексты, числа. Никаких обращений к данным погоды дальше."""
    label, cat = describe(w["code"])
    frac, p, body = sun_state(w)
    night = body == "moon"
    top, bot = sky_colors(p, cat)
    loc, today = w["local"], w["days"][0]
    return {
        "seed": sum(map(ord, w["city"])) + w["local"].day, "cat": cat, "night": night, "p": p, "frac": frac, "body": body,
        "top": top, "bot": bot, "ground": _ground(p, cat), "th": _theme(cat, night),
        "acc": (NIGHT_ACCENT if night else ACCENT).get(cat, ACCENT[cat]),
        "accents": ACCENT, "day_sky": DAY_SKY, "temp": w["temp"], "cc": w.get("cc", ""),
        "city": w["city"], "region": w["region"],
        "line": f"{DAYS[loc.weekday()]}, {loc.day} {MONTHS[loc.month - 1]}  ·  {loc:%H:%M}".upper(),
        "label": label.upper(),
        "temp_txt": fmt_temp(w["temp"]), "temp_col": temp_color(w["temp"]),
        "feels_txt": fmt_temp(w["feels"]), "feels_col": temp_color(w["feels"]),
        "sunrise": _hm(today["sunrise"]), "sunset": _hm(today["sunset"]),
        "cards": _card_specs(w),
    }


def render_weather(w, fmt="PNG"):
    """Постер 1080 × 1600 в стиле комикса: небо по реальному времени, герой погоды, огромная температура, восход
    и закат, три наклейки-карточки с прогнозом. Возвращает байты: PNG (по умолчанию) или JPEG q95 без
    субдискретизации цвета — для отправки в чат, он втрое легче и кодируется вдесятеро быстрее."""
    im = compose_weather_card(build_spec(w))
    if fmt == "JPEG":
        import io
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=95, subsampling=0)
        return buf.getvalue()
    return cs._to_png(im)


# ───────────────────────── команда ─────────────────────────

WEATHER_COOLDOWN = 20.0            # секунд на весь чат: после запроса погоды следующий можно сделать через столько
_weather_last = {}                 # chat_id -> время (monotonic) последнего принятого запроса


def cooldown_left(chat_id, now=None):
    """Сколько секунд осталось до следующего разрешённого запроса погоды в чате (0 — можно сейчас)."""
    now = time.monotonic() if now is None else now
    return max(0.0, WEATHER_COOLDOWN - (now - _weather_last.get(chat_id, -1e12)))


def start_cooldown(chat_id, now=None):
    """Запоминает запрос и заодно чистит давно остывшие чаты, чтобы словарь не рос."""
    now = time.monotonic() if now is None else now
    _weather_last[chat_id] = now
    for k in [k for k, t in _weather_last.items() if now - t > 3600]:
        del _weather_last[k]


def reset_cooldown(chat_id):
    """Снимает кулдаун: нужен, когда запрос не удался (нет такого города, ошибка сети), и повтор честный."""
    _weather_last.pop(chat_id, None)


def register_weather(client):
    @client.on(events.NewMessage(pattern=r"(?i)^/погода(?:@\w+)?(?:\s+(.+?))?\s*$"))
    @cs.one_at_a_time
    async def weather_cmd(event):
        city = event.pattern_match.group(1)
        send = event.client.send_human_message
        if not city:
            repeat_guard.refund()
            await send(event.chat_id, "Напиши город: /погода Москва", reply_to=event.id)
            return
        left = cooldown_left(event.chat_id)
        if left > 0:
            repeat_guard.refund()
            await cs._warn(event, f"Погоду в этом чате можно запрашивать раз в {int(WEATHER_COOLDOWN)} секунд: "
                                  f"подожди ещё {int(left) + 1} сек.")
            return
        start_cooldown(event.chat_id)
        ok = False
        try:
            loop = asyncio.get_running_loop()
            data = await loop.run_in_executor(None, fetch_weather, city)
            if data is None:
                await send(event.chat_id, "Не нашёл такой город.", reply_to=event.id)
                return
            img = await loop.run_in_executor(None, render_weather, data, "JPEG")
            await cs._send_png(event, img, "weather.jpg")
            ok = True
        except ImportError:
            await send(event.chat_id, "Для картинки нужны Pillow, NumPy и CairoSVG: pkg install python-pillow python-numpy libcairo && pip install cairosvg", reply_to=event.id)
        except Exception:
            log.warning("Ошибка /погода %s", city, exc_info=True)
            await send(event.chat_id, "Погоду сейчас получить не вышло, попробуй позже.", reply_to=event.id)
        finally:
            if not ok:
                reset_cooldown(event.chat_id)
                repeat_guard.refund()
