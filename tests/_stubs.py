"""Подготовка окружения для тестов: тесты не требуют config.py, сети и Telegram."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = tempfile.mkdtemp(prefix="bot_tests_")

# Выбранная тема живёт в theme.json проекта: тестам она не должна влиять, поэтому файл подменяем на временный.
from internals import theme as _theme  # noqa: E402
_theme.THEME_FILE = Path(_TMP) / "theme.json"

# Подменяем config всегда: реальные ключи и папки в тестах не нужны.
config = types.ModuleType("config")
config.API_ID = 1
config.API_HASH = "test"
config.SESSION_NAME = "test"
config.DOWNLOAD_DIR = str(Path(_TMP) / "downloads")
config.MAX_FILE_SIZE = 10 * 1024 * 1024
sys.modules["config"] = config

# Тяжёлые библиотеки подставляем, только если они не установлены.
for name in ("telethon", "telethon.events", "telethon.errors", "yt_dlp"):
    try:
        __import__(name)
    except ImportError:
        sys.modules[name] = mock.MagicMock()


def _has_cairosvg():
    try:
        import cairosvg  # noqa: F401
        return True
    except Exception:       # нет модуля или нет системной libcairo
        return False


needs_cairosvg = unittest.skipUnless(_has_cairosvg(), "нет cairosvg (pip install cairosvg, нужна libcairo)")
