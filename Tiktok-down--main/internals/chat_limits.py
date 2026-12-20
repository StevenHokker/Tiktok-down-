"""Лимит одновременных загрузок на чат (и общий потолок для телефона)."""
import asyncio
from contextlib import asynccontextmanager

PER_CHAT_LIMIT = 2   # сколько загрузок одновременно в одном чате
GLOBAL_LIMIT = 4     # сколько загрузок одновременно во всём боте

_chat = {}
_glob = {}


def _sems(kind, chat_id):
    c = _chat.get((kind, chat_id))
    if c is None:
        c = _chat[(kind, chat_id)] = asyncio.Semaphore(PER_CHAT_LIMIT)
    g = _glob.get(kind)
    if g is None:
        g = _glob[kind] = asyncio.Semaphore(GLOBAL_LIMIT)
    return c, g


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
