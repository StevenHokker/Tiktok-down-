import asyncio
import json
import sqlite3
import tempfile
import time
import types
import unittest
from pathlib import Path

from tests import _stubs  # noqa: F401

from administration import account_switch as sw


class FakeErrors:
    class PhoneNumberInvalidError(Exception):
        pass

    class FloodWaitError(Exception):
        def __init__(self, seconds=30):
            self.seconds = seconds

    class ApiIdInvalidError(Exception):
        pass

    class SessionPasswordNeededError(Exception):
        pass

    class PhoneCodeInvalidError(Exception):
        pass

    class PhoneCodeExpiredError(Exception):
        pass

    class PhoneCodeEmptyError(Exception):
        pass

    class PasswordHashInvalidError(Exception):
        pass


E = FakeErrors


def run(coro):
    return asyncio.run(coro)


class Parsing(unittest.TestCase):
    def test_phone(self):
        self.assertEqual(sw.normalize_phone("+7 (999) 123-45-67"), "+79991234567")
        self.assertEqual(sw.normalize_phone("79991234567"), "+79991234567")
        self.assertIsNone(sw.normalize_phone("привет"))
        self.assertIsNone(sw.normalize_phone("12345"))

    def test_code(self):
        self.assertEqual(sw.extract_code("1-2-3-4-5"), "12345")
        self.assertEqual(sw.extract_code("12 345"), "12345")
        self.assertEqual(sw.extract_code("12345"), "12345")
        self.assertIsNone(sw.extract_code("abc"))
        self.assertIsNone(sw.extract_code("12"))

    def test_command(self):
        self.assertEqual(sw.parse_command("/сменаакк"), ("help", ""))
        self.assertEqual(sw.parse_command("/сменаакк +7999 123"), ("phone", "+7999 123"))
        self.assertEqual(sw.parse_command("/сменаакк код 1-2-3-4-5"), ("code", "1-2-3-4-5"))
        self.assertEqual(sw.parse_command("/сменаакк пароль мой пароль"), ("password", "мой пароль"))
        self.assertEqual(sw.parse_command("/сменаакк@bot ОТМЕНА"), ("cancel", ""))
        self.assertEqual(sw.parse_command("/сменаакк статус")[0], "status")
        self.assertEqual(sw.parse_command("/сменаакк откат")[0], "rollback")


class Files(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.name = str(self.dir / "session")
        self.active = self.dir / "session.session"

    def tearDown(self):
        self._tmp.cleanup()

    def stage_switch(self, new_body="NEW", old_body="OLD", me_id=42):
        self.active.write_text(old_body)
        sw.pending_file(self.name).write_text(new_body)
        sw.write_marker(self.name, types.SimpleNamespace(id=me_id, first_name="Новый", username="nu"))

    def test_paths(self):
        self.assertEqual(sw.session_file("session"), Path("session.session"))
        self.assertEqual(sw.session_file("session.session"), Path("session.session"))
        self.assertEqual(sw.pending_base("session"), "session_pending")
        self.assertEqual(sw.pending_file("session"), Path("session_pending.session"))

    def test_swap_replaces_session_and_keeps_old_as_backup(self):
        self.stage_switch()
        info = sw.apply_pending_swap(self.name, now=1_800_000_000)
        self.assertEqual(info["id"], 42)
        self.assertEqual(self.active.read_text(), "NEW")
        self.assertFalse(sw.pending_file(self.name).exists())
        self.assertFalse(sw.marker_file(self.name).exists())
        backups = sw.list_backups(self.name)
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), "OLD")
        # Имя резервной сессии не должно попасть в автобэкап и в git.
        self.assertIn(".session-", backups[0].name)
        self.assertTrue(sw.report_file(self.name).exists())

    def test_swap_does_nothing_without_marker(self):
        self.active.write_text("OLD")
        self.assertIsNone(sw.apply_pending_swap(self.name))
        self.assertEqual(self.active.read_text(), "OLD")

    def test_swap_cleans_orphan_marker(self):
        self.active.write_text("OLD")
        sw.write_marker(self.name, types.SimpleNamespace(id=1, first_name="x", username=None))
        self.assertIsNone(sw.apply_pending_swap(self.name))
        self.assertFalse(sw.marker_file(self.name).exists())
        self.assertEqual(self.active.read_text(), "OLD")

    def test_swap_ignores_broken_marker(self):
        self.active.write_text("OLD")
        sw.pending_file(self.name).write_text("NEW")
        sw.marker_file(self.name).write_text("{не json")
        self.assertIsNone(sw.apply_pending_swap(self.name))
        self.assertEqual(self.active.read_text(), "OLD")
        self.assertFalse(sw.pending_file(self.name).exists())

    def test_swap_without_old_session(self):
        sw.pending_file(self.name).write_text("NEW")
        sw.write_marker(self.name, types.SimpleNamespace(id=7, first_name="x", username=None))
        self.assertEqual(sw.apply_pending_swap(self.name)["id"], 7)
        self.assertEqual(self.active.read_text(), "NEW")
        self.assertEqual(sw.list_backups(self.name), [])

    def test_whitelist_db_untouched_by_swap(self):
        db = self.dir / "whitelist.db"
        with sqlite3.connect(db) as c:
            c.execute("CREATE TABLE allowed_chats (chat_id INTEGER PRIMARY KEY, added_at INTEGER)")
            c.execute("INSERT INTO allowed_chats VALUES (-1001, 1), (-1002, 2)")
        before = db.read_bytes()
        self.stage_switch()
        sw.apply_pending_swap(self.name)
        self.assertEqual(db.read_bytes(), before)

    def test_backups_are_pruned(self):
        for i in range(5):
            (self.dir / ("session.session-prev-20260101-00000%d" % i)).write_text(str(i))
        sw.prune_backups(self.name, keep=3)
        left = [p.name[-1] for p in sw.list_backups(self.name)]
        self.assertEqual(left, ["4", "3", "2"])

    def test_backups_list_ignores_foreign_files(self):
        (self.dir / "session.session-journal").write_text("x")
        (self.dir / "session.session-prev-notes").write_text("x")
        self.assertEqual(sw.list_backups(self.name), [])

    def test_same_second_backups_do_not_collide(self):
        for _ in range(2):
            self.stage_switch()
            sw.apply_pending_swap(self.name, now=1_800_000_000)
        self.assertEqual(len(sw.list_backups(self.name)), 2)

    def test_rollback_restores_previous_account(self):
        self.stage_switch()
        sw.apply_pending_swap(self.name, now=1_800_000_000)          # active=NEW, backup=OLD
        src, err = sw.prepare_rollback(self.name, now=1_800_000_100)
        self.assertIsNone(err)
        self.assertEqual(src.read_text(), "OLD")
        info = sw.apply_pending_swap(self.name, now=1_800_000_200)
        self.assertEqual(info["kind"], "rollback")
        self.assertEqual(self.active.read_text(), "OLD")
        # Бывшая рабочая сессия стала резервной: можно вернуться вперёд.
        self.assertIn("NEW", [p.read_text() for p in sw.list_backups(self.name)])

    def test_rollback_without_backups(self):
        src, err = sw.prepare_rollback(self.name)
        self.assertIsNone(src)
        self.assertIn("нет", err)
        self.assertFalse(sw.marker_file(self.name).exists())


class FakeAccessClient:
    """get_input_entity находит чат только после get_dialogs, если он в known_after_dialogs."""

    def __init__(self, cached=(), after_dialogs=()):
        self.cached = set(cached)
        self.after = set(after_dialogs)
        self.dialog_calls = 0
        self.sent = []

    async def get_input_entity(self, cid):
        if cid in self.cached:
            return cid
        raise ValueError("Could not find the input entity")

    async def get_dialogs(self):
        self.dialog_calls += 1
        self.cached |= self.after

    async def get_me(self):
        return types.SimpleNamespace(id=42, first_name="Новый", username="nu")

    async def send_message(self, to, text, **kw):
        self.sent.append((to, text))


class Access(unittest.TestCase):
    def test_no_dialogs_call_when_all_known(self):
        c = FakeAccessClient(cached={-1, -2})
        ok, missing = run(sw.warm_whitelist_access(c, {-1, -2}))
        self.assertEqual((ok, missing), ([-2, -1], []))
        self.assertEqual(c.dialog_calls, 0)

    def test_dialogs_loaded_once_and_missing_reported(self):
        c = FakeAccessClient(cached={-1}, after_dialogs={-2})
        ok, missing = run(sw.warm_whitelist_access(c, {-1, -2, -3}))
        self.assertEqual(c.dialog_calls, 1)
        self.assertEqual(ok, [-2, -1])
        self.assertEqual(missing, [-3])

    def test_private_ids_are_ignored(self):
        c = FakeAccessClient()
        ok, missing = run(sw.warm_whitelist_access(c, {555}))
        self.assertEqual((ok, missing, c.dialog_calls), ([], [], 0))

    def test_report_text(self):
        text = sw.format_report({"id": 42, "first_name": "Новый", "username": "nu"}, [-1], [-3], 2)
        self.assertIn("Новый (@nu)", text)
        self.assertIn("2 чат", text)
        self.assertIn("-3", text)
        self.assertIn("откат", text)

    def test_report_all_ok(self):
        text = sw.format_report({"id": 1, "first_name": "A"}, [-1], [], 1)
        self.assertIn("видит все", text)
        self.assertNotIn("⚠️", text)

    def test_announce_sends_once_and_removes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            name = str(Path(tmp) / "session")
            sw.report_file(name).write_text(json.dumps({"id": 1, "kind": "switch"}))
            c = FakeAccessClient()
            self.assertTrue(run(sw.announce_switch(c, name, [-1], [], 1)))
            self.assertEqual(c.sent[0][0], "me")
            self.assertIn("Аккаунт бота сменён", c.sent[0][1])
            self.assertFalse(sw.report_file(name).exists())
            self.assertFalse(run(sw.announce_switch(c, name, [-1], [], 1)))
            self.assertEqual(len(c.sent), 1)


class FakeLoginClient:
    def __init__(self, name, script):
        self.name = name
        self.script = script
        self.disconnected = False

    async def connect(self):
        sw.session_file(self.name).write_text("PENDING")

    async def send_code_request(self, phone):
        if self.script.get("send_error"):
            raise self.script["send_error"]
        self.script["phone"] = phone
        return types.SimpleNamespace(phone_code_hash="hash1")

    async def sign_in(self, phone=None, code=None, phone_code_hash=None, password=None):
        step = self.script["steps"].pop(0)
        self.script.setdefault("calls", []).append(
            dict(phone=phone, code=code, hash=phone_code_hash, password=password))
        if isinstance(step, Exception):
            raise step

    async def get_me(self):
        return types.SimpleNamespace(id=self.script.get("me_id", 42), first_name="Новый", username="nu")

    async def disconnect(self):
        self.disconnected = True


class Flow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.name = str(Path(self._tmp.name) / "session")
        self.script = {"steps": []}
        self.clients = []
        self.restarted = asyncio.Event()
        self.clock = [1000.0]
        self._errors = sw.errors
        sw.errors = E
        self._delay = sw.RESTART_DELAY
        sw.RESTART_DELAY = 0

        def make(name):
            c = FakeLoginClient(name, self.script)
            self.clients.append(c)
            return c

        async def restart():
            self.restarted.set()

        self.sw = sw.AccountSwitcher(self.name, make, lambda: 1, restart, now=lambda: self.clock[0])

    def tearDown(self):
        sw.errors = self._errors
        sw.RESTART_DELAY = self._delay
        self._tmp.cleanup()

    async def test_happy_path_writes_marker_and_restarts(self):
        out = await self.sw.start("+7 999 123-45-67")
        self.assertIn("Код отправлен", out)
        self.assertEqual(self.script["phone"], "+79991234567")
        self.script["steps"] = [None]
        out = await self.sw.code("1-2-3-4-5")
        self.assertIn("Вошёл как Новый", out)
        call = self.script["calls"][0]
        self.assertEqual((call["code"], call["hash"], call["phone"]), ("12345", "hash1", "+79991234567"))
        self.assertTrue(self.clients[0].disconnected)
        marker = json.loads(sw.marker_file(self.name).read_text())
        self.assertEqual((marker["id"], marker["kind"]), (42, "switch"))
        await asyncio.wait_for(self.restarted.wait(), 1)

    async def test_two_factor_password(self):
        await self.sw.start("+79991234567")
        self.script["steps"] = [E.SessionPasswordNeededError()]
        self.assertIn("пароль", (await self.sw.code("12345")).lower())
        self.assertIn("Сейчас нужен облачный пароль", await self.sw.code("12345"))
        self.script["steps"] = [E.PasswordHashInvalidError()]
        self.assertIn("неверный", await self.sw.password("bad"))
        self.script["steps"] = [None]
        self.assertIn("Вошёл", await self.sw.password("good pass"))
        self.assertEqual(self.script["calls"][-1]["password"], "good pass")

    async def test_wrong_code_can_be_retried(self):
        await self.sw.start("+79991234567")
        self.script["steps"] = [E.PhoneCodeInvalidError(), None]
        self.assertIn("неверный", await self.sw.code("11111"))
        self.assertIn("Вошёл", await self.sw.code("12345"))

    async def test_burned_code_asks_to_start_over(self):
        await self.sw.start("+79991234567")
        self.script["steps"] = [E.PhoneCodeExpiredError()]
        out = await self.sw.code("12345")
        self.assertIn("дефис", out)
        self.assertIsNone(self.sw.flow)
        self.assertFalse(sw.pending_file(self.name).exists())

    async def test_same_account_is_refused(self):
        await self.sw.start("+79991234567")
        self.script["me_id"] = 1
        self.script["steps"] = [None]
        self.assertIn("тот же аккаунт", await self.sw.code("12345"))
        self.assertFalse(sw.marker_file(self.name).exists())
        self.assertFalse(self.restarted.is_set())

    async def test_flow_expires(self):
        await self.sw.start("+79991234567")
        self.clock[0] += sw.FLOW_TTL + 1
        self.assertIn("время вышло", await self.sw.code("12345"))
        self.assertIsNone(self.sw.flow)

    async def test_code_without_start(self):
        self.assertIn("не начат", await self.sw.code("12345"))
        self.assertIn("не начат", await self.sw.password("x"))

    async def test_bad_phone_does_not_create_client(self):
        self.assertIn("Не похоже", await self.sw.start("абвгд"))
        self.assertEqual(self.clients, [])

    async def test_send_code_errors_clean_up(self):
        self.script["send_error"] = E.PhoneNumberInvalidError()
        self.assertIn("не принял", await self.sw.start("+79991234567"))
        self.assertFalse(sw.pending_file(self.name).exists())
        self.assertIsNone(self.sw.flow)
        self.script["send_error"] = E.FloodWaitError(120)
        self.assertIn("120", await self.sw.start("+79991234567"))

    async def test_cancel(self):
        self.assertIn("нечего", await self.sw.cancel())
        await self.sw.start("+79991234567")
        self.assertIn("отменён", await self.sw.cancel())
        self.assertTrue(self.clients[0].disconnected)
        self.assertFalse(sw.pending_file(self.name).exists())

    async def test_status(self):
        self.assertIn("не начат", self.sw.status())
        await self.sw.start("+79991234567")
        self.assertIn("жду код", self.sw.status())

    async def test_rollback_schedules_restart(self):
        Path(self.name + ".session-prev-20260101-000000").write_text("OLD")
        self.assertIn("Возвращаю", await self.sw.rollback())
        self.assertEqual(json.loads(sw.marker_file(self.name).read_text())["kind"], "rollback")
        await asyncio.wait_for(self.restarted.wait(), 1)

    async def test_rollback_without_backup(self):
        self.assertIn("нет", await self.sw.rollback())
        self.assertFalse(self.restarted.is_set())


class Registration(unittest.TestCase):
    def test_handler_is_registered_outside_command_log(self):
        """Команда подключена напрямую, а не через _whitelist_dispatch: код и пароль не попадают в /cmdlog."""
        main_src = (_stubs.ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("register_account_switch(", main_src)
        self.assertIn("_original_add_event_handler", main_src.split("register_account_switch(", 1)[1][:200])
        self.assertIn("apply_pending_swap(SESSION_NAME)", main_src)
        # Подмена сессии должна идти раньше создания клиента.
        self.assertLess(main_src.index("apply_pending_swap(SESSION_NAME)"),
                        main_src.index("client = _new_client(SESSION_NAME)"))

    def test_command_listed_as_creator_only(self):
        from permissions import rights_view
        self.assertIn("/сменаакк", rights_view.CREATOR_BY_CODE)


if __name__ == "__main__":
    unittest.main()
