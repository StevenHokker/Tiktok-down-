"""Сборка и запуск PROJECT CORE 3.0."""

from .core import ProjectCore

from .inventory import run_inventory
from .integrity import run_integrity
from .runtime import run_runtime
from .testing import run_testing
from .security import run_security
from .registration_map import run_registration_map


COMPONENT_HANDLERS = {
    "inventory": run_inventory,
    "integrity": run_integrity,
    "runtime": run_runtime,
    "testing": run_testing,
    "security": run_security,
    "registration_map": run_registration_map,
}


def build_core(context=None) -> ProjectCore:
    """
    Создаёт ProjectCore и регистрирует доступные компоненты.

    Контекст передаётся компонентам без изменения исходного объекта.
    """

    if context is None:
        context = {}

    if not isinstance(context, dict):
        raise TypeError("Контекст Project Core должен быть словарём.")

    core = ProjectCore(context=dict(context))

    for name, handler in COMPONENT_HANDLERS.items():
        core.register_component(name, handler)

    return core


async def run_core(context=None, selected=None):
    """
    Запускает Project Core.

    selected=None или 'full' — полный запуск.
    selected='inventory' — запуск одного компонента.
    selected=['inventory', 'integrity'] — выбранные компоненты.
    """

    core = build_core(context)

    if selected == "full":
        selected = None

    if isinstance(selected, str):
        selected = [selected]

    return await core.run(selected=selected)
