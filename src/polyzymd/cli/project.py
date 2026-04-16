"""Project-management CLI commands.

User-facing commands that operate on project directories and configuration
files rather than running simulations:

- ``polyzymd init``         — scaffold a new project directory.
- ``polyzymd info``         — report PolyzyMD version and dependency status.
- ``polyzymd validate``     — validate a simulation YAML config.
- ``polyzymd status``       — show progress for all replicates of a project.
- ``polyzymd new-analysis`` — scaffold a new analysis plugin package.
- ``polyzymd clean-pdb``    — prepare a PDB file for simulation input.

The command functions are standalone ``@click.command`` callables that are
attached to the top-level ``cli`` group by :func:`register`, which is invoked
from :mod:`polyzymd.cli.main` during module load.
"""

from __future__ import annotations

import logging
from pathlib import Path

import click
import yaml
from pydantic import ValidationError

from polyzymd.cli.colors import colored_echo
from polyzymd.core.branding import prepend_file_header

LOGGER = logging.getLogger("polyzymd")


# ---------------------------------------------------------------------------
# Shared helpers (lazy re-exports from :mod:`polyzymd.cli.main`)
# ---------------------------------------------------------------------------


def _resolve_engine_name(sim_config: object, override: str | None = None) -> str:
    """Lazy re-export of :func:`polyzymd.cli.main._resolve_engine_name`."""
    from polyzymd.cli.main import _resolve_engine_name as impl

    return impl(sim_config, override)


def _echo_branding() -> None:
    """Lazy re-export of :func:`polyzymd.cli.main._echo_branding`."""
    from polyzymd.cli.main import _echo_branding as impl

    impl()


# =============================================================================
# Status Command
# =============================================================================


@click.command()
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


@click.command()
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


@click.command()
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


@click.command("clean-pdb")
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


@click.command()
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


@click.command("new-analysis")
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
# Registration
# =============================================================================


def register(cli_group: click.Group) -> None:
    """Attach project-management commands to the top-level CLI group."""
    cli_group.add_command(status)
    cli_group.add_command(validate)
    cli_group.add_command(init)
    cli_group.add_command(clean_pdb)
    cli_group.add_command(info)
    cli_group.add_command(new_analysis)
