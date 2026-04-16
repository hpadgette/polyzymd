# Pass 13 — Cross-Cutting (Synthesis)

**SYNTHESIS.md** L1–300 | **Scope:** repo-wide conventions, CI gates, typing modernization
**Files:** `AGENTS.md`, `.github/workflows/ci.yml`, `pyproject.toml`, `.opencode/instructions/`

## Findings

### MAJOR
- **M1 (Pattern Library)** — `AGENTS.md` currently documents rules but not exemplars. Add a **Pattern Library** section naming seven canonical patterns with file pointers:
  1. **Strategy + Factory + Registry** — `builders/charging.py`
  2. **Plugin System** — `analyses/{base,discovery,orchestrator}.py`
  3. **Pkgutil auto-discovery** — `analyses/discovery.py`
  4. **Small single-purpose utilities** — `simulation/signals.py`, `utils/boxvectors.py`, `utils/replicates.py`
  5. **Progressive decomposition** — `analyses/exposure/`, `analyses/rmsf/`
  6. **Four-quadrant Diataxis docs** — `docs/source/{tutorials,how_to,reference,explanation}/`
  7. **Schema-driven deprecation** — Pydantic `@field_validator(mode="before")` with deprecation warnings
- **M2 (CI file-size gate)** — Add a CI job that fails if any non-generated `src/polyzymd/**.py` exceeds 1,200 LOC. Prevents regression after the Pass 3, 5, 8, 10, 11 decompositions.
- **M3 (Typing modernization)** — Enable `UP007` (PEP 604 unions) and `UP035` (PEP 585 generics) ruff rules in `pyproject.toml`. Run `ruff check --fix --select UP007,UP035 src/` as one repo-wide commit.

### MINOR
- **m1** — Schedule a **6-month re-audit** — note in `AGENTS.md` that the 13-pass protocol should run on `main` again in 6 months from merge.
- **m2** — Add a PR template checklist item: "Does this change belong in an existing Pattern Library exemplar, or does it introduce a new pattern worth documenting?"
- **m3** — `.opencode/instructions/architecture.md` should link to the new AGENTS.md Pattern Library section.

## Commit Plan

1. `docs(agents): add Pattern Library section naming seven exemplars`
2. `chore(typing): enable UP007 and UP035 ruff rules`
3. `style: apply PEP 604/585 typing modernization repo-wide`
4. `ci: fail builds if any source module exceeds 1200 LOC`
5. `docs(agents): schedule 6-month re-audit and update PR template`

## Verification

```bash
pixi run -e build ruff check src/ --select UP007,UP035
# Expect: all checks passed
pixi run -e build find src/polyzymd -name "*.py" ! -path "*/templates/*" -exec wc -l {} + | sort -rn | head -5
# Top 5 must all be < 1,200 LOC
pixi run -e build make -C docs clean html 2>&1 | grep "build succeeded"
```
