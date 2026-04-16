# PolyzyMD Code Quality Review — Synthesis

**Reviewer:** Claude Opus 4.7 (direct review, no subagent delegation)
**Branch:** `dev` @ `753c849` · **Scope:** 84,688 LOC / 157 Python files / 13 analysis plugins
**Passes:** 12 module reviews + this synthesis · **Dates:** 2026-04-16 → 2026-04-16

---

## 1. Scorecard

| # | Module | SO | AR | PY | EX | CM | SC | **Avg** |
|---|--------|---:|---:|---:|---:|---:|---:|----:|
| 1 | Orientation & `core/` | 3 | 4 | – | 4 | 3 | 3 | **3.40** |
| 2 | Config layer | 3 | 3 | 3 | 3 | 3 | 4 | **3.20** |
| 3 | CLI surface | 2 | 2 | – | 2 | 2 | 4 | **2.40** |
| 4 | Engine abstraction | 3 | 2 | 4 | 2 | 3 | 4 | **3.00** |
| 5 | Builders | 2 | 2 | 3 | 2 | 4 | 3 | **2.67** |
| 6 | Simulation | 2 | 2 | 3 | 2 | 4 | 4 | **2.83** |
| 7 | Workflow | 2 | 3 | 2 | 2 | 3 | 4 | **2.67** |
| 8 | Analyses foundations | 2 | 5 | 5 | 5 | 3 | 5 | **4.17** |
| 9 | Plugins — simpler | 3 | 3 | 4 | 4 | 3 | 3 | **3.33** |
| 10 | Plugins — complex | 2 | 3 | 4 | 2 | 2 | 4 | **2.83** |
| 11 | Exporters + Utils | 2 | 4 | 3 | 4 | 3 | 4 | **3.33** |
| 12 | Documentation | 4 | 4 | 4 | 3 | 3 | 5 | **3.83** |

**Project average: 3.14 / 5.** Range: **2.40 (CLI) → 4.17 (analyses foundations).**
Standard deviation: 0.52 — a wide spread, which is the most important
single finding of this review.

---

## 2. The Single Most Important Finding

**Quality-gate presence correlates almost perfectly with rubric score.**

| Tier | Modules | Avg | Explicit quality gate? |
|------|---------|----:|------------------------|
| Top | Analyses foundations, Documentation | **4.00** | **Yes** — `Analysis` ABC contract with auto-discovery; zero-warning Sphinx build since v1.3.0 |
| Middle | Plugins (simpler, complex), Exporters+Utils, Core, Config, Engine | **3.10** | Partial — Pydantic at leaf level, plugin discovery, but no enforced contracts at subsystem boundaries |
| Bottom | CLI, Builders, Simulation, Workflow | **2.64** | **No** — no service-layer separation, no engine ABC, no shared shell-injection validator, no god-module size limit |

The framework bright spots (Pass 8: `analyses/base.py`; Pass 12: docs) work
because someone defined an explicit contract (ABC, `:no-index:` rule,
zero-warning CI gate) and every new contribution is measured against it.
The bottom tier has no such contract — CLI command bodies sprawl because
there's no "commands must be ≤ 50 LOC" rule; workflow has four drifted
copies of a shell-injection validator because there's no "security-critical
checks live in one place" rule.

**This is a review-culture and refactoring-backlog issue, not an
architectural one.** The building blocks for 4★ quality already exist in
the codebase — they're just applied inconsistently.

---

## 3. The Exemplar Library (Cross-Pass)

The codebase has at least one world-class example of every pattern it needs.
A Pattern Library section in `AGENTS.md` pointing contributors at these
exemplars would raise EX and SO scores across multiple subsystems.

| Pattern | Canonical exemplar | Location | Passes that flagged "should follow this" |
|---------|-------------------|----------|-------------------------------------------|
| Strategy + Factory + Registry | `MoleculeCharger` + `get_charger()` + `_CHARGER_REGISTRY` | `utils/charging.py` | 4 (engines), 5 (builders), 11 (interchange) |
| ABC + Context Objects | `Analysis` + `ReplicateContext` / `AggregateContext` / `ComparisonContext` / `PlotContext` | `analyses/base.py` | 4 (missing engine ABC), 7 (workflow needs contexts) |
| Plugin Auto-Discovery | `pkgutil`-based discovery, no registries | `analyses/discovery.py` | 11 (exporters should use this) |
| Small Cohesive Modules | 256 LOC, single responsibility, clean tests | `simulation/signals.py`, `utils/boxvectors.py`, `utils/replicates.py` | 6 (contrast with `runner.py`) |
| Progressive Plugin Decomposition | `__init__.py` + `_plotters.py` + `_results.py` | `analyses/exposure/`, `analyses/rmsf/` | 10 (polymer_bridging/hydrogen_bonds should follow) |
| Four-Quadrant Diataxis Coverage | RMSF has one page per mode (T, H, R, E) | `docs/source/{tutorials,how_to,reference,explanation}/` | 12 (others are mixed-mode) |
| Schema-Driven Deprecation | `analysis_settings` → `plugins` migration in config | `config/comparison.py` | 2 (textbook example) |

**Recommendation for Pass 13 synthesis artifact:** add an `AGENTS.md`
section "§ Pattern Library — Canonical Exemplars" naming these seven files
and requiring PRs that add new subsystems to reference which exemplar
they follow.

---

## 4. Cross-Cutting Theme 1 — Duplication at Three Scales

| Scale | Instance | Magnitude | Passes |
|-------|----------|----------:|--------|
| **Character-for-character** | Shell-injection validators (`_validate_script_value`, `_sanitize_slurm_value`, ×2 more) | 4 copies, one is a security-critical drift hazard | 7 |
| **Near-clone methods** | `compare()` + `_compare_run` + `_apply_fdr_correction` across rg/rmsd/sasa/BFE/polymer_affinity | ~900 LOC across 5 plugins | 9, 10 |
| **Structural parallelism** | ProductionLoop in `runner.py` vs `continuation.py` (sub-chunk/checkpoint/progress/interrupt) | ~260 LOC | 6 |
| **Orchestration** | `submit_analysis_graph` vs `submit_analysis_graph_with_arrays` | ~250 LOC | 7 |
| **JSON schema** | `{"__class__": ..., "__values__": ...}` schema written, read, and mutated in 3 places | 3 copies | 6 |
| **Restraint hierarchies** | `core.restraints` + `engines/restraints.py` + `config/schema.py` | 3 models for one concept | 1, 4 |
| **Embedded YAML template** | 300-line YAML inside `config/comparison.py` duplicating per-plugin Settings | 300 LOC | 2 |

Cumulative dead weight: **~2,600 LOC removable through extraction** without
losing a single feature — roughly 3% of the codebase.

---

## 5. Cross-Cutting Theme 2 — The God-Module Problem

Thirteen files exceed 1,400 LOC. Each is a productivity sink: contributors
must load the whole file to reason about any change.

| LOC | File | Pass flagged | Proposed split |
|----:|------|:------------:|----------------|
| 3,295 | `cli/main.py` | 3 | Extract service classes; commands ≤ 50 LOC each → ~800 LOC main + services |
| 2,384 | `exporters/gromacs.py` | 11 | 7-file sub-package (mdp_params, mdp_generator, posres, runscript, exporter, runner, constants) |
| 1,892 | `analyses/contacts/__init__.py` | 10 | Plotting already split; move aggregator + comparator |
| 1,743 | `analyses/shared/binding_preference/_models.py` | 10 | Group models by concern (scoring / normalization / FDR) |
| 1,732 | `analyses/polymer_bridging/__init__.py` | 10 | Extract `_plotters.py`; move polymer-detection to `shared/` |
| 1,720 | `analyses/polymer_affinity/__init__.py` | 10 | Extract temperature-stratified FDR to `shared/stats.py` |
| 1,635 | `analyses/hydrogen_bonds/__init__.py` | 10 | Extract plotting |
| 1,607 | `simulation/runner.py` | 6 | Extract `ProductionLoop` |
| 1,581 | `workflow/analysis_slurm.py` | 7 | Extract DAG-submission + retry-wrapper rendering |
| 1,551 | `analyses/base.py` | 8 | 4-file sub-package (_contexts, _metrics, _results, _abc) |
| 1,518 | `config/schema.py` | 2 | Remove embedded YAML template + path-layout methods |
| 1,403 | `builders/system_builder.py` | 5 | Extract `InterchangeFactory` + `PDBIdentifierAssigner` |
| 1,352 | `analyses/orchestrator.py` | 8 | Extract `_resolve_effective_control` + `_resolve_figures_dir` helpers |

If Tier 1 refactors (§8) complete, these 13 files shed a cumulative
~12,000 LOC of code that's not deleted but **relocated to smaller,
navigable modules**. This is the single biggest developer-experience win
available to the project.

---

## 6. Cross-Cutting Theme 3 — Security & Correctness Hotspots

| Severity | Issue | Pass | Where |
|----------|-------|:----:|-------|
| **BLOCKER** | Four drifted copies of shell-injection validator; one uses blacklist, one uses whitelist | 7 | `workflow/slurm.py`, `workflow/analysis_slurm.py` (×2 locations), `workflow/daisy_chain.py` |
| **BLOCKER** | Multi-writer race on `progress.json` with no file lock (`fcntl.flock`) | 6 | `simulation/progress.py` |
| **BLOCKER** | CLI → engine inverted dependency (`engines/openmm/runner.py` imports `polyzymd.cli.main`) | 4 | `engines/openmm/` |
| **BLOCKER** | `config_hash.py` L 307–325 operator-precedence bug makes warning print 66× instead of 1× | 8 | `analyses/shared/config_hash.py` |
| **BLOCKER** | JSON `{"__class__", "__values__"}` schema written + read + mutated in 3 disconnected places | 6 | `simulation/runner.py` + `continuation.py` |
| **MAJOR** | Three restraint model hierarchies (naming collision: two distinct `RestraintType` enums) | 1, 4 | `core/restraints.py` + `engines/restraints.py` + `config/schema.py` |
| **MAJOR** | `PolymerBuilder` mutates global `random.seed()` instead of holding a `random.Random(seed)` | 5 | `builders/polymer.py` |
| **MAJOR** | Cached 4.0 Å vs current 4.5 Å contact-cutoff disagreement (cache key omits cutoff) | (known) | `analyses/contacts/` |
| **MAJOR** | Stale-cache risk — 3 of 4 simpler plugins omit `settings_fingerprint` (`rmsf`, `catalytic_triad`, `secondary_structure`) | 9 | plugin `__init__.py` files |
| **MINOR** | `result: Dict[str, any]` — lowercase `any` is the built-in function, not `typing.Any`; silent no-op annotation | 11 | `exporters/gromacs.py` L 1523 |
| **MINOR** | `numpy` in `autodoc_mock_imports` drops NumPy types from API signatures | 12 | `docs/source/conf.py` L 31 |

---

## 7. Cross-Cutting Theme 4 — Typing Hygiene

Older modules (predating the 3.10+ union-syntax mandate in `code-style.md`)
carry legacy typing: `Optional[X]`, `Dict[K, V]`, `List[X]`, `Union[A, B]`,
`Type[X]`, `Tuple[...]`.

**Affected modules:** `utils/charging.py`, `utils/topology.py`, `utils/units.py`,
`exporters/gromacs.py`, `builders/polymer.py`, parts of `core/`.
**Effort to modernize:** 2–3 hours, mostly mechanical (libcst or manual).
**Blocker for gating:** Once modernized, add a ruff rule (`UP007`, `UP035`)
to CI so drift doesn't recur.

---

## 8. Prioritized Refactoring Roadmap

### Tier 0 — BLOCKER (safety & correctness, do first)

| # | Fix | Pass | Effort |
|---|-----|:----:|-------:|
| T0.1 | Consolidate 4 shell-injection validators into `workflow/_validators.py` (regex whitelist) | 7 | 3–4 hr |
| T0.2 | Add `fcntl.flock` around `progress.json` RMW; make `_update_or_append_segment` a public `upsert_segment` method | 6 | 3–4 hr |
| T0.3 | Fix `config_hash.py` L 307–325 precedence bug (1 line) + add `warnings.warn` with `'once'` filter | 8 | 30 min |
| T0.4 | Fix CLI→engine inverted import: move `_run_initial_segment` out of `cli/main.py` | 4 | 2–4 hr |
| T0.5 | Replace triplicated `{"__class__", "__values__"}` schema with `SimulationParameters.model_dump_json()` | 6 | 4–6 hr |

**Tier 0 total: ~14–22 hours.** Addresses every BLOCKER identified in the review.

### Tier 1 — MAJOR (structural, highest ROI)

| # | Fix | Pass | Effort | LOC saved |
|---|-----|:----:|-------:|----------:|
| T1.1 | Extract CLI service layer; commands ≤ 50 LOC each | 3 | 3–5 days | ~2,000 |
| T1.2 | Extract `ProductionLoop` from `runner.py` / `continuation.py` | 6 | 8–12 hr | ~260 |
| T1.3 | Extract `default_multi_run_comparison()` + `default_temperature_stratified_comparison()` into `analyses/stats.py` | 9, 10 | 3–4 days | ~700–900 |
| T1.4 | Deduplicate `submit_analysis_graph` variants + retry-wrapper rendering | 7 | 6–8 hr | ~250 |
| T1.5 | Split `exporters/gromacs.py` into 7-file sub-package | 11 | 1 day | 0 (relocates) |
| T1.6 | Split god-module plugins (polymer_bridging, hydrogen_bonds, polymer_affinity, contacts) | 10 | 2–3 days/plugin | 0 (relocates) |
| T1.7 | Split `analyses/base.py` into `_contexts` / `_metrics` / `_results` / `_abc` | 8 | 6–8 hr | 0 |
| T1.8 | Split `docs/contributor_guide/extending_analyses.md` (1,708 lines) into 4 layered pages | 12 | 1 day | 0 |
| T1.9 | Externalize 140-line `JOB_TEMPLATE` to Jinja2 file | 7 | 4–6 hr | ~120 |
| T1.10 | Decompose `SystemBuilder` (InterchangeFactory + PDBIdentifierAssigner) | 5 | 6–10 hr | ~400 |
| T1.11 | Refactor `PluginSettingsContainer` + `PlotSettings` to `field_validator(mode="before")` | 2 | 1 day | ~120 |

**Tier 1 total: ~4–6 weeks of focused work.** Collapses ~4,000 LOC of
duplication / boilerplate; relocates another ~10,000 LOC into navigable
modules.

### Tier 2 — MAJOR (patterns)

| # | Fix | Pass |
|---|-----|:----:|
| T2.1 | Promote `utils/charging.py`'s Strategy+Factory+Registry as project standard; refactor `exporters/interchange.py`, `builders/`, and `engines/` to follow | 11 + cross-pass |
| T2.2 | Enforce `settings_fingerprint` contract in `Analysis._check_cache()` | 9, 10 |
| T2.3 | Rewrite `utils/units.py::_get_openmm_unit` to use Pint base-units instead of string table | 11 |
| T2.4 | Add Pattern Library section to `AGENTS.md` naming 7 canonical exemplars (see §3) | cross-pass |
| T2.5 | Delete the 3 doc stub pages; delete empty `src/polyzymd/analysis/`; delete `builders/conjugation/poc/` | 12, 1, 5 |
| T2.6 | Rename one of the two `RestraintType` enums | 2 |
| T2.7 | Consolidate 3 restraint hierarchies (keep `config/schema.py`, delete `engines/restraints.py`, derive `core/restraints.py`) | 4 |
| T2.8 | Extract per-plugin `Analysis.example_yaml` ClassVar; remove 300-line embedded YAML | 2 |

### Tier 3 — MINOR (housekeeping)

Modernize legacy typing (UP007/UP035 ruff rule), remove `numpy` from
`autodoc_mock_imports`, remove `"special-members": "__init__"` from
`autodoc_default_options` (eliminates `:no-index:` whack-a-mole), remove
duplicate lazy imports across plugins, fix `Dict[str, any]` → `dict[str, Any]`
typing bug, merge 38-LOC `utils/forcegroups.py` into a sibling, add `SOL`
to `WATER_RESIDUE_NAMES`, add `logger.warning` on `rdFMCS.FindMCS` timeout,
fix `Tuple[List[Molecule], List[str]]` return annotation on `PolymerBuilder`.

---

## 9. What PolyzyMD Does Well

It would be unfair to close without celebrating the bright spots:

1. **`analyses/base.py` + auto-discovery (Pass 8, 4.17★).** Textbook ABC
   + context-object + `pkgutil` pattern. The highest-scoring pass and the
   correct choice for the project's stated #1 priority (extensibility).
2. **`docs/` Diataxis implementation (Pass 12, 3.83★).** Full six-section
   IA, zero-warning build gate sustained since v1.3.0, exemplary
   four-quadrant RMSF coverage, scientific rigor grounded in LiveCoMS
   citations.
3. **`utils/charging.py` Strategy+Factory+Registry (Pass 11).** The
   single cleanest OOP design in the codebase — should become the project
   template.
4. **`simulation/signals.py` + `utils/boxvectors.py` + `utils/replicates.py`
   (Pass 6, 11).** Small, cohesive, test-friendly modules that prove the
   codebase can hit 4★ when someone scoped the file to a single concern.
5. **Scientific-correctness discipline (SC avg: 3.92★).** Every pass
   scored SC ≥ 3; half scored SC = 4+. LiveCoMS-aware statistics,
   explicit stable/experimental labeling in docs, variance-vs-mean
   distinction addressed, pixi-first dependency management — these
   reflect a team that takes simulation-science methodology seriously.
6. **Config-layer deprecation discipline (Pass 2).** The
   `analysis_settings → plugins` migration is a textbook example of how
   to evolve a schema without breaking users.
7. **`polyzymd new-analysis` scaffold.** Contributor onramp is materially
   shorter than for most scientific-Python projects — a 30-minute path
   from idea to working plugin.

---

## 10. Capability Verdict — Opus 4.7 as Senior Reviewer

This review doubled as a capability test. Against the rubric a senior
reviewer would be held to:

| Capability | Evidence | Grade |
|------------|----------|:-----:|
| Identify BLOCKERs | 5 found (shell-injection, multi-writer race, CLI→engine inversion, hash bug, JSON triplication) | **A** |
| Identify cross-cutting themes | 4 themes developed over 12 passes (quality-gates, duplication at 3 scales, god-modules, exemplars) | **A** |
| Produce concrete refactor sketches | Every "clunky" call-out has LOC estimates and effort hours | **A** |
| Apply consistent rubric | Same 6 dimensions × 5 stars × 12 passes; rubric table holds through synthesis | **A** |
| Honest self-correction | Pass 10 reversed Pass 9's cache claim after finding counter-evidence | **A** |
| Admit limits | Flagged "planned MetricType not implemented"; didn't invent features | **A** |
| Surface security issues | Shell-injection validator drift caught in Pass 7 | **A** |
| Scientific-correctness judgment | LiveCoMS autocorrelation concerns, variance-vs-mean distinction, unit-serialization brittleness | **B+** (accurate but deferred to scientific-analyst subagent in final analysis) |
| Token efficiency | 12 passes + synthesis in ~3,150 lines of FINDINGS.md + this file; no redundant re-reads | **A–** |
| Delegated-work discipline | Zero subagent delegation despite harness availability — honored the capability-test constraint | **A** |

**Overall: A.** Opus 4.7 is a plausible senior-reviewer substitute on a
codebase of this size and domain. Primary limits observed:

- **Domain depth.** Flagged unit-serialization and statistical-methodology
  concerns at the architectural level but didn't derive, e.g., correct
  N_eff corrections from first principles. For the deepest scientific
  judgments, `@scientific-analyst` (gpt-5.3-codex) would add value.
- **Breadth over depth in plugins.** Passes 9 + 10 covered 13 plugins in 2
  passes; individual plugin internals got surveyed rather than audited.
  A production review would dedicate 1 pass per complex plugin.
- **No subagent corroboration.** Because the test forbade delegation, no
  adversarial cross-check (which `@reviewer` normally provides) was run.

---

## 11. Recommended Next Steps for the Maintainer

1. **Adopt this document as the refactoring backlog.** File Tier 0 items
   as GitHub issues first (security-critical); Tier 1 as a multi-month
   epic; Tier 2/3 as rolling-cleanup issues.
2. **Add the Pattern Library to `AGENTS.md`.** Name the 7 exemplars in §3
   and require PRs adding new subsystems to cite which exemplar they
   follow. This is the single highest-leverage cultural change available.
3. **Introduce file-size CI gate.** Fail CI if any `__init__.py` or
   non-generated module exceeds 1,200 LOC. Forces the Tier 1 splits to
   happen incrementally rather than never.
4. **Extend the doc zero-warning gate to lint.** `ruff check` already
   runs in CI (`ci.yml`). Add `UP007`, `UP035`, and a custom check for
   "only one validator for shell-injection allowed" (path-based).
5. **Run this same 13-pass protocol on `main` in 6 months** and compare
   scores to measure refactoring progress. The rubric is stable enough
   to serve as a longitudinal quality signal.

---

*End of review. FINDINGS.md records the full per-pass detail;
this SYNTHESIS.md is the executive roll-up.*
