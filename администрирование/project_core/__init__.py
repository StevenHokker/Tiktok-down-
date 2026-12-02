"""
PROJECT CORE 3.0

Центральная инфраструктура диагностики и анализа проекта.
"""

from .core import ProjectCore
from .models import CheckResult, ComponentResult, CoreReport

__version__ = "3.0.0"

__all__ = [
    "ProjectCore",
    "CheckResult",
    "ComponentResult",
    "CoreReport",
]
