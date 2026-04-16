# Pass 7 — `workflow/`

**FINDINGS.md:** L1513–1813 | **Rubric:** 3.00★ (SO 2, AR 3, PY 3, EX 3, CM 3, SC 4)
**Files:** `src/polyzymd/workflow/{slurm,daisy_chain,analysis_slurm}.py`

## Findings

### BLOCKER
- **B1** — Four shell-injection validators have drifted: `_validate_script_value`, `_sanitize_slurm_value`, `_validate_account`, plus an inlined regex check. Different allow-sets, different error messages, same purpose. Consolidate into `workflow/_validators.py` with a single regex whitelist (`^[A-Za-z0-9._\-/=:+,@]+$`) and a `safe_sbatch_value()` helper.

### MAJOR
- **M1** — `submit_analysis_graph` and `submit_analysis_graph_with_arrays` share ~250 LOC of dependency-graph walking. Extract `_build_graph` + `_resolve_deps` helpers; keep two thin submitters that differ only in job-array rendering.
- **M2** — `_render_retry_wrapper` string concatenation is 80+ lines inline. Extract to Jinja2 template.
- **M3** — `_safe_read_status` duplicates error handling across three call sites; unify.
- **M4** — 140-line `JOB_TEMPLATE` string literal. Externalize to `workflow/templates/job.sh.j2`.

### MINOR
- **m1** — Dead `JobContext` dataclass (constructed, never read).
- **m2** — `DaisyChainConfig`/`DaisyChainSubmitter` names imply chained linear dependency; actual behavior is DAG submission. Rename to `DependencyGraphConfig`/`DependencyGraphSubmitter` (alias old names for one release).
- **m3** — SLURM status polling uses `subprocess.run` without `timeout`; add 30s timeout.

### NIT
- `SubmissionResult` should be frozen + hashable.

## Commit Plan

1. `fix(workflow): consolidate shell-injection validators into _validators.py` **[BLOCKER]**
2. `refactor(workflow): extract _build_graph and _resolve_deps helpers`
3. `refactor(workflow): externalize JOB_TEMPLATE to Jinja2 file`
4. `refactor(workflow): extract _render_retry_wrapper to template`
5. `chore(workflow): delete unused JobContext dataclass`
6. `refactor(workflow): rename DaisyChain* to DependencyGraph* with aliases`
7. `fix(workflow): add timeout to SLURM status subprocess calls`
8. `refactor(workflow): unify _safe_read_status error handling`

## Verification

```bash
pixi run -e build pytest tests/workflow/ -v
# Shell injection test — try malicious values through every submission path
pixi run -e build pytest tests/workflow/ -v -k "injection or sanitize or validate"
```
