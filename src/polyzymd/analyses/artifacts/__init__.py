"""Artifact primitives and persistence helpers for analyses.

This package provides a lightweight data/artifact layer that supports
multiple primitive types instead of a single universal tensor abstraction.
"""

from .integration import write_artifact_manifest
from .manifest import ArtifactEntry, ArtifactManifest
from .store import ArtifactStore

__all__ = [
    "ArtifactEntry",
    "ArtifactManifest",
    "ArtifactStore",
    "write_artifact_manifest",
]
