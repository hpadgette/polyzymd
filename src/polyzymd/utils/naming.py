"""Shared naming utilities for system and file prefixes.

Helpers in this module centralise the filename-prefix convention used by
builders, exporters, and CLI commands so they all agree on the same output
names (e.g. ``CALB_SBMA-EGMA``).
"""

from __future__ import annotations


def generate_system_prefix(sim_config: object) -> str:
    """Generate a system filename prefix from a simulation config.

    Replicates :meth:`polyzymd.exporters.gromacs.GromacsExporter._generate_prefix`
    so CLI checks use the same naming convention as build and submit workflows.

    Parameters
    ----------
    sim_config : object
        Simulation configuration object exposing ``enzyme.name`` and
        (optionally) ``polymers.enabled`` / ``polymers.type_prefix`` attributes.

    Returns
    -------
    str
        System prefix (e.g. ``"CALB_SBMA-EGMA"``). Falls back to ``"system"``
        when no identifying fields are populated.
    """
    parts: list[str] = []

    enzyme = getattr(sim_config, "enzyme", None)
    enzyme_name = getattr(enzyme, "name", None)
    if isinstance(enzyme_name, str) and enzyme_name:
        parts.append(enzyme_name)

    polymers = getattr(sim_config, "polymers", None)
    polymers_enabled = getattr(polymers, "enabled", False)
    polymer_prefix = getattr(polymers, "type_prefix", None)
    if isinstance(polymers_enabled, bool) and polymers_enabled and isinstance(polymer_prefix, str):
        parts.append(polymer_prefix)

    return "_".join(parts) if parts else "system"
