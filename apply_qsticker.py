"""Подключает /q и /qq. Запускать из папки бота. Повторный запуск безопасен."""
from pathlib import Path

PATCHES = (
    ("main.py", "register_weather(client)\n",
     "register_weather(client)\nfrom fun_commands.qsticker import register_qsticker\nregister_qsticker(client)\n",
     "register_qsticker"),
    ("permissions/rights_view.py", '"/амелиус")),', '"/амелиус", "/q", "/qq")),', '"/qq"'),
)

todo = []
for name, old, new, mark in PATCHES:
    path = Path(name)
    if not path.is_file():
        raise SystemExit(f"Нет файла {name}: запусти из папки бота.")
    text = path.read_text(encoding="utf-8")
    if mark in text:
        print(f"{name}: уже подключено")
    elif text.count(old) != 1:
        raise SystemExit(f"{name}: не нашёл место для вставки, файлы не изменены.")
    else:
        todo.append((path, text, text.replace(old, new)))

for path, before, after in todo:
    Path(str(path) + ".bak").write_text(before, encoding="utf-8")
    path.write_text(after, encoding="utf-8")
    print(f"{path}: обновлён (копия {path}.bak)")
