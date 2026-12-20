import os
import glob
import subprocess
import tempfile
import shutil
import urllib.parse

from config import DOWNLOAD_DIR, MAX_FILE_SIZE
from administration.bot_logging import get_logger
from internals.download_naming import OUTTMPL_NAME, TIKTOK_PHOTOS_TMP_PREFIX

log = get_logger("tiktok")

os.makedirs(DOWNLOAD_DIR, exist_ok=True)


def _validate_tiktok_url(url):
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()

    if parsed.scheme != "https" or not (
        host == "tiktok.com"
        or host.endswith(".tiktok.com")
    ):
        raise ValueError("Разрешены только HTTPS-ссылки TikTok.")

    if parsed.username or parsed.password:
        raise ValueError("Некорректная ссылка.")

    return url



def download_video(url):
    url = _validate_tiktok_url(url)
    base_options = {
        "format": "best[vcodec^=avc1][ext=mp4]/best[ext=mp4]/best",
        "outtmpl": os.path.join(DOWNLOAD_DIR, OUTTMPL_NAME),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_FILE_SIZE,
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 8,
    }

    options = dict(base_options)
    use_aria = shutil.which("aria2c") is not None

    if use_aria:
        options.update({
            "external_downloader": "aria2c",
            "external_downloader_args": {
                "aria2c": ["-x", "8", "-s", "8", "-k", "1M"]
            },
        })

    import yt_dlp   # тяжёлый импорт: только при первом скачивании

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception as error:
        # Повторяем без aria2c только если сбой связан именно с ним.
        # Приватное/удалённое видео второй раз качать бессмысленно.
        if not (use_aria and "aria2c" in str(error).lower()):
            raise

        log.warning("aria2c не справился, качаю встроенным загрузчиком: %s", error)

        with yt_dlp.YoutubeDL(base_options) as ydl:
            info = ydl.extract_info(url, download=True)

    if not info:
        raise Exception("TikTok не вернул данные о видео")

    video_id = info.get("id")

    if not video_id:
        raise Exception("Не удалось определить ID видео")

    files = [
        path
        for path in glob.glob(os.path.join(DOWNLOAD_DIR, str(video_id) + "_*.*"))
        if not path.endswith((".part", ".ytdl", ".temp"))
    ]

    if not files:
        # При превышении max_filesize yt-dlp не падает, а пропускает файл.
        size = info.get("filesize") or info.get("filesize_approx") or 0

        if size and size > MAX_FILE_SIZE:
            raise Exception("Видео слишком большое для отправки")

        raise Exception("Не удалось найти скачанное видео")

    filepath = max(files, key=os.path.getmtime)

    if os.path.getsize(filepath) > MAX_FILE_SIZE:
        os.remove(filepath)
        raise Exception("Видео слишком большое для отправки")

    return filepath


def download_photos(url):
    url = _validate_tiktok_url(url)
    temp_dir = tempfile.mkdtemp(prefix=TIKTOK_PHOTOS_TMP_PREFIX, dir=DOWNLOAD_DIR)

    try:
        try:
            result = subprocess.run(
                ["gallery-dl", "-D", temp_dir, url],
                capture_output=True,
                text=True,
                timeout=600,
            )
        except FileNotFoundError:
            raise Exception("gallery-dl не установлен")
        except subprocess.TimeoutExpired:
            raise Exception("Скачивание фото превысило лимит 600 секунд")

        extensions = (".jpg", ".jpeg", ".png", ".webp", ".gif")
        files = []

        for root, dirs, filenames in os.walk(temp_dir):
            for filename in filenames:
                if filename.lower().endswith(extensions):
                    filepath = os.path.join(root, filename)

                    if os.path.getsize(filepath) <= MAX_FILE_SIZE:
                        files.append(filepath)

        files.sort()

        if not files:
            error = (result.stderr or "").strip() or (result.stdout or "").strip()
            raise Exception(
                error[-500:] if error else "Не удалось скачать фотографии"
            )

        return temp_dir, files

    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
