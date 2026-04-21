"""Tests for ScalarTimeSeries invariants and sidecar I/O."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from polyzymd.analyses.shared.scalar_series import (
    SCALAR_TIME_SERIES_SCHEMA_VERSION,
    ScalarTimeSeries,
    load_scalar_time_series,
    save_scalar_time_series,
)


def test_rejects_negative_start_frame() -> None:
    with pytest.raises(ValueError, match="start_frame"):
        ScalarTimeSeries.from_values(values=[1.0], start_frame=-1, timestep_ps=2.0)


@pytest.mark.parametrize("bad_timestep", [0.0, -1.0])
def test_rejects_non_positive_timestep(bad_timestep: float) -> None:
    with pytest.raises(ValueError, match="timestep_ps"):
        ScalarTimeSeries.from_values(values=[1.0], start_frame=0, timestep_ps=bad_timestep)


def test_rejects_empty_values() -> None:
    with pytest.raises(ValueError, match="values"):
        ScalarTimeSeries.from_values(values=[], start_frame=0, timestep_ps=2.0)


def test_accepts_nan_values() -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, math.nan, 3.0], start_frame=0, timestep_ps=2.0
    )
    assert math.isnan(series.values[1])


def test_rejects_mismatched_time_ps_length() -> None:
    with pytest.raises(ValueError, match="time_ps length"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0],
            start_frame=0,
            timestep_ps=2.0,
            time_ps=[0.0],
        )


def test_rejects_non_monotonic_time_ps() -> None:
    with pytest.raises(ValueError, match="monotonic"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0, 3.0],
            start_frame=0,
            timestep_ps=2.0,
            time_ps=[0.0, 4.0, 2.0],
        )


def test_rejects_mismatched_frame_indices_length() -> None:
    with pytest.raises(ValueError, match="frame_indices length"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0],
            start_frame=0,
            timestep_ps=2.0,
            frame_indices=[0],
        )


def test_rejects_non_monotonic_frame_indices() -> None:
    with pytest.raises(ValueError, match="strictly increasing"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0, 3.0],
            start_frame=0,
            timestep_ps=2.0,
            frame_indices=[0, 2, 1],
        )


def test_rejects_non_increasing_frame_indices() -> None:
    with pytest.raises(ValueError, match="strictly increasing"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0, 3.0],
            start_frame=0,
            timestep_ps=2.0,
            frame_indices=[0, 2, 2],
        )


def test_rejects_inconsistent_start_frame_vs_frame_indices() -> None:
    with pytest.raises(ValueError, match="start_frame"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0, 3.0],
            start_frame=10,
            timestep_ps=2.0,
            frame_indices=[11, 12, 13],
        )


def test_accepts_non_contiguous_increasing_frame_indices() -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0, 3.0],
        start_frame=0,
        timestep_ps=10.0,
        frame_indices=[0, 20, 40],
    )
    assert series.frame_indices == [0, 20, 40]


def test_rejects_time_ps_inconsistent_with_non_contiguous_frame_indices() -> None:
    with pytest.raises(ValueError, match="time_ps"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0, 3.0],
            start_frame=0,
            timestep_ps=10.0,
            frame_indices=[0, 20, 40],
            time_ps=[0.0, 50.0, 400.0],
        )


def test_rejects_time_ps_inconsistent_with_implied_contiguous_axis() -> None:
    with pytest.raises(ValueError, match="time_ps"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0],
            start_frame=5,
            timestep_ps=10.0,
            time_ps=[50.0, 70.0],
        )


def test_accepts_time_ps_consistent_with_non_contiguous_frame_indices() -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0, 3.0],
        start_frame=0,
        timestep_ps=10.0,
        frame_indices=[0, 20, 40],
        time_ps=[0.0, 200.0, 400.0],
    )
    assert series.time_ps == [0.0, 200.0, 400.0]


def test_rejects_non_integer_frame_indices() -> None:
    with pytest.raises(ValueError, match="valid integer"):
        ScalarTimeSeries.from_values(
            values=[1.0, 2.0],
            start_frame=0,
            timestep_ps=2.0,
            frame_indices=[0, 1.5],
        )


def test_rejects_non_serializable_extra() -> None:
    with pytest.raises(ValueError, match="extra"):
        ScalarTimeSeries.from_values(
            values=[1.0],
            start_frame=0,
            timestep_ps=2.0,
            extras={"bad": {1, 2, 3}},
        )


def test_from_values_happy_path() -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0],
        start_frame=5,
        timestep_ps=10.0,
        time_ps=[50.0, 60.0],
        frame_indices=[5, 6],
        value_unit="A",
        extras={"window": [1, 2, 3]},
        metadata={"selection": "name CA"},
    )
    assert series.start_frame == 5
    assert series.timestep_ps == 10.0
    assert series.value_unit == "A"
    assert series.metadata["selection"] == "name CA"


def _roundtrip(series: ScalarTimeSeries, manifest_path: Path) -> ScalarTimeSeries:
    written = save_scalar_time_series(series, manifest_path)
    assert written.suffix == ".json"
    return load_scalar_time_series(written)


def test_roundtrip_minimal(tmp_path: Path) -> None:
    series = ScalarTimeSeries.from_values(values=[1.0, 2.0], start_frame=0, timestep_ps=2.0)
    loaded = _roundtrip(series, tmp_path / "minimal.json")
    assert loaded.model_dump() == series.model_dump()


def test_roundtrip_with_time_ps(tmp_path: Path) -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0], start_frame=0, timestep_ps=2.0, time_ps=[0.0, 2.0]
    )
    loaded = _roundtrip(series, tmp_path / "time_axis.json")
    assert loaded.model_dump() == series.model_dump()


def test_roundtrip_with_frame_indices(tmp_path: Path) -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0, 3.0],
        start_frame=10,
        timestep_ps=5.0,
        frame_indices=[10, 30, 50],
    )
    loaded = _roundtrip(series, tmp_path / "frame_idx.json")
    assert loaded.model_dump() == series.model_dump()


def test_roundtrip_with_array_like_extras(tmp_path: Path) -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0],
        start_frame=0,
        timestep_ps=2.0,
        extras={"weights": (0.1, 0.2)},
    )
    loaded = _roundtrip(series, tmp_path / "extras_array.json")
    assert loaded.extras["weights"] == [0.1, 0.2]


def test_roundtrip_with_json_safe_extras(tmp_path: Path) -> None:
    series = ScalarTimeSeries.from_values(
        values=[1.0, 2.0],
        start_frame=0,
        timestep_ps=2.0,
        extras={"name": "rmsd", "cutoff": 4.5, "flags": [True, False], "nested": {"k": 1}},
    )
    loaded = _roundtrip(series, tmp_path / "extras_json.json")
    assert loaded.model_dump() == series.model_dump()


def test_manifest_schema_version_is_set(tmp_path: Path) -> None:
    series = ScalarTimeSeries.from_values(values=[1.0], start_frame=0, timestep_ps=1.0)
    manifest = save_scalar_time_series(series, tmp_path / "schema.json")
    payload = manifest.read_text(encoding="utf-8")
    assert f'"schema_version": {SCALAR_TIME_SERIES_SCHEMA_VERSION}' in payload


def test_load_rejects_unsupported_schema_version(tmp_path: Path) -> None:
    """Load should reject manifests with unsupported schema versions."""
    series = ScalarTimeSeries.from_values(values=[1.0], start_frame=0, timestep_ps=1.0)
    manifest = save_scalar_time_series(series, tmp_path / "bad_schema.json")

    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["schema_version"] = SCALAR_TIME_SERIES_SCHEMA_VERSION - 1
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported ScalarTimeSeries schema_version"):
        load_scalar_time_series(manifest)


def test_load_rejects_missing_npz_sidecar(tmp_path: Path) -> None:
    """Load should fail clearly when NPZ sidecar is missing."""
    series = ScalarTimeSeries.from_values(values=[1.0], start_frame=0, timestep_ps=1.0)
    manifest = save_scalar_time_series(series, tmp_path / "missing_npz.json")
    manifest.with_suffix(".npz").unlink()

    with pytest.raises(ValueError, match="NPZ sidecar not found"):
        load_scalar_time_series(manifest)


def test_load_rejects_corrupt_npz_sidecar(tmp_path: Path) -> None:
    """Load should fail clearly for corrupt NPZ sidecar content."""
    series = ScalarTimeSeries.from_values(values=[1.0], start_frame=0, timestep_ps=1.0)
    manifest = save_scalar_time_series(series, tmp_path / "corrupt_npz.json")
    npz_path = manifest.with_suffix(".npz")
    npz_path.write_text("not-an-npz", encoding="utf-8")

    with pytest.raises(ValueError, match="Failed to load ScalarTimeSeries sidecar"):
        load_scalar_time_series(manifest)


def test_load_rejects_missing_array_key_payload(tmp_path: Path) -> None:
    """Load should fail when array_keys references missing NPZ arrays."""
    series = ScalarTimeSeries.from_values(values=[1.0], start_frame=0, timestep_ps=1.0)
    manifest = save_scalar_time_series(series, tmp_path / "missing_array_key.json")

    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["array_keys"] = ["missing_extra"]
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="missing array for manifest array_keys entry"):
        load_scalar_time_series(manifest)


def test_load_rejects_malformed_array_keys_type(tmp_path: Path) -> None:
    """Load should fail when array_keys has malformed structure."""
    series = ScalarTimeSeries.from_values(values=[1.0], start_frame=0, timestep_ps=1.0)
    manifest = save_scalar_time_series(series, tmp_path / "bad_array_keys.json")

    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["array_keys"] = {"bad": "shape"}
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="array_keys must be a list"):
        load_scalar_time_series(manifest)
