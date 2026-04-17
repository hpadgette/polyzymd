# Opus 4.7 Refactor — Per-Module Todo Index

> **Branch:** `opus-4.7-refactor` (off `dev` @ 753c849)
> **Source:** [FINDINGS.md](../FINDINGS.md) (12 passes, 3,147 lines) + [SYNTHESIS.md](../SYNTHESIS.md)
> **Rubric:** [MASTER_PLAN.md](../MASTER_PLAN.md) — 6 axes × 5★

## How to Use

Each pass has its own todo doc. Work one module at a time; pause for user
approval between modules. Every change lands as an **atomic conventional
commit** (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`, `test:`).

Prime a subagent's context by handing it the relevant `NN-*.md` file plus the
referenced sections of `FINDINGS.md`.

## Execution Order (Dependency-Aware)

BLOCKERs from Tier 0 first (architectural correctness), then Tier 1 MAJORs
grouped by module, then Tier 2 cross-cutting patterns, then Tier 3 housekeeping.

| # | Doc | Scope | Rubric | Blockers | Major | Est. Commits |
|---|-----|-------|--------|----------|-------|--------------|
| 01 | [01-core.md](01-core.md) | `core/`, delete `analysis/` | 3.83★ | 0 | 2 | 4–6 |
| 02 | [02-config.md](02-config.md) | `config/` | 3.50★ | 0 | 3 | 5–7 |
| 03 | [03-cli.md](03-cli.md) | `cli/` (3,295 LOC main.py) | **2.40★** | 0 | 4 | 8–12 |
| 04 | [04-engines.md](04-engines.md) | `engines/`, move `_run_initial_segment` | 2.83★ | **1** | 3 | 6–8 |
| 05 | [05-builders.md](05-builders.md) | `builders/` (SystemBuilder 1,403 LOC) | 2.67★ | **1** | 4 | 7–10 |
| 06 | [06-simulation.md](06-simulation.md) | `simulation/` (runner+continuation dup) | 3.00★ | **3** | 2 | 8–10 |
| 07 | [07-workflow.md](07-workflow.md) | `workflow/` (shell-injection validators) | 3.00★ | **1** | 4 | 6–9 |
| 08 | [08-analyses-foundations.md](08-analyses-foundations.md) | `analyses/{base,orchestrator,stats,shared}` | 4.17★ | **1** | 3 | 6–8 |
| 09 | [09-analyses-simpler.md](09-analyses-simpler.md) | rmsf/catalytic_triad/sec_struct/rg | 4.00★ | 0 | 3 | 5–7 |
| 10 | [10-analyses-complex.md](10-analyses-complex.md) | contacts/hbonds/bridging/affinity/BFE/sasa | 3.67★ | 0 | 4 | 10–14 |
| 11 | [11-exporters-utils.md](11-exporters-utils.md) | `exporters/gromacs.py` 2,384 LOC, `utils/` | 3.00★ | 0 | 3 | 5–7 |
| 12 | [12-documentation.md](12-documentation.md) | `docs/` Sphinx + MyST | 3.83★ | 0 | 2 | 4–6 |
| 13 | [13-cross-cutting.md](13-cross-cutting.md) | AGENTS.md pattern library, CI gates, typing | — | 0 | 3 | 3–5 |

**Total estimated commits:** 77–109

## Tier 0 BLOCKERs (do first within each module)

1. **Pass 4** — `_run_initial_segment` lives in `cli/main.py` but belongs in `simulation/runner.py` (architecture inversion)
2. **Pass 5** — `random.seed(seed)` in polymer builder leaks to global RNG (reproducibility hazard)
3. **Pass 6** — `runner.py` (1607) + `continuation.py` (906) duplicate ~260 LOC of production loop
4. **Pass 6** — Triplicated `{"__class__", "__values__"}` hand-rolled schema (use `model_dump_json`)
5. **Pass 6** — `progress.json` read-modify-write races without `fcntl.flock`
6. **Pass 7** — Four drifted shell-injection validators (security correctness)
7. **Pass 8** — `config_hash.py` L307–325 implicit-string-concat precedence bug

## Verification Gates

After each module:

```bash
pixi run -e build ruff check src/
pixi run -e build black src/ --check
pixi run -e build pytest tests/<module>/ -v
pixi run -e build mypy src/polyzymd/<module>  # if applicable
```

After docs changes:

```bash
pixi run -e build make -C docs clean html 2>&1 | grep -E "(WARNING|ERROR|build succeeded)"
# MUST show only "build succeeded." — zero warnings
```

## Progress Tracker

- [x] Pass 1 — core (5 commits, ending `60c3293`)
- [x] Pass 2 — config (13 commits, ending `8a0e6b8`)
- [x] Pass 3 — cli (9 commits, ending `b122540`; main.py 3,295→257 LOC, −92%)
- [x] Pass 4 — engines (4 commits `0555240`…`7bf6016`; B1 landed pre-Pass-3 as `6b56d7a`; m2/m3/NIT dismissed as obsolete or already-satisfied)
- [x] Pass 5 — builders (7 commits `54f6314`…`7513f90`; SystemBuilder 1403→958 LOC, −32%; M2/m4 declined on merits, M3 stale, m1/m2 N/A — untracked `conjugation/`)
- [x] Pass 6 — simulation (B1/B2/B3 + M1/M2 + m1 landed: `687fd55`, `89181ee`, `6b56d7a`, `64b3e13`, `3e59acb`, `e01661d`, `20bcea0`; m2/m3 declined — premises false)
- [x] Pass 7 — workflow (7 commits `ba14e0d`, `f867e77`, `a1966ae`, `04ee128`, `5fb64ac`, `e4ff706`; M2/M3 already resolved upstream; m2 DaisyChain rename declined — 87 files, premise debatable)
- [x] Pass 8 — analyses foundations (8 commits `b8bfbce`, `8be79e1`, `21aabb9`, `b7aeda7`, `27a7f86`, `b9a3fb1`, `4fc827d`; m2 `PlotContext.__post_init__` declined — reviewer premise factually wrong)
- [x] Pass 9 — analyses simpler (4 commits `6a3cecd`, `e2bdfdd`, `1eecd8b`, `be70d46`; M2 rg.compare refactor deferred to Pass 10 — depends on `default_multi_run_comparison` extraction; m1 dead-lazy-imports declined — premise false after audit)
- [x] Pass 10 — analyses complex (4 commits `961ca31`, `9013aea`, `d1e03e4`, `35f1dbf`; M1/M2/M3 declined with rationale — locality-over-DRY philosophy now documented in base ABC module docstring and instructions; m3/m4 deferred as low priority)
- [x] Pass 11 — exporters/utils (2 commits `8439131`, `c93fe1b`; M1 deferred as aesthetic-only; M2/M3/m2 declined — two reviewer premises factually wrong; NIT typing modernization deferred as dedicated pass)
- [x] Pass 12 — documentation (9 commits `917f767`, `d864640`, `84beb7a`, `4921ce9`, `dea497a`, `914f3bf`, `cd2f21f`, `785cc9b`, `edb1538`; M1/M2/m1/m3/m2-partial all landed + bonus docstring fix; M2 Diataxis split of 1708-line extending_analyses.md executed after user approval across tutorials/how_to/reference/explanation with original path retained as landing hub; m4 deferred to Pass 13; NIT declined — false premise, extensions already enabled)
- [x] Pass 13 — cross-cutting (3 commits `6090008`, `c51a8f6`, `6103c0c`; M1 Pattern Library section added to AGENTS.md with 7 canonical exemplars + soft ~1,200 LOC guideline reconciled with locality-over-DRY; M3 repo-wide PEP 604/585 typing modernization applied across 51 files via ruff --fix UP006/UP007/UP035/I001, then rules enabled in pyproject.toml; M2 hard CI LOC gate declined — replaced with soft AGENTS.md guideline per locality-over-DRY philosophy; m1/m2 6-month re-audit + PR template declined at user request)
