# Pass 12 — Documentation

**FINDINGS.md:** L2910–3147 | **Rubric:** 3.83★
**Status:** COMPLETE (M2 implemented after user approval)
**Files:** `docs/source/conf.py`, `docs/source/contributor_guide/extending_analyses.md`, `docs/source/api/*.md`

## Findings

### MAJOR
- **M1 — ADDRESSED** (`d864640`): Removed `"numpy"` from `autodoc_mock_imports`.
  numpy is a runtime dependency in the build env.
- **M2 — ADDRESSED** (`dea497a`, `914f3bf`, `cd2f21f`, `785cc9b`, `edb1538`):
  Split the 1708-line `contributor_guide/extending_analyses.md` across the
  Diataxis quadrants after user approval. The original path was retained
  as a ~60-line landing hub so all 11 inbound cross-references still
  resolve. New pages:
  - `tutorials/extend_analyses.md` — end-to-end `SolventContactsAnalysis`
    walkthrough (not to be confused with the pre-existing end-user
    `tutorials/first_analysis.md`)
  - `how_to/extend_analyses.md` — task recipes (filter_conditions,
    partial-selection handling, plot loading, `format_scalar_comparison`,
    `_plotters.py` extraction, testing strategy)
  - `reference/analysis_plugin_api.md` — API contracts, context tables,
    checklist, existing plugins, `comparison.yaml` appendix
  - `explanation/analysis_plugin_design.md` — locality-over-DRY rationale
    and anti-patterns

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
5. `dea497a` docs(tutorials): extract plugin walkthrough from extending_analyses.md
6. `914f3bf` docs(how_to): extract plugin how-to recipes from extending_analyses.md
7. `cd2f21f` docs(reference): extract plugin API reference from extending_analyses.md
8. `785cc9b` docs(explanation): extract plugin design rationale from extending_analyses.md
9. `edb1538` docs(contributor_guide): convert extending_analyses.md to Diataxis landing hub

## Verification

Zero-warning build achieved after every commit:

```
$ rm -rf docs/build && MPLBACKEND=Agg pixi run -e build \
    sphinx-build -b html docs/source docs/build/html
build succeeded.
```

Full test suite: `2103 passed, 6 skipped` (baseline preserved).

## Items Surfaced to User
- None outstanding. M2 was approved and implemented in commits
  `dea497a`..`edb1538`.
