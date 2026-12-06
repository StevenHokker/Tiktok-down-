# -*- coding: utf-8 -*-
"""Автогит: если push не удался, следующая синхронизация теперь допушивает уже сделанный коммит.

Раньше после сбоя push коммит оставался только локально: следующий проход не видел изменений,
не пушил и честно сообщал «успешно». Запуск из папки проекта: python patch_autogit.py"""
import shutil
from pathlib import Path

p = Path("tools/site_publish.py")
s = p.read_text(encoding="utf-8").replace("\r\n", "\n")

START = '            _git(site, "add", "-A")\n'
END = '            _state["fp"] = fp\n'
NEW = '''            _git(site, "add", "-A")
            if _git(site, "diff", "--cached", "--quiet").returncode != 0:
                done = _git(site, "commit", "-m", "tree " + time.strftime("%Y-%m-%d %H:%M"))
                if done.returncode != 0:
                    log.warning("git commit: %s", (done.stderr or done.stdout).strip()[:300])
                    return False
            if _needs_push(site):                  # и свежий коммит, и недопушенный после сбоя
                pushed = _git(site, "push", "origin", "main")
                if pushed.returncode != 0:
                    log.warning("git push не удался: %s",
                                (pushed.stderr or pushed.stdout).strip()[:300])
                    return False
                log.info("Сайт обновлён: страниц %d", len(pages))
'''
HELPER = '''def _needs_push(site):
    """Есть коммиты, которых нет в origin/main (или origin/main ещё ни разу не пушили)."""
    if _git(site, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        return False                               # коммитов ещё нет
    ahead = _git(site, "rev-list", "--count", "origin/main..HEAD")
    if ahead.returncode != 0:
        return True                                # origin/main нет: первый push
    return ahead.stdout.strip() not in ("", "0")


'''

if "def _needs_push" in s:
    print("уже исправлено")
    raise SystemExit(0)
a, b = s.find(START), s.find(END)
if a < 0 or b < a or s.count("def sync_site(") != 1:
    raise SystemExit("не нашёл блок git в sync_site — пришлите файл tools/site_publish.py")
s = s[:a] + NEW + s[b:]
s = s.replace("def sync_site():", HELPER + "def sync_site():", 1)
shutil.copy2(p, str(p) + ".bak_autogit")
p.write_text(s, encoding="utf-8")
print("готово")
