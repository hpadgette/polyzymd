# Pass 7 — `workflow/`

**FINDINGS.md:** L1513–1813 | **Rubric:** 3.00★ (SO 2, AR 3, PY 3, EX 3, CM 3, SC 4)
**Files:** `src/polyzymd/workflow/{slurm,daisy_chain,analysis_slurm,slurm_submit,_validators}.py`

**Status:** CLOSED ✅ (6 of 8 items actioned; M2 and M3 documented as
already-resolved; m2 declined pending further user input)

## Findings

### BLOCKER
- **B1** — Four shell-injection validators have drifted: `_validate_script_value`, `_sanitize_slurm_value`, `_validate_account`, plus an inlined regex check. Different allow-sets, different error messages, same purpose. Consolidate into `workflow/_validators.py` with a single regex whitelist (`^[A-Za-z0-9._\-/=:+,@]+$`) and a `safe_sbatch_value()` helper. **→ Landed as `ba14e0d`.**

### MAJOR
- **M1** — `submit_analysis_graph` and `submit_analysis_graph_with_arrays` share ~40 LOC of identical failure-handling logic (cancel-and-sidecar). The happy-path dependency-graph walking is *not* near-duplicate (rep-fan-out vs per-condition-array), so the reviewer's "~250 LOC of dependency-graph walking" estimate was high. Extract `_handle_submission_failure(exc, submitted_job_ids, submission_error_path, failure_log_message)` helper. **→ Landed as `e4ff706`.**
- **M2** — `_render_retry_wrapper` string concatenation is 80+ lines inline. **→ Not present in tree; grep finds zero matches in `src/polyzymd/`. Already resolved before this review pass.**
- **M3** — `_safe_read_status` duplicates error handling across three call sites; unify. **→ Not present in tree; grep finds zero matches. Already resolved.**
- **M4** — 140-line `JOB_TEMPLATE` string literal. Externalize to `workflow/templates/slurm_job.sh.template`. Jinja2 rejected (again) for consistency with Pass 4 GROMACS precedent `7bf6016` — bash `${VAR}` conflicts with Jinja2 syntax, Python `str.format` works cleanly with `{{}}` escaping. **→ Landed as `5fb64ac`.**

### MINOR
- **m1** — Dead `JobContext` dataclass (constructed, never read). **→ Landed as `f867e77`.**
- **m2** — `DaisyChainConfig`/`DaisyChainSubmitter` names imply chained linear dependency; actual behavior is DAG submission. Rename to `DependencyGraphConfig`/`DependencyGraphSubmitter` (alias old names for one release). **→ DECLINED pending user input (see below).** 87 files and 177 references are affected, including the CLI surface, user-facing docs, and the module filename itself. The premise is also debatable: the bash self-resubmission template *is* a linear chain per-replicate (each job `sbatch`s the same script on exit), and the DAG semantics live in the analysis pipeline (`analysis_slurm.py`), not in `daisy_chain.py`. The current name reflects the per-replicate resubmission mechanism accurately.
- **m3** — SLURM status polling uses `subprocess.run` without `timeout`; add 30s timeout. **→ Landed as `a1966ae`.** Audit found 6 of 7 subprocess calls in `analysis_slurm.py`, `daisy_chain.py`, and `slurm_submit.py` lacked timeouts; added `timeout=30` + `TimeoutExpired` handlers at every site.

### NIT
- `SubmissionResult` should be frozen + hashable. **→ Landed as `04ee128`.**

## Commits Landed

| SHA | Subject |
|-----|---------|
| `ba14e0d` | fix(workflow): consolidate shell-injection validators into _validators.py (pre-session) |
| `f867e77` | chore(workflow): delete unused JobContext dataclass |
| `a1966ae` | fix(workflow): add 30s timeout to SLURM subprocess calls |
| `04ee128` | refactor(workflow): make SubmissionResult frozen and hashable |
| `5fb64ac` | refactor(workflow): externalize self-resubmitting SLURM job template |
| `e4ff706` | refactor(workflow): extract _handle_submission_failure helper |

## Declined / Deferred

- **m2 (DaisyChain → DependencyGraph rename)** — deferred. 87 affected files
  including CLI commands, user configs, and module filenames. The reviewer's
  semantic argument does not survive close inspection: the name accurately
  describes the self-resubmission chain. Would require explicit user approval
  given breaking-change impact; `daisy_chain` is also referenced externally
  in user SLURM scripts and configuration YAML.

## Verification

```bash
pixi run -e build ruff check src/polyzymd/workflow/
pixi run -e build black --check src/polyzymd/workflow/
pixi run -e build pytest tests/ -q  # 2102 passed, 6 skipped
```
