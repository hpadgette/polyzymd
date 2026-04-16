# Pass 12 — Documentation

**FINDINGS.md:** L2910–3147 | **Rubric:** 3.83★
**Files:** `docs/source/conf.py`, `docs/source/contributor_guide/extending_analyses.md`, `docs/source/api/*.md`

## Findings

### MAJOR
- **M1** — `docs/source/conf.py:31` has `"numpy"` in `autodoc_mock_imports`. NumPy is a core runtime dependency and always available in the build env; mocking it suppresses real import errors. Remove.
- **M2** — `contributor_guide/extending_analyses.md` is 1,708 lines. Split by Diataxis:
  - `tutorials/first_analysis.md` — learning path (scaffold → first compare run)
  - `how_to/extend_analyses.md` — task-oriented recipes
  - `reference/analysis_plugin_api.md` — factual API reference
  - `explanation/analysis_plugin_design.md` — why the plugin system works this way

### MINOR
- **m1** — `api/analysis.md`, `contributor_guide/extending_comparators.md`, `contributor_guide/extending_plotters.md` are link-dump stubs (< 20 lines, no content). Delete and redirect any inbound links.
- **m2** — `autodoc_default_options['special-members'] = '__init__'` causes Pydantic attribute duplicates, which is why many modules have reactive `:no-index:`. Remove `special-members: __init__` and the `:no-index:` markers it necessitated (keep `:no-index:` only for modules that genuinely need it per `documentation.md`).
- **m3** — `conf.py` lacks `exclude_patterns` and `language = "en"`; add both.
- **m4** — No README-level "zero warnings" gate is enforced in CI (see Pass 13).

### NIT
- `myst_enable_extensions` missing `deflist` and `colon_fence` which docs already use informally.

## Commit Plan

1. `fix(docs): remove numpy from autodoc_mock_imports`
2. `chore(docs): delete link-dump stub pages`
3. `refactor(docs): remove special-members __init__ and stale :no-index: markers`
4. `feat(docs): add exclude_patterns and language to conf.py`
5. `refactor(docs): split extending_analyses.md across Diataxis quadrants`
6. `docs: enable deflist and colon_fence MyST extensions`

## Verification

**ZERO-WARNING GATE** — must pass after every commit:

```bash
pixi run -e build make -C docs clean html 2>&1 | grep -E "(WARNING|ERROR|build succeeded)"
# Output: "build succeeded." with NO warning count
```

Link-check (catches dead stubs after deletion):

```bash
pixi run -e build make -C docs linkcheck 2>&1 | grep -E "broken"
```
