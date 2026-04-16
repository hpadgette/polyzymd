"""
PolyzyMD Command Line Interface.

This module provides the main CLI entry point for PolyzyMD, using Click
for argument parsing and command organization.

Usage:
    polyzymd --help
    polyzymd build --config simulation.yaml --replicates 1-3
    polyzymd run --config simulation.yaml --replicates 1-3 --engine openmm
    polyzymd submit --config simulation.yaml --replicates 1-5
    polyzymd run-segment --config simulation.yaml --replicate 1
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import click
import yaml
from pydantic import ValidationError

from polyzymd.cli.colors import colored_echo, echo_logo, setup_colored_logging
from polyzymd.core.branding import prepend_file_header

# NOTE: Global logging configuration (``logging.basicConfig``) and OpenFF
# log suppression are intentionally *not* applied at module import.  Performing
# those side effects at import time pollutes every importer (tests, Sphinx,
# notebooks) with a reconfigured root logger.  Both are now applied in the
# ``cli()`` Click callback below, which is the idiomatic place for global CLI
# setup.
LOGGER = logging.getLogger("polyzymd")


def _echo_branding() -> None:
    """Print the PolyzyMD ASCII logo for top-level user-facing commands."""
    echo_logo()


def suppress_openff_logs() -> None:
    """Suppress verbose OpenFF Interchange and Toolkit log messages.

    OpenFF libraries generate extensive INFO-level logs during system building,
    including per-atom messages for charge assignment and parameter collisions.
    For large systems (>10,000 atoms), this can produce millions of log lines.

    This function sets OpenFF-related loggers to WARNING level to suppress
    these messages while still showing important warnings and errors.
    """
    # Suppress OpenFF Interchange logs (e.g., "Preset charges applied to atom index X")
    logging.getLogger("openff.interchange").setLevel(logging.WARNING)

    # Suppress OpenFF Toolkit logs
    logging.getLogger("openff.toolkit").setLevel(logging.WARNING)

    # Suppress root logger INFO messages from OpenFF (e.g., "Key collision" messages)
    # These come from OpenFF but are logged to root logger
    # We set a filter to suppress INFO messages that look like OpenFF messages
    root_logger = logging.getLogger()

    class OpenFFFilter(logging.Filter):
        """Filter out verbose OpenFF messages from the root logger."""

        def filter(self, record: logging.LogRecord) -> bool:
            # Allow all non-INFO messages
            if record.levelno != logging.INFO:
                return True
            # Suppress known verbose OpenFF message patterns
            msg = record.getMessage()
            if "Key collision" in msg:
                return False
            if "associated_handler" in msg:
                return False
            return True

    root_logger.addFilter(OpenFFFilter())


def enable_openff_logs() -> None:
    """Re-enable OpenFF log messages for debugging.

    Sets OpenFF loggers back to INFO level and removes the root logger filter.
    """
    logging.getLogger("openff.interchange").setLevel(logging.INFO)
    logging.getLogger("openff.toolkit").setLevel(logging.INFO)

    # Remove OpenFF filter from root logger
    root_logger = logging.getLogger()
    for f in root_logger.filters[:]:
        if f.__class__.__name__ == "OpenFFFilter":
            root_logger.removeFilter(f)


# Note: ``suppress_openff_logs()`` is invoked from the ``cli()`` callback
# below, not at module import time.


def _resolve_replicates_option(
    replicates: str | None,
    replicate: int | None,
    command_name: str,
) -> list[int]:
    """Resolve --replicates / --replicate into a list of replicate numbers.

    Parameters
    ----------
    replicates : str or None
        Value from ``--replicates`` (range syntax, e.g. ``"1-3"``)
    replicate : int or None
        Value from deprecated ``--replicate`` (single integer)
    command_name : str
        Name of the CLI command (for error messages)

    Returns
    -------
    list[int]
        Sorted, deduplicated list of replicate numbers

    Raises
    ------
    click.UsageError
        If both ``--replicates`` and ``--replicate`` are given
    """
    from polyzymd.utils.replicates import parse_replicate_range

    if replicates is not None and replicate is not None:
        raise click.UsageError(
            f"Cannot use both --replicates and --replicate in '{command_name}'. "
            "Use --replicates (e.g., --replicates 1-3)."
        )

    if replicate is not None:
        if replicate <= 0:
            raise click.BadParameter(
                f"Replicate must be a positive integer, got {replicate}.",
                param_hint="'--replicate'",
            )
        click.echo(
            f"Warning: --replicate is deprecated in '{command_name}', use --replicates instead.",
            err=True,
        )
        return [replicate]

    if replicates is not None:
        try:
            return parse_replicate_range(replicates)
        except ValueError as e:
            raise click.BadParameter(str(e), param_hint="'--replicates'") from e

    # Default to a single replicate
    return [1]


def _resolve_engine_name(sim_config: object, override: str | None = None) -> str:
    """Resolve the simulation engine from CLI override or config.

    Parameters
    ----------
    sim_config : object
        Simulation configuration with optional ``engine`` attribute.
    override : str or None
        CLI-provided engine override (takes priority).

    Returns
    -------
    str
        Resolved engine name (lowercase).
    """
    if override:
        return override.lower()
    engine_cfg = getattr(sim_config, "engine", None)
    if isinstance(engine_cfg, str):
        return engine_cfg.lower()
    engine_type = getattr(engine_cfg, "type", None)
    if isinstance(engine_type, str):
        return engine_type.lower()
    return "openmm"


def _generate_system_prefix(sim_config: object) -> str:
    """Generate a system filename prefix from simulation config.

    Replicates ``GromacsExporter._generate_prefix`` so CLI checks use the
    same naming convention as build and submit workflows.

    Parameters
    ----------
    sim_config : object
        Simulation configuration object.

    Returns
    -------
    str
        System prefix (e.g. ``"CALB_SBMA-EGMA"``).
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


@click.group()
@click.version_option(prog_name="polyzymd")
@click.option("-v", "--verbose", is_flag=True, help="Enable verbose output")
@click.option(
    "--openff-logs",
    is_flag=True,
    help="Enable verbose OpenFF Interchange/Toolkit logs (suppressed by default)",
)
@click.option(
    "--no-color",
    is_flag=True,
    help="Disable colored output (also respects NO_COLOR env var)",
)
def cli(verbose: bool, openff_logs: bool, no_color: bool) -> None:
    """PolyzyMD: MD simulations for enzyme-polymer systems.

    A toolkit for building, running, and analyzing molecular dynamics
    simulations of enzymes with co-polymers.
    """
    # Configure colored logging for the CLI run.  This installs the root
    # handler — no ``logging.basicConfig`` runs at module import time, so
    # importers (tests, Sphinx, notebooks) get a pristine logging state.
    setup_colored_logging(verbose=verbose, no_color=no_color)

    # By default, suppress verbose OpenFF Interchange/Toolkit logs.  Users
    # can re-enable with ``--openff-logs`` when debugging force-field issues.
    if openff_logs:
        enable_openff_logs()
        LOGGER.info("OpenFF verbose logging enabled")
    else:
        suppress_openff_logs()


# Attach simulation-lifecycle commands (build / run / submit).  These live in
# ``polyzymd.cli.simulate``; importing and registering here (rather than in
# ``_register_optional_command_groups``) keeps them visible in ``polyzymd --help``
# immediately after the ``cli`` group is defined.
from polyzymd.cli import project as _project_module  # noqa: E402
from polyzymd.cli import simulate as _simulate_module  # noqa: E402
from polyzymd.cli import simulate_worker as _simulate_worker_module  # noqa: E402

_simulate_module.register(cli)
_simulate_worker_module.register(cli)
_project_module.register(cli)


# =============================================================================
# Analysis Commands (from analysis module)
# =============================================================================


def _register_optional_command_groups() -> None:
    """Register optional command groups when deps are importable."""
    from polyzymd.cli.compare import compare

    cli.add_command(compare)


_register_optional_command_groups()


def main() -> int:
    """Main entry point."""
    try:
        cli()
        return 0
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1
    except Exception as e:
        colored_echo(f"Error: {e}", err=True, phase="cli", level=logging.ERROR)
        return 1


if __name__ == "__main__":
    sys.exit(main())
