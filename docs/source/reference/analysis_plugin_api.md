# Analysis Plugin API Reference

Lookup tables and precise contracts for the `Analysis` plugin base class,
context objects, shared utilities, and the `comparison.yaml` schema.

```{tip}
If you are writing your first plugin, go to {doc}`../tutorials/extend_analyses`.
For task-specific recipes, see {doc}`../how_to/extend_analyses`.
```

## Anatomy of a Plugin

### `name` (required)

A unique, lowercase string identifier. Used in CLI commands
(`polyzymd compare run solvent_contacts`), config files, and output
directories.

### `Settings` (required)

A Pydantic v2 `BaseModel` inner class. Users configure your analysis through
the `plugins:` section of `comparison.yaml`, and the framework deserializes
those settings into your `Settings` model. Provide sensible defaults for every
field so the analysis works out of the box.

### `compute_replicate(ctx, replicate)` (required)

Runs once per replicate per condition. The framework passes a
`ReplicateContext` containing everything you need: the loaded
`SimulationConfig`, your `Settings`, output paths, and equilibration time. Use
`TrajectoryLoader` from `analyses/shared/` to load trajectories — it handles
topology discovery, trajectory segment daisy-chaining, timestep detection, and
equilibration skipping.

Return a dict or Pydantic model. The framework collects these for
`aggregate()`.

### `aggregate(ctx, results)` (required)

Runs once per condition after all replicates complete. Receives the list of
objects your `compute_replicate()` returned. Compute summary statistics
(mean, SEM) and return the aggregated result. The framework auto-saves this
to `ctx.result_path`.

### `extract_metrics(summary)` (optional, but recommended)

Exposes scalar metrics for the **default comparison path**. Return a dict of
`MetricValue` objects, and the framework automatically runs t-tests, computes
Cohen's d, runs ANOVA (≥3 conditions), and ranks conditions. This is the
simplest way to get a fully statistical comparison — no need to implement
`compare()`.

### `compare(ctx)` (optional override)

Override only for complex multi-metric or entry-table comparisons. If you
implement `extract_metrics()`, you typically do **not** need to override
`compare()`.

### `plot(ctx)` (optional)

Generate matplotlib figures. Use `self._build_plot_data(ctx)` to collect
per-condition paths, then `self._load_aggregated_result(agg_dir)` to load
each condition's data. Use shared plotting helpers (`get_theme`,
`apply_axis_style`, `save_figure`, `get_colors`) for consistent theming.
Return a list of figure paths. The scaffold generates a working `plot()`
method automatically.

### `format(result, output_format)` (optional)

Custom CLI display. Use `format_scalar_comparison()` from `analyses.stats`
for formatted tables with rankings, effect sizes, and significance stars.

### `filter_conditions(conditions, settings)` (optional)

Exclude conditions where the analysis cannot run at all. See
{ref}`filter-conditions` in the how-to guide for the canonical pattern.

## Base Class Helpers

The `Analysis` base class provides three utility methods that reduce
boilerplate across the lifecycle.

### `_build_plot_data(ctx, *, include_replicates=False)`

Collects per-condition paths from a `PlotContext` into a dict ready for
plotter functions. Returns `(data, labels)` where `data[label]` contains
`"analysis_dir"` and `"aggregated_dir"` keys:

```python
def plot(self, ctx: PlotContext) -> list[Path]:
    # One line replaces the 8-12 line loop through ctx.conditions
    data, labels = self._build_plot_data(ctx, include_replicates=True)
    if not labels:
        return []

    for label in labels:
        agg_dir = data[label]["aggregated_dir"]
        summary = self._load_aggregated_result(agg_dir)
        # ... plot summary data ...
```

```{admonition} Manual alternative
:class: dropdown

Without `_build_plot_data()`, you write the loop yourself — which is
fine for understanding the data flow:

~~~python
def plot(self, ctx: PlotContext) -> list[Path]:
    for cond in ctx.conditions:
        agg_dir = ctx.analysis_dirs[cond.label] / "aggregated"
        summary = self._load_aggregated_result(agg_dir)
        if summary is None:
            continue
        # ... plot summary data ...
~~~
```

### `_check_cache(result_cls, cache_path, *, recompute, sim_config=None)`

Consolidates the cache-checking pattern used in `compute_replicate()`.
Loads a Pydantic result from disk if the cache file exists and
`recompute` is False, optionally validating the config hash:

```python
def compute_replicate(self, ctx: ReplicateContext, replicate: int) -> dict:
    result_file = ctx.output_dir / "solvent_contacts_result.json"

    # One line replaces the 5-line cache check pattern
    cached = self._check_cache(
        SolventContactsReplicateResult, result_file,
        recompute=ctx.recompute, sim_config=ctx.sim_config,
    )
    if cached is not None:
        return cached

    # ... expensive computation ...
```

```{note}
`_check_cache()` requires a Pydantic model class with a `.load(path)`
method (i.e., a `BaseAnalysisResult` subclass). Dict-based plugins that
want caching should use explicit `json.loads()` / `Path.exists()` checks
instead.
```

### `_format_replicate_range(replicates)`

Formats replicate tuples into compact strings for log messages and
filenames. Contiguous ranges are collapsed:

```python
cls._format_replicate_range((1, 2, 3))    # → "reps1-3"
cls._format_replicate_range((1, 3, 5))    # → "reps1_3_5"
```

Useful in `aggregate()` for logging or naming output files:

```python
def aggregate(self, ctx: AggregateContext, results):
    rep_str = self._format_replicate_range(ctx.replicates)
    logger.info("Aggregating %s across %s", self.name, rep_str)
    # ...
```

### Summary of helpers

| Helper | Used in | Purpose |
|--------|---------|---------|
| `_build_plot_data()` | `plot()` | Collect per-condition paths from `PlotContext` |
| `_check_cache()` | `compute_replicate()` | Load cached Pydantic result if valid |
| `_format_replicate_range()` | `aggregate()`, logging | Compact replicate string for messages/filenames |

## Import Rules

Getting imports wrong causes subtle test failures, so follow these rules:

**Module-level imports** (top of file):

- Standard library (`logging`, `pathlib`)
- NumPy — imported at module level because it is available in project
  environments
- Framework utilities from `analyses/shared/` (`TrajectoryLoader`,
  `parse_time_string`, `convert_time`, `AlignmentConfig`, etc.)
- Framework base classes from `analyses/base` and `analyses/stats`

**Lazy imports inside methods** (inside `compute_replicate`, `plot`, etc.):

- `MDAnalysis` / `mdtraj` — heavy simulation libraries
- `matplotlib` / `seaborn` — plotting libraries
- Any package that may not be installed in all environments

```python
# At module level — always available, needed for patch targets in tests
from polyzymd.analyses.shared import TrajectoryLoader, convert_time, parse_time_string


# Inside methods — heavy deps that may not be installed
def compute_replicate(self, ctx, replicate):
    import MDAnalysis as mda
    ...


def plot(self, ctx):
    import matplotlib.pyplot as plt
    ...
```

**Why this matters for testing:** when you mock `TrajectoryLoader` in tests,
you write `@patch("polyzymd.analyses.solvent_contacts.TrajectoryLoader")`.
This replaces the module-level name. If `TrajectoryLoader` were imported
lazily inside the method, the patch target would be different and easier to
get wrong.

## Context Objects

The framework provides context objects so plugins never need to load configs
or discover paths themselves:

| Context | Passed To | Key Attributes |
|---------|-----------|----------------|
| `ReplicateContext` | `compute_replicate()` | `.sim_config`, `.settings`, `.output_dir`, `.replicate`, `.recompute`, `.equilibration`, `.result_path` |
| `AggregateContext` | `aggregate()` | `.condition`, `.replicates`, `.output_dir`, `.settings`, `.equilibration`, `.result_path` |
| `ComparisonContext` | `compare()` | `.name`, `.conditions`, `.analysis_dirs`, `.results_dir`, `.effective_control`, `.control_label`, `.settings`, `.equilibration`, `.recompute`, `.fdr_alpha`, `.result_path`, `.aggregated_results` |
| `PlotContext` | `plot()` | `.conditions`, `.analysis_dirs`, `.output_dir`, `.results_dir`, `.settings`, `.plot_settings`, `.comparison_path`, `.control_label` |

(plotcontext-plot-settings)=
## `PlotContext.plot_settings`

`PlotContext.plot_settings` carries global plotting configuration from
`polyzymd.config.comparison.PlotSettings`. Use this object instead of
hard-coding figure style, DPI, or output behavior.

### Type and global fields

`ctx.plot_settings` is always an instance of `PlotSettings` (the orchestrator
guarantees this — it is never `None`).

Global fields available on `PlotSettings` include:

- `output_dir`
- `format`
- `dpi`
- `style`
- `color_palette`
- `theme`

### Theme system

`PlotSettings.theme` uses a `PlotTheme` model that includes 28 visual style
fields (for example: `title_fontsize`, `label_fontsize`, `tick_fontsize`,
`dot_size`, line widths, transparency, and grid controls). The theme system
has three presets:

- `PlotTheme.publication()`
- `PlotTheme.presentation()`
- `PlotTheme.minimal()`

### Per-analysis settings

Per-analysis settings are accessed as attributes on `PlotSettings`, for
example:

- `plot_settings.contacts`
- `plot_settings.rmsf`

These fields use a `__getattr__` fallback pattern, so access is stable even
when a specific analysis block is not configured; defaults are returned.

### Standard plugin pattern

The orchestrator guarantees that `ctx.plot_settings` is always a valid
`PlotSettings` instance — never `None`. Use it directly:

```python
plot_settings = ctx.plot_settings
```

### Example using shared plotting helpers

```python
from pathlib import Path

from polyzymd.analyses.base import PlotContext
from polyzymd.analyses.shared import (
    apply_axis_style,
    get_colors,
    get_theme,
    save_figure,
)


def plot(self, ctx: PlotContext) -> list[Path]:
    import matplotlib.pyplot as plt

    plot_settings = ctx.plot_settings
    theme = get_theme(plot_settings)
    colors = get_colors(len(ctx.conditions), plot_settings)

    fig, ax = plt.subplots(figsize=(8, 5))
    _ = theme
    _ = colors
    # ... plotting code ...
    apply_axis_style(ax, plot_settings, title="My Plot", ylabel="Value (Å)")
    out = ctx.output_dir / "my_plot.png"
    save_figure(fig, out, plot_settings)
    plt.close(fig)
    return [out]
```

```{tip}
Prefer shared plotting helpers over custom style code in each plugin. This
keeps visual output consistent across analyses and makes global theming work.
```

## Choosing Your Comparison Path

### Path A: Default Scalar Comparison (recommended)

Implement `extract_metrics()` and you get t-tests, Cohen's d, ANOVA, and
ranking for free.

The framework loads aggregated results from disk automatically using:

- `json.loads()` for dict-based plugins
- your `AggregatedResultClass.load(path)` when `AggregatedResultClass` is set

You generally do **not** need to override `_deserialize_result()`.

### Path B: Custom Comparison

Override `compare()` for multi-metric or entry-table analyses:

```python
from typing import Any

from polyzymd.analyses.base import ComparisonContext


def compare(self, ctx: ComparisonContext) -> Any:
    # Load results, compute custom statistics, return your result model
    # The returned object must support save(path)
    ...
```

See `src/polyzymd/analyses/contacts/` or `src/polyzymd/analyses/distances/`
for full examples.

(return-types)=
## Return Types: Dicts vs Pydantic Models

Plugins can return either plain dicts or typed Pydantic models from
`compute_replicate()` and `aggregate()`. Both paths are fully supported.

**For new plugins, start with dicts.** They require no extra imports, no
extra classes, and they work with the default comparison pipeline out of the
box. You can always migrate to Pydantic models later if your plugin grows in
complexity.

### Dict path (recommended starting point)

Dict plugins are the simplest way to get a working analysis:

- `compute_replicate()` returns `dict`
- `aggregate()` returns `dict`
- No `AggregatedResultClass` class variable needed
- Framework saves/loads JSON using standard `json.dumps()` / `json.loads()`

```python
class MyAnalysis(Analysis):
    name = "my_analysis"

    class Settings(BaseModel):
        selection: str = "protein and name CA"

    def compute_replicate(self, ctx, replicate):
        return {"value": 1.23, "replicate": replicate}

    def aggregate(self, ctx, results):
        vals = [r["value"] for r in results]
        return {"mean_value": sum(vals) / len(vals), "replicate_values": vals}

    def extract_metrics(self, summary):
        return {
            "value": MetricValue(
                name="value",
                mean=summary["mean_value"],
                sem=0.1,
                replicate_values=summary["replicate_values"],
            )
        }
```

This is the path used in the complete `SolventContactsAnalysis` example in
{doc}`../tutorials/extend_analyses`. The framework handles serialization,
deserialization, and the full comparison lifecycle without any Pydantic
result models.

### What is Pydantic, and when would you use it?

[Pydantic](https://docs.pydantic.dev/) is a Python data validation library.
A Pydantic `BaseModel` subclass is like a dataclass with automatic type
checking: if you declare a field as `float`, Pydantic raises a validation
error if someone passes a string. PolyzyMD already uses Pydantic for its
config system (`Settings` classes), so it is always available in the
environment.

For **result models**, Pydantic adds:

- **Validation on construction** — catches type errors early (e.g., passing
  a string where a float is expected)
- **Typed attribute access** — `result.mean_rg` instead of
  `result["mean_rg"]`, with IDE autocomplete
- **Structured extension path** — start with scaffold-generated `BaseModel`
  classes, then upgrade to `BaseAnalysisResult` if you need helper I/O
  methods or NPZ sidecar storage
- **Nested structure** — complex result hierarchies with validated sub-models

### Pydantic model path

Use models when you need validation, nested structure, strict typing, or more
explicit result contracts.

Key pieces:

1. The scaffold `--style pydantic` path generates result models inheriting
   from Pydantic `BaseModel`
2. Plugin class sets `AggregatedResultClass` to the aggregated model class
3. Framework deserializes aggregated files through
   `AggregatedResultClass.model_validate_json(...)` (or `.load(path)` when
   the class provides it)
4. `BaseModel` classes are the simple default and do not include `.save()` /
   `.load()` helpers
5. If you need NPZ sidecars or model-level I/O helpers, manually upgrade
   your result models to
   `polyzymd.analyses._results_base.BaseAnalysisResult`

```python
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel

from polyzymd.analyses.base import Analysis


class ReplicateResult(BaseModel):
    mean_rg: float
    replicate: int


class AggregatedResult(BaseModel):
    mean_rg: float
    sem_rg: float
    replicate_values: list[float]


class SolventContactsAnalysis(Analysis):
    name: ClassVar[str] = "solvent_contacts"
    AggregatedResultClass = AggregatedResult

    class Settings(BaseModel):
        selection: str = "protein and name CA"

    def compute_replicate(self, ctx, replicate) -> ReplicateResult:
        return ReplicateResult(mean_rg=15.0, replicate=replicate)

    def aggregate(self, ctx, results) -> AggregatedResult:
        values = [r.mean_rg for r in results]
        return AggregatedResult(
            mean_rg=sum(values) / len(values),
            sem_rg=0.3,
            replicate_values=values,
        )
```

If you later need NPZ sidecar storage or `.save()` / `.load()` helper
methods, replace `BaseModel` with `BaseAnalysisResult` in those result
classes.

```{important}
**Gotcha: `AggregatedResultClass` requires model returns**

When you set `AggregatedResultClass`, your `compute_replicate()` and
`aggregate()` should return instances of the corresponding Pydantic result
models. Do not return plain dicts in this mode.

Why: `_load_aggregated_result()` / `_deserialize_result()` uses the declared
class for deserialization. If on-disk JSON represents dict-shaped data that
does not match the model contract expected by
`AggregatedResultClass.load(path)`, deserialization fails.
```

### Comparison: dicts vs Pydantic models

| Aspect | Dicts | Pydantic models |
|--------|-------|-----------------|
| **Setup effort** | None — just return `{}` | Define result classes (scaffold uses `BaseModel` by default) |
| **Validation** | None — typos in keys are silent | Automatic type checking on construction |
| **Attribute access** | `result["mean_rg"]` | `result.mean_rg` with IDE autocomplete |
| **Large array support** | Manual — save NumPy arrays yourself | BaseModel: manual; BaseAnalysisResult: NPZ sidecar helpers |
| **Nested structure** | Manual — dicts of dicts | Validated sub-models with typed fields |
| **Serialization** | `json.dumps()` / `json.loads()` | BaseModel JSON by framework; optional `BaseAnalysisResult.save()` / `.load()` |
| **Framework wiring** | No `AggregatedResultClass` needed | Set `AggregatedResultClass` on plugin class |
| **Best for** | Scalar analyses, quick prototypes, new contributors | Complex results, per-residue arrays, production plugins |

**Rule of thumb:** Start with dicts. If you find yourself writing defensive
`result.get("key", default)` checks, duplicating key strings, or needing to
store large NumPy arrays alongside JSON, migrate to Pydantic models.

## Canonical Comparison Base Classes

If your plugin needs a custom comparison result (Path B), import base classes
from `analyses.base` — this is the **only** canonical import path:

```python
from polyzymd.analyses.base import (
    ANOVAResult,
    BaseComparisonResult,
    BaseConditionSummary,
    PairwiseResult,
)
```

| Class | Purpose |
|-------|---------|
| `BaseComparisonResult` | Abstract base for custom plugin comparison results (generic over summary/pairwise types) |
| `BaseConditionSummary` | Abstract base for per-condition summaries (requires `primary_metric_value` / `primary_metric_sem` properties) |
| `PairwiseResult` | Standard pairwise t-test result with FDR fields |
| `ANOVAResult` | Standard ANOVA result |

These classes provide `.save()` / `.load()` helpers, FDR-adjusted p-value
fields, and serialization with `NaN`/`Inf` handling. The RMSD, Rg, and SASA
plugins all subclass them for their multi-run comparison results.

(shared-utilities)=
## Shared Utilities (`analyses/shared/`)

The `analyses/shared/` package provides reusable infrastructure for plugin
authors. The package re-exports plotting and config-hash helper symbols for
direct plugin use.

### TrajectoryLoader

The most important shared utility. Handles topology discovery, daisy-chain
trajectory segments, timestep detection, and equilibration frame skipping:

```python
from polyzymd.analyses.shared import TrajectoryLoader, convert_time, parse_time_string

loader = TrajectoryLoader(ctx.sim_config)
u = loader.load_universe(replicate)

# Convert equilibration time to frame offset
eq_value, eq_unit = parse_time_string(ctx.equilibration)
timestep_ps = loader.get_timestep(replicate, unit="ps")
eq_time_ps = convert_time(eq_value, eq_unit, "ps")
start_frame = int(eq_time_ps / timestep_ps)
```

### Available re-exports

The following symbols are re-exported from `polyzymd.analyses.shared` for
convenient one-line imports:

| Source module | Re-exported symbols |
|---------------|---------------------|
| `shared.loader` | `TrajectoryLoader`, `TrajectoryInfo`, `parse_time_string`, `convert_time`, `time_to_frame` |
| `shared.alignment` | `AlignmentConfig`, `ReferenceMode`, `align_trajectory`, `get_alignment_description` |
| `shared.statistics` | `compute_sem`, `aggregate_per_residue_stats`, `aggregate_region_stats`, `weighted_mean_with_sem`, `StatResult`, `PerResidueStats` |
| `shared.autocorrelation` | `compute_acf`, `estimate_correlation_time`, `statistical_inefficiency`, `statistical_inefficiency_multiple`, `n_effective`, `get_independent_indices`, `check_statistical_reliability`, `ACFResult`, `CorrelationTimeResult` |
| `shared.pbc` | `minimum_image_distance`, `pairwise_distances_pbc` |
| `shared.constants` | `DEFAULT_CONTACT_CUTOFF`, `DEFAULT_DISTANCE_THRESHOLD`, `DEFAULT_SURFACE_EXPOSURE_THRESHOLD` |
| `shared.defaults` | `AnalysisDefaults` |
| `shared.config_hash` | `compute_config_hash`, `validate_config_hash` |
| `shared.plotting` | `get_theme`, `apply_axis_style`, `apply_legend`, `get_colors`, `get_output_path`, `save_figure`, `grouped_bars` |

### Convergence detection

`analyses/shared/convergence.py` provides `find_convergence_time()`, a
sliding-window slope heuristic for detecting sustained convergence in any
timeseries. The RMSD plugin uses it to annotate per-run convergence
diagnostics, but it is generic enough for any signal (e.g., Rg, energy).

```python
from polyzymd.analyses.shared.convergence import find_convergence_time

result = find_convergence_time(time_ns, rmsd_values)
if result.converged:
    print(f"Converged at {result.convergence_time_ns:.1f} ns")
```

### Multi-run comparison helpers

Some plugins track multiple named runs per condition — for example, per-chain
RMSD, per-domain Rg, or per-target SASA. These plugins share a common
compare loop: filter conditions → build pairs → run pairwise t-tests → run
ANOVA → apply FDR correction. The `multi_run_comparison` module extracts
that orchestration logic so plugins do not reimplement it.

```python
from polyzymd.analyses.shared.multi_run_comparison import (
    apply_fdr_correction,
    build_condition_pairs,
    filter_summaries_with_run,
)
```

| Function | Purpose |
|----------|---------|
| `filter_summaries_with_run()` | Keep only conditions that contain a specific named run |
| `build_condition_pairs()` | Build control-vs-all or all-vs-all condition pairs |
| `apply_fdr_correction()` | Benjamini-Hochberg FDR correction across pairwise and ANOVA results |

Usage sketch inside a custom `compare()` override:

```python
def compare(self, ctx):
    summaries = self._load_all_summaries(ctx)
    for run_label in run_labels:
        # Keep only conditions that have this run
        filtered = filter_summaries_with_run(summaries, run_label, get_run_fn)
        # Build pairwise pairs (control-vs-all or all-vs-all)
        pairs = build_condition_pairs(
            list(filtered.keys()), ctx.control_label
        )
        # ... run t-tests, ANOVA ...
    # Correct p-values across all runs
    apply_fdr_correction(all_pairwise, all_anova, fdr_alpha=ctx.fdr_alpha)
```

The RMSD, Rg, and SASA plugins all use this pattern. Study
`src/polyzymd/analyses/rmsd/__init__.py` for a complete example.

### Multi-run formatting helpers

After computing multi-run statistics, you need to format them for the CLI.
The `multi_run_formatting` module provides reusable building blocks for
ranked tables, pairwise comparison lines, and ANOVA summaries:

```python
from polyzymd.analyses.shared.multi_run_formatting import (
    format_anova_line,
    format_pairwise_line,
    make_ranked_table_header,
    make_section_title,
)
```

| Function | Purpose |
|----------|---------|
| `make_ranked_table_header()` | Build a ranked-table header with separator |
| `format_pairwise_line()` | Format one pairwise comparison as a text line |
| `format_anova_line()` | Format ANOVA results as a text line |
| `make_section_title()` | Build a section title with separator |
| `make_ranked_rows()` | Build `(label, mean, sem, rank)` tuples for table rows |
| `make_ranked_markdown_header()` | Build ranked-table headers for markdown output |

These helpers keep CLI output visually consistent across multi-run plugins.
See `src/polyzymd/analyses/rmsd/_formatters.py` for a complete formatting
example.

```{tip}
If your plugin tracks multiple named runs (like per-chain or per-domain
metrics), use the shared `multi_run_comparison` and `multi_run_formatting`
helpers instead of reimplementing the compare → rank → pairwise → ANOVA →
FDR loop. This keeps the statistical pipeline consistent and avoids subtle
bugs in p-value correction.
```

### Other submodules

Other submodules (`selections`, `aggregation`, `diagnostics`,
`aa_classification`, `logging_utils`) are available via direct import but are
not re-exported from the package root.

The `metric_type` classification is a planned future enhancement and is not
yet implemented in the current codebase.

```python
# Direct submodule import (not re-exported)
from polyzymd.analyses.shared.selections import get_positions
from polyzymd.analyses.shared.aggregation import collect_replicate_results
```

Plugins can import plotting and config hash utilities directly from the
package root:

```python
from polyzymd.analyses.shared import (
    compute_config_hash,
    get_output_path,
    save_figure,
)
```

```{note}
Re-export imports are preferred for plugin code because they keep import
paths stable even if internal module locations change.
```

## Contributor Checklist

When creating a new analysis plugin:

- [ ] File: `src/polyzymd/analyses/<name>/` (use `polyzymd new-analysis <name>` to scaffold; add `--style pydantic` for typed result models)
- [ ] `name: ClassVar[str]` — unique, lowercase, used in CLI
- [ ] `Settings` class — Pydantic v2 BaseModel with defaults
- [ ] `compute_replicate()` — uses `TrajectoryLoader`, returns dict or Pydantic model
- [ ] `aggregate()` — returns dict or Pydantic model; framework auto-saves to `ctx.result_path`
- [ ] Choose comparison path:
  - [ ] Default: implement `extract_metrics()`
  - [ ] Custom: override `compare()` returning a model with `.save()`
  - [ ] Multi-run custom: use `multi_run_comparison` + `multi_run_formatting` shared helpers
- [ ] `plot()` — use `_build_plot_data()` + shared plotting helpers (`get_theme`, `apply_axis_style`, `save_figure`, `get_colors`)
- [ ] (Optional) `format()` — CLI display via `format_scalar_comparison()`
- [ ] (Optional) Use `_check_cache()` in `compute_replicate()` for result caching
- [ ] (Optional) Use `_format_replicate_range()` for compact log messages
- [ ] If your analysis requires polymer (or other optional molecular groups), implement `filter_conditions()` to exclude inapplicable conditions — or handle empty selections gracefully in `compute_replicate()`
- [ ] If using `AggregatedResultClass`, return matching result model instances
- [ ] Tests: `tests/analyses/plugins/test_<name>.py` (scaffold generates plot tests too)
- [ ] Verify: `pixi run -e build pytest tests/analyses/plugins/test_<name>.py -v`

## Existing Plugins to Study

| Plugin | Comparison path | Good example of |
|--------|------------------|-----------------|
| `catalytic_triad/` | Default (`extract_metrics`) | Simplest lifecycle — minimal compute logic with `_plotters.py` for KDE/bar plots |
| `rmsf/` | Default (`extract_metrics`) | Default scalar comparison with `_plotters.py` extraction |
| `secondary_structure/` | Default (`extract_metrics`) | Wrapping existing calculators with `_plotters.py` and typed result classes |
| `rmsd/` | Custom (multi-run) | Multi-run comparison with `multi_run_comparison` + `multi_run_formatting` shared helpers |
| `rg/` | Custom (multi-run) | Same multi-run pattern as RMSD, applied to radius of gyration |
| `contacts/` | Custom (`compare` override) | Multi-metric comparison, condition filtering, large `_plotters.py` |
| `distances/` | Custom (`compare` override) | Entry-table style comparison with `_plotters.py` extraction |

```{important}
Do not interpret plugin differences as "simple" versus "complex" quality.
Several existing plugins reflect earlier architectural phases. Use them as
pattern references for specific tasks (result modeling, comparison style,
plotting), not as maturity rankings.
```

(comparison-yaml)=
## Appendix: The `comparison.yaml` File

The `comparison.yaml` file is the single configuration file that drives the
entire comparison workflow. It defines which simulation conditions to
compare, which analyses to run, and how to generate plots. Understanding this
file is important for plugin authors because your `Settings` class maps
directly to the `plugins:` section.

### Generating a template

The fastest way to create a `comparison.yaml` is with the scaffold command:

```bash
polyzymd compare init -n my_study
```

This creates a project directory with a fully commented template. You can
also specify a custom equilibration time:

```bash
polyzymd compare init -n my_study --eq-time 20ns
```

### File structure

A `comparison.yaml` has four main sections:

```yaml
# Project metadata
name: "my_study"
description: "Comparison of polymer conditions"
control: "Condition A"  # or null if no control

# Conditions — each points to a simulation's config.yaml
conditions:
  - label: "Condition A"
    config: "../path/to/condition_a/config.yaml"
    replicates: [1, 2, 3]

  - label: "Condition B"
    config: "../path/to/condition_b/config.yaml"
    replicates: [1, 2, 3]

# Defaults
defaults:
  equilibration_time: "10ns"

# Plugins — which analyses to run and their settings
plugins:
  rmsf:
    selection: "protein and name CA"
    reference_mode: "centroid"

  # Your plugin's Settings fields go here:
  my_analysis:
    example_parameter: "value"

# Plot settings — visual customization
plot_settings:
  output_dir: "figures/"
  format: "png"
  dpi: 300
  style: "publication"
```

### How `plugins:` connects to your `Settings` class

When the framework runs your plugin, it reads the `plugins:` section of
`comparison.yaml` and deserializes the matching key into your `Settings`
model. For example, if your plugin has:

```python
class MySettings(BaseModel):
    cutoff: float = 4.5
    selection: str = "protein and name CA"
```

Then users configure it in `comparison.yaml` as:

```yaml
plugins:
  my_analysis:
    cutoff: 5.0
    selection: "chainID A"
```

Any fields not specified in the YAML use the defaults from your `Settings`
class. This is why providing sensible defaults for every field is important —
it means the analysis works without any explicit configuration.

### Running comparisons

After editing `comparison.yaml`:

```bash
# Validate the configuration
polyzymd compare validate

# Run a specific analysis
polyzymd compare run rmsf

# Run all enabled analyses
polyzymd compare run-all

# Generate plots
polyzymd compare plot-all
```

See {doc}`../how_to/analysis_compare_conditions` for a complete user guide on
running comparisons.

## See Also

- {doc}`../tutorials/extend_analyses` — End-to-end walkthrough
- {doc}`../how_to/extend_analyses` — Task-specific recipes
- {doc}`../explanation/analysis_plugin_design` — Design philosophy
- API: `polyzymd.analyses.base.Analysis`
