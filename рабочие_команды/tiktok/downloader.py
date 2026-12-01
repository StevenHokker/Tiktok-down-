import os
import glob
import subprocess
import tempfile
import shutil
import urllib.parse
import uuid
import yt_dlp

from config import DOWNLOAD_DIR, MAX_FILE_SIZE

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
        "format": "best[ext=mp4]/best",
        "outtmpl": os.path.join(DOWNLOAD_DIR, "%(id)s_%(epoch)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_FILE_SIZE,
        "merge_output_format": "mp4",
        "concurrent_fragment_downloads": 8,
    }

    options = dict(base_options)
    options.update({
        "external_downloader": "aria2c",
        "external_downloader_args": {
            "aria2c": ["-x", "8", "-s", "8", "-k", "1M"]
        },
    })

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception:
        with yt_dlp.YoutubeDL(base_options) as ydl:
            info = ydl.extract_info(url, download=True)

    video_id = info.get("id")
    files = glob.glob(os.path.join(DOWNLOAD_DIR, video_id + ".*"))

    if not files:
        raise Exception("Не удалось найти скачанное видео")

    filepath = max(files, key=os.path.getmtime)

    if os.path.getsize(filepath) > MAX_FILE_SIZE:
        os.remove(filepath)
        raise Exception("Видео слишком большое для отправки")

    return filepath


def download_photos(url):
    url = _validate_tiktok_url(url)
    temp_dir = tempfile.mkdtemp(prefix="tiktok_photos_", dir=DOWNLOAD_DIR)

    try:
        result = subprocess.run(
            ["gallery-dl", "-D", temp_dir, url],
            capture_output=True,
            text=True,
            timeout=600,
            check=True
        )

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
            error = result.stderr.strip() or result.stdout.strip()
            raise Exception(error or "Не удалось скачать фотографии")

        return temp_dir, files

    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
