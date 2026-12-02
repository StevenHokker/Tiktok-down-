import os
import sys
import glob
import json
import subprocess
import tempfile
import shutil
from urllib.parse import urlsplit
from config import DOWNLOAD_DIR, MAX_FILE_SIZE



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

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    directory = tempfile.mkdtemp(prefix="youtube_", dir=DOWNLOAD_DIR)

    # Любой лучший формат; ограничение по разрешению задаёт сортировка.
    # res считается по меньшей стороне, поэтому Shorts (вертикальные)
    # и ролики без точного разрешения тоже находятся. H.264/AAC в
    # приоритете: они проигрываются везде в Telegram.
    fmt = "bv*+ba/b"
    sort = f"res:{height},vcodec:h264,acodec:aac"

    command = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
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
        "--format-sort", sort,
        "--merge-output-format", "mp4",
        "--max-filesize", str(MAX_FILE_SIZE),
        "--output", os.path.join(directory, "%(id)s.%(ext)s"),
        url
    ]

    from pathlib import Path
    cookies_path = Path(__file__).resolve().parents[2] / "cookies.txt"

    if cookies_path.is_file():
        command[3:3] = ["--cookies", str(cookies_path)]
    else:
        command[3:3] = [
            "--extractor-args", "youtube:player_client=web_embedded"
        ]

    if shutil.which("node"):
        command[3:3] = ["--js-runtimes", "node"]

    errors = []
    too_big = False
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

            if "larger than max-filesize" in line:
                too_big = True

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
            if too_big:
                raise RuntimeError(
                    "Видео превышает лимит "
                    + f"{MAX_FILE_SIZE / 1024 ** 3:.1f}".replace(".", ",")
                    + " ГБ."
                )

            raise RuntimeError("Готовый видеофайл не найден.")

        filepath = max(files, key=os.path.getsize)

        if os.path.getsize(filepath) > MAX_FILE_SIZE:
            raise RuntimeError(
                "Видео превышает лимит "
                + f"{MAX_FILE_SIZE / 1024 ** 3:.1f}".replace(".", ",")
                + " ГБ."
            )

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

YOUTUBE_SEMAPHORE = asyncio.Semaphore(1)


def install_youtube_handler(client, download_youtube):
    """Регистрирует команду /download."""

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"(?i)^/download(?:@\w+)?(?:\s|$)"
    ))
    async def handle_youtube_download(event):
        import queue
        import time

        parts = (event.raw_text or "").strip().split(maxsplit=2)

        if len(parts) != 3:
            await event.reply(
                "📥 Использование:\n/download 720 ссылка\n\n"
                "Доступно: 360, 480, 720, 1080, 1440, 2160"
            )
            return

        quality, url = parts[1], parts[2]

        if quality not in {"360", "480", "720", "1080", "1440", "2160"}:
            await event.reply("❌ Неподдерживаемое разрешение.")
            return

        status = None
        directory = None
        latest = {}
        progress_queue = queue.Queue()
        download_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        upload_frames = ["◐", "◓", "◑", "◒"]

        def make_bar(percent, width=20, phase="download"):
            percent = max(0.0, min(100.0, percent))
            position = min(width - 1, round(percent * (width - 1) / 100))

            frames = ["😮", "😶"]
            offset = 0 if phase == "download" else 1
            pacman = frames[int(time.monotonic() * 3 + offset) % 2]

            return "━" * position + pacman + "·" * (width - position - 1)

        def animate_download():
            return download_frames[int(time.monotonic() * 3) % len(download_frames)]

        def animate_upload_frame():
            return upload_frames[int(time.monotonic() * 3) % len(upload_frames)]

        def render_download():
            try:
                percent = float(
                    str(latest.get("percent", "0%")).replace("%", "").strip()
                )
            except (ValueError, TypeError):
                percent = 0

            percent = max(0, min(100, percent))

            return (
                f"📥 YouTube · {quality}p\n\n"
                f"{make_bar(percent, phase="download")}  {percent:.1f}%\n\n"
                f"⚡ {latest.get('speed', 'расчёт...')}\n"
                f"⏳ {latest.get('eta', 'расчёт...')}\n"
                f"📦 {latest.get('downloaded', '—')} / {latest.get('total', '—')}\n\n"
                f"🟢 Скачивание {animate_download()}"
            )

        try:
            await event.delete()
            status = await event.respond(render_download())

            async def run_download():
                async with YOUTUBE_SEMAPHORE:
                    return await asyncio.to_thread(
                        download_youtube, url, quality, progress_queue
                    )

            task = asyncio.create_task(run_download())

            last_edit = 0

            while not task.done():
                while True:
                    try:
                        latest.update(progress_queue.get_nowait())
                    except queue.Empty:
                        break

                now = time.monotonic()

                if now - last_edit >= 2:
                    try:
                        await status.edit(render_download())
                    except Exception:
                        pass
                    last_edit = now

                await asyncio.sleep(0.5)

            directory, filepath = await task

            while True:
                try:
                    latest.update(progress_queue.get_nowait())
                except queue.Empty:
                    break

            file_size = Path(filepath).stat().st_size
            uploaded = 0
            last_uploaded = 0
            last_speed_time = time.monotonic()
            speed = 0.0

            def upload_progress(current, total):
                nonlocal uploaded, last_uploaded, last_speed_time, speed

                now = time.monotonic()
                uploaded = current

                elapsed = now - last_speed_time

                if elapsed >= 1:
                    speed = max(0, current - last_uploaded) / elapsed
                    last_uploaded = current
                    last_speed_time = now

            upload_state = {"done": False, "error": None}

            async def animate_upload():
                last_edit = 0

                while not upload_state["done"]:
                    now = time.monotonic()
                    percent = uploaded * 100 / file_size if file_size else 0
                    speed_mb = speed / (1024 * 1024)

                    remaining = (
                        (file_size - uploaded) / speed
                        if speed > 0 else 0
                    )

                    eta = (
                        time.strftime("%H:%M:%S", time.gmtime(remaining))
                        if speed > 0 else "расчёт..."
                    )

                    message = (
                        f"📤 YouTube · {quality}p\n\n"
                        f"{make_bar(percent, phase="upload")}  {percent:.1f}%\n\n"
                        f"⚡ {speed_mb:.2f} MB/s\n"
                        f"⏳ {eta}\n"
                        f"📦 {uploaded / 1048576:.1f} / {file_size / 1048576:.1f} MB\n\n"
                        f"🔵 Отправка {animate_upload_frame()}"
                    )

                    if now - last_edit >= 2:
                        try:
                            await status.edit(message)
                        except Exception:
                            pass
                        last_edit = now

                    await asyncio.sleep(0.5)

            async def send_video():
                try:
                    await client.send_file(
                        event.chat_id,
                        filepath,
                        caption=f"📥 YouTube · {quality}p",
                        supports_streaming=True,
                        progress_callback=upload_progress
                    )
                except Exception as error:
                    upload_state["error"] = error
                finally:
                    upload_state["done"] = True

            upload_task = asyncio.create_task(send_video())
            animation_task = asyncio.create_task(animate_upload())

            await upload_task

            animation_task.cancel()
            try:
                await animation_task
            except asyncio.CancelledError:
                pass

            if upload_state["error"]:
                raise upload_state["error"]



        except Exception as error:
            message = str(error).replace("<", "").replace(">", "")
            if status:
                try:
                    await status.edit(f"❌ Ошибка:\n{message[:1000]}")
                except Exception:
                    await event.respond(f"❌ Ошибка:\n{message[:1000]}")
            else:
                await event.respond(f"❌ Ошибка:\n{message[:1000]}")

        finally:
            if directory:
                shutil.rmtree(directory, ignore_errors=True)

    return {
        'client': client,
        'events': events,
        'asyncio': asyncio,
        'Path': Path,
        'shutil': shutil,
        'handle_youtube_download': handle_youtube_download,
        'download_youtube': download_youtube,
    }
