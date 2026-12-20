# -*- coding: utf-8 -*-
"""Проверка публикации древа на GitHub Pages:  python -m publishing.check_pages

Что проверяется:
  1. SITE_DIR — git-репозиторий, есть remote origin, нет незапушенных коммитов и неотправленных правок;
  2. страницы c/<slug>/index.html лежат локально;
  3. те же страницы реально отдаются с SITE_URL (HTTP 200) и это свежая версия:
     есть схема, эффекты (buildFx) и, если в кэше есть фото, аватарки (<image class="avi">);
  4. если в config.py заданы GITHUB_TOKEN и GITHUB_REPO — статус последней сборки Pages.

Код выхода 0 — всё хорошо, 1 — есть проблемы.
"""
import subprocess
import sys
from pathlib import Path

try:
    import requests
except ImportError:                                   # pragma: no cover
    requests = None

from publishing import site_sync as sp

try:
    import config
except ImportError:                                   # pragma: no cover
    config = None

LIMIT = 6          # сколько страниц проверять по сети


def git(site, *args):
    return subprocess.run(["git", "-C", str(site), *args], capture_output=True, text=True, timeout=60)


def say(ok, text):
    print(("✅ " if ok else "❌ ") + text)
    return ok


def check_git(site):
    good = say((site / ".git").is_dir(), "SITE_DIR %s — git-репозиторий" % site)
    if not good:
        return False
    origin = git(site, "remote", "get-url", "origin")
    good &= say(origin.returncode == 0, "origin: %s" % (origin.stdout.strip() or "не задан"))
    dirty = git(site, "status", "--porcelain").stdout.strip()
    good &= say(not dirty, "нет неотправленных правок" if not dirty else "есть незакоммиченные файлы (сайт ещё не пересобран?)")
    git(site, "fetch", "origin", "main")
    ahead = git(site, "rev-list", "--count", "origin/main..HEAD").stdout.strip() or "?"
    good &= say(ahead == "0", "все коммиты на GitHub" if ahead == "0" else "не запушено коммитов: %s" % ahead)
    last = git(site, "log", "-1", "--format=%cd · %s", "--date=format:%Y-%m-%d %H:%M").stdout.strip()
    print("   последний коммит: %s" % (last or "—"))
    return good


def check_pages_api():
    token, repo = getattr(config, "GITHUB_TOKEN", ""), getattr(config, "GITHUB_REPO", "")
    if not (requests and token and repo):
        return True
    head = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}
    try:
        r = requests.get("https://api.github.com/repos/%s/pages/builds/latest" % repo, headers=head, timeout=20)
    except Exception as e:
        return say(False, "GitHub API недоступен: %s" % e)
    if r.status_code != 200:
        return say(False, "статус сборки Pages: HTTP %d (Pages включены? ветка main, папка /)" % r.status_code)
    data = r.json()
    ok = data.get("status") == "built"
    return say(ok, "сборка Pages: %s%s" % (data.get("status"), "" if ok else " · " + str((data.get("error") or {}).get("message", ""))))


def check_urls(site):
    base = sp.SITE_URL
    if not base:
        return say(False, "SITE_URL не задан в config.py — адрес сайта неизвестен")
    if requests is None:
        return say(False, "нет библиотеки requests (pip install requests)")
    files = sorted((site / "c").rglob("*.html")) if (site / "c").is_dir() else []
    if not say(bool(files), "локально страниц: %d" % len(files)):
        return False
    files.sort(key=lambda p: (p.name != "index.html", str(p)))
    good = True
    for path in files[:LIMIT]:
        rel = path.relative_to(site).as_posix()
        url = "%s/%s" % (base, rel)
        raw_local = path.read_bytes()
        local = raw_local.decode("utf-8", errors="replace")
        try:
            r = requests.get(url, timeout=25, headers={"Cache-Control": "no-cache"})
        except Exception as e:
            good &= say(False, "%s — не открылась (%s)" % (rel, e))
            continue
        if r.status_code != 200:
            good &= say(False, "%s — HTTP %d (Pages ещё собирает сайт или выключены)" % (rel, r.status_code))
            continue
        live = r.content.decode("utf-8", errors="replace")      # кодировку не угадываем: страница в UTF-8
        same = r.content == raw_local
        fresh = 'id="tree"' in live and "buildFx" in live
        photos_local, photos_live = local.count('class="avi"'), live.count('class="avi"')
        problems = []
        if 'id="tree"' not in live:
            problems.append("нет схемы")
        if "buildFx" not in live:
            problems.append("старая версия без эффектов")
        if photos_live != photos_local:
            problems.append("аватарок на сайте %d, локально %d" % (photos_live, photos_local))
        if not same and not problems:
            problems.append("отличается от локального файла (идёт публикация?)")
        good &= say(not problems and fresh, "%s — HTTP 200, %d КБ, аватарок: %d%s"
                    % (rel, len(r.content) // 1024, photos_live, "" if not problems else " · " + "; ".join(problems)))
    print("   проверено по сети: %d из %d" % (min(LIMIT, len(files)), len(files)))
    return good


def main():
    site = Path(sp.SITE_DIR).expanduser()
    print("Сайт: %s\nКаталог: %s\n" % (sp.SITE_URL or "(SITE_URL не задан)", site))
    results = [check_git(site)] if site.exists() else [say(False, "каталог %s не найден" % site)]
    if site.exists():
        results += [check_urls(site), check_pages_api()]
    ok = all(results)
    print("\n" + ("🟢 ПУБЛИКАЦИЯ В ПОРЯДКЕ" if ok else "🔴 ЕСТЬ ПРОБЛЕМЫ (см. ❌ выше)"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
