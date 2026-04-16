# Pass 11 — `exporters/` and `utils/`

**FINDINGS.md:** L2680–2909 | **Rubric:** 3.00★
**Files:** `src/polyzymd/exporters/{gromacs,interchange}.py`, `src/polyzymd/utils/{units,packmol,forcegroups,replicates}.py`

## Findings

### MAJOR
- **M1** — `exporters/gromacs.py` is 2,384 LOC. Split into a sub-package:
  - `gromacs/_mdp_params.py` — MDP parameter dataclasses
  - `gromacs/_mdp_generator.py` — MDP file generation
  - `gromacs/_posres.py` — position restraint handling
  - `gromacs/_runscript.py` — `run.sh` generation
  - `gromacs/_exporter.py` — top-level `GromacsExporter` class
  - `gromacs/_runner.py` — `gmx mdrun` invocation
  - `gromacs/_constants.py` — force field / water model defaults
  - `gromacs/__init__.py` — re-export public API
- **M2** — `utils/units.py::_get_openmm_unit` is a 100-line `if/elif` translating OpenMM unit strings. Rewrite using Pint base-unit decomposition (~15 LOC).
- **M3** — `exporters/interchange.py` has hard-coded charge-method dispatch. Refactor to use `charging.py`'s existing Strategy + Factory + Registry (Pass 11 calls this out as the exemplar pattern — **cite in Pass 13 Pattern Library**).

### MINOR
- **m1** — `exporters/gromacs.py:1523` `Dict[str, any]` (lowercase `any`, Python builtin, not `typing.Any`). Fix.
- **m2** — `utils/forcegroups.py` is 38 LOC and used by one caller. Merge into that caller.
- **m3** — `utils/packmol.py` has an inline `os.chdir` / `try...finally` block; extract as `@contextmanager def _cwd(path)`.
- **m4** — `utils/replicates.py` is cited as exemplar of clean single-purpose module — no changes.

### NIT
- Modernize typing across all files.

## Commit Plan

1. `fix(exporters): correct Dict[str, any] to Dict[str, Any] in gromacs.py`
2. `refactor(exporters): split gromacs.py into gromacs/ sub-package`
3. `refactor(exporters): use charging registry in interchange.py`
4. `refactor(utils): rewrite _get_openmm_unit using Pint decomposition`
5. `refactor(utils): extract _cwd contextmanager in packmol.py`
6. `chore(utils): merge forcegroups.py into its sole caller`
7. `chore(exporters,utils): modernize type annotations`

## Verification

```bash
pixi run -e build pytest tests/exporters/ tests/utils/ -v
pixi run -e build python -c "from polyzymd.exporters.gromacs import GromacsExporter"  # backcompat
pixi run -e build python -c "from polyzymd.utils.units import openmm_to_pint; print(openmm_to_pint)"
```
