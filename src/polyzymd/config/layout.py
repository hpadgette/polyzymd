"""Path / directory-naming helpers extracted from :class:`SimulationConfig`.

The responsibilities in this module are purely layout concerns — where a
replicate lives on disk, how its directory name is templated from the
physical/chemical knobs, and how to discover existing replicate directories.
They were previously bolted onto :class:`polyzymd.config.schema.SimulationConfig`
which inflated that model's surface area and mixed "describe the simulation"
with "describe the filesystem".

``SimulationLayout`` is a thin helper that holds a reference to the owning
config and exposes the layout methods.  ``SimulationConfig`` retains
delegating shims so existing call sites continue to work unchanged.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from polyzymd.config.schema import SimulationConfig


class SimulationLayout:
    """Filesystem-layout helper backed by a :class:`SimulationConfig`.

    Parameters
    ----------
    config : SimulationConfig
        The owning configuration.  The layout helper reads from
        ``config.output``, ``config.polymers``, ``config.substrate``,
        ``config.enzyme``, ``config.thermodynamics`` and
        ``config.simulation_phases``; it never mutates them.
    """

    __slots__ = ("_config",)

    def __init__(self, config: SimulationConfig) -> None:
        self._config = config

    # ------------------------------------------------------------------ paths
    def get_working_directory(self, replicate: int = 1) -> Path:
        """Return the scratch working directory for *replicate*."""
        dir_name = self.format_run_directory_name(replicate)
        return self._config.output.effective_scratch_directory / dir_name

    def get_projects_directory(self) -> Path:
        """Return the projects directory (scripts, configs, logs)."""
        return self._config.output.projects_directory

    # ------------------------------------------------------------------ naming
    def format_run_directory_name(self, replicate: int) -> str:
        """Format the run-directory name for *replicate*."""
        cfg = self._config
        polymer_type = "none"
        if cfg.polymers and cfg.polymers.enabled:
            probs = {m.label: m.probability for m in cfg.polymers.monomers}
            sorted_labels = sorted(probs.keys())
            composition = "_".join(f"{lbl}{probs[lbl] * 100:.0f}" for lbl in sorted_labels)
            polymer_type = f"{cfg.polymers.type_prefix}_{composition}"

        substrate_name = cfg.substrate.name if cfg.substrate else "apo"

        return cfg.output.format_directory_name(
            enzyme=cfg.enzyme.name,
            substrate=substrate_name.replace("-", ""),
            polymer_type=polymer_type,
            temperature=cfg.thermodynamics.temperature,
            replicate=replicate,
            duration=cfg.simulation_phases.production.duration,
        )

    # ------------------------------------------------------------------ discover
    def discover_replicate_dirs(self) -> list[tuple[int, Path]]:
        """Auto-detect all replicate directories currently on disk.

        Returns
        -------
        list of (int, Path)
            ``(replicate_number, directory)`` tuples sorted by replicate.
        """
        cfg = self._config
        polymer_type = "none"
        if cfg.polymers and cfg.polymers.enabled:
            probs = {m.label: m.probability for m in cfg.polymers.monomers}
            sorted_labels = sorted(probs.keys())
            composition = "_".join(f"{lbl}{probs[lbl] * 100:.0f}" for lbl in sorted_labels)
            polymer_type = f"{cfg.polymers.type_prefix}_{composition}"

        substrate_name = cfg.substrate.name if cfg.substrate else "apo"

        glob_pattern = cfg.output.naming_template.format(
            enzyme=cfg.enzyme.name,
            substrate=substrate_name.replace("-", ""),
            polymer_type=polymer_type,
            temperature=int(cfg.thermodynamics.temperature),
            replicate="*",
            duration=int(cfg.simulation_phases.production.duration),
        )

        scratch = cfg.output.effective_scratch_directory
        results: list[tuple[int, Path]] = []
        for path in scratch.glob(glob_pattern):
            if not path.is_dir():
                continue
            match = re.search(r"run(\d+)$", path.name)
            if match:
                results.append((int(match.group(1)), path))

        results.sort(key=lambda t: t[0])
        return results
