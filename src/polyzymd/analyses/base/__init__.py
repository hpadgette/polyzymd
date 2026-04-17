"""Base class and context objects for the PolyzyMD analysis plugin system.

Every analysis in PolyzyMD — RMSF, contacts, distances, etc. — is a single
class that inherits from :class:`Analysis`.  The framework discovers these
classes automatically (no registry edits) and owns replicate iteration,
caching, dependency ordering, and CLI wiring.

How to Add a New Analysis
-------------------------
1. Create ``src/polyzymd/analyses/<name>/`` as a sub-package.
2. Define a ``Settings`` model (Pydantic v2 ``BaseModel``) as a class attribute.
3. Subclass :class:`Analysis` and implement the required methods.
4. Done — the framework discovers it via ``pkgutil``.

Required methods::

    compute_replicate(ctx, replicate) -> dict | BaseModel
    aggregate(ctx, results)           -> dict | BaseModel | None

Optional overrides (sensible defaults provided)::

    filter_conditions(conditions)     -> list[Condition]
    compare(ctx)                      -> ComparisonResult | BaseModel | None
    plot(ctx)                         -> list[Path]
    format(result, output_format)     -> str
    extract_metrics(summary)          -> dict[str, MetricValue]

Notes
-----
The orchestrator auto-saves results returned by ``compute_replicate()``
and ``aggregate()`` to disk.  Simple plugins can rely on this fallback.
Plugins that need equilibration-aware caching or custom filenames should
save explicitly (see ``rmsf/`` for the pattern).

**Package Layout**

This package is split into private submodules for maintainability:

- ``_mixins``   — :class:`JSONPersistenceMixin` for Pydantic JSON I/O.
- ``_contexts`` — Dataclass context objects (:class:`Condition`,
  :class:`ReplicateContext`, :class:`AggregateContext`,
  :class:`ComparisonContext`, :class:`PlotContext`,
  :class:`BasePlotSettings`, :class:`SlurmResourceHint`).
- ``_metrics``  — :class:`MetricValue`, :class:`ConditionSummary`,
  :class:`PairwiseResult`, :class:`ANOVAResult`.
- ``_results``  — :class:`ComparisonResult`, :class:`BaseConditionSummary`,
  :class:`BaseComparisonResult` and their type variables.
- ``_abc``      — :class:`Analysis` abstract base class.
- ``_settings`` — :class:`BaseAnalysisSettings`, :class:`BaseRunSettings`
  building blocks for plugin Settings models.
- ``_scalar_timeseries`` — :class:`ScalarTimeSeriesAnalysis` template for
  analyses that emit one scalar per frame per run (rmsd, rg, sasa, ...).

All public names are re-exported here so existing imports
(``from polyzymd.analyses.base import X``) continue to work unchanged.

See Also
--------
analyses.stats : Shared statistical utility functions.
analyses.discovery : Automatic plugin discovery.
analyses.orchestrator : Framework engine for running analyses.
"""

from __future__ import annotations

from ._abc import Analysis
from ._contexts import (
    AggregateContext,
    BasePlotSettings,
    ComparisonContext,
    Condition,
    PlotContext,
    ReplicateContext,
    SlurmResourceHint,
)
from ._metrics import (
    ANOVAResult,
    ConditionSummary,
    MetricValue,
    PairwiseResult,
)
from ._mixins import JSONPersistenceMixin
from ._results import (
    BaseComparisonResult,
    BaseConditionSummary,
    ComparisonResult,
    TConditionSummary,
    TPairwiseResult,
)
from ._scalar_timeseries import (
    RunAggregatedResult,
    RunReplicateResult,
    ScalarTimeSeriesAggregated,
    ScalarTimeSeriesAnalysis,
    ScalarTimeSeriesReplicateResult,
    ScalarTimeSeriesSettings,
)
from ._settings import BaseAnalysisSettings, BaseRunSettings

__all__ = [
    "ANOVAResult",
    "AggregateContext",
    "Analysis",
    "BaseAnalysisSettings",
    "BaseComparisonResult",
    "BaseConditionSummary",
    "BasePlotSettings",
    "BaseRunSettings",
    "ComparisonContext",
    "ComparisonResult",
    "Condition",
    "ConditionSummary",
    "JSONPersistenceMixin",
    "MetricValue",
    "PairwiseResult",
    "PlotContext",
    "ReplicateContext",
    "RunAggregatedResult",
    "RunReplicateResult",
    "ScalarTimeSeriesAggregated",
    "ScalarTimeSeriesAnalysis",
    "ScalarTimeSeriesReplicateResult",
    "ScalarTimeSeriesSettings",
    "SlurmResourceHint",
    "TConditionSummary",
    "TPairwiseResult",
]
