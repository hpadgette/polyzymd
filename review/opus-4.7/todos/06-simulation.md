# Pass 6 — `simulation/`

**FINDINGS.md:** L1286–1512 | **Rubric:** 3.00★ (SO 3, AR 3, PY 4, EX 3, CM 3, SC 2)
**Files:** `src/polyzymd/simulation/{runner,continuation,progress,signals}.py`

## Findings

### BLOCKER
- **B1** — `runner.py` (1,607 LOC) and `continuation.py` (906 LOC) duplicate ~260 LOC of the core production loop (step loop, reporter wiring, checkpoint writes, signal polling). Extract `ProductionLoop` class that both consume.
- **B2** — A hand-rolled `{"__class__": ..., "__values__": ...}` schema serializes `SimulationParameters` in three places (save/load/compare). Replace with `SimulationParameters.model_dump_json()` and `model_validate_json()`.
- **B3** — `progress.json` is read-modify-written without file locking. Concurrent workers cause lost updates. Wrap RMW in `fcntl.flock(LOCK_EX)`; promote `_update_or_append_segment` to public `upsert_segment()`.

### MAJOR
- **M1** — `continuation.py` imports `openmm`, `openmm.app`, `openmm.unit` at module level, breaking the lazy-import rule from `code-style.md`. Move inside methods.
- **M2** — Signal handling (`signals.py`) is correct but duplicated between runner and continuation paths; unify through `ProductionLoop`.

### MINOR
- **m1** — `runner.py::_make_reporters` hard-codes reporter intervals; accept overrides.
- **m2** — `progress.json` schema is implicit; add a `ProgressFile` Pydantic model.
- **m3** — Checkpoint directory creation is racy (`os.makedirs` without `exist_ok` in one branch).

### NIT
- Add structured logging tags (`extra={"run_id": ...}`).

## Commit Plan

1. `fix(simulation): lock progress.json RMW with fcntl.flock` **[BLOCKER]**
2. `refactor(simulation): replace hand-rolled schema with model_dump_json` **[BLOCKER]**
3. `refactor(simulation): extract ProductionLoop from runner and continuation` **[BLOCKER]**
4. `refactor(simulation): lazy-import openmm in continuation.py`
5. `refactor(simulation): promote _update_or_append_segment to upsert_segment`
6. `feat(simulation): ProgressFile pydantic model for progress.json`
7. `fix(simulation): make reporter intervals configurable`
8. `chore(simulation): modernize type annotations`

## Verification

```bash
pixi run -e build pytest tests/simulation/ -v
pixi run -e build pytest tests/simulation/test_progress.py -v  # concurrency tests
pixi run -e build grep -rn "^import openmm\|^from openmm" src/polyzymd/simulation/
# Should return nothing (all lazy)
```
