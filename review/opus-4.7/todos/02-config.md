# Pass 2 — `config/`

**FINDINGS.md:** L244–529 | **Rubric:** 3.50★ (SO 3, AR 4, PY 4, EX 3, CM 4, SC 3)
**Files:** `src/polyzymd/config/{schema,comparison,loader}.py`; `src/polyzymd/templates/`

## Findings

### MAJOR
- **M1** — `PluginSettingsContainer` + `PlotSettings` use `@model_validator(mode="before")` with in-place dict mutation and manual type coercion. Refactor to per-field `@field_validator(mode="before")`; keep model_validator only for cross-field checks.
- **M2** — 300-line YAML template literally inlined in `templates/generator.py` (or equivalent). Extract to Jinja2 template under `templates/assets/` and let each `Analysis` subclass contribute `example_yaml: ClassVar[str]` snippets.
- **M3** — Two `RestraintType` enums exist: `core.restraints.RestraintType` (functional form: HARMONIC/FLAT_BOTTOM) vs `config.schema.RestraintType` (coordinate: DISTANCE/ANGLE). Rename to `RestraintFunctionalForm` and `RestraintCoordinate` respectively.

### MINOR
- **m1** — `SimulationConfig` owns path/layout helpers (`get_run_dir`, `get_trajectory_path`, ...); extract to a `SimulationLayout` helper class.
- **m2** — Engine config is a flat model with many `Optional` fields; use Pydantic **discriminated unions** keyed on `engine: Literal["openmm", "gromacs"]`.
- **m3** — YAML loader swallows `yaml.YAMLError` with generic re-raise; preserve line/column context.

### NIT
- Add `model_config = ConfigDict(extra="forbid", frozen=True)` to leaf models where appropriate.
  - **Status (commit 7):** `extra="forbid"` added to the 3 non-passthrough
    models in `comparison.py` (`ConditionConfig`, `PlotTheme`,
    `ComparisonConfig`). `PluginSettingsContainer` and `PlotSettings`
    deliberately keep `extra="allow"` (plugin-key passthrough).
  - **Status (commit `a9701d9`):** `extra="forbid"` applied to all 22
    remaining `BaseModel` classes in `schema.py`. User approved the
    breaking change (small user base). `SimulationPhasesConfig` keeps
    `extra="ignore"` for forward-compat with engine-phase keys.
  - **Status (commit `1c45cf6`):** `frozen=True` applied to all 26 config
    models (23 in `schema.py` + 3 in `comparison.py`). 11 runtime mutation
    sites refactored to `model_copy(update=...)` / `dataclasses.replace(...)`
    across `cli/main.py`, `cli/compare.py`, `workflow/daisy_chain.py`, and
    `config/comparison.py`. Three validator-time mutations in `schema.py`
    switched to `object.__setattr__`.
- Modernize typing.
  - **Status (commit 7):** `loader.py` migrated to PEP 604 syntax.
    `schema.py` and `comparison.py` were already clean.

## Commit Plan

1. `refactor(config): split RestraintType into RestraintFunctionalForm and RestraintCoordinate`
2. `refactor(config): convert PluginSettingsContainer to field-level validators`
3. `refactor(config): convert PlotSettings to field-level validators`
4. `refactor(config): extract SimulationLayout from SimulationConfig`
5. `feat(config): discriminated union for engine configuration` **(commit `7738644`)**

   Landed after user approved the breaking YAML schema change. Flat
   ``engine: openmm`` + ``openmm: {...}`` + ``gromacs: {...}`` replaced with
   nested ``engine: {type: openmm, ...}`` using Pydantic
   ``Annotated[OpenMMEngineConfig | GromacsEngineConfig, Field(discriminator="type")]``.
   15 files changed across schema, CLI, engines, tests, and docs.
6. `refactor(templates): extract YAML template to Jinja2 with per-plugin example_yaml` **(commit `9a420d0`)**
7. `chore(config): modernize type annotations` **(commit 7, pre-session)**

## Verification

```bash
pixi run -e build pytest tests/config/ -v
pixi run -e build python -c "from polyzymd.config.schema import SimulationConfig; SimulationConfig.model_json_schema()"
```
