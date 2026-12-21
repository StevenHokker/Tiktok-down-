import asyncio
import sys
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401

from internals import keep_online


class KeepOnline(unittest.TestCase):
    def test_can_be_disabled(self):
        with mock.patch.object(sys.modules["config"], "KEEP_ONLINE", False, create=True):
            self.assertFalse(keep_online.enabled())
            self.assertIsNone(keep_online.start_keep_online(object()))

    def test_loop_sends_status(self):
        async def scenario():
            with mock.patch.object(keep_online, "ping", mock.AsyncMock()) as ping:
                task = keep_online.start_keep_online(mock.Mock())
                await asyncio.sleep(0.01)
                task.cancel()
                return ping.await_count

        self.assertEqual(asyncio.run(scenario()), 1)


if __name__ == "__main__":
    unittest.main()
