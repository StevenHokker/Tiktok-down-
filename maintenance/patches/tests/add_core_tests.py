from pathlib import Path
from datetime import datetime
import shutil
import sys

path = Path("администрирование/project_core/testing.py")
source = path.read_text(encoding="utf-8")

backup = path.with_name(
    f"testing.py.before_core_tests_{datetime.now():%Y%m%d_%H%M%S}"
)
shutil.copy2(path, backup)

if "def _test_core():" in source:
    print("Тесты Core уже существуют. Изменения не внесены.")
    sys.exit(1)

anchor = "async def run_testing(context=None) -> ComponentResult:"

if source.count(anchor) != 1:
    print("Не найден однозначный участок вставки.")
    sys.exit(1)

new_tests = '''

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
    from .models import CheckResult, ComponentResult, CoreReport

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

'''

source = source.replace(anchor, new_tests + "\n" + anchor, 1)

test_anchor = '        ("Treat", _test_treat),'

if source.count(test_anchor) != 1:
    print("Не найдено однозначное место регистрации тестов.")
    sys.exit(1)

source = source.replace(
    test_anchor,
    '        ("Core", _test_core),\n'
    '        ("Models", _test_models),\n'
    '        ("Bootstrap", _test_bootstrap),\n'
    + test_anchor,
    1,
)

source = source.replace(
    '"Шесть модулей загружены; начальная SQLite-база изолирована"',
    'f"{len(modules)} модулей загружены; начальная SQLite-база изолирована"',
    1,
)

path.write_text(source, encoding="utf-8")

print("Патч применён.")
print("Резервная копия:", backup)
print("Добавлено тестов: Core, Models, Bootstrap")
