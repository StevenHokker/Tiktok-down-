"""Держит аккаунт бота «в сети»: иначе после переключения в приложении на другой аккаунт
обновления могут приходить с задержкой.

Выключить: KEEP_ONLINE = False в config.py.
"""
import asyncio
import random

from administration.bot_logging import get_logger

log = get_logger("keep_online")

INTERVAL = (40, 60)       # секунды; статус «в сети» сам гаснет через несколько минут
_task = None


def enabled():
    try:
        import config
    except Exception:
        return True
    return bool(getattr(config, "KEEP_ONLINE", True))


async def ping(client):
    from telethon.tl.functions.account import UpdateStatusRequest
    await client(UpdateStatusRequest(offline=False))


async def _loop(client):
    while True:
        try:
            if client.is_connected():
                await ping(client)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Статус «в сети» не обновлён: %s", type(exc).__name__)
            await asyncio.sleep(min(int(getattr(exc, "seconds", 0) or 0), 3600))
        await asyncio.sleep(random.uniform(*INTERVAL))


def start_keep_online(client):
    global _task
    if not enabled() or (_task is not None and not _task.done()):
        return _task
    _task = asyncio.get_running_loop().create_task(_loop(client))
    log.info("Аккаунт поддерживается «в сети»")
    return _task
