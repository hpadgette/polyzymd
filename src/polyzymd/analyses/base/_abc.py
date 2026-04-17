"""The :class:`Analysis` abstract base class.

Every analysis plugin inherits from :class:`Analysis`. The framework discovers
subclasses automatically and owns replicate iteration, caching, dependency
ordering, and CLI wiring.

Plugin design philosophy: locality over DRY
-------------------------------------------

Analysis plugins are deliberately **self-contained**. The full lifecycle of a
single analysis — ``compute_replicate`` → ``aggregate`` → ``compare`` →
``plot`` — should live in one plugin package (``analyses/<name>/``) so that a
contributor can read, extend, or fork a plugin without chasing orchestration
glue through multiple shared modules.

This means we prefer **locality over DRY** for plugin lifecycle code. When
two plugins happen to have similar orchestration shapes (for example,
"iterate frames, build a universe, extract a metric"), we do **not** refactor
that into a shared base method unless one of the following holds:

1. The logic is **error-prone** (e.g. statistical correctness, cache
   identity, FDR correction, autocorrelation handling) — these belong in
   ``analyses/shared/`` where they can be tested once and reused.
2. The logic is **cross-plugin domain compute** (e.g.
   ``shared/binding_preference.py`` which is genuinely shared by contacts,
   BFE, and polymer_affinity).
3. The logic is **framework infrastructure** (e.g. cache validation,
   discovery, orchestration) — these belong in ``analyses/base/`` or
   ``analyses/orchestrator.py``.

Superficial duplication of loop structure, plot boilerplate, or
per-condition iteration is **accepted by design**. Pulling such patterns
into shared base methods makes plugins harder to read, harder to fork, and
harder to diverge when scientific requirements demand it.

When in doubt: ask whether the duplicated code is *about the science* or
*about the plumbing*. Plumbing (caching, hashing, FDR, SEM) is shared;
science (what this specific analysis measures and how it reports it) stays
in the plugin.
"""

from __future__ import annotations

import json
import logging
from abc import ABC
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from pydantic import BaseModel

from polyzymd.analyses.exceptions import PluginContractError

from ._contexts import (
    AggregateContext,
    BasePlotSettings,
    ComparisonContext,
    Condition,
    PlotContext,
    ReplicateContext,
    SlurmResourceHint,
)
from ._metrics import MetricValue

if TYPE_CHECKING:
    from polyzymd.config.schema import SimulationConfig

logger = logging.getLogger("polyzymd.analyses")


class Analysis(ABC):
    """Base class for all PolyzyMD analyses.

    Subclasses represent a complete analysis lifecycle: per-replicate
    computation, aggregation across replicates, cross-condition comparison,
    plotting, and CLI formatting.

    Class Variables
    ---------------
    name : str
        Unique identifier used in config files and CLI (e.g. ``"rmsf"``).
    Settings : type[BaseModel]
        Pydantic model for this analysis's settings.
    PlotSettingsModel : type[BasePlotSettings] | None
        Optional per-analysis plot settings model. When set, the
        comparison configuration loader parses ``plot_settings.<name>``
        using this model and provides default-constructed values on
        attribute access when omitted in YAML. Defaults to ``None``.
    AggregatedResultClass : type[BaseModel] | None
        Optional Pydantic model class for aggregated results.  When set,
        the default :meth:`_deserialize_result` uses this class's
        ``.load(path)`` method (if available) or
        ``.model_validate_json()`` to load aggregated results from disk.
        When ``None`` (the default), aggregated results are loaded as
        plain dicts via ``json.loads()``.

        Setting this class variable replaces the need to override
        :meth:`_deserialize_result` in most cases.

        Example::

            from polyzymd.analyses.rmsf._results import RMSFAggregatedResult

            class RMSFAnalysis(Analysis):
                name = "rmsf"
                AggregatedResultClass = RMSFAggregatedResult
                ...
    aliases : tuple[str, ...]
        Alternative CLI names (e.g. ``("triad",)`` for ``catalytic_triad``).
    dependencies : tuple[str, ...]
        Names of analyses that must run before this one (topological sort).
    min_replicates : int
        Minimum successful replicates required for aggregation.
    has_compute_stage : bool
        Whether the framework should run ``compute_replicate()``.
    has_aggregate_stage : bool
        Whether the framework should run ``aggregate()``.
    slurm_resource_hint : SlurmResourceHint | None
        Optional per-plugin SLURM resource defaults for HPC submission.
    settings_path_fields : tuple[str, ...]
        Settings field names that contain filesystem paths to resolve
        relative to ``comparison.yaml``.

    Examples
    --------
    **Simple plugin** using the default comparison pipeline (t-tests,
    ANOVA, ranking).  Implement ``extract_metrics()`` — the framework
    deserializes aggregated results automatically via ``json.loads()``::

        from polyzymd.analyses.base import (
            AggregateContext, Analysis, MetricValue, ReplicateContext,
        )
        from pydantic import BaseModel

        class RgAnalysis(Analysis):
            name = "rg"

            class Settings(BaseModel):
                selection: str = "protein and name CA"

            def compute_replicate(self, ctx, replicate):
                import MDAnalysis as mda
                import numpy as np
                # Use ctx.sim_config, ctx.settings — never load configs yourself
                ...
                return {"mean_rg": float(np.mean(rg_values)), "replicate": replicate}

            def aggregate(self, ctx, results):
                import numpy as np
                values = [r["mean_rg"] for r in results]
                return {"mean_rg": float(np.mean(values)),
                        "sem_rg": float(np.std(values, ddof=1) / np.sqrt(len(values))),
                        "replicate_values": values}

            def extract_metrics(self, summary):
                return {"mean_rg": MetricValue(
                    name="mean_rg", mean=summary["mean_rg"],
                    sem=summary["sem_rg"],
                    replicate_values=summary["replicate_values"],
                    higher_is_better=False,
                    direction_labels=("compacting", "unchanged", "expanding"),
                )}

    If your aggregated results use a typed Pydantic model, set
    ``AggregatedResultClass`` to have the framework deserialize into
    that model automatically instead of returning a plain dict::

        class MyAnalysis(Analysis):
            name = "my_analysis"
            AggregatedResultClass = MyAggregatedResult  # your Pydantic model
            ...  # framework auto-deserializes via .load() or model_validate_json()

    **Custom compare plugin** — override ``compare()`` entirely for
    multi-metric or entry-table analyses.  See ``analyses/contacts/``
    or ``analyses/distances/`` for full examples.

    See Also
    --------
    analyses.stats : ``default_scalar_comparison()``, ``format_scalar_comparison()``
    analyses.discovery : How the framework discovers plugins automatically.
    analyses.orchestrator : How the framework runs the lifecycle.
    contributor_guide/extending_analyses.md : Step-by-step contributor guide.
    """

    # --- Class variables (subclasses MUST set name and Settings) ---
    name: ClassVar[str]
    Settings: ClassVar[type]  # type[BaseModel]
    PlotSettingsModel: ClassVar[type[BasePlotSettings] | None] = None
    AggregatedResultClass: ClassVar[type | None] = None
    ReplicateResultClass: ClassVar[type | None] = None
    # UX-only hint for runtime messaging (warnings/HPC suggestions)
    # This does not change execution behavior
    execution_cost_hint: ClassVar[Literal["low", "medium", "high"]] = "medium"
    aliases: ClassVar[tuple[str, ...]] = ()
    dependencies: ClassVar[tuple[str, ...]] = ()
    min_replicates: ClassVar[int] = 2
    has_compute_stage: ClassVar[bool] = True
    has_aggregate_stage: ClassVar[bool] = True
    slurm_resource_hint: ClassVar[SlurmResourceHint | None] = None
    settings_path_fields: ClassVar[tuple[str, ...]] = ()

    # --- Scaffold YAML snippets (used by generate_comparison_template) ---
    # Plugin-provided YAML examples for the ``polyzymd new-project`` scaffold.
    # ``example_yaml`` renders inside ``plugins:`` (analysis settings).
    # ``example_plot_yaml`` renders inside ``plot_settings:`` (per-plugin
    # visualization controls). Both should be comment blocks (leading ``#``)
    # so the rendered scaffold is valid YAML with all plugins disabled by
    # default except the handful the user has been guided to enable.
    # Set to None to skip rendering for a given plugin.
    example_yaml: ClassVar[str | None] = None
    example_plot_yaml: ClassVar[str | None] = None

    # === Lifecycle methods ===

    def compute_replicate(
        self,
        ctx: ReplicateContext,
        replicate: int,
    ) -> Any:
        """Compute analysis for a single replicate.

        Parameters
        ----------
        ctx : ReplicateContext
            Framework-provided context (paths, config, settings).
        replicate : int
            1-indexed replicate number.

        Returns
        -------
        dict or BaseModel
            Per-replicate results.  Can be a plain dict (simplest) or a
            Pydantic ``BaseModel``.  The framework serializes both via
            ``save_result()`` — dicts are written as JSON, models use
            ``model_dump_json()``.

        Notes
        -----
        The orchestrator has a **fallback** that saves the return value
        to ``ctx.result_path`` only if the file doesn't already exist.
        Existing plugins save explicitly for custom per-replicate
        caching (e.g. ``rmsf_eq10ns.json``).  Simple plugins can skip
        manual saves and rely on the fallback.
        """
        if not type(self).has_compute_stage:
            return None
        raise NotImplementedError(
            f"{type(self).__name__} must implement compute_replicate() "
            "or set has_compute_stage = False."
        )

    def aggregate(
        self,
        ctx: AggregateContext,
        results: Sequence[Any],
    ) -> Any:
        """Aggregate results across replicates for one condition.

        Parameters
        ----------
        ctx : AggregateContext
            Framework-provided context (paths, replicates, settings).
        results : Sequence[dict | BaseModel]
            Per-replicate results from :meth:`compute_replicate`.
            Guaranteed to have at least ``min_replicates`` entries.

        Returns
        -------
        dict or BaseModel or None
            Aggregated result, or ``None`` if aggregation is not
            meaningful for this analysis.  Can be a plain dict or a
            Pydantic ``BaseModel``.

        Notes
        -----
        The orchestrator has a **fallback** that saves the return value
        to ``ctx.result_path`` only if the file doesn't already exist.
        Existing plugins save to ``ctx.result_path`` explicitly in
        ``aggregate()`` (see ``rmsf.py``, ``contacts.py``).  Simple
        plugins can skip manual saves and rely on the fallback.
        """
        if not type(self).has_aggregate_stage:
            return None
        raise NotImplementedError(
            f"{type(self).__name__} must implement aggregate() or set has_aggregate_stage = False."
        )

    # === Optional methods (have sensible defaults) ===

    def filter_conditions(
        self,
        conditions: list[Condition],
        settings: BaseModel | None = None,
    ) -> list[Condition]:
        """Filter conditions before comparison.

        Override to exclude conditions where this analysis is not applicable
        (e.g. exclude no-polymer conditions for contacts).

        The default implementation keeps all conditions.

        Parameters
        ----------
        conditions : list[Condition]
            All conditions from the comparison config.
        settings : BaseModel or None
            Resolved plugin settings from the comparison config.  The
            orchestrator passes the fully-resolved ``Settings`` instance so
            overrides can use user-customized values (e.g. polymer selection
            strings) instead of class-level defaults.

        Returns
        -------
        list[Condition]
            Conditions to include in analysis.
        """
        return list(conditions)

    def compare(self, ctx: ComparisonContext) -> BaseModel | None:
        """Compare results across conditions.

        The default implementation uses :meth:`extract_metrics` to build
        a scalar comparison with t-tests, ANOVA, and rankings, returning
        a :class:`ComparisonResult`.

        Override this entirely for multi-metric, per-pair, or entry-table
        comparisons that return a custom Pydantic model (e.g.
        ``ContactsComparisonResult``).  The only contract is that the
        returned object must have a ``.save(path)`` method.

        Parameters
        ----------
        ctx : ComparisonContext
            Framework-provided context (conditions, paths, settings).

        Returns
        -------
        ComparisonResult or BaseModel or None
            Comparison result, or ``None`` if comparison is not supported.
        """
        from polyzymd.analyses.stats import default_scalar_comparison

        # Load aggregated results — prefer in-memory from orchestrator,
        # fall back to disk if not available (e.g. standalone compare)
        metrics_by_condition: dict[str, dict[str, MetricValue]] = {}
        for cond in ctx.conditions:
            summary = ctx.aggregated_results.get(cond.label)
            if summary is None:
                agg_dir_parent = ctx.analysis_dirs.get(cond.label)
                if agg_dir_parent is None:
                    logger.warning(
                        "%s: no analysis directory for condition %r — skipping.",
                        self.name,
                        cond.label,
                    )
                    continue
                agg_dir = agg_dir_parent / "aggregated"
                summary = self._load_aggregated_result(agg_dir)
                if summary is None:
                    logger.warning(
                        "%s: missing aggregated result for condition %r — skipping.",
                        self.name,
                        cond.label,
                    )
                    continue

            extracted = self.extract_metrics(summary)
            if not isinstance(extracted, dict):
                raise PluginContractError(
                    f"Plugin '{self.name}' extract_metrics() must return dict[str, MetricValue] "
                    f"for condition '{cond.label}', got {type(extracted).__name__}"
                )
            for metric_key, metric_value in extracted.items():
                if not isinstance(metric_value, MetricValue):
                    raise PluginContractError(
                        f"Plugin '{self.name}' extract_metrics() returned invalid value for "
                        f"key '{metric_key}' in condition '{cond.label}': expected MetricValue, "
                        f"got {type(metric_value).__name__}"
                    )
            if not extracted:
                raise PluginContractError(
                    f"Plugin '{self.name}' extract_metrics() returned empty dict for "
                    f"condition '{cond.label}' — implement extract_metrics() or override compare()"
                )
            metrics_by_condition[cond.label] = extracted

        if not metrics_by_condition:
            logger.warning(f"{self.name}: no conditions have metrics — skipping comparison.")
            return None

        return default_scalar_comparison(
            analysis_name=self.name,
            project_name=ctx.name,
            metrics_by_condition=metrics_by_condition,
            control_label=ctx.effective_control,
            equilibration=ctx.equilibration,
            fdr_alpha=ctx.fdr_alpha,
            ttest_method=ctx.ttest_method,
            posthoc_method=ctx.posthoc_method,
        )

    def extract_metrics(self, summary: Any) -> dict[str, MetricValue]:
        """Extract scalar metrics from an aggregated result for comparison.

        Only called by the default :meth:`compare` implementation.  If
        you override ``compare()`` entirely, you do not need to implement
        this.

        The default ``compare()`` loads aggregated results via
        :meth:`_load_aggregated_result`, which uses
        ``AggregatedResultClass`` (if set) or falls back to
        ``json.loads()``.  You do **not** need to implement
        ``_deserialize_result()`` unless you need custom loading logic.

        Parameters
        ----------
        summary : dict or BaseModel
            Aggregated result (from :meth:`aggregate`).

        Returns
        -------
        dict[str, MetricValue]
            Mapping ``metric_name -> MetricValue``.  For single-metric
            analyses, return one entry.  For dual-metric (e.g. contacts),
            return two entries.
        """
        return {}

    def plot(self, ctx: PlotContext) -> list[Path]:
        """Generate comparison figures.

        Override to produce matplotlib/seaborn figures.  The default
        implementation produces no plots.

        Parameters
        ----------
        ctx : PlotContext
            Framework-provided context (conditions, paths, settings).

        Returns
        -------
        list[Path]
            Paths to generated figure files.
        """
        return []

    def format(self, result: Any, output_format: str = "text") -> str:
        """Format a comparison result for CLI display.

        Override to provide analysis-specific formatted output. The
        default implementation returns JSON when possible and otherwise
        falls back to ``str(result)``.

        Parameters
        ----------
        result : ComparisonResult or BaseModel
            The comparison result to format.
        output_format : str
            Output format: ``"text"``, ``"json"``, or ``"markdown"``.

        Returns
        -------
        str
            Formatted string ready for CLI display.
        """
        if output_format == "json":
            if hasattr(result, "model_dump_json"):
                return result.model_dump_json(indent=2)
            return json.dumps(result, indent=2, default=str)
        return str(result)

    # === Framework hooks (override only if you know what you're doing) ===

    def _load_aggregated_result(self, aggregated_dir: Path) -> Any:
        """Load the aggregated result from disk.

        The default implementation looks for ``result.json`` in
        *aggregated_dir* (via :meth:`aggregate_result_path`), falling
        back to the most recent ``*.json`` file.  Override if your
        result uses a non-standard storage format (e.g. NPZ sidecar).

        This method is useful in :meth:`plot` to load each condition's
        aggregated data::

            for cond in ctx.conditions:
                agg_dir = ctx.analysis_dirs[cond.label] / "aggregated"
                summary = self._load_aggregated_result(agg_dir)

        Parameters
        ----------
        aggregated_dir : Path
            Directory containing aggregated result files.

        Returns
        -------
        dict or BaseModel or None
            Loaded result, or ``None`` if no file found.
        """
        if not aggregated_dir.exists():
            return None
        canonical = self.aggregate_result_path(aggregated_dir)
        if canonical.exists():
            return self._deserialize_result(canonical)
        json_files = sorted(aggregated_dir.glob("*.json"), key=lambda p: p.stat().st_mtime)
        if not json_files:
            return None
        chosen = json_files[-1]
        logger.warning(
            "%s: canonical result.json not found in %s — falling back to %s "
            "(%d JSON file(s) present)",
            self.name,
            aggregated_dir,
            chosen.name,
            len(json_files),
        )
        return self._deserialize_result(chosen)

    def _deserialize_result(self, path: Path) -> Any:
        """Load a result from a JSON file.

        The default implementation uses :attr:`AggregatedResultClass` if
        set (trying ``.load(path)`` first, then
        ``.model_validate_json()``), and falls back to
        ``json.loads(path.read_text())`` for plain-dict results.

        Override only if your result needs non-standard deserialization
        (e.g. NPZ sidecars, custom migrations).

        Parameters
        ----------
        path : Path
            Path to JSON result file.

        Returns
        -------
        dict or BaseModel
            Deserialized result.
        """
        cls = type(self).AggregatedResultClass
        if cls is not None:
            # Prefer .load() (which handles file I/O), fall back to model_validate_json
            if hasattr(cls, "load"):
                return cls.load(path)
            if hasattr(cls, "model_validate_json"):
                return cls.model_validate_json(path.read_text())
        return json.loads(path.read_text())

    def _deserialize_replicate_result(self, path: Path) -> Any:
        """Load a single replicate result from disk.

        The default implementation uses :attr:`ReplicateResultClass` if set
        (trying ``.load(path)`` first, then ``.model_validate_json()``), and
        falls back to ``json.loads(path.read_text())`` for plain-dict results.

        Parameters
        ----------
        path : Path
            Path to JSON replicate result file.

        Returns
        -------
        dict or BaseModel
            Deserialized replicate result.
        """
        cls = type(self).ReplicateResultClass
        if cls is not None:
            if hasattr(cls, "load"):
                return cls.load(path)
            if hasattr(cls, "model_validate_json"):
                return cls.model_validate_json(path.read_text())
        return json.loads(path.read_text())

    def _load_replicate_result(self, run_dir: Path) -> Any | None:
        """Load replicate result from a run directory.

        Looks for ``result.json`` in the provided run directory and returns
        ``None`` when no result file exists.

        Parameters
        ----------
        run_dir : Path
            Replicate run directory (for example ``run_1``).

        Returns
        -------
        dict or BaseModel or None
            Deserialized replicate result, or ``None`` if no result file is
            present.
        """
        if not run_dir.exists():
            return None
        result_path = self.replicate_result_path(run_dir)
        if not result_path.exists():
            return None
        return self._deserialize_replicate_result(result_path)

    # === Utility methods (available to all subclasses) ===

    def _check_cache(
        self,
        result_cls: type,
        cache_path: Path,
        *,
        recompute: bool,
        sim_config: "SimulationConfig | None" = None,
        settings: BaseModel | None = None,
    ) -> Any | None:
        """Load a cached result from disk if valid, otherwise return ``None``.

        This consolidates the cache-checking pattern shared by plugins
        that save per-replicate results to a custom filename::

            result = self._check_cache(
                RMSFResult, result_file,
                recompute=ctx.recompute, sim_config=sim_config,
            )
            if result is not None:
                return result

        Parameters
        ----------
        result_cls : type
            Pydantic model class with a ``.load(path)`` class method.
        cache_path : Path
            Path to the cached JSON result file.
        recompute : bool
            If ``True``, skip the cache unconditionally.
        sim_config : SimulationConfig, optional
            If provided, :func:`validate_config_hash` is called on
            the loaded result's ``config_hash`` attribute.
        settings : BaseModel, optional
            If provided, cached settings identity is validated via
            :func:`validate_settings_fingerprint` using metadata when present
            and cache filename fallback otherwise.

        Returns
        -------
        BaseModel | None
            The loaded result on cache hit, or ``None`` on miss.
        """
        if recompute or not cache_path.exists():
            return None

        if not hasattr(result_cls, "load"):
            raise TypeError(
                f"_check_cache requires result_cls to have a .load() method, got {result_cls!r}."
            )

        logger.info("Loading cached %s result from %s", self.name, cache_path)
        result = result_cls.load(cache_path)

        if sim_config is not None and hasattr(result, "config_hash"):
            from polyzymd.analyses.shared.config_hash import validate_config_hash

            validate_config_hash(result.config_hash, sim_config)

        if settings is None:
            logger.warning(
                "%s._check_cache called without settings= for %s; "
                "settings-fingerprint validation is skipped. Plugins should pass "
                "settings=ctx.settings so that cache identity is verified.",
                self.name,
                cache_path,
            )

        if settings is not None:
            from polyzymd.analyses.shared.config_hash import (
                extract_settings_fingerprint_from_path,
                validate_settings_fingerprint,
            )

            stored_fingerprint = getattr(result, "settings_fingerprint", None)
            if stored_fingerprint is None:
                stored_fingerprint = getattr(result, "settings_fp", None)
            if stored_fingerprint is None:
                stored_fingerprint = extract_settings_fingerprint_from_path(cache_path)

            if not validate_settings_fingerprint(
                stored_fingerprint,
                settings,
                source=cache_path,
            ):
                return None

        return result

    @staticmethod
    def replicate_result_path(output_dir: Path) -> Path:
        """Return the canonical per-replicate cache path."""
        return output_dir / "result.json"

    @staticmethod
    def aggregate_result_path(output_dir: Path) -> Path:
        """Return the canonical aggregated cache path."""
        return output_dir / "result.json"

    @staticmethod
    def _format_replicate_range(replicates: Sequence[int]) -> str:
        """Format a replicate tuple as a compact string.

        Contiguous ranges are collapsed: ``(1,2,3)`` → ``"reps1-3"``.
        Non-contiguous: ``(1,3,5)`` → ``"reps1_3_5"``.

        Parameters
        ----------
        replicates : Sequence[int]
            Replicate numbers (need not be sorted).

        Returns
        -------
        str
            Compact replicate string, e.g. ``"reps1-5"`` or ``"reps1_3_5"``.
        """
        if not replicates:
            return "no_replicates"
        reps = sorted(set(replicates))
        if reps == list(range(reps[0], reps[-1] + 1)):
            return f"reps{reps[0]}-{reps[-1]}"
        return "reps" + "_".join(map(str, reps))

    @staticmethod
    def _build_plot_data(
        ctx: PlotContext,
        *,
        include_replicates: bool = False,
    ) -> tuple[dict[str, Any], list[str]]:
        """Build the ``data`` / ``labels`` dicts consumed by ``_plotters.py`` functions.

        Consolidates the 8-12 line boilerplate repeated in every ``plot()``
        method into a single call::

            data, labels = self._build_plot_data(ctx, include_replicates=True)
            if not labels:
                return []

        Parameters
        ----------
        ctx : PlotContext
            Framework-provided plot context.
        include_replicates : bool
            If ``True``, each condition entry gets a ``"replicates"`` key
            with the list of replicate numbers (needed by some plotters).

        Returns
        -------
        tuple[dict[str, Any], list[str]]
            ``(data, labels)`` ready to pass to plotter functions.
            ``data`` always includes a ``"__meta__"`` key with
            ``results_dir``, ``settings``, and ``control_label``.
        """
        data: dict[str, Any] = {}
        labels: list[str] = []

        for cond in ctx.conditions:
            label = cond.label
            if label == "__meta__":
                logger.warning("Condition label '__meta__' conflicts with reserved key — skipping.")
                continue
            analysis_dir = ctx.analysis_dirs.get(label)
            if analysis_dir is not None:
                entry: dict[str, Any] = {
                    "analysis_dir": analysis_dir,
                    "aggregated_dir": analysis_dir / "aggregated",
                }
                if include_replicates:
                    entry["replicates"] = list(cond.replicates)
                data[label] = entry
                labels.append(label)

        data["__meta__"] = {
            "results_dir": ctx.results_dir,
            "comparison_result_path": ctx.results_dir / "result.json",
            "comparison_dir": ctx.results_dir,
            "settings": ctx.settings,
            "control_label": ctx.control_label,
        }
        return data, labels

    def comparison_result_path(self, results_dir: Path) -> Path:
        """Return the canonical comparison cache path."""
        return results_dir / "result.json"

    def figures_output_dir(self, figures_root: Path) -> Path:
        """Return the analysis-specific figure directory."""
        return figures_root / self.name

    def save_result(self, result: Any, path: Path) -> Path:
        """Save a result object to disk using a common contract."""
        path.parent.mkdir(parents=True, exist_ok=True)
        if hasattr(result, "save"):
            return result.save(path)
        if hasattr(result, "model_dump_json"):
            path.write_text(result.model_dump_json(indent=2))
            return path
        path.write_text(json.dumps(result, indent=2))
        return path

    def resolve_output_dir(
        self,
        analysis_root: Path,
        condition_label: str,
    ) -> Path:
        """Build the analysis output directory for a condition.

        Parameters
        ----------
        analysis_root : Path
            Root analysis directory (e.g. ``comparison.yaml`` parent / ``analysis``).
        condition_label : str
            Condition label (will be sanitised for filesystem).

        Returns
        -------
        Path
            ``<analysis_root>/<sanitized_label>/<analysis_name>``
        """
        from polyzymd.analyses.shared.paths import sanitize_label

        return analysis_root / sanitize_label(condition_label) / self.name

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Validate that subclasses set required class variables."""
        super().__init_subclass__(**kwargs)
        if cls is Analysis:
            return
        if any(
            getattr(getattr(cls, name, None), "__isabstractmethod__", False) for name in dir(cls)
        ):
            return
        if not hasattr(cls, "name") or not isinstance(cls.name, str):
            raise TypeError(
                f"Analysis subclass {cls.__name__} must define 'name' as a ClassVar[str]."
            )
        if not hasattr(cls, "Settings"):
            raise TypeError(
                f"Analysis subclass {cls.__name__} must define 'Settings' as a ClassVar[type]."
            )
        # #2: Validate Settings is a BaseModel subclass
        settings_cls = cls.Settings
        if not (isinstance(settings_cls, type) and issubclass(settings_cls, BaseModel)):
            raise TypeError(
                f"Analysis subclass {cls.__name__}.Settings must be a "
                f"pydantic BaseModel subclass, got {settings_cls!r}."
            )
        if not cls.has_compute_stage and cls.has_aggregate_stage:
            raise TypeError(
                f"Analysis subclass {cls.__name__} cannot set has_aggregate_stage=True "
                "when has_compute_stage=False."
            )

    def __repr__(self) -> str:
        return f"<{type(self).__name__}(name={self.name!r})>"
