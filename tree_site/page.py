# -*- coding: utf-8 -*-
"""Сборка страницы древа из частей: карточки (cards), стили (styles), разметка (ui), скрипты (scripts),
обучение (tour), новогодняя (xmas) и нуарная (noir) темы.

Страница одна, без сети и внешних файлов. Для сайта звуки, CSS и JS выносятся в <сайт>/assets/
(site_assets), и страница остаётся лёгкой. Для телефона: без фильтров SVG, размытия, canvas и
requestAnimationFrame. Фото в кружках берутся из кэша fun_commands/stats/avatars.py, иначе инициалы.
"""
import base64
import functools
import hashlib
import json
import re
from pathlib import Path

from internals.theme import get_theme
from tree_site import noir, scripts, styles, tour, ui, xmas

# Интерактивное обучение (смайлик и рука): CSS, кнопка в справке и скрипт; подробности в tour.py
PAGE_CSS = tour.patch_css(styles.PAGE_CSS)
PAGE_UI = tour.patch_ui(ui.PAGE_UI)
PAGE_JS = tour.patch_js(scripts.PAGE_JS)
PAGE_TEMPLATE = ui.PAGE_TEMPLATE
PAGE_TEMPLATE_SITE = ui.PAGE_TEMPLATE_SITE

ASSETS = Path(__file__).with_name("assets")
SOUND_FILES = {"bg": ("hymn_to_zagreus.mp3", "audio/mpeg"), "click": ("click.mp3", "audio/mpeg")}


@functools.lru_cache(maxsize=16)
def _sound_hash(name, mtime, size):
    import hashlib
    return hashlib.md5((ASSETS / name).read_bytes()).hexdigest()[:8]


def _sound_version(name):
    try:
        st = (ASSETS / name).stat()
        return _sound_hash(name, st.st_mtime_ns, st.st_size)
    except OSError:
        return ""


def sound_urls(base):
    """Звуки на хостинге: <base>/assets/<файл> (грузятся только после «Войти», страница остаётся лёгкой)."""
    base = str(base).rstrip("/")
    out = {}
    for key, (name, _mime) in SOUND_FILES.items():
        ver = _sound_version(name)      # ?v=<хеш файла>: сменился трек, сменился адрес, кэш не мешает
        out[key] = "%s/assets/%s%s" % (base, name, "?v=" + ver if ver else "")
    return out


@functools.lru_cache(maxsize=1)
def sounds():
    """Звуки страницы как data:-ссылки (страница остаётся одним файлом). Нет файла — звука нет, страница работает."""
    out = {}
    for key, (name, mime) in SOUND_FILES.items():
        try:
            out[key] = "data:%s;base64,%s" % (mime, base64.b64encode((ASSETS / name).read_bytes()).decode("ascii"))
        except OSError:
            out[key] = ""
    return out


def _json_for_script(data):
    """JSON, который безопасно лежит внутри <script> (без «</»)."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _hash8(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:8]


def site_assets(svg_js=None):
    """Общие CSS и JS страницы для хостинга: {имя файла: текст}. В имени хеш содержимого (кэш не мешает).

    Страницы сайта подключают их из <сайт>/assets/ и несут в себе только данные древа.
    """
    if svg_js is None:
        from tree_site.image import SVG_JS as svg_js
    js = svg_js + "\n" + PAGE_JS
    return {"tree-%s.css" % _hash8(PAGE_CSS): PAGE_CSS, "tree-%s.js" % _hash8(js): js}


def build_page(title, svg_markup, svg_js, themes=None, meta=None, sound_base=None):
    """Собирает страницу. title уже экранирован; svg_markup — готовый <svg>.

    themes оставлен ради совместимости со старым вызовом: оформление одно, цвета лежат в CSS.
    meta — сведения для шапки и легенды (image.py кладёт их в SvgCanvas.meta).
    """
    # сначала звуки (в base64 нет «__»), потом сведения о людях: имена не должны подменяться как метки
    snd = sound_urls(sound_base) if sound_base else sounds()
    if get_theme() == 1:      # в новогодней теме другая фоновая музыка, щелчки прежние
        snd = dict(snd, bg=xmas.music(ASSETS, sound_base) or snd["bg"])
    if get_theme() == 2:      # в нуаре играет свой трек (Paledusk — RUMBLE), щелчки прежние
        snd = dict(snd, bg=noir.music(ASSETS, sound_base) or snd["bg"])
    ft = _json_for_script({"meta": meta or {}, "snd": snd})
    parts = {"TITLE": title, "SVG": svg_markup, "UI": PAGE_UI, "FT": ft}
    if sound_base:
        base = str(sound_base).rstrip("/") + "/assets/"
        names = site_assets(svg_js)
        parts["CSSURL"] = base + next(n for n in names if n.endswith(".css"))
        parts["JSURL"] = base + next(n for n in names if n.endswith(".js"))
        template = PAGE_TEMPLATE_SITE
    else:
        parts.update({"CSS": PAGE_CSS, "SVGJS": svg_js, "JS": PAGE_JS})
        template = PAGE_TEMPLATE
    # один проход: имена людей внутри svg_markup не должны подменяться как шаблонные метки
    page = re.sub(r"__(TITLE|CSSURL|JSURL|CSS|SVGJS|SVG|UI|JS|FT)__", lambda m: parts[m.group(1)], template)
    if get_theme() == 1:
        page = xmas.apply(page, xmas.sleigh_sound(ASSETS, sound_base))
    elif get_theme() == 2:    # манга-нуар: музыка и щелчки прежние, меняется только оформление
        page = noir.apply(page)
    return page
