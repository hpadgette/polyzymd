"""Result models for the water_count plugin."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = 2


class JSONPersistenceMixin:
    """Provide JSON save/load helpers for Pydantic result models."""

    def save(self, path: str | Path) -> Path:
        """Persist model to JSON file."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.model_dump(mode="json"), indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: str | Path):
        """Load model instance from JSON file."""
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.model_validate(payload)


class WaterCountRunReplicateResult(BaseModel):
    """Per-run replicate result for water_count."""

    label: str
    selection: str
    water_selection: str
    cutoff: float
    series_manifest: str
    mean: float | None
    n_frames: int
    n_effective: float
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")


class WaterCountReplicateResult(JSONPersistenceMixin, BaseModel):
    """Top-level per-replicate result for water_count."""

    schema_version: int = SCHEMA_VERSION
    analysis_name: str = "water_count"
    replicate: int
    config_hash: str
    settings_fingerprint: str
    artifact_manifest: str | None = None
    runs: dict[str, WaterCountRunReplicateResult]
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")

    @field_validator("schema_version")
    @classmethod
    def _validate_schema_version(cls, value: int) -> int:
        if value != SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported water_count replicate schema_version={value}; expected {SCHEMA_VERSION}"
            )
        return value


class WaterCountRunAggregatedResult(BaseModel):
    """Per-run aggregated result for water_count."""

    label: str
    selection: str
    water_selection: str
    cutoff: float
    mean: float | None
    sem: float | None
    n_replicates: int
    replicate_values: list[float | None]
    replicate_n_effective: list[float]
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")


class WaterCountAggregatedResult(JSONPersistenceMixin, BaseModel):
    """Top-level aggregated result for water_count."""

    schema_version: int = SCHEMA_VERSION
    analysis_name: str = "water_count"
    config_hash: str
    settings_fingerprint: str
    runs: dict[str, WaterCountRunAggregatedResult]
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="forbid")

    @field_validator("schema_version")
    @classmethod
    def _validate_schema_version(cls, value: int) -> int:
        if value != SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported water_count aggregate schema_version={value}; expected {SCHEMA_VERSION}"
            )
        return value
