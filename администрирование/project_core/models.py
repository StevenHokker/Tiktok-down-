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
