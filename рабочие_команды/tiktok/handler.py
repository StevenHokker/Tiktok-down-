import asyncio
import os
import re
import shutil
import urllib.request
import urllib.parse
import urllib.error

TIKTOK_REGEX = re.compile(
    r'https?://(?:www\.|vm\.|vt\.)?tiktok\.com/[^\s<>"\']+',
    re.IGNORECASE
)

processing = set()


class TikTokRedirectGuard(urllib.request.HTTPRedirectHandler):
    ALLOWED_DOMAIN = "tiktok.com"

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urllib.parse.urlsplit(newurl)
        host = (parsed.hostname or "").lower()

        allowed = (
            host == self.ALLOWED_DOMAIN
            or host.endswith("." + self.ALLOWED_DOMAIN)
        )

        if parsed.scheme != "https" or not allowed:
            raise urllib.error.HTTPError(
                newurl, code, "Unsafe redirect blocked", headers, fp
            )

        return super().redirect_request(
            req, fp, code, msg, headers, newurl
        )


def resolve_url(url):
    try:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()

        if not (
            host == "tiktok.com"
            or host.endswith(".tiktok.com")
        ):
            return url

        opener = urllib.request.build_opener(TikTokRedirectGuard())
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        with opener.open(request, timeout=20) as response:
            final_url = response.geturl()
            final = urllib.parse.urlsplit(final_url)
            final_host = (final.hostname or "").lower()

            if (
                final.scheme == "https"
                and (
                    final_host == "tiktok.com"
                    or final_host.endswith(".tiktok.com")
                )
            ):
                return final_url

    except Exception:
        pass

    return url


def install_tiktok_handler(client, download_video, download_photos):
    """Регистрирует обработчик ссылок TikTok."""
    from telethon import events

    @client.on(events.NewMessage(outgoing=True))
    async def handle_message(event):
        text = event.raw_text or ""
        urls = TIKTOK_REGEX.findall(text)

        if not urls:
            return

        try:
            await event.delete()
        except Exception as error:
            print(f"Не удалось удалить исходное сообщение: {error}")

        for url in dict.fromkeys(urls):
            if url in processing:
                continue

            processing.add(url)
            status = None
            temp_dir = None
            filepath = None

            try:
                resolved_url = await asyncio.to_thread(resolve_url, url)

                is_photo = "/photo/" in resolved_url.lower()

                if is_photo:
                    status = await event.respond(
                        "⏬ Скачиваю фотографии из TikTok..."
                    )

                    temp_dir, files = await asyncio.to_thread(
                        download_photos, resolved_url
                    )

                    for index in range(0, len(files), 10):
                        album = files[index:index + 10]

                        await client.send_file(
                            event.chat_id,
                            album,
                            caption="📥 Фото скачаны!" if index == 0 else None
                        )

                else:
                    status = await event.respond(
                        "⏬ Скачиваю видео из TikTok..."
                    )

                    filepath = await asyncio.to_thread(
                        download_video, url
                    )

                    await client.send_file(
                        event.chat_id,
                        filepath,
                        caption="📥 Видео скачано!"
                    )

            except Exception as error:
                await event.respond(f"❌ Ошибка скачивания: {error}")

            finally:
                if filepath and os.path.exists(filepath):
                    os.remove(filepath)

                if temp_dir:
                    shutil.rmtree(temp_dir, ignore_errors=True)

                if status:
                    try:
                        await status.delete()
                    except Exception:
                        pass

                processing.discard(url)

    return {
        'client': client,
        'events': events,
        'handle_message': handle_message,
        'TIKTOK_REGEX': TIKTOK_REGEX,
        'processing': processing,
        'resolve_url': resolve_url,
        'download_video': download_video,
        'download_photos': download_photos,
    }
