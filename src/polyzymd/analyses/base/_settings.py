"""Shared Settings superclasses for the analysis plugin system.

This module provides two Pydantic models that plugin Settings should
compose or inherit from:

- :class:`BaseAnalysisSettings` — fields every analysis needs (selection,
  equilibration window, alpha). Exists so plugins do not reinvent these
  three fields (and so ``extra="forbid"`` is applied uniformly, catching
  YAML typos at validation time).
- :class:`BaseRunSettings` — one named "run" inside a multi-run analysis.
  A run is an independently-parameterized application of the same
  analysis (e.g. RMSD of CA atoms vs. RMSD of the backbone). Plugin
  authors subclass to add run-level scientific parameters.

See :class:`ScalarTimeSeriesAnalysis` for how these models compose with
a shape-specific base class.

Design notes
------------
- Does **not** inherit from :class:`BasePlotSettings` (in ``_contexts.py``);
  that class is an unrelated marker for plot-only settings.
- ``equilibration: Literal["auto"] | str`` — the ``"auto"`` sentinel is
  resolved by the framework during ``compute_replicate``, not at
  validation time. Phase B1 will wire ``"auto"`` to
  ``pymbar.timeseries.detect_equilibration``; until then the framework
  falls back to current default behavior.
- ``extra="forbid"`` is deliberate. Unknown keys in YAML are a
  long-standing onboarding gotcha; we prefer a loud validation error
  over silent silent ignores.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BaseAnalysisSettings(BaseModel):
    """Fields shared by all analysis ``Settings`` models.

    Plugin ``Settings`` classes should subclass this directly, or subclass
    one of the shape-specific Settings models (e.g.
    :class:`ScalarTimeSeriesSettings`) which already inherit from it.

    Attributes
    ----------
    selection : str
        MDAnalysis selection string identifying atoms to analyze.
        Default ``"protein"``.
    equilibration : ``Literal["auto"]`` | str
        Equilibration window. ``"auto"`` will use
        ``pymbar.timeseries.detect_equilibration`` per replicate
        (wired in Phase B1). Explicit values like ``"10ns"`` or
        ``"50000"`` skip automatic detection.
    alpha : float
        Significance threshold for hypothesis tests (applied after FDR
        correction where relevant). Must satisfy ``0 < alpha < 1``.
        Default ``0.05``.
    """

    selection: str = "protein"

    equilibration: Literal["auto"] | str = "auto"

    alpha: float = Field(default=0.05, gt=0, lt=1)

    model_config = ConfigDict(extra="forbid")


class BaseRunSettings(BaseModel):
    """One named run within a multi-run analysis.

    A "run" is an independently-parameterized application of the same
    analysis. Each run emits its own per-frame scalar (under
    :class:`ScalarTimeSeriesAnalysis`) and gets its own comparison
    across conditions.

    Plugin authors subclass this to add run-level scientific parameters
    (e.g. ``reference_frame`` for RMSD, ``calculation_mode`` for Rg).

    Attributes
    ----------
    label : str
        Short unique identifier. Used in cache filenames, plot legends,
        and comparison-table rows. Must be non-empty.
    selection : str
        MDAnalysis selection string for this run. Overrides the
        analysis-level ``Settings.selection`` when the run is active.
        Default ``"protein"``.
    """

    label: str = Field(..., min_length=1)

    selection: str = "protein"

    model_config = ConfigDict(extra="forbid")
