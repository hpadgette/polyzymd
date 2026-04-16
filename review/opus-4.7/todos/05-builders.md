# Pass 5 — `builders/` ✅ COMPLETE

**FINDINGS.md:** L1051–1285 | **Rubric:** 2.67★ (SO 2, AR 3, PY 3, EX 3, CM 3, SC 2)
**Files:** `src/polyzymd/builders/{system_builder,polymer,solvent,charging,conjugation}.py`

## Status

All in-scope findings addressed. Two items deferred (see bottom). The
`src/polyzymd/builders/conjugation/` tree is **untracked** in the working
copy and out of scope for this branch — findings that target that tree
(m1, m2) are marked N/A.

## Landed Commits

| SHA | Finding | Title |
|-----|---------|-------|
| `54f6314` | **B1** | `fix(builders): use local random.Random instead of global seed in polymer.py` (landed pre-Pass-3) |
| `475b4be` | **M4** | `fix(builders): raise NotImplementedError for KCl/MgCl2 salts in solvate()` |
| `7134c8a` | **m3** | `refactor(builders): lazy-import OpenFF Molecule in polymer.py` (only file where module-level `Molecule` was unused at import time; other builders need `Molecule.from_file` at runtime) |
| `bd6ac9f` | **NIT** | `chore(builders): modernize type annotations (PEP 585/604)` — ruff UP006/UP007/UP035/UP045 across 7 files |
| `238d7a9` | **M1 (1/2)** | `refactor(builders): extract PDBIdentifierAssigner from SystemBuilder` — new 283-LOC `pdb_identifiers.py` (class + 2 module funcs); `system_builder.py` 1403→1221 LOC (−182) |
| `7513f90` | **M1 (2/2)** | `refactor(builders): extract InterchangeFactory from SystemBuilder` — new 369-LOC `interchange_factory.py`; `system_builder.py` 1221→958 LOC (−263) |

**SystemBuilder net reduction:** 1403 → 958 LOC (−445, −32%). Role is now
pure orchestration of the 5-stage pipeline (enzyme → substrate → polymers →
solvate → interchange); all domain logic for PDB identifier assignment and
Interchange construction lives in dedicated collaborator classes.

## Dismissed / N/A / Declined

- **M3** — **stale**: references a nonexistent `add_molecules_to_topology`
  method. The actual return annotation at `build_polymers` (line 176) was
  already correct. No action needed.
- **m1** — **N/A**: `conjugation/poc/` tree is untracked in this branch.
- **m2** — **N/A**: `conjugation/` tree is untracked; deletion would be
  a no-op in the committed codebase.
- **M2** — **declined on merits**: the reviewer's stated premise ("RDKit-heavy
  module-level imports mixed with cached computation") is factually incorrect.
  Audit of `polymer.py`:
  - All heavy deps (`polyzymd.utils`, `FragmentGenerator`, `PolymerGenerator`)
    are already lazy-imported inside methods (lines 418, 475) — addressed by
    the `m3` pass (`7134c8a`).
  - `PolymerBuilder` has a single coherent responsibility: *"procure a
    Molecule for a given sequence, from cache if present, else generate."*
    The two paths share state (loaded-molecules cache, type-prefix, length,
    residue names) and dispatch in one 45-LOC method.
  - Splitting would require a third orchestrator class to wire the halves
    together — net complexity ↑ with no decoupling benefit.
  - Revisit only if `polymer.py` grows past ~800 LOC or if cache/generation
    diverge in behavior.
- **m4** — **invalid**: the reviewer's claim of "~12 optional constructor
  params" on `SystemBuilder` is wrong. Current `__init__` has **2 params**
  (`protein_forcefield`, `small_molecule_forcefield`). The orchestration
  entry point `build_from_config()` already takes a `SimulationConfig`,
  which IS the aggregated-options object m4 proposes.

## Verification

```bash
pixi run -e build ruff check src/polyzymd/builders/
pixi run -e build black --check src/polyzymd/builders/
pixi run -e build pytest tests/ -q          # 2102 passed, 6 skipped
```

All verification gates pass as of `7513f90`.
