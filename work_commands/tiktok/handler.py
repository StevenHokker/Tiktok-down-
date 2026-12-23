import asyncio
import os
import re
import shutil
import time
import urllib.request
import urllib.parse
import urllib.error

from administration.bot_logging import get_logger
from internals import bot_settings, chat_limits, fast_upload
from work_commands.tiktok.downloader import NotAVideo
from work_commands.tiktok.links import TIKTOK_REGEX, is_post, is_short, normalize

log = get_logger("tiktok")

processing = set()

URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _short(url):
    """Ссылка для лога: без лишней длины."""
    return url if len(url) <= 120 else url[:117] + "…"


def safe_error(error):
    """
    Текст ошибки без ссылок.

    Ответ бота исходящий, и ссылка TikTok в нём снова запустила бы
    обработчик (бесконечный цикл), поэтому ссылки вырезаются.
    """
    text = URL_RE.sub("[ссылка]", str(error) or type(error).__name__)
    text = TIKTOK_REGEX.sub("[ссылка]", text)
    return text[:500]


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

    except Exception as error:
        log.debug("Не удалось раскрыть ссылку %s: %s", _short(url), error)

    return url


def tiktok_command(chat_id, arg):
    arg = (arg or "").lower()
    if arg in ("выкл", "off"):
        bot_settings.set_tiktok(chat_id, False)
    elif arg in ("вкл", "on"):
        bot_settings.set_tiktok(chat_id, True)
    state = "включён" if bot_settings.tiktok_on(chat_id) else "выключен"
    return f"📥 Загрузчик TikTok в этом чате {state}.\n/tiktok вкл · /tiktok выкл"


def install_tiktok_handler(client, download_video, download_photos):
    """Регистрирует обработчик ссылок TikTok."""
    from telethon import events

    @client.on(events.NewMessage(
        pattern=r"(?i)^/(?:tiktok|тикток)(?:@\w+)?(?:\s+(\S+))?\s*$"
    ))
    async def handle_tiktok_toggle(event):
        await event.reply(tiktok_command(event.chat_id, event.pattern_match.group(1)))

    @client.on(events.NewMessage(outgoing=True))
    async def handle_message(event):
        text = event.raw_text or ""
        urls = [u for u in dict.fromkeys(TIKTOK_REGEX.findall(text)) if is_post(u)]

        if not urls or not bot_settings.tiktok_on(event.chat_id):
            return

        # Ссылки, которые уже качаются, пропускаем, но сообщение не удаляем.
        fresh = [url for url in urls if url not in processing]

        if not fresh:
            return

        all_ok = True

        for url in fresh:
            if url in processing:
                continue

            processing.add(url)
            started = time.monotonic()
            log.info("Скачиваю %s (чат %s)", _short(url), event.chat_id)
            status = None
            queue_status = None
            temp_dir = None
            filepath = None

            try:
                if chat_limits.busy("tiktok", event.chat_id):
                    queue_status = await event.respond(
                        "⏳ В очереди на скачивание..."
                    )

                async with chat_limits.slot("tiktok", event.chat_id):
                    if queue_status:
                        try:
                            await queue_status.delete()
                        except Exception:
                            pass
                        queue_status = None

                    resolved_url = normalize(url)
                    if is_short(resolved_url):
                        resolved_url = normalize(
                            await asyncio.to_thread(resolve_url, resolved_url))

                    is_photo = "/photo/" in resolved_url.lower()
                    status = await event.respond(
                        "⏬ Скачиваю фотографии из TikTok..." if is_photo
                        else "⏬ Скачиваю видео из TikTok..."
                    )

                    # Тип по ссылке бывает неверным: не вышло одно, пробуем другое.
                    if not is_photo:
                        try:
                            filepath = await asyncio.to_thread(
                                download_video, resolved_url)
                        except Exception as error:
                            try:
                                temp_dir, files = await asyncio.to_thread(
                                    download_photos, resolved_url)
                            except Exception:
                                raise error
                            is_photo = True
                    else:
                        try:
                            temp_dir, files = await asyncio.to_thread(
                                download_photos, resolved_url)
                        except Exception as error:
                            try:
                                filepath = await asyncio.to_thread(
                                    download_video,
                                    resolved_url.replace("/photo/", "/video/"))
                            except NotAVideo:
                                raise error
                            is_photo = False

                    if is_photo:
                        for index in range(0, len(files), 10):
                            await client.send_file(
                                event.chat_id,
                                files[index:index + 10],
                                caption="📥 Фото скачаны!" if index == 0 else None
                            )
                        log.info("Фото отправлены: %d шт., %.1f с",
                                 len(files), time.monotonic() - started)
                    else:
                        await fast_upload.send_media(
                            client, event.chat_id, filepath,
                            caption="📥 Видео скачано!",
                        )
                        log.info("Видео отправлено: %.1f МБ, %.1f с",
                                 os.path.getsize(filepath) / 1048576,
                                 time.monotonic() - started)

            except Exception as error:
                all_ok = False
                log.error(
                    "Не удалось скачать %s: %s",
                    _short(url), safe_error(error), exc_info=True,
                )
                await event.respond(
                    f"❌ Ошибка скачивания: {safe_error(error)}"
                )

            finally:
                if filepath and os.path.exists(filepath):
                    os.remove(filepath)

                if temp_dir:
                    shutil.rmtree(temp_dir, ignore_errors=True)

                for item in (status, queue_status):
                    if item:
                        try:
                            await item.delete()
                        except Exception:
                            pass

                processing.discard(url)

        # Исходное сообщение удаляем только после успеха:
        # при ошибке ссылка остаётся в чате, её можно повторить.
        if all_ok:
            try:
                await event.delete()
            except Exception as error:
                log.warning("Не удалось удалить исходное сообщение: %s", error)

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
