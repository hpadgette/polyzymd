# PolyzyMD Code Quality Review — Master Plan

**Reviewer:** Claude Opus 4.7 (coordinator, direct review — no subagent delegation)
**Branch:** `dev` (576 commits ahead of `main`)
**Review date started:** 2026-04-16
**Commit at review start:** `753c849` (Merge PR #54, docs-cleanup)

## Objective

Assess the quality of the PolyzyMD codebase — a computational toolkit for
enzyme-polymer conjugate MD simulations — across code, architecture, and
documentation. The dev branch ships a major feature: a `comparison.yaml`-driven
analysis/comparison pipeline that auto-dispatches trajectory analyses
(locally or via SLURM), aggregates across replicates, compares conditions,
and generates plots.

The review doubles as a capability evaluation of Claude Opus 4.7 as a
senior code reviewer, so all passes are performed directly by the coordinator
using read-only tools — **no delegation to gpt-5.x subagents**.

## Scope (dev branch snapshot)

- **84,688 LOC** across **157 Python files**
- **13 analysis plugins** under `analyses/` (new plugin system)
- **New `engines/` layer** — MD engine abstraction (OpenMM + GROMACS)
- Two large CLIs: `cli/main.py` (3,295 LOC) and `cli/compare.py` (1,716 LOC)
- Legacy `analysis/` module is an empty shell (fully deprecated, safe to delete)

### Largest files (smell candidates)

| LOC | File |
|----:|------|
| 3,295 | `cli/main.py` |
| 2,384 | `exporters/gromacs.py` |
| 1,892 | `analyses/contacts/__init__.py` |
| 1,815 | `analyses/contacts/_plotters.py` |
| 1,743 | `analyses/shared/binding_preference/_models.py` |
| 1,732 | `analyses/polymer_bridging/__init__.py` |
| 1,720 | `analyses/polymer_affinity/__init__.py` |
| 1,716 | `cli/compare.py` |
| 1,635 | `analyses/hydrogen_bonds/__init__.py` |
| 1,607 | `simulation/runner.py` |
| 1,581 | `workflow/analysis_slurm.py` |
| 1,551 | `analyses/base.py` |
| 1,518 | `config/schema.py` |
| 1,418 | `analyses/binding_free_energy/__init__.py` |
| 1,408 | `analyses/distances/__init__.py` |
| 1,403 | `builders/system_builder.py` |
| 1,352 | `analyses/orchestrator.py` |
| 1,172 | `analyses/shared/binding_preference/_compute.py` |
| 1,135 | `config/comparison.py` |

## Review Rubric (applied per pass)

Each pass rates the module on these dimensions (1-5 stars):

1. **SOLID / OOP design** — OCP adherence, ABC contracts, LSP compliance,
   composition vs inheritance, interface segregation.
2. **Architectural fit** — layering, lazy imports, registry/plugin patterns,
   data flow, separation of concerns.
3. **Pydantic v2 correctness** — validators, serialization, typing.
4. **Extensibility** — can a contributor add a new plugin / engine /
   comparator / plotter without editing core? (Project's stated #1 priority.)
5. **Clarity & maintainability** — file size, naming, function length,
   docstrings, cyclomatic complexity proxies.
6. **Scientific correctness smells** — unit handling, reproducibility,
   statistical methodology, selection semantics.

Each pass ends with:
- **Top 3 concrete fixes** (priority-ranked)
- **"Clunky parts" call-outs** — places where refactoring would pay off

## Sub-Task Plan (13 passes)

Delivery: one pass per turn, appended to `FINDINGS.md` on disk. User gates
between passes. Context hygiene: each pass reads only what it needs and
refers to prior findings by heading rather than quoting them.

| # | Pass | Primary Targets |
|---|------|-----------------|
| 1 | **Orientation & core** | `__init__.py`, `core/`, package-level conventions, import graph |
| 2 | **Config layer** | `config/schema.py` (1,518), `config/comparison.py` (1,135), loaders |
| 3 | **CLI surface** | `cli/main.py` (3,295), `cli/compare.py` (1,716), scaffold, helpers |
| 4 | **Engine abstraction** | `engines/base.py`, `openmm/`, `gromacs/`, `restraints.py`, `bias.py` |
| 5 | **Builders** | `builders/system_builder.py` (1,403), `solvent.py`, new `conjugation/` |
| 6 | **Simulation** | `simulation/runner.py` (1,607), `progress.py` (1,033), signals |
| 7 | **Workflow** | `workflow/slurm.py`, `analysis_slurm.py` (1,581), `daisy_chain.py` |
| 8 | **Analyses foundations** | `analyses/base.py` (1,551), `discovery.py`, `orchestrator.py` (1,352), `stats.py`, `shared/` |
| 9 | **Plugins — simpler** | rmsf, rg, rmsd, sasa, catalytic_triad, secondary_structure, exposure |
| 10 | **Plugins — complex** | contacts, binding_free_energy, polymer_affinity, polymer_bridging, hydrogen_bonds, distances |
| 11 | **Exporters + Utils** | `exporters/gromacs.py` (2,384), utils/ |
| 12 | **Documentation** | `docs/source/` structure, Diataxis fit, docstring quality, build health |
| 13 | **Synthesis** | Cross-cutting themes, priority-ranked backlog, capability verdict |

## Artifact Layout

```
review/opus-4.7/
├── MASTER_PLAN.md      # this file — frozen plan + scope
├── FINDINGS.md         # appended per pass; living review log
└── SYNTHESIS.md        # produced at Pass 13 — consolidated report
```

## Ground Rules

- **Read-only** reviews — no edits to production code.
- Each pass ≤ 1,500 words in `FINDINGS.md` + rubric scores table.
- Findings reference file paths with line numbers where useful.
- Severity labels: **BLOCKER** / **MAJOR** / **MINOR** / **NIT**.
- "Clunky" items always get a concrete refactor sketch.
- User approval gate between every pass; user can re-order or skip.

## Known Context Caveats

- Legacy `src/polyzymd/analysis/` still exists on disk but is empty — review
  will recommend formal removal.
- `AGENTS.md` describes the dev-branch plugin system; some nuances (e.g.
  planned `MetricType` classification) are aspirational, not implemented.
- Untracked directories (`builders/conjugation/`, `my_first_analysis/`, etc.)
  will be inspected but noted as pre-merge WIP.
