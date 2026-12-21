"""Подключает /q и /qq. Запускать из папки бота. Повторный запуск безопасен."""
from pathlib import Path

PATCHES = (
    ("main.py", "register_weather(client)\n",
     "register_weather(client)\nfrom fun_commands.qsticker import register_qsticker\nregister_qsticker(client)\n",
     "register_qsticker"),
    # /q2, /q3... считаются командой /q: права, антиспам и журнал действуют и на них
    ("main.py", 'command = parts[0].split("@")[0].lower() if parts else ""\n',
     'command = parts[0].split("@")[0].lower() if parts else ""\n'
     '    command = re.sub(r"^/q\\d+$", "/q", command)\n',
     'r"^/q\\d+$"'),
    ("permissions/rights_view.py", '"/амелиус")),', '"/амелиус", "/q", "/qq")),', '"/qq"'),
)

files = {}                  # путь -> [исходный текст, новый текст]
for name, old, new, mark in PATCHES:
    path = Path(name)
    if not path.is_file():
        raise SystemExit(f"Нет файла {name}: запусти из папки бота.")
    if path not in files:
        text = path.read_text(encoding="utf-8")
        files[path] = [text, text]
    text = files[path][1]
    if mark in text:
        print(f"{name}: уже подключено")
    elif text.count(old) != 1:
        raise SystemExit(f"{name}: не нашёл место для вставки, файлы не изменены.")
    else:
        files[path][1] = text.replace(old, new)

todo = [(path, before, after) for path, (before, after) in files.items() if before != after]

for path, before, after in todo:
    Path(str(path) + ".bak").write_text(before, encoding="utf-8")
    path.write_text(after, encoding="utf-8")
    print(f"{path}: обновлён (копия {path}.bak)")
