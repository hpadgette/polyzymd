"""Distance analysis result models.

This module defines Pydantic models for storing distance analysis results:

- :class:`DistancePairResult` — single replicate, single pair
- :class:`DistancePairAggregatedResult` — aggregated single pair
- :class:`DistanceResult` — single replicate, multiple pairs
- :class:`DistanceAggregatedResult` — aggregated multiple pairs

The single-pair models are defined in
:mod:`polyzymd.analyses.shared.distance_pair_result` so that plugins such as
``catalytic_triad`` can reuse them without cross-plugin imports. They are
re-exported here for backward compatibility.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import Field

from polyzymd.analyses._results_base import (
    AggregatedResultMixin,
    BaseAnalysisResult,
)
from polyzymd.analyses.shared.distance_pair_result import (
    DistancePairAggregatedResult,
    DistancePairResult,
)

__all__ = [
    "DistancePairResult",
    "DistancePairAggregatedResult",
    "DistanceResult",
    "DistanceAggregatedResult",
]


class DistanceResult(BaseAnalysisResult):
    """Distance analysis results for multiple pairs in one replicate.

    Container for analyzing multiple distance pairs simultaneously.
    """

    analysis_type: ClassVar[str] = "distances"

    # Collection of pair results
    pair_results: list[DistancePairResult] = Field(
        ..., description="Results for each distance pair"
    )

    # Trajectory info (shared across pairs)
    n_frames_total: int = Field(..., description="Total frames in trajectory")
    n_frames_used: int = Field(..., description="Frames used after equilibration")
    trajectory_files: list[str] = Field(
        default_factory=list, description="Trajectory files analyzed"
    )

    def summary(self) -> str:
        """Return human-readable summary."""
        lines = [
            f"Distance Analysis (replicate {self.replicate})",
            "=" * 50,
            f"Pairs analyzed: {len(self.pair_results)}",
            f"Equilibration: {self._format_equilibration()}",
            f"Frames used: {self.n_frames_used}/{self.n_frames_total}",
            "",
        ]

        for pr in self.pair_results:
            lines.append(f"{pr.pair_label}: {pr.mean_distance:.2f} ± {pr.std_distance:.2f} Å")

        return "\n".join(lines)

    @property
    def n_pairs(self) -> int:
        """Number of distance pairs analyzed."""
        return len(self.pair_results)


class DistanceAggregatedResult(BaseAnalysisResult, AggregatedResultMixin):
    """Aggregated distance results for multiple pairs across replicates."""

    analysis_type: ClassVar[str] = "distances_aggregated"

    # Replicate info
    replicates: list[int] = Field(..., description="Replicate numbers included")
    n_replicates: int = Field(..., description="Number of replicates")

    # Collection of aggregated pair results
    pair_results: list[DistancePairAggregatedResult] = Field(
        ..., description="Aggregated results for each pair"
    )

    # Source files
    source_result_files: list[str] = Field(
        default_factory=list, description="Paths to individual replicate result files"
    )

    def summary(self) -> str:
        """Return human-readable summary."""
        rep_range = self.replicate_range
        lines = [
            "Distance Aggregated Analysis",
            "=" * 50,
            f"Replicates: {rep_range}",
            f"Pairs analyzed: {len(self.pair_results)}",
            f"Equilibration: {self._format_equilibration()}",
            "",
        ]

        for pr in self.pair_results:
            lines.append(f"{pr.pair_label}: {pr.overall_mean:.2f} ± {pr.overall_sem:.2f} Å")

        return "\n".join(lines)

    @property
    def n_pairs(self) -> int:
        """Number of distance pairs analyzed."""
        return len(self.pair_results)
