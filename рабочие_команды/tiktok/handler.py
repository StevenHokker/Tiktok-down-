import asyncio
import os
import re
import shutil
import urllib.request
import urllib.parse
import urllib.error

SOURCE = 'TIKTOK_REGEX = re.compile(\n    r\'https?://(?:www\\.|vm\\.|vt\\.)?tiktok\\.com/[^\\s<>"\\\']+\',\n    re.IGNORECASE\n)\n\nprocessing = set()\n\n\nclass TikTokRedirectGuard(urllib.request.HTTPRedirectHandler):\n    ALLOWED_DOMAIN = "tiktok.com"\n\n    def redirect_request(self, req, fp, code, msg, headers, newurl):\n        parsed = urllib.parse.urlsplit(newurl)\n        host = (parsed.hostname or "").lower()\n\n        allowed = (\n            host == self.ALLOWED_DOMAIN\n            or host.endswith("." + self.ALLOWED_DOMAIN)\n        )\n\n        if parsed.scheme != "https" or not allowed:\n            raise urllib.error.HTTPError(\n                newurl, code, "Unsafe redirect blocked", headers, fp\n            )\n\n        return super().redirect_request(\n            req, fp, code, msg, headers, newurl\n        )\n\n\ndef resolve_url(url):\n    try:\n        parsed = urllib.parse.urlsplit(url)\n        host = (parsed.hostname or "").lower()\n\n        if not (\n            host == "tiktok.com"\n            or host.endswith(".tiktok.com")\n        ):\n            return url\n\n        opener = urllib.request.build_opener(TikTokRedirectGuard())\n        request = urllib.request.Request(\n            url,\n            headers={"User-Agent": "Mozilla/5.0"}\n        )\n\n        with opener.open(request, timeout=20) as response:\n            final_url = response.geturl()\n            final = urllib.parse.urlsplit(final_url)\n            final_host = (final.hostname or "").lower()\n\n            if (\n                final.scheme == "https"\n                and (\n                    final_host == "tiktok.com"\n                    or final_host.endswith(".tiktok.com")\n                )\n            ):\n                return final_url\n\n    except Exception:\n        pass\n\n    return url\n\n\n@client.on(events.NewMessage(outgoing=True))\nasync def handle_message(event):\n    text = event.raw_text or ""\n    urls = TIKTOK_REGEX.findall(text)\n\n    if not urls:\n        return\n\n    try:\n        await event.delete()\n    except Exception as error:\n        print(f"Не удалось удалить исходное сообщение: {error}")\n\n    for url in dict.fromkeys(urls):\n        if url in processing:\n            continue\n\n        processing.add(url)\n        status = None\n        temp_dir = None\n        filepath = None\n\n        try:\n            resolved_url = await asyncio.to_thread(resolve_url, url)\n\n            is_photo = "/photo/" in resolved_url.lower()\n\n            if is_photo:\n                status = await event.respond(\n                    "⏬ Скачиваю фотографии из TikTok..."\n                )\n\n                temp_dir, files = await asyncio.to_thread(\n                    download_photos, resolved_url\n                )\n\n                for index in range(0, len(files), 10):\n                    album = files[index:index + 10]\n\n                    await client.send_file(\n                        event.chat_id,\n                        album,\n                        caption="📥 Фото скачаны!" if index == 0 else None\n                    )\n\n            else:\n                status = await event.respond(\n                    "⏬ Скачиваю видео из TikTok..."\n                )\n\n                filepath = await asyncio.to_thread(\n                    download_video, url\n                )\n\n                await client.send_file(\n                    event.chat_id,\n                    filepath,\n                    caption="📥 Видео скачано!"\n                )\n\n        except Exception as error:\n            await event.respond(f"❌ Ошибка скачивания: {error}")\n\n        finally:\n            if filepath and os.path.exists(filepath):\n                os.remove(filepath)\n\n            if temp_dir:\n                shutil.rmtree(temp_dir, ignore_errors=True)\n\n            if status:\n                try:\n                    await status.delete()\n                except Exception:\n                    pass\n\n            processing.discard(url)\n\n\n\n'

def install_tiktok_handler(client, download_video, download_photos):
    namespace = {
        'client': client,
        'events': __import__('telethon').events,
        'asyncio': asyncio,
        'os': os,
        're': re,
        'shutil': shutil,
        'urllib': urllib,
        'download_video': download_video,
        'download_photos': download_photos,
    }
    exec(compile(SOURCE, 'tiktok_handler.py', 'exec'), namespace)
    return namespace
