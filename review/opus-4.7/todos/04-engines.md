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

## Commit Plan

1. `refactor(simulation): move _run_initial_segment from cli to runner` **[BLOCKER]**
2. `chore(engines): delete speculative bias.py and NotImplementedError hooks`
3. `chore(engines): delete unused engines/restraints.py (third hierarchy)`
4. `refactor(engines): remove EngineSubmitRequest.extra escape hatch`
5. `refactor(engines): externalize SLURM bash template to Jinja2`
6. `refactor(engines): promote underscore-private helpers used by workflow`

## Verification

```bash
pixi run -e build pytest tests/simulation/ tests/cli/ tests/workflow/ -v
pixi run -e build grep -rn "_run_initial_segment" src/ tests/
# Should only find the new location in simulation/runner.py and callers
```
