# Pass 11 — `exporters/` and `utils/`

**FINDINGS.md:** L2680–2909 | **Rubric:** 3.00★
**Files:** `src/polyzymd/exporters/{gromacs,interchange}.py`, `src/polyzymd/utils/{units,packmol,forcegroups,replicates}.py`

## Status: COMPLETE

2 commits on `opus-4.7-refactor`:

- `8439131` fix(exporters): correct `Dict[str, any]` to `Dict[str, Any]` in gromacs.py (m1)
- `c93fe1b` refactor(utils): extract `_cwd` contextmanager in packmol.py (m3)

## Findings & Resolution

### MAJOR

- **M1 — Split `exporters/gromacs.py` (2,384 LOC) into a sub-package.**
  **DEFERRED.** Audit confirmed 7 clean top-level classes at line boundaries 90 / 352 / 714 / 1228 / 1461 / 1987 / 1997, so the split is mechanically feasible. However: exporters are framework plumbing with no reported maintenance pain, no failing tests, and no evidence of internal coupling problems. Splitting is a pure aesthetic refactor that touches 2,384 LOC and creates 7 new files + re-export shims, with real risk of subtle import-graph regressions. The locality-over-DRY principle doesn't directly protect this monolith (it's not plugin lifecycle), but the inverse also applies: splitting should be driven by concrete pain, not file size alone. Revisit if/when the monolith obstructs actual work.

- **M2 — Rewrite `utils/units.py::_get_openmm_unit` using Pint base-unit decomposition (~15 LOC claim).**
  **DECLINED — premise partially false.** The function is a dict lookup (~90 LOC of entries) + a whitespace-normalization fallback, NOT a "100-line if/elif chain" as the review claimed. Rewriting with Pint decomposition would change OpenMM unit-object identity in ways that could break downstream `openff_to_openmm` / `ensure_openmm_units` callers, with no failing tests to pin the expected behavior. Low reward, real risk.

- **M3 — Refactor `exporters/interchange.py` to use `charging.py` Strategy + Factory + Registry.**
  **DECLINED — premise false.** `grep` for `charge|partial_charge|am1bcc|gasteiger` across `exporters/interchange.py` returned **zero matches**. There is no hard-coded charge-method dispatch in this file. The reviewer appears to have confused `interchange.py` (OpenFF Interchange export) with a different module. Nothing to refactor here. (The `charging.py` Strategy pattern remains a solid exemplar to cite in Pass 13's Pattern Library regardless.)

### MINOR

- **m1 — `Dict[str, any]` (lowercase built-in `any`) in gromacs.py.**
  **RESOLVED** (`8439131`). Two occurrences fixed: `_run` aggregator local and `_log_summary` signature. At runtime Python accepted these because `typing.Dict` doesn't validate the value-type parameter, but static type-checkers silently typed them as `Dict[str, <builtin any>]` rather than `Dict[str, Any]`.

- **m2 — Merge `utils/forcegroups.py` into its sole caller.**
  **DECLINED — contradicts review's own m4.** The review's m4 cites `utils/replicates.py` (100 LOC, single-purpose) as "exemplar of clean single-purpose module — no changes." `utils/forcegroups.py` is the same shape: 38 LOC, one public function, documented, tested, re-exported via `utils/__init__.py`, used by `simulation/runner.py`. Merging it into the runner would bloat the runner with an OpenMM force-group concern that is genuinely orthogonal to simulation orchestration. The review is inconsistent on this axis; keeping `forcegroups.py` honors the m4 exemplar.

- **m3 — Extract `@contextmanager _cwd(path)` in `packmol.py`.**
  **RESOLVED** (`c93fe1b`). Replaced three copies of the `original_cwd = Path.cwd(); try: os.chdir(...); finally: os.chdir(original_cwd)` boilerplate with a single shared contextmanager. Behavior identical (restore cwd on normal exit and on exception).

- **m4 — `utils/replicates.py` is exemplar.** No changes (as intended).

### NIT

- **Modernize typing across all files.**
  **DEFERRED.** Touching every annotation across 5,000 LOC of exporters/utils for `Optional[X] → X | None` / `Dict → dict` modernization is high-churn, low-value, and risks noisy diffs obscuring real changes. Should be a dedicated pass or an automated `pyupgrade` run, not bundled here. Honors the code-style instruction that says "older modules still use `Optional[X]` — don't refactor unless touching that code."

## Verification

```bash
MPLBACKEND=Agg pixi run -e build pytest tests/ -q
# → 2103 passed, 6 skipped (baseline maintained)
ruff check src/
pixi run -e build black --check src/
```

## Lessons

This pass had the highest rate of factually-incorrect reviewer premises yet:
- M2 mis-described a dict lookup as an if/elif chain
- M3 cited a refactor target that doesn't exist in the named file
- m2 contradicts its own m4 exemplar rule

The value of auditing premises before committing to refactors is validated here.
