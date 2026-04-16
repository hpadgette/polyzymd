"""Simulation-lifecycle CLI commands: ``build``, ``run``, and ``submit``.

These three commands form the main user-facing simulation workflow:

- ``polyzymd build``  — construct input files from a YAML config (optionally
  export to GROMACS/LAMMPS/AMBER).
- ``polyzymd run``    — build and execute locally (OpenMM or GROMACS).
- ``polyzymd submit`` — submit self-resubmitting SLURM jobs (OpenMM daisy-chain
  or GROMACS submission backend).

The command functions are standalone ``@click.command`` callables that are
attached to the top-level ``cli`` group by :func:`register`, which is invoked
from :mod:`polyzymd.cli.main` during module load.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click

from polyzymd.cli.colors import colored_echo
from polyzymd.config.schema import GromacsEngineConfig

if TYPE_CHECKING:
    from polyzymd.config.schema import SimulationConfig


# ---------------------------------------------------------------------------
# Shared option-resolution helpers
# ---------------------------------------------------------------------------
#
# The following helpers are imported lazily from :mod:`polyzymd.cli.main` at
# call-time to avoid an import-time circular dependency (``main`` imports this
# module during ``_register_optional_command_groups``).


def _resolve_replicates_option(
    replicates: str | None, replicate: int | None, command_name: str
) -> list[int]:
    """Lazy re-export of :func:`polyzymd.cli.main._resolve_replicates_option`."""
    from polyzymd.cli.main import _resolve_replicates_option as impl

    return impl(replicates, replicate, command_name)


def _resolve_engine_name(sim_config: object, override: str | None = None) -> str:
    """Lazy re-export of :func:`polyzymd.cli.main._resolve_engine_name`."""
    from polyzymd.cli.main import _resolve_engine_name as impl

    return impl(sim_config, override)


def _echo_branding() -> None:
    """Lazy re-export of :func:`polyzymd.cli.main._echo_branding`."""
    from polyzymd.cli.main import _echo_branding as impl

    impl()


# =============================================================================
# Dry-run report helpers
# =============================================================================


def _print_build_dry_run_report(
    sim_config: "SimulationConfig",
    config_path: str,
    replicate_list: list[int],
    export_format: str | None,
) -> None:
    """Print a preview report for ``build --dry-run``.

    Parameters
    ----------
    sim_config : SimulationConfig
        Validated simulation configuration.
    config_path : str
        Path to the YAML configuration file.
    replicate_list : list[int]
        Replicates that would be built.
    export_format : str or None
        Optional export format (``"gromacs"``, ``"lammps"``, ``"amber"``).
    """
    phase = "build"
    colored_echo("=" * 60, phase=phase)
    colored_echo("DRY RUN — Validation Report", phase=phase)
    colored_echo("=" * 60, phase=phase)
    colored_echo(phase=phase)

    colored_echo("Configuration Summary:", phase=phase)
    colored_echo(f"  Name: {sim_config.name}", phase=phase)
    if sim_config.description:
        colored_echo(f"  Description: {sim_config.description}", phase=phase)
    colored_echo(f"  Config file: {config_path}", phase=phase)
    colored_echo(phase=phase)

    colored_echo("Replicates:", phase=phase)
    colored_echo(f"  Count: {len(replicate_list)}", phase=phase)
    colored_echo(f"  IDs: {replicate_list}", phase=phase)
    colored_echo(f"  Polymer seeds: {replicate_list} (one per replicate)", phase=phase)
    colored_echo(phase=phase)

    colored_echo("System Components:", phase=phase)
    colored_echo(f"  Chain A (Protein): {sim_config.enzyme.name}", phase=phase)
    colored_echo(f"    PDB: {sim_config.enzyme.pdb_path}", phase=phase)
    if sim_config.substrate:
        colored_echo(f"  Chain B (Substrate): {sim_config.substrate.name}", phase=phase)
        colored_echo(f"    SDF: {sim_config.substrate.sdf_path}", phase=phase)
    else:
        colored_echo("  Chain B (Substrate): none (apo system)", phase=phase)
    if sim_config.polymers and sim_config.polymers.enabled:
        colored_echo(f"  Chain C (Polymer): {sim_config.polymers.type_prefix}", phase=phase)
        colored_echo(f"    Count: {sim_config.polymers.count}", phase=phase)
        colored_echo(f"    Length: {sim_config.polymers.length} monomers", phase=phase)
        for monomer in sim_config.polymers.monomers:
            colored_echo(
                f"    Monomer: {monomer.label} ({monomer.probability * 100:.0f}%)",
                phase=phase,
            )
    else:
        colored_echo("  Chain C (Polymer): none (no polymer)", phase=phase)
    colored_echo(f"  Chain D+ (Solvent): {sim_config.solvent.primary.model}", phase=phase)
    colored_echo(f"    Box padding: {sim_config.solvent.box.padding} nm", phase=phase)
    colored_echo(
        f"    NaCl concentration: {sim_config.solvent.ions.nacl_concentration} M",
        phase=phase,
    )
    colored_echo(phase=phase)

    colored_echo("Parameterization Plan:", phase=phase)
    colored_echo(f"  Protein FF: {sim_config.force_field.protein}", phase=phase)
    colored_echo(f"  Small molecule FF: {sim_config.force_field.small_molecule}", phase=phase)
    colored_echo(f"  Water model: {sim_config.solvent.primary.model}", phase=phase)
    colored_echo(phase=phase)

    colored_echo("Thermodynamics:", phase=phase)
    colored_echo(f"  Temperature: {sim_config.thermodynamics.temperature} K", phase=phase)
    pressure = sim_config.thermodynamics.pressure
    if pressure is not None:
        colored_echo(f"  Pressure: {pressure} atm", phase=phase)
    colored_echo(phase=phase)

    colored_echo("Simulation Phases:", phase=phase)
    eq_stages = sim_config.simulation_phases.equilibration_stages
    if eq_stages:
        colored_echo(f"  Equilibration: {len(eq_stages)} stage(s)", phase=phase)
        for i, stage in enumerate(eq_stages, 1):
            colored_echo(
                f"    Stage {i}: {stage.duration} ns, {stage.ensemble}",
                phase=phase,
            )
    colored_echo(
        f"  Production: {sim_config.simulation_phases.production.duration} ns",
        phase=phase,
    )
    colored_echo(
        f"  Samples: {sim_config.simulation_phases.production.samples}",
        phase=phase,
    )
    colored_echo(phase=phase)

    colored_echo("Directories:", phase=phase)
    colored_echo(f"  Projects: {sim_config.output.projects_directory}", phase=phase)
    colored_echo(f"  Scratch: {sim_config.output.effective_scratch_directory}", phase=phase)
    colored_echo(phase=phase)

    colored_echo("Per-Replicate Output:", phase=phase)
    for rep in replicate_list:
        working_dir = sim_config.get_working_directory(rep)
        colored_echo(f"  Replicate {rep}:", phase=phase)
        colored_echo(f"    Working dir: {working_dir}", phase=phase)
        if export_format:
            export_dir = sim_config.get_working_directory(rep) / export_format
            colored_echo(f"    Export dir:  {export_dir}", phase=phase)
    colored_echo(phase=phase)

    if export_format:
        colored_echo(f"Files to Generate ({export_format.upper()}):", phase=phase)
        colored_echo("  Per replicate:", phase=phase)
        if export_format == "gromacs":
            colored_echo("    - *.gro (coordinates)", phase=phase)
            colored_echo("    - *.top (topology)", phase=phase)
            colored_echo("    - *.itp (molecule parameters)", phase=phase)
            colored_echo("    - em.mdp (energy minimization)", phase=phase)
            if eq_stages:
                for i, stage in enumerate(eq_stages, 1):
                    colored_echo(
                        f"    - eq_{i:02d}_{stage.name}.mdp (equilibration)",
                        phase=phase,
                    )
            colored_echo("    - prod.mdp (production)", phase=phase)
            colored_echo(
                "    - Position restraints appended to molecule *.itp files",
                phase=phase,
            )
            colored_echo("    - run_*_gromacs.sh (run script)", phase=phase)
        elif export_format in ("lammps", "amber"):
            colored_echo(
                f"    ({export_format.upper()} export is not yet supported)",
                phase=phase,
            )
    else:
        colored_echo("Files to Generate (OpenMM):", phase=phase)
        colored_echo("  Per replicate:", phase=phase)
        colored_echo("    - solvated_system.pdb (topology + positions)", phase=phase)
        colored_echo("    - system.xml (OpenMM system with restraints)", phase=phase)
    colored_echo(phase=phase)

    if sim_config.restraints:
        colored_echo("Restraints:", phase=phase)
        for r in sim_config.restraints:
            status = "ENABLED" if r.enabled else "DISABLED"
            colored_echo(
                f"  - {r.name}: {r.type.value}, d={r.distance} Å, "
                f"k={r.force_constant} kJ/mol/nm², {status}",
                phase=phase,
            )
        colored_echo(phase=phase)

    colored_echo("=" * 60, phase=phase)
    if export_format in ("lammps", "amber"):
        colored_echo(
            f"Validation passed. {export_format.upper()} export is not yet implemented.",
            phase=phase,
        )
    else:
        colored_echo("Validation passed. Ready to build.", phase=phase)
    colored_echo("=" * 60, phase=phase)


def _print_run_dry_run_report(
    sim_config: "SimulationConfig",
    config_path: str,
    replicate_list: list[int],
    engine: str,
    gmx_path: str | None,
) -> None:
    """Print a preview report for ``run --dry-run``.

    Parameters
    ----------
    sim_config : SimulationConfig
        Validated simulation configuration.
    config_path : str
        Path to the YAML configuration file.
    replicate_list : list[int]
        Replicates that would be run.
    engine : str
        Execution engine (``"gromacs"`` or ``"openmm"``).
    gmx_path : str or None
        Optional GROMACS executable path.
    """
    phase = "simulation"
    colored_echo("=" * 60, phase=phase)
    colored_echo("DRY RUN — Run Command Preview", phase=phase)
    colored_echo("=" * 60, phase=phase)
    colored_echo(phase=phase)

    colored_echo("Configuration Summary:", phase=phase)
    colored_echo(f"  Name: {sim_config.name}", phase=phase)
    if sim_config.description:
        colored_echo(f"  Description: {sim_config.description}", phase=phase)
    colored_echo(f"  Config file: {config_path}", phase=phase)
    colored_echo(f"  Engine: {engine}", phase=phase)
    if engine == "gromacs":
        colored_echo(f"  GROMACS executable: {gmx_path or 'gmx'}", phase=phase)
    colored_echo(phase=phase)

    colored_echo("Replicates:", phase=phase)
    colored_echo(f"  Count: {len(replicate_list)}", phase=phase)
    colored_echo(f"  IDs: {replicate_list}", phase=phase)
    colored_echo(phase=phase)

    colored_echo("Planned output:", phase=phase)
    for rep in replicate_list:
        working_dir = sim_config.get_working_directory(rep)
        colored_echo(f"  Replicate {rep}:", phase=phase)
        colored_echo(f"    Working dir: {working_dir}", phase=phase)
        if engine == "gromacs":
            gromacs_dir = sim_config.get_working_directory(rep) / "gromacs"
            colored_echo(f"    GROMACS dir: {gromacs_dir}", phase=phase)
        else:
            colored_echo(
                "    Workflow: build -> minimize -> equilibrate -> production", phase=phase
            )
            colored_echo(
                "    Outputs: solvated_system.pdb, system.xml, production_0/*", phase=phase
            )

    colored_echo(phase=phase)
    colored_echo("Dry run complete. No files were written.", phase=phase)
    colored_echo("=" * 60, phase=phase)


def _print_gromacs_dry_run_details(
    sim_config: "SimulationConfig",
    preset: str,
    replicate_list: list[int],
    time_limit: str | None,
    memory: str | None,
    account: str | None,
    gpu_type: str | None,
    constraint: str | None,
    nodelist: str | None,
    partition: str | None = None,
    qos: str | None = None,
    email: str = "",
) -> None:
    """Print GROMACS-specific dry-run details with effective SLURM configuration.

    Parameters
    ----------
    sim_config : SimulationConfig
        Validated simulation configuration.
    preset : str
        SLURM partition preset name.
    replicate_list : list[int]
        Replicates that would be submitted.
    time_limit : str or None
        CLI time-limit override.
    memory : str or None
        CLI memory override.
    account : str or None
        CLI account override.
    gpu_type : str or None
        CLI GPU type override.
    constraint : str or None
        CLI constraint override.
    nodelist : str or None
        CLI nodelist override.
    partition : str or None, optional
        CLI partition override.
    qos : str or None, optional
        CLI QoS override.
    email : str, optional
        CLI email override.
    """
    from polyzymd.engines import create_engine
    from polyzymd.workflow.slurm import SlurmConfig

    phase = "workflow"
    engine_impl = create_engine(sim_config, override="gromacs", defer_binary=True)
    gromacs_cfg = sim_config.engine
    if not isinstance(gromacs_cfg, GromacsEngineConfig):
        # Compatibility for lightweight test mocks that still use a flat
        # `config.gromacs` namespace
        gromacs_cfg = getattr(sim_config, "gromacs", None)
    if gromacs_cfg is None:
        raise click.UsageError("GROMACS dry-run details require a GROMACS engine config")

    base_slurm = SlurmConfig.from_preset(preset)
    if time_limit:
        base_slurm.time_limit = time_limit
    if memory:
        base_slurm.memory = memory
    if account:
        base_slurm.account = account
    if partition:
        base_slurm.partition = partition
    if qos:
        base_slurm.qos = qos
    if email:
        base_slurm.email = email
    if gpu_type:
        base_slurm.gpu_type = gpu_type
    if constraint:
        base_slurm.constraint = constraint
    if nodelist:
        base_slurm.nodelist = nodelist

    effective = engine_impl._resolve_slurm_config(base_slurm)
    effective_flags = engine_impl._resolve_mdrun_flags(effective)

    colored_echo("  SLURM configuration (effective):", phase=phase)
    colored_echo(f"    Partition:      {effective.partition}", phase=phase)
    colored_echo(f"    Time limit:     {effective.time_limit}", phase=phase)
    colored_echo(f"    Memory:         {effective.memory}", phase=phase)
    colored_echo(f"    Account:        {effective.account or '(none)'}", phase=phase)
    colored_echo(f"    Email:          {effective.email or '(none)'}", phase=phase)
    colored_echo(f"    Nodes:          {effective.nodes}", phase=phase)
    colored_echo(f"    Tasks:          {effective.ntasks}", phase=phase)
    colored_echo(f"    CPUs/task:      {effective.cpus_per_task}", phase=phase)
    colored_echo(f"    GPUs:           {effective.gpus}", phase=phase)
    if effective.constraint:
        colored_echo(f"    Constraint:     {effective.constraint}", phase=phase)
    if effective.nodelist:
        colored_echo(f"    Nodelist:       {effective.nodelist}", phase=phase)
    if effective.qos:
        colored_echo(f"    QoS:            {effective.qos}", phase=phase)
    colored_echo(phase=phase)

    colored_echo("  GROMACS configuration:", phase=phase)
    colored_echo(f"    Binary:         {gromacs_cfg.gmx_binary or '(auto-detect)'}", phase=phase)
    colored_echo(f"    GPU mode:       {'yes' if gromacs_cfg.gpu else 'no'}", phase=phase)
    colored_echo(f"    ntmpi:          {gromacs_cfg.ntmpi}", phase=phase)
    colored_echo(f"    ntomp:          {gromacs_cfg.ntomp}", phase=phase)
    colored_echo(f"    mdrun flags:    {effective_flags or '(none)'}", phase=phase)
    if gromacs_cfg.module_load:
        colored_echo(f"    Module load:    {gromacs_cfg.module_load}", phase=phase)
    colored_echo(phase=phase)

    colored_echo("  Per-replicate output:", phase=phase)
    for rep in replicate_list:
        working_dir = sim_config.get_working_directory(rep) / "gromacs"
        script_dir = working_dir / "daisy_chain_scripts"
        script_name = f"run_rep{rep}.sh"
        colored_echo(f"    Rep {rep}:", phase=phase)
        colored_echo(f"      Working dir: {working_dir}", phase=phase)
        colored_echo(f"      Script:      {script_dir / script_name}", phase=phase)


# =============================================================================
# Execution helpers (used by ``run``)
# =============================================================================


def _run_gromacs_impl(
    sim_config: "SimulationConfig",
    replicate: int,
    gmx_path: str,
) -> None:
    """Run simulation using GROMACS.

    Parameters
    ----------
    sim_config : SimulationConfig
        Validated simulation configuration.
    replicate : int
        Replicate number.
    gmx_path : str
        Path to GROMACS executable.
    """
    from polyzymd.builders.system_builder import SystemBuilder
    from polyzymd.exporters.gromacs import GromacsError, GromacsExporter, GromacsRunner

    working_dir = sim_config.get_working_directory(replicate)
    # Determine output directory for GROMACS files
    gromacs_dir = working_dir / "gromacs"

    click.echo(f"Building system for replicate {replicate}...")
    builder = SystemBuilder.from_config(sim_config)
    interchange = builder.build_from_config(
        config=sim_config,
        working_dir=working_dir,
        polymer_seed=replicate,
    )

    # Get component info for position restraints
    component_info = builder.get_component_info()

    # Export to GROMACS format
    colored_echo("Exporting to GROMACS format...", phase="export")
    exporter = GromacsExporter(
        interchange=interchange,
        config=sim_config,
        component_info=component_info,
    )
    export_result = exporter.export(
        output_dir=gromacs_dir,
        gmx_command=gmx_path,
    )

    colored_echo(f"\nGROMACS files exported to: {gromacs_dir}", phase="export")
    colored_echo("Files generated:", phase="export")
    colored_echo(f"  - {export_result['gro'].name} (coordinates)", phase="export")
    colored_echo(f"  - {export_result['top'].name} (topology)", phase="export")
    colored_echo("  - *.itp (molecule parameters)", phase="export")
    colored_echo(f"  - {export_result['em_mdp'].name} (energy minimization)", phase="export")
    for eq_mdp in export_result["eq_mdps"]:
        colored_echo(f"  - {eq_mdp.name} (equilibration)", phase="export")
    colored_echo(f"  - {export_result['prod_mdp'].name} (production)", phase="export")
    if export_result.get("posres_defines"):
        colored_echo("Position restraints added to molecule ITP files:", phase="export")
        for component, define in export_result["posres_defines"].items():
            colored_echo(f"  - {component}: #ifdef {define}", phase="export")
    colored_echo(f"  - {export_result['run_script'].name} (run script)", phase="export")

    # Run GROMACS workflow
    colored_echo("\nStarting GROMACS simulation...", phase="export")
    colored_echo(f"Using GROMACS executable: {gmx_path}", phase="export")

    # Get equilibration MDP filenames
    eq_mdp_names = [p.name for p in export_result["eq_mdps"]]

    # Generate prefix from export result
    prefix = export_result["gro"].stem  # e.g., "lysozyme_PEG" from "lysozyme_PEG.gro"

    try:
        runner = GromacsRunner(
            working_dir=gromacs_dir,
            prefix=prefix,
            equilibration_mdps=eq_mdp_names,
            gmx_command=gmx_path,
        )
        runner.run_full_workflow()

        colored_echo("\nGROMACS simulation completed successfully!", phase="export")
        colored_echo(f"Output directory: {gromacs_dir}", phase="export")

    except GromacsError as e:
        raise click.ClickException(
            f"GROMACS simulation failed: {e}\nCheck log files in: {gromacs_dir}"
        ) from e

    except FileNotFoundError as e:
        raise click.ClickException(
            f"{e}\nEnsure GROMACS is installed and in your PATH, or use --gmx-path."
        ) from e


def _run_openmm_impl(
    sim_config: "SimulationConfig",
    replicate: int,
) -> None:
    """Build and run a full local OpenMM simulation.

    Parameters
    ----------
    sim_config : SimulationConfig
        Validated simulation configuration.
    replicate : int
        Replicate number.
    """
    production = sim_config.simulation_phases.production
    working_dir = sim_config.get_working_directory(replicate)

    colored_echo(f"Building and running OpenMM in {working_dir}", phase="simulation")
    from polyzymd.simulation.runner import run_initial_segment

    run_initial_segment(
        sim_config=sim_config,
        working_dir=working_dir,
        replicate=replicate,
        skip_build=False,
        duration_ns=production.duration,
        num_samples=production.samples,
        timestep_fs=production.time_step,
    )
    colored_echo("OpenMM simulation completed successfully.", phase="simulation")
    colored_echo(f"Output directory: {working_dir}", phase="simulation")


# =============================================================================
# Build Command
# =============================================================================


@click.command(
    help=(
        "Build simulation input files (OpenMM, GROMACS, LAMMPS, AMBER) without "
        "running. Use --format to select the output engine. "
        "Use run --engine <gromacs|openmm> to execute locally, or submit for "
        "OpenMM SLURM jobs."
    )
)
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
@click.option(
    "-r",
    "--replicates",
    default=None,
    type=str,
    help="Replicate range (e.g., '1', '1-3', '1,3,5'). Default: 1",
)
@click.option(
    "--replicate",
    default=None,
    type=int,
    hidden=True,
    help="[Deprecated] Use --replicates instead.",
)
@click.option(
    "-o",
    "--output-dir",
    default=None,
    type=click.Path(),
    help="Output directory (default: from config). Alias for --scratch-dir.",
)
@click.option(
    "--scratch-dir",
    default=None,
    type=click.Path(),
    help="Scratch directory for simulation output (trajectories, checkpoints)",
)
@click.option(
    "--projects-dir",
    default=None,
    type=click.Path(),
    help="Projects directory for scripts and logs (long-term storage)",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Validate config without building",
)
@click.option(
    "--format",
    "export_format",
    default=None,
    type=click.Choice(["gromacs", "lammps", "amber"], case_sensitive=False),
    help=(
        "Export format: gromacs, lammps (planned), amber (planned). Default: OpenMM (no export)."
    ),
)
@click.option(
    "--gromacs",
    is_flag=True,
    hidden=True,
    help="[Deprecated] Use --format gromacs instead.",
)
def build(
    config: str,
    replicates: str | None,
    replicate: int | None,
    output_dir: str | None,
    scratch_dir: str | None,
    projects_dir: str | None,
    dry_run: bool,
    export_format: str | None,
    gromacs: bool,
) -> None:
    """Build simulation input files from configuration.

    Loads the YAML configuration, constructs the molecular system
    (enzyme, substrate, polymers, solvent), and writes engine-ready input
    artifacts for one or more replicates. No simulation is executed.

    By default, this prepares OpenMM inputs in the working directory. Use
    ``--format gromacs`` to export GROMACS files (``.gro``, ``.top``,
    ``.itp``, ``.mdp``). AMBER and LAMMPS export are not yet supported.

    Use ``run --engine gromacs`` if you want PolyzyMD to build and then
    execute the full local GROMACS workflow. Use ``run --engine openmm`` for
    local OpenMM execution, or ``submit`` for OpenMM self-resubmitting SLURM
    workflows.

    The ``--replicates`` option accepts range syntax (for example ``1-3`` or
    ``1,3,5``). Each replicate is built independently with a different polymer
    random seed.

    \b
    Export Notes:
        - Output files are placed in replicate_<n>/<format>/
        - Filenames are derived from config: {enzyme_name}_{polymer_prefix}.*
        - MDP files include energy minimization, equilibration, and production stages
        - Topology is split into .itp files for cleaner multi-component systems
    """
    from pydantic import ValidationError as PydanticValidationError

    from polyzymd.builders.system_builder import SystemBuilder
    from polyzymd.cli._services import apply_output_overrides, resolve_export_format
    from polyzymd.config.schema import SimulationConfig

    # Resolve export format: --format takes priority, --gromacs is deprecated alias
    try:
        export_format, deprecation_msg = resolve_export_format(export_format, gromacs)
    except ValueError as e:
        raise click.UsageError(str(e)) from e
    if deprecation_msg:
        click.echo(deprecation_msg, err=True)

    replicate_list = _resolve_replicates_option(replicates, replicate, "build")

    colored_echo(f"Loading configuration from: {config}", phase="build")

    try:
        sim_config = SimulationConfig.from_yaml(config)
        colored_echo(f"Configuration validated: {sim_config.name}", phase="build")

        # Apply CLI directory overrides (--scratch-dir/--output-dir/--projects-dir)
        effective_scratch = scratch_dir or output_dir  # output_dir is alias for scratch_dir
        sim_config = apply_output_overrides(sim_config, effective_scratch, projects_dir)

        if dry_run:
            _print_build_dry_run_report(
                sim_config=sim_config,
                config_path=config,
                replicate_list=replicate_list,
                export_format=export_format,
            )
            return

        for rep in replicate_list:
            colored_echo(f"Building system for replicate {rep}...", phase="build")
            working_dir = sim_config.get_working_directory(rep)
            builder = SystemBuilder.from_config(sim_config)
            interchange = builder.build_from_config(
                config=sim_config,
                working_dir=working_dir,
                polymer_seed=rep,
            )

            # Branch based on export format
            if export_format:
                # Export to requested engine format
                from polyzymd.exporters.interchange import export_system

                colored_echo(f"Exporting to {export_format.upper()} format...", phase="export")
                export_dir = sim_config.get_working_directory(rep) / export_format
                export_result = export_system(
                    interchange=interchange,
                    config=sim_config,
                    output_dir=export_dir,
                    fmt=export_format,
                    component_info=builder.get_component_info(),
                )

                colored_echo(f"{export_format.upper()} export successful!", phase="export")
                colored_echo(f"Output directory: {export_dir}", phase="export")
                colored_echo("Files generated:", phase="export")
                colored_echo(f"  - {export_result['gro'].name} (coordinates)", phase="export")
                colored_echo(f"  - {export_result['top'].name} (topology)", phase="export")
                colored_echo("  - *.itp (molecule parameters)", phase="export")
                colored_echo(
                    f"  - {export_result['em_mdp'].name} (energy minimization)", phase="export"
                )
                for eq_mdp in export_result.get("eq_mdps", []):
                    colored_echo(f"  - {eq_mdp.name} (equilibration)", phase="export")
                colored_echo(f"  - {export_result['prod_mdp'].name} (production)", phase="export")
                if export_result.get("posres_defines"):
                    colored_echo("Position restraints added to molecule ITP files:", phase="export")
                    for component, define in export_result["posres_defines"].items():
                        colored_echo(f"  - {component}: #ifdef {define}", phase="export")
                colored_echo(f"  - {export_result['run_script'].name} (run script)", phase="export")
                colored_echo(phase="export")
                colored_echo(
                    f"To run: cd {export_dir} && ./{export_result['run_script'].name}",
                    phase="export",
                )

            else:
                # Default: prepare for OpenMM simulation
                colored_echo("Extracting OpenMM components...", phase="build")
                omm_topology, omm_system, omm_positions = builder.get_openmm_components()

                # Apply restraints if configured
                if sim_config.restraints:
                    from polyzymd.core.restraints import RestraintFactory, apply_restraints

                    colored_echo(
                        f"Applying {len(sim_config.restraints)} restraint(s)...", phase="build"
                    )
                    restraint_defs = []
                    for r in sim_config.restraints:
                        if not r.enabled:
                            colored_echo(f"  - {r.name}: DISABLED (skipping)", phase="build")
                            continue

                        # Create restraint definition from config
                        restraint_def = RestraintFactory.from_config(r.model_dump())

                        # Validate the selection resolves to exactly one atom each
                        try:
                            indices1 = restraint_def.atom1.resolve(omm_topology)
                            indices2 = restraint_def.atom2.resolve(omm_topology)

                            if len(indices1) != 1:
                                raise click.ClickException(
                                    f"Restraint '{r.name}' atom1 selection matched "
                                    f"{len(indices1)} atoms (need exactly 1)"
                                )
                            if len(indices2) != 1:
                                raise click.ClickException(
                                    f"Restraint '{r.name}' atom2 selection matched "
                                    f"{len(indices2)} atoms (need exactly 1)"
                                )

                            colored_echo(
                                f"  - {r.name}: atom {indices1[0]} <-> atom {indices2[0]} "
                                f"(type={r.type.value}, d={r.distance} A, "
                                f"k={r.force_constant} kJ/mol/nm^2)",
                                phase="build",
                            )
                            restraint_defs.append(restraint_def)

                        except ValueError as e:
                            raise click.ClickException(f"Restraint '{r.name}' invalid: {e}") from e

                    # Apply all validated restraints to the system
                    if restraint_defs:
                        apply_restraints(restraint_defs, omm_topology, omm_system)
                        colored_echo(
                            f"Successfully applied {len(restraint_defs)} restraint(s)",
                            phase="build",
                        )

                # Save OpenMM system to XML for --skip-build support
                from openmm import XmlSerializer

                system_xml_path = working_dir / "system.xml"
                colored_echo(f"Saving OpenMM system to {system_xml_path}...", phase="build")
                with open(system_xml_path, "w") as f:
                    f.write(XmlSerializer.serialize(omm_system))

                colored_echo("System built successfully!", phase="build")
                colored_echo(f"Output directory: {working_dir}", phase="build")
                colored_echo("Files saved:", phase="build")
                colored_echo("  - solvated_system.pdb (topology + positions)", phase="build")
                colored_echo("  - system.xml (OpenMM system with restraints)", phase="build")
                colored_echo(
                    "Use 'polyzymd submit' to submit for HPC execution,",
                    phase="build",
                )
                colored_echo(
                    "or 'polyzymd run-segment' to run a single segment locally.",
                    phase="build",
                )

    except PydanticValidationError as e:
        lines = ["Configuration error:"]
        for error in e.errors():
            loc = " → ".join(str(x) for x in error["loc"])
            lines.append(f"  {loc}: {error['msg']}")
        raise click.ClickException("\n".join(lines)) from e

    except FileNotFoundError as e:
        raise click.ClickException(f"File not found: {e}") from e

    except ValueError as e:
        raise click.ClickException(f"Validation error: {e}") from e

    except NotImplementedError as e:
        raise click.ClickException(f"Not yet supported: {e}") from e


# =============================================================================
# Run Command
# =============================================================================


@click.command(
    help=(
        "Build and run simulations locally with a selected engine. "
        "Use --engine gromacs for full local GROMACS workflow, or "
        "--engine openmm for local OpenMM execution. Use --dry-run for "
        "preview-only validation without writing files."
    ),
)
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
@click.option(
    "-r",
    "--replicates",
    default=None,
    type=str,
    help="Replicate range (e.g., '1', '1-3', '1,3,5'). Default: 1",
)
@click.option(
    "--replicate",
    default=None,
    type=int,
    hidden=True,
    help="[Deprecated] Use --replicates instead.",
)
@click.option(
    "--scratch-dir",
    default=None,
    type=click.Path(),
    help="Scratch directory for simulation output (trajectories, checkpoints)",
)
@click.option(
    "--projects-dir",
    default=None,
    type=click.Path(),
    help="Projects directory for scripts and logs (long-term storage)",
)
@click.option(
    "--gmx-path",
    default=None,
    help="Path to GROMACS executable (only valid with --engine gromacs)",
)
@click.option(
    "--engine",
    required=True,
    type=click.Choice(["gromacs", "openmm"], case_sensitive=False),
    help="Simulation engine to run locally",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Validate config and preview planned execution without writing files",
)
def run(
    config: str,
    replicates: str | None,
    replicate: int | None,
    scratch_dir: str | None,
    projects_dir: str | None,
    gmx_path: str | None,
    engine: str,
    dry_run: bool,
) -> None:
    """Build and run a simulation locally.

    For each replicate, this command builds the system and executes the full
    local simulation workflow using the selected engine.

    Use ``--dry-run`` to validate the configuration and preview planned output
    without building or running.

    \b
    Notes:
        - ``--engine gromacs`` requires GROMACS to be installed and accessible
        - ``--gmx-path`` is valid only with ``--engine gromacs``
        - ``--dry-run`` validates and previews without writing files
    """
    from pydantic import ValidationError as PydanticValidationError

    from polyzymd.cli._services import apply_output_overrides
    from polyzymd.config.schema import SimulationConfig

    engine = engine.lower()
    if engine == "openmm" and gmx_path is not None:
        raise click.UsageError("--gmx-path can only be used with --engine gromacs")

    replicate_list = _resolve_replicates_option(replicates, replicate, "run")

    colored_echo(f"Loading configuration from: {config}", phase="simulation")

    try:
        sim_config = SimulationConfig.from_yaml(config)
        colored_echo(f"Running local simulation: {sim_config.name}", phase="simulation")
        colored_echo(f"Engine: {engine}", phase="simulation")

        # Apply CLI directory overrides (--scratch-dir/--projects-dir)
        sim_config = apply_output_overrides(sim_config, scratch_dir, projects_dir)

        if dry_run:
            _print_run_dry_run_report(
                sim_config=sim_config,
                config_path=config,
                replicate_list=replicate_list,
                engine=engine,
                gmx_path=gmx_path,
            )
            return

        resolved_gmx_path = gmx_path or "gmx"

        succeeded = 0
        for rep in replicate_list:
            colored_echo(
                f"\n--- Replicate {rep} ({succeeded + 1}/{len(replicate_list)}) ---",
                phase="simulation",
            )

            if engine == "gromacs":
                _run_gromacs_impl(
                    sim_config=sim_config,
                    replicate=rep,
                    gmx_path=resolved_gmx_path,
                )
            else:
                _run_openmm_impl(
                    sim_config=sim_config,
                    replicate=rep,
                )

            succeeded += 1

        if len(replicate_list) > 1:
            colored_echo(
                f"\nAll {succeeded} replicate(s) completed successfully.", phase="simulation"
            )

    except PydanticValidationError as e:
        lines = ["Configuration error:"]
        for error in e.errors():
            loc = " → ".join(str(x) for x in error["loc"])
            lines.append(f"  {loc}: {error['msg']}")
        raise click.ClickException("\n".join(lines)) from e

    except FileNotFoundError as e:
        raise click.ClickException(f"File not found: {e}") from e

    except ValueError as e:
        raise click.ClickException(f"Validation error: {e}") from e

    except (RuntimeError, OSError) as e:
        raise click.ClickException(f"Unexpected error: {e}") from e


# =============================================================================
# Submit Command (SLURM)
# =============================================================================


@click.command(
    help=(
        "Submit self-resubmitting SLURM jobs for OpenMM or GROMACS. "
        "Use --engine to override the engine configured in YAML."
    )
)
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
@click.option(
    "-r",
    "--replicates",
    default="1",
    help="Replicate range (e.g., '1-5', '1,3,5')",
)
@click.option(
    "--scratch-dir",
    default=None,
    type=click.Path(),
    help="Scratch directory for simulation output (high-performance storage)",
)
@click.option(
    "--projects-dir",
    default=None,
    type=click.Path(),
    help="Projects directory for scripts/logs (long-term storage)",
)
@click.option(
    "--preset",
    type=click.Choice(["aa100", "al40", "blanca-shirts", "bridges2", "testing"]),
    default="aa100",
    help="SLURM partition preset (default: aa100)",
)
@click.option(
    "--email",
    default="",
    help="Email for job notifications",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Preview submission plan only (no files written, no submission)",
)
@click.option(
    "--generate-only",
    is_flag=True,
    help="Generate job scripts without submitting to SLURM",
)
@click.option(
    "--output-dir",
    default=None,
    help="Directory for job scripts (default: {projects_dir}/job_scripts)",
)
@click.option(
    "--time-limit",
    default=None,
    help="Override SLURM time limit (format: HH:MM:SS or M:SS)",
)
@click.option(
    "--memory",
    default=None,
    help="Override SLURM memory allocation (e.g. '4G', '8G'). Not needed for bridges2 (allocated per GPU).",
)
@click.option(
    "--account",
    default=None,
    help=(
        "Override SLURM account / allocation ID. Required for bridges2 "
        "(find yours at https://www.psc.edu/resources/bridges-2/user-guide)."
    ),
)
@click.option(
    "--partition",
    default=None,
    help="Override SLURM partition",
)
@click.option(
    "--qos",
    default=None,
    help="Override SLURM QoS",
)
@click.option(
    "--gpu-type",
    default=None,
    help="GPU type for GRES (e.g., 'a100', 'a40', 'v100-32', 'mi100').",
)
@click.option(
    "--constraint",
    default=None,
    help=(
        "SLURM --constraint expression for node feature selection. "
        "Supports boolean expressions: 'A40' (single), 'A40|A100' (OR), 'avx2&rh8' (AND)."
    ),
)
@click.option(
    "--nodelist",
    default=None,
    help="SLURM --nodelist override (e.g., 'node01' or 'node[01-04]').",
)
@click.option(
    "--openff-logs",
    "submit_openff_logs",
    is_flag=True,
    help="Enable verbose OpenFF logs in generated job scripts (suppressed by default)",
)
@click.option(
    "--skip-build",
    is_flag=True,
    help="Skip system building in generated jobs (use pre-built system from 'polyzymd build')",
)
@click.option(
    "--pixi-env",
    default=None,
    type=click.Choice(["cuda-12-4", "cuda-12-6"]),
    help=(
        "Pixi environment for SLURM jobs. If omitted, inferred from --preset "
        "(blanca/alpine presets → cuda-12-4, bridges2 → cuda-12-6)."
    ),
)
@click.option(
    "--engine",
    default=None,
    type=click.Choice(["gromacs", "openmm"], case_sensitive=False),
    help="Engine override for submission backend (default: from config or openmm)",
)
@click.option(
    "--force",
    is_flag=True,
    help="Skip duplicate-job check and submit even if a SLURM job is already running for the replicate",
)
def submit(
    config: str,
    replicates: str,
    scratch_dir: str | None,
    projects_dir: str | None,
    preset: str,
    email: str,
    dry_run: bool,
    generate_only: bool,
    output_dir: str | None,
    time_limit: str | None,
    memory: str | None,
    account: str | None,
    partition: str | None,
    qos: str | None,
    gpu_type: str | None,
    constraint: str | None,
    nodelist: str | None,
    submit_openff_logs: bool,
    skip_build: bool,
    pixi_env: str | None,
    engine: str | None,
    force: bool,
) -> None:
    """Submit OpenMM or GROMACS simulation jobs to SLURM.

    Creates and optionally submits one self-resubmitting job per replicate.
    OpenMM submission uses the existing daisy-chain flow, while GROMACS
    submission uses the engine submission interface.

    \b
    Directory structure:
        - projects_dir: Where job scripts and SLURM logs are stored (long-term storage)
        - scratch_dir: Where simulation data is written (high-performance storage)
    """
    from polyzymd.workflow.daisy_chain import submit_daisy_chain
    from polyzymd.workflow.slurm import PRESET_DEFAULT_PIXI_ENV

    if dry_run and generate_only:
        raise click.UsageError("Cannot use both --dry-run and --generate-only")

    # Resolve pixi environment: explicit flag > preset default
    resolved_pixi_env = pixi_env or PRESET_DEFAULT_PIXI_ENV.get(preset, "cuda-12-4")

    _echo_branding()
    colored_echo(f"Loading configuration from: {config}", phase="workflow")
    colored_echo(f"Submitting jobs with preset: {preset}", phase="workflow")
    colored_echo(f"Pixi environment: {resolved_pixi_env}", phase="workflow")
    colored_echo(f"Replicates: {replicates}", phase="workflow")
    if scratch_dir:
        colored_echo(f"Scratch directory: {scratch_dir}", phase="workflow")
    if projects_dir:
        colored_echo(f"Projects directory: {projects_dir}", phase="workflow")
    if account:
        colored_echo(f"Account: {account}", phase="workflow")
    if partition:
        colored_echo(f"Partition override: {partition}", phase="workflow")
    if qos:
        colored_echo(f"QoS override: {qos}", phase="workflow")
    if memory:
        colored_echo(f"Memory allocation: {memory}", phase="workflow")
    if gpu_type:
        colored_echo(f"GPU type override: {gpu_type}", phase="workflow")
    if constraint:
        colored_echo(f"Constraint: {constraint}", phase="workflow")
    if skip_build:
        colored_echo("Skip-build mode: using pre-built systems", phase="workflow")

    if dry_run:
        from polyzymd.cli._services import apply_output_overrides
        from polyzymd.config.schema import SimulationConfig

        replicate_list = _resolve_replicates_option(replicates, None, "submit")
        sim_config = SimulationConfig.from_yaml(config)
        engine_name = _resolve_engine_name(sim_config, override=engine)
        sim_config = apply_output_overrides(sim_config, scratch_dir, projects_dir)

        if engine_name == "gromacs" and submit_openff_logs:
            colored_echo(
                "Warning: --openff-logs has no effect with --engine gromacs",
                phase="workflow",
                level=logging.WARNING,
            )

        colored_echo("=" * 60, phase="workflow")
        colored_echo("DRY RUN — Submission Preview", phase="workflow")
        colored_echo("=" * 60, phase="workflow")
        colored_echo(phase="workflow")
        colored_echo(f"  Simulation:  {sim_config.name}", phase="workflow")
        colored_echo(f"  Engine:      {engine_name}", phase="workflow")
        colored_echo(f"  Preset:      {preset}", phase="workflow")
        colored_echo(f"  Pixi env:    {resolved_pixi_env}", phase="workflow")
        colored_echo(f"  Replicates:  {replicate_list}", phase="workflow")
        colored_echo(phase="workflow")

        if engine_name == "gromacs":
            _print_gromacs_dry_run_details(
                sim_config=sim_config,
                preset=preset,
                replicate_list=replicate_list,
                time_limit=time_limit,
                memory=memory,
                account=account,
                gpu_type=gpu_type,
                constraint=constraint,
                nodelist=nodelist,
                partition=partition,
                qos=qos,
                email=email,
            )
        else:
            script_dir = (
                Path(output_dir) if output_dir else sim_config.output.get_job_scripts_directory()
            )
            colored_echo(f"  Script dir:  {script_dir}", phase="workflow")

        colored_echo(phase="workflow")
        colored_echo("Dry run complete. No files were written.", phase="workflow")
        colored_echo("=" * 60, phase="workflow")
        return

    from polyzymd.cli._services import apply_output_overrides
    from polyzymd.config.schema import SimulationConfig

    sim_config = SimulationConfig.from_yaml(config)
    engine_name = _resolve_engine_name(sim_config, override=engine)

    sim_config = apply_output_overrides(sim_config, scratch_dir, projects_dir)

    if engine_name == "gromacs":
        from polyzymd.engines import create_engine
        from polyzymd.engines.base import EngineSubmitRequest
        from polyzymd.workflow.daisy_chain import check_existing_slurm_jobs, create_job_name
        from polyzymd.workflow.slurm import SlurmConfig

        if submit_openff_logs:
            colored_echo(
                "Warning: --openff-logs has no effect with --engine gromacs",
                phase="workflow",
                level=logging.WARNING,
            )

        engine_impl = create_engine(sim_config, override="gromacs", defer_binary=True)
        replicate_list = _resolve_replicates_option(replicates, None, "submit")
        config_path_abs = Path(config).resolve()

        colored_echo("Using GROMACS submission backend", phase="workflow")

        for rep in replicate_list:
            slurm_config = SlurmConfig.from_preset(preset)
            overrides: dict[str, Any] = {}
            if email:
                overrides["email"] = email
            if time_limit:
                overrides["time_limit"] = time_limit
            if memory:
                overrides["memory"] = memory
            if account:
                overrides["account"] = account
            if partition:
                overrides["partition"] = partition
            if qos:
                overrides["qos"] = qos
            if gpu_type:
                overrides["gpu_type"] = gpu_type
            if constraint:
                overrides["constraint"] = constraint
            if nodelist:
                overrides["nodelist"] = nodelist
            if overrides:
                slurm_config = replace(slurm_config, **overrides)

            working_dir = sim_config.get_working_directory(rep) / "gromacs"
            job_name = create_job_name(sim_config, rep)

            if not force:
                existing = check_existing_slurm_jobs(job_name)
                if existing:
                    ids = ", ".join(existing)
                    colored_echo(
                        f"Replicate {rep} already has RUNNING/PENDING SLURM "
                        f"job(s): {ids}. Use --force to submit anyway.",
                        err=True,
                        phase="workflow",
                        level=logging.ERROR,
                    )
                    continue

            request = EngineSubmitRequest(
                replicate=rep,
                config_path=config_path_abs,
                working_dir=working_dir,
                slurm_config=slurm_config,
                job_name=job_name,
                pixi_env=resolved_pixi_env,
                skip_build=skip_build,
            )

            if generate_only:
                script_path = engine_impl.prepare_submission(request)
                colored_echo(f"  Rep {rep}: script at {script_path}", phase="workflow")
            else:
                result = engine_impl.submit(request)
                if result.get("submitted"):
                    colored_echo(f"  Rep {rep}: {result['stdout']}", phase="workflow")
                else:
                    colored_echo(
                        f"  Rep {rep}: script at {result['script_path']} (sbatch not available)",
                        phase="workflow",
                    )

        if not generate_only:
            colored_echo("\nGROMACS job submission complete!", phase="workflow")
            colored_echo("Monitor with: squeue -u $USER", phase="workflow")
        return

    if generate_only:
        colored_echo(
            "GENERATE-ONLY MODE - scripts will be created but not submitted", phase="workflow"
        )

    try:
        submit_daisy_chain(
            config_path=config,
            slurm_preset=preset,
            replicates=replicates,
            email=email,
            dry_run=dry_run,
            generate_only=generate_only,
            force=force,
            pixi_env=resolved_pixi_env,
            output_dir=output_dir,
            scratch_dir=scratch_dir,
            projects_dir=projects_dir,
            time_limit=time_limit,
            memory=memory,
            account=account,
            partition=partition,
            qos=qos,
            gpu_type=gpu_type,
            constraint=constraint,
            nodelist=nodelist,
            openff_logs=submit_openff_logs,
            skip_build=skip_build,
        )

        if not generate_only:
            colored_echo("\nJob submission complete!", phase="workflow")
            colored_echo("Monitor with: squeue -u $USER", phase="workflow")

    except (FileNotFoundError, ValueError, RuntimeError, OSError) as e:
        raise click.ClickException(f"Submission failed: {e}") from e


# =============================================================================
# Registration
# =============================================================================


def register(cli_group: click.Group) -> None:
    """Attach ``build``, ``run``, and ``submit`` to the top-level CLI group."""
    cli_group.add_command(build)
    cli_group.add_command(run)
    cli_group.add_command(submit)
