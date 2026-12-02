import asyncio
import sys
import time
from pathlib import Path

from telethon import TelegramClient, events
from config import API_ID, API_HASH, SESSION_NAME
from рабочие_команды.tiktok.downloader import download_video, download_photos
from рабочие_команды.youtube import download_youtube

client = TelegramClient(
    SESSION_NAME,
    API_ID,
    API_HASH,
    device_model="Xiaomi Poco F6",
    system_version="Android 16",
    app_version="Telethon 1.46.0",
    lang_code="ru",
    system_lang_code="ru-RU"
)

from права_и_доступы.access_control import install_access_control
_access_runtime = install_access_control(globals(), client)
globals().update(_access_runtime)

from развлекательные_команды.pidor import register_pidor
register_pidor(client)

from развлекательные_команды.predictions import register_predictions
register_predictions(client)

from развлекательные_команды.court import register_court
register_court(client)

from развлекательные_команды.warcrime import register_warcrime
register_warcrime(client)

from развлекательные_команды.reputation import register_reputation
register_reputation(client)

from развлекательные_команды.treat import register_treat
register_treat(client)
from развлекательные_команды.fake_news import register_fake_news
register_fake_news(client)

from рабочие_команды.tiktok.handler import install_tiktok_handler
_tiktok_runtime = install_tiktok_handler(client, download_video, download_photos)

from рабочие_команды.youtube import install_youtube_handler
_youtube_runtime = install_youtube_handler(client, download_youtube)


# Отдельные модули диагностики и самотеста.
from администрирование.diagnostics_module import register_diagnostics
register_diagnostics(
    client,
    _original_add_event_handler,
    is_owner_event,
    globals(),
)

from администрирование.selftest_module import register_selftest
register_selftest(
    _original_add_event_handler,
    is_owner_event,
    globals(),
)

# COMMAND_AUDIT_LOG_V1: обработчик вынесен в command_logging.py
from администрирование.command_logging import register_command_logging
register_command_logging(client, _original_add_event_handler, is_owner_event)

from внутренняя_кухня.human_behavior import install_human_behavior
install_human_behavior(client)

from администрирование.message_diagnostics import install_message_diagnostics
install_message_diagnostics(client)


# Автоматическое обнаружение модулей и диагностических данных.
from администрирование.project_discovery import register_discovery
register_discovery(client, _original_add_event_handler, is_owner_event)

async def main():
    global OWNER_ID, START_TIME
    START_TIME = time.monotonic()
    await client.start()

    from внутренняя_кухня.members_cache import start_members_refresher
    start_members_refresher(client)

    OWNER_ID = (await client.get_me()).id
    _access_runtime['OWNER_ID'] = OWNER_ID
    _access_runtime['START_TIME'] = START_TIME

    # Чистим права на команды, которых больше нет в коде.
    try:
        from права_и_доступы.rights_cleanup import prune_stale_rights
        removed = prune_stale_rights(
            COMMAND_RIGHTS_DB,
            set(refresh_known_commands()) | set(KNOWN_COMMANDS),
        )
        for chat_id, cmd in removed:
            print(f"🧹 Удалено устаревшее право: {cmd} (чат {chat_id})")
    except Exception as error:
        print(f"⚠️ Очистка прав пропущена: {error}")

    me = await client.get_me()

        # Краткий стартовый статус.
    print()
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("🎉 ДОБРО ПОЖАЛОВАТЬ!")
    print("📥 TIKTOK DOWNLOADER ЗАПУЩЕН")
    print(f"👤 Аккаунт: {me.first_name}")
    print("🔎 Ожидаю ссылки TikTok...")
    print("🔧 Полная диагностика: /diagnostics")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print()

    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n🛑 БОТ ОСТАНОВЛЕН ПОЛЬЗОВАТЕЛЕМ")
