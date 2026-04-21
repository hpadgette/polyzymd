"""Artifact persistence service for analysis sidecars."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np

from .manifest import ArtifactEntry, ArtifactManifest


class ArtifactStore:
    """Write and load analysis artifacts in a standardized way.

    Parameters
    ----------
    root : Path
        Root directory for relative artifact paths.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve_manifest_path(self, manifest_path: str | Path) -> Path:
        """Resolve a manifest path relative to store root when needed."""
        candidate = Path(manifest_path)
        if candidate.is_absolute():
            return candidate
        return self.root / candidate

    @staticmethod
    def _resolve_entry_path(entry: ArtifactEntry, base_dir: Path) -> Path:
        """Resolve an artifact path against a manifest directory."""
        artifact = Path(entry.path)
        if artifact.is_absolute():
            return artifact
        return base_dir / artifact

    def save_dense_numeric(
        self,
        *,
        key: str,
        values: np.ndarray,
        axes: list[str],
        metadata: dict[str, Any] | None = None,
    ) -> ArtifactEntry:
        """Persist a dense numeric tensor in NPY format."""
        rel = Path(f"{key}.npy")
        np.save(self.root / rel, np.asarray(values))
        return ArtifactEntry(
            key=key,
            kind="dense_numeric",
            path=str(rel),
            format="npy",
            axes=list(axes),
            metadata={} if metadata is None else metadata,
        )

    def save_categorical(
        self,
        *,
        key: str,
        values: np.ndarray,
        axes: list[str],
        categories: list[str],
        metadata: dict[str, Any] | None = None,
    ) -> ArtifactEntry:
        """Persist a categorical tensor and category labels."""
        rel = Path(f"{key}.npy")
        np.save(self.root / rel, np.asarray(values))
        payload = {"categories": categories}
        (self.root / f"{key}.categories.json").write_text(
            json.dumps(payload, indent=2),
            encoding="utf-8",
        )
        merged = {} if metadata is None else dict(metadata)
        merged["categories_file"] = f"{key}.categories.json"
        return ArtifactEntry(
            key=key,
            kind="categorical",
            path=str(rel),
            format="npy",
            axes=list(axes),
            metadata=merged,
        )

    def save_table(
        self,
        *,
        key: str,
        rows: list[dict[str, Any]],
        kind: str,
        columns: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ArtifactEntry:
        """Persist an event or metric table in CSV format."""
        if kind not in {"sparse_events", "metric_table"}:
            raise ValueError(f"Unsupported table artifact kind: {kind}")

        resolved_columns = columns
        if resolved_columns is None:
            resolved_columns = sorted({k for row in rows for k in row.keys()})

        rel = Path(f"{key}.csv")
        target = self.root / rel
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=resolved_columns)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)

        return ArtifactEntry(
            key=key,
            kind=kind,  # type: ignore[arg-type]
            path=str(rel),
            format="csv",
            columns=resolved_columns,
            metadata={} if metadata is None else metadata,
        )

    def load(self, entry: ArtifactEntry, *, base_dir: Path | None = None) -> Any:
        """Load one artifact entry using its primitive metadata."""
        resolved_base = self.root if base_dir is None else Path(base_dir)
        path = self._resolve_entry_path(entry, resolved_base)
        if entry.format == "npy":
            return np.load(path, allow_pickle=False)
        if entry.format == "npz":
            return np.load(path, allow_pickle=False)
        if entry.format == "json":
            return json.loads(path.read_text(encoding="utf-8"))
        if entry.format == "json+npz":
            from polyzymd.analyses.shared.scalar_series import load_scalar_time_series

            return load_scalar_time_series(path)
        if entry.format == "csv":
            with path.open("r", encoding="utf-8", newline="") as handle:
                return list(csv.DictReader(handle))
        raise ValueError(f"Unsupported artifact format: {entry.format}")

    def load_manifest(self, manifest_path: str | Path) -> ArtifactManifest:
        """Load an artifact manifest from disk.

        Parameters
        ----------
        manifest_path : str | Path
            Path to ``artifact_manifest.json``.

        Returns
        -------
        ArtifactManifest
            Parsed manifest model.
        """
        return ArtifactManifest.load(self._resolve_manifest_path(manifest_path))

    def load_by_key(self, manifest_path: str | Path, key: str) -> Any:
        """Load one artifact referenced by key in a manifest.

        Parameters
        ----------
        manifest_path : str | Path
            Manifest path.
        key : str
            Artifact key to load.

        Returns
        -------
        Any
            Loaded artifact payload.

        Raises
        ------
        KeyError
            If the manifest has no entry with the given key.
        """
        resolved_manifest = self._resolve_manifest_path(manifest_path)
        manifest = self.load_manifest(resolved_manifest)
        manifest_dir = resolved_manifest.parent
        for entry in manifest.artifacts:
            if entry.key == key:
                return self.load(entry, base_dir=manifest_dir)
        raise KeyError(f"Artifact key not found in manifest: {key}")

    def load_all(self, manifest_path: str | Path) -> dict[str, Any]:
        """Load all artifacts referenced by a manifest.

        Parameters
        ----------
        manifest_path : str | Path
            Manifest path.

        Returns
        -------
        dict[str, Any]
            Mapping of artifact key to loaded payload.
        """
        resolved_manifest = self._resolve_manifest_path(manifest_path)
        manifest = self.load_manifest(resolved_manifest)
        manifest_dir = resolved_manifest.parent
        return {entry.key: self.load(entry, base_dir=manifest_dir) for entry in manifest.artifacts}
