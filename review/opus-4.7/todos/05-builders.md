# Pass 5 — `builders/`

**FINDINGS.md:** L1051–1285 | **Rubric:** 2.67★ (SO 2, AR 3, PY 3, EX 3, CM 3, SC 2)
**Files:** `src/polyzymd/builders/{system_builder,polymer,solvent,charging,conjugation}.py`

## Findings

### BLOCKER
- **B1** — `builders/polymer.py` calls `random.seed(seed)` which mutates the **global** RNG, leaking nondeterminism into unrelated code. Replace with `rng = random.Random(seed)` instance and thread through calls.

### MAJOR
- **M1** — `SystemBuilder` is 1,403 LOC mixing Interchange construction, PDB identifier assignment, residue/atom renumbering, chain-ID mapping, and OpenMM System creation. Decompose into:
  - `InterchangeFactory` — OpenFF/Interchange build
  - `PDBIdentifierAssigner` — chain-ID/residue-name/atom-index normalization
  - `SystemBuilder` — thin orchestrator
- **M2** — `PolymerBuilder` mixes cached/pure computation with RDKit-heavy dynamic building. Split into `_polymer_cache.py` (pure) and `_polymer_build.py` (RDKit).
- **M3** — `SystemBuilder.add_molecules_to_topology` signature `-> Tuple[List[Molecule], List[str]]` is mis-annotated (actually returns `list[int]` of atom indices). Fix type.
- **M4** — `solvent.solvate()` silently ignores KCl/MgCl₂ salt requests and only inserts NaCl. Either implement or `raise NotImplementedError`.

### MINOR
- **m1** — `conjugation.py`'s `rdFMCS.FindMCS` times out silently; add `logger.warning` when `result.canceled`.
- **m2** — `src/polyzymd/builders/conjugation/poc/` is a committed experimental scratch directory. Delete.
- **m3** — RDKit/OpenFF imports are module-level in `polymer.py`, `charging.py`. Move to lazy imports per `code-style.md`.
- **m4** — `SystemBuilder` has ~12 optional constructor params; use a `BuildOptions` dataclass.

### NIT
- Replace `Tuple`, `List`, `Dict`, `Optional` across module (PEP 604).

## Commit Plan

1. `fix(builders): use local random.Random instead of global seed in polymer.py` **[BLOCKER]**
2. `chore(builders): remove conjugation/poc experimental scratch directory`
3. `fix(builders): correct add_molecules_to_topology return annotation`
4. `fix(builders): raise NotImplementedError for non-NaCl salts in solvate()`
5. `refactor(builders): extract PDBIdentifierAssigner from SystemBuilder`
6. `refactor(builders): extract InterchangeFactory from SystemBuilder`
7. `refactor(builders): split PolymerBuilder into cache and build modules`
8. `refactor(builders): lazy-import RDKit and OpenFF in polymer/charging`
9. `feat(builders): log warning when rdFMCS.FindMCS times out`
10. `chore(builders): modernize type annotations`

## Verification

```bash
pixi run -e build pytest tests/ -k "builder or polymer or solvent or charging" -v
pixi run -e build python -c "import random; random.seed(42); import polyzymd.builders.polymer; print(random.random())"
# Global RNG state must be unchanged by importing/using polymer builder
```
