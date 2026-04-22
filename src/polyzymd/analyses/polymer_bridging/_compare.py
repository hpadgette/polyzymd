"""Comparison helpers for polymer-bridging analysis."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from polyzymd.analyses.base import (
    ANOVAResult,
    ComparisonResult,
    ConditionSummary,
    MetricValue,
    PairwiseResult,
)
from polyzymd.analyses.stats import anova_test, pairwise_comparisons

logger = logging.getLogger(__name__)


def get_summary_probs(summary: Any, field_name: str) -> dict[str, float]:
    """Return a flat probability mapping from summary payload."""
    if summary is None:
        return {}
    if isinstance(summary, dict):
        return dict(summary.get(field_name, {}))
    return dict(getattr(summary, field_name, {}))


def get_nested_summary(summary: Any, field_name: str) -> dict[str, dict[str, float]]:
    """Return a nested probability mapping from summary payload."""
    if summary is None:
        return {}
    if isinstance(summary, dict):
        return dict(summary.get(field_name, {}))
    return dict(getattr(summary, field_name, {}))


def filter_comparison_result(result: ComparisonResult, metric_key: str) -> ComparisonResult | None:
    """Return one-metric subset of a generic comparison result."""
    conditions: list[ConditionSummary] = []
    for cond in result.conditions:
        payload = cond.model_dump()
        mean_key = f"{metric_key}_mean"
        sem_key = f"{metric_key}_sem"
        repl_key = f"{metric_key}_replicate_values"
        if mean_key not in payload:
            continue
        cond_summary = ConditionSummary(
            label=payload["label"],
            n_replicates=payload.get("n_replicates", 0),
            **{
                mean_key: payload.get(mean_key, 0.0),
                sem_key: payload.get(sem_key, 0.0),
                repl_key: payload.get(repl_key, []),
            },
        )
        conditions.append(cond_summary)

    if not conditions:
        return None

    pairwise = [p for p in result.pairwise_comparisons if p.metric == metric_key]
    anova = [a for a in (result.anova or []) if a.metric == metric_key]
    ranking = (result.rankings_by_metric or {}).get(metric_key, []) or result.ranking
    return ComparisonResult(
        analysis_type=result.analysis_type,
        name=result.name,
        control_label=result.control_label,
        conditions=conditions,
        pairwise_comparisons=pairwise,
        anova=anova or None,
        ranking=ranking,
        rankings_by_metric=None,
        equilibration_time=result.equilibration_time,
        created_at=result.created_at,
        polyzymd_version=result.polyzymd_version,
    )


def safe_pairwise_comparisons(
    metrics_by_condition: dict[str, MetricValue],
    control_label: str | None,
    *,
    ttest_method: str = "student",
    posthoc_method: str = "ttest_bh",
    fdr_alpha: float = 0.05,
) -> list[PairwiseResult]:
    """Run pairwise tests and sanitize non-finite statistic outputs."""
    results = pairwise_comparisons(
        metrics_by_condition,
        control_label,
        ttest_method=ttest_method,
        posthoc_method=posthoc_method,
        fdr_alpha=fdr_alpha,
    )

    for result in results:
        has_nan = (
            not np.isfinite(result.t_statistic)
            or not np.isfinite(result.p_value)
            or not np.isfinite(result.cohens_d)
        )
        if has_nan:
            logger.debug(
                "Non-finite statistics for %s vs %s (%s); marking as not testable "
                "(likely zero-variance replicates)",
                result.condition_a,
                result.condition_b,
                result.metric,
            )
            result.t_statistic = 0.0
            result.p_value = 1.0
            result.cohens_d = 0.0
            result.significant = False
            result.direction = "not_testable"
            result.effect_size_interpretation = "not_testable"
        if result.p_value_adjusted is not None and not np.isfinite(result.p_value_adjusted):
            result.p_value_adjusted = result.p_value

    return results


def safe_anova(
    metrics_by_condition: dict[str, MetricValue],
    metric_name: str,
    *,
    alpha: float,
) -> ANOVAResult | None:
    """Run ANOVA and sanitize non-finite statistic outputs."""
    result = anova_test(metrics_by_condition, metric_name=metric_name, alpha=alpha)
    if result is None:
        return None

    has_nan = not np.isfinite(result.f_statistic) or not np.isfinite(result.p_value)
    if has_nan:
        logger.debug(
            "Non-finite ANOVA statistics for metric '%s'; marking as not testable "
            "(likely zero-variance replicates)",
            metric_name,
        )
        result.f_statistic = 0.0
        result.p_value = 1.0
        result.significant = False
    return result
