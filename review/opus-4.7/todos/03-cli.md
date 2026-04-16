# Pass 3 — `cli/` (Weakest Module)

**FINDINGS.md:** L530–822 | **Rubric:** **2.40★** (SO 2, AR 2, PY 3, EX 3, CM 3, SC 1)
**Files:** `src/polyzymd/cli/main.py` (3,295 LOC), `scaffold.py`, `compare.py`, `colors.py`

## Findings

### MAJOR
- **M1** — `cli/main.py` is 3,295 LOC god-module mixing command definitions, business logic, SLURM submission helpers, and engine dispatch. Split into `cli/{simulate,project,workers,recover,status}.py` submodules each < 400 LOC.
- **M2** — Commands contain `try/except Exception: ...; sys.exit(1)` instead of `raise click.ClickException(...)`. This breaks Click's error handling and testability. Replace ALL such patterns.
- **M3** — `logging.basicConfig(...)` and `suppress_openff_logs()` run at **module import time**, polluting any importer (tests, Sphinx, notebooks). Move into the top-level `cli()` Click callback.
- **M4** — Commands routinely exceed 200 LOC. Extract a service layer (`cli/_services.py` or delegate to workflow/) so each command is a thin orchestrator ≤50 LOC.

### MINOR
- **m1** — `common_compare_options` wrapper is defined but never applied (dead code).
- **m2** — `main.py::_run_initial_segment` belongs in `simulation/runner.py` (see Pass 4 BLOCKER).
- **m3** — Inconsistent use of `click.echo` vs `logger.info` for user-facing messages.
- **m4** — Rich/Click color output bypasses `NO_COLOR` env convention in places.

### NIT
- Group options with `click.option_group` (sphinx-click renders better).
- Add `-v/-vv` verbosity flags with proper log-level mapping.

## Commit Plan

1. `refactor(cli): move logging.basicConfig into cli() callback`
2. `refactor(cli): replace sys.exit with click.ClickException in main.py`
3. `refactor(cli): extract service helpers to cli/_services.py`
4. `refactor(cli): split simulate commands into cli/simulate.py`
5. `refactor(cli): split project commands into cli/project.py`
6. `refactor(cli): split worker/recover commands into cli/workers.py`
7. `chore(cli): remove dead common_compare_options wrapper`
8. `refactor(cli): honor NO_COLOR environment variable`
9. `refactor(cli): normalize user output via click.echo`
10. `docs(cli): update sphinx-click autogen after split`

## Verification

```bash
pixi run -e build pytest tests/cli/ -v
pixi run -e build polyzymd --help
pixi run -e build polyzymd simulate --help
pixi run -e build make -C docs clean html 2>&1 | grep -E "WARNING|ERROR"
```

Confirm every public command still resolves:

```bash
pixi run -e build polyzymd compare run --help
pixi run -e build polyzymd new-analysis --help
```
