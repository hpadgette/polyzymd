# Pass 1 — Core Orientation & `core/`

**FINDINGS.md:** L42–243 | **Rubric:** 3.83★ (SO 4, AR 4, PY 4, EX 4, CM 4, SC 3)
**Files:** `src/polyzymd/core/{restraints,atom_groups,parameters}.py`; delete `src/polyzymd/analysis/`

## Findings

### MAJOR
- **M1** — `src/polyzymd/analysis/` is an empty stub (legacy before plugin migration). Delete the package; confirm no imports remain.
- **M2** — `core/restraints.py::_parse_selection` uses naive string-splitting of MDAnalysis selection strings. Either document as "subset-only" or replace with real MDA parsing. At minimum add a module-level docstring listing supported forms.

### MINOR
- **m1** — `WATER_RESIDUE_NAMES` in `core/atom_groups.py` lacks `SOL` (GROMACS convention); add it.
- **m2** — `RestraintType.UPPER_WALL` in `core/restraints.py` duplicates `FLAT_BOTTOM` behavior. Either delete or document the semantic difference.
- **m3** — `parameters.py::quantity_to_dict` assumes `.value_in_unit()` exists — fragile for non-quantity inputs. Add type guard + ValueError.

### NIT
- Modernize typing: `Optional[X]` → `X | None`, `List/Dict/Tuple` → `list/dict/tuple`.

## Commit Plan

1. `chore(core): delete empty analysis/ stub package`
2. `fix(core): add SOL to WATER_RESIDUE_NAMES`
3. `refactor(core): document _parse_selection scope in restraints.py`
4. `refactor(core): remove redundant RestraintType.UPPER_WALL` *(or document semantic diff)*
5. `refactor(core): harden quantity_to_dict against non-quantity input`
6. `refactor(core): modernize type annotations (PEP 604)`

## Verification

```bash
pixi run -e build ruff check src/polyzymd/core/
pixi run -e build pytest tests/ -k "core or restraint or atom_group" -v
```

Confirm no test imports `polyzymd.analysis`:

```bash
pixi run -e build grep -rn "polyzymd.analysis\b" src/ tests/ docs/
```
