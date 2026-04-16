"""Shared progress-record helpers for simulation runners.

These module-level helpers replaced duplicated per-class methods in
``runner.SimulationRunner`` and ``continuation.ContinuationManager``. Both
code paths manipulate the same ``progress.json`` schema during the
production/continuation step loop, so the logic is centralized here.

Every helper takes ``working_dir`` and ``segment_index`` explicitly instead
of relying on instance state, which makes them trivially callable from any
context and keeps the production-loop logic transport-agnostic.

All helpers acquire ``progress_lock`` around load/modify/save so concurrent
writers (e.g. SLURM prolog scripts) cannot race with the simulation loop.
"""

from __future__ import annotations

import logging
from pathlib import Path

LOGGER = logging.getLogger(__name__)


def write_segment_started(working_dir: Path, segment_index: int, total_steps: int) -> None:
    """Write a RUNNING segment record to ``progress.json`` at segment start.

    Marks the segment as actively executing so that ``check-progress`` can
    distinguish a running simulation from one that was interrupted. The
    record is later updated to COMPLETED or INTERRUPTED by the matching
    helper below.

    Parameters
    ----------
    working_dir : Path
        Replicate working directory containing ``progress.json``.
    segment_index : int
        Production segment index (0 for initial production).
    total_steps : int
        Total steps planned for this segment.
    """
    from polyzymd.simulation.progress import (
        SegmentRecord,
        SegmentStatus,
        SimulationStatus,
        _update_or_append_segment,
        load_progress,
        progress_lock,
        save_progress,
    )

    with progress_lock(working_dir):
        progress = load_progress(working_dir)
        if progress is None:
            LOGGER.warning("No progress file found — skipping segment-started write")
            return

        record = SegmentRecord(
            index=segment_index,
            steps_completed=0,
            steps_requested=total_steps,
            samples_written=0,
            status=SegmentStatus.RUNNING,
        )

        _update_or_append_segment(progress, record)
        progress.status = SimulationStatus.RUNNING

        save_progress(working_dir, progress)
    LOGGER.info(f"Marked segment {segment_index} as RUNNING in progress file")


def update_progress_running(
    working_dir: Path,
    segment_index: int,
    steps_done: int,
    timestep_fs: float,
) -> None:
    """Periodically update the RUNNING segment's step count.

    Called from the simulation loop to keep ``progress.json`` current so
    that ``check-progress`` can display real-time remaining nanoseconds.

    Parameters
    ----------
    working_dir : Path
        Replicate working directory.
    segment_index : int
        Production segment index.
    steps_done : int
        Steps completed so far in this segment.
    timestep_fs : float
        Integration timestep in femtoseconds.
    """
    from polyzymd.simulation.progress import (
        SegmentStatus,
        SimulationStatus,
        load_progress,
        progress_lock,
        save_progress,
    )

    with progress_lock(working_dir):
        progress = load_progress(working_dir)
        if progress is None:
            return

        # Find and update the existing RUNNING record.
        for seg in progress.segments:
            if seg.index == segment_index and seg.status == SegmentStatus.RUNNING:
                seg.steps_completed = steps_done
                seg.duration_ns = (steps_done * timestep_fs) / 1e6
                break
        else:
            # No RUNNING record found — shouldn't happen, but be safe.
            return

        progress.status = SimulationStatus.RUNNING
        save_progress(working_dir, progress)
    LOGGER.debug(f"Updated running progress: segment {segment_index}, {steps_done} steps")


def update_progress_completed(
    working_dir: Path,
    segment_index: int,
    total_steps: int,
    num_samples: int,
    duration_ns: float,
    timestep_fs: float,
) -> None:
    """Update progress file after successful segment completion.

    Parameters
    ----------
    working_dir : Path
        Replicate working directory.
    segment_index : int
        Production segment index.
    total_steps : int
        Steps completed in this segment.
    num_samples : int
        Samples written in this segment.
    duration_ns : float
        Simulation time of this segment in nanoseconds.
    timestep_fs : float
        Integration timestep in femtoseconds (unused, kept for signature
        parity with the other helpers).
    """
    _ = timestep_fs  # Accepted for symmetry; not used in this helper.
    from polyzymd.simulation.progress import (
        SegmentRecord,
        SegmentStatus,
        SimulationStatus,
        _now_iso,
        _update_or_append_segment,
        load_progress,
        progress_lock,
        save_progress,
    )

    with progress_lock(working_dir):
        progress = load_progress(working_dir)
        if progress is None:
            LOGGER.warning("No progress file found — skipping progress update")
            return

        record = SegmentRecord(
            index=segment_index,
            steps_completed=total_steps,
            steps_requested=total_steps,
            samples_written=num_samples,
            status=SegmentStatus.COMPLETED,
            duration_ns=duration_ns,
        )
        record.finished_at = _now_iso()

        _update_or_append_segment(progress, record)

        # Update overall status.
        if progress.is_complete:
            progress.status = SimulationStatus.COMPLETED
        else:
            progress.status = SimulationStatus.RUNNING

        save_progress(working_dir, progress)
    LOGGER.info(
        f"Progress updated: {progress.total_steps_completed}/"
        f"{progress.total_steps_requested} steps "
        f"({progress.fraction_complete():.1%})"
    )


def update_progress_interrupted(
    working_dir: Path,
    segment_index: int,
    steps_done: int,
    total_steps: int,
    duration_ns: float,
    timestep_fs: float,
) -> None:
    """Update progress file after segment interruption.

    Parameters
    ----------
    working_dir : Path
        Replicate working directory.
    segment_index : int
        Production segment index.
    steps_done : int
        Steps completed before interruption.
    total_steps : int
        Steps that were planned for this segment.
    duration_ns : float
        Planned simulation time of this segment in nanoseconds (unused,
        kept for signature parity).
    timestep_fs : float
        Integration timestep in femtoseconds, used to compute actual
        completed duration.
    """
    _ = duration_ns  # Accepted for symmetry; actual duration is computed.
    from polyzymd.simulation.progress import (
        SegmentRecord,
        SegmentStatus,
        SimulationStatus,
        _update_or_append_segment,
        load_progress,
        progress_lock,
        save_progress,
    )

    with progress_lock(working_dir):
        progress = load_progress(working_dir)
        if progress is None:
            LOGGER.warning("No progress file found — skipping progress update")
            return

        # Calculate actual duration completed.
        actual_duration_ns = (steps_done * timestep_fs) / 1e6

        record = SegmentRecord(
            index=segment_index,
            steps_completed=steps_done,
            steps_requested=total_steps,
            samples_written=0,  # Interrupted — samples may be partial.
            status=SegmentStatus.INTERRUPTED,
            duration_ns=actual_duration_ns,
        )

        _update_or_append_segment(progress, record)
        progress.status = SimulationStatus.INTERRUPTED

        save_progress(working_dir, progress)
    LOGGER.info(
        f"Progress updated (interrupted): {steps_done}/{total_steps} steps "
        f"in segment {segment_index}"
    )
