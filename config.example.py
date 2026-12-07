# Скопируй в config.py и впиши свои данные.
# Получить API_ID и API_HASH: https://my.telegram.org
API_ID = 0
API_HASH = ""
SESSION_NAME = "session"

DOWNLOAD_DIR = "downloads"
MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024  # максимальный размер файла в байтах

# Уровень логов: DEBUG, INFO, WARNING, ERROR (необязательно, по умолчанию INFO)
LOG_LEVEL = "INFO"

# Подмена случайных символов в исходящих сообщениях на похожие (а -> a, о -> o и т.п.).
HOMOGLYPHS_ENABLED = True
HOMOGLYPHS_COUNT = 2  # сколько символов подменять в каждом сообщении

# /семья и /родословная: False = присылать HTML-файл (по умолчанию), True = ссылку на сайт.
TREE_SEND_LINK = False

# Как аккаунт отображается в списке устройств Telegram (необязательно).
# Если не указать, Telethon использует свои значения по умолчанию.
# Лучше писать правду о своём устройстве, а не выдумывать.
# DEVICE_MODEL = "Pixel 8"
# SYSTEM_VERSION = "Android 15"
# APP_VERSION = "Telethon 1.46.0"

# ── Сайт с древами через git (необязательно, нужен только при TREE_SEND_LINK = True) ──
# PUBLISH_SITE = True               # автопубликация сайта при изменении браков и родни
# SITE_DIR = "~/site"               # локальный git-репозиторий сайта (с remote origin)
# SITE_URL = ""                     # адрес сайта без «/» в конце, например https://имя.github.io/репо
# SITE_SALT = "family-tree"         # из неё считаются адреса страниц: поменяй на свою строку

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


# Мусоросборник (tools/trash_collector.py), необязательно; флаги командной строки важнее:
# TRASH_DL_HOURS = 6        # возраст готовых загрузок, часов
# TRASH_TMP_HOURS = 1       # возраст недокачанного и временных папок, часов
# TRASH_LOG_MAX_MB = 5      # лог больше этого размера обрезается
# TRASH_BAK_DAYS = 0        # убирать ручные .bak старше N дней (0 - только показывать)
# TRASH_KEEP_HOURS = 48     # сколько хранить корзину .trash/
