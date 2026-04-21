"""Tests for the water_count analysis plugin."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from pydantic import ValidationError

from polyzymd.analyses.base import AggregateContext, Condition, ReplicateContext
from polyzymd.analyses.water_count import (
    WaterCountAggregatedResult,
    WaterCountAnalysis,
    WaterCountReplicateResult,
    WaterCountRunSettings,
    WaterCountSettings,
)


class _FakeAtomGroup:
    def __init__(self, n_atoms: int) -> None:
        self._n_atoms = n_atoms
        self.positions = np.zeros((n_atoms, 3), dtype=np.float64)

    def __len__(self) -> int:
        return self._n_atoms


class _FakeTrajectory:
    def __init__(self, n_frames: int) -> None:
        self._n_frames = n_frames

    def __len__(self) -> int:
        return self._n_frames

    def __getitem__(self, item: int):
        return int(item)


class _FakeUniverse:
    def __init__(self, *, n_frames: int = 5, target_atoms: int = 4, water_atoms: int = 6) -> None:
        self.trajectory = _FakeTrajectory(n_frames)
        self.dimensions = np.array([30.0, 30.0, 30.0, 90.0, 90.0, 90.0], dtype=np.float64)
        self._target = _FakeAtomGroup(target_atoms)
        self._waters = _FakeAtomGroup(water_atoms)

    def select_atoms(self, selection: str) -> _FakeAtomGroup:
        if selection == "protein":
            return self._target
        if selection == "resname HOH and name O":
            return self._waters
        return _FakeAtomGroup(0)


def _make_sim_config(name: str = "sim") -> Any:
    return SimpleNamespace(
        name=name,
        enzyme=SimpleNamespace(name="enz", pdb_path=Path("/tmp/enzyme.pdb")),
        thermodynamics=SimpleNamespace(temperature=300.0, pressure=1.0),
        output=SimpleNamespace(
            projects_directory=Path("/tmp/projects"),
            effective_scratch_directory=Path("/tmp/scratch"),
            naming_template="{name}",
        ),
        substrate=None,
        polymers=None,
    )


def _make_condition(label: str, config_name: str) -> Condition:
    return Condition(
        label=label,
        config_path=Path(f"/tmp/{label}.yaml"),
        replicates=(1, 2),
        sim_config=_make_sim_config(config_name),
    )


def test_water_count_discovered() -> None:
    """The plugin should appear in discovery results."""
    from polyzymd.analyses.discovery import clear_cache, list_analyses

    clear_cache()
    analyses = list_analyses()
    assert "water_count" in analyses


def test_get_analysis() -> None:
    """Discovery should resolve water_count class by name."""
    from polyzymd.analyses.discovery import clear_cache, get_analysis

    clear_cache()
    assert get_analysis("water_count") is WaterCountAnalysis


def test_settings_defaults_and_validation() -> None:
    """Water count settings should provide defaults and enforce run-label uniqueness."""
    settings = WaterCountSettings()
    assert len(settings.runs) == 1
    assert settings.runs[0].label == "water_count"

    with pytest.raises(ValidationError):
        WaterCountSettings(
            runs=(
                WaterCountRunSettings(label="dup"),
                WaterCountRunSettings(label="dup"),
            )
        )


@pytest.mark.parametrize("cutoff", [0.0, -1.0])
def test_cutoff_must_be_positive(cutoff: float) -> None:
    """Cutoff validation should reject non-positive values."""
    with pytest.raises(ValidationError):
        WaterCountRunSettings(label="bad", cutoff=cutoff)


@patch("MDAnalysis.lib.distances.capped_distance")
def test_compute_run_series_counts_unique_waters(mock_capped_distance: MagicMock) -> None:
    """compute_run_series should count unique water indices in contact pairs."""
    mock_capped_distance.return_value = (
        np.array([[0, 1], [2, 1], [1, 4], [3, 4], [0, 5]], dtype=np.int64),
        np.array([2.0, 2.1, 3.0, 3.1, 4.0], dtype=np.float64),
    )

    analysis = WaterCountAnalysis()
    run = WaterCountRunSettings(label="water_count")
    universe = _FakeUniverse(n_frames=1)

    series = analysis.compute_run_series(universe, run, start=0, stop=1, timestep_ps=10.0)
    assert series.values == [3.0]


@patch("MDAnalysis.lib.distances.capped_distance")
@patch("polyzymd.analyses.water_count.TrajectoryLoader")
def test_compute_replicate_to_aggregate_roundtrip(
    mock_loader_cls: MagicMock,
    mock_capped_distance: MagicMock,
    tmp_path: Path,
) -> None:
    """Compute+aggregate should produce plugin-owned result models and sidecars."""
    analysis = WaterCountAnalysis()
    settings = WaterCountSettings()
    condition = _make_condition("Control", "control")

    loader = mock_loader_cls.return_value
    loader.load_universe.return_value = _FakeUniverse(n_frames=4)
    loader.get_timestep.return_value = 10.0

    mock_capped_distance.return_value = (
        np.array([[0, 0], [1, 1], [2, 2], [3, 3]], dtype=np.int64),
        np.array([2.0, 2.1, 2.2, 2.3], dtype=np.float64),
    )

    replicate_results: list[WaterCountReplicateResult] = []
    for replicate in condition.replicates:
        run_dir = tmp_path / condition.label / analysis.name / f"run_{replicate}"
        run_dir.mkdir(parents=True, exist_ok=True)
        rep_ctx = ReplicateContext(
            condition=condition,
            replicate=replicate,
            sim_config=condition.sim_config,
            output_dir=run_dir,
            equilibration="0ns",
            recompute=True,
            settings=settings,
            result_path=run_dir / "result.json",
        )
        result = analysis.compute_replicate(rep_ctx, replicate)
        assert isinstance(result, WaterCountReplicateResult)
        manifest = Path(result.runs["water_count"].series_manifest)
        assert manifest.exists()
        assert manifest.with_suffix(".npz").exists()
        replicate_results.append(result)

    agg_ctx = AggregateContext(
        condition=condition,
        replicates=condition.replicates,
        output_dir=tmp_path / condition.label / analysis.name / "aggregated",
        equilibration="0ns",
        settings=settings,
        result_path=tmp_path / condition.label / analysis.name / "aggregated" / "result.json",
    )
    aggregated = analysis.aggregate(agg_ctx, replicate_results)
    assert isinstance(aggregated, WaterCountAggregatedResult)

    run = aggregated.runs["water_count"]
    assert run.mean == pytest.approx(4.0)
    assert run.n_replicates == 2
    assert len(run.replicate_values) == 2
    assert all(value == pytest.approx(4.0) for value in run.replicate_values if value is not None)


@patch("MDAnalysis.lib.distances.capped_distance")
@patch("polyzymd.analyses.water_count.TrajectoryLoader")
def test_aggregate_prefers_plugin_artifact_manifest(
    mock_loader_cls: MagicMock,
    mock_capped_distance: MagicMock,
    tmp_path: Path,
) -> None:
    """Aggregate should load scalar series through plugin-authored manifest."""
    analysis = WaterCountAnalysis()
    settings = WaterCountSettings()
    condition = _make_condition("Control", "control")

    loader = mock_loader_cls.return_value
    loader.load_universe.return_value = _FakeUniverse(n_frames=3)
    loader.get_timestep.return_value = 10.0
    mock_capped_distance.return_value = (
        np.array([[0, 0], [1, 1], [2, 2]], dtype=np.int64),
        np.array([2.0, 2.1, 2.2], dtype=np.float64),
    )

    replicate_results: list[WaterCountReplicateResult] = []
    for replicate in condition.replicates:
        run_dir = tmp_path / condition.label / analysis.name / f"run_{replicate}"
        run_dir.mkdir(parents=True, exist_ok=True)
        rep_ctx = ReplicateContext(
            condition=condition,
            replicate=replicate,
            sim_config=condition.sim_config,
            output_dir=run_dir,
            equilibration="0ns",
            recompute=True,
            settings=settings,
            result_path=run_dir / "result.json",
        )
        result = analysis.compute_replicate(rep_ctx, replicate)
        # Break legacy path field to ensure aggregate uses artifact manifest
        result.runs["water_count"].series_manifest = "/tmp/nonexistent_series.json"
        replicate_results.append(result)

    agg_ctx = AggregateContext(
        condition=condition,
        replicates=condition.replicates,
        output_dir=tmp_path / condition.label / analysis.name / "aggregated",
        equilibration="0ns",
        settings=settings,
        result_path=tmp_path / condition.label / analysis.name / "aggregated" / "result.json",
    )
    aggregated = analysis.aggregate(agg_ctx, replicate_results)

    assert aggregated.runs["water_count"].n_replicates == 2
    assert aggregated.runs["water_count"].mean == pytest.approx(3.0)


def test_extract_metrics_maps_each_run() -> None:
    """extract_metrics should map run summaries into MetricValue entries."""
    analysis = WaterCountAnalysis()
    summary = WaterCountAggregatedResult.model_validate(
        {
            "schema_version": 2,
            "analysis_name": "water_count",
            "config_hash": "cfg",
            "settings_fingerprint": "fp",
            "runs": {
                "water_count": {
                    "label": "water_count",
                    "selection": "protein",
                    "water_selection": "resname HOH and name O",
                    "cutoff": 5.0,
                    "mean": 6.0,
                    "sem": 0.5,
                    "n_replicates": 3,
                    "replicate_values": [5.5, 6.0, 6.5],
                    "replicate_n_effective": [10.0, 9.0, 8.0],
                    "metadata": {},
                }
            },
            "metadata": {},
        }
    )
    metrics = analysis.extract_metrics(summary)
    assert "water_count" in metrics
    metric = metrics["water_count"]
    assert metric.mean == pytest.approx(6.0)
    assert metric.sem == pytest.approx(0.5)
    assert metric.replicate_values == [5.5, 6.0, 6.5]
