# Скопируй в config.py и впиши свои данные.
# Получить API_ID и API_HASH: https://my.telegram.org
API_ID = 0
API_HASH = ""
SESSION_NAME = "session"

DOWNLOAD_DIR = "downloads"
MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024  # максимальный размер файла в байтах

# Уровень логов: DEBUG, INFO, WARNING, ERROR (необязательно, по умолчанию INFO)
LOG_LEVEL = "INFO"

# Как аккаунт отображается в списке устройств Telegram (необязательно).
# Если не указать, Telethon использует свои значения по умолчанию.
# Лучше писать правду о своём устройстве, а не выдумывать.
# DEVICE_MODEL = "Pixel 8"
# SYSTEM_VERSION = "Android 15"
# APP_VERSION = "Telethon 1.46.0"

# ── Страницы древа на GitHub Pages (необязательно) ──────────────────────────
# Без этих настроек древо уходит HTML-файлом (на iPhone он часто открывается в просмотрщике без JavaScript).
# С ними /семья и /родословная присылают ссылку, а страница обновляется сама, когда в чате
# появляются новые браки, дети и другие ветви. Первичная настройка: python -m tools.setup_pages
# GITHUB_TOKEN = ""                 # fine-grained токен: Contents + Pages (read/write)
# GITHUB_REPO = "владелец/репозиторий"
# PAGES_SECRET = ""                 # любая длинная случайная строка: из неё считаются адреса страниц
# GITHUB_BRANCH = "gh-pages"        # ветка сайта
# PAGES_BASE_URL = ""               # свой домен вместо https://владелец.github.io/репозиторий
# PAGES_REFRESH_SEC = 30            # как часто проверять, изменилась ли семья
