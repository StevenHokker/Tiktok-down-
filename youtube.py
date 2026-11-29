
import os
import re
import sys
import glob
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from config import MAX_FILE_SIZE


def download_youtube(url, height):
    allowed = {
        "360", "480", "720", "1080", "1440", "2160"
    }

    if str(height) not in allowed:
        raise ValueError("Неподдерживаемое разрешение.")

    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()

    if parsed.scheme != "https" or not (
        host == "youtube.com"
        or host.endswith(".youtube.com")
        or host == "youtu.be"
    ):
        raise ValueError("Разрешены только ссылки YouTube.")

    directory = tempfile.mkdtemp(prefix="youtube_", dir="downloads")

    fmt = (
        f"bestvideo[height={height}]+bestaudio/"
        f"best[height={height}]"
    )

    command = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--no-warnings",
        "--concurrent-fragments", "8",
        "--retries", "5",
        "--fragment-retries", "5",
        "--file-access-retries", "3",
        "--format", fmt,
        "--merge-output-format", "mp4",
        "--max-filesize", str(MAX_FILE_SIZE),
        "--output", os.path.join(directory, "%(id)s.%(ext)s"),
        url
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=900
        )

        if result.returncode != 0:
            error = (result.stderr or result.stdout or "Неизвестная ошибка")
            raise RuntimeError(error[-1200:])

        files = [
            p for p in glob.glob(os.path.join(directory, "*"))
            if os.path.isfile(p)
            and not p.endswith((".part", ".ytdl"))
        ]

        if not files:
            raise RuntimeError("YouTube не вернул готовый видеофайл.")

        filepath = max(files, key=os.path.getsize)

        if os.path.getsize(filepath) > MAX_FILE_SIZE:
            raise RuntimeError("Видео превышает лимит 1,9 ГБ.")

        return directory, filepath

    except Exception:
        import shutil
        shutil.rmtree(directory, ignore_errors=True)
        raise
