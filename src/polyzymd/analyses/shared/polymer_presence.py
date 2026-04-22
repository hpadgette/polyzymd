"""Facade helpers for polymer-presence checks across plugins."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:
    from polyzymd.analyses.base import Condition


def has_polymer_configured(condition: Condition) -> bool:
    """Return whether polymer is configured and enabled for a condition.

    Parameters
    ----------
    condition : Condition
        Condition to inspect.

    Returns
    -------
    bool
        ``True`` when polymer settings exist and are enabled.
    """
    polymers = getattr(condition.sim_config, "polymers", None)
    if polymers is None:
        return False
    if hasattr(polymers, "enabled") and not polymers.enabled:
        return False
    return True


def has_polymer_atoms(
    condition: Condition,
    *,
    polymer_selection: str,
    cached_result_globs: Sequence[str] | None = None,
    raise_on_runtime_error: bool = False,
) -> bool:
    """Return whether any replicate appears to contain polymer atoms.

    Parameters
    ----------
    condition : Condition
        Condition to inspect.
    polymer_selection : str
        MDAnalysis selection string for polymer atoms.
    cached_result_globs : Sequence[str] | None, optional
        Optional cache globs checked under
        ``<projects>/analysis/<analysis_name>/`` before topology inspection.
    raise_on_runtime_error : bool, optional
        When ``True``, runtime topology inspection failures (for example
        missing working directories) are raised to the caller.

    Returns
    -------
    bool
        ``True`` when cached analysis output or topology inspection indicates
        polymer atoms are present.
    """
    projects_dir = condition.sim_config.output.projects_directory
    if cached_result_globs:
        for rep in condition.replicates:
            for pattern in cached_result_globs:
                for rel_dir, rel_pattern in _iter_cache_patterns(rep, pattern):
                    search_dir = projects_dir / rel_dir
                    if not search_dir.is_dir():
                        continue
                    if any(path.is_file() for path in search_dir.glob(rel_pattern)):
                        return True

    try:
        import MDAnalysis as mda

        from polyzymd.analyses.shared.loader import TrajectoryLoader
    except ImportError:
        return False

    loader = TrajectoryLoader(condition.sim_config)
    for replicate in condition.replicates:
        try:
            run_dir = condition.sim_config.get_working_directory(replicate)
            topology_path = loader.find_topology(run_dir)
            universe = mda.Universe(str(topology_path))
            if len(universe.select_atoms(polymer_selection)) > 0:
                return True
        except FileNotFoundError:
            continue
        except (AttributeError, KeyError, OSError, ValueError):
            if raise_on_runtime_error:
                raise
            continue
    return False


def _iter_cache_patterns(replicate: int, pattern: str) -> list[tuple[Path, str]]:
    """Expand one cache pattern into candidate search directories."""
    parts = pattern.split(":", maxsplit=1)
    if len(parts) == 1:
        return [(Path(""), parts[0].format(replicate=replicate))]
    rel_dir, rel_pattern = parts
    return [(Path(rel_dir), rel_pattern.format(replicate=replicate))]
