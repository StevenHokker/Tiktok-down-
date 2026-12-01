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
    import queue
    import threading
    import time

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
        "--cookies", os.path.abspath("cookies.txt"),
        "--js-runtimes", "node",
        "--extractor-args", "youtube:player_client=web_embedded",
        "--no-warnings",
        "--newline",
        "--progress",
        "--progress-template",
        "download:%(progress)j",
        "--concurrent-fragments", "12",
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
    process = None
    lines = queue.Queue()
    reader = None

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1
        )

        def read_output():
            try:
                for line in process.stdout:
                    lines.put(line)
            finally:
                lines.put(None)

        reader = threading.Thread(
            target=read_output,
            daemon=True
        )
        reader.start()

        deadline = time.monotonic() + 900
        output_finished = False

        while not output_finished:
            remaining = deadline - time.monotonic()

            if remaining <= 0:
                raise TimeoutError(
                    "Скачивание YouTube превысило лимит 900 секунд."
                )

            try:
                line = lines.get(timeout=min(0.5, remaining))
            except queue.Empty:
                if process.poll() is not None and not reader.is_alive():
                    break
                continue

            if line is None:
                output_finished = True
                continue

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
                    "total": (
                        data.get("_total_bytes_str")
                        or data.get("_total_bytes_estimate_str", "")
                    )
                })

            except (ValueError, TypeError, KeyError) as error:
                errors.append(f"Ошибка разбора прогресса: {error}")

        remaining = deadline - time.monotonic()

        if remaining <= 0 and process.poll() is None:
            raise TimeoutError(
                "Скачивание YouTube превысило лимит 900 секунд."
            )

        return_code = process.wait(timeout=max(0.1, remaining))

        if return_code != 0:
            details = "\n".join(errors[-5:])
            raise RuntimeError(
                "yt-dlp завершился с ошибкой."
                + ("\n" + details if details else
                   " Проверь доступность видео и качество.")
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
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()

        shutil.rmtree(directory, ignore_errors=True)
        raise

    finally:
        if process is not None and process.stdout:
            process.stdout.close()

        if reader is not None:
            reader.join(timeout=2)


import asyncio
import shutil
from pathlib import Path
from telethon import events

SOURCE = '\n@client.on(events.NewMessage(\n    outgoing=True,\n    pattern=r"(?i)^/download(?:@\\w+)?(?:\\s|$)"\n))\nasync def handle_youtube_download(event):\n    import queue\n    import time\n\n    parts = (event.raw_text or "").strip().split(maxsplit=2)\n\n    if len(parts) != 3:\n        await event.reply(\n            "📥 Использование:\\n/download 720 ссылка\\n\\n"\n            "Доступно: 360, 480, 720, 1080, 1440, 2160"\n        )\n        return\n\n    quality, url = parts[1], parts[2]\n\n    if quality not in {"360", "480", "720", "1080", "1440", "2160"}:\n        await event.reply("❌ Неподдерживаемое разрешение.")\n        return\n\n    status = None\n    directory = None\n    latest = {}\n    progress_queue = queue.Queue()\n    download_started = time.monotonic()\n    download_finished = None\n    upload_started = None\n    upload_finished = None\n    download_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]\n    upload_frames = ["◐", "◓", "◑", "◒"]\n\n    def make_bar(percent, width=20, phase="download"):\n        percent = max(0.0, min(100.0, percent))\n        position = min(width - 1, round(percent * (width - 1) / 100))\n\n        frames = ["😮", "😶"]\n        offset = 0 if phase == "download" else 1\n        pacman = frames[int(time.monotonic() * 3 + offset) % 2]\n\n        return "━" * position + pacman + "·" * (width - position - 1)\n\n    def animate_download():\n        return download_frames[int(time.monotonic() * 3) % len(download_frames)]\n\n    def animate_upload_frame():\n        return upload_frames[int(time.monotonic() * 3) % len(upload_frames)]\n\n    def render_download():\n        try:\n            percent = float(\n                str(latest.get("percent", "0%")).replace("%", "").strip()\n            )\n        except (ValueError, TypeError):\n            percent = 0\n\n        percent = max(0, min(100, percent))\n\n        return (\n            f"📥 YouTube · {quality}p\\n\\n"\n            f"{make_bar(percent, phase="download")}  {percent:.1f}%\\n\\n"\n            f"⚡ {latest.get(\'speed\', \'расчёт...\')}\\n"\n            f"⏳ {latest.get(\'eta\', \'расчёт...\')}\\n"\n            f"📦 {latest.get(\'downloaded\', \'—\')} / {latest.get(\'total\', \'—\')}\\n\\n"\n            f"🟢 Скачивание {animate_download()}"\n        )\n\n    try:\n        await event.delete()\n        status = await event.respond(render_download())\n\n        task = asyncio.create_task(asyncio.to_thread(\n            download_youtube, url, quality, progress_queue\n        ))\n\n        last_edit = 0\n\n        while not task.done():\n            while True:\n                try:\n                    latest.update(progress_queue.get_nowait())\n                except queue.Empty:\n                    break\n\n            now = time.monotonic()\n\n            if now - last_edit >= 2:\n                try:\n                    await status.edit(render_download())\n                except Exception:\n                    pass\n                last_edit = now\n\n            await asyncio.sleep(0.5)\n\n        directory, filepath = await task\n        download_finished = time.monotonic()\n\n        while True:\n            try:\n                latest.update(progress_queue.get_nowait())\n            except queue.Empty:\n                break\n\n        file_size = Path(filepath).stat().st_size\n        uploaded = 0\n        last_uploaded = 0\n        last_speed_time = time.monotonic()\n        speed = 0.0\n        upload_started = time.monotonic()\n\n        def upload_progress(current, total):\n            nonlocal uploaded, last_uploaded, last_speed_time, speed\n\n            now = time.monotonic()\n            uploaded = current\n\n            elapsed = now - last_speed_time\n\n            if elapsed >= 1:\n                speed = max(0, current - last_uploaded) / elapsed\n                last_uploaded = current\n                last_speed_time = now\n\n        upload_state = {"done": False, "error": None}\n\n        async def animate_upload():\n            last_edit = 0\n\n            while not upload_state["done"]:\n                now = time.monotonic()\n                percent = uploaded * 100 / file_size if file_size else 0\n                speed_mb = speed / (1024 * 1024)\n\n                remaining = (\n                    (file_size - uploaded) / speed\n                    if speed > 0 else 0\n                )\n\n                eta = (\n                    time.strftime("%H:%M:%S", time.gmtime(remaining))\n                    if speed > 0 else "расчёт..."\n                )\n\n                message = (\n                    f"📤 YouTube · {quality}p\\n\\n"\n                    f"{make_bar(percent, phase="upload")}  {percent:.1f}%\\n\\n"\n                    f"⚡ {speed_mb:.2f} MB/s\\n"\n                    f"⏳ {eta}\\n"\n                    f"📦 {uploaded / 1048576:.1f} / {file_size / 1048576:.1f} MB\\n\\n"\n                    f"🔵 Отправка {animate_upload_frame()}"\n                )\n\n                if now - last_edit >= 2:\n                    try:\n                        await status.edit(message)\n                    except Exception:\n                        pass\n                    last_edit = now\n\n                await asyncio.sleep(0.5)\n\n        async def send_video():\n            try:\n                await client.send_file(\n                    event.chat_id,\n                    filepath,\n                    caption=f"📥 YouTube · {quality}p",\n                    supports_streaming=True,\n                    progress_callback=upload_progress\n                )\n            except Exception as error:\n                upload_state["error"] = error\n            finally:\n                upload_state["done"] = True\n\n        upload_task = asyncio.create_task(send_video())\n        animation_task = asyncio.create_task(animate_upload())\n\n        await upload_task\n        upload_finished = time.monotonic()\n\n        animation_task.cancel()\n        try:\n            await animation_task\n        except asyncio.CancelledError:\n            pass\n\n        if upload_state["error"]:\n            raise upload_state["error"]\n\n\n\n    except Exception as error:\n        message = str(error).replace("<", "").replace(">", "")\n        if status:\n            try:\n                await status.edit(f"❌ Ошибка:\\n{message[:1000]}")\n            except Exception:\n                await event.respond(f"❌ Ошибка:\\n{message[:1000]}")\n        else:\n            await event.respond(f"❌ Ошибка:\\n{message[:1000]}")\n\n    finally:\n        if directory:\n            shutil.rmtree(directory, ignore_errors=True)\n\n'

def install_youtube_handler(client, download_youtube):
    namespace = {
        'client': client,
        'events': events,
        'asyncio': asyncio,
        'Path': Path,
        'shutil': shutil,
        'download_youtube': download_youtube,
    }
    exec(compile(SOURCE, 'youtube_handler.py', 'exec'), namespace)
    return namespace
