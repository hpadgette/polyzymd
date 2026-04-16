# Pass 9 — Simpler Analysis Plugins

**FINDINGS.md:** L2258–2490 | **Rubric:** 4.00★
**Plugins:** `rmsf/`, `catalytic_triad/`, `secondary_structure/`, `rg/`

**Status:** ✅ Complete (M2 deferred to Pass 10)

## Findings & Outcomes

### MAJOR
- **M1** ✅ **Done (`6a3cecd`)** — Original reviewer framing was misleading (the fingerprint IS written into aggregated results via `AggregatedResultMixin`), but the real defect was that 3 of 5 plugins (rmsf, catalytic_triad, secondary_structure) did not embed the fingerprint in their **cache filenames**, so `validate_settings_fingerprint(None, settings)` fell through the backward-compatibility branch and silently loaded stale caches on settings change. Fix extended to all 5 plugins uniformly: added `settings_cache_suffix()` helper in `shared/config_hash.py` and embedded `_s<8hex>` into per-replicate and aggregated filenames for rmsf, catalytic_triad, secondary_structure, rg, rmsd. rg/rmsd previously embedded a raw 8-hex tag that failed the `_s<fp>` regex → now matches.
- **M2** — Deferred to Pass 10 (`rg.compare` refactor depends on `default_multi_run_comparison()` extraction).
- **M3** ✅ **Done (`1eecd8b`)** — Promoted `DistancePairResult` and `DistancePairAggregatedResult` to `analyses/shared/distance_pair_result.py`. `distances/_results.py` re-exports both for backward compatibility; `catalytic_triad` now imports from `shared/`.

### MINOR
- **m1** ❌ **Declined (premise false)** — Audited `compute_replicate` lazy imports across rmsf, catalytic_triad, secondary_structure, rg, rmsd: no pre-existing dead imports found. A single dead import of `settings_cache_suffix` in catalytic_triad (introduced by M1 fix and promptly removed in `e2bdfdd`) was the only hit.
- **m2** ✅ **Done (`be70d46`)** — Added `pattern=r"^[A-Z]$"` to all 6 chain-letter Pydantic fields: `secondary_structure.chain_id`, `exposure.protein_chain`, `exposure._sasa_config.chain_id`, `contacts.polymer_chain`, `binding_free_energy.polymer_chain`, `polymer_affinity.polymer_chain`. Chose regex over `Literal[...]` to preserve multi-chain flexibility (systems may legitimately use any single-letter chain ID). Regression test added on secondary_structure.

### NIT
- Plugin docstring standardization: **declined** — out of scope for this pass; existing docstrings are adequate and vary stylistically in ways that aren't actively confusing.

## Commits

1. `6a3cecd` fix(analyses): embed settings fingerprint in cache filenames uniformly
2. `e2bdfdd` chore(analyses): drop unused lazy import in catalytic_triad compute_replicate
3. `1eecd8b` refactor(analyses): promote DistancePair[Aggregated]Result to shared/
4. `be70d46` fix(analyses): validate chain-letter fields as single uppercase A-Z

## Verification

```bash
pixi run -e build pytest tests/ -q
# Baseline maintained: 2102 passed, 6 skipped
```
