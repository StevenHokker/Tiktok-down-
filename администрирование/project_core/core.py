import inspect
import time

from .models import (
    ComponentResult,
    CoreReport,
    current_timestamp,
)
from .config import COMPONENTS


class ProjectCore:
    """
    Центральный диспетчер PROJECT CORE.

    Не выполняет диагностику самостоятельно.
    Управляет компонентами и объединяет их результаты.
    """

    def __init__(self, context=None):
        self.context = context or {}
        self.components = {}

    def register_component(self, name, handler):
        if name not in COMPONENTS:
            raise ValueError(
                f"Неизвестный компонент PROJECT CORE: {name}"
            )

        if not callable(handler):
            raise TypeError("Обработчик компонента должен быть callable")

        if name in self.components:
            raise ValueError(
                f"Компонент уже зарегистрирован: {name}"
            )

        self.components[name] = handler

    def available_components(self):
        return tuple(self.components.keys())

    @staticmethod
    def aggregate_status(results):
        statuses = [item.status for item in results]

        if not statuses:
            return "unavailable"

        if "error" in statuses:
            return "error"

        if "unavailable" in statuses:
            return "unavailable"

        if "warning" in statuses:
            return "warning"

        if all(status == "skip" for status in statuses):
            return "skip"

        return "ok"

    async def run_component(self, name):
        handler = self.components.get(name)

        if handler is None:
            return ComponentResult(
                component=name,
                status="unavailable",
                errors=["Компонент не зарегистрирован"],
            )

        started = time.monotonic()
        timestamp = current_timestamp()

        try:
            result = handler(self.context)

            if inspect.isawaitable(result):
                result = await result

            if not isinstance(result, ComponentResult):
                raise TypeError(
                    "Компонент должен вернуть ComponentResult"
                )

            if result.component != name:
                raise ValueError(
                    "Имя компонента в результате не совпадает"
                )

            result.duration = time.monotonic() - started
            result.started_at = timestamp

            return result

        except Exception as exc:
            return ComponentResult(
                component=name,
                status="error",
                started_at=timestamp,
                duration=time.monotonic() - started,
                errors=[
                    f"{type(exc).__name__}: {exc}"
                ],
            )

    async def run(self, selected=None):
        started = time.monotonic()
        timestamp = current_timestamp()

        selected = (
            list(COMPONENTS)
            if selected is None
            else list(selected)
        )

        unknown = [
            name for name in selected
            if name not in COMPONENTS
        ]

        if unknown:
            return CoreReport(
                status="error",
                started_at=timestamp,
                duration=time.monotonic() - started,
                errors=[
                    "Неизвестные компоненты: "
                    + ", ".join(unknown)
                ],
            )

        results = []

        for name in selected:
            result = await self.run_component(name)
            results.append(result)

        errors = [
            f"{item.component}: {error}"
            for item in results
            for error in item.errors
        ]

        warnings = [
            f"{item.component}: {warning}"
            for item in results
            for warning in item.warnings
        ]

        return CoreReport(
            status=self.aggregate_status(results),
            started_at=timestamp,
            duration=time.monotonic() - started,
            components=results,
            errors=errors,
            warnings=warnings,
            metadata={
                "version": "3.0.0",
                "requested": selected,
                "available": list(self.available_components()),
            },
        )
