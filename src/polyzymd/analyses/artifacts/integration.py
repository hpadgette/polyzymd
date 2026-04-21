"""Integration helpers to attach artifact manifests to lifecycle outputs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .manifest import ArtifactEntry, ArtifactManifest

_TABULAR_EXTENSIONS = {".json", ".yaml", ".yml"}
_DENSE_EXTENSIONS = {".npy", ".npz"}
_CSV_EXTENSIONS = {".csv", ".tsv"}


def _to_plain(result: Any) -> Any:
    """Convert result objects into plain Python structures."""
    if isinstance(result, BaseModel):
        return result.model_dump(mode="json")
    if isinstance(result, dict):
        return {k: _to_plain(v) for k, v in result.items()}
    if isinstance(result, (list, tuple)):
        return [_to_plain(v) for v in result]
    return result


def _discover_sidecar_paths(payload: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Discover sidecar-like file paths from plain payload data."""
    matches: list[tuple[str, str]] = []

    if isinstance(payload, dict):
        for key, value in payload.items():
            nested_key = f"{prefix}.{key}" if prefix else key
            if isinstance(value, str) and key.endswith("_path"):
                matches.append((nested_key, value))
            else:
                matches.extend(_discover_sidecar_paths(value, nested_key))
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            nested_key = f"{prefix}[{index}]"
            matches.extend(_discover_sidecar_paths(value, nested_key))

    return matches


def _entry_kind_from_suffix(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in _DENSE_EXTENSIONS:
        return "dense_numeric"
    if suffix in _CSV_EXTENSIONS:
        return "metric_table"
    if suffix in _TABULAR_EXTENSIONS:
        return "metric_table"
    return "metric_table"


def write_artifact_manifest(
    *,
    analysis_name: str,
    stage: str,
    result: Any,
    result_path: Path,
    condition_label: str | None,
    replicate: int | None,
    settings_fingerprint: str | None,
    dependency_fingerprint: str | None = None,
) -> Path:
    """Write artifact manifest for one lifecycle stage output.

    Parameters
    ----------
    analysis_name : str
        Analysis plugin name.
    stage : str
        Lifecycle stage name.
    result : Any
        Stage result object.
    result_path : Path
        Canonical result JSON path.
    condition_label : str | None
        Condition label when stage is condition-scoped.
    replicate : int | None
        Replicate index for replicate-stage outputs.
    settings_fingerprint : str | None
        Settings fingerprint for cache identity.
    dependency_fingerprint : str | None, optional
        Fingerprint encoding dependency cache identities.

    Returns
    -------
    Path
        Written manifest path.
    """
    manifest_path = result_path.parent / "artifact_manifest.json"
    plain = _to_plain(result)

    artifacts: list[ArtifactEntry] = [
        ArtifactEntry(
            key="result",
            kind="metric_table",
            path=result_path.name,
            format="json",
            metadata={"stage": stage},
        )
    ]

    for key, raw_path in _discover_sidecar_paths(plain):
        sidecar = Path(raw_path)
        if not sidecar.exists():
            continue
        try:
            rel = sidecar.relative_to(result_path.parent)
        except ValueError:
            continue
        artifacts.append(
            ArtifactEntry(
                key=key,
                kind=_entry_kind_from_suffix(sidecar),
                path=str(rel),
                format=sidecar.suffix.lstrip("."),
            )
        )

    manifest = ArtifactManifest(
        analysis=analysis_name,
        stage=stage,  # type: ignore[arg-type]
        condition_label=condition_label,
        replicate=replicate,
        settings_fingerprint=settings_fingerprint,
        dependency_fingerprint=dependency_fingerprint,
        artifacts=artifacts,
    )
    return manifest.save(manifest_path)
