"""Shared adaptive sub-chunk production loop for simulation runners.

Both :class:`polyzymd.simulation.runner.SimulationRunner` and
:class:`polyzymd.simulation.continuation.ContinuationManager` drive the same
OpenMM stepping loop: step in adaptive sub-chunks, periodically update
``progress.json``, write wall-time restart checkpoints, and honor interrupt
signals. Consolidating that logic here eliminates ~90 LOC of duplication and
ensures both code paths evolve together.

The loop is transport-agnostic: it takes all state as explicit keyword
arguments and calls module-level progress helpers from
:mod:`polyzymd.simulation._progress_helpers`. Callers remain responsible for
:func:`write_segment_started` before the loop and
:func:`update_progress_completed` after.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)


def run_step_loop(
    *,
    simulation: Any,
    working_dir: Path,
    output_dir: Path,
    segment_index: int,
    total_steps: int,
    report_interval: int,
    checkpoint_interval_s: float,
    timestep_fs: float,
    duration_ns: float,
) -> int:
    """Run the adaptive sub-chunk production step loop.

    Steps the OpenMM simulation until ``total_steps`` is reached or an
    interrupt is received. Periodically updates ``progress.json`` and writes
    wall-time restart checkpoints so long-running jobs can survive SLURM
    preemption and manual SIGTERM/SIGINT.

    The sub-chunk size adapts once after the first checkpoint interval
    elapses: it is rescaled to target ``checkpoint_interval_s / 4`` seconds
    per chunk (~4 interrupt checks per checkpoint interval), then rounded to
    a divisor of ``report_interval`` so reporter writes remain aligned.

    Parameters
    ----------
    simulation : openmm.app.Simulation
        The OpenMM simulation object to step.
    working_dir : Path
        Replicate working directory containing ``progress.json``.
    output_dir : Path
        Segment output directory where restart and interrupted-state files
        are written.
    segment_index : int
        Production segment index (0 for initial production).
    total_steps : int
        Total number of MD steps to execute in this segment.
    report_interval : int
        Reporter interval in steps; used as the initial sub-chunk size and
        the alignment divisor when adapting.
    checkpoint_interval_s : float
        Wall-time checkpoint interval in seconds. Also drives sub-chunk
        calibration timing. Non-positive values disable both.
    timestep_fs : float
        Integration timestep in femtoseconds; used to compute completed
        simulation time when the loop is interrupted.
    duration_ns : float
        Planned segment duration in nanoseconds; forwarded to the
        interrupted-progress helper for logging symmetry.

    Returns
    -------
    int
        Steps completed on normal loop exit (equal to ``total_steps``).

    Raises
    ------
    GracefulExit
        If an interrupt signal is received mid-loop. The current state is
        saved to ``output_dir`` and progress is marked ``INTERRUPTED`` before
        the exception propagates.
    """
    from polyzymd.simulation._progress_helpers import (
        update_progress_interrupted,
        update_progress_running,
    )
    from polyzymd.simulation.progress import PROGRESS_UPDATE_INTERVAL_SECONDS
    from polyzymd.simulation.signals import (
        GracefulExit,
        get_interrupt_signal,
        is_interrupted,
        save_interrupted_state,
        save_restart_checkpoint,
    )

    steps_done = 0
    _last_progress_write = time.monotonic()
    _last_checkpoint_write = time.monotonic()
    _loop_start = time.monotonic()

    # Adaptive sub-chunk sizing: start at report_interval (original chunk
    # size).  After the first checkpoint interval elapses, measure actual
    # steps/second and adapt to target checkpoint_interval / 4 seconds
    # (~15s worth of steps by default).  This keeps ~4 interrupt checks per
    # checkpoint interval regardless of system size or hardware speed.
    sub_chunk = min(report_interval, total_steps)
    _adapted = False

    try:
        while steps_done < total_steps:
            remaining = total_steps - steps_done
            this_chunk = min(sub_chunk, remaining)
            simulation.step(this_chunk)
            steps_done += this_chunk

            _now = time.monotonic()

            # Adaptive sub-chunk calibration (once, after first interval).
            if (
                not _adapted
                and checkpoint_interval_s > 0
                and (_now - _loop_start) >= checkpoint_interval_s
            ):
                elapsed = _now - _loop_start
                steps_per_sec = steps_done / elapsed if elapsed > 0 else 1.0
                target_seconds = checkpoint_interval_s / 4.0
                new_sub_chunk = max(10, int(steps_per_sec * target_seconds))
                # Sub-chunk must be a divisor-friendly size relative to
                # report_interval to avoid misaligned reporter writes.
                if new_sub_chunk >= report_interval:
                    new_sub_chunk = report_interval
                else:
                    # Find largest divisor of report_interval <= new_sub_chunk
                    # so reporters fire at exact multiples.
                    best = new_sub_chunk
                    for candidate in [
                        report_interval // k
                        for k in range(1, report_interval // max(1, new_sub_chunk) + 2)
                    ]:
                        if candidate <= new_sub_chunk and report_interval % candidate == 0:
                            best = candidate
                            break
                    new_sub_chunk = max(10, best)

                if new_sub_chunk != sub_chunk:
                    LOGGER.info(
                        f"Adaptive sub-chunk: {sub_chunk} -> {new_sub_chunk} steps "
                        f"(~{new_sub_chunk / steps_per_sec:.1f}s at "
                        f"{steps_per_sec:.0f} steps/s)"
                    )
                    sub_chunk = new_sub_chunk
                _adapted = True

            # Periodically update RUNNING record so check-progress can
            # display real-time remaining nanoseconds.
            if _now - _last_progress_write >= PROGRESS_UPDATE_INTERVAL_SECONDS:
                update_progress_running(
                    working_dir=working_dir,
                    segment_index=segment_index,
                    steps_done=steps_done,
                    timestep_fs=timestep_fs,
                )
                _last_progress_write = _now

            # Wall-time restart checkpoint.
            if (
                checkpoint_interval_s > 0
                and (_now - _last_checkpoint_write) >= checkpoint_interval_s
                and steps_done < total_steps  # skip if we're about to finish
            ):
                save_restart_checkpoint(
                    simulation=simulation,
                    output_dir=output_dir,
                )
                _last_checkpoint_write = _now

            if is_interrupted():
                LOGGER.warning(f"Interrupt detected at step {steps_done}/{total_steps}")
                save_interrupted_state(
                    simulation=simulation,
                    output_dir=output_dir,
                    segment_index=segment_index,
                    steps_completed=steps_done,
                    total_steps=total_steps,
                )
                update_progress_interrupted(
                    working_dir=working_dir,
                    segment_index=segment_index,
                    steps_done=steps_done,
                    total_steps=total_steps,
                    duration_ns=duration_ns,
                    timestep_fs=timestep_fs,
                )
                raise GracefulExit(signal_number=get_interrupt_signal(), steps_completed=steps_done)
    except GracefulExit:
        raise  # Re-raise so caller can set exit code.
    except Exception:
        # On unexpected crash, still try to save interrupted state.
        try:
            save_interrupted_state(
                simulation=simulation,
                output_dir=output_dir,
                segment_index=segment_index,
                steps_completed=steps_done,
                total_steps=total_steps,
            )
        except Exception:
            LOGGER.error("Failed to save interrupted state after crash")
        raise

    return steps_done
