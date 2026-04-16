# Pass 10 — Complex Analysis Plugins

**FINDINGS.md:** L2491–2679 | **Rubric:** 3.67★
**Plugins:** `contacts/` (1,892), `hydrogen_bonds/` (1,635), `polymer_bridging/` (1,732), `polymer_affinity/` (1,720), `binding_free_energy/`, `sasa/`, `exposure/`, `rmsd/`, `distances/`

## Findings

### MAJOR
- **M1** — **Family A duplication (~540 LOC)**: `rg`, `rmsd`, `sasa` each reimplement nearly identical `compare()`: load per-condition aggregated JSON → build replicate-value arrays → t-test vs control → rank → format. Extract `default_multi_run_comparison(ctx, metric_extractor)` in `analyses/stats.py`.
- **M2** — **Family B duplication (~300 LOC)**: `binding_free_energy` and `polymer_affinity` implement near-identical temperature-stratified comparison. Extract `default_temperature_stratified_comparison(ctx, ...)` in `analyses/stats.py`.
- **M3** — 4 plugins exceed 1,500 LOC single-module. Split god-modules:
  - `contacts/` → `_compute.py`, `_aggregate.py`, `_compare.py`, `_plotters.py` (partially done — finish), `_results.py`, `__init__.py`
  - `hydrogen_bonds/` → same structure
  - `polymer_bridging/` → same
  - `polymer_affinity/` → same (shares `_compute.py` primitives with BFE)
- **M4** — `_check_cache()` in several plugins ignores `settings_fingerprint`. Make the base `_check_cache()` enforce fingerprint equality; delete per-plugin overrides that skip it.

### MINOR
- **m1** — `sasa/` and `hydrogen_bonds/` use ad-hoc local hashing instead of `shared/settings_fingerprint`. Migrate.
- **m2** — `_condition_has_polymer` is redefined in 3 plugins; consolidate into `analyses/shared/polymer_detection.py`.
- **m3** — `hydrogen_bonds/` stores per-frame donor/acceptor lists without compression; check memory at scale (optionally gz the JSON sidecar).
- **m4** — `polymer_bridging/` mixes "bridging topology" and "persistence time" metrics — consider splitting into two plugins or clearly documenting in the module docstring.

### NIT
- `exposure/` and `rmsd/` exemplify progressive decomposition — cite in Pass 13 Pattern Library.

## Commit Plan

1. `feat(analyses): default_multi_run_comparison in stats.py`
2. `refactor(analyses): migrate rg to default_multi_run_comparison`
3. `refactor(analyses): migrate rmsd to default_multi_run_comparison`
4. `refactor(analyses): migrate sasa to default_multi_run_comparison`
5. `feat(analyses): default_temperature_stratified_comparison in stats.py`
6. `refactor(analyses): migrate binding_free_energy to default_temperature_stratified_comparison`
7. `refactor(analyses): migrate polymer_affinity to default_temperature_stratified_comparison`
8. `feat(analyses): shared polymer_detection helper`
9. `refactor(analyses): split contacts into sub-package modules`
10. `refactor(analyses): split hydrogen_bonds into sub-package modules`
11. `refactor(analyses): split polymer_bridging into sub-package modules`
12. `refactor(analyses): split polymer_affinity into sub-package modules`
13. `fix(analyses): enforce settings_fingerprint in base _check_cache`
14. `refactor(analyses): migrate sasa/hydrogen_bonds to shared settings_fingerprint`

## Verification

```bash
pixi run -e build pytest tests/analyses/plugins/ -v
pixi run -e build pytest tests/analyses/integration/ -v
# Line-count regression check — no plugin module > 1,200 LOC
pixi run -e build find src/polyzymd/analyses -name "*.py" ! -name "__init__.py" -exec wc -l {} + | sort -rn | head
```
