from pathlib import Path
from datetime import datetime
import shutil
import py_compile

path = Path("администрирование/project_core/testing.py")
source = path.read_text(encoding="utf-8")

old_calls = source.count("asyncio.run(handler(")
if old_calls != 4:
    raise SystemExit(
        f"Ожидалось 4 вызова asyncio.run, найдено: {old_calls}. "
        "Файл не изменён."
    )

if "_run_async_isolated" in source:
    raise SystemExit("Вспомогательная функция уже существует. Файл не изменён.")

backup = path.with_name(
    f"testing.py.backup_{datetime.now():%Y%m%d_%H%M%S}"
)
shutil.copy2(path, backup)

helper = '''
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


'''

marker = "def _test_pidor():"
if marker not in source:
    raise SystemExit("Функция _test_pidor не найдена.")

source = source.replace(marker, helper + marker, 1)
source = source.replace(
    "asyncio.run(handler(",
    "_run_async_isolated(handler("
)

path.write_text(source, encoding="utf-8")
py_compile.compile(str(path), doraise=True)

print("Исправление установлено.")
print("Заменено вызовов:", old_calls)
print("Резервная копия:", backup)
print("Синтаксис testing.py: OK")
