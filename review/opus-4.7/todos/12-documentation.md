# Pass 12 — Documentation

**FINDINGS.md:** L2910–3147 | **Rubric:** 3.83★
**Status:** COMPLETE (M2 surfaced to user as planning-phase proposal)
**Files:** `docs/source/conf.py`, `docs/source/contributor_guide/extending_analyses.md`, `docs/source/api/*.md`

## Findings

### MAJOR
- **M1 — ADDRESSED** (`d864640`): Removed `"numpy"` from `autodoc_mock_imports`.
  numpy is a runtime dependency in the build env.
- **M2 — DEFERRED, USER APPROVAL REQUIRED**: Splitting the 1708-line
  `contributor_guide/extending_analyses.md` across Diataxis quadrants is a
  major content rewrite. Per `docs/AGENTS.md`, major rewrites require a
  planning-phase proposal + user approval before execution. Proposed split:
  - `tutorials/first_analysis.md` — learning path (scaffold → first compare run)
  - `how_to/extend_analyses.md` — task-oriented recipes
  - `reference/analysis_plugin_api.md` — factual API reference
  - `explanation/analysis_plugin_design.md` — why the plugin system works this way

  Note: `tutorials/first_analysis.md` already exists (different topic — "run
  your first analysis" for end-users, not plugin authoring). Naming must not
  collide. Surfaced separately to the user.

### MINOR
- **m1 — ADDRESSED** (`84beb7a`): Deleted three link-dump stub pages
  (`api/analysis.md`, `extending_comparators.md`, `extending_plotters.md`)
  and updated inbound references in `api/index.rst`, `api/analyses.md`,
  `contributor_guide/index.md`.
- **m2 — PARTIALLY ADDRESSED** (`4921ce9`): Removed
  `"special-members": "__init__"` from `autodoc_default_options`.
  **Audit finding:** Opus 4.7's premise that this would eliminate the
  `:no-index:` markers was **factually wrong**. Empirical test: removing
  ALL `:no-index:` markers with `special-members` gone still produced
  ~100+ duplicate-object warnings from `autodoc-pydantic` + dataclass
  field rendering. Markers remain required. The `special-members` removal
  is still valid cleanup (it was redundant config).
- **m3 — ADDRESSED** (`84beb7a`): Added `language = "en"`.
  **Audit finding:** Opus 4.7's premise that `exclude_patterns` was
  missing was **factually wrong** — `exclude_patterns = []` was already
  present at line 122 of the original `conf.py`. Only `language` was added.
- **m4 — DEFERRED to Pass 13** (CI review): README-level zero-warnings
  gate in CI belongs in the CI workflow audit, not in conf.py.

### NIT
- **DECLINED, false premise**: Opus 4.7 claimed `myst_enable_extensions`
  was missing `deflist` and `colon_fence`. Empirical verification (`conf.py`
  lines 111–112): both extensions are **already enabled**. Nothing to add.

### BONUS (found during audit)
- **ADDRESSED** (`917f767`): Fixed sole pre-existing docs-build warning —
  an unexpected RST section title ("Package Layout") in
  `src/polyzymd/analyses/base/__init__.py` docstring. Converted to bold
  paragraph. Restored clean zero-warning baseline.

## Commits

1. `917f767` docs(analyses): fix unexpected section title in base package docstring
2. `d864640` docs(conf): remove numpy from autodoc_mock_imports
3. `84beb7a` docs: set language and remove link-dump stub pages
4. `4921ce9` docs(conf): remove redundant special-members __init__ from autodoc_default_options

## Verification

Zero-warning build achieved after every commit:

```
$ rm -rf docs/build && MPLBACKEND=Agg pixi run -e build \
    sphinx-build -b html docs/source docs/build/html
build succeeded.
```

Full test suite: `2103 passed, 6 skipped` (baseline preserved).

## Items Surfaced to User
- **M2 Diataxis split of `extending_analyses.md`** — awaiting planning-phase
  approval per `docs/AGENTS.md` before execution.
