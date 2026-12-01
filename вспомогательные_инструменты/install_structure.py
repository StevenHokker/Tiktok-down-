from pathlib import Path
from datetime import datetime
import shutil
import sys
import py_compile

ROOT = Path(__file__).resolve().parent
BACKUP = ROOT / (
    "backup_structure_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)

required = [
    "main.py",
    "downloader.py",
    "youtube.py",
    "tiktok_handler.py",
    "youtube_handler.py",
]

for name in required:
    if not (ROOT / name).is_file():
        print(f"ОШИБКА: отсутствует {name}. Перенос отменён.")
        sys.exit(1)

for folder in ("tiktok", "youtube"):
    if (ROOT / folder).exists():
        print(f"ОШИБКА: папка {folder}/ уже существует.")
        print("Ничего не изменено. Нужна отдельная проверка.")
        sys.exit(1)

BACKUP.mkdir()

changed = [
    "main.py",
    "downloader.py",
    "youtube.py",
    "tiktok_handler.py",
    "youtube_handler.py",
]

for name in changed:
    shutil.copy2(ROOT / name, BACKUP / name)

try:
    # Создаём пакеты
    for folder in ("tiktok", "youtube"):
        path = ROOT / folder
        path.mkdir()
        (path / "__init__.py").write_text(
            '"""Модули загрузчика."""\n',
            encoding="utf-8"
        )

    # Переносим оригинальные реализации
    shutil.copy2(ROOT / "downloader.py",
                 ROOT / "tiktok" / "downloader.py")

    shutil.copy2(ROOT / "tiktok_handler.py",
                 ROOT / "tiktok" / "handler.py")

    shutil.copy2(ROOT / "youtube.py",
                 ROOT / "youtube" / "downloader.py")

    shutil.copy2(ROOT / "youtube_handler.py",
                 ROOT / "youtube" / "handler.py")

    # Совместимость со старыми импортами
    (ROOT / "downloader.py").write_text(
        "from рабочие_команды.tiktok.downloader import download_video, download_photos\n",
        encoding="utf-8"
    )

    (ROOT / "youtube.py").write_text(
        "from youtube.downloader import download_youtube\n",
        encoding="utf-8"
    )

    (ROOT / "tiktok_handler.py").write_text(
        "from рабочие_команды.tiktok.handler import install_tiktok_handler\n",
        encoding="utf-8"
    )

    (ROOT / "youtube_handler.py").write_text(
        "from youtube.handler import install_youtube_handler\n",
        encoding="utf-8"
    )

    # Обновляем импорты главного файла
    main = ROOT / "main.py"
    source = main.read_text(encoding="utf-8")

    replacements = {
        "from downloader import download_video, download_photos":
        "from рабочие_команды.tiktok.downloader import download_video, download_photos",

        "from рабочие_команды.youtube import download_youtube":
        "from youtube.downloader import download_youtube",

        "from tiktok_handler import install_tiktok_handler":
        "from рабочие_команды.tiktok.handler import install_tiktok_handler",

        "from youtube_handler import install_youtube_handler":
        "from youtube.handler import install_youtube_handler",
    }

    for old, new in replacements.items():
        if old not in source:
            raise RuntimeError(f"Не найден ожидаемый импорт: {old}")
        source = source.replace(old, new, 1)

    source = source.replace(
        '("TikTok: видео и фото", "downloader")',
        '("TikTok: видео и фото", "tiktok.downloader")'
    )
    source = source.replace(
        '("YouTube: скачивание", "youtube")',
        '("YouTube: скачивание", "youtube.downloader")'
    )

    main.write_text(source, encoding="utf-8")

    # Проверяем синтаксис
    files = [
        ROOT / "main.py",
        ROOT / "downloader.py",
        ROOT / "youtube.py",
        ROOT / "tiktok_handler.py",
        ROOT / "youtube_handler.py",
        ROOT / "tiktok" / "downloader.py",
        ROOT / "tiktok" / "handler.py",
        ROOT / "youtube" / "downloader.py",
        ROOT / "youtube" / "handler.py",
    ]

    for file in files:
        py_compile.compile(str(file), doraise=True)
        print("OK:", file.relative_to(ROOT))

    print("\n🟢 СТРУКТУРА УСПЕШНО СОЗДАНА")
    print("Резервная копия:", BACKUP.name)

except Exception as error:
    print("\n🔴 ОШИБКА:", error)
    print("Восстанавливаю исходные файлы...")

    for name in changed:
        shutil.copy2(BACKUP / name, ROOT / name)

    for folder in ("tiktok", "youtube"):
        shutil.rmtree(ROOT / folder, ignore_errors=True)

    print("Исходные файлы восстановлены.")
    sys.exit(1)
