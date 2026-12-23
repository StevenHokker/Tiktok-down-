"""Отправка видео и аудио: крупные файлы уходят в Telegram несколькими частями сразу.

Telethon сам отправляет части по очереди и ждёт ответа на каждую. Если
параллельная отправка не удалась, файл уходит обычным способом.
"""
import asyncio
import json
import os
import secrets
import subprocess

from administration.bot_logging import get_logger

log = get_logger("upload")

PART_SIZE = 512 * 1024
WORKERS = 4
MIN_SIZE = 10 * 1024 * 1024  # меньше этого Telegram считает файл «маленьким»


async def upload_parallel(client, path, progress_callback=None):
    from telethon.tl import functions, types

    size = os.path.getsize(path)
    total = (size + PART_SIZE - 1) // PART_SIZE
    file_id = secrets.randbits(62)
    next_part = sent = 0

    with open(path, "rb") as stream:
        async def worker():
            nonlocal next_part, sent
            while next_part < total:
                part = next_part
                next_part += 1
                stream.seek(part * PART_SIZE)
                data = stream.read(PART_SIZE)
                if not await client(functions.upload.SaveBigFilePartRequest(
                        file_id, part, total, data)):
                    raise RuntimeError("Telegram не принял часть файла")
                sent += len(data)
                if progress_callback:
                    progress_callback(sent, size)

        tasks = [asyncio.ensure_future(worker()) for _ in range(WORKERS)]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    return types.InputFileBig(file_id, total, os.path.basename(path))


def probe(path):
    """Длительность и размеры через ffprobe; {} если не получилось."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,width,height", "-of", "json", path],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        data = json.loads(out)
        info = {"duration": int(float(data["format"]["duration"]))}
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video" and stream.get("width"):
                info.update(w=stream["width"], h=stream["height"])
                break
        return info
    except Exception:
        return {}


def _attributes(path, info):
    from telethon.tl import types

    name, ext = os.path.splitext(os.path.basename(path))
    if ext.lower() in (".m4a", ".mp3"):
        return [types.DocumentAttributeAudio(duration=info["duration"], title=name)]
    if "w" in info:
        return [types.DocumentAttributeVideo(
            duration=info["duration"], w=info["w"], h=info["h"],
            supports_streaming=True)]
    return None


async def send_media(client, chat_id, path, caption, progress_callback=None):
    options = {"caption": caption, "supports_streaming": True,
               "progress_callback": progress_callback}
    info = await asyncio.to_thread(probe, path)
    if info:
        attributes = _attributes(path, info)
        if attributes:
            options["attributes"] = attributes

    file = path
    if os.path.getsize(path) > MIN_SIZE:
        try:
            file = await upload_parallel(client, path, progress_callback)
        except Exception:
            log.warning("Параллельная отправка не удалась, отправляю обычным способом",
                        exc_info=True)

    return await client.send_file(chat_id, file, **options)
