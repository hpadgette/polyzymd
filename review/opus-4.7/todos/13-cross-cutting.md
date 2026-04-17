# Pass 13 — Cross-Cutting (Synthesis)

**SYNTHESIS.md** L1–300 | **Scope:** repo-wide conventions, CI gates, typing modernization
**Status:** COMPLETE
**Files:** `AGENTS.md`, `pyproject.toml`, src/**

## Findings

### MAJOR
- **M1 — ADDRESSED** (`6090008`): Added a **Pattern Library** section to
  `AGENTS.md` naming seven canonical in-repo exemplars so contributors
  extend existing shapes instead of inventing new ones:
  1. Strategy + Factory + Registry — `builders/charging.py`
  2. Plugin System (ABC + auto-discovery) — `analyses/{base,discovery,orchestrator}.py`
  3. `pkgutil` auto-discovery — `analyses/discovery.py`
  4. Small single-purpose utilities — `simulation/signals.py`, `utils/boxvectors.py`, `utils/replicates.py`
  5. Progressive decomposition — `analyses/exposure/`, `analyses/rmsf/`, `analyses/contacts/`
  6. Four-quadrant Diataxis docs — `docs/source/{tutorials,how_to,reference,explanation}/`
  7. Schema-driven deprecation — Pydantic `@field_validator(mode="before")`

- **M2 — DECLINED with soft replacement**: A hard CI gate failing builds
  at >1,200 LOC conflicts with the locality-over-DRY philosophy
  documented in Pass 10 (scientific scope of `contacts/`,
  `hydrogen_bonds/` is deliberately self-contained). Replaced with a
  **soft AGENTS.md guideline** (committed in `6090008`): modules over
  ~1,200 LOC must justify their size via locality-over-DRY OR be flagged
  for progressive decomposition. Reviewers ask "is the size about the
  science or about the plumbing?" Not enforced in CI.

- **M3 — ADDRESSED** (`c51a8f6`, `6103c0c`): Repo-wide PEP 604/585
  typing modernization. Applied ruff `--fix` with UP006 (list/dict/tuple
  vs typing.List/Dict/Tuple), UP007 (`X | Y` vs Union/Optional), UP035
  (collections.abc vs typing.Sequence/Callable/etc.), and I001
  (reorganize imports disturbed by the above). 51 source files touched;
  no behavior changes. Then enabled UP006/UP007/UP035 in
  `[tool.ruff.lint].select` so regressions are caught at lint time.

### MINOR
- **m1 — DECLINED at user request**: 6-month re-audit reminder in
  AGENTS.md. User indicated they do not want this.
- **m2 — DECLINED at user request**: PR template checklist item. User
  indicated they do not want this.
- **m3 — NOT APPLICABLE**: Linking `.opencode/instructions/architecture.md`
  to the new Pattern Library section. The instructions already point at
  AGENTS.md as the canonical architecture document; no additional
  cross-link needed.

## Commits

1. `6090008` docs(agents): add Pattern Library section and soft LOC guideline
2. `c51a8f6` style: apply PEP 604/585 typing modernization repo-wide
3. `6103c0c` chore(typing): enable UP006, UP007, UP035 ruff rules

## Verification

```
$ pixi run -e build ruff check src/
All checks passed!

$ MPLBACKEND=Agg pixi run -e build pytest tests/ -q
2103 passed, 6 skipped in 16.34s

$ rm -rf docs/build && MPLBACKEND=Agg pixi run -e build \
    sphinx-build -b html docs/source docs/build/html
build succeeded.  (stderr empty)
```

## Items Surfaced to User

- None outstanding. M1/M3 landed; M2 replaced with soft guideline after
  user feedback; m1/m2 declined at user request.
