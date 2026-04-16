# Pass 9 — Simpler Analysis Plugins

**FINDINGS.md:** L2258–2490 | **Rubric:** 4.00★
**Plugins:** `rmsf/`, `catalytic_triad/`, `secondary_structure/`, `rg/`

## Findings

### MAJOR
- **M1** — 3 of 4 plugins (rmsf, catalytic_triad, secondary_structure) do NOT populate `settings_fingerprint` in their aggregated results, breaking the stale-cache contract from `BaseAnalysisResult`. Add the field to each plugin's aggregate result and populate from `ctx.settings.model_dump_json()` hash.
- **M2** — `rg.compare()` is ~160 LOC of boilerplate computing per-replicate means, SEMs, t-tests, and formatting — work that should go through `default_scalar_comparison()`. Extract a shared `default_multi_run_comparison()` in `analyses/stats.py` (see Pass 10 for the full cross-plugin family) and reduce `rg.compare()` to ~40 LOC.
- **M3** — `distances/` (covered here for size) privately imports `DistancePairAggregatedResult`. Promote to `analyses/shared/distance_pair_result.py` so other plugins can reuse it.

### MINOR
- **m1** — Several plugins carry dead lazy imports inside `compute_replicate` that are never called (leftover from refactors).
- **m2** — No plugin validates chain-letter settings (`protein_chain: str = "A"` accepts any string); add `Literal` or `constr(regex=r"^[A-Z]$")`.

### NIT
- Plugin docstrings vary in depth; standardize on the rmsf template.

## Commit Plan

1. `feat(analyses): settings_fingerprint populated in rmsf aggregated result`
2. `feat(analyses): settings_fingerprint populated in catalytic_triad aggregated result`
3. `feat(analyses): settings_fingerprint populated in secondary_structure aggregated result`
4. `refactor(analyses): promote DistancePairAggregatedResult to shared`
5. `refactor(analyses): simplify rg.compare via default_multi_run_comparison` *(depends on Pass 10 stats extraction; can defer)*
6. `chore(analyses): remove dead lazy imports in simpler plugins`
7. `feat(analyses): validate chain-letter plugin settings`

## Verification

```bash
pixi run -e build pytest tests/analyses/plugins/test_{rmsf,catalytic_triad,secondary_structure,rg}.py -v
# Stale cache detection: mutate a setting, rerun, confirm recompute triggers
```
