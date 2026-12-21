"""Подключает /q и /qq. Запускать из папки бота. Повторный запуск безопасен."""
from pathlib import Path

PATCHES = (
    # аккаунт бота остаётся «в сети», чтобы не тормозить после переключения в приложении
    ("main.py", "    start_auto_backup()\n",
     "    start_auto_backup()\n    from internals.keep_online import start_keep_online\n"
     "    start_keep_online(client)\n", "start_keep_online"),
    ("main.py", "register_weather(client)\n",
     "register_weather(client)\nfrom fun_commands.qsticker import register_qsticker\nregister_qsticker(client)\n",
     "register_qsticker"),
    # /q2, /q3... считаются командой /q: права, антиспам и журнал действуют и на них
    ("main.py", 'command = parts[0].split("@")[0].lower() if parts else ""\n',
     'command = parts[0].split("@")[0].lower() if parts else ""\n'
     '    command = re.sub(r"^/q\\d+$", "/q", command)\n',
     'r"^/q\\d+$"'),
    # расширенные символы в статистике
    ("fun_commands/stat_cards.py", 'def clean(text):\n    return _EMOJI_RE.sub("", text or "").strip()\n',
     'def clean(text):\n    from internals import glyphs\n    return glyphs.clean(text)\n', "glyphs.clean"),
    ("fun_commands/stat_cards.py", "        self.d = ImageDraw.Draw(self.im)\n",
     "        from internals import glyphs\n        self.d = glyphs.draw_on(self.im)\n", "glyphs.draw_on(self.im)"),
    ("fun_commands/stat_cards.py", "    ImageDraw.Draw(im).text((w / 2,",
     "    from internals import glyphs\n    glyphs.draw_on(im).text((w / 2,", "glyphs.draw_on(im)"),
    ("fun_commands/chat_stats.py", 'def _clean(text):\n    return _EMOJI_RE.sub("", text or "").strip()\n',
     'def _clean(text):\n    from internals import glyphs\n    return glyphs.clean(text)\n', "glyphs.clean"),
    ("fun_commands/engrave/text.py", 'def clean(text):\n    return _EMOJI_RE.sub("", text or "").strip()\n',
     'def clean(text):\n    from internals import glyphs\n    return glyphs.clean(text)\n', "glyphs.clean"),
    ("fun_commands/engrave/text.py", 'self._d = ImageDraw.Draw(Image.new("L", (4, 4)))',
     'from internals import glyphs\n        self._d = glyphs.draw_on(Image.new("L", (4, 4)))', "glyphs.draw_on(Image"),
    ("fun_commands/engrave/text.py", "        d = ImageDraw.Draw(im)\n",
     "        from internals import glyphs\n        d = glyphs.draw_on(im)\n", "glyphs.draw_on(im)"),
    ("fun_commands/engrave/photo.py", '    d = ImageDraw.Draw(img)\n    ch = (name or "?").strip()[:1].upper() or "?"\n',
     '    from internals import glyphs\n    d = glyphs.draw_on(img)\n'
     '    ch = next((c for c in name or "" if c.isalnum()), "?").upper()\n', "glyphs.draw_on(img)"),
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
