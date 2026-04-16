"""Engine abstraction layer for simulation backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, Field

from polyzymd.simulation.progress import SimulationProgress


class TrajectoryLayout(BaseModel):
    """Canonical trajectory/topology layout emitted by an engine.

    Parameters
    ----------
    topology_path : Path | None
        Path to topology file used for analysis loading.
    trajectory_paths : list[Path]
        Ordered trajectory files to read.
    trajectory_format : str
        Trajectory format identifier, for example ``"dcd"`` or ``"xtc"``.
    topology_format : str
        Topology format identifier, for example ``"pdb"`` or ``"gro"``.
    """

    topology_path: Path | None = None
    trajectory_paths: list[Path] = Field(default_factory=list)
    trajectory_format: str
    topology_format: str


class EngineSubmitRequest(BaseModel):
    """Submission request information for engine HPC execution.

    Parameters
    ----------
    replicate : int
        Replicate index.
    config_path : Path
        Path to simulation configuration file.
    working_dir : Path
        Engine working directory for this replicate.
    job_name : str | None, optional
        Scheduler job name override.
    slurm_config : Any, optional
        Scheduler-specific config object.
    pixi_env : str | None, optional
        Pixi environment name to activate inside the submission script
        (currently GROMACS-only). Engines that do not use pixi ignore this.
    skip_build : bool, optional
        When ``True``, skip system construction inside the scheduler job
        because build artefacts already exist in ``working_dir``. Defaults
        to ``False``.
    """

    replicate: int
    config_path: Path
    working_dir: Path
    job_name: str | None = None
    slurm_config: Any = None
    pixi_env: str | None = None
    skip_build: bool = False


class SimulationEngine(ABC):
    """Abstract interface for simulation execution engines."""

    name: ClassVar[str]
    engine_subdir: ClassVar[str | None] = None

    def get_engine_working_directory(self, sim_config: object, replicate: int) -> Path:
        """Resolve the engine-specific working directory for a replicate.

        Combines the shared scratch-based replicate root from
        ``sim_config.get_working_directory(replicate)`` with this engine's
        ``engine_subdir`` (if any).

        Parameters
        ----------
        sim_config : object
            Simulation configuration with ``get_working_directory`` method.
        replicate : int
            Replicate index.

        Returns
        -------
        Path
            Engine-specific working directory.
        """
        root = sim_config.get_working_directory(replicate)
        if self.engine_subdir:
            return root / self.engine_subdir
        return root

    def resolve_engine_working_directory(self, replicate_root: Path) -> Path:
        """Append the engine subdirectory to a discovered replicate root.

        Used by ``status`` and ``recover`` to map a discovered replicate
        directory to the engine-specific working directory.

        Parameters
        ----------
        replicate_root : Path
            Replicate root directory (e.g. from ``discover_replicate_dirs``).

        Returns
        -------
        Path
            Engine working directory (root / engine_subdir, or root itself).
        """
        if self.engine_subdir:
            return replicate_root / self.engine_subdir
        return replicate_root

    @classmethod
    @abstractmethod
    def from_config(cls, config: object) -> SimulationEngine:
        """Create an engine instance from a simulation config.

        Parameters
        ----------
        config : object
            Simulation configuration object.

        Returns
        -------
        SimulationEngine
            Configured engine instance.
        """

    @abstractmethod
    def run_local(self, replicate: int, working_dir: Path, skip_build: bool = False) -> None:
        """Run the simulation locally for a replicate.

        Parameters
        ----------
        replicate : int
            Replicate index.
        working_dir : Path
            Working directory for simulation outputs.
        skip_build : bool, optional
            Whether to skip system construction if cached files exist.
        """

    @abstractmethod
    def prepare_submission(self, request: EngineSubmitRequest) -> Path:
        """Prepare scheduler artifacts for a submission request.

        Parameters
        ----------
        request : EngineSubmitRequest
            Submission request details.

        Returns
        -------
        Path
            Path to generated submission script.
        """

    @abstractmethod
    def submit(self, request: EngineSubmitRequest) -> Any:
        """Submit a simulation job to a scheduler.

        Parameters
        ----------
        request : EngineSubmitRequest
            Submission request details.

        Returns
        -------
        Any
            Scheduler-specific submission result.
        """

    @abstractmethod
    def load_or_scan_progress(self, working_dir: Path, replicate: int) -> SimulationProgress:
        """Load persisted progress or reconstruct it from output files.

        Parameters
        ----------
        working_dir : Path
            Working directory for this replicate.
        replicate : int
            Replicate index.

        Returns
        -------
        SimulationProgress
            Current progress model for the replicate.
        """

    @abstractmethod
    def resolve_trajectory_layout(self, working_dir: Path, replicate: int) -> TrajectoryLayout:
        """Resolve trajectory files and topology for downstream analysis.

        Parameters
        ----------
        working_dir : Path
            Replicate working directory.
        replicate : int
            Replicate index.

        Returns
        -------
        TrajectoryLayout
            Engine-specific file layout normalized for analysis.
        """
