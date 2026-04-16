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
    Blanket application to `schema.py`'s 22 remaining `BaseModel` classes
    is **deferred** — turning on `extra="forbid"` there would reject every
    user `config.yaml` in the wild that contains commented-out legacy
    fields or forward-compatible keys, without a deprecation window.
  - `frozen=True` deferred indefinitely: `cli/main.py` mutates
    `slurm_config.*` in ~20 places and `comparison.py:706` mutates
    `ComparisonConfig.source_path`; freezing would break these.
- Modernize typing.
  - **Status (commit 7):** `loader.py` migrated to PEP 604 syntax.
    `schema.py` and `comparison.py` were already clean.

## Commit Plan

1. `refactor(config): split RestraintType into RestraintFunctionalForm and RestraintCoordinate`
2. `refactor(config): convert PluginSettingsContainer to field-level validators`
3. `refactor(config): convert PlotSettings to field-level validators`
4. `refactor(config): extract SimulationLayout from SimulationConfig`
5. ~~`feat(config): discriminated union for engine configuration`~~ **DEFERRED**

   Finding m2 proposed a discriminated union keyed on
   ``engine: Literal["openmm", "gromacs"]`` to replace the current flat
   ``engine: str`` selector + always-present ``openmm:`` / ``gromacs:`` blocks.
   Audit showed 164 Python call sites reference ``.engine``, ``config.openmm.*``,
   or ``config.gromacs.*``, and every existing user ``config.yaml`` in the wild
   uses the flat schema.  A true discriminated union would turn
   ``engine: openmm`` + ``openmm: {platform: CUDA}`` into
   ``engine: {type: openmm, platform: CUDA}`` — a breaking YAML schema change
   for a MINOR typing improvement.  The current structure already provides
   separate Pydantic models per engine (OpenMMEngineConfig,
   GromacsEngineConfig); the only missing benefit is Pydantic v2 tagged-union
   narrowing, which is worth less than the migration cost.  Revisit if/when a
   v2.0 is planned.
6. `refactor(templates): extract YAML template to Jinja2 with per-plugin example_yaml`
7. `chore(config): modernize type annotations`

## Verification

```bash
pixi run -e build pytest tests/config/ -v
pixi run -e build python -c "from polyzymd.config.schema import SimulationConfig; SimulationConfig.model_json_schema()"
```
