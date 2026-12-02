import asyncio
import importlib
import sqlite3
import sys
import tempfile
import time

from pathlib import Path
from types import SimpleNamespace

from .models import CheckResult, ComponentResult, format_exception



def _load_test_modules():
    """Загружает тестовые модули с временной SQLite-базой."""

    global _TEST_DB_TEMP, _TEST_RANDOMIZER_ORIGINAL_PATHS

    randomizer_name = "внутренняя_кухня.randomizer"

    current_temp = globals().get("_TEST_DB_TEMP")
    if current_temp is None or not Path(current_temp.name).is_dir():
        current_temp = tempfile.TemporaryDirectory(
            prefix="project_core_bootstrap_"
        )
        _TEST_DB_TEMP = current_temp

    directory = Path(current_temp.name)
    bootstrap_db = directory / "bootstrap.sqlite3"
    randomizer = sys.modules.get(randomizer_name)

    if randomizer is None:
        original_connect = sqlite3.connect

        def isolated_connect(database, *args, **kwargs):
            try:
                if Path(str(database)).name == "randomizer_state.sqlite3":
                    database = str(bootstrap_db)
            except (TypeError, ValueError):
                pass
            return original_connect(database, *args, **kwargs)

        try:
            sqlite3.connect = isolated_connect
            randomizer = importlib.import_module(randomizer_name)
        finally:
            sqlite3.connect = original_connect

    # Сохраняем исходные пути один раз на весь запуск тестов.
    if globals().get("_TEST_RANDOMIZER_ORIGINAL_PATHS") is None:
        _TEST_RANDOMIZER_ORIGINAL_PATHS = (
            getattr(randomizer, "DB_FILE", None),
            getattr(randomizer, "LEGACY_FILE", None),
        )

    # Тесты работают только с временной базой.
    randomizer.DB_FILE = bootstrap_db
    randomizer.LEGACY_FILE = directory / "missing.json"
    randomizer._init()

    modules = [
        randomizer_name,
        "развлекательные_команды.reputation",
        "развлекательные_команды.court",
        "развлекательные_команды.predictions",
        "внутренняя_кухня.human_behavior",
        "развлекательные_команды.warcrime",
        "развлекательные_команды.fake_news",
        "развлекательные_команды.pidor",
        "развлекательные_команды.treat",
    ]

    for name in modules:
        if name not in sys.modules:
            importlib.import_module(name)

    return (
        f"{len(modules)} модулей загружены; "
        "SQLite изолирована на время тестирования"
    )

def _module(name):
    """Получает уже загруженный модуль, не импортируя его повторно."""
    return sys.modules.get(name)


def _run_test(name, function, checks, errors):
    """Выполняет отдельный тест и сохраняет результат."""
    try:
        result = function()

        if asyncio.iscoroutine(result):
            raise TypeError("Тест не должен возвращать coroutine")

        checks.append(
            CheckResult(
                name=name,
                status="ok",
                details=str(result or "Тест пройден"),
            )
        )

    except Exception as exc:
        details = format_exception(exc)

        checks.append(
            CheckResult(
                name=name,
                status="error",
                details=details,
            )
        )

        errors.append(f"{name}: {details}")


def _require_module(name):
    module = _module(name)

    if module is None:
        raise RuntimeError(
            f"Модуль {name} ещё не загружен. "
            "Тестирование без его импорта."
        )

    return module


def _test_reputation():
    reputation = _require_module(
        "развлекательные_команды.reputation"
    )

    with tempfile.TemporaryDirectory(
        prefix="project_core_reputation_"
    ) as directory:

        old_db = reputation.DB

        try:
            reputation.DB = Path(directory) / "test.db"

            reputation.init_db()

            # Создаём старую запись.
            with reputation.connect() as db:
                db.execute(
                    """
                    INSERT INTO votes
                    (chat_id, voter_id, target_id,
                     value, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (1, 10, 20, 1, 100, 100),
                )

                # Повторно разрешаем миграцию.
                db.execute(
                    "DELETE FROM reputation_migrations "
                    "WHERE name = ?",
                    ("legacy_votes",),
                )

            reputation.init_db()

            positive, negative = reputation.get_stats(1, 20)

            if (positive, negative) != (1, 0):
                raise AssertionError(
                    f"Миграция дала {(positive, negative)}, "
                    "ожидалось (1, 0)"
                )

            # Проверяем подсчёт отрицательных голосов.
            with reputation.connect() as db:
                db.execute(
                    """
                    INSERT INTO vote_events
                    (chat_id, voter_id, target_id, value, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (1, 11, 20, -1, 200),
                )

            result = reputation.get_stats(1, 20)

            if result != (1, 1):
                raise AssertionError(
                    f"Статистика: {result}, ожидалось (1, 1)"
                )

        finally:
            reputation.DB = old_db

    # Проверяем границы всех рангов.
    for threshold, title in reputation.RANKS:
        actual = reputation.get_rank(threshold)

        if actual != title:
            raise AssertionError(
                f"Неверный ранг на границе {threshold}"
            )

    if reputation.get_overall_rank(10, 5) != reputation.get_rank(5):
        raise AssertionError("Ошибка расчёта общего рейтинга")

    return "Миграция, статистика и границы рангов проверены"


def _test_court():
    court = _require_module(
        "развлекательные_команды.court"
    )

    valid = {
        "number": 105,
        "title": "Статья УК РФ",
        "url": "https://example.invalid/article",
    }

    if not court.is_criminal_article(valid):
        raise AssertionError("Статья 105 должна пройти фильтр")

    invalid_numbers = [
        104,
        362,
        "не число",
    ]

    for number in invalid_numbers:
        article = dict(valid)
        article["number"] = number

        if court.is_criminal_article(article):
            raise AssertionError(
                f"Некорректный номер прошёл фильтр: {number}"
            )

    revoked = dict(valid)
    revoked["title"] = "Статья утратила силу"

    if court.is_criminal_article(revoked):
        raise AssertionError("Отменённая статья прошла фильтр")

    # Проверка обработки имени.
    user = SimpleNamespace(
        id=42,
        first_name="Тест\x00 & <пользователь>",
        username="test",
    )

    mention = court.mention(user)

    if "\x00" in mention:
        raise AssertionError("Управляющий символ не удалён")

    if "&amp;" not in mention or "&lt;" not in mention:
        raise AssertionError("HTML-экранирование не работает")

    # Проверка JSON-кэша в отдельном каталоге.
    with tempfile.TemporaryDirectory(
        prefix="project_core_court_"
    ) as directory:

        old_cache = court.CACHE

        try:
            court.CACHE = Path(directory) / "cache.json"

            empty = court.load_cache()

            if empty != {"articles": [], "texts": {}}:
                raise AssertionError("Некорректный пустой кэш")

            data = {
                "articles": [valid],
                "texts": {"test": "Текст"},
            }

            court.save_cache(data)

            loaded = court.load_cache()

            if loaded != data:
                raise AssertionError("Кэш не сохранился корректно")

            court.CACHE.write_text(
                "{broken json",
                encoding="utf-8",
            )

            recovered = court.load_cache()

            if recovered != {"articles": [], "texts": {}}:
                raise AssertionError("Некорректное восстановление кэша")

        finally:
            court.CACHE = old_cache

    return "Фильтр статей, HTML и JSON-кэш проверены"


def _test_randomizer():
    randomizer = _require_module(
        "внутренняя_кухня.randomizer"
    )

    with tempfile.TemporaryDirectory(
        prefix="project_core_randomizer_"
    ) as directory:

        old_db = randomizer.DB_FILE
        old_legacy = randomizer.LEGACY_FILE

        try:
            randomizer.DB_FILE = Path(directory) / "test.sqlite3"
            randomizer.LEGACY_FILE = Path(directory) / "missing.json"

            randomizer._init()

            items = ["A", "B", "C", "D"]

            # Полный цикл не должен повторять элементы.
            selected = [
                randomizer.choice(
                    "testing.choice",
                    items,
                    chat_id=900001,
                )
                for _ in range(len(items))
            ]

            if len(set(selected)) != len(items):
                raise AssertionError(
                    f"В цикле обнаружены повторы: {selected}"
                )

            # Начало следующего цикла не должно совпадать
            # с последним элементом предыдущего.
            next_item = randomizer.choice(
                "testing.choice",
                items,
                chat_id=900001,
            )

            if next_item == selected[-1]:
                raise AssertionError(
                    "Повторился последний элемент предыдущего цикла"
                )

            # Проверяем sample.
            sample = randomizer.sample(
                "testing.sample",
                list(range(10)),
                5,
                chat_id=900002,
            )

            if len(sample) != 5 or len(set(sample)) != 5:
                raise AssertionError(
                    f"Некорректная выборка: {sample}"
                )

            # Граничные случаи.
            if randomizer.choice(
                "testing.single",
                ["only"],
                chat_id=900003,
            ) != "only":
                raise AssertionError("Ошибка выбора единственного элемента")

            for invalid in (
                lambda: randomizer.choice("empty", [], 900004),
                lambda: randomizer.sample("invalid", [1, 2], 3, 900005),
                lambda: randomizer.sample("negative", [1, 2], -1, 900006),
            ):
                try:
                    invalid()
                except ValueError:
                    pass
                else:
                    raise AssertionError(
                        "Не вызван ValueError для некорректных данных"
                    )

        finally:
            randomizer.DB_FILE = old_db
            randomizer.LEGACY_FILE = old_legacy

    return "Циклы, отсутствие повторов, выборки и границы проверены"


def _test_predictions():
    predictions = _require_module(
        "развлекательные_команды.predictions"
    )

    randomizer = _require_module(
        "внутренняя_кухня.randomizer"
    )

    user = SimpleNamespace(
        id=77,
        first_name="A&B <test>",
    )

    mention = predictions.mention(user)

    if "A&amp;B &lt;test&gt;" not in mention:
        raise AssertionError("HTML-экранирование имени не работает")

    if not predictions.LEVELS:
        raise AssertionError("Список уровней пуст")

    for title, items in predictions.LEVELS:
        if not title or not items:
            raise AssertionError(
                f"Пустая категория или список: {title}"
            )

    # Проверяем получение предсказания на временной БД.
    with tempfile.TemporaryDirectory(
        prefix="project_core_predictions_"
    ) as directory:

        old_db = randomizer.DB_FILE
        old_legacy = randomizer.LEGACY_FILE

        try:
            randomizer.DB_FILE = Path(directory) / "test.sqlite3"
            randomizer.LEGACY_FILE = Path(directory) / "missing.json"
            randomizer._init()

            title, prediction = predictions.get_level(
                chat_id=900007
            )

            matching = {
                name: items
                for name, items in predictions.LEVELS
            }

            if title not in matching:
                raise AssertionError(
                    f"Неизвестная категория: {title}"
                )

            if prediction not in matching[title]:
                raise AssertionError(
                    "Предсказание не принадлежит выбранной категории"
                )

        finally:
            randomizer.DB_FILE = old_db
            randomizer.LEGACY_FILE = old_legacy

    return "Категории, предсказания и HTML проверены"


def _test_human_behavior():
    behavior = _require_module(
        "внутренняя_кухня.human_behavior"
    )

    if behavior.NORMAL_MIN_DELAY > behavior.NORMAL_MAX_DELAY:
        raise AssertionError("Некорректный диапазон задержек")

    if behavior.FAST_DELAY <= 0:
        raise AssertionError("FAST_DELAY должен быть положительным")

    low, high = behavior.DELAY_JITTER

    if low <= 0 or high < low:
        raise AssertionError("Некорректный DELAY_JITTER")

    class FakeClient:
        async def send_message(self, *args, **kwargs):
            return "sent"

    client = FakeClient()

    behavior.install_human_behavior(client)

    wrapped = client.send_message

    if not getattr(client, "_human_behavior_installed", False):
        raise AssertionError("Флаг установки не выставлен")

    if not callable(client.send_human_message):
        raise AssertionError("send_human_message не создан")

    # Повторная установка не должна заменять обёртку.
    behavior.install_human_behavior(client)

    if client.send_message is not wrapped:
        raise AssertionError("Повторная установка изменила обработчик")

    return "Параметры задержек и повторная установка проверены"


def _test_warcrime():
    warcrime = _require_module(
        "развлекательные_команды.warcrime"
    )
    randomizer = _require_module(
        "внутренняя_кухня.randomizer"
    )

    cases = warcrime.load_warcrime_cases()

    if not cases:
        raise AssertionError("База исторических дел пуста")

    required = {
        "id", "title", "date", "place", "victims",
        "details", "scale", "qualification", "verdict",
        "country", "conflict",
    }

    ids = []

    for index, case in enumerate(cases):
        if not isinstance(case, dict):
            raise AssertionError(f"Запись {index} не является словарём")

        if not required.issubset(case):
            raise AssertionError(f"В записи {index} отсутствуют обязательные поля")

        if any(not str(case[key]).strip() for key in required):
            raise AssertionError(f"В записи {index} есть пустые обязательные поля")

        ids.append(str(case["id"]))

    if len(ids) != len(set(ids)):
        raise AssertionError("В базе обнаружены повторяющиеся ID")

    with tempfile.TemporaryDirectory(
        prefix="project_core_warcrime_"
    ) as directory:
        old_db = randomizer.DB_FILE
        old_legacy = randomizer.LEGACY_FILE

        try:
            randomizer.DB_FILE = Path(directory) / "test.sqlite3"
            randomizer.LEGACY_FILE = Path(directory) / "missing.json"
            randomizer._init()

            selected = randomizer.choice_grouped(
                "warcrime.testing",
                cases,
                "country",
                "conflict",
                900008,
            )

            if selected not in cases:
                raise AssertionError(
                    "Рандомизатор вернул дело, которого нет в базе"
                )

        finally:
            randomizer.DB_FILE = old_db
            randomizer.LEGACY_FILE = old_legacy

    class FakeClient:
        def __init__(self):
            self.handlers = []

        def on(self, event):
            def decorator(handler):
                self.handlers.append((event, handler))
                return handler
            return decorator

    client = FakeClient()
    warcrime.register_warcrime(client)

    if len(client.handlers) != 1:
        raise AssertionError(
            f"Ожидался один обработчик, получено: {len(client.handlers)}"
        )

    if not callable(client.handlers[0][1]):
        raise AssertionError("Обработчик команды не является функцией")

    return (
        f"База: {len(cases)} дел; ID уникальны; "
        "группировка и регистрация обработчика проверены"
    )




def _test_fake_news():
    fake_news = _require_module(
        "развлекательные_команды.fake_news"
    )
    randomizer = _require_module(
        "внутренняя_кухня.randomizer"
    )

    # Проверяем согласованность исходных данных.
    if not fake_news.TOPICS:
        raise AssertionError("Список тем пуст")

    if not fake_news.GROUPS:
        raise AssertionError("Список групп пуст")

    if not fake_news.MOTIVES:
        raise AssertionError("Список мотивов пуст")

    if set(fake_news.SOURCE_LINES) != set(fake_news.GROUPS):
        raise AssertionError(
            "Набор SOURCE_LINES не совпадает с GROUPS"
        )

    if set(fake_news.CULPRIT_LINES) != set(fake_news.GROUPS):
        raise AssertionError(
            "Набор CULPRIT_LINES не совпадает с GROUPS"
        )

    for topic, variants in fake_news.TOPICS.items():
        if not isinstance(variants, list) or not variants:
            raise AssertionError(
                f"Тема {topic!r} не содержит вариантов"
            )

    for group in fake_news.GROUPS:
        for collection_name, collection in (
            ("SOURCE_LINES", fake_news.SOURCE_LINES),
            ("CULPRIT_LINES", fake_news.CULPRIT_LINES),
        ):
            variants = collection[group]
            if isinstance(variants, list) and not variants:
                raise AssertionError(
                    f"{collection_name}: пустой список для {group}"
                )
            if isinstance(variants, str) and not variants.strip():
                raise AssertionError(
                    f"{collection_name}: пустая строка для {group}"
                )

    for motive, description in fake_news.MOTIVES.items():
        if not motive.strip() or not description.strip():
            raise AssertionError("Обнаружен пустой мотив")

    if not fake_news.ENDING:
        raise AssertionError("Список завершений пуст")

    # Проверяем генерацию настоящим рандомизатором
    # на отдельной временной SQLite-базе.
    with tempfile.TemporaryDirectory(
        prefix="project_core_fake_news_"
    ) as directory:
        old_db = randomizer.DB_FILE
        old_legacy = randomizer.LEGACY_FILE

        try:
            randomizer.DB_FILE = Path(directory) / "test.sqlite3"
            randomizer.LEGACY_FILE = Path(directory) / "missing.json"
            randomizer._init()

            for chat_id in range(900100, 900130):
                text = fake_news.generate_text(chat_id)

                if not isinstance(text, str) or not text.strip():
                    raise AssertionError(
                        f"Пустая генерация для chat_id={chat_id}"
                    )

                required_parts = (
                    "BREAKING NEWS",
                    "Предполагаемый мотив:",
                    "Виновные:",
                )

                for part in required_parts:
                    if part not in text:
                        raise AssertionError(
                            f"В новости отсутствует блок: {part}"
                        )

        finally:
            randomizer.DB_FILE = old_db
            randomizer.LEGACY_FILE = old_legacy

    # Проверяем регистрацию обработчика.
    class FakeClient:
        def __init__(self):
            self.handlers = []

        def on(self, event):
            def decorator(handler):
                self.handlers.append((event, handler))
                return handler
            return decorator

    client = FakeClient()
    fake_news.register_fake_news(client)

    if len(client.handlers) != 1:
        raise AssertionError(
            f"Ожидался один обработчик, получено: {len(client.handlers)}"
        )

    if not callable(client.handlers[0][1]):
        raise AssertionError("Обработчик не является функцией")

    return (
        f"Тем: {len(fake_news.TOPICS)}; "
        f"групп: {len(fake_news.GROUPS)}; "
        "30 генераций проверены; обработчик зарегистрирован"
    )








def _run_async_isolated(coro):
    """Выполняет coroutine в отдельном потоке с собственным event loop."""
    import asyncio
    import threading

    result = {}


    def runner():
        try:
            result["value"] = asyncio.run(coro)
        except BaseException as exc:
            result["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()

    if "error" in result:
        raise result["error"]

    return result.get("value")


def _test_pidor():
    import asyncio
    import tempfile
    import time
    from pathlib import Path
    from types import SimpleNamespace

    pidor = _require_module("развлекательные_команды.pidor")
    randomizer = _require_module("внутренняя_кухня.randomizer")

    assert len(pidor.INTRODUCTIONS) >= 50
    assert len(pidor.PREPARATIONS) >= 50
    assert len(set(pidor.INTRODUCTIONS)) == len(pidor.INTRODUCTIONS)
    assert len(set(pidor.PREPARATIONS)) == len(pidor.PREPARATIONS)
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
    old_legacy = randomizer.LEGACY_FILE

    with tempfile.TemporaryDirectory(prefix="core_pidor_") as directory:
        try:
            pidor.__file__ = str(Path(directory) / "pidor.py")
            randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"
            randomizer.LEGACY_FILE = Path(directory) / "missing.json"
            randomizer._init()
            randomizer._init()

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
            randomizer.LEGACY_FILE = old_legacy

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
    old_legacy = randomizer.LEGACY_FILE
    old_sleep = pidor.asyncio.sleep

    async def instant_sleep(_):
        return None

    old_handler_file = pidor.__file__
    from внутренняя_кухня import members_cache as _mc
    _old_mc_db = _mc.DB_FILE
    with tempfile.TemporaryDirectory(prefix="core_pidor_handler_") as directory:
        try:
            pidor.__file__ = str(Path(directory) / "pidor.py")
            randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"
            randomizer.LEGACY_FILE = Path(directory) / "missing.json"
            randomizer._init()
            randomizer._init()
            pidor.asyncio.sleep = instant_sleep
            _mc.DB_FILE = Path(directory) / "members.sqlite3"

            _run_async_isolated(handler(FakeEvent(client)))

            assert client.participant_limit is None
            assert len(client.sent) == 3
            assert "СЕГОДНЯШНИЙ ПИДОР" in client.sent[-1][1]
            assert "@winner" in client.sent[-1][1]
            assert client.sent[-1][2].get("parse_mode") == "html"

            _run_async_isolated(handler(FakeEvent(client)))
            assert len(client.sent) == 4
            assert "уже выбран" in client.sent[-1][1]
        finally:
            pidor.__file__ = old_handler_file
            _mc.DB_FILE = _old_mc_db
            pidor.asyncio.sleep = old_sleep
            randomizer.DB_FILE = old_db
            randomizer.LEGACY_FILE = old_legacy

    return f"{len(pidor.INTRODUCTIONS)}+{len(pidor.PREPARATIONS)} фраз, HTML, cooldown, фильтрация участников и обработчик проверены"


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
    old_legacy = randomizer.LEGACY_FILE

    with tempfile.TemporaryDirectory(prefix="core_treat_") as directory:
        try:
            treat.User = FakeUser
            randomizer.DB_FILE = Path(directory) / "randomizer.sqlite3"
            randomizer.LEGACY_FILE = Path(directory) / "missing.json"
            randomizer._init()
            randomizer._init()

            _run_async_isolated(handler(FakeEvent(client, "test_user")))

            assert len(client.sent) == 1
            message = client.sent[-1][1]
            assert "tg://user?id=321" in message
            assert "&lt;Имя &amp; тест&gt;" in message
            assert "Приятного аппетита!" in message
            assert client.sent[-1][2].get("parse_mode") == "html"

            client.sent.clear()
            _run_async_isolated(handler(FakeEvent(client, "missing")))
            assert len(client.sent) == 1
            assert "Не удалось найти участника" in client.sent[0][1]
        finally:
            treat.User = old_user
            randomizer.DB_FILE = old_db
            randomizer.LEGACY_FILE = old_legacy

    return "65 угощений, регистрация, выбор пользователя, HTML и ошибка поиска проверены"




def _test_core():
    from .core import ProjectCore
    from .models import ComponentResult

    core = ProjectCore(context={"test": True})

    def sync_handler(context):
        assert context["test"] is True
        return ComponentResult(component="inventory")

    async def async_handler(context):
        assert context["test"] is True
        return ComponentResult(component="integrity")

    core.register_component("inventory", sync_handler)
    core.register_component("integrity", async_handler)

    assert core.available_components() == ("inventory", "integrity")

    try:
        core.register_component("inventory", sync_handler)
        raise AssertionError("Повторная регистрация не отклонена")
    except ValueError:
        pass

    try:
        core.register_component("unknown", sync_handler)
        raise AssertionError("Неизвестный компонент принят")
    except ValueError:
        pass

    try:
        core.register_component("runtime", None)
        raise AssertionError("Некорректный обработчик принят")
    except TypeError:
        pass

    report = _run_async_isolated(
        core.run(selected=["inventory", "integrity"])
    )

    assert report.status == "ok"
    assert len(report.components) == 2
    assert all(item.status == "ok" for item in report.components)
    assert all(item.started_at for item in report.components)

    missing = _run_async_isolated(
        core.run_component("security")
    )
    assert missing.status == "unavailable"

    def failing_handler(context):
        raise RuntimeError("isolated test error")

    core.register_component("runtime", failing_handler)
    core.register_component(
        "testing",
        lambda context: ComponentResult(component="testing"),
    )

    report = _run_async_isolated(
        core.run(selected=["runtime", "testing"])
    )

    assert report.status == "error"
    assert report.components[0].status == "error"
    assert report.components[1].status == "ok"

    unknown = _run_async_isolated(
        core.run(selected=["not_a_component"])
    )
    assert unknown.status == "error"
    assert not unknown.components

    aggregate = ProjectCore.aggregate_status

    assert aggregate([]) == "unavailable"
    assert aggregate([ComponentResult("a", "error")]) == "error"
    assert aggregate([ComponentResult("a", "unavailable")]) == "unavailable"
    assert aggregate([ComponentResult("a", "warning")]) == "warning"
    assert aggregate([
        ComponentResult("a", "skip"),
        ComponentResult("b", "skip"),
    ]) == "skip"
    assert aggregate([
        ComponentResult("a", "skip"),
        ComponentResult("b", "ok"),
    ]) == "ok"

    return "Регистрация, sync/async запуск, ошибки и агрегация проверены"


def _test_models():
    from .models import (
        CheckResult,
        ComponentResult,
        CoreReport,
        format_exception,
    )

    assert format_exception(ValueError("boom")) == "ValueError: boom"

    try:
        assert False
    except AssertionError as exc:
        assert "AssertionError в testing.py:" in format_exception(exc)

    for status in ("ok", "warning", "error", "skip", "unavailable"):
        check = CheckResult(name="test", status=status)
        component = ComponentResult(component="test", status=status)

        assert check.to_dict()["status"] == status
        assert component.to_dict()["status"] == status

    try:
        CheckResult(name="test", status="invalid")
        raise AssertionError("Недопустимый статус CheckResult принят")
    except ValueError:
        pass

    try:
        ComponentResult(component="test", status="invalid")
        raise AssertionError("Недопустимый статус ComponentResult принят")
    except ValueError:
        pass

    check = CheckResult(
        name="sample",
        status="ok",
        details="test details",
        metadata={"value": 10},
    )

    component = ComponentResult(
        component="sample",
        status="ok",
        checks=[check],
        errors=["example"],
        warnings=["notice"],
        metadata={"source": "test"},
    )

    report = CoreReport(
        status="ok",
        started_at="2026-12-02T00:00:00+00:00",
        components=[component],
    )

    data = report.to_dict()

    assert data["status"] == "ok"
    assert data["components"][0]["checks"][0]["name"] == "sample"
    assert data["components"][0]["errors"] == ["example"]
    assert data["components"][0]["warnings"] == ["notice"]

    return "Статусы, валидация и сериализация моделей проверены"


def _test_bootstrap():
    from .config import COMPONENTS
    from .bootstrap import COMPONENT_HANDLERS, build_core

    assert set(COMPONENT_HANDLERS) == set(COMPONENTS)

    core = build_core(context={"isolated": True})

    assert set(core.available_components()) == set(COMPONENTS)
    assert core.context == {"isolated": True}

    for name in COMPONENTS:
        assert callable(core.components[name])
        assert core.components[name] is COMPONENT_HANDLERS[name]

    return "Все шесть компонентов зарегистрированы; обработчики соответствуют конфигурации"


def _extract_commands(pattern):
    """Какие команды увидят права доступа в шаблоне."""
    import re

    found = set()
    name_re = r"^([A-Za-zА-Яа-яЁё0-9_]+)"

    for match in re.finditer("/", pattern):
        tail = pattern[match.end():]

        if tail.startswith("(?:"):
            offset = 3
        elif tail.startswith("(") and not tail.startswith("(?"):
            offset = 1
        else:
            offset = None

        if offset is not None:
            closing = tail.find(")")

            if closing == -1:
                continue

            for part in tail[offset:closing].split("|"):
                found_name = re.match(name_re, part)

                if found_name:
                    found.add("/" + found_name.group(1).lower())
        else:
            found_name = re.match(name_re, tail)

            if found_name:
                found.add("/" + found_name.group(1).lower())

    return found


def _test_auto_modules():
    """Автопроверка: каждый модуль команд подключён, команды видны в /cmdrights."""
    import ast
    import re

    root = Path(__file__).resolve().parents[2]

    main_tree = ast.parse((root / "main.py").read_text(encoding="utf-8"))
    main_calls = {
        node.func.id
        for node in ast.walk(main_tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

    problems = []
    modules = 0
    functions = 0
    commands = set()
    command_start = re.compile(r"^(?:\(\?i\))?\^?/")

    for path in sorted((root / "развлекательные_команды").glob("*.py")):
        if path.name.startswith("__"):
            continue

        modules += 1
        tree = ast.parse(path.read_text(encoding="utf-8"))
        register_functions = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("register_")
        ]

        if not register_functions:
            problems.append(f"{path.name}: нет функции register_*")
            continue

        for function in register_functions:
            functions += 1

            if function.name not in main_calls:
                problems.append(
                    f"{path.name}: {function.name} не подключена в main.py"
                )

            for node in ast.walk(function):
                if not (isinstance(node, ast.keyword) and node.arg == "pattern"):
                    continue

                if not (
                    isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    continue

                pattern = node.value.value

                try:
                    re.compile(pattern)
                except re.error as exc:
                    problems.append(f"{path.name}: плохой шаблон ({exc})")
                    continue

                if command_start.match(pattern):
                    found = _extract_commands(pattern)

                    if not found:
                        problems.append(
                            f"{path.name}: команда в шаблоне не видна "
                            f"в /cmdrights: {pattern[:40]}"
                        )

                    commands.update(found)

    assert not problems, "; ".join(problems)

    return (
        f"Модулей: {modules}; функций регистрации: {functions}; "
        f"команд обнаружено: {len(commands)}; проблем: 0"
    )


async def run_testing(context=None) -> ComponentResult:
    """Изолированные логические тесты Project Core."""

    started = time.monotonic()
    checks = []
    errors = []

    try:
        _run_test(
            "Isolated module loading",
            _load_test_modules,
            checks,
            errors,
        )

        # При ошибке загрузки зависимые тесты запускать нельзя.
        if errors:
            passed = sum(check.status == "ok" for check in checks)
            failed = sum(check.status == "error" for check in checks)

            return ComponentResult(
                component="testing",
                status="error",
                duration=time.monotonic() - started,
                checks=checks,
                errors=errors,
                warnings=[],
                metadata={
                    "total": len(checks),
                    "passed": passed,
                    "failed": failed,
                    "isolated": False,
                },
            )

        tests = [
            ("Reputation", _test_reputation),
            ("Court", _test_court),
            ("Randomizer", _test_randomizer),
            ("Predictions", _test_predictions),
            ("Human Behavior", _test_human_behavior),
            ("Warcrime", _test_warcrime),
            ("Fake News", _test_fake_news),
            ("Pidor", _test_pidor),
            ("Core", _test_core),
            ("Models", _test_models),
            ("Bootstrap", _test_bootstrap),
            ("Treat", _test_treat),
            ("Auto modules", _test_auto_modules),
        ]

        for name, function in tests:
            _run_test(name, function, checks, errors)

        passed = sum(check.status == "ok" for check in checks)
        failed = sum(check.status == "error" for check in checks)

        return ComponentResult(
            component="testing",
            status="error" if failed else "ok",
            duration=time.monotonic() - started,
            checks=checks,
            errors=errors,
            warnings=[],
            metadata={
                "total": len(checks),
                "passed": passed,
                "failed": failed,
                "isolated": True,
            },
        )

    finally:
        # Восстанавливаем пути даже при исключении или раннем возврате.
        saved_paths = globals().pop(
            "_TEST_RANDOMIZER_ORIGINAL_PATHS", None
        )
        randomizer = sys.modules.get("внутренняя_кухня.randomizer")

        if saved_paths is not None and randomizer is not None:
            old_db, old_legacy = saved_paths

            if old_db is not None:
                randomizer.DB_FILE = old_db
            if old_legacy is not None:
                randomizer.LEGACY_FILE = old_legacy
