import os
import re
import asyncio
import shutil
import urllib.request

from telethon import TelegramClient, events
from config import API_ID, API_HASH, SESSION_NAME
from downloader import download_video, download_photos

client = TelegramClient(SESSION_NAME, API_ID, API_HASH)

from pidor import register_pidor
register_pidor(client)

from predictions import register_predictions
register_predictions(client)

from court import register_court
register_court(client)

from reputation import register_reputation
register_reputation(client)

TIKTOK_REGEX = re.compile(
    r'https?://(?:www\.|vm\.|vt\.)?tiktok\.com/[^\s<>"\']+',
    re.IGNORECASE
)

processing = set()


def resolve_url(url):
    try:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        with urllib.request.urlopen(request, timeout=20) as response:
            return response.geturl()

    except Exception:
        return url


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


async def main():
    await client.start()

    me = await client.get_me()

    print("=" * 35)
    print("📥 TIKTOK DOWNLOADER ЗАПУЩЕН")
    print(f"👤 Аккаунт: {me.first_name}")
    print("🔎 Ожидаю ссылки TikTok...")
    print("=" * 35)

    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 БОТ ОСТАНОВЛЕН ПОЛЬЗОВАТЕЛЕМ")
