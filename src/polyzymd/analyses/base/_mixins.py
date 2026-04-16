"""Lightweight persistence mixins for Pydantic result models.

See :class:`JSONPersistenceMixin` for the public API.
"""

from __future__ import annotations

from pathlib import Path
from typing import Self


class JSONPersistenceMixin:
    """Mixin adding ``save(path)`` / ``load(cls, path)`` to a Pydantic model.

    Lighter-weight alternative to
    :class:`polyzymd.analyses._results_base.BaseAnalysisResult` for Pydantic
    models that need JSON persistence but do **not** need the full
    ``BaseAnalysisResult`` machinery (``analysis_type``, ``config_hash``,
    ``replicate``, ``summary()``, etc.).

    Typical users are comparison result containers and nested data models —
    classes where ``BaseAnalysisResult``'s required ``summary()`` and
    ``analysis_type`` ClassVar are not a natural fit.

    Usage
    -----
    Combine with ``pydantic.BaseModel`` in the class bases. The mixin must
    appear in an MRO that also resolves ``model_dump_json`` and
    ``model_validate_json`` (i.e. the class must ultimately subclass
    ``BaseModel``)::

        class MyResult(JSONPersistenceMixin, BaseModel):
            metric: str
            value: float

        result = MyResult(metric="rmsf", value=1.5)
        result.save("out.json")
        loaded = MyResult.load("out.json")

    Notes
    -----
    ``save()`` writes via ``model_dump_json(indent=2)`` and creates parent
    directories as needed. ``load()`` reconstructs via
    ``model_validate_json()``. Both operations are UTF-8 and round-trip any
    Pydantic-serializable field type.
    """

    def save(self, path: Path | str) -> Path:
        """Write this model to JSON. Creates parent directories.

        Parameters
        ----------
        path : Path | str
            Output file path.

        Returns
        -------
        Path
            Path to the written file.
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2))  # type: ignore[attr-defined]
        return path

    @classmethod
    def load(cls, path: Path | str) -> Self:
        """Load a model instance from a JSON file.

        Parameters
        ----------
        path : Path | str
            Path to a JSON file written by :meth:`save` or any other
            ``model_dump_json``-compatible writer.

        Returns
        -------
        Self
            Reconstructed model instance.
        """
        path = Path(path)
        return cls.model_validate_json(path.read_text())  # type: ignore[attr-defined]
