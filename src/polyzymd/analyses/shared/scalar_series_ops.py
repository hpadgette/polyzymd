"""Pure operations on scalar time-series values."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from polyzymd.analyses.shared.scalar_series import ScalarTimeSeries


@dataclass
class ScalarSeriesSummary:
    """Reduced summary for one scalar series.

    Attributes
    ----------
    reduced_value : float | None
        Reduced scalar value for a replicate.
    n_frames : int
        Number of finite values used in reduction.
    n_effective : float
        Effective independent sample count for finite values.
    """

    reduced_value: float | None
    n_frames: int
    n_effective: float


@dataclass
class ScalarReplicateAggregate:
    """Aggregate statistics across replicate summaries.

    Attributes
    ----------
    mean : float | None
        Mean of replicate reduced values.
    sem : float | None
        SEM across replicate reduced values.
    n_replicates : int
        Number of summaries provided.
    replicate_values : list[float | None]
        Per-replicate reduced values in input order.
    replicate_n_effective : list[float]
        Per-replicate effective sample counts in input order.
    """

    mean: float | None
    sem: float | None
    n_replicates: int
    replicate_values: list[float | None]
    replicate_n_effective: list[float]


def _finite_values(series: ScalarTimeSeries) -> list[float]:
    """Return finite values from a scalar series."""
    return [float(value) for value in series.values if math.isfinite(float(value))]


def series_statistical_inefficiency(series: ScalarTimeSeries) -> float | None:
    """Compute statistical inefficiency on finite values only.

    Parameters
    ----------
    series : ScalarTimeSeries
        Input scalar series.

    Returns
    -------
    float | None
        Statistical inefficiency ``g``. Returns None when all values are
        non-finite.
    """
    finite = _finite_values(series)
    if len(finite) == 0:
        return None

    from polyzymd.analyses.shared.autocorrelation import statistical_inefficiency

    return float(statistical_inefficiency(finite))


def series_n_effective(series: ScalarTimeSeries) -> float | None:
    """Compute effective independent sample count from finite values.

    Parameters
    ----------
    series : ScalarTimeSeries
        Input scalar series.

    Returns
    -------
    float | None
        Effective sample count. Returns None when all values are non-finite.
    """
    finite = _finite_values(series)
    if len(finite) == 0:
        return None

    g = series_statistical_inefficiency(series)
    if g is None or g <= 0:
        return None
    return max(1.0, float(len(finite)) / float(g))


def summarize_scalar_series(
    series: ScalarTimeSeries, *, reduction: Literal["mean", "median"] = "mean"
) -> ScalarSeriesSummary:
    """Summarize a scalar series with NaN-safe reduction.

    Parameters
    ----------
    series : ScalarTimeSeries
        Input scalar series.
    reduction : {"mean", "median"}, optional
        Reduction function for finite values.

    Returns
    -------
    ScalarSeriesSummary
        Reduced value plus finite frame/effective counts.
    """
    finite = _finite_values(series)
    if len(finite) == 0:
        return ScalarSeriesSummary(reduced_value=None, n_frames=0, n_effective=0.0)

    if reduction == "mean":
        reduced_value = float(statistics.fmean(finite))
    elif reduction == "median":
        reduced_value = float(statistics.median(finite))
    else:  # pragma: no cover - Literal typing + defensive runtime path
        raise ValueError(f"Unsupported reduction: {reduction!r}")

    n_effective = series_n_effective(series)
    return ScalarSeriesSummary(
        reduced_value=reduced_value,
        n_frames=len(finite),
        n_effective=0.0 if n_effective is None else float(n_effective),
    )


def aggregate_scalar_summaries(
    summaries: Sequence[ScalarSeriesSummary],
) -> ScalarReplicateAggregate:
    """Aggregate replicate scalar summaries.

    Parameters
    ----------
    summaries : Sequence[ScalarSeriesSummary]
        Per-replicate summaries in stable replicate order.

    Returns
    -------
    ScalarReplicateAggregate
        Aggregate mean/SEM with per-replicate value bookkeeping.
    """
    replicate_values = [summary.reduced_value for summary in summaries]
    replicate_n_effective = [float(summary.n_effective) for summary in summaries]

    finite_values = [float(value) for value in replicate_values if value is not None]
    if len(finite_values) == 0:
        mean = None
        sem = None
    elif len(finite_values) == 1:
        mean = finite_values[0]
        sem = 0.0
    else:
        mean = float(statistics.fmean(finite_values))
        sem = float(statistics.stdev(finite_values) / math.sqrt(len(finite_values)))

    return ScalarReplicateAggregate(
        mean=mean,
        sem=sem,
        n_replicates=len(summaries),
        replicate_values=replicate_values,
        replicate_n_effective=replicate_n_effective,
    )
