from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any


VALID_STATUSES = {
    "ok",
    "warning",
    "error",
    "skip",
    "unavailable",
}


def format_exception(exc) -> str:
    """Тип и текст исключения; при пустом тексте добавляет место падения."""
    import traceback

    name = type(exc).__name__
    text = str(exc).strip()

    if text:
        return f"{name}: {text}"

    try:
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        where = f"{frame.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{frame.lineno}"
        code = (frame.line or "").strip()
        return f"{name} в {where}: {code}" if code else f"{name} в {where}"
    except Exception:
        return name


def current_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class CheckResult:
    name: str
    status: str
    details: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Недопустимый статус: {self.status}")

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ComponentResult:
    component: str
    status: str = "ok"
    started_at: str = field(default_factory=current_timestamp)
    duration: float = 0.0

    checks: list[CheckResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Недопустимый статус: {self.status}")

    def to_dict(self) -> dict:
        return {
            "component": self.component,
            "status": self.status,
            "started_at": self.started_at,
            "duration": self.duration,
            "checks": [item.to_dict() for item in self.checks],
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "metadata": dict(self.metadata),
        }


@dataclass
class CoreReport:
    status: str
    started_at: str
    duration: float = 0.0

    components: list[ComponentResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "started_at": self.started_at,
            "duration": self.duration,
            "components": [
                component.to_dict()
                for component in self.components
            ],
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "metadata": dict(self.metadata),
        }
