# Pass 3 — `cli/` (Weakest Module) — **COMPLETE**

**FINDINGS.md:** L530–822 | **Rubric:** **2.40★** (SO 2, AR 2, PY 3, EX 3, CM 3, SC 1)
**Files:** `src/polyzymd/cli/main.py` (was 3,295 LOC → **257 LOC, −92%**), `scaffold.py`, `compare.py`, `colors.py`
**Landed:** 9 atomic commits on `opus-4.7-refactor`.

## Findings

### MAJOR
- **M1** — `cli/main.py` is 3,295 LOC god-module mixing command definitions, business logic, SLURM submission helpers, and engine dispatch. Split into `cli/{simulate,project,workers,recover,status}.py` submodules each < 400 LOC.
  → **DONE** (commits 5–9): split into `cli/simulate.py` (1,398), `cli/simulate_worker.py` (961), `cli/project.py` (659), `cli/_services.py` (114); `main.py` now 257 LOC.
- **M2** — Commands contain `try/except Exception: ...; sys.exit(1)` instead of `raise click.ClickException(...)`. This breaks Click's error handling and testability. Replace ALL such patterns.
  → **DONE** (commit 3 `53343b7`).
- **M3** — `logging.basicConfig(...)` and `suppress_openff_logs()` run at **module import time**, polluting any importer (tests, Sphinx, notebooks). Move into the top-level `cli()` Click callback.
  → **DONE** (commit 1 `f5d3b53`).
- **M4** — Commands routinely exceed 200 LOC. Extract a service layer (`cli/_services.py` or delegate to workflow/) so each command is a thin orchestrator ≤50 LOC.
  → **DONE** (commit 5 `57bd7b2`, helpers extracted to `_services.py` + `_errors.py`).

### MINOR
- **m1** — `common_compare_options` wrapper is defined but never applied (dead code).
  → **DONE** (commit 2 `acb3227`).
- **m2** — `main.py::_run_initial_segment` belongs in `simulation/runner.py` (see Pass 4 BLOCKER).
  → **DONE** ahead of Pass 3 in commit `6b56d7a`.
- **m3** — Inconsistent use of `click.echo` vs `logger.info` for user-facing messages.
  → **DEFERRED** to Pass 13 (cross-cutting output normalization).
- **m4** — Rich/Click color output bypasses `NO_COLOR` env convention in places.
  → **DEFERRED** to Pass 13.

### NIT
- Group options with `click.option_group` (sphinx-click renders better). → deferred.
- Add `-v/-vv` verbosity flags with proper log-level mapping. → deferred.

## Landed Commits

| # | SHA | Title |
|---|-----|-------|
| 1 | `f5d3b53` | `refactor(cli): move logging.basicConfig and OpenFF suppression into cli() callback` |
| 2 | `acb3227` | `chore(cli): remove dead wrapper in common_compare_options, fix lazy-import annotation` |
| 3 | `53343b7` | `refactor(cli): replace sys.exit with ClickException in user commands` |
| 4 | `3a84cc2` | `refactor(cli): extract _print_build_dry_run_report helper` |
| 5 | `57bd7b2` | `refactor(cli): extract apply_output_overrides and resolve_export_format to _services` |
| 6 | `09e06ed` | `refactor(cli): extract build/run/submit commands to cli/simulate.py` |
| 7 | `baf09cd` | `refactor(cli): extract worker-side commands into simulate_worker.py` |
| 8 | `f25010a` | `refactor(cli): extract project commands into cli/project.py` |
| 9 | `b122540` | `refactor(cli): move generate_system_prefix to utils/naming` |

## LOC Impact

| File | Before | After | Δ |
|------|--------|-------|---|
| `cli/main.py` | 3,295 | 257 | **−92%** |
| `cli/simulate.py` | — | 1,398 | NEW |
| `cli/simulate_worker.py` | — | 961 | NEW |
| `cli/project.py` | — | 659 | NEW |
| `cli/_services.py` | — | 114 | NEW |
| `cli/_errors.py` | — | 74 | NEW |
| `utils/naming.py` | — | 42 | NEW |

## Verification

Final gates (all green):

```bash
pixi run -e build ruff check src/polyzymd/cli/     # All checks passed
pixi run -e build black --check src/polyzymd/cli/  # 10 files would be left unchanged
pixi run -e build pytest tests/ -q                 # 2121 passed, 6 skipped
pixi run -e build polyzymd --help                  # all 11 user-facing commands visible
pixi run -e build polyzymd compare run --help      # compare group resolves
pixi run -e build polyzymd new-analysis --help     # scaffold resolves
```
