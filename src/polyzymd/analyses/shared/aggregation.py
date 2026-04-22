"""Shared aggregation utilities for multi-replicate analysis.

This module provides per-pair statistical aggregation helpers used by
distance-oriented plugins.

Functions
---------
aggregate_distance_pair_stats
    Aggregate per-pair statistics across replicate results.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from polyzymd.analyses.shared.statistics import StatResult, compute_sem


@dataclass
class PairAggregatedStats:
    """Aggregated statistics for a single distance pair.

    Attributes
    ----------
    mean_stats : StatResult
        Mean distance across replicates (mean ± SEM).
    median_stats : StatResult
        Median distance across replicates (mean of medians ± SEM).
    fraction_stats : StatResult or None
        Fraction below threshold (mean ± SEM), None if unavailable.
    kde_peak_stats : StatResult or None
        KDE peak distance (mean ± SEM), None if unavailable.
    per_rep_means : list[float]
        Per-replicate mean distances.
    per_rep_stds : list[float]
        Per-replicate standard deviations.
    per_rep_medians : list[float]
        Per-replicate median distances.
    per_rep_fractions : list[float]
        Per-replicate fractions below threshold (empty if unavailable).
    per_rep_kde_peaks : list[float]
        Per-replicate KDE peak distances (empty if unavailable).
    """

    mean_stats: StatResult
    median_stats: StatResult
    fraction_stats: StatResult | None
    kde_peak_stats: StatResult | None
    per_rep_means: list[float]
    per_rep_stds: list[float]
    per_rep_medians: list[float]
    per_rep_fractions: list[float]
    per_rep_kde_peaks: list[float]


def aggregate_distance_pair_stats(
    individual_results: Sequence[Any],
    pair_idx: int,
) -> PairAggregatedStats:
    """Aggregate per-pair distance statistics across replicate results.

    Collects mean, std, median, fraction_below_threshold, and kde_peak
    from each replicate's ``pair_results[pair_idx]`` and computes
    cross-replicate mean ± SEM for each.

    Parameters
    ----------
    individual_results : sequence
        List of per-replicate result objects. Each must have a
        ``pair_results`` attribute that is indexable by ``pair_idx``,
        and each pair result must have ``mean_distance``, ``std_distance``,
        ``median_distance``, and optionally ``fraction_below_threshold``
        and ``kde_peak`` attributes.
    pair_idx : int
        Index of the pair to aggregate.

    Returns
    -------
    PairAggregatedStats
        Aggregated statistics for this pair.
    """
    per_rep_means: list[float] = []
    per_rep_stds: list[float] = []
    per_rep_medians: list[float] = []
    per_rep_fractions: list[float] = []
    per_rep_kde_peaks: list[float] = []

    for result in individual_results:
        pr = result.pair_results[pair_idx]
        per_rep_means.append(pr.mean_distance)
        per_rep_stds.append(pr.std_distance)
        per_rep_medians.append(pr.median_distance)
        if pr.fraction_below_threshold is not None:
            per_rep_fractions.append(pr.fraction_below_threshold)
        if pr.kde_peak is not None:
            per_rep_kde_peaks.append(pr.kde_peak)

    mean_stats = compute_sem(per_rep_means)
    median_stats = compute_sem(per_rep_medians)

    fraction_stats = compute_sem(per_rep_fractions) if per_rep_fractions else None
    kde_peak_stats = compute_sem(per_rep_kde_peaks) if per_rep_kde_peaks else None

    return PairAggregatedStats(
        mean_stats=mean_stats,
        median_stats=median_stats,
        fraction_stats=fraction_stats,
        kde_peak_stats=kde_peak_stats,
        per_rep_means=per_rep_means,
        per_rep_stds=per_rep_stds,
        per_rep_medians=per_rep_medians,
        per_rep_fractions=per_rep_fractions,
        per_rep_kde_peaks=per_rep_kde_peaks,
    )
