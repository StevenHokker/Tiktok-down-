import asyncio
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests import _stubs  # noqa: F401

from fun_commands.stickers import qsticker as q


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
        data = q.render_sticker([(name, (255, 92, 122), None, [text])], "12:30")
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


    def test_many_authors(self):
        from PIL import Image
        blocks = [(f"Имя {i}", q.color_by_index(i), None, ["длинное сообщение " * 30]) for i in range(10)]
        self.assertLessEqual(max(Image.open(io.BytesIO(q.render_sticker(blocks))).size), 512)


class Extras(Base):
    def test_media(self):
        from PIL import Image
        picture = Image.new("RGBA", (300, 200), (200, 40, 40, 255))
        for msg in (q.Msg("текст", picture), q.Msg(media=picture, label="GIF")):
            data = q.render_sticker([("Вася", (255, 92, 122), None, [msg])], "12:30")
            self.assertLessEqual(max(Image.open(io.BytesIO(data)).size), 512)
        many = [("Вася", (255, 92, 122), None, [q.Msg("раз", picture)] * 10)]
        self.assertLessEqual(max(Image.open(io.BytesIO(q.render_sticker(many))).size), 512)

    def test_build_full_message(self):
        from PIL import Image
        png = io.BytesIO()
        Image.new("RGBA", (100, 100), (1, 200, 1, 255)).save(png, "WEBP")
        sender = SimpleNamespace(id=5, first_name="Вася")
        original = SimpleNamespace(raw_text="привет", sender_id=6, entities=None,
                                   get_sender=mock.AsyncMock(return_value=sender))
        message = SimpleNamespace(
            id=2, raw_text="", sender_id=5, entities=None, sticker=True,
            document=SimpleNamespace(mime_type="image/webp", size=100),
            reply_to=SimpleNamespace(reply_to_msg_id=1),
            reactions=SimpleNamespace(results=[SimpleNamespace(reaction=SimpleNamespace(emoticon="👍"), count=2)]),
            get_sender=mock.AsyncMock(return_value=sender),
            get_reply_message=mock.AsyncMock(return_value=original))
        client = SimpleNamespace(download_media=mock.AsyncMock(return_value=png.getvalue()),
                                 download_profile_photo=mock.AsyncMock(return_value=None))
        event = SimpleNamespace(chat_id=-1, client=client,
                                get_input_chat=mock.AsyncMock(return_value=None))
        with mock.patch.object(q, "render_sticker", return_value=b"x") as render:
            run(q._build(event, [message]))
        msg = render.call_args.args[0][0][3][0]
        self.assertIsNotNone(msg.media)
        self.assertEqual(msg.reply[2], "привет")
        original.id = 1
        original.document = None
        original.sticker = None
        with mock.patch.object(q, "render_sticker", return_value=b"x") as render:
            run(q._build(event, [original, message]))      # исходное уже на стикере
        self.assertIsNone(render.call_args.args[0][0][3][-1].reply)


class Thread(Base):
    def test_reply_chain_becomes_branch(self):
        def message(i, sender, parent=None):
            return SimpleNamespace(
                id=i, raw_text="текст", sender_id=sender, entities=None,
                reply_to=SimpleNamespace(reply_to_msg_id=parent) if parent else None,
                get_sender=mock.AsyncMock(return_value=SimpleNamespace(id=sender, first_name=str(sender))),
                get_reply_message=mock.AsyncMock(return_value=None))
        chain = [message(1, 5), message(2, 6, 1), message(3, 5, 2), message(4, 7)]
        client = SimpleNamespace(download_profile_photo=mock.AsyncMock(return_value=None))
        event = SimpleNamespace(chat_id=-1, client=client,
                                get_input_chat=mock.AsyncMock(return_value=None))
        with mock.patch.object(q, "render_sticker", return_value=b"x") as render:
            run(q._build(event, chain))
        self.assertEqual([b[6] for b in render.call_args.args[0]], [0, 1, 2, 0])
        for item in chain:
            item.get_reply_message.assert_not_called()


class ForwardedReply(Base):
    def test_quote_shows_original_author(self):
        leila = SimpleNamespace(first_name="лейла")
        fwd = SimpleNamespace(sender_id=42, chat_id=None, from_name=None,
                              get_sender=mock.AsyncMock(return_value=leila))
        original = SimpleNamespace(raw_text="откуда у тебя паспорт", sender_id=1, forward=fwd)
        message = SimpleNamespace(reply_to=SimpleNamespace(reply_to_msg_id=1),
                                  get_reply_message=mock.AsyncMock(return_value=original))
        self.assertEqual(run(q.media.reply_of(None, -1, message))[:2], (42, "лейла"))


class Photos(Base):
    def test_photo_is_quoted_but_link_preview_is_not(self):
        from PIL import Image
        jpg = io.BytesIO()
        Image.new("RGB", (1280, 720), (10, 90, 200)).save(jpg, "JPEG")
        media = type("MessageMediaPhoto", (), {})()
        photo = SimpleNamespace(media=media, photo=True, document=None)
        link = SimpleNamespace(media=type("MessageMediaWebPage", (), {})(), photo=True, document=None)
        self.assertEqual(q.media.kind_of(photo), "photo")
        self.assertEqual(q.media.kind_of(link), "")
        client = SimpleNamespace(download_media=mock.AsyncMock(return_value=jpg.getvalue()))
        image = run(q.media.media_image(client, photo))
        self.assertEqual(image.size, (1024, 576))
        data = q.render_sticker([("Вася", (255, 92, 122), None, [q.Msg("подпись", media=image, rounded=True)])])
        self.assertLess(len(data), 512 * 1024)


class Several(Base):
    def msg(self, i, text, sender=5):
        return SimpleNamespace(id=i, raw_text=text, sender_id=sender)

    def event(self, reply, found):
        return SimpleNamespace(chat_id=-1, id=100, get_reply_message=mock.AsyncMock(return_value=reply),
                               client=SimpleNamespace(get_messages=mock.AsyncMock(return_value=found)))

    def test_down_from_reply(self):
        a, b, c = self.msg(1, "раз"), self.msg(2, "/q"), self.msg(3, "два")
        event = self.event(a, [a, b, c])
        self.assertEqual(run(q.collect(event, 2)), [a, c])
        self.assertEqual(event.client.get_messages.call_args.kwargs["min_id"], 0)

    def test_last_ones_without_reply(self):
        a, b, c = self.msg(1, "раз"), self.msg(2, "два"), self.msg(3, "три")
        self.assertEqual(run(q.collect(self.event(None, [c, b, a]), 2)), [b, c])


class FakeApi:
    def __init__(self, add_error=None, occupied=False, existing=None):
        self.add_error, self.occupied, self.existing = add_error, occupied, existing
        self.created, self.added = [], []

    async def find(self, prefix):
        return (1, self.existing) if self.existing else None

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

    def test_group_id_gives_valid_name(self):
        name = self.add(FakeApi(), user=-100123)[0]
        self.assertRegex(name, r"^q[0-9]+(_[0-9]+)+$")

    def test_lost_database_reuses_existing_set(self):
        api = FakeApi(existing="q1_5_1_777")
        self.assertEqual(self.add(api), ("q1_5_1_777", False))
        self.assertEqual(api.created, [])

    def test_occupied_name_of_foreign_set(self):
        api = FakeApi("StickersetInvalidError", occupied=True)
        self.assertTrue(self.add(api)[1])
        self.assertEqual(len(api.created), 1)

    def test_unknown_error_is_not_hidden(self):
        self.add(FakeApi())
        with self.assertRaises(Exception):
            self.add(FakeApi("FloodWaitError"))


class AddBotSticker(Base):
    def event(self, reply_id):
        return SimpleNamespace(
            sender_id=5, chat_id=-1, id=1,
            get_reply_message=mock.AsyncMock(return_value=SimpleNamespace(id=reply_id, sender_id=999)),
            get_chat=mock.AsyncMock(return_value=SimpleNamespace(title="Флудилка")),
            client=SimpleNamespace(send_human_message=mock.AsyncMock(),
                                   download_media=mock.AsyncMock(return_value=b"webp"),
                                   get_me=mock.AsyncMock(return_value=SimpleNamespace(id=1))))

    def test_any_q_sticker_goes_to_chat_set(self):
        q.remember_sticker(-1, 77)
        with mock.patch.object(q, "add_to_pack", mock.AsyncMock(return_value=("set", True))) as add:
            run(q.handle_qq(self.event(77)))
        self.assertEqual(add.call_args.args[1:], (1, -1, "Флудилка", b"webp"))

    def test_other_messages_are_rejected(self):
        q.remember_sticker(-2, 77)          # тот же номер, но другой чат
        event = self.event(77)
        with mock.patch.object(q, "add_to_pack") as add:
            run(q.handle_qq(event))
        add.assert_not_called()
        self.assertIn("/q", event.client.send_human_message.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
