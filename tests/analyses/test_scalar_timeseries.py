"""Tests for :mod:`polyzymd.analyses.base._scalar_timeseries`.

Covers the ScalarTimeSeriesAnalysis template: Settings validation, abstract
enforcement, end-to-end ``compute_replicate`` + ``aggregate`` +
``extract_metrics`` on a synthetic plugin, multi-run orchestration,
equilibration trimming, cache roundtrip, and NaN-safe aggregation.

Design note
-----------
The base imports ``TrajectoryLoader`` and the config-hash helpers at module
scope so tests can monkeypatch them without pulling in MDAnalysis or the
real ``SimulationConfig`` schema.
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest
from pydantic import Field, ValidationError

from polyzymd.analyses.base._metrics import MetricValue
from polyzymd.analyses.base._scalar_timeseries import (
    RunAggregatedResult,
    RunReplicateResult,
    ScalarTimeSeriesAggregated,
    ScalarTimeSeriesAnalysis,
    ScalarTimeSeriesReplicateResult,
    ScalarTimeSeriesSettings,
)
from polyzymd.analyses.base._settings import BaseRunSettings
from tests._support.analysis_testkit import (
    FakeUniverse,
    make_aggregate_context,
    make_replicate_context,
    patch_trajectory_loader,
)

# ---------------------------------------------------------------------------
# Fake plugin — a ScalarTimeSeriesAnalysis subclass that just returns the
# frame index (offset by a run-specific constant for multi-run checks).
# ---------------------------------------------------------------------------


class _FrameIndexRunSettings(BaseRunSettings):
    offset: float = 0.0


class _FrameIndexSettings(ScalarTimeSeriesSettings):
    runs: list[_FrameIndexRunSettings] = Field(
        default_factory=lambda: [_FrameIndexRunSettings(label="default", selection="protein")]
    )


class _FrameIndexAnalysis(ScalarTimeSeriesAnalysis):
    """Returns ``frame_index + run.offset`` for every frame.

    Deterministic, zero-dependency, ideal for verifying the framework's
    orchestration without exercising MDAnalysis arithmetic.
    """

    name: ClassVar[str] = "frame_index"
    Settings: ClassVar[type] = _FrameIndexSettings

    def __init__(self) -> None:
        super().__init__()
        self.setup_calls: list[tuple[int | None, str]] = []

    def setup_run(self, atoms, run, ctx):  # type: ignore[override]
        self.setup_calls.append((getattr(ctx, "replicate", None), run.label))

    def compute_scalar_per_frame(self, atoms, frame_index, run):  # type: ignore[override]
        return float(frame_index) + float(run.offset)


# ---------------------------------------------------------------------------
# Shared fixture: stub out config-hash helpers so tests don't need a real
# SimulationConfig schema.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _stub_hashes(monkeypatch):
    monkeypatch.setattr(
        "polyzymd.analyses.base._scalar_timeseries.compute_config_hash",
        lambda cfg: "deadbeefcafebabe",
    )
    # _check_cache does a lazy `from ... import validate_config_hash` — patch at source.
    monkeypatch.setattr(
        "polyzymd.analyses.shared.config_hash.validate_config_hash",
        lambda stored, current: True,
    )
    # settings_fingerprint is still real — we want to verify it matches.


# ---------------------------------------------------------------------------
# Settings validation
# ---------------------------------------------------------------------------


class TestScalarTimeSeriesSettings:
    def test_default_runs_non_empty_and_labeled(self):
        s = ScalarTimeSeriesSettings()
        assert len(s.runs) == 1
        assert s.runs[0].label == "default"

    def test_empty_runs_rejected(self):
        with pytest.raises(ValidationError, match="must be non-empty"):
            ScalarTimeSeriesSettings(runs=[])

    def test_duplicate_run_labels_rejected(self):
        with pytest.raises(ValidationError, match="unique"):
            ScalarTimeSeriesSettings(runs=[BaseRunSettings(label="a"), BaseRunSettings(label="a")])

    def test_extra_fields_forbidden(self):
        with pytest.raises(ValidationError):
            ScalarTimeSeriesSettings(unknown_field=1)  # type: ignore[call-arg]

    def test_aggregation_literal(self):
        with pytest.raises(ValidationError):
            ScalarTimeSeriesSettings(aggregation="bogus")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Abstract enforcement
# ---------------------------------------------------------------------------


class TestAbstractEnforcement:
    def test_cannot_instantiate_base_directly(self):
        with pytest.raises(TypeError):
            ScalarTimeSeriesAnalysis()  # type: ignore[abstract]

    def test_subclass_missing_hook_cannot_instantiate(self):
        class _Incomplete(ScalarTimeSeriesAnalysis):
            name: ClassVar[str] = "incomplete"

        with pytest.raises(TypeError):
            _Incomplete()  # type: ignore[abstract]

    def test_concrete_subclass_instantiates(self):
        assert isinstance(_FrameIndexAnalysis(), ScalarTimeSeriesAnalysis)


# ---------------------------------------------------------------------------
# compute_replicate end-to-end
# ---------------------------------------------------------------------------


class TestComputeReplicate:
    def _ctx(self, tmp_path: Path, *, equilibration="0ns", recompute=False, settings=None):
        return make_replicate_context(
            replicate=1,
            output_dir=tmp_path,
            equilibration=equilibration,
            recompute=recompute,
            settings=settings if settings is not None else _FrameIndexSettings(),
        )

    def test_single_run_per_frame_values_and_mean(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=5)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        ctx = self._ctx(tmp_path)

        result = analysis.compute_replicate(ctx, replicate=1)

        assert isinstance(result, ScalarTimeSeriesReplicateResult)
        assert result.replicate == 1
        assert len(result.runs) == 1
        run = result.runs[0]
        assert run.run_label == "default"
        assert run.per_frame_values == [0.0, 1.0, 2.0, 3.0, 4.0]
        assert run.per_replicate_value == pytest.approx(2.0)  # mean
        assert run.equilibration_frames == 0

    def test_multi_run_each_run_computed(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=4)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        settings = _FrameIndexSettings(
            runs=[
                _FrameIndexRunSettings(label="a", offset=0.0),
                _FrameIndexRunSettings(label="b", offset=10.0),
            ]
        )
        analysis = _FrameIndexAnalysis()
        ctx = self._ctx(tmp_path, settings=settings)

        result = analysis.compute_replicate(ctx, replicate=1)

        labels = [r.run_label for r in result.runs]
        assert labels == ["a", "b"]
        assert result.runs[0].per_frame_values == [0.0, 1.0, 2.0, 3.0]
        assert result.runs[1].per_frame_values == [10.0, 11.0, 12.0, 13.0]
        # setup_run invoked once per (replicate, run)
        assert analysis.setup_calls == [(1, "a"), (1, "b")]

    def test_equilibration_trims_leading_frames(self, tmp_path, monkeypatch):
        # dt=10ps, equilibration="20ps" → start_frame=2
        universe = FakeUniverse(n_atoms=10, n_frames=5, dt=10.0)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        ctx = self._ctx(tmp_path, equilibration="20ps")

        result = analysis.compute_replicate(ctx, replicate=1)

        run = result.runs[0]
        assert run.equilibration_frames == 2
        # local frame_index is 0..2 for the 3 retained frames
        assert run.per_frame_values == [0.0, 1.0, 2.0]

    def test_equilibration_auto_yields_start_frame_zero(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=3)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        ctx = self._ctx(tmp_path, equilibration="auto")

        result = analysis.compute_replicate(ctx, replicate=1)

        assert result.runs[0].equilibration_frames == 0
        assert len(result.runs[0].per_frame_values) == 3

    def test_equilibration_too_long_raises(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=3, dt=10.0)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        # dt=10ps * 3 frames = 30ps total → 100ps is too long
        ctx = self._ctx(tmp_path, equilibration="100ps")

        with pytest.raises(ValueError, match="removed all frames"):
            analysis.compute_replicate(ctx, replicate=1)

    def test_median_aggregation(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=5)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        ctx = self._ctx(tmp_path, settings=_FrameIndexSettings(aggregation="median"))

        result = analysis.compute_replicate(ctx, replicate=1)
        # median of [0,1,2,3,4] = 2.0
        assert result.runs[0].per_replicate_value == pytest.approx(2.0)

    def test_result_is_saved_to_disk(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=4)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        ctx = self._ctx(tmp_path)

        analysis.compute_replicate(ctx, replicate=1)

        assert ctx.result_path is not None
        assert ctx.result_path.exists()
        # Reload via the typed model → fields match
        reloaded = ScalarTimeSeriesReplicateResult.load(ctx.result_path)
        assert reloaded.replicate == 1
        assert reloaded.runs[0].per_frame_values == [0.0, 1.0, 2.0, 3.0]
        assert reloaded.settings_fingerprint  # set to truthy fingerprint

    def test_cache_hit_skips_hook(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=4)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        ctx = self._ctx(tmp_path)

        analysis.compute_replicate(ctx, replicate=1)
        call_count_before = len(universe.selection_calls)

        # Second call with same ctx: cache hit → no new select_atoms, no new setup_run
        analysis2 = _FrameIndexAnalysis()
        result2 = analysis2.compute_replicate(ctx, replicate=1)

        assert isinstance(result2, ScalarTimeSeriesReplicateResult)
        # setup_run was never called on the second analysis
        assert analysis2.setup_calls == []
        # no additional universe selections performed
        assert len(universe.selection_calls) == call_count_before


# ---------------------------------------------------------------------------
# aggregate
# ---------------------------------------------------------------------------


class TestAggregate:
    def _reps(self, values_per_rep_per_run: list[dict[str, list[float]]]):
        """Build list of ScalarTimeSeriesReplicateResult from nested values."""
        out = []
        for i, per_run in enumerate(values_per_rep_per_run, start=1):
            runs = []
            for label, frames in per_run.items():
                finite = [v for v in frames if np.isfinite(v)]
                mean_val = float(np.mean(finite)) if finite else float("nan")
                runs.append(
                    RunReplicateResult(
                        run_label=label,
                        per_frame_values=frames,
                        per_replicate_value=mean_val,
                        equilibration_frames=0,
                        n_effective=float(len(finite)),
                    )
                )
            out.append(
                ScalarTimeSeriesReplicateResult(
                    replicate=i,
                    config_hash="deadbeefcafebabe",
                    settings_fingerprint="abcd1234",
                    runs=runs,
                )
            )
        return out

    def test_aggregate_mean_and_sem_single_run(self, tmp_path):
        analysis = _FrameIndexAnalysis()
        settings = _FrameIndexSettings()
        ctx = make_aggregate_context(
            replicates=(1, 2, 3),
            output_dir=tmp_path,
            settings=settings,
        )
        reps = self._reps(
            [
                {"default": [0.0, 2.0]},  # mean 1.0
                {"default": [2.0, 4.0]},  # mean 3.0
                {"default": [4.0, 6.0]},  # mean 5.0
            ]
        )

        agg = analysis.aggregate(ctx, reps)

        assert isinstance(agg, ScalarTimeSeriesAggregated)
        assert "default" in agg.runs
        run_agg = agg.runs["default"]
        assert run_agg.n_replicates == 3
        assert run_agg.mean == pytest.approx(3.0)
        # SEM of [1,3,5] with ddof=1: std = 2.0, sem = 2/sqrt(3)
        assert run_agg.sem == pytest.approx(2.0 / np.sqrt(3), rel=1e-6)
        assert run_agg.per_replicate_means == [1.0, 3.0, 5.0]

    def test_aggregate_all_nan_run(self, tmp_path):
        analysis = _FrameIndexAnalysis()
        settings = _FrameIndexSettings()
        ctx = make_aggregate_context(replicates=(1, 2), output_dir=tmp_path, settings=settings)
        reps = self._reps(
            [
                {"default": [float("nan")]},
                {"default": [float("nan")]},
            ]
        )

        agg = analysis.aggregate(ctx, reps)

        run_agg = agg.runs["default"]
        assert run_agg.n_replicates == 0
        assert np.isnan(run_agg.mean)
        assert run_agg.sem == 0.0

    def test_aggregate_persists_to_disk(self, tmp_path):
        analysis = _FrameIndexAnalysis()
        settings = _FrameIndexSettings()
        ctx = make_aggregate_context(replicates=(1, 2), output_dir=tmp_path, settings=settings)
        reps = self._reps([{"default": [1.0, 2.0]}, {"default": [3.0, 4.0]}])

        analysis.aggregate(ctx, reps)

        assert ctx.result_path is not None and ctx.result_path.exists()
        reloaded = ScalarTimeSeriesAggregated.load(ctx.result_path)
        assert reloaded.runs["default"].n_replicates == 2

    def test_aggregate_empty_results_raises(self, tmp_path):
        analysis = _FrameIndexAnalysis()
        ctx = make_aggregate_context(
            replicates=(), output_dir=tmp_path, settings=_FrameIndexSettings()
        )
        with pytest.raises(ValueError, match="no replicate results"):
            analysis.aggregate(ctx, [])


# ---------------------------------------------------------------------------
# extract_metrics
# ---------------------------------------------------------------------------


class TestExtractMetrics:
    def _agg(self) -> ScalarTimeSeriesAggregated:
        return ScalarTimeSeriesAggregated(
            runs={
                "a": RunAggregatedResult(
                    run_label="a",
                    mean=1.5,
                    sem=0.1,
                    n_replicates=3,
                    per_replicate_means=[1.4, 1.5, 1.6],
                    per_replicate_n_effective=[10.0, 10.0, 10.0],
                ),
                "b": RunAggregatedResult(
                    run_label="b",
                    mean=2.5,
                    sem=0.2,
                    n_replicates=3,
                    per_replicate_means=[2.3, 2.5, 2.7],
                    per_replicate_n_effective=[10.0, 10.0, 10.0],
                ),
            }
        )

    def test_from_typed_model(self):
        analysis = _FrameIndexAnalysis()
        metrics = analysis.extract_metrics(self._agg())
        assert set(metrics) == {"a", "b"}
        assert all(isinstance(v, MetricValue) for v in metrics.values())
        assert metrics["a"].mean == 1.5
        assert metrics["a"].replicate_values == [1.4, 1.5, 1.6]
        assert metrics["b"].sem == 0.2

    def test_from_plain_dict(self):
        """Mimics json.loads() path used by default compare()."""
        analysis = _FrameIndexAnalysis()
        summary_dict = self._agg().model_dump()
        metrics = analysis.extract_metrics(summary_dict)
        assert set(metrics) == {"a", "b"}
        assert metrics["a"].mean == 1.5


# ---------------------------------------------------------------------------
# Round-trip: compute_replicate → aggregate → extract_metrics
# ---------------------------------------------------------------------------


class TestEndToEnd:
    def test_full_pipeline(self, tmp_path, monkeypatch):
        universe = FakeUniverse(n_atoms=10, n_frames=5)
        patch_trajectory_loader(monkeypatch, "polyzymd.analyses.base._scalar_timeseries", universe)
        analysis = _FrameIndexAnalysis()
        settings = _FrameIndexSettings()

        reps = []
        for r in (1, 2, 3):
            ctx = make_replicate_context(
                replicate=r,
                output_dir=tmp_path / f"r{r}",
                equilibration="0ns",
                settings=settings,
            )
            reps.append(analysis.compute_replicate(ctx, replicate=r))

        agg_ctx = make_aggregate_context(
            replicates=(1, 2, 3),
            output_dir=tmp_path / "agg",
            settings=settings,
        )
        agg = analysis.aggregate(agg_ctx, reps)
        metrics = analysis.extract_metrics(agg)

        # All replicates produce identical frame indices → mean = 2.0, sem = 0.0
        assert metrics["default"].mean == pytest.approx(2.0)
        assert metrics["default"].sem == pytest.approx(0.0)
        assert metrics["default"].replicate_values == [2.0, 2.0, 2.0]
