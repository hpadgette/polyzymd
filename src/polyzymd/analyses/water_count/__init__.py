"""Water count analysis plugin."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

import numpy as np
from pydantic import BaseModel, Field, field_validator

from polyzymd.analyses.artifacts import ArtifactEntry, ArtifactManifest, ArtifactStore
from polyzymd.analyses.base import (
    AggregateContext,
    Analysis,
    MetricValue,
    ReplicateContext,
)
from polyzymd.analyses.shared.config_hash import compute_config_hash, settings_fingerprint
from polyzymd.analyses.shared.loader import (
    TrajectoryLoader,
    convert_time,
    parse_time_string,
    time_to_frame,
)
from polyzymd.analyses.shared.scalar_series import (
    ScalarTimeSeries,
    save_scalar_time_series,
)
from polyzymd.analyses.shared.scalar_series_ops import (
    ScalarSeriesSummary,
    aggregate_scalar_summaries,
    summarize_scalar_series,
)

from ._results import (
    WaterCountAggregatedResult,
    WaterCountReplicateResult,
    WaterCountRunAggregatedResult,
    WaterCountRunReplicateResult,
)

if TYPE_CHECKING:
    from MDAnalysis import Universe

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2


class WaterCountRunSettings(BaseModel):
    """Per-run settings for water counting."""

    label: str
    selection: str = "protein"
    water_selection: str = Field(default="resname HOH and name O")
    cutoff: float = Field(default=5.0, gt=0)


class WaterCountSettings(BaseModel):
    """Top-level settings for water_count."""

    selection: str = "protein"
    equilibration: str = "auto"
    alpha: float = Field(default=0.05, gt=0, lt=1)
    runs: tuple[WaterCountRunSettings, ...] = (WaterCountRunSettings(label="water_count"),)

    @field_validator("runs")
    @classmethod
    def _validate_runs(
        cls, runs: tuple[WaterCountRunSettings, ...]
    ) -> tuple[WaterCountRunSettings, ...]:
        if len(runs) == 0:
            raise ValueError("water_count requires at least one run")
        labels = [run.label for run in runs]
        if len(set(labels)) != len(labels):
            raise ValueError("water_count run labels must be unique")
        return runs


class WaterCountAnalysis(Analysis):
    """Count nearby waters across trajectory frames."""

    name: ClassVar[str] = "water_count"
    Settings: ClassVar[type] = WaterCountSettings
    AggregatedResultClass: ClassVar[type | None] = WaterCountAggregatedResult
    ReplicateResultClass: ClassVar[type | None] = WaterCountReplicateResult

    def _resolve_equilibration_window(
        self, *, equilibration: str, n_frames: int, timestep_ps: float
    ) -> tuple[int, int]:
        """Resolve equilibration input to a frame slice."""
        if n_frames <= 0:
            raise ValueError(f"n_frames must be positive, got {n_frames!r}")

        equilibration_value = equilibration
        if equilibration_value == "auto":
            equilibration_value = "0ns"

        value, unit = parse_time_string(equilibration_value)
        if value < 0:
            raise ValueError(f"equilibration must be non-negative, got {equilibration!r}")

        start = int(time_to_frame(convert_time(value, unit, "ps"), "ps", timestep_ps, "ps"))
        stop = int(n_frames)
        if start >= stop:
            raise ValueError(
                f"equilibration {equilibration!r} resolves to frame {start}, "
                f"which exceeds trajectory length {n_frames}"
            )
        return start, stop

    def _count_water_contacts(self, universe: Universe, run: WaterCountRunSettings) -> float:
        """Count unique nearby water oxygen atoms for current frame."""
        from MDAnalysis.lib.distances import capped_distance

        target = universe.select_atoms(run.selection)
        waters = universe.select_atoms(run.water_selection)

        if len(target) == 0 or len(waters) == 0:
            return 0.0

        pairs, _ = capped_distance(
            target.positions,
            waters.positions,
            max_cutoff=run.cutoff,
            box=universe.dimensions,
        )
        if len(pairs) == 0:
            return 0.0
        water_indices = np.asarray(pairs)[:, 1]
        return float(len(np.unique(water_indices)))

    def compute_run_series(
        self,
        universe: Universe,
        run: WaterCountRunSettings,
        *,
        start: int,
        stop: int,
        timestep_ps: float,
    ) -> ScalarTimeSeries:
        """Compute one run as a ScalarTimeSeries."""
        values: list[float] = []
        frame_indices: list[int] = []
        time_ps: list[float] = []

        for frame_index in range(start, stop):
            universe.trajectory[frame_index]
            values.append(self._count_water_contacts(universe, run))
            frame_indices.append(frame_index)
            time_ps.append(float(frame_index) * float(timestep_ps))

        return ScalarTimeSeries.from_values(
            values=values,
            start_frame=start,
            timestep_ps=float(timestep_ps),
            time_ps=time_ps,
            frame_indices=frame_indices,
            value_unit="count",
            metadata={
                "label": run.label,
                "selection": run.selection,
                "water_selection": run.water_selection,
                "cutoff": run.cutoff,
            },
        )

    def compute_replicate(self, ctx: ReplicateContext, replicate: int) -> WaterCountReplicateResult:
        """Compute water-count series for all runs in one replicate."""
        loader = TrajectoryLoader(ctx.sim_config)
        universe = loader.load_universe(replicate)
        timestep_ps = float(loader.get_timestep(replicate=replicate, unit="ps"))
        n_frames = int(len(universe.trajectory))
        start, stop = self._resolve_equilibration_window(
            equilibration=ctx.equilibration,
            n_frames=n_frames,
            timestep_ps=timestep_ps,
        )

        runs: dict[str, WaterCountRunReplicateResult] = {}
        artifacts: list[ArtifactEntry] = []
        for run in ctx.settings.runs:
            series = self.compute_run_series(
                universe,
                run,
                start=start,
                stop=stop,
                timestep_ps=timestep_ps,
            )
            series_path = ctx.output_dir / f"{run.label}_series.json"
            manifest = save_scalar_time_series(series, series_path)
            artifacts.append(
                ArtifactEntry(
                    key=f"{run.label}_series",
                    kind="dense_numeric",
                    path=str(manifest.relative_to(ctx.output_dir)),
                    format="json+npz",
                    axes=["frame"],
                    metadata={"value_unit": "count"},
                )
            )
            summary = summarize_scalar_series(series, reduction="mean")
            runs[run.label] = WaterCountRunReplicateResult(
                label=run.label,
                selection=run.selection,
                water_selection=run.water_selection,
                cutoff=run.cutoff,
                series_manifest=str(manifest),
                mean=summary.reduced_value,
                n_frames=summary.n_frames,
                n_effective=summary.n_effective,
                metadata=dict(series.metadata),
            )

        artifact_manifest_path = ArtifactManifest(
            analysis=self.name,
            stage="replicate",
            condition_label=ctx.condition.label,
            replicate=replicate,
            settings_fingerprint=settings_fingerprint(ctx.settings),
            artifacts=artifacts,
            metadata={"equilibration": ctx.equilibration},
        ).save(ctx.output_dir / "artifact_manifest.json")

        return WaterCountReplicateResult(
            schema_version=SCHEMA_VERSION,
            analysis_name=self.name,
            replicate=replicate,
            config_hash=compute_config_hash(ctx.sim_config),
            settings_fingerprint=settings_fingerprint(ctx.settings),
            artifact_manifest=str(artifact_manifest_path),
            runs=runs,
            metadata={
                "equilibration": ctx.equilibration,
                "start_frame": start,
                "stop_frame": stop,
                "timestep_ps": timestep_ps,
            },
        )

    def aggregate(
        self,
        ctx: AggregateContext,
        results: Sequence[Any],
    ) -> WaterCountAggregatedResult:
        """Aggregate replicate water-count summaries for one condition."""
        parsed: list[WaterCountReplicateResult] = [
            (
                result
                if isinstance(result, WaterCountReplicateResult)
                else WaterCountReplicateResult.model_validate(result)
            )
            for result in results
        ]

        runs: dict[str, WaterCountRunAggregatedResult] = {}
        for run in ctx.settings.runs:
            run_entries = [replicate.runs[run.label] for replicate in parsed]
            loaded_summaries: list[ScalarSeriesSummary] = []
            for replicate_result, entry in zip(parsed, run_entries):
                artifact_manifest = replicate_result.artifact_manifest
                if artifact_manifest:
                    manifest_path = Path(artifact_manifest)
                    if manifest_path.exists():
                        store = ArtifactStore(manifest_path.parent)
                        series = store.load_by_key(manifest_path, f"{run.label}_series")
                        loaded_summaries.append(summarize_scalar_series(series, reduction="mean"))
                        continue

                series_manifest = Path(entry.series_manifest)
                if series_manifest.exists():
                    # Legacy fallback when plugin-authored artifact manifest is missing
                    store = ArtifactStore(series_manifest.parent)
                    series = store.load(
                        ArtifactEntry(
                            key=f"{run.label}_series",
                            kind="dense_numeric",
                            path=series_manifest.name,
                            format="json+npz",
                            axes=["frame"],
                        )
                    )
                    loaded_summaries.append(summarize_scalar_series(series, reduction="mean"))
                    continue

                loaded_summaries.append(
                    ScalarSeriesSummary(
                        reduced_value=entry.mean,
                        n_frames=entry.n_frames,
                        n_effective=entry.n_effective,
                    )
                )

            summaries = [
                ScalarSeriesSummary(
                    reduced_value=summary.reduced_value,
                    n_frames=summary.n_frames,
                    n_effective=summary.n_effective,
                )
                for summary in loaded_summaries
            ]
            aggregate = aggregate_scalar_summaries(summaries)
            runs[run.label] = WaterCountRunAggregatedResult(
                label=run.label,
                selection=run.selection,
                water_selection=run.water_selection,
                cutoff=run.cutoff,
                mean=aggregate.mean,
                sem=aggregate.sem,
                n_replicates=aggregate.n_replicates,
                replicate_values=aggregate.replicate_values,
                replicate_n_effective=aggregate.replicate_n_effective,
                metadata={
                    "series_manifests": [entry.series_manifest for entry in run_entries],
                },
            )

        return WaterCountAggregatedResult(
            schema_version=SCHEMA_VERSION,
            analysis_name=self.name,
            config_hash=compute_config_hash(ctx.condition.sim_config),
            settings_fingerprint=settings_fingerprint(ctx.settings),
            runs=runs,
            metadata={
                "equilibration": ctx.equilibration,
                "n_replicates": len(parsed),
            },
        )

    def extract_metrics(self, summary: Any) -> dict[str, MetricValue]:
        """Map each configured run to default-comparison scalar metrics."""
        aggregate = (
            summary
            if isinstance(summary, WaterCountAggregatedResult)
            else WaterCountAggregatedResult.model_validate(summary)
        )
        metrics: dict[str, MetricValue] = {}
        for label, run in aggregate.runs.items():
            metrics[label] = MetricValue(
                name=label,
                mean=run.mean,
                sem=run.sem,
                replicate_values=run.replicate_values,
                higher_is_better=False,
                direction_labels=("dehydrating", "unchanged", "hydrating"),
            )
        return metrics


__all__ = [
    "WaterCountAggregatedResult",
    "WaterCountAnalysis",
    "WaterCountReplicateResult",
    "WaterCountRunAggregatedResult",
    "WaterCountRunReplicateResult",
    "WaterCountRunSettings",
    "WaterCountSettings",
]
