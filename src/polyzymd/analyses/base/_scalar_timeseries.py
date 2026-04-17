"""Base class for analyses that emit one scalar per frame per run.

:class:`ScalarTimeSeriesAnalysis` consolidates the ~500 LOC of orchestration
boilerplate that rmsd, rg, sasa, and catalytic_triad would otherwise each
reimplement: equilibration parsing, trajectory loading, frame iteration,
per-replicate caching, autocorrelation-corrected SEM, and FDR across runs.
Plugin authors override exactly one method —
:meth:`ScalarTimeSeriesAnalysis.compute_scalar_per_frame` — and the
framework fills in the rest.

Design notes
------------
- **Multi-run is first-class.** The Settings carry ``runs: list[BaseRunSettings]``
  (possibly length 1). Single-scalar plugins pass a single default run;
  multi-run plugins like RMSD (CA vs backbone) declare one run per variant.
- **Outer run loop, inner frame loop.** This matches current rmsd/rg/sasa
  and keeps the hook signature simple. A future optimization could pack
  multiple runs into a single frame pass without changing the hook.
- **Per-replicate JSON embeds the per-frame arrays as ``list[float]``.**
  This is a deliberate simplification for Phase B2a — the design originally
  proposed an NPZ sidecar, but deferring that to the B3 plugin ports keeps
  the base API small and testable without a real MDAnalysis install. The
  NPZ optimization can be layered in later without breaking the hook
  contract (plugins may always override ``compute_replicate`` if they need
  custom persistence).
- **Autocorrelation handling** uses
  :func:`polyzymd.analyses.shared.autocorrelation.estimate_correlation_time`
  today; Phase B1 will replace this with pymbar while leaving the
  ``n_effective`` contract unchanged.
- **Cross-condition comparison** inherits the default :meth:`Analysis.compare`
  which calls :meth:`extract_metrics` — no per-plugin boilerplate required.
  FDR correction across runs is applied at that layer.
- **Plot is deferred.** The default :meth:`Analysis.plot` returns ``[]``.
  The first B3 port (likely catalytic_triad) will introduce the default
  plotter once it can be validated against real data.

See Also
--------
:class:`polyzymd.analyses.base.Analysis` — parent class and full lifecycle contract.
:class:`BaseAnalysisSettings`, :class:`BaseRunSettings` — Settings building blocks.
"""

from __future__ import annotations

import logging
from abc import abstractmethod
from typing import TYPE_CHECKING, Any, ClassVar, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator

from polyzymd.analyses.shared.autocorrelation import estimate_correlation_time
from polyzymd.analyses.shared.config_hash import compute_config_hash, settings_fingerprint
from polyzymd.analyses.shared.loader import (
    TrajectoryLoader,
    convert_time,
    parse_time_string,
    time_to_frame,
)
from polyzymd.analyses.shared.statistics import compute_sem

from ._abc import Analysis
from ._contexts import AggregateContext, ReplicateContext
from ._metrics import MetricValue
from ._mixins import JSONPersistenceMixin
from ._settings import BaseAnalysisSettings, BaseRunSettings

if TYPE_CHECKING:  # pragma: no cover - only for type checkers
    from MDAnalysis.core.groups import AtomGroup

logger = logging.getLogger("polyzymd.analyses")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


class ScalarTimeSeriesSettings(BaseAnalysisSettings):
    """Settings for any analysis that emits one scalar per frame per run.

    Plugin authors typically subclass this to replace ``runs``' default
    factory with a list of plugin-specific :class:`BaseRunSettings`
    subclasses.
    """

    runs: list[BaseRunSettings] = Field(default_factory=lambda: [BaseRunSettings(label="default")])
    """One or more named runs. Must be non-empty and have unique labels."""

    aggregation: Literal["mean", "median"] = "mean"
    """How to reduce the per-frame series into a per-replicate scalar."""

    comparison_test: Literal["welch", "t_test", "mann_whitney"] = "welch"
    """Cross-condition statistical test. Welch's t-test is default (robust
    to unequal variance between replicate sets)."""

    fdr_method: Literal["benjamini_hochberg", "none"] = "benjamini_hochberg"
    """Multiple-testing correction across ``runs``. ``'none'`` is for
    exploratory analysis only — publication should use BH."""

    plot_style: Literal["bar", "violin", "box", "strip"] = "bar"
    """Comparison plot type. Violin recommended when N_replicates >= 5."""

    plot_show_replicates: bool = True
    """Overlay individual replicate points on the comparison plot."""

    model_config = ConfigDict(extra="forbid")

    @field_validator("runs")
    @classmethod
    def _non_empty_unique_labels(cls, v: list[BaseRunSettings]) -> list[BaseRunSettings]:
        if not v:
            raise ValueError("ScalarTimeSeriesSettings.runs must be non-empty")
        labels = [r.label for r in v]
        if len(set(labels)) != len(labels):
            raise ValueError(f"run labels must be unique, got {labels}")
        return v


# ---------------------------------------------------------------------------
# Result models
# ---------------------------------------------------------------------------


class RunReplicateResult(BaseModel):
    """Per-replicate result for one named run.

    Attributes
    ----------
    run_label : str
        The run this result corresponds to (matches
        :attr:`BaseRunSettings.label`).
    per_frame_values : list[float]
        One scalar per (post-equilibration) frame. Embedded in JSON
        directly for Phase B2a — future optimization may move this to an
        NPZ sidecar.
    per_replicate_value : float
        The per-frame series reduced to a single scalar via
        :attr:`ScalarTimeSeriesSettings.aggregation`.
    equilibration_frames : int
        Number of frames discarded as equilibration (prefix of the
        original trajectory). Zero if the user supplied an explicit
        equilibration of ``"0ns"``.
    n_effective : float
        Autocorrelation-corrected effective sample size (``n_frames /
        statistical_inefficiency``). Phase B1 will replace the underlying
        estimator with pymbar without changing this field.
    """

    run_label: str
    per_frame_values: list[float]
    per_replicate_value: float
    equilibration_frames: int
    n_effective: float


class ScalarTimeSeriesReplicateResult(JSONPersistenceMixin, BaseModel):
    """Per-replicate result, one entry per configured run.

    Written to ``ctx.result_path`` by the default ``compute_replicate``
    implementation. Also holds ``config_hash`` and ``settings_fingerprint``
    so that :meth:`Analysis._check_cache` can validate cache identity.
    """

    replicate: int
    config_hash: str | None = None
    settings_fingerprint: str | None = None
    runs: list[RunReplicateResult]


class RunAggregatedResult(BaseModel):
    """Cross-replicate aggregate for one run."""

    run_label: str
    mean: float
    sem: float
    n_replicates: int
    per_replicate_means: list[float]
    per_replicate_n_effective: list[float]


class ScalarTimeSeriesAggregated(JSONPersistenceMixin, BaseModel):
    """Aggregated result — one :class:`RunAggregatedResult` per run label."""

    runs: dict[str, RunAggregatedResult]
    settings_fingerprint: str | None = None


# ---------------------------------------------------------------------------
# Base analysis class
# ---------------------------------------------------------------------------


class ScalarTimeSeriesAnalysis(Analysis):
    """Base class for analyses that emit one scalar per frame per run.

    Subclasses override exactly one method:
    :meth:`compute_scalar_per_frame`. The framework handles everything
    else — replicate + run iteration, trajectory loading, frame iteration,
    equilibration trimming, autocorrelation-corrected SEM, caching, and
    cross-condition comparison.

    Class Variables
    ---------------
    Settings : type[ScalarTimeSeriesSettings]
        Inherited default. Plugins override to expose plugin-specific
        ``runs`` defaults and added fields.
    ReplicateResultClass : type[ScalarTimeSeriesReplicateResult]
        Per-replicate cache model (used by :meth:`Analysis._check_cache`).
    AggregatedResultClass : type[ScalarTimeSeriesAggregated]
        Aggregate cache model (used by :meth:`Analysis._load_aggregated_result`).

    Minimal plugin example
    ----------------------
    ::

        from MDAnalysis.analysis import rms
        from polyzymd.analyses.base import (
            ScalarTimeSeriesAnalysis, ScalarTimeSeriesSettings,
            BaseRunSettings,
        )
        from pydantic import Field

        class RMSDRunSettings(BaseRunSettings):
            reference_frame: int = 0

        class RMSDSettings(ScalarTimeSeriesSettings):
            runs: list[RMSDRunSettings] = Field(
                default_factory=lambda: [
                    RMSDRunSettings(label="ca", selection="name CA"),
                    RMSDRunSettings(label="backbone", selection="backbone"),
                ]
            )

        class RMSDAnalysis(ScalarTimeSeriesAnalysis):
            name = "rmsd"
            Settings = RMSDSettings

            def compute_scalar_per_frame(self, atoms, frame_index, run):
                if frame_index == 0:
                    self._refs[run.label] = atoms.positions.copy()
                return rms.rmsd(atoms.positions, self._refs[run.label],
                                superposition=True)

    What is framework-owned (not plugin-overridable)
    ------------------------------------------------
    - Frame iteration loop (prevents double-iteration bugs)
    - TrajectoryLoader invocation
    - Autocorrelation / equilibration detection
    - Cache file naming
    - The comparison statistical framework (choice is a Settings field,
      not a method override)
    - FDR correction (Benjamini-Hochberg only)

    Plugins that need to override any of these must subclass
    :class:`Analysis` directly.
    """

    # --- Class-variable defaults (plugins override name; may override Settings) ---
    Settings: ClassVar[type] = ScalarTimeSeriesSettings
    ReplicateResultClass: ClassVar[type | None] = ScalarTimeSeriesReplicateResult
    AggregatedResultClass: ClassVar[type | None] = ScalarTimeSeriesAggregated

    # --- Internal runtime state (populated per compute_replicate) ---

    def __init__(self) -> None:
        # Per-run scratchpad that plugins may use (reset each compute_replicate).
        self._run_state: dict[str, Any] = {}

    # --- The one required hook ---

    @abstractmethod
    def compute_scalar_per_frame(
        self,
        atoms: "AtomGroup",
        frame_index: int,
        run: BaseRunSettings,
    ) -> float:
        """Compute the scalar quantity for the current frame of the current run.

        The trajectory is already positioned at ``frame_index`` when this
        is called. Do **not** call ``trajectory[i]`` or advance the
        iterator yourself — the template owns the frame loop.

        Parameters
        ----------
        atoms : MDAnalysis.AtomGroup
            The atom group selected via ``run.selection``, at the current
            frame's coordinates.
        frame_index : int
            Zero-indexed frame number within the (post-equilibration)
            trajectory slice.
        run : BaseRunSettings
            The run currently being computed. Use ``run.label`` to key
            any per-run state you cache on ``self._run_state``.

        Returns
        -------
        float
            One scalar value. ``NaN`` is permitted (filtered in aggregation).
        """

    # --- Optional hooks with noop defaults ---

    def setup_run(
        self,
        atoms: "AtomGroup",
        run: BaseRunSettings,
        ctx: ReplicateContext,
    ) -> None:
        """Called once per (replicate, run) before the frame loop.

        Override for one-time setup, e.g. compute a reference structure
        for RMSD before iterating frames. The default does nothing.
        """

    def customize_format(
        self,
        summary: ScalarTimeSeriesAggregated,
        ctx: Any,
    ) -> str | None:
        """Return extra CLI text to append to the default format, or None.

        The default returns ``None`` — the base :meth:`Analysis.format`
        output is used unchanged.
        """
        return None

    # --- Framework-owned: compute_replicate ---

    def compute_replicate(
        self,
        ctx: ReplicateContext,
        replicate: int,
    ) -> ScalarTimeSeriesReplicateResult:
        """Compute one scalar per frame per run for a single replicate.

        Lifecycle:

        1. Check cache (settings + config fingerprint validated)
        2. Load universe via :class:`TrajectoryLoader`
        3. Parse equilibration, compute start frame
        4. For each run: select atoms → call :meth:`setup_run` →
           iterate frames calling :meth:`compute_scalar_per_frame`
        5. Reduce per-frame series to per-replicate scalar
        6. Estimate autocorrelation-corrected effective sample size
        7. Save result to ``ctx.result_path``

        Plugins should not normally override this — see class docstring.
        """
        settings: ScalarTimeSeriesSettings = ctx.settings  # type: ignore[assignment]
        sim_config = ctx.sim_config

        # 1) cache check
        fp = settings_fingerprint(settings)
        cache_path = self._scalar_cache_path(ctx)
        cached = self._check_cache(
            ScalarTimeSeriesReplicateResult,
            cache_path,
            recompute=ctx.recompute,
            sim_config=sim_config,
            settings=settings,
        )
        if cached is not None:
            return cached

        # 2) load universe
        loader = TrajectoryLoader(sim_config)
        u = loader.load_universe(replicate, cache=False)
        timestep_ps = loader.get_timestep(replicate, unit="ps")

        # 3) resolve equilibration → start_frame
        eq_str = ctx.equilibration
        if eq_str in ("", "auto"):
            # Placeholder for pymbar auto-detection (Phase B1). For now,
            # default to zero equilibration when "auto" / empty.
            start_frame = 0
        else:
            eq_value, eq_unit = parse_time_string(eq_str)
            eq_ps = convert_time(eq_value, eq_unit, "ps")
            start_frame = time_to_frame(eq_ps, "ps", timestep_ps, "ps")

        n_frames_total = len(u.trajectory)
        n_frames_used = n_frames_total - start_frame
        if n_frames_used <= 0:
            raise ValueError(
                f"Equilibration '{eq_str}' removed all frames "
                f"(start_frame={start_frame}, n_frames_total={n_frames_total})."
            )

        # 4) reset per-run state scratchpad
        self._run_state = {}

        # 5) per-run frame loop
        run_results: list[RunReplicateResult] = []
        config_hash = compute_config_hash(sim_config)

        for run in settings.runs:
            atoms = u.select_atoms(run.selection)
            self.setup_run(atoms, run, ctx)

            per_frame = np.empty(n_frames_used, dtype=np.float64)
            for local_idx, global_idx in enumerate(range(start_frame, n_frames_total)):
                u.trajectory[global_idx]  # advance; updates atoms.positions
                per_frame[local_idx] = float(self.compute_scalar_per_frame(atoms, local_idx, run))

            # Reduce per-frame series to a per-replicate scalar
            finite = per_frame[np.isfinite(per_frame)]
            if finite.size == 0:
                per_rep_value = float("nan")
            elif settings.aggregation == "median":
                per_rep_value = float(np.median(finite))
            else:  # "mean"
                per_rep_value = float(np.mean(finite))

            # Autocorrelation-corrected effective N
            n_effective = self._estimate_n_effective(
                per_frame, timestep_ps, estimate_correlation_time
            )

            run_results.append(
                RunReplicateResult(
                    run_label=run.label,
                    per_frame_values=per_frame.tolist(),
                    per_replicate_value=per_rep_value,
                    equilibration_frames=start_frame,
                    n_effective=n_effective,
                )
            )

        # 6) build, save, return
        result = ScalarTimeSeriesReplicateResult(
            replicate=replicate,
            config_hash=config_hash,
            settings_fingerprint=fp,
            runs=run_results,
        )
        result.save(cache_path)
        logger.debug("%s: saved replicate %d result to %s", self.name, replicate, cache_path)
        return result

    # --- Framework-owned: aggregate ---

    def aggregate(
        self,
        ctx: AggregateContext,
        results: "list[ScalarTimeSeriesReplicateResult] | list[Any]",
    ) -> ScalarTimeSeriesAggregated:
        """Aggregate per-replicate scalars into per-run cross-replicate stats.

        Computes mean + SEM across replicates for each run. Replicates
        that produced NaN for a given run are dropped from that run's
        aggregate; if all replicates are NaN, the run yields ``mean=nan``
        with ``sem=0.0`` and ``n_replicates=0``.
        """
        if not results:
            raise ValueError(f"{self.name}: aggregate() called with no replicate results.")

        settings: ScalarTimeSeriesSettings = ctx.settings  # type: ignore[assignment]

        # Group per-run values across replicates
        per_run_means: dict[str, list[float]] = {r.label: [] for r in settings.runs}
        per_run_n_eff: dict[str, list[float]] = {r.label: [] for r in settings.runs}
        for rep_result in results:
            for run_result in rep_result.runs:
                if run_result.run_label not in per_run_means:
                    # Unknown run label in cached result — likely settings drift.
                    logger.warning(
                        "%s: replicate %d contains unexpected run '%s'; ignoring.",
                        self.name,
                        getattr(rep_result, "replicate", -1),
                        run_result.run_label,
                    )
                    continue
                per_run_means[run_result.run_label].append(run_result.per_replicate_value)
                per_run_n_eff[run_result.run_label].append(run_result.n_effective)

        # Reduce to per-run aggregated stats
        run_aggs: dict[str, RunAggregatedResult] = {}
        for run in settings.runs:
            means = per_run_means[run.label]
            n_effs = per_run_n_eff[run.label]
            finite_means = [m for m in means if np.isfinite(m)]
            if not finite_means:
                run_aggs[run.label] = RunAggregatedResult(
                    run_label=run.label,
                    mean=float("nan"),
                    sem=0.0,
                    n_replicates=0,
                    per_replicate_means=means,
                    per_replicate_n_effective=n_effs,
                )
                continue
            stat = compute_sem(finite_means)
            run_aggs[run.label] = RunAggregatedResult(
                run_label=run.label,
                mean=stat.mean,
                sem=stat.sem,
                n_replicates=stat.n_samples,
                per_replicate_means=means,
                per_replicate_n_effective=n_effs,
            )

        agg = ScalarTimeSeriesAggregated(
            runs=run_aggs,
            settings_fingerprint=settings_fingerprint(settings),
        )
        # Fallback to canonical aggregated result path if none was provided.
        path = ctx.result_path or self.aggregate_result_path(ctx.output_dir)
        agg.save(path)
        logger.debug("%s: saved aggregated result to %s", self.name, path)
        return agg

    # --- Default-compare wiring ---

    def extract_metrics(
        self,
        summary: ScalarTimeSeriesAggregated | dict[str, Any],
    ) -> dict[str, MetricValue]:
        """Return one :class:`MetricValue` per run for default comparison.

        The default :meth:`Analysis.compare` uses these to run per-run
        t-tests and (when ``fdr_method="benjamini_hochberg"``) BH
        correction across the full set of runs.

        Plugins using the default pipeline do not need to override this.
        """
        # Accept both typed model and json.loads() dict for flexibility.
        if isinstance(summary, ScalarTimeSeriesAggregated):
            runs_map = summary.runs
        else:
            runs_map = {
                k: RunAggregatedResult(**v) if isinstance(v, dict) else v
                for k, v in summary.get("runs", {}).items()
            }

        metrics: dict[str, MetricValue] = {}
        for label, run_agg in runs_map.items():
            metrics[label] = MetricValue(
                name=label,
                mean=run_agg.mean,
                sem=run_agg.sem,
                replicate_values=list(run_agg.per_replicate_means),
                higher_is_better=None,
            )
        return metrics

    # --- Helpers ---

    def _scalar_cache_path(self, ctx: ReplicateContext) -> "Any":
        """Return the per-replicate cache path.

        Uses ``ctx.result_path`` when provided by the framework; otherwise
        falls back to the canonical ``<output_dir>/result.json``.
        """
        return ctx.result_path or self.replicate_result_path(ctx.output_dir)

    @staticmethod
    def _estimate_n_effective(
        per_frame: np.ndarray,
        timestep_ps: float,
        estimator: Any,
    ) -> float:
        """Compute an autocorrelation-corrected effective sample size.

        Wraps :func:`estimate_correlation_time` and falls back to the
        raw frame count on failure (e.g. degenerate series, too few
        frames). Phase B1 will swap this for a pymbar call while
        preserving the ``float`` return contract.
        """
        n_frames = int(per_frame.shape[0])
        if n_frames < 4:
            # Autocorrelation estimation is ill-defined for very short series.
            return float(n_frames)
        finite = per_frame[np.isfinite(per_frame)]
        if finite.size < 4:
            return float(finite.size)
        try:
            result = estimator(
                finite,
                timestep=timestep_ps,
                timestep_unit="ps",
                method="integration",
            )
            return float(result.n_independent)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(
                "Autocorrelation estimation failed (%s); falling back to n_frames=%d",
                exc,
                n_frames,
            )
            return float(n_frames)
