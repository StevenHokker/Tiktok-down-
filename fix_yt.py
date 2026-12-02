import glob, sys

files = glob.glob("*/youtube/__init__.py")
if not files:
    sys.exit("Не найден youtube/__init__.py. Запусти из папки проекта.")
path = files[0]
s = open(path, encoding="utf-8").read()

old1 = '        "--extractor-args", "youtube:player_client=web_embedded",\n'
old2 = '''    cookies_path = os.path.abspath("cookies.txt")

    if os.path.isfile(cookies_path):
        command[3:3] = ["--cookies", cookies_path]
'''
new2 = '''    from pathlib import Path
    cookies_path = Path(__file__).resolve().parents[2] / "cookies.txt"

    if cookies_path.is_file():
        command[3:3] = ["--cookies", str(cookies_path)]
    else:
        command[3:3] = [
            "--extractor-args", "youtube:player_client=web_embedded"
        ]
'''
if old1 not in s or old2 not in s:
    sys.exit("Код уже изменён или отличается. Ничего не трогаю.")
s = s.replace(old1, "").replace(old2, new2)
open(path, "w", encoding="utf-8").write(s)
print("Готово:", path)
