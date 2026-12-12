import base64, shutil, sys
from pathlib import Path
import requests
here = Path(__file__).parent; bot = Path.cwd()
if not (bot/"main.py").exists() or not (bot/"config.py").exists():
    sys.exit("Запустите из папки бота (где main.py и config.py)")
sys.path.insert(0, str(bot)); import config
for n in ("GITHUB_TOKEN", "GITHUB_REPO"):
    if not getattr(config, n, ""): sys.exit(f"В config.py не заполнено {n}")
db = getattr(config, "FIREBASE_URL", "") or input("Адрес базы Firebase (https://...): ").strip().rstrip("/")
key = getattr(config, "FIREBASE_SECRET", "") or input("Секрет базы Firebase: ").strip()
owner, repo = config.GITHUB_REPO.split("/")
base = (getattr(config, "PAGES_BASE_URL", "") or f"https://{owner.lower()}.github.io/{repo}").rstrip("/")
branch = getattr(config, "GITHUB_BRANCH", "") or "gh-pages"
for name, data in (("index.html", (here/"index.html").read_text("utf-8").replace("__DB__", db).encode()),
                   ("bg.png", (here/"bg.png").read_bytes())):
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/contents/court/{name}"
    h = {"Authorization": f"Bearer {config.GITHUB_TOKEN}"}
    old = requests.get(url, headers=h, params={"ref": branch}, timeout=30)
    body = {"message": "court site", "branch": branch, "content": base64.b64encode(data).decode()}
    if old.ok: body["sha"] = old.json()["sha"]
    requests.put(url, headers=h, json=body, timeout=30).raise_for_status()
    print("Загружено:", name)
if not getattr(config, "COURT_SITE", ""):
    with open("config.py", "a", encoding="utf-8") as f:
        f.write(f"\nFIREBASE_URL = {db!r}\nFIREBASE_SECRET = {key!r}\nCOURT_SITE = {base + '/court/'!r}\n")
shutil.copy(here/"court_web.py", bot/"fun_commands/court_web.py")
m = (bot/"main.py").read_text("utf-8")
if "court_web" not in m:
    shutil.copy(bot/"main.py", bot/"main.py.bak")
    mark = "\nregister_court(client)\n"
    if mark not in m: sys.exit("Не нашёл register_court(client) в main.py")
    (bot/"main.py").write_text(m.replace(mark, mark + "from fun_commands import court_web\ncourt_web.setup(client)\n"), "utf-8")
print("Готово. Сайт:", base + "/court/")
