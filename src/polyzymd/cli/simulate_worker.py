"""Worker-side CLI commands for the self-resubmitting simulation loop.

These commands are invoked by SLURM job scripts (not typically by end users)
and orchestrate individual segments of a self-resubmitting simulation:

- ``polyzymd run-segment`` — execute the next production segment, building
  and equilibrating on segment 0, or continuing from the prior restart state.
- ``polyzymd check-progress`` — report whether a simulation is complete;
  used by the SLURM wrapper to decide whether to resubmit.
- ``polyzymd recover`` — user-facing recovery entry point that inspects a
  working directory and (optionally) submits a new self-resubmitting job to
  continue from the last completed segment.
- ``polyzymd _update-gromacs-progress`` — hidden helper called by the
  GROMACS SLURM wrapper to update ``progress.json`` after each ``mdrun``.

Plus two module-private helpers:

- ``_run_continuation_segment`` — load previous state and run the next segment.
- ``_find_topology_pdb`` — locate a topology PDB in a working directory.

The command functions are standalone ``@click.command`` callables that are
attached to the top-level ``cli`` group by :func:`register`, which is invoked
from :mod:`polyzymd.cli.main` during module load.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import click
import yaml
from pydantic import ValidationError

from polyzymd.cli.colors import colored_echo
from polyzymd.config.schema import GromacsEngineConfig

LOGGER = logging.getLogger("polyzymd")


# ---------------------------------------------------------------------------
# Shared helpers (lazy re-exports from :mod:`polyzymd.cli.main`)
# ---------------------------------------------------------------------------
#
# These small wrappers import their implementation from ``polyzymd.cli.main``
# at call-time to avoid an import-time circular dependency.  ``main`` imports
# this module during module load to register the commands.


def _resolve_engine_name(sim_config: object, override: str | None = None) -> str:
    """Lazy re-export of :func:`polyzymd.cli.main._resolve_engine_name`."""
    from polyzymd.cli.main import _resolve_engine_name as impl

    return impl(sim_config, override)


def _echo_branding() -> None:
    """Lazy re-export of :func:`polyzymd.cli.main._echo_branding`."""
    from polyzymd.cli.main import _echo_branding as impl

    impl()


def _generate_system_prefix(sim_config: object) -> str:
    """Lazy re-export of :func:`polyzymd.cli.main._generate_system_prefix`."""
    from polyzymd.cli.main import _generate_system_prefix as impl

    return impl(sim_config)


# =============================================================================
# Run-segment Command — unified entry point for self-resubmitting jobs
# =============================================================================


@click.command("run-segment", hidden=True)
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
@click.option(
    "-r",
    "--replicate",
    default=1,
    type=int,
    help="Replicate number (default: 1)",
)
@click.option(
    "--scratch-dir",
    default=None,
    type=click.Path(),
    help="Override scratch directory for simulation output",
)
@click.option(
    "--skip-build",
    is_flag=True,
    help="Skip system building (use existing) for initial segment",
)
def run_segment(
    config: str,
    replicate: int,
    scratch_dir: str | None,
    skip_build: bool,
) -> None:
    """Run the next simulation segment (self-resubmitting job entry point).

    This is the unified command called by every SLURM job in the
    self-resubmitting architecture. It determines what work remains
    by loading progress state, then either:

    \b
    - Builds, equilibrates, and runs the first production segment (segment 0)
    - Continues from the last completed segment
    - Exits cleanly if the simulation is already complete

    Exit codes:
        0  - Segment completed (check progress to decide resubmission)
        1  - Error
        99 - Graceful interruption (wall-time signal, should resubmit)
    """
    from polyzymd.config.schema import SimulationConfig
    from polyzymd.simulation.progress import (
        SegmentStatus,
        SimulationProgress,
        SimulationStatus,
        _derive_overall_status,
        get_next_segment_info,
        load_or_scan_progress,
        save_progress,
    )

    colored_echo(f"Loading configuration from: {config}", phase="simulation")

    try:
        sim_config = SimulationConfig.from_yaml(config)
    except (FileNotFoundError, yaml.YAMLError, ValidationError, ValueError) as e:
        colored_echo(f"Failed to load config: {e}", err=True, level=logging.ERROR)
        sys.exit(1)

    # Determine working directory
    if scratch_dir:
        working_dir = Path(scratch_dir)
    else:
        working_dir = sim_config.get_working_directory(replicate)

    working_dir.mkdir(parents=True, exist_ok=True)

    # Calculate total steps and samples from config
    prod = sim_config.simulation_phases.production
    timestep_fs = prod.time_step
    total_steps = int(prod.duration * 1e6 / timestep_fs)
    total_samples = prod.samples

    colored_echo(f"Working directory: {working_dir}", phase="simulation")
    colored_echo(f"Total production: {prod.duration} ns = {total_steps} steps", phase="simulation")

    # Load or create progress
    progress = load_or_scan_progress(
        working_dir=working_dir,
        config_path=str(Path(config).resolve()),
        total_steps=total_steps,
        total_samples=total_samples,
        timestep_fs=timestep_fs,
        replicate=replicate,
    )
    save_progress(working_dir, progress)

    # Check if simulation is already complete
    if progress.is_complete:
        colored_echo("Simulation already complete — nothing to do.", phase="simulation")
        sys.exit(0)

    # ---- Handle FAILED segments before determining next work ----
    # A FAILED segment (no state.xml, no INTERRUPTED, no checkpoint) means
    # no recoverable state exists.  Clean up the directory and remove the
    # record so the segment can be retried from the appropriate starting
    # point (initial build if segment 0, or continuation from the last good
    # segment otherwise).
    import shutil

    failed_segments = [s for s in progress.segments if s.status == SegmentStatus.FAILED]
    for failed in failed_segments:
        failed_dir = working_dir / f"production_{failed.index}"
        if failed_dir.exists():
            colored_echo(
                f"Cleaning up failed segment {failed.index} (no recoverable state) — will retry",
                phase="simulation",
                level=logging.WARNING,
            )
            shutil.rmtree(failed_dir)
        progress.segments = [s for s in progress.segments if s.index != failed.index]
    if failed_segments:
        progress.status = _derive_overall_status(
            progress.segments, is_complete=progress.is_complete
        )
        save_progress(working_dir, progress)

    # ---- Handle RUNNING segments (concurrency guard) ----
    # If any segment appears to still be executing (recent checkpoint),
    # refuse to start a new segment to prevent concurrent execution and
    # the associated data-loss / overlap bugs.  Exit with a dedicated
    # code (EXIT_CODE_CONCURRENT = 2) so the SLURM bash wrapper knows
    # this is a duplicate chain and terminates WITHOUT resubmitting.
    #
    # Previously this exited with code 0, which caused the resubmission
    # logic to call check-progress (work remains → exit 1) and resubmit,
    # creating an infinite submit-cancel-resubmit loop.
    from polyzymd.simulation.signals import EXIT_CODE_CONCURRENT

    running_segments = [s for s in progress.segments if s.status == SegmentStatus.RUNNING]
    if running_segments:
        indices = ", ".join(str(s.index) for s in running_segments)
        colored_echo(
            f"Segment(s) {indices} appear(s) to still be running "
            f"(checkpoint written recently). Refusing to start a new "
            f"segment to avoid concurrent execution — this duplicate "
            f"chain will terminate without resubmitting.",
            phase="simulation",
            level=logging.WARNING,
        )
        sys.exit(EXIT_CODE_CONCURRENT)

    # ---- Handle hard-killed segments (no INTERRUPTED marker) ----
    # When SLURM preempts a job with SIGKILL (no grace period) the
    # graceful shutdown handler never runs: no ``INTERRUPTED`` marker,
    # no ``interrupted_state.xml``.  The filesystem scanner classifies
    # these segments as INTERRUPTED via the stale-checkpoint heuristic,
    # but the only recovery file is ``restart_state.xml`` which may be
    # at an arbitrarily early position within the segment's run.
    #
    # Advancing to a new segment index in this situation causes massive
    # data loss: the new segment loads from ``restart_state.xml`` (an
    # early wall-time checkpoint) and re-simulates work that the killed
    # segment had already completed beyond that point.  The step
    # accounting also becomes corrupted because the filesystem scanner
    # estimates steps from the CSV file rather than an authoritative
    # INTERRUPTED marker.
    #
    # Fix: clean up the hard-killed segment's directory and remove it
    # from progress so that ``get_next_segment_info()`` assigns the
    # *same* segment index.  The segment will be retried from the
    # previous good state (the last segment with a proper completion
    # or graceful interruption).
    if progress.segments:
        last_seg = max(progress.segments, key=lambda s: s.index)
        if last_seg.status == SegmentStatus.INTERRUPTED:
            last_seg_dir = working_dir / f"production_{last_seg.index}"
            interrupted_marker = last_seg_dir / "INTERRUPTED"
            if last_seg_dir.exists() and not interrupted_marker.exists():
                colored_echo(
                    f"Segment {last_seg.index} was hard-killed (no INTERRUPTED "
                    f"marker — only stale checkpoint found). Cleaning up "
                    f"directory to retry from previous good state.",
                    phase="simulation",
                    level=logging.WARNING,
                )
                shutil.rmtree(last_seg_dir)
                progress.segments = [s for s in progress.segments if s.index != last_seg.index]
                progress.status = _derive_overall_status(
                    progress.segments, is_complete=progress.is_complete
                )
                save_progress(working_dir, progress)

    # Determine what to run next
    seg_info = get_next_segment_info(progress, total_steps, total_samples)
    if seg_info is None:
        colored_echo("No remaining work — simulation complete.", phase="simulation")
        sys.exit(0)

    seg_idx = seg_info["segment_index"]
    steps_to_run = seg_info["steps_to_run"]
    samples_to_write = seg_info["samples_to_write"]
    report_interval = seg_info["report_interval"]
    duration_ns = (steps_to_run * timestep_fs) / 1e6

    colored_echo(
        f"Next segment: {seg_idx} "
        f"({duration_ns:.3f} ns, {steps_to_run} steps, {samples_to_write} frames)",
        phase="simulation",
    )

    try:
        if seg_idx == 0 and not progress.segments:
            # ---- FIRST RUN: build, equilibrate, run segment 0 ----
            from polyzymd.simulation.runner import run_initial_segment

            run_initial_segment(
                sim_config=sim_config,
                working_dir=working_dir,
                replicate=replicate,
                skip_build=skip_build,
                duration_ns=duration_ns,
                num_samples=samples_to_write,
                timestep_fs=timestep_fs,
                report_interval=report_interval,
                checkpoint_interval_s=prod.checkpoint_interval,
            )
        else:
            # ---- CONTINUATION: load previous state, run next segment ----
            _run_continuation_segment(
                working_dir=working_dir,
                segment_index=seg_idx,
                duration_ns=duration_ns,
                num_samples=samples_to_write,
                timestep_fs=timestep_fs,
                report_interval=report_interval,
                checkpoint_interval_s=prod.checkpoint_interval,
            )

        colored_echo(f"Segment {seg_idx} completed successfully.", phase="simulation")

    except Exception as e:
        # Check if this is a GracefulExit (signal-based interruption)
        from polyzymd.simulation.signals import EXIT_CODE_INTERRUPTED, GracefulExit

        if isinstance(e, GracefulExit):
            colored_echo(
                f"Segment {seg_idx} interrupted (graceful shutdown): {e}",
                phase="simulation",
                level=logging.WARNING,
            )
            sys.exit(EXIT_CODE_INTERRUPTED)

        colored_echo(f"Segment {seg_idx} failed: {e}", err=True, level=logging.ERROR)
        if LOGGER.level == logging.DEBUG:
            import traceback

            traceback.print_exc()
        sys.exit(1)


def _run_continuation_segment(
    working_dir: Path,
    segment_index: int,
    duration_ns: float,
    num_samples: int,
    timestep_fs: float,
    report_interval: int | None = None,
    checkpoint_interval_s: float = 60.0,
) -> None:
    """Continue from the last completed segment.

    Parameters
    ----------
    working_dir : Path
        Working directory containing simulation outputs.
    segment_index : int
        Segment index to run.
    duration_ns : float
        Duration of this segment in nanoseconds.
    num_samples : int
        Number of trajectory frames to save.
    timestep_fs : float
        Integration timestep in femtoseconds.
    report_interval : int or None
        Fixed reporter interval in steps. Overrides per-segment
        interval calculation when provided.
    checkpoint_interval_s : float
        Wall-time interval in seconds between restart checkpoints.
    """
    from polyzymd.simulation.continuation import ContinuationManager

    colored_echo(f"Loading state from segment {segment_index - 1}...", phase="simulation")
    manager = ContinuationManager(
        working_dir=working_dir,
        segment_index=segment_index,
    )
    manager.load_previous_state()

    colored_echo(
        f"Running segment {segment_index}: {duration_ns:.3f} ns, {num_samples} frames...",
        phase="simulation",
    )
    manager.run_segment(
        duration_ns=duration_ns,
        num_samples=num_samples,
        timestep_fs=timestep_fs,
        report_interval=report_interval,
        checkpoint_interval_s=checkpoint_interval_s,
    )


# =============================================================================
# Check-progress Command
# =============================================================================


@click.command("check-progress", hidden=True)
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
@click.option(
    "-r",
    "--replicate",
    default=1,
    type=int,
    help="Replicate number (default: 1)",
)
@click.option(
    "--scratch-dir",
    default=None,
    type=click.Path(),
    help="Override scratch directory",
)
@click.option(
    "--engine",
    default=None,
    type=click.Choice(["gromacs", "openmm"], case_sensitive=False),
    hidden=True,
)
def check_progress(
    config: str,
    replicate: int,
    scratch_dir: str | None,
    engine: str | None,
) -> None:
    """Check whether a simulation is complete.

    Loads progress state and exits with code 0 if the simulation is
    complete, or code 1 if work remains. Used by SLURM resubmission
    logic to decide whether to resubmit.

    \b
    Exit codes:
        0 - Simulation complete (do NOT resubmit)
        1 - Work remains (resubmit)
        3 - Error (do NOT resubmit)
    """
    from polyzymd.config.schema import SimulationConfig
    from polyzymd.engines import create_engine
    from polyzymd.simulation.progress import save_progress
    from polyzymd.simulation.signals import EXIT_CODE_CHECK_ERROR

    try:
        sim_config = SimulationConfig.from_yaml(config)
    except (FileNotFoundError, yaml.YAMLError, ValidationError, ValueError) as e:
        colored_echo(f"Failed to load config: {e}", err=True, level=logging.ERROR)
        sys.exit(EXIT_CODE_CHECK_ERROR)

    engine_name = _resolve_engine_name(sim_config, override=engine)
    engine_inst = create_engine(sim_config, override=engine_name, defer_binary=True)

    if scratch_dir:
        working_dir = Path(scratch_dir)
    else:
        working_dir = engine_inst.get_engine_working_directory(sim_config, replicate)

    prod = sim_config.simulation_phases.production
    timestep_fs = prod.time_step
    try:
        progress = engine_inst.load_or_scan_progress(working_dir, replicate)
        save_progress(working_dir, progress)
    except (FileNotFoundError, ValueError, OSError) as e:
        colored_echo(f"Failed to load progress: {e}", err=True, level=logging.ERROR)
        sys.exit(EXIT_CODE_CHECK_ERROR)

    pct = progress.fraction_complete() * 100
    colored_echo(
        f"Progress: {progress.total_steps_completed}/{progress.total_steps_requested} steps "
        f"({pct:.1f}%), {len(progress.segments)} segment(s)",
        phase="progress",
    )

    if progress.is_complete:
        colored_echo("Status: COMPLETE", phase="progress")
        sys.exit(0)
    else:
        remaining_ns = (progress.steps_remaining * timestep_fs) / 1e6
        colored_echo(
            f"Status: {progress.status.value} — {remaining_ns:.3f} ns remaining",
            phase="progress",
        )
        sys.exit(1)


# =============================================================================
# Recover Command
# =============================================================================


@click.command()
@click.option(
    "-c",
    "--config",
    required=True,
    type=click.Path(exists=True),
    help="Path to YAML configuration file",
)
@click.option(
    "-r",
    "--replicate",
    default=1,
    type=int,
    help="Replicate number (default: 1)",
)
@click.option(
    "--scratch-dir",
    default=None,
    type=click.Path(),
    help="Override scratch directory",
)
@click.option(
    "--preset",
    type=click.Choice(["aa100", "al40", "blanca-shirts", "bridges2", "testing"]),
    default="aa100",
    help="SLURM partition preset (default: aa100)",
)
@click.option(
    "--submit/--no-submit",
    default=False,
    help="Submit a self-resubmitting job to resume (default: status only)",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show status and what would be submitted without actually submitting",
)
@click.option(
    "--email",
    default="",
    help="Email for job notifications",
)
@click.option(
    "--memory",
    default=None,
    help="Override SLURM memory allocation (e.g. '4G', '8G'). Not needed for bridges2 (allocated per GPU).",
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
    "--constraint",
    default=None,
    help=(
        "SLURM --constraint expression for node feature selection. "
        "Supports boolean expressions: 'A40' (single), 'A40|A100' (OR)."
    ),
)
@click.option(
    "--nodelist",
    default=None,
    help="SLURM --nodelist override (e.g., 'node01' or 'node[01-04]').",
)
@click.option(
    "--pixi-env",
    default=None,
    type=click.Choice(["cuda-12-4", "cuda-12-6"]),
    help=("Pixi environment for the recovery SLURM job. If omitted, inferred from --preset."),
)
@click.option(
    "--force",
    is_flag=True,
    help="Skip duplicate-job check and submit even if a SLURM job is already running for the replicate",
)
@click.option(
    "--engine",
    default=None,
    help="Override simulation engine",
)
def recover(
    config: str,
    replicate: int,
    scratch_dir: str | None,
    preset: str,
    submit: bool,
    dry_run: bool,
    email: str,
    memory: str | None,
    partition: str | None,
    qos: str | None,
    constraint: str | None,
    nodelist: str | None,
    pixi_env: str | None,
    force: bool,
    engine: str | None,
) -> None:
    """Resume a stalled or interrupted simulation.

    Scans the working directory, loads progress state, and reports how
    much work remains. With ``--submit``, generates and submits a
    self-resubmitting SLURM job that will automatically continue from
    the last completed segment.

    \b
    Examples:
        # Check status only
        polyzymd recover -c config.yaml -r 1

        # Submit a recovery job
        polyzymd recover -c config.yaml -r 1 --submit --preset blanca-shirts

        # Dry-run (show what would be submitted)
        polyzymd recover -c config.yaml -r 1 --submit --dry-run
    """
    from polyzymd.config.schema import SimulationConfig
    from polyzymd.engines import create_engine
    from polyzymd.simulation.progress import save_progress

    _echo_branding()

    try:
        sim_config = SimulationConfig.from_yaml(config)
    except (FileNotFoundError, yaml.YAMLError, ValidationError, ValueError) as e:
        raise click.ClickException(f"Failed to load config: {e}") from e

    engine_name = _resolve_engine_name(sim_config, override=engine)
    engine_impl = create_engine(sim_config, override=engine_name, defer_binary=True)

    if scratch_dir:
        working_dir = Path(scratch_dir)
    else:
        working_dir = engine_impl.get_engine_working_directory(sim_config, replicate)

    if not working_dir.exists():
        raise click.ClickException(f"Working directory not found: {working_dir}")

    # Calculate progress metadata from config
    prod = sim_config.simulation_phases.production
    timestep_fs = prod.time_step

    # Load progress
    progress = engine_impl.load_or_scan_progress(working_dir, replicate)
    save_progress(working_dir, progress)

    # Report status
    pct = progress.fraction_complete() * 100
    remaining_ns = (progress.steps_remaining * timestep_fs) / 1e6

    colored_echo(f"Working directory: {working_dir}", phase="workflow")
    colored_echo(
        f"Progress: {progress.total_steps_completed}/{progress.total_steps_requested} steps "
        f"({pct:.1f}%)",
        phase="workflow",
    )
    colored_echo(f"Status: {progress.status.value}", phase="workflow")
    colored_echo(f"Segments: {len(progress.segments)}", phase="workflow")

    for seg in progress.segments:
        colored_echo(
            f"  segment {seg.index}: {seg.status.value} "
            f"({seg.duration_ns:.3f} ns, {seg.steps_completed} steps)",
            phase="workflow",
        )

    if progress.is_complete:
        click.echo(click.style("\nSimulation is complete — nothing to recover.", fg="green"))
        return

    colored_echo(
        f"\nRemaining: {remaining_ns:.3f} ns ({progress.steps_remaining} steps)",
        phase="workflow",
    )

    if not submit:
        colored_echo(
            "\nTo resume, run:\n"
            f"  polyzymd recover -c {config} -r {replicate} --submit --preset <preset>"
            f" [engine={engine_name}]",
            phase="workflow",
        )
        return

    # Generate and submit a self-resubmitting SLURM job
    from polyzymd.workflow.daisy_chain import check_existing_slurm_jobs, create_job_name
    from polyzymd.workflow.slurm import PRESET_DEFAULT_PIXI_ENV, SlurmConfig, SlurmScriptGenerator

    # Resolve pixi environment: explicit flag > preset default
    resolved_pixi_env = pixi_env or PRESET_DEFAULT_PIXI_ENV.get(preset, "cuda-12-4")

    colored_echo(
        f"\nGenerating recovery job (preset: {preset}, engine: {engine_name}, "
        f"pixi env: {resolved_pixi_env})...",
        phase="workflow",
    )

    # Use the same descriptive job naming as `polyzymd submit`
    job_name = create_job_name(sim_config, replicate)

    # Best-effort duplicate guard
    if not force:
        existing = check_existing_slurm_jobs(job_name)
        if existing:
            ids = ", ".join(existing)
            raise click.ClickException(
                f"Replicate {replicate} already has RUNNING/PENDING SLURM "
                f"job(s): {ids} (job name '{job_name}'). "
                "Use --force to submit anyway."
            )

    if engine_name == "gromacs":
        import shutil

        from polyzymd.engines import create_engine
        from polyzymd.engines.base import EngineSubmitRequest

        slurm_config = SlurmConfig.from_preset(preset)
        overrides: dict[str, Any] = {}
        if email:
            overrides["email"] = email
        if memory:
            overrides["memory"] = memory
        if partition:
            overrides["partition"] = partition
        if qos:
            overrides["qos"] = qos
        if constraint:
            overrides["constraint"] = constraint
        if nodelist:
            overrides["nodelist"] = nodelist
        if overrides:
            slurm_config = replace(slurm_config, **overrides)

        prefix = _generate_system_prefix(sim_config)
        gromacs_inputs_exist = all(
            (working_dir / f).exists()
            for f in [f"{prefix}.top", f"{prefix}.gro", "em.mdp", "prod.mdp"]
        )
        if gromacs_inputs_exist:
            colored_echo(
                "Detected existing GROMACS inputs — recovery will reuse them",
                phase="workflow",
            )
            if not list(working_dir.glob("eq_*.mdp")):
                colored_echo(
                    "Warning: core GROMACS inputs found but no equilibration MDPs "
                    "(eq_*.mdp). The recovery job will skip equilibration and go "
                    "straight to production.",
                    phase="workflow",
                    level=logging.WARNING,
                )

        config_path_abs = str(Path(config).resolve())
        request = EngineSubmitRequest(
            replicate=replicate,
            config_path=Path(config_path_abs),
            working_dir=working_dir,
            slurm_config=slurm_config,
            job_name=job_name,
            extra={"pixi_env": resolved_pixi_env, "skip_build": gromacs_inputs_exist},
        )

        engine_impl = create_engine(sim_config, override="gromacs", defer_binary=True)
        script_path = engine_impl.prepare_submission(request)

        recovery_dir = working_dir / "recovery_scripts"
        recovery_dir.mkdir(exist_ok=True)
        recovery_path = recovery_dir / f"recover_rep{replicate}.sh"
        shutil.copy2(script_path, recovery_path)
        recovery_path.chmod(0o755)

        colored_echo(f"Script: {recovery_path}", phase="workflow")

        if dry_run:
            colored_echo("\n[DRY RUN] Would submit:", phase="workflow")
            colored_echo(f"  sbatch {recovery_path}", phase="workflow")
            return

        from polyzymd.workflow.slurm_submit import run_sbatch

        module_load = None
        if isinstance(sim_config.engine, GromacsEngineConfig):
            module_load = sim_config.engine.module_load
        else:
            legacy_gromacs_cfg = getattr(sim_config, "gromacs", None)
            if legacy_gromacs_cfg is not None:
                module_load = getattr(legacy_gromacs_cfg, "module_load", None)
        result = run_sbatch(recovery_path, module_load=module_load)
        if result.returncode == 0:
            colored_echo(f"Submitted: {result.stdout.strip()}", phase="workflow")
            colored_echo("Monitor with: squeue -u $USER", phase="workflow")
        else:
            raise click.ClickException(f"Submission failed: {result.stderr.strip()}")
    else:
        # OpenMM recovery path
        slurm_config = SlurmConfig.from_preset(preset)
        overrides: dict[str, Any] = {}
        if email:
            overrides["email"] = email
        if memory:
            overrides["memory"] = memory
        if partition:
            overrides["partition"] = partition
        if qos:
            overrides["qos"] = qos
        if constraint:
            overrides["constraint"] = constraint
        if nodelist:
            overrides["nodelist"] = nodelist
        if overrides:
            slurm_config = replace(slurm_config, **overrides)

        # Detect pre-built system files so the recovery job loads the existing
        # topology instead of rebuilding (non-deterministic packing would produce
        # a different atom count and crash on checkpoint reload).
        system_already_built = (working_dir / "solvated_system.pdb").exists() and (
            working_dir / "system.xml"
        ).exists()
        if system_already_built:
            colored_echo(
                "Detected pre-built system — recovery job will use --skip-build",
                phase="workflow",
            )

        generator = SlurmScriptGenerator(
            slurm_config, pixi_env=resolved_pixi_env, skip_build=system_already_built
        )

        logs_subdir = sim_config.output.slurm_logs_subdir
        output_file = f"{logs_subdir}/{job_name}.%j.out"

        config_path_abs = str(Path(config).resolve())
        script_content = generator.generate_job_script(
            config_path=config_path_abs,
            replicate=replicate,
            working_dir=str(working_dir),
            job_name=job_name,
            output_file=output_file,
        )

        # Write script
        script_dir = working_dir / "recovery_scripts"
        script_dir.mkdir(exist_ok=True)
        script_path = script_dir / f"recover_rep{replicate}.sh"
        script_path.write_text(script_content)
        script_path.chmod(0o755)

        colored_echo(f"Script: {script_path}", phase="workflow")

        if dry_run:
            colored_echo("\n[DRY RUN] Would submit:", phase="workflow")
            colored_echo(f"  sbatch {script_path}", phase="workflow")
            return

        # Submit
        import subprocess

        result = subprocess.run(
            ["sbatch", str(script_path)],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0:
            colored_echo(f"Submitted: {result.stdout.strip()}", phase="workflow")
            colored_echo("Monitor with: squeue -u $USER", phase="workflow")
        else:
            raise click.ClickException(f"Submission failed: {result.stderr.strip()}")


def _find_topology_pdb(working_dir: Path) -> Path:
    """Find a suitable topology PDB in the working directory.

    Parameters
    ----------
    working_dir : Path
        Working directory to search.

    Returns
    -------
    Path
        Path to the PDB file.

    Raises
    ------
    FileNotFoundError
        If no suitable PDB is found.
    """
    patterns = [
        "*solvated*.pdb",
        "*_solvated.pdb",
        "solvated_*.pdb",
        "production_0/*_topology.pdb",
    ]
    for pattern in patterns:
        pdb_files = list(working_dir.glob(pattern))
        if pdb_files:
            return pdb_files[0]

    pdb_files = list(working_dir.glob("**/*.pdb"))
    if pdb_files:
        return pdb_files[0]

    raise FileNotFoundError(f"Could not find topology PDB in {working_dir}")


# =============================================================================
# Hidden: GROMACS progress update (called by GROMACS SLURM scripts)
# =============================================================================


@click.command("_update-gromacs-progress", hidden=True)
@click.option(
    "--working-dir",
    required=True,
    type=click.Path(exists=True),
    help="GROMACS working directory",
)
@click.option(
    "--config-path",
    default="",
    help="Simulation config path for metadata",
)
@click.option(
    "--replicate",
    default=1,
    type=int,
    help="Replicate index",
)
@click.option(
    "--mark-complete",
    is_flag=True,
    help="Force completion status after post-processing",
)
def update_gromacs_progress_cmd(
    working_dir: str,
    config_path: str,
    replicate: int,
    mark_complete: bool,
) -> None:
    """Update GROMACS progress.json from prod.log scan.

    Called by the GROMACS self-resubmitting SLURM wrapper after each
    mdrun invocation. Merges the latest log scan into progress.json.
    """
    from polyzymd.engines.gromacs.progress import update_gromacs_progress

    progress = update_gromacs_progress(
        working_dir=Path(working_dir),
        config_path=config_path,
        replicate=replicate,
        mark_complete=mark_complete,
    )
    pct = progress.fraction_complete() * 100
    click.echo(
        f"Progress updated: {progress.total_steps_completed}/{progress.total_steps_requested} "
        f"steps ({pct:.1f}%) — status: {progress.status.value}"
    )


# =============================================================================
# Registration
# =============================================================================


def register(cli_group: click.Group) -> None:
    """Attach worker-side commands to the top-level CLI group."""
    cli_group.add_command(run_segment)
    cli_group.add_command(check_progress)
    cli_group.add_command(recover)
    cli_group.add_command(update_gromacs_progress_cmd)
