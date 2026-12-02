import asyncio
import inspect
import time

from .config import PROJECT_ROOT
from .models import CheckResult, ComponentResult


AUTH_TIMEOUT = 5


def _get(context, name, default=None):
    if isinstance(context, dict):
        return context.get(name, default)

    return getattr(context, name, default)


async def _check_authorization(client):
    checker = getattr(client, "is_user_authorized", None)

    if not callable(checker):
        return None, "Метод проверки авторизации недоступен"

    try:
        result = checker()

        if inspect.isawaitable(result):
            result = await asyncio.wait_for(
                result,
                timeout=AUTH_TIMEOUT,
            )

        return bool(result), ""

    except asyncio.TimeoutError:
        return None, "Истекло время ожидания проверки авторизации"

    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _get_handlers(client):
    builders = getattr(client, "_event_builders", None)

    if builders is None:
        return None, []

    result = []

    try:
        for item in builders:
            if not isinstance(item, tuple) or len(item) < 2:
                continue

            builder, callback = item[0], item[1]

            result.append({
                "callback": getattr(
                    callback,
                    "__name__",
                    type(callback).__name__,
                ),
                "module": getattr(callback, "__module__", None),
                "event": type(builder).__name__,
            })

        return len(result), result

    except Exception:
        return None, []


def _get_tasks():
    try:
        current = asyncio.current_task()
        tasks = asyncio.all_tasks()

        active = [
            task for task in tasks
            if task is not current and not task.done()
        ]

        return {
            "count": len(active),
            "tasks": [
                {
                    "name": task.get_name(),
                    "state": "running",
                }
                for task in active
            ],
        }

    except RuntimeError:
        return None


def _get_uptime(start_time):
    if start_time is None:
        return None

    try:
        return max(0.0, time.monotonic() - float(start_time))
    except (TypeError, ValueError):
        return None


async def run_runtime(context=None) -> ComponentResult:
    """Проверяет состояние работающего приложения."""

    started = time.monotonic()
    context = context or {}

    client = _get(context, "client")
    owner_id = _get(context, "OWNER_ID")
    start_time = _get(context, "START_TIME")

    checks = []
    errors = []
    warnings = []

    if client is None:
        return ComponentResult(
            component="runtime",
            status="unavailable",
            duration=time.monotonic() - started,
            checks=[
                CheckResult(
                    name="Telegram client",
                    status="unavailable",
                    details="Клиент не передан в контекст.",
                )
            ],
            warnings=[
                "Для Runtime необходим контекст работающего бота."
            ],
        )

    # 1. Состояние соединения.
    connected = False
    connection_error = None

    try:
        checker = getattr(client, "is_connected", None)

        if callable(checker):
            connected = bool(checker())
        else:
            connection_error = "Метод is_connected недоступен"

    except Exception as exc:
        connection_error = f"{type(exc).__name__}: {exc}"

    checks.append(
        CheckResult(
            name="Telegram connection",
            status=(
                "ok" if connected
                else "error" if connection_error
                else "warning"
            ),
            details=(
                "Соединение активно"
                if connected
                else connection_error or "Клиент отключён"
            ),
        )
    )

    if connection_error:
        errors.append(connection_error)
    elif not connected:
        warnings.append("Telegram-клиент сейчас не подключён.")

    # 2. Авторизация.
    if connected:
        authorized, auth_error = await _check_authorization(client)

        if authorized is True:
            auth_status = "ok"
            auth_details = "Аккаунт авторизован"

        elif authorized is False:
            auth_status = "error"
            auth_details = "Аккаунт не авторизован"
            errors.append(auth_details)

        else:
            auth_status = "unavailable"
            auth_details = auth_error

    else:
        auth_status = "skip"
        auth_details = "Проверка пропущена: нет соединения"

    checks.append(
        CheckResult(
            name="Telegram authorization",
            status=auth_status,
            details=auth_details,
        )
    )

    # 3. Зарегистрированные обработчики.
    handler_count, handlers = _get_handlers(client)

    checks.append(
        CheckResult(
            name="Event handlers",
            status=(
                "unavailable"
                if handler_count is None
                else "ok" if handler_count > 0
                else "warning"
            ),
            details=(
                "Информация о регистрациях недоступна"
                if handler_count is None
                else f"Зарегистрировано обработчиков: {handler_count}"
            ),
            metadata={"handlers": handlers},
        )
    )

    if handler_count == 0:
        warnings.append("Не обнаружено зарегистрированных обработчиков.")

    # 4. Фоновые задачи asyncio.
    task_data = _get_tasks()

    checks.append(
        CheckResult(
            name="Asyncio tasks",
            status="ok" if task_data is not None else "unavailable",
            details=(
                f"Активных фоновых задач: {task_data['count']}"
                if task_data is not None
                else "Сведения о задачах недоступны"
            ),
        )
    )

    # 5. Время работы.
    uptime = _get_uptime(start_time)

    checks.append(
        CheckResult(
            name="Process uptime",
            status="ok" if uptime is not None else "unavailable",
            details=(
                f"Время работы: {uptime:.1f} секунд"
                if uptime is not None
                else "Время запуска не передано"
            ),
        )
    )

    # 6. Идентификатор владельца.
    checks.append(
        CheckResult(
            name="Owner context",
            status="ok" if owner_id is not None else "unavailable",
            details=(
                "OWNER_ID передан"
                if owner_id is not None
                else "OWNER_ID отсутствует в контексте"
            ),
        )
    )

    # 7. Ошибки, переданные внешним журналом.
    runtime_errors_raw = _get(context, "runtime_errors", [])

    if runtime_errors_raw is None:
        runtime_errors = []
    elif isinstance(runtime_errors_raw, (list, tuple)):
        runtime_errors = list(runtime_errors_raw)
    else:
        runtime_errors = []
        warnings.append(
            "Внешний журнал runtime_errors имеет неподдерживаемый формат."
        )

    if runtime_errors:
        warnings.append(
            f"Внешний журнал передал ошибок: {len(runtime_errors)}"
        )

    has_unavailable = any(
        check.status == "unavailable"
        for check in checks
    )

    status = (
        "error" if errors
        else "warning" if warnings or has_unavailable
        else "ok"
    )

    return ComponentResult(
        component="runtime",
        status=status,
        duration=time.monotonic() - started,
        checks=checks,
        errors=errors,
        warnings=warnings,
        metadata={
            "connected": connected,
            "authorized": (
                authorized if connected else None
            ),
            "handler_count": handler_count,
            "handlers": handlers,
            "tasks": task_data,
            "uptime_seconds": uptime,
            "owner_id_available": owner_id is not None,
            "runtime_errors": list(runtime_errors),
            "project_root": str(PROJECT_ROOT),
        },
    )
