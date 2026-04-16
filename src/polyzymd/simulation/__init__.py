"""Simulation execution and management.

Submodules that depend on OpenMM (``runner``, ``continuation``) are **lazy-
loaded** via ``__getattr__`` so that sibling imports
(``from polyzymd.simulation.progress import SimulationProgress``) do not
transitively pull OpenMM into processes that never simulate (CLI help,
config validation, documentation builds, CI lint jobs).

Names that are heavy to import:

* :class:`SimulationRunner` — loads :mod:`openmm` on first access.
* :class:`ContinuationManager` — loads :mod:`openmm` on first access.

Names that are light and imported eagerly:

* :class:`SimulationProgress` — pure stdlib/Pydantic.
* :class:`GracefulExit` — pure stdlib signal-handler utilities.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from polyzymd.simulation.progress import SimulationProgress
from polyzymd.simulation.signals import GracefulExit

if TYPE_CHECKING:
    from polyzymd.simulation.continuation import ContinuationManager
    from polyzymd.simulation.runner import SimulationRunner

__all__ = [
    "SimulationRunner",
    "ContinuationManager",
    "SimulationProgress",
    "GracefulExit",
]

# Lazy re-exports: defer importing openmm-dependent modules until first access.
_LAZY_NAMES = {
    "SimulationRunner": ("polyzymd.simulation.runner", "SimulationRunner"),
    "ContinuationManager": ("polyzymd.simulation.continuation", "ContinuationManager"),
}


def __getattr__(name: str) -> Any:
    if name in _LAZY_NAMES:
        module_path, attr = _LAZY_NAMES[name]
        import importlib

        module = importlib.import_module(module_path)
        value = getattr(module, attr)
        globals()[name] = value  # cache for subsequent lookups
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + list(_LAZY_NAMES.keys()))
