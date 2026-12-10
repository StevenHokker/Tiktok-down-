#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Один раз настраивает GitHub Pages для страниц семейного древа.

  python -m publishing.setup_pages            создать репозиторий (если нет), ветку, залить звуки, включить Pages
  python -m publishing.setup_pages --private  то же, но репозиторий приватный (Pages для приватных нужен платный план)

Перед запуском в config.py (см. config.example.py) нужны GITHUB_TOKEN и GITHUB_REPO.
Токен: GitHub → Settings → Developer settings → Personal access tokens → Fine-grained.
Права: Contents (read/write), Pages (read/write), Administration (read/write: нужно только чтобы
создать репозиторий; если репозиторий уже есть, достаточно Contents и Pages).
Скрипт можно запускать повторно: уже готовое он не трогает.
"""

import argparse
import base64
import secrets
import sys

import requests

from publishing import github_pages as tp


def die(text):
    print("✗ " + text)
    sys.exit(1)


def call(method, path, token, **kw):
    return requests.request(method, tp.API + path, headers=tp._headers(token), timeout=tp.HTTP_TIMEOUT, **kw)


def main():
    ap = argparse.ArgumentParser(description="Настройка GitHub Pages для древа")
    ap.add_argument("--private", action="store_true", help="создать приватный репозиторий")
    args = ap.parse_args()

    s = tp.settings()
    if not s["token"]:
        die("В config.py не задан GITHUB_TOKEN")
    if "/" not in s["repo"]:
        die("В config.py GITHUB_REPO должен быть вида «владелец/репозиторий»")
    token, repo, branch = s["token"], s["repo"], s["branch"]
    owner, name = repo.split("/", 1)

    me = call("GET", "/user", token)
    if me.status_code != 200:
        die("GitHub не принял токен (код %s). Проверь GITHUB_TOKEN." % me.status_code)
    login = me.json()["login"]
    print("✓ Токен работает, аккаунт: %s" % login)

    # 1. репозиторий
    r = call("GET", "/repos/" + repo, token)
    if r.status_code == 404:
        body = {"name": name, "private": bool(args.private), "auto_init": True,
                "description": "Страницы семейного древа бота"}
        path = "/user/repos" if owner.lower() == login.lower() else "/orgs/%s/repos" % owner
        r = call("POST", path, token, json=body)
        if r.status_code not in (200, 201):
            die("Не удалось создать репозиторий (%s): %s" % (r.status_code, r.text[:200]))
        print("✓ Репозиторий создан: %s" % repo)
    elif r.status_code == 200:
        print("✓ Репозиторий найден: %s" % repo)
    else:
        die("Нет доступа к репозиторию (%s). Проверь права токена." % r.status_code)
    info = r.json()
    default = info.get("default_branch") or "main"

    # 2. ветка сайта
    if call("GET", "/repos/%s/branches/%s" % (repo, branch), token).status_code == 200:
        print("✓ Ветка %s уже есть" % branch)
    else:
        ref = call("GET", "/repos/%s/git/ref/heads/%s" % (repo, default), token)
        if ref.status_code != 200:                     # совсем пустой репозиторий: делаем первый коммит
            put = call("PUT", "/repos/%s/contents/README.md" % repo, token,
                       json={"message": "init", "content": base64.b64encode(b"# tree\n").decode("ascii")})
            if put.status_code not in (200, 201):
                die("Репозиторий пуст, первый коммит не вышел (%s)" % put.status_code)
            ref = call("GET", "/repos/%s/git/ref/heads/%s" % (repo, default), token)
        if ref.status_code != 200:
            die("Не нашёл основную ветку %s (%s)" % (default, ref.status_code))
        made = call("POST", "/repos/%s/git/refs" % repo, token,
                    json={"ref": "refs/heads/" + branch, "sha": ref.json()["object"]["sha"]})
        if made.status_code not in (200, 201):
            die("Не удалось создать ветку %s (%s): %s" % (branch, made.status_code, made.text[:200]))
        print("✓ Ветка %s создана" % branch)

    # 3. служебные файлы и звуки
    try:
        tp.put_file(".nojekyll", b"\n", "site: nojekyll", s)
        tp.put_file("index.html", "<!doctype html><meta charset=utf-8><title>·</title>".encode("utf-8"),
                    "site: index", s)
        tp.ensure_assets(s)
    except tp.PagesError as e:
        die(str(e))
    print("✓ Файлы сайта и звуки залиты")

    # 4. включаем Pages
    src = {"source": {"branch": branch, "path": "/"}}
    r = call("POST", "/repos/%s/pages" % repo, token, json=src)
    if r.status_code in (200, 201):
        print("✓ GitHub Pages включён")
    elif r.status_code == 409:
        call("PUT", "/repos/%s/pages" % repo, token, json=src)
        print("✓ GitHub Pages уже был включён, источник — ветка %s" % branch)
    else:
        print("! Pages не включился автоматически (%s). Включи вручную: репозиторий → Settings → Pages → "
              "Deploy from a branch → %s / (root)" % (r.status_code, branch))
        if info.get("private"):
            print("  Репозиторий приватный: Pages для приватных репозиториев доступен на платных планах.")

    print()
    print("Адрес сайта: %s" % tp.base_url(s))
    if not s["secret"]:
        print()
        print("В config.py не хватает PAGES_SECRET (из него считаются непредсказуемые адреса страниц).")
        print("Добавь строку и перезапусти бота:")
        print('PAGES_SECRET = "%s"' % secrets.token_hex(16))
    else:
        print("Готово. Перезапусти бота: /родословная пришлёт ссылку, страница будет обновляться сама.")
    print("Первая публикация сайта на GitHub занимает 1–3 минуты.")


if __name__ == "__main__":
    main()
