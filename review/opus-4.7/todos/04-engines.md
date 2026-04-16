# Pass 4 — `engines/`

**FINDINGS.md:** L823–1050 | **Rubric:** 2.83★ (SO 3, AR 2, PY 3, EX 3, CM 3, SC 3)
**Files:** `src/polyzymd/engines/`, `src/polyzymd/cli/main.py::_run_initial_segment`, `src/polyzymd/simulation/runner.py`

## Findings

### BLOCKER
- **B1** — `_run_initial_segment` is defined in `cli/main.py` but performs engine-layer work (build + equilibrate + initial production segment). This inverts the CLI→engine dependency. **Move to `simulation/runner.py` as a public function**; `cli/main.py` calls it.

### MAJOR
- **M1** — `engines/bias.py` and four `NotImplementedError` hooks (metadynamics, REST, etc.) are speculative scaffolding. Delete until there's a concrete first implementation.
- **M2** — `EngineSubmitRequest.extra: dict[str, Any]` is an escape hatch that defeats the typed submit contract. Remove; add typed fields as needed.
- **M3** — `engines/restraints.py` duplicates `core.restraints` + `config.schema` restraint handling (third hierarchy, unused by any caller). Delete.

### MINOR
- **m1** — 200-line inlined SLURM bash template in `engines/slurm_openmm.py` (or similar). Externalize to Jinja2 under `engines/templates/`.
- **m2** — Workflow imports underscore-private engine helpers (`from polyzymd.engines.x import _foo`). Promote to public or inline.
- **m3** — Engine abstract base class has too many required hooks; audit which are genuinely optional.

### NIT
- Engine factory should raise `ValueError` with available engine names, not `KeyError`.

## Commit Plan — Landed

| # | SHA | Finding | Title |
|---|-----|---------|-------|
| 1 | `6b56d7a` | B1 | `refactor(simulation): move _run_initial_segment from cli to runner` (landed pre-Pass 3) |
| 2 | `0555240` | M3 | `chore(engines): delete unused engines/restraints.py` |
| 3 | `88584bd` | M1 | `chore(engines): delete speculative enhanced-sampling scaffolding` (bias.py + 4 NotImplementedError hooks + test file) |
| 4 | `1aa21f9` | M2 | `refactor(engines): replace EngineSubmitRequest.extra with typed fields` (`pixi_env`, `skip_build`) |
| 5 | `7bf6016` | m1 | `refactor(engines): externalize GROMACS SLURM job template` (to `templates/slurm_job.sh.template` via `importlib.resources`; Jinja2 rejected — bash `${VAR}` + `{{SLURM_*}}` escapes would be risky; `str.format()` suffices) |

## Dismissed / Already Satisfied

- **m2** (Workflow imports underscore-private engine helpers) — OBSOLETE. grep confirms `workflow/` and `simulation/` do not import any underscore-private helpers from `polyzymd.engines`.
- **m3** (Too many required ABC hooks) — addressed in #3 above: deleting the four enhanced-sampling `NotImplementedError` hooks substantially trimmed the `SimulationEngine` ABC surface area. Remaining hooks are genuinely required by current backends.
- **NIT** (factory should raise `ValueError`) — already satisfied: `get_engine_class` at `engines/__init__.py:34` raises `ValueError(f"Unknown engine: {name!r}. Available: openmm, gromacs")`.

## Impact

- `engines/base.py`: 327 → 204 LOC (−38%)
- `engines/gromacs/slurm.py`: 776 → 525 LOC (−32%) with 249-LOC external template gaining syntax highlighting
- 2 speculative modules deleted (`bias.py`, `restraints.py`) + 1 speculative test file
- `EngineSubmitRequest` API: untyped `extra: dict[str, Any]` → typed `pixi_env: str | None` + `skip_build: bool`

## Verification

```bash
pixi run -e build pytest tests/ -q     # 2102 passed, 6 skipped
pixi run -e build ruff check src/      # clean
pixi run -e build black --check src/   # clean
```
