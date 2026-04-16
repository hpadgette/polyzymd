"""Reusable service helpers shared by PolyzyMD CLI commands.

This module collects pure (Click-free) orchestration helpers that were
previously duplicated across ``build``, ``run``, and ``submit``.  The
helpers here **must not** call ``click.echo``, ``click.ClickException``,
or otherwise depend on Click — they are building blocks that CLI command
bodies call in a narrow, testable way.

Current helpers
---------------

- :func:`apply_output_overrides` — apply ``--scratch-dir`` /
  ``--projects-dir`` overrides to a ``SimulationConfig``.
- :func:`resolve_export_format` — resolve the deprecated ``--gromacs``
  flag against the modern ``--format`` option.

Future additions (Pass 3 Phase B commits 6-8) will extract additional
service helpers as the ``cli/main.py`` module is split into
``cli/simulate.py`` and ``cli/project.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from polyzymd.config.schema import SimulationConfig


def apply_output_overrides(
    sim_config: SimulationConfig,
    scratch_dir: str | None,
    projects_dir: str | None,
) -> SimulationConfig:
    """Apply CLI directory overrides to a ``SimulationConfig``.

    Returns the original ``sim_config`` unchanged if no overrides are
    provided.  Otherwise returns an immutable copy with
    ``output.scratch_directory`` and/or ``output.projects_directory``
    replaced.

    Parameters
    ----------
    sim_config : SimulationConfig
        Base configuration (immutable; a ``frozen=True`` Pydantic model).
    scratch_dir : str or None
        Value of ``--scratch-dir`` / ``--output-dir``.  If ``None``, the
        existing ``output.scratch_directory`` is kept.
    projects_dir : str or None
        Value of ``--projects-dir``.  If ``None``, the existing
        ``output.projects_directory`` is kept.

    Returns
    -------
    SimulationConfig
        Either the original ``sim_config`` (if no overrides) or a copy
        with ``output`` replaced.

    Notes
    -----
    This helper exists because the three CLI commands ``build``, ``run``,
    and ``submit`` previously duplicated the same ``model_copy`` dance
    verbatim (four call sites).
    """
    overrides: dict[str, Any] = {}
    if scratch_dir:
        overrides["scratch_directory"] = Path(scratch_dir)
    if projects_dir:
        overrides["projects_directory"] = Path(projects_dir)
    if not overrides:
        return sim_config

    updated_output = sim_config.output.model_copy(update=overrides)
    return sim_config.model_copy(update={"output": updated_output})


def resolve_export_format(
    export_format: str | None,
    gromacs: bool,
) -> tuple[str | None, str | None]:
    """Resolve the deprecated ``--gromacs`` flag against ``--format``.

    The ``--gromacs`` flag is a deprecated alias for ``--format gromacs``.
    This helper centralises the resolution logic and emits a deprecation
    message on its second return value (leaving the caller to decide how
    to surface it to the user).

    Parameters
    ----------
    export_format : str or None
        Value of ``--format``.
    gromacs : bool
        Value of the deprecated ``--gromacs`` flag.

    Returns
    -------
    resolved_format : str or None
        The canonical export format to use.
    deprecation_warning : str or None
        Non-``None`` when ``--gromacs`` was used.  The CLI layer should
        surface this to the user via ``click.echo(..., err=True)``.

    Raises
    ------
    ValueError
        If both ``--gromacs`` and ``--format`` are supplied (the CLI
        layer should translate this to ``click.UsageError``).
    """
    if gromacs and export_format is not None:
        raise ValueError("Cannot use both --gromacs and --format. Use --format gromacs instead.")
    if gromacs:
        return "gromacs", "Warning: --gromacs is deprecated, use --format gromacs instead."
    return export_format, None
