# Pass 10 — Complex Analysis Plugins

**FINDINGS.md:** L2491–2679 | **Rubric:** 3.67★
**Plugins:** `contacts/` (1,892), `hydrogen_bonds/` (1,635), `polymer_bridging/` (1,732), `polymer_affinity/` (1,720), `binding_free_energy/`, `sasa/`, `exposure/`, `rmsd/`, `distances/`

## Status: COMPLETE

4 commits on `opus-4.7-refactor`:

- `961ca31` refactor(analyses): consolidate `_condition_has_polymer` to shared helper (m2)
- `9013aea` refactor(analyses): migrate sasa and hydrogen_bonds to shared `settings_fingerprint` (m1)
- `d1e03e4` fix(analyses): warn when `_check_cache` is called without `settings=` (M4)
- `35f1dbf` docs(analyses): document plugin locality-over-DRY design philosophy (M1/M2/M3 decline rationale)

## Findings & Resolution

### MAJOR

- **M1 — Family A duplication in `compare()` (~540 LOC) across rg/rmsd/sasa.**
  **DECLINED.** The three plugins share orchestration shape ("load JSON → build arrays → t-test → rank → format") but the metric semantics, filename conventions, and formatter output differ per plugin. Extracting a `default_multi_run_comparison` helper would hide the science in favor of plumbing. Per the locality-over-DRY philosophy now documented in `analyses/base/_abc.py` and `.opencode/instructions/analysis-module.md`, superficial loop-shape duplication stays in the plugin. The error-prone pieces (t-test, SEM, FDR) already live in `analyses/shared/multi_run_comparison.py` and `analyses/shared/inferential_statistics.py`.

- **M2 — Family B duplication in BFE + polymer_affinity (~300 LOC).**
  **DECLINED.** Same rationale as M1. The temperature-stratified comparison shape is similar but the per-plugin metric extraction, thresholds, and reporting diverge. Reviewers should treat this as scientific scope, not plumbing.

- **M3 — 4 plugins exceed 1,500 LOC single-module.**
  **DECLINED.** Plugin size reflects genuine scientific scope. Splitting the lifecycle across `_compute.py`/`_aggregate.py`/`_compare.py` submodules hurts readability and forks: a contributor reading a plugin has to chase glue across multiple files. Plotting has already been extracted to `_plotters.py` where it exceeds ~500 LOC (pattern: see `contacts/_plotters.py`). Further splitting is not compensated by a corresponding complexity reduction. Partial decomposition (e.g. `contacts/_aggregator.py`, `contacts/_results.py`) is accepted where it serves locality, not to satisfy a line-count target.

- **M4 — `_check_cache()` ignores `settings_fingerprint` in some plugins.**
  **RESOLVED** (`d1e03e4`). Audited all 9 `_check_cache` call sites — every in-tree plugin now passes `settings=ctx.settings` (this was completed by Pass 9's uniform-suffix work, `6a3cecd`). The base `_check_cache` in `analyses/base/_abc.py` already enforces fingerprint validation when `settings` is passed. Added a `logger.warning` when `settings=None`, so future plugins (internal or third-party) that forget this argument are loudly flagged rather than silently regressing.

### MINOR

- **m1 — sasa/hydrogen_bonds ad-hoc settings hashing.**
  **RESOLVED** (`9013aea`). Both plugins now delegate to `shared.config_hash.settings_fingerprint`. `hydrogen_bonds._settings_hash` is byte-identical (both 8-char SHA-256 of the same payload). `sasa._settings_cache_token` changes output width from 12→8 chars (cache filenames shift accordingly; acceptable per user). Cache filenames adopt the canonical `_s<fp>` prefix so `extract_settings_fingerprint_from_path` picks them up. `sasa._run_cache_token` (composite label/selection/stride token, not a settings fingerprint) is intentionally unchanged.

- **m2 — `_condition_has_polymer` redefined in multiple plugins.**
  **RESOLVED** (`961ca31`). Created `analyses/shared/polymer_detection.py::condition_has_polymer` with knobs for the three observed variations: `check_config`, `check_topology`, `strict_selections`. Four plugins migrated to thin wrappers (`polymer_affinity`, `polymer_bridging`, `contacts`, `exposure`). Module-level/method symbols preserved for test imports.

- **m3 — hydrogen_bonds per-frame JSON storage without compression.**
  **DEFERRED.** No real-world memory complaint reported; no trajectory data in the test suite to regress against. If it becomes a pain point, add gzip at the sidecar level. Low priority.

- **m4 — polymer_bridging mixes "topology" and "persistence time" metrics.**
  **DEFERRED.** Splitting into two plugins breaks the existing cached results and contributes no scientific clarity — the persistence time *is* a topology property in this context. The module docstring already notes both concerns. Low priority.

### NIT

- `exposure/` and `rmsd/` as pattern-library exemplars for progressive decomposition — to be cited in Pass 13.

## Verification

```bash
MPLBACKEND=Agg pixi run -e build pytest tests/ -q
# → 2103 passed, 6 skipped (baseline: 2102)
ruff check src/
pixi run -e build black --check src/
```
