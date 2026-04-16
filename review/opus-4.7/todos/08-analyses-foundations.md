# Pass 8 — `analyses/` Foundations (Best Module)

**FINDINGS.md:** L1814–2257 | **Rubric:** **4.17★** (SO 4, AR 5, PY 4, EX 4, CM 4, SC 4)
**Files:** `src/polyzymd/analyses/{base,orchestrator,stats,discovery}.py`, `analyses/shared/`

## Findings

### BLOCKER
- **B1** — `analyses/shared/config_hash.py` L307–325 implicit string concatenation `"\n" "=" * 70` evaluates as `"\n" + ("=" * 70)` ≠ the intended `("\n=") * 70`. Combined with this warning firing ~66× per run (see known-issues.md #1), the output is polluted. Fix the concatenation AND wrap the warning in `warnings.warn(..., stacklevel=2)` with a module-level `@lru_cache(None)` key or a "warned_once" set.

### MAJOR
- **M1** — `analyses/base.py` is 1,551 LOC. Split into a sub-package:
  - `base/_contexts.py` — `ReplicateContext`, `AggregateContext`, `ComparisonContext`, `PlotContext`
  - `base/_metrics.py` — `MetricValue`, `ComparisonResult`
  - `base/_results.py` — `BaseAnalysisResult`, `JSONPersistenceMixin`
  - `base/_abc.py` — `Analysis` class
  - Re-export everything from `base/__init__.py` for backward compatibility.
- **M2** — Three near-identical save/load implementations across shared utilities. Consolidate into a `JSONPersistenceMixin` with `save(path)` and `classmethod load(path)`.
- **M3** — `orchestrator.py` inlines `_resolve_effective_control` in 4 places and `_resolve_figures_dir` in 3. Extract as private module helpers.

### MINOR
- **m1** — `Analysis.execution_cost_hint: ClassVar[str]` is untyped-string; use `ClassVar[Literal["cheap", "moderate", "expensive"]]`.
- **m2** — `PlotContext.__post_init__` is redundant (dataclass field defaults handle it); delete.
- **m3** — Orchestrator's "fallback auto-save" silently duplicates plugin-written files when plugins save AND orchestrator saves. Add `if ctx.result_path.exists(): skip`.

### NIT
- `discovery.py` could warn (not error) on malformed plugin packages.

## Commit Plan

1. `fix(analyses): correct config_hash warning string and fire once per key` **[BLOCKER]**
2. `refactor(analyses): split base.py into base/ sub-package with re-exports`
3. `feat(analyses): JSONPersistenceMixin consolidating save/load helpers`
4. `refactor(analyses): extract _resolve_effective_control/_resolve_figures_dir in orchestrator`
5. `refactor(analyses): type execution_cost_hint as Literal`
6. `chore(analyses): remove redundant PlotContext.__post_init__`
7. `fix(analyses): skip orchestrator auto-save when plugin already wrote result`

## Verification

```bash
pixi run -e build pytest tests/analyses/ -v
# Run a comparison and confirm config_hash warning fires AT MOST ONCE
pixi run -e build polyzymd compare run rmsf 2>&1 | grep -c "Config hash mismatch"
# Expect: 0 or 1, not 66
```

Confirm public API still imports from `analyses.base`:

```bash
pixi run -e build python -c "from polyzymd.analyses.base import Analysis, ReplicateContext, MetricValue, ComparisonResult"
```
