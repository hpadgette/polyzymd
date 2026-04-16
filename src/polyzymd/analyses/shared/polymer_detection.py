"""Polymer presence detection for analysis plugin filtering.

Several analysis plugins need to exclude conditions without polymer atoms from
polymer-specific comparisons (``polymer_affinity``, ``polymer_bridging``,
``contacts``, ``exposure``). Historically each plugin carried its own copy of
the detection logic, with subtly different signatures and error-handling. This
module consolidates the detection strategy so plugins only need to decide:

1. Whether to attempt topology-based fallback (``check_topology``).
2. Which MDAnalysis selection(s) to query (``polymer_selections``).
3. Whether invalid selection strings should raise or be silently skipped
   (``strict_selections``).

Plugins keep their thin module-level wrappers so test imports and public
symbols remain unchanged.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from polyzymd.analyses.base import Condition

logger = logging.getLogger(__name__)


def condition_has_polymer(
    cond: "Condition",
    *,
    polymer_chain: str = "C",
    polymer_selections: Sequence[str] | None = None,
    check_config: bool = True,
    check_topology: bool = True,
    strict_selections: bool = False,
) -> bool:
    """Detect whether a condition's simulation includes polymer atoms.

    The detection uses up to three tiers, stopping as soon as a positive
    signal is found:

    1. **Config — polymers builder section.** If ``sim_config.polymers`` is
       not ``None`` and its ``enabled`` flag is truthy (defaulting to ``True``
       when absent), the condition has polymer. Skipped when ``check_config``
       is ``False`` (e.g. the ``contacts`` plugin trusts trajectory-derived
       topology over configured builder sections that may never have run).
    2. **Config — topology chains.** If ``sim_config.topology.chains``
       contains *polymer_chain*, the condition has polymer. Skipped when
       ``check_topology`` is ``False``.
    3. **Trajectory — MDAnalysis inspection.** For each replicate, load the
       topology via :class:`TrajectoryLoader` and query each selection in
       *polymer_selections* (defaulting to ``f"chainID {polymer_chain}"``).
       Any non-empty match returns ``True``. Skipped when ``check_topology``
       is ``False``.

    Parameters
    ----------
    cond : Condition
        Condition to check. Must expose ``sim_config`` and ``replicates``.
    polymer_chain : str, default "C"
        Chain identifier used for tier 2 and as the default selection
        (``f"chainID {polymer_chain}"``) when *polymer_selections* is None.
    polymer_selections : sequence of str, optional
        MDAnalysis selection strings to query during tier 3. When omitted,
        a single ``f"chainID {polymer_chain}"`` selection is used.
    check_config : bool, default True
        When False, skip tier 1 and rely on topology-based detection only.
    check_topology : bool, default True
        When False, only the builder-section check runs. Use this for fast,
        config-only detection that should not require trajectory files.
    strict_selections : bool, default False
        When True, an invalid MDAnalysis selection string raises
        :class:`ValueError`. When False, invalid selections are silently
        skipped. Plugins that accept user-supplied selections typically set
        this to True so typos surface early.

    Returns
    -------
    bool
        True if any enabled tier indicates polymer presence.

    Raises
    ------
    ValueError
        If ``strict_selections`` is True and an MDAnalysis selection string
        is syntactically invalid.
    """
    sim_config = cond.sim_config

    # Tier 1: polymers builder section
    if check_config:
        polymers = getattr(sim_config, "polymers", None)
        if polymers is not None:
            enabled = getattr(polymers, "enabled", True)
            if enabled:
                return True

    if not check_topology:
        return False

    # Tier 2: chain in topology model
    topology = getattr(sim_config, "topology", None)
    if topology is not None:
        chains = getattr(topology, "chains", None)
        if chains:
            chain_ids = [getattr(c, "chain_id", c) for c in chains]
            if polymer_chain in chain_ids:
                return True

    # Tier 3: MDAnalysis topology inspection
    selections = list(polymer_selections) if polymer_selections else [f"chainID {polymer_chain}"]

    try:
        import MDAnalysis as mda

        from polyzymd.analyses.shared.loader import TrajectoryLoader
    except ImportError:
        return False

    try:
        loader = TrajectoryLoader(sim_config)
    except (AttributeError, OSError, ValueError):
        return False

    for rep in cond.replicates:
        try:
            run_dir = sim_config.get_working_directory(rep)
            topo_path = loader.find_topology(run_dir)
        except (AttributeError, FileNotFoundError, OSError):
            continue

        try:
            universe = mda.Universe(str(topo_path))
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Error loading topology for %s rep %d: %s", cond.label, rep, exc)
            continue

        for selection in selections:
            try:
                atoms = universe.select_atoms(selection)
            except (ValueError, TypeError) as exc:
                if strict_selections:
                    raise ValueError(f"Invalid polymer selection '{selection}': {exc}") from exc
                continue

            if len(atoms) > 0:
                logger.debug(
                    "  %s rep %d: %d polymer atoms for selection '%s'",
                    cond.label,
                    rep,
                    len(atoms),
                    selection,
                )
                return True

        logger.debug("  %s rep %d: 0 polymer atoms", cond.label, rep)

    return False
