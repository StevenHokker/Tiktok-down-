# -*- coding: utf-8 -*-
"""Публикация HTML-древа на GitHub Pages. Выключено, пока в config.py нет репозитория и токена."""

import base64
import hashlib
import hmac
import logging

import requests

log = logging.getLogger(__name__)
API = "https://api.github.com"


def _settings():
    try:
        import config
    except ImportError:
        return "", ""
    return (str(getattr(config, "GITHUB_PAGES_REPO", "") or "").strip(),
            str(getattr(config, "GITHUB_PAGES_TOKEN", "") or "").strip())


def enabled():
    return all(_settings())


def page_name(key, token):
    """Имя файла: одно и то же для того же древа, без id чата в открытом виде."""
    return hmac.new(token.encode(), key.encode(), hashlib.sha256).hexdigest()[:24] + ".html"


def page_url(repo, path):
    owner, name = repo.split("/", 1)
    host = f"{owner.lower()}.github.io"
    if name.lower() == host:
        return f"https://{host}/{path}"
    return f"https://{host}/{name}/{path}"


def upload(repo, token, path, text):
    """Создаёт или обновляет файл в репозитории (GitHub Contents API)."""
    url = f"{API}/repos/{repo}/contents/{path}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    body = {"message": "update tree", "content": base64.b64encode(text.encode("utf-8")).decode()}
    old = requests.get(url, headers=headers, timeout=20)
    if old.status_code == 200:
        body["sha"] = old.json()["sha"]
    elif old.status_code != 404:
        old.raise_for_status()
    requests.put(url, headers=headers, json=body, timeout=40).raise_for_status()


def publish(page, key):
    """Ссылка на опубликованную страницу или None (тогда бот отправит только файл)."""
    repo, token = _settings()
    if not (repo and token):
        return None
    try:
        path = "t/" + page_name(key, token)
        upload(repo, token, path, page)
        version = hashlib.sha256(page.encode("utf-8")).hexdigest()[:8]
        return page_url(repo, path) + "?v=" + version
    except Exception as e:                         # токен в лог не попадает
        log.warning("Древо не опубликовано на GitHub Pages: %s", type(e).__name__)
        return None
