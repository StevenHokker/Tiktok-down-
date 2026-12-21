import asyncio
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests import _stubs  # noqa: F401

from fun_commands import qsticker as q


def run(coro):
    return asyncio.run(coro)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(q, "DB_FILE", Path(tmp.name) / "q.sqlite3")
        patch.start()
        self.addCleanup(patch.stop)


class Colors(Base):
    def test_color_is_stable_and_unique(self):
        colors = [q.user_color(i) for i in range(1, 41)]
        self.assertEqual(len(set(colors)), 40)
        self.assertEqual(q.user_color(1), colors[0])


class Render(Base):
    def check(self, text, name="Вася"):
        from PIL import Image
        data = q.render_sticker(name, text, (255, 92, 122), None, "12:30")
        im = Image.open(io.BytesIO(data))
        self.assertEqual(im.format, "WEBP")
        self.assertEqual(im.width, 512)
        self.assertLessEqual(im.height, 512)
        self.assertLess(len(data), 512 * 1024)

    def test_short(self):
        self.check("ок")

    def test_long_and_emoji(self):
        self.check("очень длинный текст 😂👍🏽\n" * 80, "Очень " * 20)

    def test_word_without_spaces(self):
        self.check("а" * 600, "")

    def test_emoji_cluster_is_one_token(self):
        self.assertEqual(len(q.tokens("👨\u200d👩\u200d👧")), 1)


class FakeApi:
    def __init__(self, add_error=None, occupied=False):
        self.add_error, self.occupied = add_error, occupied
        self.created, self.added = [], []

    async def upload(self, webp):
        return "doc"

    async def create(self, short_name, title, document):
        if self.occupied:
            self.occupied = False
            raise type("PackShortNameOccupiedError", (Exception,), {})()
        self.created.append(short_name)

    async def add(self, short_name, document):
        if self.add_error:
            raise type(self.add_error, (Exception,), {})()
        self.added.append(short_name)


class Packs(Base):
    def add(self, api, user=5):
        return run(q.add_to_pack(api, 1, user, "Вася", b"x"))

    def test_create_then_add(self):
        api = FakeApi()
        name, created = self.add(api)
        self.assertTrue(created)
        self.assertEqual(self.add(api), (name, False))
        self.assertEqual(api.added, [name])
        self.assertNotEqual(self.add(api, user=6)[0], name)

    def test_full_set_starts_new_volume(self):
        self.add(FakeApi())
        name, created = self.add(FakeApi("StickersTooMuchError"))
        self.assertTrue(created)
        self.assertTrue(name.endswith("_2"))

    def test_deleted_set_is_recreated(self):
        self.add(FakeApi())
        self.assertTrue(self.add(FakeApi("StickersetInvalidError"))[1])

    def test_occupied_name(self):
        api = FakeApi(occupied=True)
        self.assertTrue(self.add(api)[1])
        self.assertEqual(len(api.created), 1)

    def test_unknown_error_is_not_hidden(self):
        self.add(FakeApi())
        with self.assertRaises(Exception):
            self.add(FakeApi("FloodWaitError"))


class OwnOnly(Base):
    def msg(self, sender=5, fwd=None):
        return SimpleNamespace(sender_id=sender, fwd_from=fwd, via_bot_id=None, raw_text="привет")

    def test_rules(self):
        event = SimpleNamespace(sender_id=5)
        self.assertTrue(q.is_own(event, self.msg()))
        self.assertFalse(q.is_own(event, self.msg(sender=6)))
        self.assertFalse(q.is_own(event, self.msg(fwd=object())))
        self.assertFalse(q.is_own(SimpleNamespace(sender_id=-100), self.msg(sender=-100)))

    def test_qq_rejects_foreign_message(self):
        event = SimpleNamespace(
            sender_id=5, chat_id=-1, id=1,
            get_reply_message=mock.AsyncMock(return_value=self.msg(sender=6)),
            client=SimpleNamespace(send_human_message=mock.AsyncMock()))
        with mock.patch.object(q, "add_to_pack") as add:
            run(q.handle_qq(event))
        add.assert_not_called()
        self.assertIn("собственное", event.client.send_human_message.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
