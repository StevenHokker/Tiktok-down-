import asyncio
import logging
import unittest

from administration.bot_logging import redact
from administration.error_alerts import AlertHandler


class Redact(unittest.TestCase):
    def test_secrets_hidden(self):
        for secret in ("ghp_" + "a" * 36, "+79991234567", "123456789:" + "A" * 35):
            self.assertNotIn(secret, redact(f"x {secret} y"))

    def test_chat_ids_kept(self):
        self.assertEqual(redact("чат -1001234567890"), "чат -1001234567890")


class Alerts(unittest.TestCase):
    def test_repeat_is_sent_once(self):
        sent = []

        async def send(peer, text, **kw):
            sent.append(text)

        async def run():
            handler = AlertHandler(send, asyncio.get_running_loop())
            record = logging.LogRecord("bot.x", logging.ERROR, "", 0, "сбой %s", (1,), None)
            handler.handle(record)
            handler.handle(record)
            await asyncio.sleep(0.05)

        asyncio.run(run())
        self.assertEqual(len(sent), 1)
