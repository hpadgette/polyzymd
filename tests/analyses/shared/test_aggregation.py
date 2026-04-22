"""Tests for shared aggregation utilities."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from polyzymd.analyses.shared.aggregation import aggregate_distance_pair_stats


def test_aggregate_distance_pair_stats_with_fraction_and_kde() -> None:
    """Aggregate per-pair stats should include optional fraction and KDE fields."""
    individual_results = [
        SimpleNamespace(
            pair_results=[
                SimpleNamespace(
                    mean_distance=5.0,
                    std_distance=0.5,
                    median_distance=4.8,
                    fraction_below_threshold=0.2,
                    kde_peak=4.7,
                )
            ]
        ),
        SimpleNamespace(
            pair_results=[
                SimpleNamespace(
                    mean_distance=6.0,
                    std_distance=0.6,
                    median_distance=5.8,
                    fraction_below_threshold=0.4,
                    kde_peak=5.7,
                )
            ]
        ),
    ]

    aggregated = aggregate_distance_pair_stats(individual_results, pair_idx=0)

    assert aggregated.mean_stats.mean == pytest.approx(5.5)
    assert aggregated.median_stats.mean == pytest.approx(5.3)
    assert aggregated.fraction_stats is not None
    assert aggregated.fraction_stats.mean == pytest.approx(0.3)
    assert aggregated.kde_peak_stats is not None
    assert aggregated.kde_peak_stats.mean == pytest.approx(5.2)
    assert aggregated.per_rep_means == [5.0, 6.0]
    assert aggregated.per_rep_stds == [0.5, 0.6]
    assert aggregated.per_rep_medians == [4.8, 5.8]
    assert aggregated.per_rep_fractions == [0.2, 0.4]
    assert aggregated.per_rep_kde_peaks == [4.7, 5.7]


def test_aggregate_distance_pair_stats_without_fraction_or_kde() -> None:
    """Aggregate per-pair stats should set optional outputs to None when absent."""
    individual_results = [
        SimpleNamespace(
            pair_results=[
                SimpleNamespace(
                    mean_distance=5.0,
                    std_distance=0.5,
                    median_distance=4.8,
                    fraction_below_threshold=None,
                    kde_peak=None,
                )
            ]
        ),
        SimpleNamespace(
            pair_results=[
                SimpleNamespace(
                    mean_distance=6.0,
                    std_distance=0.6,
                    median_distance=5.8,
                    fraction_below_threshold=None,
                    kde_peak=None,
                )
            ]
        ),
    ]

    aggregated = aggregate_distance_pair_stats(individual_results, pair_idx=0)

    assert aggregated.mean_stats.mean == pytest.approx(5.5)
    assert aggregated.median_stats.mean == pytest.approx(5.3)
    assert aggregated.fraction_stats is None
    assert aggregated.kde_peak_stats is None
    assert aggregated.per_rep_fractions == []
    assert aggregated.per_rep_kde_peaks == []
