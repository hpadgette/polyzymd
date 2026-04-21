"""Scalar time-series value type and sidecar I/O helpers.

This module provides a small, typed value object for per-frame scalar
observables and sidecar persistence helpers:

- JSON manifest: metadata and JSON-safe extras
- NPZ sidecar: frame-aligned arrays and array-like extras

The type is intentionally minimal and does not encode plugin lifecycle behavior.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

SCALAR_TIME_SERIES_SCHEMA_VERSION = 1


def _is_json_safe(value: Any) -> bool:
    """Return True when *value* is JSON-safe.

    Parameters
    ----------
    value : Any
        Value to validate.

    Returns
    -------
    bool
        True when the value can be represented in strict JSON.
    """
    if value is None:
        return True
    if isinstance(value, bool):
        return True
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, str):
        return True
    if isinstance(value, list):
        return all(_is_json_safe(item) for item in value)
    if isinstance(value, dict):
        return all(isinstance(k, str) and _is_json_safe(v) for k, v in value.items())
    return False


def _is_npz_serializable_array_like(value: Any) -> bool:
    """Return True when *value* can be safely stored in NPZ.

    Parameters
    ----------
    value : Any
        Value to test.

    Returns
    -------
    bool
        True when convertible to a non-object NumPy array and savable via
        ``numpy.savez``.
    """
    try:
        import numpy as np
    except ImportError:
        return False

    try:
        array = np.asarray(value)
    except (TypeError, ValueError):
        return False

    if array.dtype == object:
        return False
    return True


def _split_extras_for_storage(
    extras: dict[str, object],
) -> tuple[dict[str, object], dict[str, object]]:
    """Split extras into JSON-safe and NPZ-backed mappings.

    Parameters
    ----------
    extras : dict[str, object]
        Extras payload from :class:`ScalarTimeSeries`.

    Returns
    -------
    tuple[dict[str, object], dict[str, object]]
        ``(extras_json, extras_arrays)``.
    """
    extras_json: dict[str, object] = {}
    extras_arrays: dict[str, object] = {}

    for key, value in extras.items():
        if _is_json_safe(value):
            extras_json[key] = value
            continue
        if _is_npz_serializable_array_like(value):
            extras_arrays[key] = value
            continue
        raise ValueError(
            f"Extra {key!r} must be JSON-safe or NPZ-serializable array-like, got {type(value)!r}."
        )

    return extras_json, extras_arrays


class ScalarTimeSeries(BaseModel):
    """Typed container for a scalar trajectory time series.

    Parameters
    ----------
    values : list[float]
        Per-frame scalar values.
    start_frame : int
        Zero-based index of the first frame represented in ``values``.
    timestep_ps : float
        Frame spacing in picoseconds.
    time_ps : list[float] | None, optional
        Explicit per-frame time axis in picoseconds.
    frame_indices : list[int] | None, optional
        Explicit frame indices corresponding to ``values``.
    value_unit : str | None, optional
        Unit label for values.
    extras : dict[str, object], optional
        Optional additional diagnostics and sidecar payloads.
    metadata : dict[str, object], optional
        Optional JSON-safe scalar metadata.
    """

    values: list[float]
    start_frame: int
    timestep_ps: float
    time_ps: list[float] | None = None
    frame_indices: list[int] | None = None
    value_unit: str | None = None
    extras: dict[str, object] = Field(default_factory=dict)
    metadata: dict[str, object] = Field(default_factory=dict)

    @field_validator("values")
    @classmethod
    def _validate_values(cls, values: list[float]) -> list[float]:
        if len(values) == 0:
            raise ValueError("values must be non-empty")
        return values

    @field_validator("start_frame")
    @classmethod
    def _validate_start_frame(cls, start_frame: int) -> int:
        if start_frame < 0:
            raise ValueError("start_frame must be >= 0")
        return start_frame

    @field_validator("timestep_ps")
    @classmethod
    def _validate_timestep_ps(cls, timestep_ps: float) -> float:
        if timestep_ps <= 0:
            raise ValueError("timestep_ps must be > 0")
        return timestep_ps

    @field_validator("time_ps")
    @classmethod
    def _validate_time_ps_monotonic(cls, time_ps: list[float] | None) -> list[float] | None:
        if time_ps is None:
            return None
        if any(b < a for a, b in zip(time_ps, time_ps[1:])):
            raise ValueError("time_ps must be monotonic non-decreasing")
        return time_ps

    @field_validator("frame_indices")
    @classmethod
    def _validate_frame_indices(cls, frame_indices: list[int] | None) -> list[int] | None:
        if frame_indices is None:
            return None
        if any(not isinstance(index, int) for index in frame_indices):
            raise ValueError("frame_indices must contain integers")
        if any(b <= a for a, b in zip(frame_indices, frame_indices[1:])):
            raise ValueError("frame_indices must be strictly increasing")
        return frame_indices

    @field_validator("extras")
    @classmethod
    def _validate_extras(cls, extras: dict[str, object]) -> dict[str, object]:
        for key, value in extras.items():
            if not isinstance(key, str) or key.strip() == "":
                raise ValueError("extras keys must be non-empty strings")
            if _is_json_safe(value):
                continue
            if _is_npz_serializable_array_like(value):
                continue
            raise ValueError(
                f"extra {key!r} must be JSON-safe or NPZ-serializable array-like, got {type(value)!r}"
            )
        return extras

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, metadata: dict[str, object]) -> dict[str, object]:
        if not _is_json_safe(metadata):
            raise ValueError("metadata must be JSON-safe")
        return metadata

    @model_validator(mode="after")
    def _validate_axis_lengths(self) -> ScalarTimeSeries:
        n_values = len(self.values)
        if self.time_ps is not None and len(self.time_ps) != n_values:
            raise ValueError("time_ps length must match values length")
        if self.frame_indices is not None and len(self.frame_indices) != n_values:
            raise ValueError("frame_indices length must match values length")

        if self.frame_indices is not None and self.frame_indices[0] != self.start_frame:
            raise ValueError(
                "start_frame must equal frame_indices[0] when frame_indices are provided"
            )

        if self.frame_indices is None:
            implied_times = [
                float(self.start_frame + offset) * float(self.timestep_ps)
                for offset in range(n_values)
            ]
        else:
            implied_times = [float(frame) * float(self.timestep_ps) for frame in self.frame_indices]

        if self.time_ps is not None:
            for observed, expected in zip(self.time_ps, implied_times):
                if not math.isclose(observed, expected, rel_tol=0.0, abs_tol=1e-9):
                    raise ValueError(
                        "time_ps must match frame_indices*timestep_ps or contiguous implied times"
                    )
        return self

    @classmethod
    def from_values(
        cls,
        values: list[float],
        *,
        start_frame: int,
        timestep_ps: float,
        time_ps: list[float] | None = None,
        frame_indices: list[int] | None = None,
        value_unit: str | None = None,
        extras: dict[str, object] | None = None,
        metadata: dict[str, object] | None = None,
    ) -> ScalarTimeSeries:
        """Construct a :class:`ScalarTimeSeries` from raw arrays.

        Parameters
        ----------
        values : list[float]
            Per-frame scalar values.
        start_frame : int
            Zero-based start frame index.
        timestep_ps : float
            Frame spacing in picoseconds.
        time_ps : list[float] | None, optional
            Explicit time axis in picoseconds.
        frame_indices : list[int] | None, optional
            Explicit frame indices.
        value_unit : str | None, optional
            Unit label for values.
        extras : dict[str, object] | None, optional
            Additional sidecar payload.
        metadata : dict[str, object] | None, optional
            Additional JSON-safe metadata.

        Returns
        -------
        ScalarTimeSeries
            Validated scalar time-series model.
        """
        return cls(
            values=values,
            start_frame=start_frame,
            timestep_ps=timestep_ps,
            time_ps=time_ps,
            frame_indices=frame_indices,
            value_unit=value_unit,
            extras={} if extras is None else extras,
            metadata={} if metadata is None else metadata,
        )


def save_scalar_time_series(series: ScalarTimeSeries, manifest_path: Path) -> Path:
    """Save a :class:`ScalarTimeSeries` manifest + NPZ sidecar.

    Parameters
    ----------
    series : ScalarTimeSeries
        Series to persist.
    manifest_path : Path
        Target manifest path. Output is normalized to ``<stem>.json`` and
        sidecar is written as ``<stem>.npz`` in the same directory.

    Returns
    -------
    Path
        Path to the written manifest JSON file.
    """
    import numpy as np

    manifest = Path(manifest_path)
    manifest = manifest.with_suffix(".json")
    npz_path = manifest.with_suffix(".npz")

    extras_json, extras_arrays = _split_extras_for_storage(series.extras)

    npz_payload: dict[str, object] = {
        "values": np.asarray(series.values, dtype=float),
    }
    if series.time_ps is not None:
        npz_payload["time_ps"] = np.asarray(series.time_ps, dtype=float)
    if series.frame_indices is not None:
        npz_payload["frame_indices"] = np.asarray(series.frame_indices, dtype=int)

    array_keys = sorted(extras_arrays)
    for key in array_keys:
        npz_payload[f"extra__{key}"] = np.asarray(extras_arrays[key])

    np.savez(npz_path, **npz_payload)

    manifest_payload = {
        "schema_version": SCALAR_TIME_SERIES_SCHEMA_VERSION,
        "start_frame": series.start_frame,
        "timestep_ps": series.timestep_ps,
        "value_unit": series.value_unit,
        "metadata": series.metadata,
        "extras_json": extras_json,
        "npz_filename": npz_path.name,
        "array_keys": array_keys,
    }
    manifest.write_text(json.dumps(manifest_payload, indent=2, sort_keys=True), encoding="utf-8")

    return manifest


def load_scalar_time_series(manifest_path: Path) -> ScalarTimeSeries:
    """Load a :class:`ScalarTimeSeries` from manifest + NPZ sidecar.

    Parameters
    ----------
    manifest_path : Path
        Manifest path to load.

    Returns
    -------
    ScalarTimeSeries
        Reconstructed scalar series model.
    """
    import numpy as np

    manifest = Path(manifest_path).with_suffix(".json")

    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"ScalarTimeSeries manifest not found: {manifest}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed ScalarTimeSeries manifest JSON: {manifest}") from exc

    if not isinstance(payload, dict):
        raise ValueError(f"Malformed ScalarTimeSeries manifest structure: {manifest}")

    schema_version = payload.get("schema_version")
    if schema_version != SCALAR_TIME_SERIES_SCHEMA_VERSION:
        raise ValueError(
            "Unsupported ScalarTimeSeries schema_version: "
            f"{schema_version!r}. Supported version: {SCALAR_TIME_SERIES_SCHEMA_VERSION}"
        )

    required_fields = {
        "start_frame",
        "timestep_ps",
        "npz_filename",
        "array_keys",
        "extras_json",
        "metadata",
    }
    missing = sorted(field for field in required_fields if field not in payload)
    if missing:
        raise ValueError(f"Malformed ScalarTimeSeries manifest missing required fields: {missing}")

    npz_filename = payload["npz_filename"]
    if not isinstance(npz_filename, str) or npz_filename.strip() == "":
        raise ValueError(
            "Malformed ScalarTimeSeries manifest: npz_filename must be a non-empty string"
        )

    extras_json = payload["extras_json"]
    if not isinstance(extras_json, dict):
        raise ValueError("Malformed ScalarTimeSeries manifest: extras_json must be a mapping")

    metadata = payload["metadata"]
    if not isinstance(metadata, dict):
        raise ValueError("Malformed ScalarTimeSeries manifest: metadata must be a mapping")

    array_keys = payload["array_keys"]
    if not isinstance(array_keys, list) or any(
        not isinstance(key, str) or key.strip() == "" for key in array_keys
    ):
        raise ValueError(
            "Malformed ScalarTimeSeries manifest: array_keys must be a list of non-empty strings"
        )

    npz_path = manifest.parent / npz_filename
    try:
        with np.load(npz_path, allow_pickle=False) as data:
            if "values" not in data.files:
                raise ValueError("Malformed ScalarTimeSeries NPZ: missing required 'values' array")

            values = data["values"].astype(float).tolist()
            time_ps = data["time_ps"].astype(float).tolist() if "time_ps" in data.files else None
            frame_indices = (
                data["frame_indices"].astype(int).tolist()
                if "frame_indices" in data.files
                else None
            )

            extras: dict[str, object] = dict(extras_json)
            for key in array_keys:
                npz_key = f"extra__{key}"
                if npz_key not in data.files:
                    raise ValueError(
                        "Malformed ScalarTimeSeries NPZ: missing array for manifest "
                        f"array_keys entry {key!r}"
                    )
                extras[key] = data[npz_key].tolist()
    except FileNotFoundError as exc:
        raise ValueError(f"ScalarTimeSeries NPZ sidecar not found: {npz_path}") from exc
    except OSError as exc:
        raise ValueError(f"Corrupt ScalarTimeSeries NPZ sidecar: {npz_path}") from exc
    except ValueError as exc:
        raise ValueError(f"Failed to load ScalarTimeSeries sidecar {npz_path}: {exc}") from exc

    return ScalarTimeSeries.from_values(
        values=values,
        start_frame=int(payload["start_frame"]),
        timestep_ps=float(payload["timestep_ps"]),
        time_ps=time_ps,
        frame_indices=frame_indices,
        value_unit=payload.get("value_unit"),
        extras=extras,
        metadata=payload.get("metadata", {}),
    )
