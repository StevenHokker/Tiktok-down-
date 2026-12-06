# -*- coding: utf-8 -*-
"""Правит tools/site_publish.py: страницы ссылаются на звук (sound_base), звук кладётся в <сайт>/assets/."""
import re, shutil, sys
from pathlib import Path

p = Path("tools/site_publish.py")
s = p.read_text(encoding="utf-8")
orig = s

s = s.replace('build_html(common)', 'build_html(common, sound_base=SITE_URL or None)')
s = s.replace('build_html(graph)', 'build_html(graph, sound_base=SITE_URL or None)')

FUNC = '''def _sync_assets(site):
    """Кладёт звуки в <сайт>/assets/ (страницы ссылаются на них, а не вшивают base64).

    Устаревшие треки убираем, чтобы они не лежали в репозитории зря."""
    from fun_commands.tree_pages import ASSETS, ASSET_FILES
    out = site / "assets"
    out.mkdir(parents=True, exist_ok=True)
    for name in ASSET_FILES:
        try:
            data = (ASSETS / name).read_bytes()
        except OSError:
            log.warning("Нет файла звука %s: страницы будут без него", name)
            continue
        path = out / name
        if not (path.is_file() and path.read_bytes() == data):
            path.write_bytes(data)
    for old in out.glob("*.mp3"):
        if old.name not in ASSET_FILES:
            old.unlink()


'''
if "def _sync_assets" not in s:
    if s.count("def _git(") != 1:
        sys.exit("не нашёл def _git( — пришлите файл")
    s = s.replace("def _git(", FUNC + "def _git(")

if "    _sync_assets(site)\n" not in s:
    m = re.search(r'^(\s+)root = site / "c"\n', s, re.M)
    if not m:
        sys.exit('не нашёл строку root = site / "c" в sync_site — пришлите файл')
    ind = m.group(1)
    s = s[:m.start()] + f"{ind}if SITE_URL:\n{ind}    _sync_assets(site)\n" + s[m.start():]

if s == orig:
    print("уже исправлено")
else:
    shutil.copy2(p, str(p) + ".bak_sound")
    p.write_text(s, encoding="utf-8")
    print("готово")
