"""Лимит одновременных загрузок на чат (и общий потолок для телефона)."""
import asyncio
from contextlib import asynccontextmanager

PER_CHAT_LIMIT = 2   # сколько загрузок одновременно в одном чате
GLOBAL_LIMIT = 3     # сколько загрузок одновременно во всём боте (TikTok и YouTube вместе)

_chat = {}
_glob = None


def _sems(kind, chat_id):
    c = _chat.get((kind, chat_id))
    if c is None:
        c = _chat[(kind, chat_id)] = asyncio.Semaphore(PER_CHAT_LIMIT)
    global _glob
    if _glob is None:
        _glob = asyncio.Semaphore(GLOBAL_LIMIT)
    return c, _glob


def busy(kind, chat_id):
    """True, если новая загрузка сразу не стартует и встанет в очередь."""
    c, g = _sems(kind, chat_id)
    return c.locked() or g.locked()


@asynccontextmanager
async def slot(kind, chat_id):
    c, g = _sems(kind, chat_id)
    async with c:
        async with g:
            yield
