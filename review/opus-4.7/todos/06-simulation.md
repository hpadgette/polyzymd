# Pass 6 — `simulation/` ✅ COMPLETE

**FINDINGS.md:** L1286–1512 | **Rubric:** 3.00★ (SO 3, AR 3, PY 4, EX 3, CM 3, SC 2)
**Files:** `src/polyzymd/simulation/{runner,continuation,progress,signals}.py`

## Resolution Summary

| ID | Severity | Status | Commit(s) |
|----|----------|--------|-----------|
| B1 | BLOCKER | ✅ Landed | `64b3e13` (`_progress_helpers.py`) + `3e59acb` (`_production_loop.run_step_loop`) |
| B2 | BLOCKER | ✅ Landed | `89181ee` (typed `SimulationParameters`) |
| B3 | BLOCKER | ✅ Landed | `687fd55` (`fcntl.flock` on 7 RMW sites) |
| M1 | MAJOR | ✅ Landed | `e01661d` (lazy `__getattr__` in `simulation/__init__.py`) |
| M2 | MAJOR | ✅ Resolved by B1 | `3e59acb` — both production paths share `run_step_loop` which centralizes signal handling |
| m1 | MINOR | ✅ Landed | `20bcea0` (`_attach_reporters` helper with per-reporter interval overrides) |
| m2 | MINOR | ⛔ Declined (premise false) | `SimulationProgress` is **already** a typed Pydantic v2 BaseModel with nested `EquilibrationStageRecord` + `SegmentRecord` + `SegmentStatus` enum; `load_progress` uses `model_validate`, `save_progress` uses `model_dump(mode="json")` |
| m3 | MINOR | ⛔ Declined (premise false) | All 8 `mkdir/makedirs` calls in `simulation/` already pass `exist_ok=True` |
| NIT | COSMETIC | ⏭ Deferred | User elected "skip NIT" |

## Declined Items — Detailed Reasoning

### m2 — ProgressFile Pydantic model

Already implemented. `progress.py` L143 defines `class SimulationProgress(BaseModel)` as the
canonical on-disk schema with:

- Typed fields for `config_path`, `total_steps_requested`, `timestep_fs`, `replicate`, etc.
- Nested Pydantic models: `EquilibrationStageRecord` (L77), `SegmentRecord` (L110)
- Typed enums: `SegmentStatus`, `SimulationStatus`
- Computed properties: `equilibration_complete`, `total_steps_completed`, `steps_remaining`, `is_complete`, …
- `save_progress` uses `progress.model_dump(mode="json")` (L391)
- `load_progress` uses `SimulationProgress.model_validate(data)` (L354)

The reviewer's premise — "progress.json schema is implicit" — is factually wrong.

### m3 — Racy `os.makedirs`

All 8 `mkdir/makedirs` call sites in `src/polyzymd/simulation/` pass `exist_ok=True`:

- `continuation.py:547` — `output_dir.mkdir(exist_ok=True)`
- `runner.py:87,323,989` — `mkdir(parents=True, exist_ok=True)` / `mkdir(exist_ok=True)`
- `progress.py:314,384` — `mkdir(parents=True, exist_ok=True)`
- `signals.py:162,235` — `mkdir(parents=True, exist_ok=True)`

Either the reviewer saw an earlier state or miscounted. No race hazard remains.

### M1 — Design note

The lazy-`__getattr__` pattern in `simulation/__init__.py` is the **architectural root fix**;
module-level `openmm` imports in `runner.py` and `continuation.py` are deliberately kept.
Those modules **are** the OpenMM layer — once a caller explicitly imports `runner` or
`continuation`, they've opted into the OpenMM runtime. Moving 40+ `openmm` usages inside
methods would add ~32 import statements across 8 functions with no user-visible benefit.

The concrete leak was: `import polyzymd.engines.base` → `simulation/__init__.py` (eager) →
`runner` + `continuation` (module-level openmm). Fixing the `__init__.py` breaks that
transitive chain cleanly. Verified post-fix:

```python
import polyzymd.engines.base
import sys; assert "openmm" not in sys.modules  # passes
from polyzymd.simulation import SimulationRunner  # still works; loads on demand
```

## Verification

```bash
pixi run -e build ruff check src/polyzymd/simulation/
pixi run -e build black --check src/polyzymd/simulation/
pixi run -e build pytest tests/simulation/ -q    # 187 passed
pixi run -e build pytest tests/ -q               # 2102 passed, 6 skipped
pixi run -e build python -c "import polyzymd.engines.base; import sys; assert 'openmm' not in sys.modules"
```

All green.
