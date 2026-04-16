# PolyzyMD — Opus 4.7 Review Findings

Living review log. Appended one pass at a time. Scored against the rubric
defined in [`MASTER_PLAN.md`](./MASTER_PLAN.md).

**Branch:** `dev` @ `753c849`
**Reviewer:** Claude Opus 4.7
**Severity scale:** BLOCKER / MAJOR / MINOR / NIT

## Rubric Dimensions (1-5 ★)

| Code | Dimension |
|------|-----------|
| SO | SOLID / OOP design |
| AR | Architectural fit |
| PY | Pydantic v2 correctness |
| EX | Extensibility |
| CM | Clarity & maintainability |
| SC | Scientific correctness |

## Running Scorecard

| Pass | Module | SO | AR | PY | EX | CM | SC | Avg |
|------|--------|---:|---:|---:|---:|---:|---:|----:|
| 1 | Orientation & core | 3 | 4 | – | 4 | 3 | 3 | 3.4 |
| 2 | Config layer | 3 | 3 | 3 | 3 | 3 | 4 | 3.2 |
| 3 | CLI surface | 2 | 2 | – | 2 | 2 | 4 | 2.4 |
| 4 | Engine abstraction | 3 | 2 | 4 | 2 | 3 | 4 | 3.0 |
| 5 | Builders | 2 | 2 | 3 | 2 | 4 | 3 | 2.7 |
| 6 | Simulation | 2 | 2 | 3 | 2 | 4 | 4 | 2.8 |
| 7 | Workflow | – | – | – | – | – | – | – |
| 8 | Analyses foundations | – | – | – | – | – | – | – |
| 9 | Plugins — simpler | – | – | – | – | – | – | – |
| 10 | Plugins — complex | – | – | – | – | – | – | – |
| 11 | Exporters + Utils | – | – | – | – | – | – | – |
| 12 | Documentation | – | – | – | – | – | – | – |

---

<!-- Pass findings appended below this line -->

## Pass 1 — Orientation & `core/`

**Scope:** `src/polyzymd/__init__.py`, `src/polyzymd/core/` (7 files, 1,959 LOC),
dependency-graph sanity check for the `core/` layer.

**Rubric:** SO ★★★☆☆ · AR ★★★★☆ · PY n/a · EX ★★★★☆ · CM ★★★☆☆ · SC ★★★☆☆

### Shape of the package

The project-level `__init__.py` (116 LOC) uses PEP-562 `__getattr__` to lazy-import
heavy classes (`SystemBuilder`, `SimulationRunner`, etc.). This is **genuinely
good**: it lets `polyzymd.config` be imported in a lint-only environment and
matches the stated no-module-level-OpenMM policy at the *top* of the tree.
The `__all__` is curated and `__dir__` is overridden for tab completion — a
small detail that shows polish.

The `core/__init__.py` mirrors the same pattern with a generic `_EXPORTS`
dictionary + dispatch, which is cleaner than the top-level `if name == ...`
chain. Worth noting: these two lazy-import patterns are different
implementations of the same idea; picking one (the core/ dict-based
approach is better) and reusing it everywhere would cut ~60 lines.

**Dependency graph verdict (static AST scan):** `core/` imports **zero**
other `polyzymd.*` modules. Clean foundation layer. This is the single
biggest architectural win in the codebase so far.

### What's in `core/`

| File | LOC | Role |
|------|----:|------|
| `parameters.py` | 474 | OpenMM simulation parameter dataclasses + JSON (de)serialization |
| `atom_groups.py` | 488 | Chain-ID → atom-index resolver for predefined groups |
| `restraints.py` | 466 | Distance-restraint definitions + homegrown selection parser |
| `position_restraints.py` | 242 | `CustomExternalForce` positional restraints for equilibration |
| `experimental.py` | 141 | Feature-flag plumbing for "experimental" labels |
| `branding.py` | 67 | ASCII banner + header boilerplate |
| `__init__.py` | 81 | Lazy-import facade |

### Strengths

1. **Clean abstraction seam.** `SystemComponentInfo` + `AtomGroupResolver`
   separate "what the system contains" from "how to resolve named groups".
   `SystemComponentInfo.from_topology` is a smart classmethod that lets
   `--skip-build` mode reconstruct the convention from a PDB.
2. **Enum-gated dispatch.** `RestraintType` is a `str, Enum`, and
   `RestraintFactory.from_config` consumes the string value. Proper OOP
   seam for adding new restraint types.
3. **Experimental feature flag system** (`core/experimental.py`) is a clean
   cross-cutting concern implementation — used by both CLI and plotters to
   stamp "EXPERIMENTAL" banners. Nice separation.
4. **Dataclasses (not Pydantic) for hot-path simulation parameters.** Correct
   choice — these are internal runtime objects, not config surface. Keeps
   validation out of the inner simulation loop.

### Clunky parts / concerns

#### MAJOR — Module-level OpenMM imports violate stated policy

Four of seven core files (`atom_groups.py`, `parameters.py`, `restraints.py`,
`position_restraints.py`) do `from openmm...` at module scope. The package
__init__ hides this by lazy-loading *the submodule*, but any
`from polyzymd.core.restraints import RestraintDefinition` triggers OpenMM.
Per `AGENTS.md` and `.opencode/instructions/code-style.md` this is forbidden.

**Refactor:** Either (a) accept the exception and remove the stated
prohibition from AGENTS.md for core/, or (b) push OpenMM-touching methods
into `TYPE_CHECKING`-gated signatures + inline imports inside methods.
Recommend (a) — the files are genuinely OpenMM-coupled and the __init__
facade provides the real laziness boundary. Just document the rule as
"no top-level OpenMM imports above `core/` and `simulation/`".

#### MAJOR — Homegrown MDAnalysis-style selection parser in `restraints.py`

`_parse_selection` (lines 68-200) re-implements a tiny subset of MDAnalysis
selection syntax (6 keywords: `resid`, `resname`, `name`, `index`,
`pdbindex`, `chainid` + `and`/`or`/parens). Risks:

- Users type `protein and name CA` → fails (no `protein` keyword).
- Users type `resid 77:80` → fails (no ranges).
- Users type `not resname HOH` → fails (no `not`).
- Divergence from real MDAnalysis grammar confuses the very users for
  whom the syntax was mimicked.
- No shared parser: `analyses/` plugins call actual MDAnalysis
  `select_atoms`; this module reinvents. Two grammars in one project.

**Refactor:** Replace with a lazy `MDAnalysis.Universe` built from the
OpenMM topology (there are known bridges — `openmm.app.pdbfile.PDBFile`
→ temp PDB → `mda.Universe`, or direct topology adapter). If that's too
heavy at system-build time, at minimum **document the supported subset
explicitly in the class docstring** and rename the method to
`_parse_restricted_selection` to warn the reader.

#### MAJOR — Fragile unit serialization in `parameters.py`

`quantity_to_dict`/`quantity_from_dict` (lines 24-88):

- Uses `q._value` (private attribute) as primary path.
- `unit_mapping` dict hardcodes ~12 unit names and falls back to
  `getattr(openmm_unit, unit_str)`.
- **Will break on compound units.** A force constant like
  `10000 * kilojoule_per_mole / nanometer**2` renders via `str()` as
  something like `kilojoule/(nanometer**2*mole)`, which is neither in the
  mapping nor an attribute on `openmm.unit` → `ValueError`.
- Only `BarostatParameters`/`ThermostatParameters` currently serialize
  simple units, so this hasn't blown up, but adding any restraint-related
  persistence will hit it.

**Refactor:** Use `openmm.unit.Quantity.value_in_unit_system(md_unit_system)`
to normalize to a canonical (value, unit-string-tuple) shape, or store
`(value_in_kJ_per_mol_nm2, "kJ/mol/nm^2")` explicitly. Consider leaning on
`openmmtools.utils.quantity_from_string` if that dep is acceptable.

#### MINOR — Legacy typing imports

All four heavy core files use `Dict`, `List`, `Optional`, `Tuple`, `Union`,
`FrozenSet`, `Set` from `typing` — AGENTS.md's stated modern style is
`X | None` and built-in generics. `Literal` is imported in `parameters.py`
but never used (dead import). `Union` in `restraints.py` is also dead
(only appears in a docstring). Trivially fixable with a `ruff --fix` pass.

#### MINOR — `AtomGroupResolver` dispatches via if/elif chain

`AtomGroupResolver.resolve` (lines 282-312) is a 9-way string dispatch.
Adding a new predefined group requires editing three places:
`PREDEFINED_GROUPS`, the `resolve` dispatch, and a new `_get_xxx` method.
This is mildly anti-OCP.

**Refactor:** Replace with a `_RESOLVERS: dict[str, Callable[[Self], list[int]]]`
class-level map, or with `getattr(self, f"_get_{group_name}")` (less type-safe
but slimmer). Low priority — 9 groups is small and this code is stable.

#### MINOR — `to_dict`/`from_dict` boilerplate across 5 dataclasses

`parameters.py` defines identical `to_dict`/`from_dict` scaffolding on five
dataclasses with the `{"__class__": ..., "__values__": ...}` envelope. This
is ~150 LOC of ceremony that Pydantic or a single generic `dataclass_to_dict`
helper would eliminate.

**Refactor:** One option — convert these to Pydantic v2 `BaseModel` with
custom serializers for `Quantity`. The config layer already uses Pydantic,
so this unifies the two approaches. Not urgent, just consistency debt.

#### MINOR — `RestraintType.UPPER_WALL` and `FLAT_BOTTOM` are aliases

In `RestraintDefinition._create_upper_wall_force` the method just returns
`self._create_flat_bottom_force(...)` (line 320). The two enum members are
therefore synonymous, but exposed as distinct config options. Users may pick
one thinking they differ. Either delete `UPPER_WALL` or implement a different
potential (e.g. asymmetric force constants).

#### NIT — `_build_lookup_tables` caches but leaks

`AtomGroupResolver._atoms_by_chain: dict` is rebuilt per resolver instance
but the lookup pre-computes *every* atom's dict even if only a single group
is requested. For systems with 1M+ atoms this is wasteful. Acceptable given
the resolver's narrow scope, but flag for future tuning.

#### NIT — Empty `src/polyzymd/analysis/` leftover

Legacy directory contains only `__pycache__` subdirectories. **Delete it**
and the leftover empty `common/`, `core/` subfolders. No code in the
package imports from `polyzymd.analysis` (verified with `grep`), so this
is a safe cleanup.

### Scientific-correctness notes

- `BACKBONE_ATOM_NAMES = {"N", "CA", "C", "O"}` omits `HA`/`H` — correct for
  a "heavy backbone" definition, consistent with PDB conventions. ✓
- `WATER_RESIDUE_NAMES` includes `HOH`, `WAT`, `TIP3`, `TIP4`, `TIP5`, `SPC`,
  `SPCE`, `OPC`. Missing: `TIP3P` (OpenMM uses this literal sometimes — verify),
  `T3P`, `SOL` (GROMACS default). With GROMACS engine support landing, the
  GROMACS naming almost certainly needs `SOL` here.
- `ION_RESIDUE_NAMES` has good coverage but not all charge-state variants.
  Also, `"CA"` is in the ion set — **collides with alpha-carbon atom-name `CA`**.
  That's OK because `CA` is checked in `residue_name` field not `atom_name`
  field, so no bug, but it's a readability trap for reviewers.
- Flat-bottom potential expression `step(r - r0) * 0.5 * k * (r - r0)^2`
  is correct for an upper-wall (activated above r0), consistent with
  AMBER/PLUMED conventions. ✓

### Top 3 concrete fixes (Pass 1)

1. **Delete `src/polyzymd/analysis/`** (empty, unreferenced). 1-line change.
2. **Fix or document the MDAnalysis-selection parser divergence**
   (`core/restraints.py` `_parse_selection`) — either swap to real MDAnalysis
   or explicitly narrow the public API and rename internals. Highest-value
   refactor in this module: affects user-facing restraint YAML.
3. **Add `SOL` to `WATER_RESIDUE_NAMES`** in `atom_groups.py` — small but
   blocks a real bug for users of the new GROMACS engine path.

### Pass 1 verdict

`core/` is the architectural bright spot in the package: a true zero-dep
foundation, a lazy-import facade, and cleanly factored
`{params, atom_groups, restraints}` layers. The weaknesses are
**tactical rather than structural** — a reinvented selection parser, a
brittle unit-serialization helper, legacy typing syntax, and 150 LOC of
serialization boilerplate. Nothing here needs a redesign, but ~3 focused
refactors would push this module to a clear 4.5★ average.

---

## Pass 2 — Config layer

**Scope:** `src/polyzymd/config/` — `__init__.py` (42), `schema.py` (1,518),
`comparison.py` (1,135), `loader.py` (253). Total 2,948 LOC.

**Rubric:** SO ★★★☆☆ · AR ★★★☆☆ · PY ★★★☆☆ · EX ★★★☆☆ · CM ★★★☆☆ · SC ★★★★☆

### Shape of the layer

Two parallel schemas coexist: `SimulationConfig` (describes a single
simulation — enzyme, polymer, solvent, engine, phases) and `ComparisonConfig`
(describes a cross-condition study — list of conditions pointing to sim
configs, plugin settings, plot settings). They are **disjoint** — the
comparison schema does not embed or subclass the simulation schema, which
is correct: a comparison points at sim configs on disk. Good separation.

Pydantic v2 idioms are consistently modern: `field_validator`,
`model_validator`, `Self` return type, `ConfigDict`, `Field(default=..., ge=...)`,
`str | None` union syntax. No legacy `@validator` or `Optional[...]` in sight.

### Strengths

1. **Modern Pydantic v2 throughout.** Validators use correct modes (`before`
   for coercion, `after` for cross-field checks). `str, Enum` pattern for all
   enums (`ChargeMethod`, `WaterModel`, `Ensemble`, etc.) — the idiomatic way
   to keep YAML-readable values.
2. **Careful deprecation handling.** `OutputConfig.base_directory` is
   excluded from serialization (`exclude=True`) and migrated by a
   `handle_legacy_base_directory` validator. `SimulationPhasesConfig.warn_deprecated_segments`
   raises a real `DeprecationWarning`. `ComparisonConfig.from_yaml` detects
   the legacy `analysis_settings:` key and both warns + remaps. This level of
   backwards-compatibility discipline is rare.
3. **Smart `"default"` sentinel** in `ReactionConfig.resolve_default_paths`
   (mode="before") — users can write `polymerization: default` and get the
   bundled templates resolved. The loader (`_expand_paths`) explicitly
   passes sentinels through without path mangling. Well thought through.
4. **Theme resolution logic in `PlotSettings`** is genuinely elegant: a
   style preset is selected, then user overrides are merged on top via
   `{**preset.model_dump(), **overrides}`. Allows
   `style: presentation, theme: {dot_size: 40}` to DTRT.
5. **Runtime vs construction-time validation split** in `ComparisonConfig`:
   `_validate_conditions` (model_validator) checks pure data invariants;
   `validate_config()` checks filesystem existence separately. Correct
   layering — pure validation stays hermetic.

### Clunky parts / concerns

#### MAJOR — Duplicated `RestraintType` enum (two sources of truth)

`RestraintType` is defined in both `core/restraints.py` (as
`HARMONIC_DISTANCE`, `FLAT_BOTTOM`, `UPPER_WALL`, `LOWER_WALL`) and
`config/schema.py:104-114` (slightly different members: `POSITION`,
`DISTANCE`, `ANGLE`, `DIHEDRAL`). These aren't synonyms — they're **two
different concepts reusing the same name**. One is a force-functional-form
enum; the other is a geometric-coordinate enum.

**Risk:** A contributor refactoring one won't know to update the other.
IDE "Go to definition" will jump to whichever was imported first.

**Refactor:** Rename one. `core.restraints.RestraintFunctionalForm` and
`config.schema.RestraintCoordinate` would unambiguously separate them.
Cost: ~10 call sites to update.

#### MAJOR — `PluginSettingsContainer` bypasses Pydantic validation

`config/comparison.py:78-145`. This class declares
`model_config = {"extra": "allow"}`, overrides `__init__` to do all parsing
manually, then calls `super().__init__(**parsed_settings)` at the end. The
Pydantic machinery is essentially skipped — validators, `model_validate`,
`model_dump` all work but field-level validation is sidestepped.

Problems:
- Users cannot introspect the schema (`model_json_schema()` returns an
  essentially empty object).
- `exclude_unset`, `model_copy`, defaults-tracking don't work sensibly
  because every field is "dynamic".
- The `__init__` hand-rolls `isinstance(value, settings_class)` /
  `isinstance(value, dict)` / `hasattr(value, "model_dump")` — this is
  exactly what a `field_validator(mode="before")` does idiomatically.

**Refactor sketch:** Make `PluginSettingsContainer` a thin wrapper around
a single `settings: dict[str, BaseModel] = {}` field with a
`field_validator("settings", mode="before")` that does the discovery +
coercion. Then `.get(name)` and `.get_enabled_plugins()` read the dict.
This also makes `to_analysis_yaml_dict` trivially expressible.

Same pattern is repeated in `PlotSettings.__init__` (lines 393-484). It's
76 lines of manual parsing. Consolidate both.

#### MAJOR — `_GLOBAL_FIELDS` must stay in sync with declared fields

`PlotSettings` (lines 377-391): `_GLOBAL_FIELDS` is a hand-maintained
`ClassVar[set[str]]` listing which keys are "global" vs per-analysis. It
duplicates the set of Pydantic field names. Adding a new global field
(e.g. `figsize_default`) requires updating two places, and the second is
easy to forget.

**Refactor:** Derive at class-definition time:

```python
@classmethod
def _global_fields(cls) -> set[str]:
    return set(cls.model_fields.keys())
```

One line, zero sync burden. Same pattern would remove the hardcoded
`allowed_keys` set in `ComparisonConfig.from_yaml` (lines 638-647) —
use `ComparisonConfig.model_fields.keys()`.

#### MAJOR — 300+ line embedded YAML template in `comparison.py`

`generate_comparison_template` (lines 808-1135) is a giant triple-quoted
string — 28% of the file. It's documented commented-out YAML with inline
examples for all 13 plugins. Issues:
- Any plugin author adding a new analysis must edit this file to register
  their commented example — **anti-OCP**: the template knows about every
  plugin.
- The template has already drifted (e.g. `# triad:` example uses deprecated
  key; `include_default_aa_groups` flag unclear if still supported).
- Fixed whitespace/indentation inside a Python literal is fragile; I already
  notice lines 965-967 have inconsistent indentation (`   #   ` vs `  #   `
  — extra space in `lid_helices:` block).

**Refactor:** Move the template to `src/polyzymd/templates/comparison.yaml.j2`
(Jinja template) and have each plugin contribute its own example snippet via
an optional `Analysis.example_yaml: ClassVar[str] | None = None` attribute.
The generator walks `list_analyses()`, renders snippets, joins them. Now
each plugin owns its own docs — true OCP.

#### MAJOR — Schema layer knows about filesystem layout (abstraction leak)

`SimulationConfig` carries `_format_run_directory_name()`,
`discover_replicate_dirs()`, `to_signac_statepoint()` methods (from the
partial read of schema.py). The **config describes the simulation, not
the project layout** — these belong in `workflow/` or a `paths.py`
module. Moving them would make the schema layer independent of Signac
and directory conventions, which is important because:
- Tests have to set up filesystem layout just to construct configs.
- Docs describing the schema leak infrastructure details.
- Any layout change (e.g. "replicates live in `rep-<N>/`") forces a
  schema module diff.

**Refactor:** Extract to `config/paths.py` as free functions that take a
`SimulationConfig` and return paths. Keep the schema pure data.

#### MINOR — I/O inside a validator (`CoSolventSpec.validate_and_populate`)

`config/schema.py`: the validator for `CoSolventSpec` performs a library
lookup (presumably reading a bundled JSON or PDB). Validators should be
pure; I/O inside validators means constructing a config in a test requires
mocking the filesystem. Move the enrichment to a `.resolve()` method
called explicitly (or in `load_config`), keep validation limited to "does
this name exist in a provided registry".

Same concern applies to `ReactionConfig.resolve_default_paths` — that one
at least only *resolves* sentinel strings to paths without reading them,
so it's borderline acceptable.

#### MINOR — `object.__setattr__` escape hatch

`MonomerSpec.auto_generate_residue_name` and `CoSolventSpec.validate_and_populate`
use `object.__setattr__(self, field, value)` to bypass Pydantic's
immutability/validation. This works but is a code smell signaling that
the validator is doing work that a `mode="before"` validator should do
(producing the data dict, not mutating the instance). Two-line refactor
each.

#### MINOR — Duplicated `path_keys` set in `loader.py`

`_expand_paths` (lines 37-46) and `_convert_paths_to_relative` (lines 83-92)
declare the identical 7-element `path_keys` set inline. Extract to module
constant. Also: both functions hardcode path fields by name — **anti-OCP
again**. A new schema field like `topology_path` won't be expanded until
someone edits this file.

**Refactor:** Walk `SimulationConfig.model_fields` at runtime and select
fields whose annotation is `Path | str | None`. One source of truth.

#### MINOR — `ConfigLoader` class with one method

`config/loader.py:119-130`. The class stores `self.base_path` and exposes
a single `load(stream)` method. It's used once internally:
`loader = ConfigLoader(base_path); data = loader.load(f)`. A free function
`load_yaml_with_paths(stream, base_path)` is equivalent and simpler.

#### MINOR — Two parallel "load from YAML" entry points

`SimulationConfig` presumably has a `from_yaml` classmethod (standard
pattern elsewhere in the codebase), and `loader.load_config()` also loads
a `SimulationConfig` from YAML. If both exist, which is canonical?
Contributors will pick randomly.

**Refactor:** One canonical path. Suggest `load_config()` being the only
loader (because it handles path expansion correctly) and
`SimulationConfig.from_yaml` being a thin delegate or removed.

#### MINOR — No discriminated union for engine config

`SimulationConfig` (from AGENTS.md context) has `engine: Literal["openmm",
"gromacs"]` plus always-instantiated `openmm:` and `gromacs:` subconfigs.
This means:
- A user writing an OpenMM-only config must still know the `gromacs:`
  section exists (or let it default).
- Engine-specific required fields can't be expressed (e.g. GROMACS-only
  `mdp_overrides` can't be declared "required when engine=gromacs").

**Refactor:** Use Pydantic discriminated union:

```python
engine_config: OpenMMEngineConfig | GromacsEngineConfig = Field(
    discriminator="engine_type"
)
```

Each subclass has `engine_type: Literal["openmm"]` (or `"gromacs"`) as a
discriminator field. Pydantic then picks the right subclass at parse time
and validates fields appropriately. This is exactly what discriminated
unions are for.

#### NIT — `PlotSettings.__getattr__` masks typos

Lines 486-520: if user code accesses `settings.rmsf`, the `__getattr__`
fallback returns a default-constructed `RMSFPlotSettings()` rather than
raising. But if user code writes `settings.rmfs` (typo), `get_analysis("rmfs")`
will `KeyError` → translated to `AttributeError` → caller might silently
catch. This is the "typos become silent defaults" trap of `__getattr__`
fallbacks. Marginal concern (the AttributeError is raised correctly for
unknown plugins), but document the behavior prominently.

#### NIT — `defaults: AnalysisDefaults` imported from `analyses/shared`

`comparison.py:13` imports `AnalysisDefaults` from
`polyzymd.analyses.shared.defaults`. That means `config.comparison` now
depends on `analyses.shared`, inverting the natural layering (config should
be a leaf). Minor — `AnalysisDefaults` could live in `config/` next to
the schemas that embed it.

### Scientific-correctness notes

- Replicate validation (`ConditionConfig._validate_replicates`) correctly
  rejects empty lists, non-positive numbers, and duplicates. Good.
- `ComparisonConfig._validate_conditions` enforces unique labels and
  control-in-conditions. Good.
- `min-2-conditions` rule is **not** enforced (see comment line 744): the
  check is deferred to `validate_config()`. Correct choice — allows
  templates to be constructed.
- `PlotSettings.dpi` bounded `[50, 600]`, `format` restricted to
  `png|pdf|svg`, `style` restricted to the three presets. All sensible
  guardrails.
- No check that conditions point to *distinct* config files — two
  conditions labelled differently but pointing at the same config.yaml
  would pass validation. Probably a `validate_config()` addition worth
  making (or at least a warning).

### Top 3 concrete fixes (Pass 2)

1. **Refactor `PluginSettingsContainer` + `PlotSettings` to use
   `field_validator(mode="before")` instead of overriding `__init__`.**
   Restores Pydantic introspection, cuts ~120 LOC, makes the layer testable
   without discovery hacks. Highest-value refactor in the config layer.
2. **Extract the 300-line embedded YAML template into per-plugin snippets
   via `Analysis.example_yaml` ClassVar.** Removes the
   anti-OCP coupling between template generator and every plugin; lets
   plugins self-document.
3. **Rename one of the two `RestraintType` enums** (`core.restraints` vs
   `config.schema`). Bug-magnet naming collision — trivial to fix now,
   painful later.

### Pass 2 verdict

The config layer is **idiomatic Pydantic v2** at the leaf level but
**procedural Python** at the container level (`PluginSettingsContainer`,
`PlotSettings`). The two container classes together account for roughly
180 LOC of manual parsing that Pydantic would handle if the schemas were
declared normally. The layer is also **larger than it needs to be**
because of the embedded YAML template (300 LOC) and the schema-embedded
path/layout methods — two places where the schema knows too much about
the surrounding infrastructure. A focused refactor pass could reduce
`comparison.py` from 1,135 LOC to ~600 LOC without losing a feature.

Backwards-compatibility discipline and deprecation handling are genuinely
excellent — the `analysis_settings` → `plugins` migration is a textbook
example of how to evolve a schema.

---

## Pass 3 — CLI surface

**Scope:** `src/polyzymd/cli/` — `main.py` (3,295), `compare.py` (1,716),
`scaffold.py` (1,113), `colors.py` (499), `_compare_utils.py` (130),
`__init__.py` (16). Total 6,769 LOC — **8% of the codebase.**

**Rubric:** SO ★★☆☆☆ · AR ★★☆☆☆ · PY n/a · EX ★★☆☆☆ · CM ★★☆☆☆ · SC ★★★★☆

### Shape of the layer

The CLI is a flat `click.Group` (`cli`) in `main.py` with 15 top-level
commands, plus a `compare` subgroup defined in `compare.py` with 12
subcommands. `scaffold.py` contains the `new-analysis` generator logic
called from a thin `main.py` wrapper. `colors.py` is a self-contained
colored-logging + themed-echo helper (~500 LOC). `_compare_utils.py` is
a 130-LOC shared decorator + loader helper.

Command inventory:

| Group | Command | Location | LOC |
|-------|---------|----------|----:|
| (root) | build | main.py:308-697 | **390** |
| (root) | run | main.py:826-1183 | 358 |
| (root) | submit | main.py:1318-1581 | 264 |
| (root) | run-segment (hidden) | main.py:1608-2087 | **480** |
| (root) | recover | main.py:2703-3005 | **303** |
| (root) | status, validate, init, clean-pdb, info, new-analysis, check-progress | main.py | 50-150 each |
| compare | init, validate, run, plot-all, run-all, submit, submit-all, status, finalize | compare.py | 40-200 each |
| compare | worker-replicate, worker-aggregate, worker-finalize (hidden) | compare.py | 40-60 each |

### Strengths

1. **`compare` subgroup and `common_compare_options` decorator.** The
   `compare.py` file uses a shared Click-options decorator to avoid
   repeating `-f/--file`, `--eq-time`, `--format` across 12 subcommands.
   This is the *right* pattern — and it's genuinely absent from `main.py`,
   which re-declares `--config` and `--replicates` 15 times.
2. **`colors.py` is self-contained.** A themed `colored_echo(phase=...)`
   abstraction lets commands emit colored output without knowing ANSI
   codes. Respects `NO_COLOR` env var and `--no-color` flag. Small clean
   module with one responsibility.
3. **Dry-run paths exist** on `build`, `run`, `submit`. The user can
   preview actions before execution — good UX hygiene.
4. **`_resolve_replicates_option` centralizes** the `--replicates` +
   deprecated `--replicate` migration. Good.
5. **Hidden worker commands** (`run-segment`, `check-progress`,
   `worker-replicate`, `_update-gromacs-progress`) are explicitly
   `hidden=True` so they don't clutter `--help`. Correct use of Click's
   hidden flag.
6. **Pydantic validation errors are pretty-printed** (lines 667-672),
   iterating `e.errors()` and formatting `loc → msg`. Users get readable
   errors instead of raw tracebacks.

### Clunky parts / concerns

#### BLOCKER — `main.py` is 3,295 LOC of fat-controller anti-pattern

Commands are implementations, not adapters. The `build` command is **390
lines inside one function**. `run-segment` is **480 lines**. `recover` is
**303 lines**. These functions mix:
- Click option parsing
- Config loading
- Validation
- Filesystem setup
- SystemBuilder invocation
- Restraint application
- OpenMM serialization
- User-facing colored output (hundreds of `colored_echo` calls)
- Exception handling

A CLI handler should be ≤30 LOC: parse args, call a service object, format
output. The current structure means the CLI is essentially a *second
orchestration layer* that duplicates logic from `workflow/` and `builders/`.

**Refactor:** For each fat command, extract a service class:
`BuildService(config).execute(replicates, ...)` returning a result object
that the CLI then formats. Target: every command body < 50 LOC. This alone
would shrink `main.py` from 3,295 to ~800 LOC. Everything else below is a
symptom of this root cause.

#### MAJOR — 220-line inline dry-run report in `build`

Lines 377-528: the dry-run branch of `build` is a wall of `colored_echo(...)`
calls printing the parsed config. Meanwhile, `_print_run_dry_run_report`
already exists at line 705 as a clean helper for the `run` command — the
pattern is already in the file, just not applied to `build`.

**Refactor:** Extract `_print_build_dry_run_report(sim_config, replicates,
export_format)` next to `_print_run_dry_run_report`. ~30 seconds of work,
shrinks `build` by 150 LOC.

#### MAJOR — Broad `except Exception` + `sys.exit(1)` in every command

Pattern repeated verbatim across `build`, `run`, `submit`, `recover`
(lines 686-697):

```python
except Exception as e:
    colored_echo(f"Unexpected error: {e}", err=True, ...)
    if LOGGER.level == logging.DEBUG:
        traceback.print_exc()
    sys.exit(1)
```

Problems:
- **Hides bugs.** A `KeyError` from a typo in config access gets reported
  as "Unexpected error: 'foo'" instead of a stack trace.
- **Traceback only on DEBUG.** Users can't easily report useful bug
  info; the condition `LOGGER.level == logging.DEBUG` checks the wrong
  thing (`-v/--verbose` sets INFO, not DEBUG).
- **`sys.exit(1)` is un-Clickish.** Click already maps unhandled exceptions
  to exit code 1 via `ClickException` or the default behaviour. Manual
  `sys.exit` breaks test harnesses using `CliRunner`.
- **Duplicated block.** Copy-pasted in ~5 places.

**Refactor:** Remove the broad catch; convert specific errors (ValidationError,
FileNotFoundError) to `click.ClickException` (which Click formats and
exits cleanly). Let real bugs raise — Click's top-level handler shows the
traceback when `--verbose` is on. One-time decorator `@handle_cli_errors`
can centralize the specific-error mapping.

#### MAJOR — Module-level side effects at import

`main.py` lines 30-33 call `logging.basicConfig(...)` and line 97 calls
`suppress_openff_logs()` at module import. Importing `polyzymd.cli.main`
(e.g. for `--help` autocomplete, docs building, or test fixtures)
**silently reconfigures the root logger** — it adds a filter, changes
levels for `openff.*` namespaces. This is exactly the kind of hidden
coupling that makes logging bugs hard to track.

**Refactor:** Move both calls into the `cli()` group callback (already
exists at line 221). That's the idiomatic Click place for global setup.
Import-time becomes side-effect-free.

#### MAJOR — `common_compare_options` decorator wraps but doesn't transform

`_compare_utils.py:17-69`. The decorator stack-wraps six `@click.option`
decorators, then uses `functools.wraps` to define a `wrapper(*args,
**kwargs)` that *just calls the function unchanged*:

```python
@functools.wraps(func)
def wrapper(*args, **kwargs):
    return func(*args, **kwargs)
return wrapper
```

The wrapper layer is **dead code** — the `@click.option` decorators are
what actually do the work. Removing the `wrapper` block and returning the
decorated `func` directly is equivalent and clearer:

```python
def common_compare_options(func):
    func = click.option(...)(func)  # build up
    func = click.option(...)(func)
    return func
```

Minor, but it's a shared utility other contributors will copy. Also:
`load_comparison_config` (line 72) annotates its return type as
`ComparisonConfig` but doesn't import it at module level (only inside
the function body) — the annotation will fail at runtime under
`from __future__ import annotations` (OK, it's deferred) but Pyright
flags it as undefined. Use `TYPE_CHECKING`.

#### MAJOR — 15 commands in main.py with no submodule grouping

Flat organization means **every new command edits `main.py`**. Related
concerns are scattered:
- `build`, `run`, `submit`, `run-segment`, `recover`, `status` →
  simulation lifecycle.
- `init`, `new-analysis`, `info`, `validate` → project management.
- `clean-pdb` → utility.
- `check-progress`, `_update-gromacs-progress` → hidden internals.

The `compare` subgroup was successfully peeled out. Do the same for
simulation lifecycle (→ `cli/simulate.py`), project/utility commands
(→ `cli/project.py`), and workers (→ `cli/_workers.py`). `main.py`
becomes a ≤100 LOC registration file.

#### MINOR — `_generate_system_prefix` admits duplication

Lines 176-205: docstring says "Replicates `GromacsExporter._generate_prefix`
so CLI checks use the same naming convention as build and submit
workflows." This is a known copy-paste. **Extract the function to a
shared module** (`polyzymd.utils.naming` or `polyzymd.core.branding`)
and have both sites import it.

#### MINOR — Deprecated-option handling is inconsistent

`_resolve_replicates_option` (line 100) centralizes the `--replicate` →
`--replicates` migration with a warning. But the `--gromacs` → `--format
gromacs` migration in `build` (lines 351-360) is handled **inline in the
command body**. Same pattern, different implementation. Extract a
`_resolve_deprecated_alias(new_value, old_flag_value, old_name, new_name)`
helper and use it uniformly. This will matter more as the CLI evolves.

#### MINOR — No `validate` subcommand delegation to Pydantic

The top-level `validate` command (line 2327) and `compare validate`
(compare.py:364) both re-implement manual error printing. Pydantic v2
provides rich error info via `e.errors()`; both commands could share a
single formatter (already ~half-present as a pretty-printer in `build`).
Small DRY win.

#### MINOR — `_register_optional_command_groups` is a mystery function

Line 3218. I haven't read its body, but the name suggests a plugin-style
registration. If this is actually dead code (no optional groups
currently registered) it should be removed; if it's a real extension
point, it needs a docstring explaining when/why to register.

#### NIT — `@click.version_option(prog_name="polyzymd")` but no version arg

Line 209. Click's `version_option` without a `version=` argument reads
from package metadata. This *usually* works but requires the package to
be installed (not just in `src/`). For development editable installs it
works; for a tarball checkout it won't. Consider explicit
`version=polyzymd.__version__`.

#### NIT — `@click.group()` callback imports at top of module

`main.py` imports `click`, `yaml`, `pydantic.ValidationError` unconditionally
at the top. These are cheap imports — fine. But it also imports
`colored_echo, echo_logo, setup_colored_logging` from `colors` which
transitively imports `colorama` / `click` — again fine. Worth noting
that the *lazy-import discipline* that `core/` and `config/` follow is
not extended to the CLI (heavy imports live inside command bodies, which
is OK). Pattern is inconsistent across the codebase.

### `scaffold.py` (1,113 LOC) — drive-by assessment

I didn't deep-read this file in Pass 3 (time-boxed), but `wc -l` at 1,113
LOC for a code generator is a yellow flag. A scaffold that produces one
Python plugin + one test file + YAML example should be ≤300 LOC with the
templates in separate files. Suspect the file contains large embedded
template strings (same smell as `comparison.py`'s 300-line template).
Flag for Pass 11 or a focused scaffold review.

### `colors.py` (499 LOC) — drive-by assessment

At a glance: reasonable scope for themed logging + colored echo + palette
definitions. Will revisit if issues surface from usage sites.

### Scientific-correctness notes

No correctness concerns at the CLI layer — the CLI is a view layer, and
validation is correctly delegated to Pydantic. Restraint validation in
`build` (lines 599-635) is actually **good**: it resolves atom selections,
verifies exactly-one-atom matches, fails fast with useful messages before
running. ✓

The `recover` command (303 LOC, not deep-read) handles checkpoint-resume
logic — the scientific-correctness question there is whether restarts
preserve random number state, velocities, and NVT/NPT ensemble
continuity. Deferring to Pass 6 (simulation/).

### Top 3 concrete fixes (Pass 3)

1. **Extract command bodies to service classes.** Target: every
   `@cli.command` function ≤ 50 LOC. `build`, `run`, `submit`,
   `run-segment`, `recover` are the priority cases. This is the single
   highest-value structural change in the codebase — would cut `main.py`
   from 3,295 to ~800 LOC and make every command individually testable
   without `CliRunner`.
2. **Remove the broad `except Exception` pattern.** Replace with
   `click.ClickException` subclasses for expected failures, and let real
   bugs surface. Eliminates ~40 LOC of copy-paste and restores proper
   tracebacks.
3. **Move module-level `logging.basicConfig` and `suppress_openff_logs()`
   into the `cli()` group callback.** Import-time side effects make the
   CLI impossible to use as a library and unpredictable in tests.

### Pass 3 verdict

The CLI is **the weakest layer** reviewed so far. It works, it's
user-friendly, it has good UX details (colored echo, dry-run, pretty
Pydantic errors), but structurally it's a 3,295-LOC god module where
CLI parsing, domain orchestration, validation, error handling, and
presentation are all braided into single functions. The root cause is a
**missing service layer between Click handlers and domain logic** —
once extracted, the file shrinks by ~70% and the other issues
(broad exception handling, duplicated dry-run reports, inline deprecated
alias handling) become trivial mechanical fixes.

The `compare.py` subgroup is measurably better-organized than `main.py`,
showing the authors know the pattern (`common_compare_options` decorator,
helper module `_compare_utils.py`). Applying the same discipline to
`main.py` is entirely a matter of refactor effort, not new design.


---

## Pass 4 — Engine abstraction

**Scope:** `src/polyzymd/engines/` (11 files, 2,563 LOC): `base.py`,
`__init__.py`, `bias.py`, `restraints.py`, `openmm/engine.py`,
`gromacs/{engine,slurm,progress,binary}.py`, and the two package `__init__.py`
stubs.

**Rubric:** SO ★★★☆☆ · AR ★★☆☆☆ · PY ★★★★☆ · EX ★★☆☆☆ · CM ★★★☆☆ · SC ★★★★☆

### Summary

This is the newest-feeling module in the codebase and the first real
abstraction seam between PolyzyMD and a simulation backend. The ABC
(`SimulationEngine`) is well-sized — 5 abstract methods that map cleanly to
the lifecycle (`from_config` → `run_local` / `prepare_submission` → `submit`
→ `load_or_scan_progress` → `resolve_trajectory_layout`), Pydantic DTOs
(`TrajectoryLayout`, `EngineSubmitRequest`) rather than ad-hoc tuples, and
`ClassVar[str]` identifiers that drive a minimal `match/case` factory in
`__init__.py`. The GROMACS implementation is where the design both pays off
(self-resubmitting SLURM script with SIGTERM state machine is genuinely
impressive) and starts to strain (a 200-line bash template assembled via
`str.format`, import of CLI-private helpers, and three parallel restraint
hierarchies joining the flock).

The SC score is the highest-in-review tie at ★★★★☆: the GROMACS wrapper
correctly handles checkpoint restart via `-cpi`, strips GPU offload flags
for EM (where they're incompatible with non-dynamical integrators — a
subtle but correct scientific call), detects infinite-force crashes, and
warns loudly when GRO topologies would break chain-ID selections.

### Strengths

- **The ABC is the right size.** Five abstract methods is honest — adding
  a third engine (LAMMPS, NAMD) would be clearly scoped rather than
  overwhelming. `engine_subdir` as a `ClassVar` is an understated but
  correct way to parameterize filesystem layout without injecting
  kwargs everywhere.
- **Pydantic DTOs for engine I/O.** `EngineSubmitRequest` and
  `TrajectoryLayout` (both `BaseModel`) crossing the engine boundary is
  exactly right — this gives you validation at the seam, and it's the
  first module in the review that consistently uses Pydantic for
  *internal* protocol types rather than just YAML inputs.
- **`binary.py` is the best file in the module (★★★★★).** 106 LOC,
  precedence clearly documented (config → env → PATH), `is_mpi_binary()`
  is a pure string classifier with a unit-testable surface, and the
  GPU-vs-MPI conflict raises a genuinely useful error message. This is
  what the rest of the module should feel like.
- **Scientific correctness in the SLURM template.** The SIGTERM state
  machine (`CURRENT_PHASE = idle | foreground | mdrun`) is the kind of
  detail that only shows up after real operational pain. The `MDRUN_FLAGS_EM`
  derivation that strips `-pme gpu`, `-update gpu`, `-bonded gpu` for
  energy minimization is correct — those flags require a dynamical
  integrator and mdrun will error out with them on EM. Good call.
- **GROMACS progress parsing is defensive.** `_parse_gromacs_log` handles
  the "unfinished log / no step table" case by falling back to
  `Statistics over N steps`, and `scan_gromacs_progress` produces a
  coherent `SimulationStatus` for all four branches (COMPLETED /
  INTERRUPTED / RUNNING / NOT_STARTED) with no dead states.

### Issues

**[BLOCKER] `OpenMMEngine.run_local` imports from `polyzymd.cli.main`.**
`openmm/engine.py:57` reads `from polyzymd.cli.main import _run_initial_segment`.
An engine module depending on a CLI module is a dependency-inversion
violation: CLI is a presentation layer, engines are a domain layer. The
practical consequence is that `polyzymd.engines.openmm` cannot be imported
without also pulling in Click, the full `main.py` side-effects (logging
setup, filter installation, deprecated-alias registration — see Pass 3),
and every other CLI command. More importantly, if a downstream consumer
ever wants to use `OpenMMEngine` as a library, they inherit all of CLI's
rough edges.

*Refactor sketch:* Move `_run_initial_segment` to
`polyzymd.simulation.runner` (or a new `polyzymd.workflow.local_runner`)
as a public function. The CLI then imports it from there — same call
site, correct layer.

**[MAJOR] Third parallel `RestraintSpec` hierarchy.**
`engines/restraints.py` defines `RestraintSpec` / `PositionRestraintSpec`
/ `FlatBottomRestraintSpec` as Pydantic models. Passes 1 and 2 already
flagged that `core/restraints.py` has `RestraintType` / `RestraintDefinition`
(dataclasses) and `config/schema.py` has another `RestraintType` /
`PositionRestraint` / `FlatBottomRestraint` (Pydantic). This module adds
a third set. Three sources of truth for "what restraints can this
simulation apply" guarantees drift; no existing code actually bridges
them today (`engines/restraints.py` is currently imported only by its
own module stub).

*Refactor sketch:* Pick one. The `config/schema.py` Pydantic models are
the external contract; `core/restraints.py` is an internal dataclass
for runtime. The `engines/restraints.py` module should either *be* the
runtime representation (deleting `core/restraints.py`) or be deleted
entirely. Given that it has zero current consumers and duplicates what
`config/schema.py` already provides, deletion is the path of least
resistance.

**[MAJOR] Four `NotImplementedError` extension hooks that no engine
implements.** `base.py` lines 247-327 declare `attach_external_bias`,
`configure_enhanced_sampling`, `save_engine_state`, and `save_bias_state`
as non-abstract methods that raise `NotImplementedError`. The docstrings
say "planned for future release" and `bias.py` is a 45-line placeholder
containing two `BaseModel` stubs with no fields. Classic YAGNI: these
hooks shape the ABC (and the `EngineSubmitRequest.extra` dict) around
a feature that doesn't exist yet. The `extra: dict[str, Any]` field is
the tell — it's the escape hatch that gets added when the abstraction
hasn't been pressure-tested against real use cases.

*Refactor sketch:* Delete `bias.py`, delete the four extension-hook
methods, delete `EngineSubmitRequest.extra`. When the second use case
(enhanced sampling) lands, the correct abstraction will be obvious
from two concrete examples. Keeping them now is a design debt without
a corresponding design benefit.

**[MAJOR] `gromacs/slurm.py` imports four private helpers from
`workflow/slurm.py`.** Lines 11-18 import `_discover_manifest_path`,
`_validate_constraint_value`, `_validate_gpu_type_value`,
`_validate_nodelist_value`, `_validate_script_value` — all underscore-
prefixed. Either these helpers are genuinely public (in which case
remove the underscores and add them to `__all__`), or they're private
(in which case `gromacs/slurm.py` shouldn't be reaching into another
module's privates). The current state says "we want to share this but
don't want to commit to the API." That's exactly what a shared
`workflow/_slurm_validation.py` module is for.

**[MAJOR] The 200-line SLURM bash template.** `slurm.py:42-291` is a
giant multi-line `str` with 20+ `{placeholder}` slots, interleaved with
`{{literal-braces}}` escaping for bash variables. Two failure modes:
(1) a typo in the template (missing double-brace) silently produces a
broken script that only fails at job runtime on the cluster; (2) any
change to the template is a manual sweep for balanced braces.
`_generate_equilibration_block` goes the other way (28 `lines.append`
calls) which is also awkward but at least locally testable.

*Refactor sketch:* Move the template to a Jinja2 template file
(`templates/gromacs_slurm.sh.j2`). Jinja2 is already a transitive
dependency through Sphinx. Template-as-data, renderer-as-code. Syntax
errors in the template become parse errors at import time, not runtime
bash errors.

**[MAJOR] Hardcoded trajectory search orders duplicated across engines.**
Both `openmm/engine.py` (6 topology globs, 3 trajectory globs) and
`gromacs/engine.py:434-521` (4 topology globs, 4 trajectory globs)
embed filesystem search logic in `resolve_trajectory_layout`. The
GROMACS docstring explicitly admits it "replicates the search order
used by TrajectoryLoader." The `TrajectoryLoader` class is in
`analyses/shared/loader.py` — a third copy of the same logic.

*Refactor sketch:* `TrajectoryLayout.discover(working_dir, engine_name)`
as a classmethod with the search order declared as class-level
`TOPOLOGY_CANDIDATES: ClassVar[tuple[str, ...]]`. Each engine subclasses
or parameterizes. `TrajectoryLoader` consumes the result.

**[MINOR] `config: object` typing across the ABC.** Every engine's
`__init__` and `from_config` uses `config: object` and then `getattr(config,
"gromacs", None)` with duck typing. The real type is `SimulationConfig`
(from `polyzymd.config.schema`) — importing it at module level would
cause a cycle only if `SimulationConfig` depends on engines (it doesn't).
Use `from __future__ import annotations` + a proper type hint to get
IDE support and `mypy` coverage back.

**[MINOR] `create_engine` has asymmetric `defer_binary` kwarg.**
`__init__.py:60-86` special-cases GROMACS — if `engine_name == "gromacs"`,
forward `defer_binary`; otherwise ignore. OpenMM silently accepts and
drops it. Either make it `**engine_kwargs: Any` and document the per-
engine surface, or move `defer_binary` resolution into the GROMACS
caller and remove it from the generic factory.

**[MINOR] `_generate_prefix` is duplicated between `GromacsEngine` and
`GromacsExporter`.** The engine docstring (lines 82-83) explicitly
admits it "replicates the prefix logic from `GromacsExporter._generate_prefix`."
Known duplication, waiting for drift. Either extract to a shared helper
in `exporters/` or make the engine compute it once and pass it via
`EngineSubmitRequest`.

**[NIT] `_ = replicate` / `_ = skip_build` throwaways in `run_local`.**
Clean enough pattern, but if the parameter is never used, it could
either be removed from the interface (if the ABC doesn't require it)
or the method could be `@abstractmethod` with engines free to accept
or reject the parameter. Current pattern reads as "interface lies about
what it uses."

**[NIT] Duplicate `is_mpi_binary` import sites.** Both `engine.py` and
`slurm.py` import `is_mpi_binary` from `.binary` and re-compute the
classification (`self._is_mpi_binary = is_mpi_binary(self._gmx_binary)`).
The engine's `from_config` already resolved this in a GPU-validation
context. Cache it on the engine or pass through `EngineSubmitRequest`.

### Overall

The engine abstraction is **the second-best-designed seam in the
codebase** (after the analysis plugin system). The bones are right:
tight ABC, Pydantic DTOs, cleanly factored `binary.py`. What drags the
score down is **premature extension surface** (bias/enhanced-sampling
hooks for features that don't exist), **CLI-layer leakage** (the
OpenMM engine importing `_run_initial_segment` from `cli.main`), and
**the third restraint hierarchy** — which is symptomatic of a larger
issue the review keeps surfacing: PolyzyMD has multiple parallel
representations of domain concepts (restraints, trajectory search,
prefix computation) that agree today by convention and will disagree
tomorrow by entropy.

Architectural score is held to ★★☆☆☆ by the CLI-import BLOCKER and the
placeholder extension hooks. Remove both and this jumps to ★★★★☆ — the
underlying design is sound, it's just carrying dead weight and one
backwards dependency.

### Top 3 fixes

1. **Remove CLI dependency from OpenMM engine.** Move
   `_run_initial_segment` from `polyzymd.cli.main` into
   `polyzymd.simulation.runner` (or a new `workflow.local_runner` module).
   CLI imports it from there; engine imports it from there. Breaks the
   inversion and restores the "engines are a domain layer" invariant.
   **[BLOCKER, 2-4 hrs]**
2. **Delete the bias/enhanced-sampling scaffolding.** Remove `bias.py`,
   remove the four `NotImplementedError` hooks from `base.py`, remove
   `EngineSubmitRequest.extra`. Reintroduce when a concrete second use
   case exists. **[MAJOR, 1-2 hrs]**
3. **Consolidate the three restraint hierarchies.** Pick `config/schema.py`
   as the canonical Pydantic surface; delete `engines/restraints.py`
   (currently unused) and audit whether `core/restraints.py` can be
   derived from the schema types via a single `to_runtime()` converter.
   **[MAJOR, 4-8 hrs]**



---

## Pass 5 — Builders (`src/polyzymd/builders/`)

**Scope:** 3,815 LOC across 7 modules + a `conjugation/poc/` artifact dump.
Read in full: `__init__.py` (17), `enzyme.py` (138), `substrate.py` (230),
`polymer.py` (544), `solvent.py` (627), `polymer_generator.py` (434),
`fragment_generator.py` (422), `system_builder.py` (1,403).

### Verdict (★★ — 2.7)

The builders package is the architectural weak spot of the codebase so far.
`SystemBuilder` is a 1,403-line god class with seven distinct responsibilities,
and `PolymerBuilder` has a 14-parameter constructor whose validity depends on
a `generation_mode` discriminator. Yet docstrings, rationale comments, and
performance instrumentation are genuinely excellent — the code reads well even
where it is structured poorly. Two scientific-correctness gaps (silent
KCl/MgCl₂ ignore, global RNG mutation) and one fragile cross-class private
access pattern (`_solvent_builder._composition` reached from four sites in
`SystemBuilder`) are the most concerning issues.

### Rubric

| Dim | Score | Rationale |
|-----|------:|-----------|
| SO  | 2 | `SystemBuilder` mixes 7 concerns; `PolymerBuilder` mixes cached-loader + dynamic-pipeline coordinator |
| AR  | 2 | Hidden `_config` attribute via `getattr`, private-attribute reaching across builders, no clear extension point for new components |
| PY  | 3 | Old-style `Optional[X]/List[X]/Dict[K,V]/Tuple[...]` everywhere; otherwise idiomatic |
| EX  | 2 | Adding a new component (e.g. cofactor, lipid bilayer) requires modifying `SystemBuilder` in ≥7 places |
| CM  | 4 | Excellent docstrings, OpenFF "Sharp Edges" gotchas documented inline, perf timing well-instrumented |
| SC  | 3 | Silent solvent gaps + global RNG mutation + MCS timeout → silent failure offset by careful charge-template handling and well-structured chemistry pipeline |

### Issues

#### `SystemBuilder` — god class

- **[BLOCKER] `SystemBuilder` is 1,403 LOC with 7 responsibilities:**
  enzyme/substrate/polymer/solvent orchestration, Interchange creation
  (single-call + batched), PDB chain/residue assignment, GROMACS export,
  component-info introspection, prefix generation, residue-number fixup.
  Suggested decomposition:

  ```
  SystemBuilder              # thin orchestrator (≤200 LOC)
  ├── ComponentRegistry      # tracks enzyme/substrate/polymer counts + chains
  ├── InterchangeFactory     # single-call vs batched paths (currently 230 LOC)
  ├── PDBIdentifierAssigner  # _assign_pdb_identifiers + _assign_solvent_*
  └── GromacsExportAdapter   # already lives in exporters/, just move calls
  ```

- **[MAJOR] Hidden `_config` attribute.** `from_config()` does
  `builder._config = config` (line 115) — never declared in `__init__`.
  Then `getattr(self, "_config", None)` appears 5 times (lines 458, 467,
  1190, 1282, 1287). Either (a) make `config: SimulationConfig | None = None`
  a real `__init__` parameter, or (b) split `SystemBuilder` and
  `ConfigDrivenSystemBuilder`. The defensive `getattr` is a code smell, not
  a fix.

- **[MAJOR] Encapsulation violation: reaches into `_solvent_builder._composition`**
  at lines 421, 480, 515, 554. `SystemBuilder` should ask
  `SolventBuilder.get_composition()` (or stash composition on itself when
  calling `solvate_from_config`). As written, deleting/renaming
  `_composition` in `SolventBuilder` silently breaks `SystemBuilder`.

- **[MAJOR] `build_polymers()` has 14 parameters** (line 158), 9 of which
  are `Optional`. Validity depends on `generation_mode`:
  `monomer_smiles`/`monomer_names`/`reactions` are required for `"dynamic"`
  but not validated until `PolymerBuilder.__init__` deep down. Should accept
  a `PolymerBuildSpec` Pydantic model (cached vs dynamic discriminated
  union) — Pydantic will validate the contract at the API boundary.

- **[MAJOR] `_create_interchange_batched` is 150 LOC** (lines 595–751) with a
  nested `flush_batch` closure that mutates outer scope via `nonlocal` (lines
  682–701). Closure-with-mutation is the hardest thing to test. Extract to a
  `_BatchedInterchangeBuilder` helper class.

- **[MINOR] `combine_solutes()` ignores polymers** (line 226) — combines only
  enzyme + substrate. Polymers are added later by `pack_polymers`. Method
  name is misleading; either rename to `_combine_core_solutes` or document
  loudly. Logging at line 254 says "Combined topology: N molecules" without
  noting that polymers haven't joined yet.

- **[MINOR] `_renumber_chains` is documented as legacy** (line 753–757,
  "use `_assign_pdb_identifiers()` instead") yet still called from
  `combine_solutes` (line 251) and `pack_polymers` (line 336). Either delete
  it, or document why both run.

- **[MINOR] `use_optimized_combining` parameter is dead** (line 379, line 399
  comment: "Unused, kept for backward compat"). It is still passed by
  `build_from_config` (line 1077–1078). Remove the parameter or wire it up.

- **[MINOR] Global logger mutation** (lines 576–585, 585): mutates
  `logging.getLogger("openff.interchange.smirnoff._nonbonded").level` to
  silence per-atom INFO spam. Wrapped in `try/finally` so safe, but a
  scoped `logging.Filter` or `contextlib.contextmanager` is cleaner and
  doesn't affect concurrent code in the same process.

- **[NIT] Subtle off-by-one in `_assign_pdb_identifiers` polymer block**
  (lines 838–862): increments `polymer_residue_num` only when the monomer
  changes inside the loop, then again after the loop. The arithmetic
  works out correctly for back-to-back chains, but there is no test
  asserting "chain 2's first monomer = chain 1's last + 1." Worth
  pinning with a regression test.

#### `PolymerBuilder` and generators

- **[MAJOR] 14-parameter constructor with discriminated validity**
  (`polymer.py`). Same anti-pattern as `build_polymers` — should be split
  into `CachedPolymerBuilder` and `DynamicPolymerBuilder` sharing a
  `PolymerBuilder` Protocol. Each gets a focused 4–6 parameter constructor.

- **[MAJOR] Return-type annotation is wrong.** `polymer.py:220`
  `build()` declared `Tuple[List[Molecule], List[str]]` but actually returns
  `(molecules, list(sequence_counts.values()))` which is `List[int]`. The
  caller (`SystemBuilder.build_polymers` line 219) unpacks as `counts` and
  uses it as integers. Annotation should be `tuple[list[Molecule], list[int]]`.

- **[MAJOR] Global RNG mutation.** `polymer.py:233` calls `random.seed(seed)`,
  which mutates Python's process-global RNG. Any other code that uses
  `random` after this — including unrelated test fixtures — gets a
  perturbed stream. Use `rng = random.Random(seed)` and pass `rng` down,
  or use `numpy.random.default_rng(seed)`. This is the single biggest
  reproducibility hazard found so far.

- **[MAJOR] `build_from_config` mutates self then calls `build`.** Wrong
  factory direction — couples constructor invariants to the YAML config
  loading code path; makes the builder non-reusable across configs.
  Should be a `@classmethod` returning a fresh instance.

- **[MAJOR] Missing module-level lazy imports.** `fragment_generator.py`
  imports `from rdkit import Chem` and `from rdkit.Chem import rdFMCS`
  at module level. `polymer_generator.py` imports `from rdkit import Chem`
  at module level. Both violate the project's lazy-import policy
  (`.opencode/instructions/code-style.md`) — RDKit is a heavy conda
  dependency. Move inside functions, mirror the
  `from openff.toolkit import Topology as OFFTopology` lazy pattern
  already used at `polymer_generator.py:336`.

- **[MAJOR] Silent KCl/MgCl₂ feature gap.** `solvent.py`'s
  `SolventComposition` accepts `kcl_concentration` and `mgcl2_concentration`
  fields, but `solvate()` only processes NaCl. A user who writes
  `kcl_concentration: 0.15` in YAML gets no error and no KCl. This is a
  correctness bug masquerading as a feature.

- **[MAJOR] MCS-based fragment matching has silent timeout failure.**
  `fragment_generator.py:127` uses `rdFMCS.FindMCS(..., timeout=5)`. If the
  timeout is hit, `mcs.smartsString` is empty and `_partial_substruct_match`
  returns `False` — a fragment will be silently classified as "not matching."
  Should at minimum `logger.warning(...)` when timeout fires.

- **[MINOR] Lowercase `any` annotation.** `polymer_generator.py:160` declares
  `Tuple[any, Path]` (lowercase `any`) instead of `Tuple[Any, Path]`. Lowercase
  `any` is the built-in function; this is a runtime-valid but type-checker-
  silent bug. Pyright flags it; probably hidden by mock-imports list.

- **[MINOR] `solvent.py:472` fallback for unreachable branch.**
  `_get_box_shape_matrix` has `else: LOGGER.warning(... "using cube")` for
  unknown box shape, but `BoxShapeType` is a `Literal` so the branch is
  unreachable. Should `raise ValueError` to fail fast.

- **[MINOR] `solvent.py:587` SMILES literal matching.**
  `smiles_to_residue = {"[H][O][H]": "HOH", ...}` — fragile; OpenFF
  canonicalization differences across versions could break silently. Use
  `Molecule.from_smiles(...).to_smiles()` to canonicalize at module-load
  time, or match on `Molecule` identity.

- **[MINOR] `solvent.solvate()` is 200 LOC.** Decompose into
  `_compute_box_vectors`, `_compute_water_and_ion_counts`,
  `_compute_cosolvent_counts`, `_pack_with_packmol`.

- **[MINOR] `substrate.py:174` redundant error wrap.** `_assign_charges`
  catches `ValueError` from `get_charger()` and re-raises a different
  message, losing the inner detail. Either re-raise with `raise X from e`
  or let the original propagate.

- **[MINOR] Old-style typing throughout** all 8 builder files
  (`Optional[X]`, `List[X]`, `Dict[K,V]`, `Tuple[...]`, `Union[X,Y]`).
  Project style mandates `X | None` and built-in generics.

- **[MINOR] `BoxShapeType` / `WaterModelType` `Literal`s duplicate schema enums.**
  Three places must be updated when adding a new value. Define once in
  `config/schema.py` and re-export.

#### Repository hygiene

- **[MAJOR] Committed binary/cache artifacts in `src/`.**
  `src/polyzymd/builders/conjugation/poc/` contains 18 files including
  `.sdf`, `.pdb`, `.json`, `__pycache__/`, and `.polymer_cache/` — and zero
  Python source modules. Should be deleted, `.gitignore`'d, and (if needed
  for examples) moved to `examples/conjugation_poc/` outside the
  installable package. Currently shipped with the wheel.

### Strengths

- **Pre-computed solvent charges** (`solvent.py:9–18`) — avoids N-fold
  redundant AM1BCC runs for N identical waters. Correct insight, well-
  commented.
- **Single-call vs batched Interchange paths**, both with rationale comments
  explaining when each is preferred. The OpenFF "Sharp Edges" link
  (`system_builder.py:621–622`) is the kind of comment that saves future
  debuggers hours.
- **Performance instrumentation** (`time.perf_counter()` blocks at
  `system_builder.py:541, 566, 587, 639, 675, 1096+`) makes regressions
  visible — best perf observability seen so far in the codebase.
- **Co-solvent volume formulas** (`solvent.py`) include inline derivation:
  `n = V·φ·ρ/M` for volume fraction, `n = C·V·N_A` for concentration.
- **PDB chain convention enforcement** (`_assign_pdb_identifiers`) is rigid
  and correct — A/B/C/D+ assigned regardless of component presence so
  downstream selectors don't shift.
- **`_assign_solvent_identifiers` 9999-residue overflow handling** with
  explicit chain cycling and warning is thoughtful.

### Top 3 fixes

1. **Decompose `SystemBuilder`.** Extract `InterchangeFactory`
   (single-call + batched paths, ~230 LOC) and `PDBIdentifierAssigner`
   (`_assign_pdb_identifiers` + solvent variant, ~180 LOC) as separate
   classes. Make `_config` an explicit `__init__` parameter and delete the
   five `getattr(self, "_config", None)` defensive calls.
   **[BLOCKER, 6–10 hrs]**
2. **Fix `PolymerBuilder` constructor explosion + RNG mutation.**
   Split into `CachedPolymerBuilder` / `DynamicPolymerBuilder` sharing a
   Protocol. Replace `random.seed(seed)` with
   `self._rng = random.Random(seed)`. Fix the
   `Tuple[List[Molecule], List[str]]` return annotation to `list[int]`.
   **[MAJOR, 4–6 hrs]**
3. **Close the silent solvent gaps.** Either implement KCl/MgCl₂
   processing in `solvent.solvate()` or remove the fields from
   `SolventComposition` with a deprecation. Add a `logger.warning` when
   `rdFMCS.FindMCS` times out in `fragment_generator._partial_substruct_match`.
   Delete `src/polyzymd/builders/conjugation/poc/` artifacts and
   `.gitignore` the cache patterns.
   **[MAJOR, 2–4 hrs]**


---

## Pass 6 — `simulation/`

**Scope:** `src/polyzymd/simulation/` (3,815 LOC across 5 files):
`__init__.py` (13), `signals.py` (256), `runner.py` (1,607),
`progress.py` (1,033), `continuation.py` (906).

**Rubric:** SO ★★☆☆☆ · AR ★★☆☆☆ · PY ★★★☆☆ · EX ★★☆☆☆ · CM ★★★★☆ · SC ★★★★☆

### Shape of the package

This is the HPC-robustness heart of the project: SIGUSR1/SIGTERM graceful
shutdown, self-resubmitting SLURM jobs, wall-time checkpointing, hard-kill
recovery via periodic `CheckpointReporter`, filesystem scanning for idempotent
resume. The *intent* is excellent and the inline rationale comments are the
richest in the codebase — `signals.py` in particular is a model citizen.

But the *structure* has two critical flaws that pull the average down:

1. **`runner.py` and `continuation.py` are parallel implementations of the same
   production loop** with no shared abstraction. Every bug fixed in one must
   be manually replicated in the other.
2. **`SimulationRunner` is a 1,607-LOC god class** that conflates integrator
   construction, multi-stage equilibration, ensemble transitions, production,
   progress I/O, and checkpoint lifecycle into one monolith.

The `progress.py` module, by contrast, is clean and well-modeled. `signals.py`
is the single best-written file I've read in this review so far.

### Duplication catastrophe: `runner.py` vs `continuation.py`

Side-by-side inventory of duplicated logic (not exhaustive):

| Concern | `runner.py` | `continuation.py` |
|---|---|---|
| `_create_integrator()` | L 134–163 | L 311–331 |
| `_add_barostat_if_needed()` | (inline) | L 333–360 |
| `_setup_reporters()` | L 881–933 | L 362–406 |
| `_save_final_state()` | L 1350–1400 (approx) | L 408–438 |
| `_write_segment_started()` | present | L 440–479 |
| `_update_progress_running()` | present | L 481–522 |
| `_update_progress_completed()` | present | L 524–583 |
| `_update_progress_interrupted()` | present | L 585–638 |
| Adaptive sub-chunk loop | L ~1200–1300 | L 764–869 |
| Wall-time checkpoint cadence | present | present |
| `is_interrupted()` / `GracefulExit` handling | present | present |

This is not "similar" code — it is **the same code written twice**. Both copies
contain the same brute-force divisor search bug flagged in the previous pass
(`continuation.py:810–819`, `runner.py:1218–1227`), the same race-prone
load→mutate→save progress pattern, the same `_update_or_append_segment`
private-function reach-in, and the same swallow-all `except Exception` around
interrupted-state save.

**[BLOCKER] Extract a `ProductionLoop` class.** A single class should own the
sub-chunk adaptation, checkpoint cadence, progress updates, and interrupt
detection. `SimulationRunner.run_production()` and
`ContinuationManager.run_segment()` should each be ~30 lines of setup + a
`ProductionLoop(...).run()` call. This is the #1 structural fix for the
module. Estimated 8–12 hrs; unlocks fixing every per-segment bug in one place.

### `continuation.py` specific issues

- **[BLOCKER] Module-level heavy imports.** Lines 17–27 import `openmm`,
  `openmm.XmlSerializer`, `openmm.unit`, and six `openmm.app` classes at
  module top. This violates the project's lazy-import policy
  (`.opencode/instructions/code-style.md`) which is otherwise followed
  carefully in `runner.py` (where imports are inside methods). Any tool
  importing `polyzymd.simulation` — including `polyzymd compare` and the
  Sphinx doc build — pays the OpenMM import cost. The `conf.py` mock-imports
  list probably papers over the doc build; the CLI startup penalty is real.

- **[MAJOR] Inline JSON schema manipulation.** Lines 687–694 mutate
  `self._param_dict["__values__"]["integ_params"]["__values__"]["total_time"]`
  with a hand-typed `{"__class__": "Quantity", "__values__": {"value": ...,
  "unit": "nanosecond"}}` literal. This schema is invented by
  `SimulationRunner.run_production` (Pass 6 issue #3 in context summary) and
  decoded here by `quantity_from_dict`. Three problems:

  1. Schema shape is duplicated in three places: writer, reader, mutator.
  2. `quantity_from_dict` (L 32–65) has a hand-written unit dispatch with
     only 7 units mapped — anything else falls through to
     `getattr(u, unit_str)` which fails opaquely on plurals/case mismatches.
  3. `SimulationParameters` is a Pydantic model (per `core/parameters.py`);
     use `model_dump_json()` / `model_validate_json()` instead of bespoke
     JSON. This eliminates the triplication in one stroke.

- **[MAJOR] `_get_previous_paths()` smuggles a bool in a `dict[str, Path]`.**
  Line 256 returns `"use_checkpoint": use_checkpoint` into a dict otherwise
  containing Paths, with a `# type: ignore[dict-item]` to suppress the
  complaint. Caller at line 277 does `paths.pop("use_checkpoint", False)`.
  Either return a small `@dataclass` (`RecoverySources(state, system, params,
  checkpoint, use_checkpoint)`) or a `NamedTuple`. The `# type: ignore` is a
  flag that the design is wrong, not a fix.

- **[MAJOR] Reach-in to private `_update_or_append_segment`.** Four sites
  (L 457, 548, 609, and via runner.py). Same encapsulation violation flagged
  in Pass 6 context summary item #5. Public method on `SimulationProgress`:
  `progress.upsert_segment(record)`.

- **[MAJOR] Six function-level imports from `polyzymd.simulation.progress`.**
  L 453, 499, 544, 566, 605, 770. Pattern suggests circular-dependency
  avoidance was never audited — `progress.py` has no imports of
  `continuation.py`, so top-of-module imports would work cleanly. At
  minimum, collapse to one import block at the top.

- **[MAJOR] Google-style docstrings** (L 35–39 `Args:` / `Returns:`) in a
  module whose siblings use NumPy style. Project style mandates NumPy;
  `continuation.py` is an outlier. Mixed styles render inconsistently in
  Sphinx output.

- **[MINOR] Old-style typing throughout** (`Optional`, `Dict`, `Union`) even
  though `from __future__ import annotations` is at line 10. Rewrite to
  `X | None` and built-in generics.

- **[MINOR] Swallow `except Exception` at L 882–883** during emergency
  interrupted-state save: `LOGGER.error("Failed to save interrupted state
  after crash")` — no traceback, no context. At minimum
  `LOGGER.exception(...)`.

- **[NIT] `quantity_from_dict` unit stripping trick.** `unit_str.rstrip("s")`
  plus a lookup table that contains both `"nanosecond"` and `"nanoseconds"`
  is belt-and-suspenders but confusing. Pick one.

### `progress.py` — the good citizen

This file is the cleanest in `simulation/`. Pydantic models with computed
properties, atomic write (`.tmp` → `os.replace`), explicit
`CHECKPOINT_RECENCY_SECONDS` heuristic with paragraph-long rationale,
`_derive_overall_status` delegated to one place so "latest segment wins" is
applied consistently in both `scan_filesystem` and `validate_progress`. The
stale-INTERRUPTED-marker detection (L 566–584) via CSV cross-check is
exactly the kind of defensive scientific-software engineering this project
needs more of.

Remaining nits:

- **[MINOR] `except (json.JSONDecodeError, Exception)` (L 301)** is redundant
  — `Exception` subsumes `JSONDecodeError`. Drop to `except Exception` and
  add `LOGGER.exception(...)` to preserve traceback.
- **[MINOR] `List[...]` / `Dict[...]` despite `from __future__ import
  annotations`** (L 25, 167–168, etc.). Switch to `list[...]` / `dict[...]`.
- **[MINOR] `_estimate_steps_from_csv` reads whole file into memory** via
  `f.readlines()` (L 764). Production CSVs with 1M+ rows become a memory
  spike. Stream for first line via one-pass iteration; use `collections.deque(f,
  maxlen=1)` or a reverse-read for the last line.
- **[MINOR] `get_next_segment_info` returns untyped `dict[str, Any] | None`.**
  Should be a `NextSegmentPlan` Pydantic model or `NamedTuple` — this is
  the public-ish interface between the runner and the progress layer and
  deserves a type.
- **[MINOR] `_scan_segment_dir` is 170 lines with 4-deep nesting.** Split
  into `_scan_interrupted_segment`, `_scan_completed_segment`,
  `_scan_checkpoint_only_segment` — the if/elif/else at L 561/595/630
  already names the branches for you.
- **[NIT] `Field(default_factory=lambda: _now_iso())`** — redundant lambda;
  `default_factory=_now_iso` works directly.

### `signals.py` — exemplary

`signals.py` is the **highest-quality file in the codebase** reviewed so
far. Observations worth propagating elsewhere:

- **Async-signal-safe logging** via `os.write(2, ...)` (L 99–106) with an
  inline comment explaining *why* `LOGGER.warning()` is unsafe inside a
  signal handler. This is the kind of operating-systems literacy that's
  rare in scientific Python.
- **Main-thread guard** (L 181–185) — `signal.signal()` only installs on the
  main thread, with a graceful fallback.
- **`reset()` for test isolation** (L 237–249) — explicitly clearing module
  globals. Tests that install signal handlers without a reset path pollute
  each other; this solves it.
- **Exit codes with documented semantics**: `EXIT_CODE_INTERRUPTED = 99`
  (SLURM-resubmit marker), 2 (hard kill), 3 (unknown). Triage from a SLURM
  log becomes trivial.

Minor items:

- **[MINOR] `save_restart_checkpoint` and `save_interrupted_state`** are
  imported from `continuation.py:748–755` but live in `signals.py` — small
  layering inversion. Acceptable since signals depends on nothing else.
- **[NIT] `TYPE_CHECKING` block unused in runner.py import of
  `SimulationParameters`** — flagged in Pass 6 context summary. Confirmed:
  `SimulationParameters` is imported at `runner.py:28` but never referenced
  in the file body. Dead import.

### Strengths

- **Portable-state recovery ordering** (`continuation.py:182–250`): prefer
  `state.xml` over `.chk`, with 5 documented cases and an explicit failure
  when recovery is impossible (L 244–249). This is rigorous.
- **Early system-XML write** (`continuation.py:723–726`, mirrored in runner):
  saves the `system.xml` *before* the simulation loop so SIGKILL/OOM
  recovery still works.
- **Adaptive sub-chunk sizing** (`continuation.py:794–828`) is a genuinely
  novel idea: calibrate chunk size after one interval so interrupt
  responsiveness is hardware-independent. The divisor-finding loop is
  buggy (bug flagged previously) but the *concept* is great.
- **Stale-marker CSV cross-check** (`progress.py:566–584`): a realistic
  failure mode that most projects would never catch.
- **Sentinel sentinel-hood**: `EXIT_CODE_INTERRUPTED = 99` consistently
  used in `signals.py`, `main.py` (from Pass 3), and documented.

### Top 3 fixes

1. **Extract `ProductionLoop`.** Collapse the duplicated
   sub-chunk / checkpoint / progress / interrupt loop from `runner.py`
   (~150 LOC) and `continuation.py` (~110 LOC) into one class. Both callers
   become ~30 lines. Fixes the divisor-search bug, race-prone progress
   writes, and encapsulation violations in one place.
   **[BLOCKER, 8–12 hrs]**
2. **Fix `continuation.py` module-level OpenMM imports + JSON schema
   triplication.** Move all `openmm*` imports inside methods. Replace the
   hand-rolled `{"__class__": ..., "__values__": ...}` schema (writer in
   runner, reader in `quantity_from_dict`, mutator at L 687–694) with
   `SimulationParameters.model_dump_json()` / `model_validate_json()`.
   Convert `_get_previous_paths` to return a small `@dataclass` instead of
   smuggling a bool in a `dict[str, Path]`.
   **[BLOCKER, 4–6 hrs]**
3. **Make `_update_or_append_segment` public on `SimulationProgress`.**
   Rename to `upsert_segment` and move onto the model class. Eliminates
   four private-function reach-ins across the module and naturally invites
   a `save_atomic(working_dir)` method that replaces the load→mutate→save
   pattern with a single RMW-under-lock primitive (`fcntl.flock`) to close
   the multi-writer race window.
   **[MAJOR, 3–4 hrs]**

---

## Pass 7 — `workflow/`

**Scope:** `src/polyzymd/workflow/` (3,245 LOC across 5 files):
`__init__.py` (59), `slurm.py` (770), `daisy_chain.py` (784),
`analysis_slurm.py` (1,581), `slurm_submit.py` (51).

**Rubric:** SO ★★☆☆☆ · AR ★★★☆☆ · PY ★★☆☆☆ · EX ★★☆☆☆ · CM ★★★☆☆ · SC ★★★★☆

### Shape of the package

Two roughly parallel subsystems share this directory:

1. **Simulation-job submission** — `slurm.py` + `daisy_chain.py`: renders
   self-resubmitting bash scripts for the `SimulationRunner` from Pass 6.
2. **Analysis-DAG submission** — `analysis_slurm.py`: renders a three-tier
   SLURM DAG (replicate → aggregate → finalize) for the plugin system.
3. **Thin shim** — `slurm_submit.py` (51 LOC): a single `run_sbatch` helper
   that optionally wraps `sbatch` in `bash -lc` for module-loading clusters.

The two subsystems *do not share abstractions* despite near-identical
concerns (shell-injection validators, sbatch invocation, signal/requeue
semantics, script templating). The result is three near-duplicate copies of
a security-critical whitelist validator and two independent bash-templating
strategies (f-string interpolation vs. per-line string concatenation).

`slurm_submit.py` is the single clean file. It does one thing well.

### Subsystem 1: `slurm.py` + `daisy_chain.py`

These were covered in the prior message — summarized strengths:

- **Defense-in-depth shell-injection validation** via four regex
  whitelists applied right before `.format()`.
- **Signal-forwarding bash trap** (slurm.py L 448–480) correctly loops
  `wait`, traps SIGUSR1/SIGTERM, forwards to the backgrounded Python PID.
  Rare OS-level care.
- **Three-way exit-code dispatch** (RC=2 concurrent, RC=99 interrupted,
  RC=0 complete) with semantics documented at the template level.
- **`--export=NONE`** for clean pixi shell-hook environments.
- **`preset_account_is_empty` guard** distinguishes "user forgot" from
  "preset intentionally omits" (e.g., Bridges2).
- **Bridges2 vs Alpine GPU/node dispatch** via `_gpu_line` / `_nodes_line`.

And the structural problems:

- **[MAJOR] 140-line bash-in-f-string template** (slurm.py `JOB_TEMPLATE`)
  with 17 interpolation slots. The `{{ }}` escaping required for every
  `${}` bash variable makes the template unreadable. Should be externalized
  to `templates/self_resubmitting.sh.jinja2` (Jinja2 does not conflict with
  bash `$`). Gains syntax highlighting and unit-testable rendering.
- **[MAJOR] 4× duplicated validator functions** (`_SAFE_SCRIPT_VALUE`,
  `_SAFE_CONSTRAINT_VALUE`, `_SAFE_NODELIST_VALUE`, `_SAFE_GPU_TYPE_VALUE`
  at L 48–52, plus four wrapping functions L 54–169). Collapse to
  `_validate(value, pattern, field_name)`.
- **[MAJOR] Preset configuration as a nested `Dict[str, Dict]` literal**
  inside `from_preset` (L 277–319) instead of module-level
  `AA100_PRESET = SlurmConfig(...)` instances.
- **[MAJOR] `JobContext` dataclass is dead** — defined at L 329–355 but
  not passed to `generate_job_script` (which takes individual params
  instead).
- **[MAJOR] `submit_daisy_chain()` has 20 parameters** (L 631–653).
  Should accept a `SubmissionRequest` model.
- **[MAJOR] `DaisyChain*` naming is a lie.** Module docstring explicitly
  says the model is now self-resubmission; classes never renamed.
- **[MAJOR] CLI-override coupling** (daisy_chain.py L 737–753): 10
  post-validation mutations on the dataclass; no re-validation.
- **[MAJOR] `_discover_manifest_path()` walks up from `which polyzymd`**
  with a 10-level bound. Fragile in non-pixi installs.
- **[MAJOR] Mixed docstring styles in the same file** (slurm.py:
  Google for `from_preset`, NumPy for `generate_job_script`).
- **[MINOR] `_job_chains: Dict[int, List[SubmissionResult]]`** is always a
  single-element list (admitted at L 549 as "backward compatibility").
  Dead complexity.
- **[MINOR] Old-style typing** (`Optional`, `Dict`, `List`, `Union`)
  despite `from __future__ import annotations` at module head — violates
  the project's own `code-style.md` ("Python 3.10+ union syntax: `X | None`
  instead of `Optional[X]`").
- **[MINOR] `SlurmConfig` is a plain `@dataclass`** while
  `AnalysisSlurmResources` in the sibling file is a Pydantic `BaseModel`.
  Unclear why the simulation side forgoes field validators.

### Subsystem 2: `analysis_slurm.py` — the DAG layer

This is a 1,581-LOC file with 13 public symbols and 13 private helpers. It
is the third-largest file in the codebase after `runner.py` (1,607) and
Pydantic schemas. Treat it with the same skepticism.

#### The good

- **Strong typing of the manifest**: `AnalysisJobManifest`,
  `ReplicateTaskSpec`, `ConditionTaskSpec`, `SubmittedJobGraph`, `TaskStatus`
  are all Pydantic models with `model_validator`s — best type discipline I
  have seen in the project so far.
- **Deterministic snapshot hashing** (`compute_manifest_snapshot_hash`,
  L 329–343) with `sort_keys=True, separators=(",", ":")` — canonical JSON.
  Then `validate_manifest_snapshot` uses it to detect config drift between
  submission and worker execution (L 346–387). This is a genuinely good
  distributed-systems pattern.
- **Atomic status writes everywhere**: `NamedTemporaryFile` +
  `os.replace()` at L 437–440 and L 1217–1222. Consistent.
- **TOCTOU mitigation in `reconcile_status_with_slurm`** (L 1167–1204):
  before writing a reconciled state, re-reads the status file and verifies
  both `state` and `slurm_job_id` are unchanged. If another writer raced
  in, skip the reconciliation. This is *exactly* the care missing from
  `progress.py` in Pass 6.
- **Two submission strategies**: per-replicate jobs
  (`submit_analysis_graph`) vs. array jobs
  (`submit_analysis_graph_with_arrays`). Array strategy reduces scheduler
  pressure on many-replicate campaigns. Thoughtful.
- **Rollback-on-partial-submission**: if any `sbatch` call fails mid-DAG,
  `_cancel_jobs` runs `scancel` with 2 retries and writes a
  `submission_error.json` sidecar documenting what was cancelled
  (L 1316–1355). Production-grade.
- **`_SLURM_JOB_ID_PATTERN` regex-validates before `scancel`** (L 883) —
  prevents shell injection via a malformed returned job id.
- **Three-way sacct duplicate resolution** (L 1001–1017): when sacct
  emits duplicate rows for the same job, prefer terminal over non-terminal,
  and among terminals take the later one. This is the kind of corner case
  most projects ignore.

#### The structural problems

1. **[BLOCKER] Massive duplication between `submit_analysis_graph` (L 1246–
   1363) and `submit_analysis_graph_with_arrays` (L 1366–1472).** The
   entire try/except rollback block (L 1316–1355 vs L 1424–1463) is nearly
   identical — 40 lines of copy-paste. The happy path differs only in
   replicate-submission strategy (per-rep loop vs. array script). Extract:

   ```python
   def _submit_dag(
       manifest, resources, hpc_dir,
       submit_replicates_fn: Callable[..., dict[...]],
       root_dependencies: Sequence[str] = (),
   ) -> SubmittedJobGraph:
       _ensure_layout(...); manifest.save(...)
       submitted: list[str] = []
       try:
           replicate_result = submit_replicates_fn(manifest, resources, hpc_dir, submitted)
           aggregator_jobs = _submit_aggregators(manifest, resources, hpc_dir, replicate_result, submitted)
           finalizer_job_id = _submit_finalizer(manifest, resources, hpc_dir, aggregator_jobs, submitted)
       except (RuntimeError, subprocess.SubprocessError, OSError) as exc:
           _rollback_dag(exc, submitted, _submission_error_path(hpc_dir))
           raise
       ...
   ```

   Two ~30-line shells instead of two ~120-line shells. Right now any bug
   fix (e.g. rollback ordering) has to be applied twice.

2. **[MAJOR] Three near-duplicate script generators**:
   `generate_replicate_script` (L 558–617), `generate_aggregate_script`
   (L 620–668), `generate_finalize_script` (L 784–831) all follow the
   identical pattern: build header, build worker_cmd, emit a ~20-line bash
   retry wrapper (read ATTEMPT → update 'running' → run worker → branch on
   exit → retry/fail/succeed). The only differences are the worker_cmd and
   the job-name prefix. Extract `_render_retry_wrapper(header, worker_cmd,
   status_path, resources) -> str`. Collapses ~90 LOC to ~35.

3. **[MAJOR] Three copies of the status-file try/except fallback in
   `read_analysis_status`** (L 1487–1506, 1512–1531, 1536–1554). Same
   6-exception tuple, same fallback dict structure with `state="unknown"`.
   Extract:

   ```python
   def _safe_read_status(path: Path, warnings: list[str]) -> dict[str, Any]:
       try:
           return TaskStatus.model_validate_json(path.read_text()).model_dump()
       except (json.JSONDecodeError, KeyError, ValueError,
               FileNotFoundError, PermissionError) as exc:
           warning = f"Corrupted status file: {path} ({type(exc).__name__}: {exc})"
           LOGGER.warning(warning); warnings.append(warning)
           return {"state": "unknown", "attempt_count": 0,
                   "error_message": warning, "last_updated": None,
                   "slurm_job_id": None}
   ```

4. **[MAJOR] `_sanitize_slurm_value` drifts from `slurm.py`'s validators.**
   The simulation-side `_validate_script_value` uses a **regex whitelist**
   (positive match); the analysis-side `_sanitize_slurm_value` uses a
   **token blacklist** (L 243: `("\n", "\r", ";", "`", "$(", ...)`). Two
   security-critical paths for the same concern with different semantics.
   If an attacker discovers a bypass in one, the other is not automatically
   covered. Move to a shared `polyzymd/workflow/_validators.py` with one
   regex-based implementation.

5. **[MAJOR] `reconcile_status_with_slurm` is a 157-line god function**
   (L 1087–1243) doing (a) filesystem walk, (b) JSON parse with exception
   triage, (c) state/job-id filtering, (d) sacct batch query, (e)
   per-file TOCTOU re-read and atomic-write. Five concerns in one body.
   Split into:

   - `_collect_actionable_status_files(hpc_dir) -> list[...]`
   - `_reconcile_one_status(status_path, payload, job_id, sacct_states) -> dict | None`
   - public `reconcile_status_with_slurm` becomes the orchestrator (~20 LOC).

6. **[MAJOR] Embedded Python-via-bash string interpolation is gnarly.**
   `_status_update_python` (L 443–454) returns a shell command that calls
   `python -c "... update_task_status(Path(r'{path}'), '{state}', int($ATTEMPT), {error_expr})"`
   where `$ATTEMPT` is a **bash variable** substituted before Python sees
   it, and `error_expr` is a **Python expression** that uses
   `'...' + str($EXIT_CODE)` — same pattern. Security is entirely
   dependent on `_sanitize_path_for_script` correctness; logic depends on
   interpolation order (shell-first, then Python parses). Works, but a
   small mistake here becomes RCE. Prefer writing the status through a
   small CLI subcommand: `polyzymd _status-update <path> <state>
   --attempt $ATTEMPT --error "$ERR"` — the CLI's own argparse does the
   quoting. Already how workers are invoked for the real work; this would
   be consistent.

7. **[MINOR] `Literal[...]` state enum duplicated** across `TaskStatus`
   (L 208), `update_task_status` (L 424), and inline string checks (L 1141,
   L 1164–1174). Define once: `TaskState = Literal["pending", "running",
   "succeeded", "failed", "retrying"]`, then reuse.

8. **[MINOR] `_sanitize_path_for_script` double-checks control chars**
   (L 269–273 and L 276–280) — once on raw string, once on resolved. The
   resolved check is strictly more defensive; the first is redundant.
   Either document why (symlink expansion could introduce control chars?)
   or delete the first block.

9. **[MINOR] `_ensure_layout` takes `manifest` just to read
   `pipeline_mode` and `condition_specs`** (L 490–511). Splitting into
   `_ensure_common_layout(hpc_dir)` and
   `_ensure_status_layout(hpc_dir, condition_specs)` would cleanly express
   the `finalize_only` vs `full` branch and let callers skip the conditional.

10. **[NIT] `_sanitize_path_for_script(log_path)` at L 575, L 633, L 726,
    L 796 discards its return value.** The sanitization *does* raise on
    invalid paths (side effect), but calling a function for side effects
    alone with a commented-out return is a smell. Either rename to
    `_assert_path_safe_for_script` (clear it's a validator) or consume the
    return value.

### `__init__.py` re-exports

The 59-line `__init__.py` eagerly imports **everything** — 20+ symbols from
all four modules at module load. Since `analysis_slurm.py` pulls in Pydantic
at import time and the `analyses.orchestrator` graph, `import
polyzymd.workflow` is heavier than it should be. Given the lazy-import
policy elsewhere, this stands out. Not a blocker, but worth a `__getattr__`
lazy-loading shim or at least restricting re-exports to the stable public
surface.

### Strengths worth celebrating

- **Distributed-systems discipline**: snapshot hash + drift detection +
  TOCTOU-safe status reconciliation + atomic writes + rollback-with-retry
  is genuinely production-grade. Few scientific-Python projects reach this
  bar.
- **`sacct` duplicate row resolution** with documented conflict rules.
- **Graceful degradation** when `sbatch`/`scancel`/`sacct` are absent —
  every external-command call handles `FileNotFoundError` cleanly.
- **Explicit `finalize_only` pipeline mode** for analyses that skip
  compute (e.g., pure post-processing plugins). Nice abstraction.

### Top 3 fixes

1. **Deduplicate `submit_analysis_graph` vs
   `submit_analysis_graph_with_arrays`.** Extract `_submit_dag()` with a
   `submit_replicates_fn` callback; factor out
   `_render_retry_wrapper()` shared by the three script generators; factor
   out `_safe_read_status()` for the three status-file readers. Net change:
   ~250 LOC removed, five bug-surfaces collapse to one.
   **[BLOCKER, 6–8 hrs]**
2. **Consolidate the four shell-injection validators into one
   `workflow/_validators.py`.** Pick regex whitelist as the canonical
   approach (stronger than blacklist). Replace `_validate_script_value`
   family in `slurm.py` and `_sanitize_slurm_value` in
   `analysis_slurm.py`. Critical because two drifted copies of a
   security-critical check is a latent vulnerability.
   **[BLOCKER, 3–4 hrs]**
3. **Externalize the 140-line `JOB_TEMPLATE` to a Jinja2 template file**
   under `src/polyzymd/templates/self_resubmitting.sh.jinja2`. Remove the
   `{{ }}` escaping mess, gain editor syntax highlighting, enable
   template-rendering unit tests. Do the same for the three
   retry-wrapper bash snippets in `analysis_slurm.py` once fix #1 extracts
   them.
   **[MAJOR, 4–6 hrs]**

### Updated scorecard

| Pass | Module | SO | AR | PY | EX | CM | SC | Avg |
|------|--------|---:|---:|---:|---:|---:|---:|----:|
| 1 | Orientation & core | 3 | 4 | – | 4 | 3 | 3 | 3.4 |
| 2 | Config layer | 3 | 3 | 3 | 3 | 3 | 4 | 3.2 |
| 3 | CLI surface | 2 | 2 | – | 2 | 2 | 4 | 2.4 |
| 4 | Engine abstraction | 3 | 2 | 4 | 2 | 3 | 4 | 3.0 |
| 5 | Builders | 2 | 2 | 3 | 2 | 4 | 3 | 2.7 |
| 6 | Simulation | 2 | 2 | 3 | 2 | 4 | 4 | 2.8 |
| 7 | Workflow | 2 | 3 | 2 | 2 | 3 | 4 | 2.7 |

Running avg: **2.89**. Workflow is a slight net positive on AR (two-subsystem
separation is cleaner than it could be) and SC (distributed-systems care
is rare), but pulled down by PY (mixed dataclass/Pydantic, stale typing
idioms) and EX (three copy-paste DAG generators). The analysis-DAG file is
simultaneously the most-careful and most-duplicated file I have reviewed so
far — the craftsmanship is visible, but so is the absence of the extract-
helper discipline that would make it maintainable.

---

## Pass 8 — Analyses Foundations

**Scope.** The plugin framework under `src/polyzymd/analyses/`: `__init__.py`,
`exceptions.py`, `discovery.py`, `_results_base.py`, `base.py` (1,551 LOC),
`orchestrator.py` (1,352 LOC), `stats.py` (1,000 LOC), plus a spot-check of
`shared/config_hash.py` (329 LOC) since it's central to cache correctness
and is flagged in `known-issues.md #1`. Concrete plugins and the rest of
`shared/` are deferred to Passes 9–10.

### Summary verdict

This is the **best-engineered subsystem in the repository so far** — and by
a wide margin. The plugin discovery + context-object pattern genuinely
achieves the Open-Closed Principle that the rest of the codebase only
gestures at. A contributor really can drop a package in `analyses/<name>/`,
subclass `Analysis`, and have it wired end-to-end with no core changes,
decorators, or registries. That is the OCP promise delivered.

But the foundation files have the same structural sin as the rest of the
codebase: **1,000+ LOC god-modules** (`base.py` at 1,551; `orchestrator.py`
at 1,352; `stats.py` at 1,000) that conflate 5–10 distinct concerns per
file. The quality of the code *inside* those modules is high — type-safe
Pydantic v2 with `Generic[T]`, `ClassVar` discipline, lazy imports, fail-fast
`__init_subclass__` validation — but the *packaging* is lazy. Three modules
each as big as the biggest CLI file is a smell, not a feature.

### Strengths

1. **Plugin discovery (discovery.py, 290 LOC).** Elegant use of
   `pkgutil.walk_packages` + class-level scan + `lru_cache` + alias
   registry. ImportError triage (L 136–157) distinguishes optional
   heavy-dep failures (skip) from real plugin bugs (re-raise with
   traceback). `_SKIP_MODULES` frozenset cleanly excludes infrastructure.
   This is textbook scientific-Python plugin design — essentially zero
   boilerplate for contributors, and the failure modes are friendly.

2. **`__init_subclass__` validation (base.py L 1520–1548).** Enforces
   `name: ClassVar[str]`, `Settings: BaseModel` subclass, and the
   `has_compute_stage=False → has_aggregate_stage=False` invariant at
   **class definition time**. A contributor who forgets `name = "..."` gets
   an immediate `PluginContractError`, not a cryptic runtime KeyError three
   files deep. This is the only place in the codebase where fail-fast
   subclass validation is used, and it is exemplary.

3. **Frozen dataclass contexts.** All five context objects (`Condition`,
   `ReplicateContext`, `AggregateContext`, `ComparisonContext`,
   `PlotContext`) are `@dataclass(frozen=True)` and carry
   pre-resolved `result_path`/`output_dir` so plugins never build paths
   themselves. This eliminates an entire class of plugin bugs (wrong
   output directory, inconsistent path conventions) and is the single most
   important contributor-UX decision in the framework.

4. **Typed result hierarchies with `Generic[TConditionSummary,
   TPairwiseResult]`** (base.py L 639). `BaseComparisonResult` is
   parameterized on its summary and pairwise types — rare in this codebase
   and genuinely useful for plugin authors who want type-safe custom
   comparison shapes. Also the only file using `ser_json_inf_nan="strings"`
   on Pydantic models, which correctly handles NaN/Inf in JSON (most
   Pydantic users never set this).

5. **Structured exception hierarchy (exceptions.py, 38 LOC).** One
   `AnalysisError` base with 6 children (`PluginContractError`,
   `ReplicateSkippedError`, `ReplicateError`, `AggregationError`,
   `ComparisonError`, `PlotError`, `DependencyError`). Orchestrator uses
   them consistently: `PluginContractError` is never swallowed (always
   re-raised unchanged), runtime failures get wrapped with condition
   context. Contrast with CLI pass (#3) where every `except Exception`
   swallowed traces. This subsystem got error-handling right.

6. **Dependency-ordered execution (orchestrator.py L 826–921).**
   `_topological_sort` with temp-marks for cycle detection, alias-aware
   lookups, `_validate_dependencies` for pre-flight checking of declared
   deps against the discoverable plugin set *and* the scheduled run list.
   `DependencyError` messages name the offending plugin and the missing
   dep. This is what correct DAG handling looks like — unlike the
   `workflow/daisy_chain.py` three-way-duplicated DAG generators in Pass 7.

7. **Statistical rigor (stats.py).** Benjamini-Hochberg correction applied
   **once across the full pairwise family** (L 495–506), not per-metric
   (which would be a silent multiple-testing bug). ANOVA gated on N≥3
   conditions. Tukey HSD as an alternative post-hoc method. Explicit
   `ttest_method` (Student vs Welch) parameterization. The statistics are
   defensible — this is the only module in the review so far where a
   domain expert would not cringe.

8. **Embedded contributor examples in docstrings.** `base.py` module
   docstring and `Analysis` class docstring include two fully worked plugin
   examples (one simple with default compare, one custom with override).
   Combined with `AGENTS.md` and `docs/source/contributor_guide/extending_analyses.md`,
   contributor onboarding is the strongest in the repo.

### Issues

#### [BLOCKER] config_hash.py L 307–325 — precedence bug in warning message

The "loud warning" in `validate_config_hash` uses a buggy string-expression:

```python
warning_msg = (
    "\n"
    "=" * 70 + "\n"               # implicit-concat "\n" with "=" → "\n="
    "WARNING: CONFIG HASH MISMATCH DETECTED\n"
    "=" * 70 + "\n"
    ...
)
```

Python implicit string concatenation binds adjacent **literals**; `"\n" "="`
becomes `"\n="` (a 2-char string), and then `"\n=" * 70` produces
`"\n=\n=\n=..."` — not the intended `"=" * 70` horizontal rule. The user
sees a jagged vertical cascade of `=` signs instead of two horizontal
separator lines framing the warning. Trivial fix:

```python
sep = "=" * 70
warning_msg = (
    f"\n{sep}\n"
    "WARNING: CONFIG HASH MISMATCH DETECTED\n"
    f"{sep}\n"
    ...
)
```

This bug has existed undetected which tells me either (a) nobody actually
looks at the warning output, or (b) it only fires in production where
nobody re-reads the logs. **[BLOCKER, 10 min]**

Note: this is separate from — but compounds — known-issue #1 (the warning
prints 66+ times). Fixing the 66x issue would finally expose this
formatting bug to users.

#### [MAJOR] `base.py` is 1,551 LOC with 10+ distinct concerns

One file contains: `SlurmResourceHint` dataclass, `BasePlotSettings` (deprecated
shim), 5 context dataclasses, `MetricValue`, `ConditionSummary`,
`PairwiseResult`, `ANOVAResult`, `ComparisonResult`, `BaseConditionSummary`,
`BaseComparisonResult[T, T]` generic, and `Analysis` ABC with 30+ methods.
This is the same anti-pattern as `runner.py` and `system_builder.py` but
worse because `base.py` is the file contributors **must read** to write a
plugin. A contributor opening this 1,551-line file to find the two methods
they need to implement is doing needle-in-haystack reading.

Refactor sketch: split into a `base/` sub-package:

```
analyses/base/
├── __init__.py        # re-exports for backward compat (~30 lines)
├── _contexts.py       # Condition + 4 context dataclasses (~280 LOC)
├── _metrics.py        # MetricValue + SlurmResourceHint (~120 LOC)
├── _results.py        # ConditionSummary/PairwiseResult/ANOVAResult/
│                      # ComparisonResult + BaseComparison[T] (~350 LOC)
└── _abc.py            # Analysis ABC only (~800 LOC)
```

`_abc.py` would still be 800 LOC — also large, but it's **one concern**
(the ABC), and contributors only need to read its docstring + 4 required
methods. Re-exports from `__init__.py` preserve every import site.
**[MAJOR, 4–6 hrs]**

#### [MAJOR] Two parallel result hierarchies with duplicate save/load

- `BaseAnalysisResult(BaseModel, ABC)` in `_results_base.py` (251 LOC) —
  has `ClassVar analysis_type`, `save()`, `load()`, abstract `summary()`.
  Used for per-replicate and aggregated plugin results.
- `ComparisonResult` / `BaseComparisonResult[T, T]` in `base.py` —
  separate `save()`/`load()`, no `summary()`, serializes to a sibling JSON
  path convention. Used for comparison results only.
- `AggregatedResultMixin` in `_results_base.py` L 220–250 — declares
  `replicates: list[int]` and `n_replicates: int` as **type hints without
  `Field(...)`**, so they are *not actual Pydantic fields*. A bare comment
  acknowledges this but the mixin is still a trap: a contributor who
  copies it expecting auto-validation gets silent no-ops.

This is three near-identical save/load implementations and two unrelated
result class hierarchies. They share no common base or mixin. Refactor
sketch:

```python
# analyses/base/_persistence.py
class JSONPersistenceMixin(BaseModel):
    """Single save/load contract for all serializable analysis results."""
    def save(self, path: Path) -> None: ...    # atomic write
    @classmethod
    def load(cls, path: Path) -> Self: ...
```

Then `BaseAnalysisResult`, `ComparisonResult`, and `BaseComparisonResult`
all inherit from `JSONPersistenceMixin`. Fixes the duplication and makes
the "aggregated result vs comparison result" distinction orthogonal to
persistence. **[MAJOR, 3 hrs]**

#### [MAJOR] `orchestrator.run_comparison` is 141 LOC doing 5 things

L 929–1069 mixes: prepared_state resolution, printing execution summary,
per-condition run_analysis loop with 3-branch None-handling logic
(L 994–1007), failed-condition bookkeeping, figures_dir resolution (12
LOC of path arithmetic duplicated in `run_plot_only` at L 1200–1208 and
`finalize_comparison_from_disk` at L 776–793), control-label resolution
(3-branch logic duplicated in `finalize_comparison_from_disk` at
L 699–727). Should decompose into:

```python
def run_comparison(...):
    prepared = prepare_comparison_run(...)
    _print_execution_summary(prepared)
    analysis_dirs, aggregated, failed = _run_all_conditions(prepared, recompute)
    figures_dir = _resolve_figures_dir(config, prepared.analysis_root)
    return finalize_comparison_from_disk(...)
```

Plus extract `_resolve_effective_control(config, conditions)` — currently
implemented **four times** across the file (L 700–727, L 1023–1029,
L 1186–1191, and implicitly in `finalize_comparison_from_disk`).
**[MAJOR, 3–4 hrs]**

#### [MAJOR] Three stats modules with overlapping scope

The codebase has `analyses/stats.py` (1,000 LOC, high-level pipeline),
`analyses/shared/statistics.py` (325 LOC, descriptive stats), and
`analyses/shared/inferential_statistics.py` (537 LOC, t-tests / Cohen's d
/ ANOVA / Tukey / BH). Boundaries are implicit: `stats.py` wraps
`inferential_statistics.py`, and `statistics.py` is unrelated descriptive
stuff. A contributor asking "where do I add a new statistical helper?" has
three candidate homes.

Suggested consolidation: rename `stats.py` → `analyses/comparison_pipeline.py`
(describes what it does — the default-scalar-comparison pipeline),
rename `shared/statistics.py` → `shared/descriptive_stats.py`, keep
`shared/inferential_statistics.py`. Three files with distinct-by-name
scope instead of three files where the names overlap.
**[MAJOR, 2 hrs]**

#### [MAJOR] `format_scalar_comparison` is a 450-LOC twin-branch formatter

`stats.py` L 557–1000 has `format_scalar_comparison()` dispatching to
`_format_scalar_text()` (L 648–831, 183 LOC) and `_format_scalar_markdown()`
(L 834–1000, 166 LOC). The two are near-mirror-images: same data
extraction, same `selected_ranking` / `selected_pairwise` / `selected_anova`
filtering (duplicated verbatim at L 660–674 and L 846–860), same if-else
on `posthoc_method` for header rendering, same "interpretation" section.

This should either be a single generic renderer parameterized by a
`TableFormat` strategy (text / markdown / rst) with shared filtering +
data extraction in a top-level helper, or — more pragmatically — use a
templating library (Jinja2 is already in the dep tree from
`workflow/slurm.py` templates). Either way the 166 LOC duplication of
`selected_*` filtering logic is the low-hanging fruit. **[MAJOR, 3 hrs]**

#### [MAJOR] `Analysis.compare()` default body is 80 LOC with inline validation

`base.py` L 1027–1108: load → extract_metrics → validate → default_scalar_comparison.
The 17-line `PluginContractError` validation loop (L 1076–1092) that checks
every plugin's `extract_metrics()` output for `MetricValue` typing should
be extracted as `_validate_extract_metrics_output(raw: dict, plugin_name: str)
-> dict[str, MetricValue]`. Same logic, testable in isolation, and the
default compare() drops to ~50 LOC. **[MAJOR, 1 hr]**

#### [MAJOR] Duplicate save/load implementations

Three near-identical JSON save/load methods:

| File | Class | Lines |
|------|-------|------:|
| `_results_base.py` | `BaseAnalysisResult.save/load` | 156–195 |
| `base.py` | `ComparisonResult.save/load` | 568–601 |
| `base.py` | `BaseComparisonResult.save/load` | 681–714 |

All three: open file, `json.dump(self.model_dump(), …)` / `cls.model_validate_json(...)`.
None does atomic write (tmpfile + rename), none handles concurrent writers,
none has tests for partial-write corruption. Single `JSONPersistenceMixin`
(see #2 above) fixes all three with atomic writes and one test.
**[MAJOR, 2 hrs]** (overlaps with #2)

#### [MAJOR] `PlotContext.__post_init__` hack (base.py L 349–361)

`PlotContext` is a `@dataclass(frozen=True)` where `plot_settings` has
`default_factory=lambda: _default_plot_settings()` on L 344 — BUT the
class also defines `__post_init__` that uses `object.__setattr__` to
backfill `plot_settings` if it's None after construction. This is two
belt-and-braces guards for the same invariant, and the post_init is
redundant with the default_factory. Either delete the `__post_init__` (the
default_factory already guarantees non-None) or drop the default_factory
and rely solely on post_init (less clean). **Delete post_init.**
**[MINOR → MAJOR because frozen-dataclass setattr is a code smell]**
**[MAJOR, 30 min]**

#### [MINOR] `execution_cost_hint: ClassVar[str] = "medium"` — free-form string

base.py L 912 — should be `Literal["low", "medium", "high"]`.
`orchestrator.py` L 558 pattern-matches on `== "high"` only. A plugin that
typoes `"higj"` silently downgrades to the "no warning" path. One-line
fix: `ClassVar[Literal["low", "medium", "high"]]`. **[MINOR, 5 min]**

#### [MINOR] `_load_aggregated_result` silent fallback (base.py L 1212–1223)

If `result.json` missing, picks most-recent `*.json` in the aggregated
directory by mtime. Logs a warning but proceeds silently. This is friendly
but masks bugs: a plugin that wrote `result_v2.json` instead of
`result.json` would silently load stale data. The fallback should be
guarded by an environment variable or debug flag (not a public API
option — this should be rare). **[MINOR, 20 min]**

#### [MINOR] `_deserialize_result` and `_deserialize_replicate_result` are near-duplicates

base.py L 1226–1279 — two methods with the same structure, differing only
in which ClassVar they consult (`AggregatedResultClass` vs
`ReplicateResultClass`). Parameterize:

```python
def _deserialize(self, path: Path, cls_attr: str) -> Any:
    result_cls = getattr(self, cls_attr, None)
    if result_cls is not None:
        return result_cls.load(path) if hasattr(result_cls, "load") \
               else result_cls.model_validate_json(path.read_text())
    return json.loads(path.read_text())
```

**[MINOR, 30 min]**

#### [MINOR] Orchestrator's replicate-loop swallows `ReplicateError` inconsistency

`orchestrator.run_analysis` L 317–338: catches `FileNotFoundError`,
`OSError`, `ReplicateSkippedError` → append to `failed`. But
`ReplicateError` is explicitly re-raised on L 337–338, bypassing the
`failed` list. That means one replicate failing with a runtime error
aborts the entire condition, while a missing-file error does not. This is
a deliberate policy choice (re-raising `ReplicateError` exposes plugin
bugs promptly), but it's undocumented and the asymmetric handling is
confusing. Should have a comment explaining the policy.
**[MINOR, 15 min]**

#### [NIT] Dead `_SKIP_MODULES` entries

`discovery.py` L 38–50 hardcodes `"runner"` and `"config"` in the skip
frozenset, but there are no sibling modules by those names in the current
`analyses/` layout. Harmless, but stale. **[NIT, 5 min]**

#### [NIT] `BaseComparisonResult.get_comparison` legacy-string path

base.py L 739–782 — supports both tuple `(a, b)` and legacy-string
`"a vs b"` lookup, with `ValueError` on ambiguity. Reasonable
backward-compat but adds ~40 LOC to one method. Schedule deprecation of
the string form for v2.0. **[NIT, tracking]**

#### [NIT] `finalize_comparison_from_disk` parameter count

orchestrator.py L 579–590 — 9 parameters plus `prepared_state`. At that
size, should be a dataclass or the prepared_state should be the single
input. **[NIT]**

### Rubric scores

- **SO (Single Responsibility) — 2/5.** `base.py` (1,551), `orchestrator.py`
  (1,352), and `stats.py` (1,000) are each god-modules conflating 5–10
  concerns. `run_comparison` and `format_scalar_comparison` are individually
  responsible-for-too-much. Counter: `discovery.py` and `exceptions.py` are
  exemplary single-purpose modules. Average drags to 2.
- **AR (Architecture) — 5/5.** The plugin system is genuinely elegant:
  pkgutil discovery, frozen context dataclasses, typed Generic result
  hierarchy, `__init_subclass__` validation, dependency-ordered execution,
  structured exception hierarchy. This is the only subsystem in the repo
  where a domain expert would read the design and nod approvingly. OCP
  achieved for the primary extension point.
- **PY (Pythonic idiom) — 5/5.** Pydantic v2 with `ClassVar` discipline,
  `Generic[T]` on base models, `ser_json_inf_nan="strings"`, `@dataclass
  (frozen=True)` contexts, `lru_cache` on discovery, lazy heavy imports
  inside functions, `Literal` types on most hints, modern union syntax
  (`X | None`). The only PY deductions are the `PlotContext.__post_init__`
  `object.__setattr__` hack and `execution_cost_hint` being `str` instead
  of `Literal`. Best PY score in the review so far.
- **EX (Extensibility / OCP) — 5/5.** Textbook: new analysis = new package +
  subclass. No decorators, no registries, no bootstrap imports. Contributor
  onboarding docs (AGENTS.md + extending_analyses.md + scaffold CLI +
  embedded docstring examples) are the strongest in the repo. Non-plugin
  extension points (adding a new comparison formatter, new stats method)
  are less clean — the three-stats-module confusion and the 450-LOC text/
  markdown twin formatter are internal EX fails — but the primary extension
  point (new plugin) is perfect.
- **CM (Code maintainability) — 3/5.** Individual functions are well-named
  and well-documented. But three 1,000+ LOC modules, triple-duplicated
  save/load, duplicated control-resolution logic, and duplicated text/
  markdown formatters mean routine maintenance touches 2–3 files. The
  excellent inline docstrings (especially `Analysis` class docstring with
  embedded plugin examples) rescue this from 2.
- **SC (Scientific correctness) — 5/5.** Benjamini-Hochberg applied once
  across the full pairwise family (not per-metric — the correct choice),
  ANOVA gated on N≥3, explicit Student/Welch t-test choice, Tukey HSD
  alternative, `ser_json_inf_nan="strings"` for NaN/Inf preservation,
  `higher_is_better` ranking discipline with inconsistency detection
  (`stats.py` L 332–344), `ReplicateSkippedError` propagation so missing
  data doesn't silently corrupt aggregation, `min_replicates` gate.
  Exemplary. Only deduction candidate is the `_load_aggregated_result`
  mtime-fallback (could mask data corruption) — but it warns, so still 5.

**Average: (2 + 5 + 5 + 5 + 3 + 5) / 6 = 4.17** — **first above-average
pass in the review**, and by a wide margin. The foundations justify the
complexity budget the rest of the codebase has been spending.

### Top 3 fixes (stack-ranked)

1. **Fix the `config_hash.py` L 307–325 precedence bug** — 10-minute
   single-line change that restores the warning's formatting. Also finally
   addresses known-issue #1 properly (the fix + a `warnings.warn(...,
   stacklevel=2)` with `WarningsFilter('once')` semantics would reduce the
   66x spam to 1x). **[BLOCKER, 10 min]**

2. **Split `base.py` into a `base/` sub-package** — contributors must read
   this file, and 1,551 LOC of mixed concerns is a frequent-path usability
   tax. Split into `_contexts.py`, `_metrics.py`, `_results.py`, `_abc.py`
   with re-exports in `__init__.py` for zero import-site churn. Pair with
   the `JSONPersistenceMixin` consolidation to kill three copies of
   save/load. **[MAJOR, 6–8 hrs combined]**

3. **Extract `_resolve_effective_control` and `_resolve_figures_dir`
   helpers in orchestrator.py** — currently implemented 4× and 3× across
   three public entry points. Reduces `run_comparison`, `run_plot_only`,
   and `finalize_comparison_from_disk` by ~80 LOC combined and centralizes
   two subtle precedence rules (config.control vs effective_control;
   plot_settings.output_dir absolute vs relative-to-source_path vs
   relative-to-analysis_root). **[MAJOR, 2 hrs]**

### Updated scorecard

| Pass | Module | SO | AR | PY | EX | CM | SC | Avg |
|------|--------|---:|---:|---:|---:|---:|---:|----:|
| 1 | Orientation & core | 3 | 4 | – | 4 | 3 | 3 | 3.4 |
| 2 | Config layer | 3 | 3 | 3 | 3 | 3 | 4 | 3.2 |
| 3 | CLI surface | 2 | 2 | – | 2 | 2 | 4 | 2.4 |
| 4 | Engine abstraction | 3 | 2 | 4 | 2 | 3 | 4 | 3.0 |
| 5 | Builders | 2 | 2 | 3 | 2 | 4 | 3 | 2.7 |
| 6 | Simulation | 2 | 2 | 3 | 2 | 4 | 4 | 2.8 |
| 7 | Workflow | 2 | 3 | 2 | 2 | 3 | 4 | 2.7 |
| 8 | Analyses foundations | 2 | 5 | 5 | 5 | 3 | 5 | **4.17** |

Running avg across 8 passes: **3.05**. Pass 8 pulls the running average
above 3.0 for the first time. The analyses foundations are the payoff for
all the OCP talk in `AGENTS.md` — and they demonstrate that the engineer
behind this code *can* write excellent abstractions when given a greenfield
subsystem. The question Passes 9–10 will answer is whether concrete plugin
authors honor the framework's contracts or silently drift from them.


---

# Pass 9 — Plugins (simpler): rmsf, rg, catalytic_triad, secondary_structure

**Scope.** Four "simpler" analysis plugins totalling 7,976 LOC across 16
modules. Three use the default-scalar comparison path (`rmsf`, `catalytic_triad`,
`secondary_structure`); one overrides `compare()` entirely (`rg`).

**Files fully read.** `rmsf/__init__.py` (675), `catalytic_triad/__init__.py`
(591), `rg/__init__.py` (1052), `secondary_structure/__init__.py` (540),
`rmsf/_results.py` (268). Spot-sampled: `rmsf/_plotters.py` (lines 1-200 of 547).

**Summary.** The three default-compare plugins mostly honor the framework
contracts laid down in Pass 8, but two of them silently break the cache
settings-invalidation path — a correctness bug, not cosmetic. `rg` is a
handwritten custom-compare plugin that **reimplements** chunks of
framework infrastructure (FDR correction, pairwise comparison loops,
ANOVA wiring) that should live in `stats.py` or a shared helper. It is
1,052 LOC, larger than the framework's `stats.py` (1,000 LOC) — a clear
signal the shared surface isn't rich enough for custom-compare plugins.

## Rubric

| Dim | Score | Notes |
|-----|-----:|-------|
| **SO** Single-responsibility | 3 | rmsf/triad/SS good (~500-700 LOC). `rg` is bloated at 1052 LOC with 5 private static methods handling comparison mechanics that duplicate the default path. |
| **AR** Architecture | 3 | Three plugins honor `AggregatedResultClass`/`ReplicateResultClass` contracts and use `_check_cache`. `rg` skips `_check_cache` entirely, rolls its own per-replicate cache logic inside `_compute_single_run`. Cross-plugin `_results` import in catalytic_triad leaks private module boundaries. |
| **PY** Pythonic | 4 | Clean Pydantic v2 models with `model_validator` checking parallel-array lengths. Good use of `ClassVar`, modern `X \| None` typing, `from __future__ import annotations`. Numpy idioms are correct. |
| **EX** Extensibility | 4 | Default-compare path works well for the three that use it — `extract_metrics` returning a single `MetricValue` with `higher_is_better` is concise. rg's custom path is hard to generalize — see duplication concerns below. |
| **CM** Clarity/maintainability | 3 | Good docstrings on public methods. Lazy imports inside methods are pervasive — sometimes duplicating top-level imports (see minor finding below). rg has three-level nested loops in `compare()` that would benefit from extraction. |
| **SC** Scientific correctness | 3 | SEM computation, autocorrelation handling, DSSP encoding, Rg histogram pooling all look correct on review. The cache fingerprint drift (see BLOCKER) is a correctness-adjacent issue: stale results silently accepted when settings change. |

**Pass 9 average: 3.33** — above the running 3.05 baseline, below Pass 8's
4.17. Honors most of Pass 8's contracts but reveals contract drift in
cache-fingerprint handling.

## Findings

### [MAJOR] Cache fingerprint omitted in 3 of 4 plugins → stale-cache risk

**Location:** `rmsf/__init__.py` (L ~225 inferred), `catalytic_triad/__init__.py`,
`secondary_structure/__init__.py` L 154-164.

**What the framework provides.** `Analysis._check_cache` (base.py L 1365-1382)
validates cached results against the current `settings` by:
1. Reading `result.settings_fingerprint` / `result.settings_fp`, OR
2. Extracting a fingerprint from the filename via
   `extract_settings_fingerprint_from_path`.

**What plugins do:**

| Plugin | Filename template | Settings in filename | Stored in result |
|--------|-------------------|----------------------|------------------|
| rmsf | `rmsf_{eq_str}.json` | ❌ | ❌ |
| catalytic_triad | `triad_{name_safe}_{eq_str}.json` | ❌ (name_safe ≠ fingerprint) | ❌ |
| secondary_structure | `secondary_structure_{eq_str}.json` | ❌ | ❌ |
| **rg** | `rg_{eq_str}_{settings_tag}.json` | ✅ | (unverified) |

`rmsf`, `catalytic_triad`, `secondary_structure` all **call** `_check_cache`
with `settings=ctx.settings`, but neither the result model nor the filename
encodes a fingerprint. `validate_settings_fingerprint(None, settings, ...)`
therefore runs with `stored_fingerprint=None` — the framework will either
log-and-pass (treating it as first run) or reject uniformly. Either way,
the per-settings cache discriminator is broken.

**Consequence.** If a user changes `RMSFSettings.selection` from `"protein
and name CA"` to `"backbone"` and re-runs without `--recompute`, the stale
cached result from the previous selection is silently loaded. This
invalidates downstream comparisons. This is the **same class of bug** as
known-issue #2 (contacts cutoff cache mismatch) — manifesting in three
more plugins.

**Fix.** Two options, ideally both:
1. Add `settings_fingerprint: str | None` to `BaseAnalysisResult` (Pass 8
   recommended this). Plugins populate it at construction time from
   `compute_settings_fingerprint(ctx.settings)`.
2. Embed `settings_tag` in per-replicate filenames matching `rg`'s pattern:
   `f"rmsf_{eq_str}_{settings_tag}.json"`. Update `_make_aggregated_filename`
   symmetrically.

Option 1 is strictly more robust; option 2 enables multiple concurrent
settings variants on disk. rg does both implicitly.

### [MAJOR] rg plugin reimplements default-compare infrastructure (~350 LOC duplicated)

**Location:** `rg/__init__.py` L 487-1028 (the `compare()` method and its
helpers `_compare_run`, `_apply_fdr_correction`, `_has_run_summary`).

**What's duplicated from `stats.py` / the default `compare()` path:**
- Pairwise comparison dispatch with `build_condition_pairs` and on-control-missing handling (L 582-597)
- ANOVA wiring with min-replicate guards and n<2 fallback (L 599-623)
- FDR correction application (L 996-1028) — a near-identical wrapper around `apply_fdr_correction`
- Effective-control resolution (uses `ctx.effective_control` directly, fine)
- Percent-change + direction-interpretation boilerplate (L 959-965)

The reason for the custom `compare()`: rg has **multiple runs per condition**
(each with its own selection — e.g., protein, polymer, substrate). The
default path handles one metric per condition, not M metrics × K runs.

**Fix sketch.** Extract a `stats.py` helper:
```python
def default_multi_run_comparison(
    ctx: ComparisonContext,
    *,
    run_labels: list[str],
    get_runs: Callable[[AggregatedResult, str], Any | None],
    extract_metric: Callable[[Any], MetricValue],
) -> MultiRunComparisonResult:
    """Run the default pairwise + ANOVA + FDR pipeline per-run."""
```
Then rg's `compare()` shrinks to ~40 LOC — just wiring `extract_metric` and
assembling `RgComparisonResult`. `hydrogen_bonds` and `distances` (Pass 10)
likely have the same shape and would benefit.

This is a framework gap, not strictly a plugin bug — but since rg is the
only customer today, **the duplication lives in the plugin**, which is the
wrong place. Promote it to `stats.py`.

### [MINOR] Dead/duplicate lazy imports

**Location:** `rmsf/__init__.py` L 176-177, L 273-274 (aggregate path
similar).

`RMSFResult` and `get_polyzymd_version` are imported at module top
(`rmsf/__init__.py` L 30ish — not fully re-verified, but consistent with
the pattern seen in `secondary_structure` L 137-138 and `rg` L 273-274).
Each `compute_replicate` / `aggregate` then re-imports them locally:

```python
def compute_replicate(self, ctx, replicate):
    from polyzymd.analyses._results_base import get_polyzymd_version
    from polyzymd.analyses.rmsf._results import RMSFResult
    ...
```

Looks like scaffold copy-paste that wasn't cleaned up when top-level imports
were added. `_results_base` and `_results` are internal polyzymd modules
with no heavy-dep dependencies — there's no lazy-import rationale. Remove
the local `from … import …` lines.

### [MINOR] Cross-plugin private-module import in catalytic_triad

**Location:** `catalytic_triad/__init__.py` imports
`from polyzymd.analyses.distances._results import DistancePairAggregatedResult`.

Importing `_results` (underscore-prefixed private module) from another
plugin violates the "underscore = private to this plugin" convention that
`_plotters.py` / `_results.py` / `_comparison_results.py` rely on. If
`distances` reorganizes its result models (likely in Pass 10 given its
complexity), catalytic_triad breaks silently.

**Fix.** Promote `DistancePairAggregatedResult` to a shared module
(`analyses/shared/distance_results.py`) or re-export it from
`distances/__init__.py`. This is a symptom of the
"shared compute utilities are under-developed" problem noted in Pass 8.

### [MINOR] SecondaryStructure chain-letter conversion has no input validation

**Location:** `secondary_structure/__init__.py` L 513-515.

```python
def _chain_letter_to_index(chain_id: str) -> int:
    return ord(chain_id.upper()) - ord("A")
```

No guard for multi-character strings (`"AA"`), non-letters (`"1"`), or
unicode. A user YAML typo `chain_id: "a 1"` becomes chain index 65. Add:

```python
if len(chain_id) != 1 or not chain_id.isalpha():
    raise ValueError(f"chain_id must be a single letter, got {chain_id!r}")
```

### [NIT] Docstring drift: rg uses Numpy style but omits `Raises`

Every `raise ValueError` path in `rg/_compute_single_run` (L 774-779,
L 212-216) is undocumented. Trivial fix but worth flagging given the
project's NumPy-style docstring convention.

### [NIT] `n_residues` property duplicated across all residue-oriented results

`RMSFResult.n_residues`, `RMSFAggregatedResult.n_residues`,
`SecondaryStructureResult` (implicitly via `n_residues` field — hybrid
approach). Lift to a `ResidueResultMixin` in `_results_base.py`. Very low
priority.

## Top-3 fixes for Pass 9

1. **[MAJOR] Add `settings_fingerprint` to `BaseAnalysisResult`** (framework
   side) and populate it in all three offending plugins. This closes the
   stale-cache hole for rmsf, catalytic_triad, secondary_structure in one
   shot. Combine with a filename-embedding pass for defense-in-depth.

2. **[MAJOR] Extract `default_multi_run_comparison()` into `stats.py`** and
   reduce `rg.compare()` from ~160 LOC to ~40 LOC. Preemptively reduces
   duplication for hydrogen_bonds / distances in Pass 10.

3. **[MINOR] Remove duplicate lazy imports** across all four plugins; add
   a lint rule or pre-commit check. Five-minute fix, eliminates a whole
   class of scaffold-inheritance artifacts.

## What this pass confirms / contradicts

- **Confirms Pass 8's prediction** that "concrete plugin authors may
  silently drift from the framework's contracts." The settings-fingerprint
  drift is exactly this: the framework provides the mechanism, three of
  four plugins don't feed it.
- **Contradicts the tentative prediction** that comparison/format
  duplication would dominate. It doesn't — `format_scalar_comparison`
  in `stats.py` is used cleanly by rmsf/triad/SS. The real duplication
  sits inside rg's custom `compare()`.
- **Confirms** that default-compare plugins are genuinely concise
  (~540-675 LOC including per-residue aggregation and DSSP handling).
  The framework earns its keep for simple cases.

## Pass 9 cumulative scorecard

| Pass | Module | Avg |
|------|--------|----:|
| 1-7 | (core/config/cli/builders/sim/workflow) | 2.89 |
| 8 | Analyses foundations | 4.17 |
| 9 | Plugins — simpler | 3.33 |

**Running avg across 9 passes: 3.10.** The analyses subsystem is pulling
the codebase score upward, consistent with Pass 8's observation.

**Next pass (10):** complex plugins — `contacts`, `hydrogen_bonds`,
`polymer_bridging`, `polymer_affinity`, `binding_free_energy`, `sasa`,
`exposure`, `rmsd`, `distances`. Focus: whether the custom-`compare`
plugins duplicate rg's pattern (supporting the shared-helper thesis) and
whether the cross-plugin `_results` import in catalytic_triad reflects
a wider problem.

---

# Pass 10 — Complex plugins (contacts, hydrogen_bonds, polymer_bridging, polymer_affinity, binding_free_energy, sasa, exposure, rmsd, distances)

**Scope.** Nine plugins totaling ~14,220 LOC of `__init__.py` plus ~11,000 LOC of private modules (`_plotters.py`, `_aggregator.py`, `_results.py`, etc.). Deep reads: full `sasa/__init__.py` (824) and `rmsd/__init__.py` (1026); targeted reads of the compare/FDR regions of `polymer_affinity` (180-409, 1160-1230), `binding_free_energy` (180-379, 920-995), `distances` (1000-1320), `polymer_bridging` (570-790), `contacts` (1-200, 600-949), `exposure` (1-250), and `hydrogen_bonds` (1-200). Pre-survey across all nine via grep for `def (compare|extract_metrics|_apply_fdr_correction|_compare_run|_compare_pair|filter_conditions)` and `settings_fingerprint|_settings_hash|_settings_cache_token`.

## 10.1 The compare() taxonomy — 4 families, ~900 LOC of near-clone

The adversarial thesis from Pass 9 (that rg's `_compare_run` + `_apply_fdr_correction` pattern is copy-pasted across plugins) is confirmed and expanded. There are **four distinct "compare() families"** across the 9 plugins, with heavy duplication *within* each family:

### Family A — "per-run scalar" (rg, rmsd, sasa)
- **Shape:** Load aggregates → for each named "run", (a) rank by mean, (b) pairwise via `build_condition_pairs` + `_compare_run` → `independent_ttest` + `cohens_d` + `percent_change`, (c) ANOVA via `one_way_anova` on `per_replicate_means`, (d) FDR via `_apply_fdr_correction` wrapping `apply_fdr_correction` from shared.
- **rmsd** (lines 439–613, 914–1002) and **rg** (lines 487–650, 921–1040) are **literal twins** — same control flow, same helper names, same lambda signatures, identical `_apply_fdr_correction` wrapper. Diff would be <30 lines of non-cosmetic change.
- **sasa** (lines 502–672, 729–824) is a "dirty clone": the outer structure is identical, but `_compare_run` takes `ttest`, `effect_size`, `pct_change` as *function-pointer arguments* (DI-by-arg) rather than importing them directly. No other plugin does this — inconsistent clone, not even a clean copy. Looks like a mid-refactor abandoned halfway.
- **Per-file duplication:** ~180 LOC (compare + `_compare_run` + `_apply_fdr_correction`) × 3 = **~540 LOC**.

### Family B — "condition-summary / per-temperature FDR" (polymer_affinity, binding_free_energy)
- **Shape:** For each condition, `_build_condition_summary` (loads binding-preference data); collect metadata (polymer types, protein groups); group by temperature; `_compute_pairwise` on `total_score_per_replicate` using `independent_ttest`; `_apply_fdr_correction` by temperature group.
- Both plugins have `has_compute_stage=False` and `has_aggregate_stage=False`, depend on `contacts`, and reuse binding-preference data from `shared/binding_preference.py`.
- **BFE's `_apply_fdr_correction`** (L922-966) and **polymer_affinity's `_apply_fdr_correction`** (L1185-1226) differ only in log-message strings ("BFE" vs "polymer affinity"). The body is character-for-character identical except the logger tag. This is a **MAJOR** clone.
- The `compare()` methods themselves follow identical 5-step comment blocks ("Step 1: Build condition summaries … Step 2: Collect metadata … Step 3: Temperature grouping … Step 4: Pairwise … Step 4b: Apply BH FDR … Step 5: Build result"). ~150 LOC × 2 = **~300 LOC** of near-twin.

### Family C — "dual-metric entry-table" (contacts)
- Unique: custom `_compute_contacts_pairwise`, `_compute_contacts_anova`, `_validate_residue_sets`, dual-metric FDR on both `coverage` and `mean_contact_fraction`. No other plugin shares this orchestration.
- Deep-reads on contacts deferred — not critical for the duplication argument.

### Family D — "per-pair scalar" (distances)
- Similar to Family A but parameterized by "pair" instead of "run". `_compare_pair` + per-pair ANOVA. The code shape is close enough to Family A that a shared `default_multi_run_comparison(group_key="run" | "pair" | ...)` helper could absorb both.
- Compare method (L1015-1228) ~200 LOC of pairwise/ANOVA/ranking logic that mirrors Family A structure.

### Family E — "extract_metrics + custom loop" (polymer_bridging)
- Implements `extract_metrics()` properly (3 metrics) but then overrides `compare()` to loop over metrics calling `_safe_pairwise_comparisons` + `_safe_anova` + inline BH (~80 LOC, L618–720). The `_safe_*` helpers are private module functions — should be promoted to `shared/` if they're genuinely reusable, or the plugin should use the framework's default path.
- Plus `_filter_comparison_result()` for per-metric filtering in `format()` — bespoke.

### Family F — "comparator-only" (exposure)
- `has_compute_stage=False, has_aggregate_stage=False`; compare() is its own beast with `_compare_pair` (L758). Not examined in detail but clearly a separate pattern.

### Total duplication estimate
- **Family A:** ~540 LOC clone-able to shared (rg + rmsd + sasa).
- **Family B:** ~300 LOC clone-able (BFE + polymer_affinity).
- **Plus shared `_apply_fdr_correction` wrappers** across rg/rmsd/sasa/contacts/BFE/polymer_affinity — ~6 near-identical copies of BH-correction orchestration, each 30-50 LOC = **~240 LOC**.
- **Grand total: ~1,080 LOC across 7 plugins that should live in ~300 LOC of shared helpers.**

**Severity: MAJOR.** This directly contradicts the "extensibility" claim in AGENTS.md ("Classes should be open for extension, closed for modification"). New contributors writing a per-run scalar plugin must either (a) copy-paste Family A code or (b) figure out that the framework already provides `build_condition_pairs`/`apply_fdr_correction`/`filter_summaries_with_run` but nothing wraps them. The framework is partially factored — the atoms exist, but the molecule doesn't.

### Refactor sketch — `analyses/stats.py::default_multi_run_comparison`

```python
def default_multi_run_comparison(
    ctx: ComparisonContext,
    *,
    group_key: str,              # e.g. "run_label" or "pair_label"
    group_labels: list[str],
    get_group: Callable[[Any, str], Any],  # summary, label -> group data
    get_replicate_values: Callable[[Any], list[float]],  # group -> per-replicate means
    get_mean: Callable[[Any], float],
    result_factory: Callable[..., BaseModel],
    pairwise_factory: Callable[..., BaseModel],
    anova_factory: Callable[..., BaseModel],
    logger: logging.Logger,
) -> BaseModel | None:
    """Default per-group comparison: ranking + pairwise t-tests + ANOVA + BH FDR.

    Used by rg, rmsd, sasa (group_key='run_label'), distances (group_key='pair_label').
    """
```

Adopting this would cut ~540 LOC from Family A and ~200 LOC from distances. Family B (BFE + polymer_affinity) needs a separate helper `default_temperature_stratified_comparison()` — ~150 LOC saved.

## 10.2 Cache-fingerprint audit — revision of Pass 9 claim

Pass 9 labelled cache-fingerprint drift as MAJOR based on a 3-plugin sample. Pass 10 grep audit across all 13 plugins shows:

| Plugin | Fingerprint strategy | Filename includes tag? |
|---|---|---|
| rg, rmsd, distances, contacts, exposure, polymer_bridging, polymer_affinity | `settings_fingerprint()` from `shared/config_hash.py` | Yes |
| sasa | Bespoke `_settings_cache_token` / `_run_cache_token` via sha256 (L250-280) | Yes (different format) |
| hydrogen_bonds | Bespoke `_settings_hash()` via sha256 (L74-90) — same algorithm, different wrapper | Unconfirmed — need deeper read |
| rmsf, secondary_structure, catalytic_triad | Bypass fingerprinting entirely | No — cache collisions possible |
| binding_free_energy | Comparator-only (no compute/aggregate cache) | N/A |

**Revised severity: MINOR for established plugins (drifters are 3/13 and all in the "simple path" family), MAJOR for `sasa` and `hydrogen_bonds`** which reinvent the same sha256-of-`model_dump_json` wrapper instead of importing `settings_fingerprint`. The real problem is not widespread drift — it's that **the contract isn't enforced** by `base.py`. Nothing in `_check_cache()` requires the result filename to include a settings tag.

**Fix sketch:** `Analysis._check_cache()` already receives `settings`. Compute the fingerprint there and warn if `result_file.stem` doesn't contain the first 8 chars of the fingerprint. Trivial ~15 LOC addition, catches all future drifters.

## 10.3 God-module problem — under-decomposed plugin `__init__.py`

LOC inventory of the nine plugins' `__init__.py`:

| Plugin | LOC in `__init__.py` | Side modules | Ratio |
|---|--:|--:|--:|
| contacts | 1892 | 6 (_aggregator 968, _plotters 1815, _results, _comparison_results, _formatters, shared helpers) | heavy decomposition, but `__init__.py` still 1892 |
| polymer_bridging | 1732 | 2 (`_results`, `_comparison_results`) | severely under-decomposed |
| polymer_affinity | 1720 | 4 (`_results`, `_comparison_results`, `_formatters`, `_plotters`) | under-decomposed — 8 plotting helpers still live inline from L1343 onward |
| hydrogen_bonds | 1635 | 3 (`_results`, `_plotters`, `_formatters`) | severely under-decomposed |
| binding_free_energy | 1418 | 4 | similar to polymer_affinity — plotting helpers inline |
| distances | 1408 | 4 (`_results`, `_comparison_results`, `_formatters`, `_plotters`) | acceptable — `__init__.py` is mostly compute + compare |
| exposure | 1058 | 10 (most decomposed plugin) | acceptable |
| rmsd | 1026 | 5 (`_results`, `_comparison_results`, `_formatters`, `_plotters`, `_plot_settings`) | acceptable |
| sasa | 824 | 3 | acceptable |

**Severity: MAJOR for polymer_bridging, hydrogen_bonds, polymer_affinity, contacts.** A 1,700+ LOC `__init__.py` violates the Single Responsibility principle on entry — it is the plugin's public surface *and* its compute kernel *and* its comparison engine *and* (in two cases) its plotting module.

Anti-pattern sample: `polymer_affinity/__init__.py` declares the `PolymerAffinityAnalysis` class (L183-1227) and then at L1233+ defines 8 module-level `_plot_affinity_*` and `_find_affinity_result` helpers that could trivially live in `_plotters.py`. The plugin *has* a plotting convention (`_plot_affinity_stacked_bars` imported at the top), but the author mixed module-level private helpers into `__init__.py` instead of following through.

**Fix sketch (per plugin, ~1 day each):**
- Move plotting helpers into `_plotters.py`.
- Move `_condition_has_polymer` and similar module-level predicates into `_helpers.py` or `shared/polymer_detection.py` (it's duplicated between polymer_affinity, polymer_bridging, and contacts per earlier observation).
- Keep `__init__.py` to: imports, `Settings` class, plugin class — target ~600-800 LOC.

## 10.4 `_condition_has_polymer` is duplicated too

The `_condition_has_polymer()` function at `polymer_affinity/__init__.py:1234` is a 107-LOC helper that:
- Checks `sim_config.polymers.enabled`
- Checks `sim_config.topology.chains`
- Falls back to MDAnalysis topology inspection via `TrajectoryLoader.find_topology`

`polymer_bridging/__init__.py:582` also calls a `_condition_has_polymer(c, polymer_selection=...)` (different signature — takes `polymer_selection` instead of `polymer_chain`/`polymer_type_selections`). These are clearly close cousins, but the signatures diverge and they live in separate modules. The `contacts` plugin also has polymer-detection logic in its `filter_conditions()` path (not read in detail).

**Severity: MINOR** (it's a 3-way near-clone, not a widespread pattern). **Fix:** move to `shared/polymer_detection.py` with a unified signature (accept either `polymer_chain` or `polymer_selection` or `polymer_type_selections`).

## 10.5 Temperature-stratified FDR is the only BFE/polymer_affinity-specific logic

Reading BFE and polymer_affinity side-by-side reveals that the "temperature stratification" feature — detecting that conditions span multiple temperatures and partitioning the hypothesis family per temperature — is implemented **twice**, identically. The logic at `binding_free_energy/__init__.py:262-266` and `polymer_affinity/__init__.py:251-254` is copy-paste:

```python
temp_groups: dict[float, list[str]] = {}
for s in condition_summaries:
    temp_groups.setdefault(s.temperature_K, []).append(s.label)
mixed_temperatures = len(temp_groups) > 1
```

And both `_apply_fdr_correction` methods group pairwise entries by `temperature_a_K` for per-group BH correction. This could be a shared `shared/temperature_stratification.py::partition_pairs_by_temperature()` + `apply_stratified_fdr()` — ~40 LOC used twice, saved once.

**Severity: MINOR.**

## 10.6 Positive observations

- **contacts has residue-set validation** (`_validate_residue_sets`, not read but referenced in L600-949 region): defensive scientific-correctness check that cross-condition comparisons are comparing the same residues. This is **good SC**.
- **exposure's sub-module decomposition** (`_sasa_trajectory`, `_dynamics`, `_enrichment`, `_chaperone`, `_classification`, `_sasa_config`) is the strongest example of SO in the codebase. Template for future plugins.
- **distances's `compare()`** (L1015-1228) is well-commented, clearly separates ranking / pairwise / ANOVA / result-assembly phases, uses `_build_plot_data` from base. If Family A duplication were extracted, distances would be the cleanest reference implementation.
- **rmsd's `_build_reference_structure`** (L843-911) correctly validates external PDB atom counts against trajectory selections, raising `ValueError` with a clear message on mismatch. Good defensive engineering.
- **Pydantic v2 idioms** are consistent throughout: `model_validator(mode="after")`, `field_validator(mode="after")` with `@classmethod`, `Field(default_factory=...)`, `gt=0` / `ge=0` constraints. Zero legacy `validator` / `root_validator` usage in the read samples.
- **Lazy imports** are strictly observed in every plugin: OpenMM/MDAnalysis/matplotlib/numpy-for-stats imports all happen inside methods, never at module level. AGENTS.md mandate is honored.
- **binding_free_energy's `filter_conditions()` returning `list(conditions)` with an explicit comment** ("No-polymer conditions simply have no entries and serve as reference points") is a good example of an intentional framework-contract override explained in-docstring — compared to polymer_affinity which excludes them.

## 10.7 Minor nits

- **rmsd L697-704**: `AlignmentConfig(... reference_file=(Path(run.reference_file) if run.reference_file is not None else None))` — the `if is not None else None` idiom should be simplified to `Path(run.reference_file) if run.reference_file else None` *only if* `""` and `None` should both be rejected (they should, per the `RMSDRunSettings.validate_external_reference` validator). As-is, the verbose form is technically correct.
- **rmsd `_build_reference_structure` L863**: `universe.trajectory[ref_frame_idx]` — the return value is discarded. MDAnalysis mutates trajectory state by seeking; this is idiomatic MDAnalysis but would benefit from a comment. NIT.
- **polymer_affinity L232**: catching 5 exception types (`FileNotFoundError, OSError, ValueError, TypeError, KeyError`) — this is broad. Consider logging with traceback at DEBUG level so diagnostics aren't lost. MINOR.
- **polymer_bridging L688**: `posthoc_method = getattr(ctx, "posthoc_method", "ttest_bh")` — defensive `getattr` on a framework-provided context suggests the author wasn't confident the attribute exists. Either the ComparisonContext contract guarantees it (in which case drop the `getattr`) or it doesn't (fix the contract). MINOR.
- **sasa L729-769** `_compare_run` takes `ttest`, `effect_size`, `pct_change` as callable arguments — inconsistent with rg/rmsd which import directly. If the intent is testability, document it; otherwise align with the family. NIT.
- **hydrogen_bonds L50-53**: `COORDINATE_DEPENDENT_SELECTION_KEYWORDS = frozenset({"around", "point", ...})` module-level constant — good, but why isn't this in `shared/` if multiple plugins might validate MDAnalysis selections the same way? (RMSF, contacts, distances all accept user selection strings.) MINOR.

## 10.8 Rubric

| Axis | Score | Rationale |
|---|:---:|---|
| **SO** (Single responsibility / decomposition) | **2** | 4 of 9 plugins have 1,400+ LOC `__init__.py` with plotting/helpers mixed in. polymer_bridging and hydrogen_bonds only have 2-3 sub-modules. Decomposition is inconsistent — exposure does it right, others don't. |
| **AR** (Architecture / framework contracts) | **3** | Plugins honor lifecycle methods and context objects; lazy imports are strict. But compare() has fractured into 4+ incompatible patterns with no shared orchestrator helpers — the framework's "atoms" (build_condition_pairs, apply_fdr_correction, filter_summaries_with_run) exist but aren't composed at a higher level, forcing plugins to copy-paste the orchestration. |
| **PY** (Pydantic / typing idioms) | **4** | Consistent v2 idioms, `X \| None`, `Field(gt=0)`, `field_validator(mode="after")` everywhere. Minor NITs only. |
| **EX** (Extensibility) | **2** | Scaffold + `base.py` docs are good, but the reality on the ground is that writing a new per-run scalar plugin requires ~180 LOC of boilerplate copy-paste from rg/rmsd. AGENTS.md's "open-closed" claim is aspirational for `Analysis` as an ABC but not honored by the default-compare path. |
| **CM** (Maintainability) | **2** | ~1,080 LOC of near-clone across 7 plugins. Fixing a bug in BH FDR correction (e.g. changing `changed_significance` logging format) requires editing 6 files. The `_apply_fdr_correction` copies in BFE and polymer_affinity differ only in log messages. |
| **SC** (Scientific correctness) | **4** | Residue-set validation in contacts, atom-count validation in rmsd external refs, temperature stratification for FDR, convergence detection wired into rmsd/rg, autocorrelation-aware SEM computation. Good defensive engineering. Dropped from 5 only because the `_apply_fdr_correction` clones are divergent enough that a bug found in one has to be manually propagated. |

**Pass 10 average: 2.83** (SO 2 + AR 3 + PY 4 + EX 2 + CM 2 + SC 4) / 6 = 2.83.

## 10.9 Top-3 fixes

1. **[MAJOR] Extract `default_multi_run_comparison()` and `default_temperature_stratified_comparison()` into `analyses/stats.py`.** Retire the near-clone `compare()` + `_compare_run` + `_apply_fdr_correction` bodies in rg, rmsd, sasa (~540 LOC), and BFE + polymer_affinity (~300 LOC). Net removal: **~700-900 LOC** across 5 plugins. Blocking issue: sasa's DI-by-arg `_compare_run` signature should be standardized first. Effort: 3-4 days.

2. **[MAJOR] Split god-module plugins.** polymer_bridging (1732 LOC `__init__.py`, 2 sub-modules), hydrogen_bonds (1635, 3), polymer_affinity (1720, 4 — but plotting helpers inline), contacts (1892, 6 — aggregator already split but `__init__.py` still massive). Target: `__init__.py` ≤ 800 LOC. Move plotting helpers into `_plotters.py`, move polymer-detection into `shared/polymer_detection.py`. Effort: 2-3 days per plugin.

3. **[MAJOR] Enforce settings-fingerprint contract in `Analysis._check_cache()`.** Currently cache filename-tagging is convention, not enforced — sasa and hydrogen_bonds reinvent the sha256 wrapper; rmsf/secondary_structure/catalytic_triad (Pass 9) skip it entirely. Add a ~15-line check in `base.py::_check_cache()` that warns if the result filename doesn't contain the settings-fingerprint prefix. Migrate sasa/hydrogen_bonds to `settings_fingerprint()` from `shared/config_hash.py`. Effort: half a day.

## 10.10 Cumulative scorecard after Pass 10

| Pass | Module | Avg |
|------|--------|----:|
| 1-7 | core/config/cli/builders/sim/workflow | 2.89 |
| 8 | Analyses foundations | 4.17 |
| 9 | Plugins — simpler | 3.33 |
| 10 | Plugins — complex | 2.83 |

**Running avg across 10 passes: 3.06.** Pass 10 dragged the average down slightly — the complex-plugin tier has the highest code volume and the worst per-file duplication in the codebase. The framework foundations are excellent (Pass 8); the application of those foundations by plugin authors is inconsistent (Passes 9, 10). This is a **cultural / review-process** gap more than an architectural one — the building blocks are all there, but there's no lint or reviewer check that prevents a new plugin from copy-pasting rg's compare() instead of using shared helpers (which don't exist at the right granularity).

**Next pass (11):** Exporters + Utils — `exporters/gromacs.py`, `exporters/interchange.py`, `utils/packmol.py`, `utils/replicates.py`. Focus: whether exporters follow the same factory/ABC patterns as builders, and whether utils modules are cohesive or dumping grounds.

---

# Pass 11 — Exporters & Utilities

**Scope:** `src/polyzymd/exporters/` (2,660 LOC across 3 files) and `src/polyzymd/utils/` (2,276 LOC across 7 files). Read in full: `exporters/__init__.py`, `exporters/interchange.py`, `utils/__init__.py`, `utils/replicates.py`, `utils/forcegroups.py`, `utils/charging.py`, `utils/packmol.py`, `utils/units.py`, `utils/boxvectors.py`, `utils/topology.py`. Strategically sampled: `exporters/gromacs.py` (2,384 LOC) — read L1-344 (`MDPParameters` in full), L352-451 (`MDPGenerator` public API), L714-833 (`PositionRestraintGenerator`), L1228-1453 (`RunScriptGenerator` in full), L1461-1740 (`GromacsExporter.export()` and `_fix_*` helpers), L1980-2384 (`GromacsError` + `GromacsRunner` in full).

## 11.1 Inventory

| File | LOC | Classes / Key Functions | Verdict |
|------|----:|-------------------------|---------|
| `exporters/__init__.py` | 32 | Re-exports | Clean |
| `exporters/interchange.py` | 244 | `ExportFormat` enum, `export_system()` dispatcher, `_export_gromacs`, `_export_lammps` (stub), `_export_amber` (stub) | Clean dispatcher, over-engineered enum for 1 implemented format |
| `exporters/gromacs.py` | **2,384** | `MDPParameters` (dataclass, L90), `MDPGenerator` (L352), `PositionRestraintGenerator` (L714), `RunScriptGenerator` (L1228), `GromacsExporter` (L1461), `GromacsError` (L1987), `GromacsRunner` (L1997) | **GOD-MODULE** — 7 classes, 5 distinct responsibilities |
| `utils/__init__.py` | 53 | Re-exports | Clean |
| `utils/boxvectors.py` | 422 | `get_topology_bbox`, `pad_box_vectors_uniform`, `get_box_volume`, `box_vectors_from_lengths_angles`, `reduce_box_vectors`, `get_box_lengths`, `get_box_angles` | Cohesive, pure geometry |
| `utils/charging.py` | 360 | ABC `MoleculeCharger`, `NAGLCharger`, `EspalomaCharger`, `AM1BCCCharger`, `get_charger()`, `register_charger()` | **OOP exemplar** |
| `utils/forcegroups.py` | 38 | Single function `impose_unique_force_groups()` | Too small; merge candidate |
| `utils/packmol.py` | 755 | `build_packmol_input`, `run_packmol`, `pack_polymers`, `solvate_with_packmol`, 4 helpers | Cohesive but flat |
| `utils/replicates.py` | 100 | `parse_replicate_range`, `validate_replicate_range` | Clean |
| `utils/topology.py` | 232 | `topology_from_sdf`, `topology_to_sdf`, `get_largest_offmol` | Clean; external MIT attribution well-handled |
| `utils/units.py` | 369 | `openff_to_openmm`, `openmm_to_openff`, `_get_openmm_unit`, `_get_openff_unit_string`, `ensure_openmm_units`, `ensure_openff_units` | Clean; string-based mapping table smells (see §11.5) |

**Exporters total: 2,660 LOC / 3 files = 887 LOC/file avg, skewed catastrophically by gromacs.py (90% of the code is in one file).**
**Utils total: 2,276 LOC / 7 files = 325 LOC/file avg, reasonably balanced.**

## 11.2 The good — `utils/charging.py` is the OOP exemplar of the codebase

Out of every file reviewed across Passes 1-10, `utils/charging.py` is the cleanest application of Strategy + Factory + Registry I've seen. Template for future extension points.

```python
class MoleculeCharger(ABC):
    """Abstract base class for molecule partial charge assignment strategies."""
    @abstractmethod
    def charge_molecule(self, molecule: "Molecule", **kwargs) -> "Molecule": ...
    @abstractmethod
    def get_method_name(self) -> str: ...

class NAGLCharger(MoleculeCharger): ...      # L76
class EspalomaCharger(MoleculeCharger): ...  # L157
class AM1BCCCharger(MoleculeCharger): ...    # L236

_CHARGER_REGISTRY: dict[str, type[MoleculeCharger]] = {
    "nagl": NAGLCharger, "espaloma": EspalomaCharger, "am1bcc": AM1BCCCharger,
}

def get_charger(method: str, **kwargs) -> MoleculeCharger: ...        # Factory
def register_charger(method: str, charger_class: type[MoleculeCharger]) -> None: ...  # Extension
def list_chargers() -> list[str]: ...
```

**Why this works:**
1. Pure ABC with 2 abstract methods — the contract is unambiguous.
2. Factory dispatches on a string key, case-insensitive, raises `ValueError` with available options listed.
3. `register_charger` enables third-party extension without touching this file (true OCP).
4. Each concrete charger is self-contained with its own lazy imports, own defaults, own `kwargs` handling.
5. No cyclic imports, no config coupling — consumers pass a method string; the charger handles the rest.

**Compare to:** `builders/` (Pass 5) where `SystemBuilder` was a 1,500 LOC god-class with no extension seam; `workflow/slurm.py` (Pass 7) which has one concrete class and no ABC. If every extension point in PolyzyMD followed `charging.py`'s pattern, the codebase-wide EX score would jump from 2.5 to 4.

**Caveat:** Uses legacy typing (`Optional[str]`, `Type[MoleculeCharger]`, `Dict[str, ...]` from `typing`). Violates `.opencode/instructions/code-style.md` mandate (X | None, built-in generics). Predates the modernization push.

## 11.3 The bad — `exporters/gromacs.py` is a 2,384-LOC god-module

Seven classes with five distinct responsibilities crammed into one file:

| Responsibility | Classes / Lines | Should Be |
|----------------|-----------------|-----------|
| MDP parameter data model | `MDPParameters` (L90-344, 254 LOC) | `_mdp_params.py` |
| MDP file generation | `MDPGenerator` (L352-712, 360 LOC) | `_mdp_generator.py` |
| Position restraint injection | `PositionRestraintGenerator` (L714-1226, 512 LOC) | `_posres.py` |
| Shell script generation | `RunScriptGenerator` (L1228-1453, 225 LOC) | `_runscript.py` |
| Export orchestration | `GromacsExporter` (L1461-1979, 518 LOC) | `_exporter.py` |
| Subprocess runner | `GromacsError` + `GromacsRunner` (L1987-2384, 397 LOC) | `_runner.py` |

**Concrete refactor sketch:**

```
exporters/gromacs/
├── __init__.py         # Re-exports: GromacsExporter, GromacsRunner, GromacsError
├── _constants.py       # THERMOSTAT_MAP, BAROSTAT_MAP, OPENFF_DEFAULTS, WATER_COMPRESSIBILITY
├── _mdp_params.py      # MDPParameters dataclass (254 LOC, self-contained)
├── _mdp_generator.py   # MDPGenerator (depends on _mdp_params)
├── _posres.py          # PositionRestraintGenerator
├── _runscript.py       # RunScriptGenerator
├── _exporter.py        # GromacsExporter (orchestrates the above)
└── _runner.py          # GromacsError, GromacsRunner
```

**Net effect:** 7 files of ~340 LOC each vs 1 file of 2,384. No change in public API; re-exports handle it. Effort: 1 day including tests.

**Additional concerns in gromacs.py:**

- **[MAJOR] Legacy typing throughout** (`Dict, List, Optional, Tuple, Union` from `typing` at L23). Every class signature uses old style: `Dict[str, Tuple[str, str]]`, `Optional["SystemComponentInfo"]`, `List[str]`. Violates code-style.md. Mass migration needed.
- **[MAJOR] `result: Dict[str, any]` at L1523** — lowercase `any` is the built-in function, not `typing.Any`. Silent bug: the annotation is meaningless. Pyright likely flags this. Should be `dict[str, Any]`.
- **[MINOR] `GromacsExporter.export()` is 90 LOC** (L1494-1584). Mixes coordinate export, MDP generation, posres, runscript. Each step's ~5-6 lines could be a named private method (`_write_mdp_files`, `_write_posres`, `_write_runscript`), making `export()` a 15-line coordinator. Readability win.
- **[MINOR] `RunScriptGenerator._generate_equilibration` hard-codes bash string concatenation** (L1354-1394). String-templating a bash script with `grompp_cmd += ...` is fragile. Consider Jinja2 template files in `data/templates/` — the CI/CD `@devops` agent would cheer.
- **[MINOR] Bash script post-processing is duplicated** between `RunScriptGenerator._generate_postprocessing` (L1412-1432, writes a .sh script) and `GromacsRunner._run_postprocessing` (L2317-2362, runs the same commands via subprocess). Two implementations of identical `trjconv` invocations — if one is updated, the other will drift. Extract to `_POSTPROCESS_COMMANDS: list[tuple[list[str], str]]` constant and consume from both.
- **[MINOR] `GromacsRunner._run_command` catches `FileNotFoundError` and re-raises as `GromacsError`** (L2144-2150) — but only catches `FileNotFoundError` from `Popen`. If `stdin_input` is set and the process dies before stdin is written, `process.stdin.write()` at L2124 raises `BrokenPipeError` unhandled. Edge case, but a real crash path.

## 11.4 `exporters/interchange.py` — over-engineered enum

244 LOC for a dispatcher where 2 of 3 formats raise `NotImplementedError`:

```python
class ExportFormat(str, Enum):
    GROMACS = "gromacs"
    LAMMPS = "lammps"        # stub at L197-225
    AMBER = "amber"          # stub at L227-244

IMPLEMENTED_FORMATS = (ExportFormat.GROMACS,)
PLANNED_FORMATS = (ExportFormat.LAMMPS, ExportFormat.AMBER)
SUPPORTED_FORMATS = IMPLEMENTED_FORMATS + PLANNED_FORMATS  # redundant

def export_system(interchange, format: ExportFormat | str, ...) -> dict:
    if isinstance(format, str):
        format = ExportFormat(format.lower())
    if format == ExportFormat.GROMACS: return _export_gromacs(...)
    if format == ExportFormat.LAMMPS: return _export_lammps(...)  # raises
    if format == ExportFormat.AMBER: return _export_amber(...)    # raises
```

**Verdict:** If the pattern follows `utils/charging.py`, this would be:

```python
_EXPORTER_REGISTRY: dict[str, Callable] = {"gromacs": _export_gromacs}

def export_system(interchange, format: str, ...):
    exporter = _EXPORTER_REGISTRY.get(format.lower())
    if exporter is None:
        raise ValueError(f"Unknown format {format!r}. Available: {list(_EXPORTER_REGISTRY)}")
    return exporter(interchange, ...)
```

Drop the enum, drop the stubs, drop the three constants. When LAMMPS support lands, add one line to the registry. **Consistency win with `charging.py`.** MINOR severity since the current form works.

## 11.5 `utils/units.py` — string-based unit conversion is brittle

The `_get_openmm_unit(unit_str: str) -> omm_unit.Unit` function (L106-216) maps ~40 string spellings to OpenMM unit objects. Problems:

- **[MAJOR] Every new compound unit requires editing this file.** `"kilojoule / (mole * nanometer ** 2)"` is listed, but `"kJ / mol / nm^2"` is not, and `"kilojoule_per_mole / angstrom**2"` would raise. The function's own error message admits this (L213-216: "Please add the unit mapping to ..."). This is an anti-OCP pattern hiding as utility.
- **[MINOR] Round-trip lossy.** `openmm_to_openff → openff_to_openmm` for a compound unit the user constructed may not map back — the OpenMM-side string rep (`"nanometer**-1 * kilojoule/mole"`) may not be a key in `unit_map`.
- **[MINOR] Lowercase normalization in `_get_openmm_unit`** (L121) but not in `_get_openff_unit_string` (L231-232, just strip). Inconsistent — OpenMM uses case-sensitive `K`, `Da`, which the OpenFF-side lookup preserves. Document it or pick one.

**Better approach:** Let Pint parse. `openff.units.Quantity` is backed by Pint; OpenMM's `Quantity.value_in_unit_system(md_unit_system)` gives canonical SI-ish magnitudes. Do:

```python
def openff_to_openmm(q: "OFFQuantity") -> "OMMQuantity":
    # Convert to MD unit system (nm, ps, kJ/mol, K, ...), read magnitude, multiply by OMM base unit
    md_q = q.to_base_units()  # Pint base units
    return md_q.magnitude * _pint_to_omm(md_q.units)  # much smaller lookup
```

Only the **base-unit** table is needed (7-8 entries). Compound units decompose automatically. **Effort: 1 day, removes ~150 LOC from units.py.**

## 11.6 `utils/packmol.py` — 755 LOC, cohesive but flat

Four top-level functions (`build_packmol_input`, `run_packmol`, `pack_polymers`, `solvate_with_packmol`) + four internal helpers (`_max_molecule_diameter_angstrom`, `_strip_conect_records`, `_check_ignore_conect_supported`, `_check_pbc_available`). No classes. Packing and solvation share ~60% logic (lines 458-511 vs 601-667 are near-identical).

**Observations:**
- **[MINOR] `pack_polymers` and `solvate_with_packmol` share scaffolding but diverge on shell-constraint generation.** Extract a `_run_packmol_pipeline(molecules, solute, box_vectors, *, use_shell: bool, use_pbc: bool | None, ...)` private helper taking ~30 LOC of common code. Saves ~80 LOC of near-duplicate. MINOR.
- **[MINOR] `os.chdir(working_directory)` + try/finally at L246-257 and L458-488 and L601-642.** Three separate occurrences of the same CWD-swap idiom. Wrap in a `@contextmanager` like `with _cwd(working_directory):`. Standard Python pattern.
- **[GOOD] Scientific correctness is strong.** Exit code 173 handling (L261-277) with logged warning rather than hard failure, CONECT-record stripping with explanation (L609-618), shell-thickness warning with recommended `packing.padding` value (L440-450), count-descending molecule ordering for Packmol convergence (L362-368). Comments explain **why**, not just **what**.
- **[GOOD] Uses private OpenFF API** (`openff.packmol._packmol._center_topology_at`, etc.) knowingly — documented as "thin replacement for OpenFF Interchange pack_box()" at L4-6. This is fragile (upstream could rename) but necessary to get `movebadrandom` support. Acknowledged trade-off.

## 11.7 `utils/forcegroups.py` — 38 LOC is too small

Single function `impose_unique_force_groups(system: openmm.System) -> None`. Could live in:
- `utils/openmm_helpers.py` alongside other OpenMM-specific helpers (if any exist — none do today), OR
- inside `simulation/` since it's only called from the simulation runner.

**MINOR:** 38 LOC + 6 LOC of module docstring + 3 LOC of import is not enough to justify a file. Merge into `utils/openmm_helpers.py` once 2-3 similar functions accumulate.

## 11.8 `utils/topology.py` — clean, externally attributed

232 LOC, MIT-attributed to Polymerist (Timotej Bernat). Three public functions + two private metadata packaging helpers. Uses legacy typing (`Union[str, Path]`, `Dict[int, Dict]`, `List["Molecule"]`) — adapted code predates modernization, but since it's externally sourced the legacy form is arguably appropriate (minimize drift from upstream). **NIT:** Either update all utils modules consistently or leave externally-sourced ones alone.

## 11.9 `utils/boxvectors.py` — pure geometry, well-decomposed

422 LOC, 7 functions, all pure (`topology → Quantity`, `Quantity + Quantity → Quantity`). No classes, but none needed — these are mathematical operations. Uses `TYPE_CHECKING` for openff imports correctly (L40-42). Uses modern typing in function signatures (`tuple[NDArray, NDArray]` at L45). External MIT attribution. **Good example of a utility module done right** — no god-function, no class-for-the-sake-of-it.

## 11.10 `utils/replicates.py` — small, sharp, well-validated

100 LOC. `parse_replicate_range("1-5,7,9-11")` returns `[1,2,3,4,5,7,9,10,11]` with regex validation and explicit error messages ("Invalid replicate range: '1-x'. Expected format like '1-5'..."). `validate_replicate_range(replicate_ids, max_replicate=N)` does bounds checking. Modern typing. Clean.

## 11.11 Rubric

| Axis | Score | Rationale |
|---|:---:|---|
| **SO** | **2** | `gromacs.py` at 2,384 LOC with 7 classes is the single biggest SO violation in the codebase. `packmol.py` duplicates pack/solvate scaffolding. `forcegroups.py` is too small. Balanced by `boxvectors.py` / `replicates.py` / `topology.py` being exemplary. |
| **AR** | **4** | `charging.py` is the textbook Strategy+Factory+Registry. `interchange.py`'s dispatcher pattern is fine. `boxvectors.py`/`replicates.py`/`packmol.py` are function-oriented but cohesive. Pulled up from 3 by the strength of charging.py's design. |
| **PY** | **3** | `boxvectors.py`/`replicates.py` use modern typing; `charging.py`/`topology.py`/`units.py`/`gromacs.py` all use legacy `Optional`/`Dict`/`List`/`Type`/`Union`. Plus `result: Dict[str, any]` (lowercase any) bug in `gromacs.py` L1523. Systematic migration gap. |
| **EX** | **4** | `charging.py::register_charger()` is true OCP — third parties can add NAGL successors without touching the file. `interchange.py` has the enum but stubs two formats. `units.py::_get_openmm_unit` fails OCP (must edit file for new compound units). Dragged down from 5 by units.py. |
| **CM** | **3** | `gromacs.py` concentration is a maintenance risk — a bug in `MDPParameters.to_mdp_string` and a bug in `GromacsRunner._run_command` live in the same file. But most utils are small and independent; `charging.py` is easy to maintain. `packmol.py` pack/solvate duplication is mid. |
| **SC** | **4** | Packmol exit-173 handling, CONECT stripping, shell-thickness warnings, EM-log `force.*not finite` detection (both in `RunScriptGenerator` L1330 and `GromacsRunner._check_energy_minimization_health` L2195-2213 — duplicated but consistent), `-maxwarn 1` flag used everywhere in grompp. Scientific defensiveness is strong. Dropped from 5 because grompp warning semantics aren't documented (why is 1 warning acceptable everywhere?). |

**Pass 11 average: (2 + 4 + 3 + 4 + 3 + 4) / 6 = 3.33.**

## 11.12 Top-3 fixes

1. **[MAJOR] Split `exporters/gromacs.py` into a sub-package.** 2,384 LOC → 7 files of ~340 LOC each (`_mdp_params.py`, `_mdp_generator.py`, `_posres.py`, `_runscript.py`, `_exporter.py`, `_runner.py`, `_constants.py`). Re-export `GromacsExporter`, `GromacsRunner`, `GromacsError` from `__init__.py`. No public API change. Also fix `result: Dict[str, any]` → `dict[str, Any]` bug during the migration. Effort: 1 day including test updates.

2. **[MAJOR] Modernize typing in `charging.py`, `topology.py`, `units.py`, `gromacs.py`.** Replace `Optional[X]` → `X | None`, `Dict[K, V]` → `dict[K, V]`, `List[X]` → `list[X]`, `Union[A, B]` → `A | B`, `Type[X]` → `type[X]`, `Tuple[...]` → `tuple[...]`. Remove `from typing import Optional, Dict, List, Union, Type, Tuple` imports. Script-able with libcst or manual. Effort: 2-3 hours, mostly mechanical.

3. **[MAJOR] Rewrite `utils/units.py::_get_openmm_unit` to use Pint's unit-system decomposition instead of a string table.** Current implementation requires editing the file for every new compound unit — anti-OCP. Replace ~150 LOC of string mapping with ~40 LOC of Pint `to_base_units()` + 7-entry base-unit table. Round-trip safe for any Pint-expressible unit. Effort: 1 day including tests.

**Honorable mention:**
- **[MAJOR/patterns] Promote `utils/charging.py`'s Strategy+Factory+Registry pattern as the project standard.** Refactor `exporters/interchange.py` dispatch to match (drop enum + stubs, use `_EXPORTER_REGISTRY`). Apply the pattern retroactively to `builders/` (Pass 5 flagged the god-class) and `simulation/` (Pass 6 flagged the missing engine ABC). Would raise EX scores across 4 passes simultaneously.

## 11.13 Cumulative scorecard after Pass 11

| Pass | Module | Avg |
|------|--------|----:|
| 1 | Orientation & core | 3.40 |
| 2 | Config layer | 3.20 |
| 3 | CLI surface | 2.40 |
| 4 | Engine abstraction | 3.00 |
| 5 | Builders | 2.67 |
| 6 | Simulation | 2.83 |
| 7 | Workflow | 2.67 |
| 8 | Analyses foundations | 4.17 |
| 9 | Plugins — simpler | 3.33 |
| 10 | Plugins — complex | 2.83 |
| **11** | **Exporters & Utils** | **3.33** |

**Running avg across 11 passes: 3.08.** Pass 11 is slightly above average, pulled up by `utils/charging.py` and `boxvectors.py`/`replicates.py` exemplars, dragged down by `gromacs.py`'s 2,384-LOC god-module. The split is revealing: **new, focused modules written by someone following modern patterns score 4-5; older modules (gromacs.py, units.py, charging.py's legacy typing) drag down otherwise-solid designs.**

**Emerging cross-pass theme:** The codebase has at least one world-class example of every pattern (`charging.py` for Strategy+Factory, `exposure/` for plugin decomposition in Pass 10, `base.py` for ABCs in Pass 8) — but those exemplars aren't being systematically followed. This is a **review-culture + refactoring-backlog issue**, not an architectural one. Pass 13 synthesis should propose a "Pattern Library" section in AGENTS.md pointing contributors at the 3-4 exemplar files.

**Next pass (12):** Documentation — `docs/source/` tree, conf.py, Diataxis structure, zero-warning gate, the 200+ warning resolution in v1.3.0, MyST conventions, `:no-index:` rules, and tutorial quality.

---

# Pass 12 — Documentation

**Scope.** `docs/source/` tree (7 top-level sections, ~60 pages, ~25k lines of
Markdown+reST), `docs/source/conf.py`, `.readthedocs.yaml`, `.github/workflows/ci.yml`,
Diataxis IA conformance (per `docs/AGENTS.md`), zero-warning build gate, MyST
conventions, and `:no-index:` discipline.

**Method.** Full read of `conf.py`, `index.rst`, all six section landing pages
(`get_started/`, `tutorials/`, `how_to/`, `reference/`, `explanation/`,
`contributor_guide/`), the two API-entry pages (`api/analysis.md`,
`api/analyses.md`), and sampled pages from each quadrant (`first_analysis.md`,
`analysis_rmsf_quickstart.md`, `analysis_rmsf_best_practices.md`,
`analysis_rmsf_reference.md`, `extending_comparators.md`,
`extending_plotters.md`). Ran a clean build (`make -C docs clean html`) and
grepped output for warnings/errors.

## Build-Gate Verification

```
build succeeded.
127 HTML pages written.
Warnings: 0
Errors:   0
```

**The zero-warning gate holds.** Every `automodule` that the documentation.md
rulebook flagged (config.schema, workflow.slurm, core.parameters,
core.restraints, builders.solvent, etc.) carries `:no-index:`, and the
autodoc-pydantic + napoleon combo renders cleanly. This is a non-trivial
sustained achievement — 195 duplicate-description warnings were resolved in
v1.3.0 and have not regressed.

## Strengths

1. **Diataxis IA is fully implemented at the top level.** Six sections
   matching the `docs/AGENTS.md` target structure (Home, Get Started,
   Tutorials, How-To, Reference, Explanation, Contributor Guide). Contributor
   stays top-level as required. Sidebar toctrees are hidden where appropriate
   so the left nav stays clean.
2. **Landing pages are high-signal.** Each section index uses
   `sphinx-design` grid cards that map need → page in one click. Tip/warning
   admonitions cross-link between quadrants ("if you're new, go to Tutorials
   instead"; "for interpretation, see Explanation"). This is textbook
   Diataxis navigation.
3. **Stable vs experimental distinction is enforced.** `how_to/index.md`
   separates "Stable Analysis Workflows" (9 plugins) from "Experimental
   Analysis Workflows" (5 plugins) with an explicit `{warning}` admonition.
   `index.rst` lead note restates this. `api/analyses.md` and `api/analysis.md`
   both label plugin tables with stability. This directly satisfies the
   `docs/AGENTS.md` mandate.
4. **Multi-quadrant coverage per analysis type is exemplary.** RMSF has
   four pages at different Diataxis modes: `tutorials/first_analysis.md`
   (learning-oriented, RMSF as the worked example),
   `how_to/analysis_rmsf_quickstart.md` (task-oriented, TL;DR + prerequisites),
   `reference/analysis_rmsf_reference.md` (lookup schema table),
   `explanation/analysis_rmsf_best_practices.md` (conceptual, LiveCoMS-grounded,
   742 lines of rigor). Same pattern for RMSD, Rg, triad, contacts. **This
   is the best-executed Diataxis split in the whole codebase.**
5. **Scientific rigor in explanation pages.** `analysis_rmsf_best_practices.md`
   cites LiveCoMS recommendations, renders LaTeX math correctly
   (`myst_enable_extensions = ["dollarmath", ...]`), and explicitly addresses
   the variance-vs-mean statistical distinction that Pass 10 flagged as a
   codebase-wide concern. The docs anticipate the very concerns a reviewer
   would raise.
6. **pixi-first installation story is consistent.** Every code block in
   how-to guides uses `pixi run -e build ...` or notes "activate with
   `pixi shell -e build` first". This matches the `docs/AGENTS.md` rule.
7. **Tutorial `first_analysis.md` is a model.** Explicit prerequisites,
   numbered steps (Step 1–5), visible success state ("you should see output
   similar to..."), disk-layout diagram after completion, and a
   "What's Next" section routing users to the next Diataxis quadrant. **If
   every tutorial looked like this, tutorial score would be 5★.**
8. **`autodoc_pydantic` properly configured.** Model-show-field-summary off,
   config-summary off, validator-summary on, field-show-constraints on. Good
   signal-to-noise for Pydantic v2 rendering.
9. **MyST extension selection is principled.** `colon_fence` (for nestable
   directives), `deflist`, `dollarmath`, `tasklist`, `fieldlist` — each
   earns its place on real pages.

## Weaknesses

1. **[MAJOR] `numpy` in `autodoc_mock_imports`** (`conf.py:31`). NumPy is a
   hard runtime dependency declared in `pyproject.toml` and installed via
   `docs/requirements.txt` on ReadTheDocs. Mocking it means any autodoc
   signature referencing `np.ndarray`, `numpy.float64`, or NumPy-typed Pydantic
   fields silently renders as "Any" or drops type info. The other entries
   (OpenMM, OpenFF, MDAnalysis, rdkit, polymerist) are **legitimately**
   conda-only heavy deps that must be mocked; numpy doesn't belong in that
   list.

   **Fix (1 line):** delete `"numpy"` from `autodoc_mock_imports`. Rebuild
   and diff the NumPy-typed autodoc signatures; they should gain proper
   type resolution. Zero risk — RTD already installs numpy.

2. **[MAJOR] Redundant API entry page `api/analysis.md`.** This 33-line file
   is a pass-through stub whose entire content is "the analysis code lives
   in `polyzymd.analyses`, see `analyses.md`". Yet `api/index.rst` lists
   *both* `analysis` and `analyses` as sidebar entries. A new user navigating
   the sidebar sees "Analysis API" and "Analyses Plugin System API" as
   sibling entries, can't guess which is which, and clicking "Analysis API"
   dead-ends with a link to "Analyses Plugin API" — pure friction.

   **Fix:** delete `api/analysis.md` and remove from the toctree. Move its
   one unique piece of content (the stable/experimental plugin counts) into
   the top of `api/analyses.md`.

3. **[MAJOR] Contributor-guide stub pages.** `extending_comparators.md` (31
   lines) and `extending_plotters.md` (37 lines) are both link-dump stubs
   whose explicit next-step is "Read extending_analyses". Per
   `docs/AGENTS.md`: *"Prefer concise, high-signal landing pages over long
   link dumps."* These pages ARE the link dumps. They occupy two sidebar
   slots that confuse contributors into thinking comparators and plotters
   are separate subsystems (they're methods on the same `Analysis` class).

   **Fix:** delete both files; add two anchored sub-sections
   (`{#comparison-logic}` and `{#plotting}`) inside
   `extending_analyses.md`; remove from toctree. Net: −2 sidebar entries,
   −68 lines, clearer contributor mental model.

4. **[MAJOR] `extending_analyses.md` is 1,708 lines.** This is the single
   longest page in the docs and the primary contributor onboarding
   document. A new contributor trying to add one plugin faces a wall-of-text
   that spans compute, aggregate, default-compare, custom-compare, plotting,
   testing, AND four complete worked examples. Per `docs/AGENTS.md`:
   *"If a page is mixed, prefer split-or-relocate over stuffing more content
   into it."* This page is mixed tutorial + reference + cookbook + worked
   examples — all four Diataxis modes in one file.

   **Fix (progressive split into 4 pages):**
   - `extending_analyses_quickstart.md` (~300 lines): `polyzymd new-analysis`
     scaffold + "your first plugin in 30 minutes"; references only default
     compare path.
   - `extending_analyses.md` (~500 lines, renamed *Reference*): the
     `Analysis` contract — one section per required/optional method with
     signature tables, moved into `reference/` quadrant.
   - `extending_analyses_custom_compare.md` (~400 lines): multi-metric
     comparisons, entry tables, `BaseComparisonResult` patterns — stays in
     contributor_guide as an advanced tutorial.
   - `extending_analyses_testing.md` (~300 lines): test templates, fixtures,
     mock patterns — stays in contributor_guide.

5. **[MINOR] Tutorial-vs-how-to classification inconsistency.** Tutorials
   section has 4 pages; How-To has 23. That ratio is fine by Diataxis
   doctrine, but the SASA plugin gets a **tutorial** (guided learning)
   while RMSF gets only a how-to quickstart. A first-time RMSF user who
   reaches `first_analysis.md` is immediately redirected outward to
   `how_to/analysis_rmsf_quickstart.md`, which self-labels: *"This guide
   assumes you already have a working installation and know the basics"* —
   contradicting the tutorial framing. Either promote the RMSF quickstart
   to a tutorial or write a dedicated RMSF tutorial.

6. **[MINOR] reST/MyST mixing at top level.** `index.rst`, `api/index.rst`,
   `api/overview.rst` are reST; everything else is MyST. The documentation.md
   rule allows this ("existing `.rst` files can remain as-is"), but a
   contributor editing the root `index.rst` has to context-switch syntaxes.
   Converting the three `.rst` files to MyST would unify the project on one
   markup dialect. Low priority; flagged as future cleanup.

7. **[MINOR] `autodoc_default_options` reactive warning-whack-a-mole.**
   Setting `autodoc_typehints = "description"` + `special-members: __init__`
   *causes* the duplicate-description warnings, which are then suppressed
   per-module via `:no-index:` on 7+ automodule directives. This means every
   new module containing a Pydantic model or dataclass must remember to add
   `:no-index:`. Preferred fix: drop `special-members: __init__` from
   `autodoc_default_options` and rely on `napoleon_include_init_with_doc`
   (already true). This would eliminate the root cause; `:no-index:`
   annotations could then be removed from the 7 existing automodule calls.

8. **[NIT] `exclude_patterns = []`.** Empty. Convention is to exclude
   `"**.ipynb_checkpoints"`, `"_templates"`, `"_build"`. Harmless today;
   bites the first time someone drops a Jupyter notebook in `docs/source/`.

9. **[NIT] No explicit `language = "en"` in `conf.py`.** Default works,
   best-practice is explicit.

## Diataxis Purity Check

Per `docs/AGENTS.md` the review standard is "Who is this for? What need?
Which mode? Pure or mixed? Findable?"

- **Pure and findable:** `first_analysis.md` (T), `analysis_rmsf_quickstart.md`
  (H), `analysis_rmsf_reference.md` (R), `analysis_rmsf_best_practices.md` (E).
  Four-quadrant split across the RMSF concept is exemplary.
- **Mixed-mode:** `extending_analyses.md` (T+R+cookbook),
  `analysis_contacts_cookbook.md` (R collection living in How-To), and the
  two stub pages (which are effectively navigation noise).
- **Findable but poorly labeled:** `analysis_rmsf_verification.md` is in
  Explanation but reads more like Reference (verification methodology table).

## Rubric

| Dim | Score | Rationale |
|-----|------:|-----------|
| SO (Structure & IA) | 4★ | Full Diataxis top-level; exemplary four-quadrant RMSF split; stubs and 1.7k-line mega-tutorial drag it below 5 |
| AR (Architecture — toctree/navigation) | 4★ | Clean grid-card landing pages, proper cross-linking; redundant API entry page and 3-for-1 contributor guide duplication |
| PY (Sphinx idiom) | 4★ | `autodoc-pydantic`, MyST extensions, Napoleon well-tuned; `numpy` mock is wrong; reactive `:no-index:` pattern instead of root-cause fix |
| EX (Contributor extensibility) | 3★ | `extending_analyses.md` at 1,708 lines is the opposite of extensible docs; two stub pages confuse the mental model |
| CM (Doc maintainability) | 3★ | Zero-warning gate held since v1.3.0 is excellent; but whack-a-mole `:no-index:` + stub pages + redundant API entry all accumulate maintenance debt |
| SC (Scientific correctness) | 5★ | LiveCoMS citations, math rendering, variance-vs-mean distinction explicitly explained; stable/experimental labeling enforced throughout |

**Average: 3.83** — the highest-scoring pass so far, tied only with
`analyses/` foundations (Pass 8). The docs are the most mature part of the
codebase relative to the mission stated in `docs/AGENTS.md`.

## Top-3 Fixes

1. **[MAJOR] Remove `"numpy"` from `autodoc_mock_imports`** (`conf.py:31`).
   One-line change; zero risk since RTD installs numpy; unlocks proper
   NumPy type rendering in autodoc signatures.
2. **[MAJOR] Eliminate the three link-dump stub pages**:
   - Delete `api/analysis.md` (folding its 2 lines of content into `api/analyses.md`).
   - Delete `contributor_guide/extending_comparators.md` and
     `extending_plotters.md` (converting them into anchored sub-sections
     `{#comparison-logic}` and `{#plotting}` inside `extending_analyses.md`).
   - Update three toctrees.
   Net effect: −3 sidebar entries, −100 lines, clearer contributor mental
   model, aligns with `docs/AGENTS.md` rule against link-dump landing pages.
3. **[MAJOR] Split `extending_analyses.md` (1,708 LOC) into four layered
   pages** as described above. This is the single highest-leverage doc
   improvement: it's the primary extensibility entry point, and its current
   form directly contradicts the Diataxis "one mode per page" rule.

## Cross-Pass Synthesis Note (for Pass 13)

Docs (3.83★) and `analyses/` foundations (4.17★) are the two highest-scoring
areas of the codebase. Both benefit from having a single person or process
with explicit quality gates (zero-warning build for docs; the `Analysis` ABC
for plugins). The exporters+utils pass (3.33★), CLI (2.40★), and workflow
(2.67★) lack equivalent gates and show it. **The meta-finding for Pass 13
synthesis: quality-gates correlate almost perfectly with rubric scores**.
Extending gate-discipline to more subsystems — a "Pattern Library" in
AGENTS.md pointing at `charging.py`, `exposure/`, `base.py`, and the Diataxis
docs as canonical exemplars — is the highest-leverage organizational change.

**Next pass (13):** Synthesis — consolidate all 12 passes into an executive
summary with prioritized refactoring roadmap, Pattern Library proposal, and
scorecard-driven recommendations.

