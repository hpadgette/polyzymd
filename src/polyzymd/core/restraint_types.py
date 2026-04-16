"""Restraint type enum kept in a dependency-free module.

Both :mod:`polyzymd.core.restraints` (OpenMM-heavy) and
:mod:`polyzymd.config.schema` (pure-Pydantic) need the same
``RestraintType`` enum.  Previously each module declared its own copy,
producing two structurally identical classes that could drift out of
sync.  Hosting the canonical enum here lets both import it without
forcing ``config.schema`` to pull in OpenMM at import time.
"""

from __future__ import annotations

from enum import Enum


class RestraintType(str, Enum):
    """Types of restraints that can be applied.

    ``FLAT_BOTTOM`` and ``UPPER_WALL`` share the same underlying potential
    and are kept as intentional user-facing aliases; see
    :class:`polyzymd.core.restraints.RestraintDefinition` for the factory
    that builds the corresponding OpenMM forces.
    """

    FLAT_BOTTOM = "flat_bottom"
    HARMONIC = "harmonic"
    UPPER_WALL = "upper_wall"
    LOWER_WALL = "lower_wall"
