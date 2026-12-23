import os
import sys
import glob
import time
import importlib.util
from pathlib import Path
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



ATTEMPTS = 3
PERMANENT_ERRORS = ("private", "removed", "not available", "status code 10204",
                    "unsupported url", "log in")
COOKIES = Path(__file__).resolve().parents[2] / "cookies.txt"


class NotAVideo(Exception):
    """По ссылке не видео, а слайд-шоу из фото."""


def download_video(url):
    url = _validate_tiktok_url(url)
    base_options = {
        "format": ("best[vcodec^=h264][ext=mp4]/best[vcodec^=avc][ext=mp4]/"
                   "best[ext=mp4]/best"),
        "outtmpl": os.path.join(DOWNLOAD_DIR, OUTTMPL_NAME),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_FILE_SIZE,
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 8,
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "socket_timeout": 20,
    }

    use_aria = shutil.which("aria2c") is not None

    import yt_dlp   # тяжёлый импорт: только при первом скачивании

    for attempt in range(1, ATTEMPTS + 1):
        options = dict(base_options)
        # aria2c только в первой попытке: если дело в нём, дальше без него.
        if use_aria and attempt == 1:
            options.update({
                "external_downloader": "aria2c",
                "external_downloader_args": {
                    "aria2c": ["-x", "8", "-s", "8", "-k", "1M"]
                },
            })
        # cookies нужны редко (вход, возраст): пробуем их в конце.
        if attempt == ATTEMPTS and COOKIES.is_file():
            options["cookiefile"] = str(COOKIES)

        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
            break
        except Exception as error:
            low = str(error).lower()
            hopeless = any(k in low for k in PERMANENT_ERRORS) and not COOKIES.is_file()
            if attempt == ATTEMPTS or hopeless:
                raise
            log.warning("Попытка %d не удалась: %s", attempt, error)
            time.sleep(attempt * 2)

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

    if info.get("vcodec") == "none":
        os.remove(filepath)
        raise NotAVideo("Это слайд-шоу, а не видео")

    if os.path.getsize(filepath) > MAX_FILE_SIZE:
        os.remove(filepath)
        raise Exception("Видео слишком большое для отправки")

    return filepath


def download_photos(url):
    url = _validate_tiktok_url(url)
    temp_dir = tempfile.mkdtemp(prefix=TIKTOK_PHOTOS_TMP_PREFIX, dir=DOWNLOAD_DIR)

    try:
        # Через тот же Python: так gallery-dl находится и в .venv без активации.
        if importlib.util.find_spec("gallery_dl"):
            program = [sys.executable, "-m", "gallery_dl"]
        else:
            program = ["gallery-dl"]

        try:
            result = subprocess.run(
                program + ["--retries", "5", "--http-timeout", "20",
                           "-D", temp_dir, url],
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
