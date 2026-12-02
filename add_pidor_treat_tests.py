from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("администрирование/project_core/testing.py")
source = path.read_text(encoding="utf-8")

marker = "\nasync def run_testing(context=None) -> ComponentResult:"
if marker not in source:
    raise SystemExit("Не найдено место вставки.")

if "_test_pidor" in source or "_test_treat" in source:
    raise SystemExit("Один из тестов уже существует. Остановка.")

backup = path.with_name(
    f"testing.py.before_pidor_treat_{datetime.now():%Y%m%d_%H%M%S}"
)
shutil.copy2(path, backup)

tests = r'''

def _test_pidor():
    import asyncio
    import tempfile
    import time
    from pathlib import Path
    from types import SimpleNamespace

    pidor = _require_module("развлекательные_команды.pidor")
    randomizer = _require_module("внутренняя_кухня.randomizer")

    assert len(pidor.INTRODUCTIONS) == 200
    assert len(pidor.PREPARATIONS) == 200
    assert all(isinstance(x, str) and x.strip() for x in pidor.INTRODUCTIONS)
    assert all(isinstance(x, str) and x.strip() for x in pidor.PREPARATIONS)

    old_name = pidor.get_display_name
    try:
        pidor.get_display_name = lambda _: '<Тест & "имя">'
        result = pidor.mention(SimpleNamespace(id=123, username=None))
    finally:
        pidor.get_display_name = old_name

    assert "&lt;Тест &amp; &quot;имя&quot;&gt;" in result
    assert "tg://user?id=123" in result
    assert pidor.mention(SimpleNamespace(id=456, username="test_user")) == "@test_user"

    old_file = pidor.__file__
    old_db = randomizer.DB_FILE

    with tempfile.TemporaryDirectory(prefix="core_pidor_") as directory:
        try:
            pidor.__file__ = str(Path(directory) / "pidor.py")
            randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"

            assert pidor.claim_pidor_day(100) == (True, 0)

            allowed, remaining = pidor.claim_pidor_day(100)
            assert not allowed and 0 < remaining <= 86400

            assert pidor.claim_pidor_day(200) == (True, 0)

            import sqlite3
            with sqlite3.connect(Path(directory) / "pidor_cooldowns.db") as db:
                db.execute(
                    "UPDATE pidor_cooldowns SET last_run=? WHERE chat_id=?",
                    (int(time.time()) - 86401, 100),
                )

            assert pidor.claim_pidor_day(100) == (True, 0)
        finally:
            pidor.__file__ = old_file
            randomizer.DB_FILE = old_db

    class FakeClient:
        def __init__(self):
            self.handlers = []
            self.sent = []
            self.participant_limit = None

        def on(self, builder):
            def decorator(handler):
                self.handlers.append((builder, handler))
                return handler
            return decorator

        async def get_participants(self, chat_id, limit=None):
            self.participant_limit = limit
            return [
                SimpleNamespace(id=1, username="winner", bot=False, deleted=False),
                SimpleNamespace(id=2, username="bot", bot=True, deleted=False),
                SimpleNamespace(id=3, username="deleted", bot=False, deleted=True),
            ]

        async def send_human_message(self, chat_id, message, **kwargs):
            self.sent.append((chat_id, message, kwargs))

    client = FakeClient()
    pidor.register_pidor(client)
    assert len(client.handlers) == 1

    handler = client.handlers[0][1]

    class FakeEvent:
        is_group = True
        chat_id = 987

        def __init__(self, client):
            self.client = client

    old_db = randomizer.DB_FILE
    old_sleep = pidor.asyncio.sleep

    async def instant_sleep(_):
        return None

    with tempfile.TemporaryDirectory(prefix="core_pidor_handler_") as directory:
        try:
            randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"
            pidor.asyncio.sleep = instant_sleep

            asyncio.run(handler(FakeEvent(client)))

            assert client.participant_limit == 500
            assert len(client.sent) == 3
            assert "СЕГОДНЯШНИЙ ПИДОР" in client.sent[-1][1]
            assert "@winner" in client.sent[-1][1]
            assert client.sent[-1][2].get("parse_mode") == "html"

            asyncio.run(handler(FakeEvent(client)))
            assert len(client.sent) == 4
            assert "уже выбран" in client.sent[-1][1]
        finally:
            pidor.asyncio.sleep = old_sleep
            randomizer.DB_FILE = old_db

    return "200+200 фраз, HTML, cooldown, фильтрация участников и обработчик проверены"


def _test_treat():
    import asyncio
    import tempfile
    from pathlib import Path

    treat = _require_module("развлекательные_команды.treat")
    randomizer = _require_module("внутренняя_кухня.randomizer")

    assert len(treat.TREATS) == 65
    assert len(set(treat.TREATS)) == 65
    assert all(isinstance(x, str) and x.strip() for x in treat.TREATS)

    class FakeUser:
        def __init__(self, user_id, first_name="Тест", username="test_user"):
            self.id = user_id
            self.first_name = first_name
            self.username = username

    class FakeClient:
        def __init__(self):
            self.handlers = []
            self.sent = []

        def on(self, builder):
            def decorator(handler):
                self.handlers.append((builder, handler))
                return handler
            return decorator

        async def get_entity(self, entity):
            if entity == "missing":
                raise ValueError("Пользователь не найден")
            if isinstance(entity, int):
                return FakeUser(entity, '<Имя & тест>')
            return FakeUser(321, '<Имя & тест>')

        async def send_human_message(self, chat_id, message, **kwargs):
            self.sent.append((chat_id, message, kwargs))

    client = FakeClient()
    treat.register_treat(client)
    assert len(client.handlers) == 1

    handler = client.handlers[0][1]

    class FakeMatch:
        def __init__(self, username=None):
            self.username = username

        def group(self, number):
            return self.username if number == 1 else None

    class FakeEvent:
        is_group = True
        chat_id = 654
        id = 777

        def __init__(self, client, username):
            self.client = client
            self.pattern_match = FakeMatch(username)

        async def get_reply_message(self):
            return None

    old_user = treat.User
    old_db = randomizer.DB_FILE

    with tempfile.TemporaryDirectory(prefix="core_treat_") as directory:
        try:
            treat.User = FakeUser
            randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"

            asyncio.run(handler(FakeEvent(client, "test_user")))

            assert len(client.sent) == 1
            message = client.sent[-1][1]
            assert "tg://user?id=321" in message
            assert "&lt;Имя &amp; тест&gt;" in message
            assert "Приятного аппетита!" in message
            assert client.sent[-1][2].get("parse_mode") == "html"

            client.sent.clear()
            asyncio.run(handler(FakeEvent(client, "missing")))
            assert len(client.sent) == 1
            assert "Не удалось найти участника" in client.sent[0][1]
        finally:
            treat.User = old_user
            randomizer.DB_FILE = old_db

    return "65 угощений, регистрация, выбор пользователя, HTML и ошибка поиска проверены"

'''

source = source.replace(marker, tests + marker, 1)

source = source.replace(
    '"развлекательные_команды.paradox",',
    '"развлекательные_команды.paradox",\n'
    '        "развлекательные_команды.pidor",\n'
    '        "развлекательные_команды.treat",',
    1,
)

source = source.replace(
    '("Paradox", _test_paradox),',
    '("Paradox", _test_paradox),\n'
    '        ("Pidor", _test_pidor),\n'
    '        ("Treat", _test_treat),',
    1,
)

path.write_text(source, encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("ПАТЧ УСТАНОВЛЕН")
print("Резервная копия:", backup)
print("Синтаксис testing.py проверен.")
