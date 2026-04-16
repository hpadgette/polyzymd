"""Comparison result containers for the analysis framework.

Contains both the universal :class:`ComparisonResult` (used by the default
scalar comparison pipeline) and the abstract :class:`BaseComparisonResult`
with its companion :class:`BaseConditionSummary` for plugins that need
custom typed comparison outputs.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import ClassVar, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from ._metrics import ANOVAResult, ConditionSummary, PairwiseResult
from ._mixins import JSONPersistenceMixin


class ComparisonResult(JSONPersistenceMixin, BaseModel):
    """Serializable result of a cross-condition comparison.

    This is the **universal** comparison output model.  The default
    :meth:`Analysis.compare` returns an instance of this class.  Complex
    analyses (contacts, distances, exposure, BFE, polymer_affinity) may
    return their own typed Pydantic models — as long as those models have
    a ``.save()`` method, the framework handles them identically.

    The CLI calls ``result.save(path)`` and ``analysis.format(result)``
    for every comparison, so all result objects must support these two
    operations.

    Attributes
    ----------
    analysis_type : str
        Analysis identifier (e.g. ``"rmsf"``).
    name : str
        Comparison project name.
    control_label : str | None
        Control condition label.
    fdr_alpha : float | None
        Significance threshold for pairwise tests and ANOVA.  Used as
        the BH false-discovery-rate threshold (``"ttest_bh"``) or the
        Tukey family-wise threshold (``"tukey_hsd"``).
        ``None`` when unknown (legacy payloads).
    ttest_method : str
        Two-sample t-test method used for pairwise tests.
    posthoc_method : str
        Post-hoc testing method used for pairwise tests.
    conditions : list[ConditionSummary]
        Per-condition summary statistics.
    pairwise_comparisons : list[PairwiseResult]
        Pairwise statistical tests.
    anova : list[ANOVAResult] | None
        ANOVA results (``None`` if < 3 conditions).
    ranking : list[str]
        Condition labels ranked by primary metric (best first).
    rankings_by_metric : dict[str, list[str]] | None
        Per-metric rankings for multi-metric analyses.
    equilibration_time : str
        Equilibration time used.
    created_at : str
        ISO 8601 timestamp.
    polyzymd_version : str
        PolyzyMD version string.
    """

    model_config = ConfigDict(ser_json_inf_nan="strings")

    analysis_type: str
    name: str
    control_label: str | None = None
    fdr_alpha: float | None = None
    ttest_method: str = "student"
    posthoc_method: str = "ttest_bh"
    conditions: list[ConditionSummary] = Field(default_factory=list)
    pairwise_comparisons: list[PairwiseResult] = Field(default_factory=list)
    anova: list[ANOVAResult] | None = None
    ranking: list[str] = Field(default_factory=list)
    rankings_by_metric: dict[str, list[str]] | None = None
    equilibration_time: str = "0ns"
    created_at: str = ""
    polyzymd_version: str = ""


class BaseConditionSummary(BaseModel, ABC):
    """Abstract base class for condition-level custom comparison summaries.

    Attributes
    ----------
    label : str
        Display name for this condition
    config_path : str
        Path to the simulation config file
    n_replicates : int
        Number of replicates included
    replicate_values : list[float]
        Per-replicate values of the primary metric
    """

    label: str
    config_path: str
    n_replicates: int
    replicate_values: list[float]

    @property
    @abstractmethod
    def primary_metric_value(self) -> float:
        """Return the primary metric value for ranking and comparison."""

    @property
    @abstractmethod
    def primary_metric_sem(self) -> float:
        """Return the SEM of the primary metric."""


TConditionSummary = TypeVar("TConditionSummary", bound=BaseConditionSummary)
TPairwiseResult = TypeVar("TPairwiseResult", bound=PairwiseResult)


class BaseComparisonResult(
    JSONPersistenceMixin, BaseModel, ABC, Generic[TConditionSummary, TPairwiseResult]
):
    """Abstract base class for custom plugin comparison results.

    Attributes
    ----------
    metric : str
        The primary metric being compared
    name : str
        Name of the comparison project
    control_label : str | None
        Label of the control condition
    conditions : list[TConditionSummary]
        Condition summaries
    pairwise_comparisons : list[TPairwiseResult]
        Pairwise statistical comparisons
    anova : ANOVAResult | list[ANOVAResult] | None
        ANOVA result(s)
    ranking : list[str]
        Condition labels ranked by primary metric
    equilibration_time : str
        Equilibration time used
    created_at : datetime
        Timestamp for result generation
    polyzymd_version : str
        PolyzyMD version used
    """

    model_config = ConfigDict(ser_json_inf_nan="strings")

    comparison_type: ClassVar[str] = "base"

    metric: str
    name: str
    control_label: str | None = None
    conditions: list[TConditionSummary]
    pairwise_comparisons: list[TPairwiseResult]
    anova: ANOVAResult | list[ANOVAResult] | None = None
    ranking: list[str]
    equilibration_time: str
    created_at: datetime
    polyzymd_version: str

    def get_condition(self, label: str) -> TConditionSummary:
        """Get a condition by label.

        Parameters
        ----------
        label : str
            Condition label

        Returns
        -------
        TConditionSummary
            The matching condition summary

        Raises
        ------
        KeyError
            If condition not found
        """
        for condition in self.conditions:
            if condition.label == label:
                return condition
        raise KeyError(f"Condition '{label}' not found")

    def get_comparison(self, label: str | tuple[str, str]) -> TPairwiseResult | None:
        """Get a pairwise comparison by condition pair.

        Parameters
        ----------
        label : str | tuple[str, str]
            Comparison key.

            - ``(condition_a, condition_b)`` performs an exact pair lookup
            - ``condition_b`` performs legacy lookup by treatment label only

        Returns
        -------
        TPairwiseResult | None
            The comparison, or None if not found

        Notes
        -----
        Legacy lookup by ``condition_b`` can be ambiguous for all-vs-all
        comparisons. Prefer tuple lookup for unambiguous retrieval.
        """
        if isinstance(label, tuple):
            condition_a, condition_b = label
            for comparison in self.pairwise_comparisons:
                if comparison.condition_a == condition_a and comparison.condition_b == condition_b:
                    return comparison
            # Backward-compat fallback: try condition_b-only lookup
            legacy_label = condition_b
        else:
            legacy_label = label

        matches = [
            comparison
            for comparison in self.pairwise_comparisons
            if comparison.condition_b == legacy_label
        ]
        if not matches:
            return None
        if len(matches) > 1:
            raise ValueError(
                f"Ambiguous legacy comparison lookup for label '{legacy_label}': "
                f"found {len(matches)} matches; use tuple lookup (condition_a, condition_b)."
            )
        return matches[0]
