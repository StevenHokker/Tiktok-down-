"""Убирает с сайта старую музыку, старые стили/скрипты и страницы древ, которые бот больше не обновляет.

    python -m publishing.clean_site            # только показать список
    python -m publishing.clean_site --delete   # удалить
"""
import sys
from pathlib import Path
from urllib.parse import quote

import requests

from publishing import github_pages
from tree_site.page import site_assets
from publishing import site_sync


# та же пустая заглушка, которую кладёт в корень publishing/setup_pages.py
STUB = "<!doctype html><meta charset=utf-8><title>·</title>".encode("utf-8")


def find_stale(files, pages, assets):
    """Что удалить. Трогаем только assets/ (музыка, tree-*) и страницы в t/ и c/."""
    out = []
    for path in files:
        folder, _, name = path.rpartition("/")
        if folder == "assets":
            if (name.endswith(".mp3") or name.startswith("tree-")) and name not in assets:
                out.append(path)
        elif path.startswith(("t/", "c/")) and path.endswith(".html") and path not in pages:
            out.append(path)
    return sorted(out)


def current():
    pages = set()
    if github_pages.enabled():
        pages |= {github_pages.page_path(chat, key) + "index.html"
                  for chat, key, _user, _fp in github_pages._registered()}
    if site_sync.PUBLISH_SITE and site_sync.SITE_URL:
        pages |= set(site_sync._build_pages())
    return pages, set(github_pages.ASSET_FILES) | set(site_assets())


def main(delete):
    pages, assets = current()
    use_api = github_pages.enabled()
    if use_api:
        s = github_pages.settings()
        repo = "%s/repos/%s" % (github_pages.API, s["repo"])
        headers = github_pages._headers(s["token"])
        got = requests.get("%s/git/trees/%s?recursive=1" % (repo, quote(s["branch"])),
                           headers=headers, timeout=60)
        got.raise_for_status()
        shas = {x["path"]: x["sha"] for x in got.json()["tree"] if x["type"] == "blob"}
        files = list(shas)
    else:
        site = Path(site_sync.SITE_DIR).expanduser()
        if not (site / ".git").is_dir():
            sys.exit("Не настроен ни GITHUB_TOKEN, ни git-папка сайта SITE_DIR.")
        site_sync._git(site, "pull", "--rebase")
        files = [p.relative_to(site).as_posix() for p in site.rglob("*")
                 if p.is_file() and ".git" not in p.parts]

    stale = find_stale(files, pages, assets)
    # старая страница древа в корне сайта: не удаляем, а заменяем пустой заглушкой
    if "index.html" in files:
        old_root = (shas["index.html"] != github_pages._blob_sha(STUB) if use_api
                    else (site / "index.html").read_bytes() != STUB)
        if old_root:
            stale.append("index.html")
    print("\n".join(stale) or "Лишних файлов нет.")
    print("\nК удалению: %d, актуальных страниц: %d" % (len(stale), len(pages)))
    other = [f for f in files if f.endswith((".html", ".mp3")) and f != "index.html" and not f.startswith(("t/", "c/", "assets/"))]
    if other:
        print("\nНе трогаю (проверьте сами):\n" + "\n".join(other))
    if not delete or not stale:
        return
    for path in stale:
        if path == "index.html":
            if use_api:
                github_pages.put_file(path, STUB, "cleanup: " + path, s)
            else:
                (site / path).write_bytes(STUB)
        elif use_api:
            done = requests.delete("%s/contents/%s" % (repo, quote(path)), headers=headers, timeout=60,
                                   json={"message": "cleanup: " + path, "sha": shas[path], "branch": s["branch"]})
            done.raise_for_status()
        else:
            (site / path).unlink()
    if not use_api:
        for args in (("add", "-A"), ("commit", "-m", "cleanup"), ("push",)):
            done = site_sync._git(site, *args)
            if done.returncode:
                sys.exit("git %s не удался: %s" % (args[0], done.stderr.strip()[:300]))
    print("✅ Удалено. Сайт обновится через 1–2 минуты.")


if __name__ == "__main__":
    main("--delete" in sys.argv)
