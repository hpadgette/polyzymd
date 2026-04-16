"""Context objects passed to Analysis lifecycle methods.

These dataclasses carry framework-provided state (paths, config, settings)
into :meth:`Analysis.compute_replicate`, :meth:`Analysis.aggregate`,
:meth:`Analysis.compare`, and :meth:`Analysis.plot`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

if TYPE_CHECKING:
    from polyzymd.config.comparison import ConditionConfig, PlotSettings
    from polyzymd.config.schema import SimulationConfig


class BasePlotSettings(BaseModel):
    """Base class for per-analysis plot settings.

    Each analysis plugin that supports plot customization should subclass
    this in its ``_plot_settings.py`` module and set
    ``PlotSettingsModel = MyPlotSettings`` on its ``Analysis`` subclass.

    The class is intentionally minimal — it exists only so the framework
    can enforce a common type for all per-analysis plot settings.
    """


class SlurmResourceHint(BaseModel):
    """Per-plugin SLURM resource hints for HPC submission.

    These values are used as default SLURM resources when users do not pass
    explicit resource flags on the CLI. Explicit CLI flags always take
    precedence over plugin hints.

    Parameters
    ----------
    mem : str | None
        Memory request string, for example ``"16G"``.
    time : str | None
        Walltime string, for example ``"04:00:00"``.
    cpus_per_task : int | None
        Number of CPUs per task.
    """

    mem: str | None = None
    time: str | None = None
    cpus_per_task: int | None = None


# ---------------------------------------------------------------------------
# Context objects — lightweight carriers for framework-provided data
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Condition:
    """A single simulation condition within a comparison.

    Mirrors the essential fields of ``ConditionConfig`` but decoupled
    from the comparison config module so analyses don't import it.

    Attributes
    ----------
    label : str
        Human-readable condition name (e.g. "100% SBMA").
    config_path : Path
        Path to this condition's ``config.yaml``.
    replicates : tuple[int, ...]
        1-indexed replicate numbers to process.
    sim_config : SimulationConfig
        Loaded simulation configuration.
    """

    label: str
    config_path: Path
    replicates: tuple[int, ...]
    sim_config: "SimulationConfig"

    @classmethod
    def from_condition_config(cls, cond: "ConditionConfig") -> "Condition":
        """Create from a ``ConditionConfig`` (lazy-loads SimulationConfig)."""
        from polyzymd.config.schema import SimulationConfig

        sim_config = SimulationConfig.from_yaml(cond.config)
        return cls(
            label=cond.label,
            config_path=Path(cond.config),
            replicates=tuple(cond.replicates),
            sim_config=sim_config,
        )


@dataclass(frozen=True)
class ReplicateContext:
    """Context passed to :meth:`Analysis.compute_replicate`.

    Provides everything needed to analyse a single replicate of a
    single condition.

    Attributes
    ----------
    condition : Condition
        The condition being analysed.
    replicate : int
        1-indexed replicate number.
    sim_config : SimulationConfig
        Already-loaded simulation configuration.
    output_dir : Path
        Where to write per-replicate results
        (``<analysis_root>/<condition_label>/<analysis_name>/run_<rep>``).
    equilibration : str
        Equilibration time string (e.g. ``"10ns"``).
    recompute : bool
        If ``True``, ignore cached results and recompute.
    settings : BaseModel
        Analysis-specific settings (the analysis's ``Settings`` class).
    result_path : Path | None
        Canonical cache path for the per-replicate result.  May be
        ``None`` if the plugin is invoked outside the normal orchestrator
        pipeline.
    """

    condition: Condition
    replicate: int
    sim_config: "SimulationConfig"
    output_dir: Path
    equilibration: str
    recompute: bool
    settings: BaseModel
    result_path: Path | None = None


@dataclass(frozen=True)
class AggregateContext:
    """Context passed to :meth:`Analysis.aggregate`.

    Attributes
    ----------
    condition : Condition
        The condition being aggregated.
    replicates : tuple[int, ...]
        Replicate numbers that were successfully computed.
    output_dir : Path
        Where to write the aggregated result
        (``<analysis_root>/<condition_label>/<analysis_name>/aggregated``).
    equilibration : str
        Equilibration time string.
    settings : BaseModel
        Analysis-specific settings.
    result_path : Path | None
        Canonical cache path for the aggregated result.  May be
        ``None`` if the plugin is invoked outside the normal orchestrator
        pipeline.
    """

    condition: Condition
    replicates: tuple[int, ...]
    output_dir: Path
    equilibration: str
    settings: BaseModel
    result_path: Path | None = None


@dataclass(frozen=True)
class ComparisonContext:
    """Context passed to :meth:`Analysis.compare`.

    Provides all conditions, their analysis directories, and the
    comparison-level configuration.

    Attributes
    ----------
    name : str
        Comparison project name (from ``comparison.yaml``).
    conditions : list[Condition]
        Conditions that passed ``filter_conditions()``.
    excluded_conditions : list[Condition]
        Conditions removed by ``filter_conditions()``.
    failed_conditions : list[Condition]
        Conditions that were valid but failed during compute/aggregate
        (e.g., insufficient replicates).  Empty by default.
    control_label : str | None
        Label of the control condition (``None`` if not specified or
        if the control was excluded).
    analysis_dirs : dict[str, Path]
        Mapping ``condition_label -> analysis_dir`` (contains ``run_N/``
        and ``aggregated/``).
    results_dir : Path
        Analysis-specific comparison directory.
    equilibration : str
        Equilibration time string.
    settings : BaseModel
        Analysis-specific settings.
    fdr_alpha : float
        Significance threshold for pairwise tests and ANOVA.  Used as
        the BH false-discovery-rate threshold when ``posthoc_method`` is
        ``"ttest_bh"`` and as the family-wise significance threshold
        when ``posthoc_method`` is ``"tukey_hsd"``.
    ttest_method : str
        Two-sample t-test method for default scalar pairwise tests.
        ``"student"`` uses equal variances and ``"welch"`` does not.
    posthoc_method : str
        Post-hoc testing method for default scalar pairwise tests.
        ``"ttest_bh"`` applies pairwise t-tests with BH correction and
        ``"tukey_hsd"`` applies Tukey HSD across all groups.
    recompute : bool
        Whether to force recomputation.
    result_path : Path | None
        Canonical cache path for the comparison result.
    aggregated_results : dict[str, Any]
        Mapping ``condition_label -> aggregated result`` for conditions
        that succeeded.  Plugins can use this instead of re-loading
        from disk.
    """

    name: str
    conditions: list[Condition]
    excluded_conditions: list[Condition]
    control_label: str | None
    analysis_dirs: dict[str, Path]
    results_dir: Path
    equilibration: str
    settings: BaseModel
    recompute: bool
    fdr_alpha: float = 0.05
    ttest_method: str = "student"
    posthoc_method: str = "ttest_bh"
    result_path: Path | None = None
    failed_conditions: list[Condition] = field(default_factory=list)
    aggregated_results: dict[str, Any] = field(default_factory=dict)

    @property
    def effective_control(self) -> str | None:
        """Return control label if the control was not excluded."""
        if self.control_label is None:
            return None
        labels = {c.label for c in self.conditions}
        return self.control_label if self.control_label in labels else None


def _default_plot_settings() -> "PlotSettings":
    """Lazy default factory for PlotContext.plot_settings."""
    from polyzymd.config.comparison import PlotSettings

    return PlotSettings()


@dataclass(frozen=True)
class PlotContext:
    """Context passed to :meth:`Analysis.plot`.

    Attributes
    ----------
    conditions : list[Condition]
        All conditions included in the comparison.
    analysis_dirs : dict[str, Path]
        Mapping ``condition_label -> analysis_dir``.
    results_dir : Path
        Where comparison result JSONs live.
    output_dir : Path
        Where to write figures.
    settings : BaseModel
        Analysis-specific settings.
    plot_settings : PlotSettings
        Global plot settings (theme, DPI, format, etc.).  The framework
        guarantees this is never ``None`` — a ``PlotSettings()`` default is
        provided when the comparison config has no ``plot_settings:``
        section.  Plugins can access this directly without ``None`` guards.
    comparison_path : Path | None
        Canonical comparison result path for this analysis.
    control_label : str | None
        Label of the control condition, or ``None`` if not specified /
        excluded.  Mirrors ``ComparisonContext.control_label``.
    equilibration : str
        Equilibration time string used for equilibration-aware cache
        filenames in plot helpers.

    Notes
    -----
    ``PlotContext`` does **not** carry pre-loaded aggregated results.
    Use :meth:`Analysis._build_plot_data` to collect per-condition paths,
    then :meth:`Analysis._load_aggregated_result` to load each result::

        def plot(self, ctx: PlotContext) -> list[Path]:
            data, labels = self._build_plot_data(ctx)
            for label in labels:
                agg_dir = data[label]["aggregated_dir"]
                summary = self._load_aggregated_result(agg_dir)
                # ... plot data from summary ...
    """

    conditions: list[Condition]
    analysis_dirs: dict[str, Path]
    results_dir: Path
    output_dir: Path
    settings: BaseModel
    plot_settings: "PlotSettings" = field(default_factory=_default_plot_settings)
    comparison_path: Path | None = None
    control_label: str | None = None
    equilibration: str = "0ns"

    def __post_init__(self) -> None:
        """Ensure plot settings is always materialized for plugins."""
        from polyzymd.config.comparison import PlotSettings

        if self.plot_settings is None:  # type: ignore[comparison-overlap]
            object.__setattr__(self, "plot_settings", PlotSettings())
            return
        if not isinstance(self.plot_settings, PlotSettings):
            raise TypeError(
                "plot_settings must be a PlotSettings instance or None, "
                f"got {type(self.plot_settings).__name__}"
            )
