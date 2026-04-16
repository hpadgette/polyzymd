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
from polyzymd.cli import simulate as _simulate_module  # noqa: E402
from polyzymd.cli import simulate_worker as _simulate_worker_module  # noqa: E402

_simulate_module.register(cli)
_simulate_worker_module.register(cli)


# =============================================================================
# Status Command
# =============================================================================


@cli.command()
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
def status(config: str) -> None:
    """Show progress overview for all replicates.

    Auto-detects replicate directories and displays a compact progress
    summary with colored bars, completion percentage, ns progress, and
    simulation status for each replicate.

    \b
    Example:
        polyzymd status -c config.yaml
    """
    from polyzymd.cli.colors import render_progress_bar
    from polyzymd.config.schema import SimulationConfig
    from polyzymd.engines import create_engine
    from polyzymd.simulation.progress import SimulationStatus, save_progress

    try:
        sim_config = SimulationConfig.from_yaml(config)
    except (FileNotFoundError, yaml.YAMLError, ValidationError, ValueError) as e:
        raise click.ClickException(f"Failed to load config: {e}") from e

    engine_name = _resolve_engine_name(sim_config, override=None)
    engine_inst = create_engine(sim_config, override=engine_name, defer_binary=True)

    # Total production metadata from config
    prod = sim_config.simulation_phases.production
    total_ns = prod.duration

    # Build a human-readable system name from the directory template
    # (format with replicate=1, then strip the trailing "_run1")
    dir_name = sim_config._format_run_directory_name(1)
    system_name = dir_name.rsplit("_run", 1)[0] if "_run" in dir_name else dir_name

    # Discover replicate directories (scratch-based, works for both engines)
    replicates = sim_config.discover_replicate_dirs()

    rep_map: dict[int, Path | None] = dict(replicates)

    # If no replicates found on disk, show a message
    if not replicates:
        click.echo(click.style(f"  polyzymd status — {system_name}", bold=True))
        click.echo(f"  {'─' * 50}")
        click.echo()
        click.echo("  No replicate directories found.")
        click.echo(
            f"  Expected pattern: {sim_config._format_run_directory_name(1).rsplit('1', 1)[0]}*"
        )
        click.echo(f"  In: {sim_config.output.effective_scratch_directory}")
        return

    # Header
    click.echo()
    click.echo(click.style(f"  polyzymd status — {system_name}", bold=True))
    click.echo(f"  {'─' * 50}")
    click.echo()

    # Determine the widest replicate label for alignment
    max_rep = max(rep_map)
    label_width = len(f"run{max_rep}")

    need_attention = 0
    completed_count = 0
    running_count = 0

    for rep_num, rep_path in sorted(rep_map.items()):
        label = f"run{rep_num}"

        if rep_path is None:
            # Directory not found on disk
            frac = 0.0
            completed_ns = 0.0
            status_str = "not_found"
            status_display = "not found"
        else:
            engine_dir = engine_inst.resolve_engine_working_directory(rep_path)
            progress = engine_inst.load_or_scan_progress(engine_dir, rep_num)
            save_progress(engine_dir, progress)

            frac = progress.fraction_complete()
            # Compute ns from total steps (not time_completed_ns which
            # only counts COMPLETED segments, ignoring INTERRUPTED/RUNNING).
            completed_ns = (progress.total_steps_completed * progress.timestep_fs) / 1e6
            status_val = progress.status
            status_str = status_val.value
            status_display = status_val.value

        bar = render_progress_bar(frac, status_str)
        pct = frac * 100

        # Count replicates by category
        if status_str == "completed":
            completed_count += 1
        elif status_str == "running":
            running_count += 1
        else:
            need_attention += 1

        # Format: "  run1  ████░░░░  100.0%  100.0/100.0 ns  completed"
        click.echo(
            f"  {label:<{label_width}}  {bar}  {pct:5.1f}%  "
            f"{completed_ns:6.1f}/{total_ns:.1f} ns  {status_display}"
        )

    click.echo()
    total_reps = len(rep_map)
    if completed_count == total_reps:
        click.echo(click.style(f"  All {total_reps} replicates completed!", fg="green"))
    else:
        if need_attention > 0:
            click.echo(
                f"  {need_attention}/{total_reps} need attention "
                f"(recover with: polyzymd recover -c {config} -r <N> --submit)"
            )
        if running_count > 0:
            click.echo(f"  {completed_count}/{total_reps} completed, {running_count} still running")
        if need_attention == 0 and running_count == 0:
            click.echo(f"  {completed_count}/{total_reps} completed")
    click.echo()


# =============================================================================
# Validate Command
# =============================================================================


@cli.command()
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
def validate(config: str) -> None:
    """Validate a configuration file.

    Checks that the configuration is valid and all referenced
    files exist.
    """
    from polyzymd.config.schema import SimulationConfig

    colored_echo(f"Validating configuration: {config}")

    try:
        sim_config = SimulationConfig.from_yaml(config)

        click.echo(click.style("Configuration is valid!", fg="green"))
        colored_echo()
        colored_echo("Summary:")
        colored_echo(f"  Name: {sim_config.name}")
        colored_echo(f"  Enzyme: {sim_config.enzyme.name}")

        if sim_config.substrate:
            colored_echo(f"  Substrate: {sim_config.substrate.name}")
        else:
            colored_echo("  Substrate: None (apo simulation)")

        if sim_config.polymers and sim_config.polymers.enabled:
            colored_echo(f"  Polymers: {sim_config.polymers.type_prefix}")
            colored_echo(f"    Count: {sim_config.polymers.count}")
            colored_echo(f"    Length: {sim_config.polymers.length}")
            for m in sim_config.polymers.monomers:
                colored_echo(f"    Monomer {m.label}: {m.probability * 100:.1f}%")
        else:
            colored_echo("  Polymers: Disabled")

        colored_echo(f"  Temperature: {sim_config.thermodynamics.temperature} K")
        colored_echo(f"  Pressure: {sim_config.thermodynamics.pressure} atm")
        colored_echo()
        colored_echo("Simulation phases:")
        eq_stages = sim_config.simulation_phases.equilibration_stages
        colored_echo(
            f"  Equilibration: {sim_config.simulation_phases.total_equilibration_duration} ns "
            f"across {len(eq_stages)} stage(s)"
        )
        for stage in eq_stages:
            colored_echo(f"    - {stage.name}: {stage.duration} ns ({stage.ensemble.value})")
        prod = sim_config.simulation_phases.production
        colored_echo(f"  Production: {prod.duration} ns ({prod.ensemble.value})")

        if sim_config.restraints:
            colored_echo()
            colored_echo(f"Restraints: {len(sim_config.restraints)}")
            for r in sim_config.restraints:
                status = "enabled" if r.enabled else "disabled"
                colored_echo(f"  - {r.name} ({r.type.value}): {status}")

    except FileNotFoundError as e:
        raise click.ClickException(f"File not found: {e}") from e
    except (yaml.YAMLError, ValidationError, ValueError) as e:
        raise click.ClickException(f"Validation failed: {e}") from e


# =============================================================================
# Init Command
# =============================================================================


@cli.command()
@click.option(
    "-n",
    "--name",
    required=True,
    help="Name of the project directory to create",
)
def init(name: str) -> None:
    """Initialize a new PolyzyMD project directory.

    Creates a scaffold with a template configuration file and placeholder
    structure files to help new users get started.

    \b
    Example:
        polyzymd init --name my_simulation

    This creates:
        my_simulation/
        ├── config.yaml              <- Edit this file
        ├── structures/              <- Add your PDB/SDF files
        ├── job_scripts/
        └── slurm_logs/
    """
    import shutil
    from importlib import resources

    project_dir = Path(name)

    # Check if directory already exists
    if project_dir.exists():
        colored_echo("Choose a different name or remove the existing directory.")
        raise click.ClickException(f"Directory '{name}' already exists.")

    try:
        # Create directory structure
        _echo_branding()
        colored_echo(f"Creating project directory: {name}/")
        project_dir.mkdir(parents=True)
        (project_dir / "structures").mkdir()
        (project_dir / "job_scripts").mkdir()
        (project_dir / "slurm_logs").mkdir()

        # Copy template configuration
        template_path = resources.files("polyzymd.templates.templates").joinpath(
            "config_template.yaml"
        )
        config_dest = project_dir / "config.yaml"
        with resources.as_file(template_path) as template_file:
            shutil.copy(template_file, config_dest)

        config_dest.write_text(prepend_file_header(config_dest.read_text(), comment_prefix="#"))

        # Create placeholder files
        protein_placeholder = project_dir / "structures" / "place_protein_here.placeholder.txt"
        protein_placeholder.write_text(
            prepend_file_header(
                """\
# ============================================================================
# PLACEHOLDER: Place your protein PDB file here
# ============================================================================
#
# This directory should contain your input structure files.
#
# PROTEIN PDB FILE (required):
#   - Standard amino acid residue names (no nonstandard residues)
#   - Properly protonated at your simulation pH
#   - No missing heavy atoms in regions of interest
#   - Rename to match your config.yaml enzyme.pdb_path setting
#
# PREPARATION:
#   Use `polyzymd clean-pdb -i your_protein.pdb` or another PDB
#   preparation tool to replace nonstandard residues and add
#   missing hydrogens before building your system.
#
# Delete this placeholder file after adding your protein structure.
# ============================================================================
""",
                comment_prefix="#",
            )
        )

        ligand_placeholder = project_dir / "structures" / "place_ligand_here.placeholder.txt"
        ligand_placeholder.write_text(
            prepend_file_header(
                """\
# ============================================================================
# PLACEHOLDER: Place your ligand SDF file here (if using substrate)
# ============================================================================
#
# If your simulation includes a docked substrate or small molecule,
# place the SDF file in this directory.
#
# LIGAND SDF FILE (optional):
#   - 3D coordinates (from docking, crystal structure, or conformer generation)
#   - Correct protonation state for simulation pH
#   - Single conformer recommended (or specify conformer_index in config)
#   - Rename to match your config.yaml substrate.sdf_path setting
#
# SUPPORTED FORMATS:
#   - SDF (recommended)
#   - MOL2
#
# If you're not using a substrate, you can delete this placeholder
# and comment out the 'substrate' section in config.yaml.
# ============================================================================
""",
                comment_prefix="#",
            )
        )

        # Success message
        colored_echo()
        click.echo(click.style("Project created successfully!", fg="green"))
        colored_echo()
        colored_echo("Directory structure:")
        colored_echo(f"  {name}/")
        colored_echo("  ├── config.yaml              <- Edit this file")
        colored_echo("  ├── structures/              <- Add your PDB/SDF files")
        colored_echo("  ├── job_scripts/")
        colored_echo("  └── slurm_logs/")
        colored_echo()
        colored_echo("Next steps:")
        colored_echo(f"  1. Add structure files to {name}/structures/")
        colored_echo(f"  2. Edit {name}/config.yaml (uncomment and customize sections)")
        colored_echo(f"  3. Validate: polyzymd validate -c {name}/config.yaml")
        colored_echo(f"  4. Build:    polyzymd build -c {name}/config.yaml -r 1")
        colored_echo()
        colored_echo(
            "Documentation: https://polyzymd.readthedocs.io/en/latest/tutorials/quickstart.html"
        )

    except Exception as e:
        # Broad catch is intentional — must clean up partially-created
        # directory regardless of what went wrong
        if project_dir.exists():
            shutil.rmtree(project_dir)
        raise click.ClickException(f"Error creating project: {e}") from e


# =============================================================================
# Clean-PDB Command
# =============================================================================


@cli.command("clean-pdb")
@click.option(
    "-i",
    "--input",
    "input_path",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to the input PDB file.",
)
@click.option(
    "-o",
    "--output",
    "output_path",
    default=None,
    type=click.Path(dir_okay=False),
    help="Path for the cleaned PDB file. Defaults to <name>_clean.pdb.",
)
@click.option(
    "--ph",
    default=7.4,
    type=float,
    show_default=True,
    help="pH for hydrogen addition.",
)
def clean_pdb(input_path: str, output_path: str | None, ph: float) -> None:
    """Clean a PDB file for use with PolyzyMD.

    Replaces nonstandard residues with their standard equivalents and adds
    missing hydrogens at the specified pH.  Chain IDs and residue numbers
    are preserved in the output.

    Requires the ``pdbfixer`` package (available via conda-forge).

    \b
    Examples:
        polyzymd clean-pdb -i structures/my_protein.pdb
        polyzymd clean-pdb -i raw.pdb -o cleaned.pdb --ph 7.0
    """
    from openmm.app import PDBFile
    from pdbfixer import PDBFixer

    input_file = Path(input_path)
    if output_path is None:
        output_file = input_file.with_name(f"{input_file.stem}_clean.pdb")
    else:
        output_file = Path(output_path)

    colored_echo(f"Cleaning PDB: {input_file}")
    colored_echo(f"  pH: {ph}")

    fixer = PDBFixer(filename=str(input_file))

    fixer.findNonstandardResidues()
    n_nonstandard = len(fixer.nonstandardResidues)
    if n_nonstandard > 0:
        colored_echo(f"  Replacing {n_nonstandard} nonstandard residue(s)...")
    fixer.replaceNonstandardResidues()

    colored_echo("  Adding missing hydrogens...")
    fixer.addMissingHydrogens(ph)

    with open(output_file, "w") as f:
        PDBFile.writeFile(fixer.topology, fixer.positions, f, keepIds=True)

    colored_echo()
    click.echo(click.style(f"Cleaned PDB written to: {output_file}", fg="green"))


# =============================================================================
# Info Command
# =============================================================================


@cli.command()
def info() -> None:
    """Show PolyzyMD installation information."""
    from polyzymd import __version__

    _echo_branding()
    colored_echo("PolyzyMD - Molecular Dynamics for Enzyme-Polymer Systems", phase="cli")
    colored_echo(f"Version: {__version__}", phase="cli")
    colored_echo("", phase="cli")

    # Check dependencies
    colored_echo("Dependencies:", phase="cli")

    try:
        import openmm

        colored_echo(f"  OpenMM: {openmm.__version__}", phase="cli")
    except ImportError:
        colored_echo("  OpenMM: NOT INSTALLED", phase="cli")

    try:
        from openff.toolkit import __version__ as off_version

        colored_echo(f"  OpenFF Toolkit: {off_version}", phase="cli")
    except ImportError:
        colored_echo("  OpenFF Toolkit: NOT INSTALLED", phase="cli")

    try:
        from openff.interchange import __version__ as int_version

        colored_echo(f"  OpenFF Interchange: {int_version}", phase="cli")
    except ImportError:
        colored_echo("  OpenFF Interchange: NOT INSTALLED", phase="cli")

    try:
        import pydantic

        colored_echo(f"  Pydantic: {pydantic.__version__}", phase="cli")
    except ImportError:
        colored_echo("  Pydantic: NOT INSTALLED", phase="cli")

    colored_echo("", phase="cli")
    colored_echo("Example configs: polyzymd/templates/examples/", phase="cli")


# =============================================================================
# Scaffold Command
# =============================================================================


@cli.command("new-analysis")
@click.argument("name")
@click.option(
    "--class-name",
    default=None,
    help="PascalCase class prefix (default: auto-derived from NAME).",
)
@click.option(
    "--style",
    type=click.Choice(["dict", "pydantic"], case_sensitive=False),
    default="dict",
    help="Template style: 'dict' (default) for plain dicts, 'pydantic' for typed result models.",
)
@click.option(
    "--project-root",
    type=click.Path(exists=True, file_okay=False, resolve_path=True),
    default=None,
    help="Repository root. Default: auto-detected from this file's location.",
)
@click.option(
    "--force",
    is_flag=True,
    default=False,
    help="Overwrite existing files.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Print what would be created without writing files.",
)
def new_analysis(
    name: str,
    class_name: str | None,
    style: str,
    project_root: str | None,
    force: bool,
    dry_run: bool,
) -> None:
    """Scaffold a new analysis plugin.

    NAME is the snake_case plugin name (e.g. 'solvent_shell').

    Creates:

    \b
      src/polyzymd/analyses/<NAME>/__init__.py    — plugin class
      tests/analyses/plugins/test_<NAME>.py       — smoke tests

    Styles:

    \b
      dict      Plain dicts for results (default, simplest)
      pydantic  Typed Pydantic result models (better for complex analyses)

    Run the generated tests with:

    \b
      pixi run -e build pytest tests/analyses/plugins/test_<NAME>.py -v
    """
    from polyzymd.cli.scaffold import generate_scaffold, validate_class_name, validate_name

    # Validate name
    error = validate_name(name)
    if error:
        raise click.BadParameter(error, param_hint="'NAME'")

    # Validate class name if provided
    if class_name is not None:
        cls_error = validate_class_name(class_name)
        if cls_error:
            raise click.BadParameter(cls_error, param_hint="'--class-name'")

    # Resolve project root
    if project_root is None:
        # Walk up from this file to find pyproject.toml
        root = Path(__file__).resolve().parent
        for _ in range(10):
            if (root / "pyproject.toml").exists():
                break
            root = root.parent
        else:
            raise click.UsageError(
                "Could not auto-detect project root. Pass --project-root explicitly."
            )
    else:
        root = Path(project_root)

    try:
        created = generate_scaffold(
            name,
            root,
            class_name=class_name,
            style=style,
            force=force,
            dry_run=dry_run,
        )
    except FileExistsError as exc:
        raise click.ClickException(str(exc)) from exc

    verb = "Would create" if dry_run else "Created"
    for p in created:
        try:
            display = p.relative_to(root)
        except ValueError:
            display = p
        colored_echo(f"  {verb}: {display}", phase="cli")

    if not dry_run:
        colored_echo(f"\nPlugin '{name}' scaffolded successfully!", phase="cli")
        colored_echo(
            f"Run tests: pixi run -e build pytest tests/analyses/plugins/test_{name}.py -v",
            phase="cli",
        )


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
