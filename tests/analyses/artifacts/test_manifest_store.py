"""Tests for analysis artifact manifest and store helpers."""

from __future__ import annotations

import numpy as np

from polyzymd.analyses.artifacts import ArtifactEntry, ArtifactManifest, ArtifactStore
from polyzymd.analyses.shared.scalar_series import ScalarTimeSeries, save_scalar_time_series


def test_manifest_roundtrip(tmp_path):
    """Manifest should save and load with preserved entries."""
    manifest = ArtifactManifest(
        analysis="water_count",
        stage="replicate",
        condition_label="test",
        replicate=1,
        artifacts=[],
    )
    path = manifest.save(tmp_path / "manifest.json")
    loaded = ArtifactManifest.load(path)
    assert loaded.analysis == "water_count"
    assert loaded.stage == "replicate"


def test_store_dense_and_table_roundtrip(tmp_path):
    """ArtifactStore should persist dense arrays and CSV tables."""
    store = ArtifactStore(tmp_path)
    dense_entry = store.save_dense_numeric(
        key="values",
        values=np.array([[1.0, 2.0], [3.0, 4.0]]),
        axes=["frame", "feature"],
    )
    table_entry = store.save_table(
        key="metrics",
        rows=[{"metric": "mean", "value": 2.5}],
        kind="metric_table",
    )

    dense = store.load(dense_entry)
    table = store.load(table_entry)

    assert dense.shape == (2, 2)
    assert table[0]["metric"] == "mean"


def test_store_loads_scalar_series_json_npz_artifact(tmp_path):
    """ArtifactStore should load water_count-style json+npz scalar artifacts."""
    store = ArtifactStore(tmp_path)
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0, 3.0],
        start_frame=0,
        timestep_ps=10.0,
        value_unit="count",
    )
    series_manifest = save_scalar_time_series(series, tmp_path / "water_count_series.json")

    manifest = ArtifactManifest(
        analysis="water_count",
        stage="replicate",
        condition_label="test",
        replicate=1,
        artifacts=[
            ArtifactEntry(
                key="water_count_series",
                kind="dense_numeric",
                path=series_manifest.name,
                format="json+npz",
                axes=["frame"],
            )
        ],
    )
    manifest_path = manifest.save(tmp_path / "artifact_manifest.json")

    loaded = store.load_by_key(manifest_path, "water_count_series")
    loaded_all = store.load_all(manifest_path)

    assert loaded.values == [1.0, 2.0, 3.0]
    assert loaded_all["water_count_series"].values == [1.0, 2.0, 3.0]


def test_manifest_relative_paths_resolve_from_manifest_directory(tmp_path):
    """Relative artifact paths should resolve against manifest parent, not store root."""
    artifacts_dir = tmp_path / "outputs" / "run_1"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    series = ScalarTimeSeries.from_values(
        values=[10.0, 11.0],
        start_frame=5,
        timestep_ps=5.0,
        value_unit="count",
    )
    series_manifest = save_scalar_time_series(series, artifacts_dir / "water_series.json")
    manifest = ArtifactManifest(
        analysis="water_count",
        stage="replicate",
        condition_label="test",
        replicate=1,
        artifacts=[
            ArtifactEntry(
                key="water_count_series",
                kind="dense_numeric",
                path=series_manifest.name,
                format="json+npz",
                axes=["frame"],
            )
        ],
    )
    manifest_path = manifest.save(artifacts_dir / "artifact_manifest.json")

    store = ArtifactStore(tmp_path)
    loaded = store.load_by_key(manifest_path, "water_count_series")
    loaded_map = store.load_all(manifest_path)

    assert loaded.values == [10.0, 11.0]
    assert loaded_map["water_count_series"].values == [10.0, 11.0]
