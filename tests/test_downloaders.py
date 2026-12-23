import asyncio
import os
import queue
import tempfile
import unittest
from unittest import mock

from tests import _stubs  # noqa: F401

import work_commands.youtube as yt
from internals import bot_settings, fast_upload
from work_commands.tiktok.handler import safe_error, tiktok_command
from work_commands.tiktok.links import TIKTOK_REGEX, is_post, normalize


class Command(unittest.TestCase):
    def test_forms(self):
        url = "https://youtu.be/abc"
        for text, expected in (
            (f"/download {url}", ("720", None, url)),
            (f"/download 1080p {url}", ("1080", None, url)),
            (f"/download аудио {url}", ("720", "m4a", url)),
            (f"/download {url} mp3", ("720", "mp3", url)),
            ("/download видео 480 youtu.be/abc", ("480", None, url)),
        ):
            with self.subTest(text=text):
                self.assertEqual(yt.parse_command(text), expected)

    def test_bad(self):
        for text in ("/download", "/download 999 youtu.be/a", "/download evil.com/x",
                     "/download https://youtube.com.evil.com/x"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    yt.parse_command(text)


class Fallbacks(unittest.TestCase):
    def run_with(self, *results):
        with mock.patch.object(yt, "_run_ytdlp", side_effect=list(results)) as run:
            try:
                out = yt.download_youtube("https://youtu.be/a", "1080", queue.Queue())
                os.rmdir(out[0])
            except RuntimeError:
                out = None
        return out, [c.args[0] for c in run.call_args_list]

    def test_retries_next_strategy(self):
        out, commands = self.run_with(RuntimeError("403"), "f.mp4")
        self.assertEqual(out[1], "f.mp4")
        self.assertEqual(len(commands), 2)

    def test_lowers_quality_when_too_big(self):
        _, commands = self.run_with(yt._TooBig("x"), "f.mp4")
        self.assertIn("res:720,vcodec:h264,acodec:aac", commands[1])

    def test_private_is_not_retried(self):
        _, commands = self.run_with(RuntimeError("Private video"), "f.mp4")
        self.assertEqual(len(commands), 1)


class Links(unittest.TestCase):
    def test_variants(self):
        video = "https://www.tiktok.com/@_/video/7300000000000000000"
        for url in (
            "www.tiktokv.com/share/video/7300000000000000000/",
            "https://m.tiktok.com/v/7300000000000000000.html",
            "https://www.tiktok.com/embed/v2/7300000000000000000",
            "https://www.tiktok.com/foryou?modal_id=7300000000000000000",
        ):
            with self.subTest(url=url):
                self.assertEqual(TIKTOK_REGEX.findall(url), [url])
                self.assertEqual(normalize(url), video)

    def test_bare_and_posts_only(self):
        self.assertEqual(TIKTOK_REGEX.findall("вот:vm.tiktok.com/ZM1/"), ["vm.tiktok.com/ZM1/"])
        self.assertTrue(is_post("vm.tiktok.com/ZM1/"))
        self.assertFalse(is_post("https://www.tiktok.com/@user"))
        self.assertEqual(TIKTOK_REGEX.findall("evil.com/tiktok.com/x"), [])
        self.assertNotIn("tiktok.com", safe_error(Exception("vm.tiktok.com/ZM1")))


class Toggle(unittest.TestCase):
    def test_per_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = bot_settings.Path(tmp) / "s.json"
            with mock.patch.object(bot_settings, "FILE", path):
                tiktok_command(-1, "выкл")
                self.assertFalse(bot_settings.tiktok_on(-1))
                self.assertTrue(bot_settings.tiktok_on(-2))
                tiktok_command(-1, "on")
                self.assertTrue(bot_settings.tiktok_on(-1))


class Upload(unittest.TestCase):
    def test_all_parts_sent_once(self):
        fake = mock.MagicMock()
        parts = {}

        async def client(request):
            await asyncio.sleep(0)
            parts[request[1]] = request[3]
            return True

        fake.functions.upload.SaveBigFilePartRequest = lambda *a: a
        modules = {"telethon": mock.MagicMock(), "telethon.tl": fake}
        data = os.urandom(fast_upload.PART_SIZE * 9 + 5)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("sys.modules", modules):
            path = os.path.join(tmp, "v.mp4")
            with open(path, "wb") as f:
                f.write(data)
            asyncio.run(fast_upload.upload_parallel(client, path))
        self.assertEqual(b"".join(parts[i] for i in sorted(parts)), data)


if __name__ == "__main__":
    unittest.main()
