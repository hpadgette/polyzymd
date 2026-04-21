"""Tests for scalar_series_ops pure helper utilities."""

from __future__ import annotations

import math

import pytest

from polyzymd.analyses.shared.scalar_series import ScalarTimeSeries
from polyzymd.analyses.shared.scalar_series_ops import (
    ScalarSeriesSummary,
    aggregate_scalar_summaries,
    series_n_effective,
    series_statistical_inefficiency,
    summarize_scalar_series,
)


def test_series_statistical_inefficiency_constant_series_finite() -> None:
    """Statistical inefficiency should be finite for constant finite series."""
    series = ScalarTimeSeries.from_values(values=[1.0] * 20, start_frame=0, timestep_ps=1.0)
    g = series_statistical_inefficiency(series)
    assert g is not None
    assert math.isfinite(g)


def test_series_statistical_inefficiency_uses_finite_slice() -> None:
    """NaNs in series should be ignored for inefficiency estimation."""
    series = ScalarTimeSeries.from_values(
        values=[math.nan, 1.0, 2.0, math.nan, 3.0, 4.0],
        start_frame=0,
        timestep_ps=1.0,
    )
    g = series_statistical_inefficiency(series)
    assert g is not None
    assert g >= 1.0


def test_series_statistical_inefficiency_all_nan_returns_none() -> None:
    """All-NaN series should return None for inefficiency."""
    series = ScalarTimeSeries.from_values(
        values=[math.nan, math.nan], start_frame=0, timestep_ps=1.0
    )
    assert series_statistical_inefficiency(series) is None


def test_series_n_effective_constant_series() -> None:
    """Effective sample count should be finite and >= 1."""
    series = ScalarTimeSeries.from_values(values=[2.0] * 20, start_frame=0, timestep_ps=1.0)
    n_eff = series_n_effective(series)
    assert n_eff is not None
    assert n_eff >= 1.0


def test_series_n_effective_uses_finite_slice() -> None:
    """NaNs in series should be ignored for n_effective."""
    series = ScalarTimeSeries.from_values(
        values=[math.nan, 1.0, 2.0, math.nan, 3.0],
        start_frame=0,
        timestep_ps=1.0,
    )
    n_eff = series_n_effective(series)
    assert n_eff is not None
    assert n_eff >= 1.0


def test_series_n_effective_all_nan_returns_none() -> None:
    """All-NaN series should return None for n_effective."""
    series = ScalarTimeSeries.from_values(values=[math.nan], start_frame=0, timestep_ps=1.0)
    assert series_n_effective(series) is None


def test_summarize_scalar_series_mean_and_median() -> None:
    """Mean and median reductions should produce expected values."""
    series = ScalarTimeSeries.from_values(values=[1.0, 2.0, 9.0], start_frame=0, timestep_ps=1.0)
    mean_summary = summarize_scalar_series(series, reduction="mean")
    median_summary = summarize_scalar_series(series, reduction="median")
    assert mean_summary.reduced_value == pytest.approx(4.0)
    assert median_summary.reduced_value == pytest.approx(2.0)


def test_summarize_scalar_series_counts_finite_values() -> None:
    """n_frames should count only finite values."""
    series = ScalarTimeSeries.from_values(
        values=[1.0, math.nan, 2.0, math.nan], start_frame=0, timestep_ps=1.0
    )
    summary = summarize_scalar_series(series)
    assert summary.n_frames == 2


def test_summarize_scalar_series_all_nan_returns_none() -> None:
    """All-NaN series should summarize to None with zero finite frames."""
    series = ScalarTimeSeries.from_values(
        values=[math.nan, math.nan], start_frame=0, timestep_ps=1.0
    )
    summary = summarize_scalar_series(series)
    assert summary.reduced_value is None
    assert summary.n_frames == 0


def test_aggregate_scalar_summaries_single_replicate_sem_zero() -> None:
    """Single replicate aggregate should report SEM as zero."""
    summaries = [ScalarSeriesSummary(reduced_value=2.0, n_frames=10, n_effective=8.0)]
    agg = aggregate_scalar_summaries(summaries)
    assert agg.mean == 2.0
    assert agg.sem == 0.0


def test_aggregate_scalar_summaries_multi_replicate_mean_sem() -> None:
    """Multi-replicate aggregate should compute mean and sample-based SEM."""
    summaries = [
        ScalarSeriesSummary(reduced_value=1.0, n_frames=10, n_effective=8.0),
        ScalarSeriesSummary(reduced_value=2.0, n_frames=10, n_effective=8.0),
        ScalarSeriesSummary(reduced_value=3.0, n_frames=10, n_effective=8.0),
    ]
    agg = aggregate_scalar_summaries(summaries)
    assert agg.mean == pytest.approx(2.0)
    assert agg.sem == pytest.approx(1.0 / math.sqrt(3.0))


def test_aggregate_scalar_summaries_mixed_none_values_skipped() -> None:
    """Replicates with None reduced values should be excluded from mean/SEM."""
    summaries = [
        ScalarSeriesSummary(reduced_value=1.0, n_frames=10, n_effective=8.0),
        ScalarSeriesSummary(reduced_value=None, n_frames=0, n_effective=0.0),
        ScalarSeriesSummary(reduced_value=3.0, n_frames=10, n_effective=8.0),
    ]
    agg = aggregate_scalar_summaries(summaries)
    assert agg.mean == pytest.approx(2.0)
    assert agg.sem == pytest.approx(1.0)


def test_aggregate_scalar_summaries_all_none_values() -> None:
    """All-None reduced values should produce None aggregate mean and SEM."""
    summaries = [
        ScalarSeriesSummary(reduced_value=None, n_frames=0, n_effective=0.0),
        ScalarSeriesSummary(reduced_value=None, n_frames=0, n_effective=0.0),
    ]
    agg = aggregate_scalar_summaries(summaries)
    assert agg.mean is None
    assert agg.sem is None


def test_aggregate_scalar_summaries_preserves_order_with_nones() -> None:
    """Replicate ordering should be preserved in replicate_values output."""
    summaries = [
        ScalarSeriesSummary(reduced_value=5.0, n_frames=5, n_effective=4.0),
        ScalarSeriesSummary(reduced_value=None, n_frames=0, n_effective=0.0),
        ScalarSeriesSummary(reduced_value=7.0, n_frames=5, n_effective=4.0),
    ]
    agg = aggregate_scalar_summaries(summaries)
    assert agg.replicate_values == [5.0, None, 7.0]
