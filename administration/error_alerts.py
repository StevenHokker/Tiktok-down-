# -*- coding: utf-8 -*-
"""Уведомления об ошибках бота в «Избранное».

Одна и та же ошибка присылается не чаще раза в час, всего не больше 10 сообщений в час.
"""
import asyncio
import logging
import time

from administration.bot_logging import redact

REPEAT_SEC = 3600
MAX_PER_HOUR = 10


class AlertHandler(logging.Handler):
    def __init__(self, send, loop):
        super().__init__(logging.ERROR)
        self.send, self.loop = send, loop
        self.last = {}      # ключ ошибки -> когда присылали
        self.sent = []      # времена отправок за последний час
        self.tasks = set()

    def emit(self, record):
        try:
            # свои сбои отправки не пересылаем, иначе получится цикл
            if record.name == "bot.alerts":
                return
            exc = record.exc_info[1] if record.exc_info else None
            key = (record.name, str(record.msg), type(exc).__name__)
            self.loop.call_soon_threadsafe(self._push, key, record.name, record.getMessage(), exc)
        except Exception:
            self.handleError(record)

    def _push(self, key, name, message, exc):
        now = time.monotonic()
        self.sent = [t for t in self.sent if now - t < REPEAT_SEC]
        if now - self.last.get(key, -REPEAT_SEC) < REPEAT_SEC or len(self.sent) >= MAX_PER_HOUR:
            return
        self.last[key] = now
        self.sent.append(now)
        text = f"🚨 Ошибка бота · {name}\n{message}"
        if exc is not None:
            text += f"\n{type(exc).__name__}: {exc}"
        text = redact(text)[:1500] + "\n\nПодробности: /botlog errors"
        task = self.loop.create_task(self._deliver(text))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _deliver(self, text):
        try:
            await self.send("me", text, parse_mode=None)
        except Exception:
            logging.getLogger("bot.alerts").warning("Не удалось прислать уведомление", exc_info=True)


def start_error_alerts(client):
    handler = AlertHandler(client.send_message, asyncio.get_running_loop())
    logging.getLogger().addHandler(handler)
    return handler
