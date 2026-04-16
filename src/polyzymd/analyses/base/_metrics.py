"""Scalar metric + statistical result models for the analysis framework.

These are the small Pydantic models used by the default scalar comparison
pipeline.  They are kept here (rather than in ``_results``) so that they
can be imported without pulling in the heavier
:class:`ComparisonResult` / :class:`BaseComparisonResult` machinery.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

# ---------------------------------------------------------------------------
# MetricValue — for the default scalar comparison pipeline
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MetricValue:
    """A single scalar metric extracted from a condition summary.

    Used by the default :meth:`Analysis.compare` implementation.  If
    your analysis overrides ``compare()`` entirely, you don't need this.

    Attributes
    ----------
    name : str
        Metric identifier (e.g. ``"mean_rmsf"``, ``"coverage"``).
    mean : float
        Mean value across replicates.
    sem : float
        Standard error of the mean.
    replicate_values : list[float]
        Per-replicate values (for t-tests / ANOVA).
    higher_is_better : bool | None
        If ``True``, higher values rank first. If ``False``, lower values rank
        first (e.g. RMSF). If ``None``, no universal quality direction is
        assumed and conditions are ranked by descending mean value for
        neutral display.
    direction_labels : tuple[str, str, str]
        ``(negative_label, unchanged_label, positive_label)`` for
        interpreting percent-change direction.  Defaults to
        ``("decreased", "unchanged", "increased")``.
    """

    name: str
    mean: float
    sem: float
    replicate_values: list[float]
    higher_is_better: bool | None = True
    direction_labels: tuple[str, str, str] = ("decreased", "unchanged", "increased")


class ConditionSummary(BaseModel):
    """Summary statistics for one condition in a scalar comparison.

    For simple scalar analyses (RMSF, catalytic_triad, secondary_structure),
    dynamic ``<metric>_mean``, ``<metric>_sem``, and
    ``<metric>_replicate_values`` fields are added via ``model_extra``.

    Attributes
    ----------
    label : str
        Condition display name.
    n_replicates : int
        Number of replicates included.
    """

    model_config = {"extra": "allow"}

    label: str
    n_replicates: int = 0


class PairwiseResult(BaseModel):
    """Statistical comparison between two conditions for one metric.

    Attributes
    ----------
    condition_a : str
        Label of first condition (typically control/reference).
    condition_b : str
        Label of second condition (typically treatment).
    metric : str
        Name of the metric being compared.
    t_statistic : float
        T-test statistic.
    p_value : float
        Two-tailed p-value.
    p_value_adjusted : float | None
        Multiplicity-corrected p-value.  For ``"ttest_bh"`` this is the
        Benjamini-Hochberg adjusted value; for ``"tukey_hsd"`` this
        mirrors the Tukey family-wise p-value (already corrected).
        ``None`` only for legacy payloads missing this field.
    posthoc_method : str
        Post-hoc method used to generate this pairwise p-value.
    cohens_d : float
        Effect size (Cohen's d).
    effect_size_interpretation : str
        ``"negligible"``, ``"small"``, ``"medium"``, or ``"large"``.
    direction : str
        Interpretation of change (e.g. ``"stabilizing"``).
    significant : bool
        Whether the comparison is significant. Uses adjusted p-value when
        available, otherwise raw p-value.
    percent_change : float
        Percent change from condition_a to condition_b.
    """

    model_config = ConfigDict(ser_json_inf_nan="strings")

    condition_a: str
    condition_b: str
    metric: str = "default"
    t_statistic: float
    p_value: float
    p_value_adjusted: float | None = None
    posthoc_method: str = "ttest_bh"
    cohens_d: float
    effect_size_interpretation: str
    direction: str
    significant: bool
    percent_change: float


class ANOVAResult(BaseModel):
    """One-way ANOVA result for one metric.

    Attributes
    ----------
    metric : str
        Name of the metric tested.
    f_statistic : float
        F-statistic from ANOVA.
    p_value : float
        P-value for the test.
    significant : bool
        Whether ``p_value`` is less than or equal to the configured
        significance threshold.
    """

    metric: str = "default"
    f_statistic: float
    p_value: float
    significant: bool
