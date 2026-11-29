import os
import sys
import glob
import json
import subprocess
import tempfile
import shutil
from urllib.parse import urlsplit
from config import MAX_FILE_SIZE


def download_youtube(url, height, progress_queue):
    allowed = {"360", "480", "720", "1080", "1440", "2160"}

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

    os.makedirs("downloads", exist_ok=True)
    directory = tempfile.mkdtemp(prefix="youtube_", dir="downloads")

    fmt = (
        f"bestvideo[height={height}]+bestaudio/"
        f"best[height={height}]"
    )

    command = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--js-runtimes", "node",
        "--extractor-args", "youtube:player_client=web_embedded",
        "--no-warnings",
        "--newline",
        "--progress",
        "--progress-template",
        "download:%(progress)j",
        "--concurrent-fragments", "8",
        "--retries", "3",
        "--fragment-retries", "3",
        "--file-access-retries", "3",
        "--format", fmt,
        "--merge-output-format", "mp4",
        "--max-filesize", str(MAX_FILE_SIZE),
        "--output", os.path.join(directory, "%(id)s.%(ext)s"),
        url
    ]

    errors = []
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        for line in process.stdout:
            line = line.strip()
            if "ERROR:" in line or "WARNING:" in line:
                errors.append(line)

            if not line.startswith("download:"):
                continue

            try:
                data = json.loads(line[len("download:"):])
                progress_queue.put({
                    "percent": data.get("_percent_str", "0%"),
                    "speed": data.get("_speed_str", "расчёт..."),
                    "eta": data.get("_eta_str", "расчёт..."),
                    "downloaded": data.get("_downloaded_bytes_str", ""),
                    "total": data.get("_total_bytes_str") or
                             data.get("_total_bytes_estimate_str", "")
                })
            except Exception:
                pass

        return_code = process.wait(timeout=900)

        if return_code != 0:
            details = "\\n".join(errors[-5:])
            raise RuntimeError(
                "yt-dlp завершился с ошибкой."
                + ("\\n" + details if details else " Проверь доступность видео и качество.")
            )

        files = [
            p for p in glob.glob(os.path.join(directory, "*"))
            if os.path.isfile(p)
            and not p.endswith((".part", ".ytdl"))
        ]

        if not files:
            raise RuntimeError("Готовый видеофайл не найден.")

        filepath = max(files, key=os.path.getsize)

        if os.path.getsize(filepath) > MAX_FILE_SIZE:
            raise RuntimeError("Видео превышает лимит 1,9 ГБ.")

        return directory, filepath

    except Exception:
        if 'process' in locals() and process.poll() is None:
            process.kill()
            process.wait()
        shutil.rmtree(directory, ignore_errors=True)
        raise
