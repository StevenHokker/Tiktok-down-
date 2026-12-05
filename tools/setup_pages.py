# -*- coding: utf-8 -*-
"""Одноразовая настройка GitHub Pages: спрашивает репозиторий и токен, проверяет, пишет в config.py."""

import getpass
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fun_commands import tree_pages  # noqa: E402

INDEX = ('<!DOCTYPE html><meta charset="utf-8"><meta name="robots" content="noindex">'
         '<body style="background:#0a0507;color:#b0949c;font-family:Georgia;text-align:center;padding:20vh 16px">'
         'Здесь ничего нет. Открой ссылку из чата.')


def main():
    config = ROOT / "config.py"
    if not config.exists():
        raise SystemExit("Нет config.py в папке бота.")
    repo = input("Репозиторий для страниц (логин/название): ").strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo):
        raise SystemExit("Нужен формат логин/название.")
    token = getpass.getpass("Токен GitHub (при вставке не отображается): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+", token):
        raise SystemExit("Это не похоже на токен.")
    try:
        tree_pages.upload(repo, token, "index.html", INDEX)
    except Exception as e:
        code = getattr(getattr(e, "response", None), "status_code", type(e).__name__)
        raise SystemExit(f"Не получилось записать в репозиторий (ответ: {code}). "
                         "Проверь название и право Contents: Read and write.")
    lines = [x for x in config.read_text(encoding="utf-8").splitlines()
             if not x.startswith(("GITHUB_PAGES_REPO", "GITHUB_PAGES_TOKEN"))]
    lines += [f'GITHUB_PAGES_REPO = "{repo}"', f'GITHUB_PAGES_TOKEN = "{token}"']
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Готово. Адрес:", tree_pages.page_url(repo, ""))


if __name__ == "__main__":
    main()
