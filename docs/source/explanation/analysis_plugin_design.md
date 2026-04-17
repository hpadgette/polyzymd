# Analysis Plugin Design

Why the PolyzyMD analysis framework is shaped the way it is, and what mindset
to bring when writing or reviewing a plugin.

```{tip}
Looking for the API contract? See
{doc}`../reference/analysis_plugin_api`.
Want a walkthrough? See {doc}`../tutorials/extend_analyses`.
```

## A Note on Comparison Infrastructure

Shared comparison infrastructure lives across a few core packages:

- `polyzymd.config.comparison` for comparison config and plot settings
- `polyzymd.cli.compare` for `polyzymd compare` commands
- `polyzymd.analyses.shared` for inferential statistics and result/path
  helpers

**You do NOT need to create new top-level comparison modules for a plugin.**
Keep your plotting logic in your plugin's `plot()` method and your formatting
in `format()`. Start with all logic in `__init__.py`; as your plugin grows,
extract plotting functions into a `_plotters.py` module within the package
(see {ref}`plotters-extraction`).

This boundary matters: plugins should be self-contained scientific units,
while the surrounding statistical and orchestration pipeline is shared
infrastructure. Don't fork the infrastructure — extend the plugin.

## What a Good Community PR Looks Like

A strong contribution usually includes:

- one new plugin package in `src/polyzymd/analyses/<name>/`
- one focused test file
- one short docs update showing the `plugins:` config block
- figures only if they add scientific value

Aim for a plugin that another MDAnalysis user can understand in one read.

## Anti-Patterns to Avoid

### Do not bypass the context

```python
# Wrong
def compute_replicate(self, ctx, replicate):
    config = SimulationConfig.from_yaml("/my/path/config.yaml")
```

```python
# Right
def compute_replicate(self, ctx, replicate):
    sim_config = ctx.sim_config  # already loaded by framework
```

The framework-provided `ReplicateContext` already has the loaded
`SimulationConfig`, the resolved plugin `Settings`, output paths, and
equilibration time. Re-loading configs from disk is a common mistake that
silently drifts away from the user's configured comparison.

### Understand the result-saving convention

The framework auto-saves return values from `compute_replicate()` and
`aggregate()` to `ctx.result_path`. For dict plugins, returning your result
is usually sufficient.

For caching with explicit target naming, save explicitly:

```python
import json


def aggregate(self, ctx, results):
    agg = {"mean": 15.0}
    target_path = ctx.result_path
    if target_path is None:
        target_path = ctx.output_dir / "result.json"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(agg, indent=2), encoding="utf-8")
    return agg
```

### Do not import heavy deps at module level

```python
# Wrong — breaks environments without MDAnalysis
import MDAnalysis as mda


# Right — lazy import inside method
def compute_replicate(self, ctx, replicate):
    import MDAnalysis as mda
```

Framework utilities from `analyses/shared/` are imported at module level —
they are always available and patchable in tests. Only heavy third-party
dependencies (MDAnalysis, mdtraj, matplotlib) should be imported inside
methods.

### Do not create top-level comparison packages

New plugins should keep all logic in the plugin package. Use the canonical
base classes from `analyses.base` (`BaseComparisonResult`,
`BaseConditionSummary`, `PairwiseResult`, `ANOVAResult`) for custom
comparison results, and the shared helpers from `analyses/shared/` for
multi-run orchestration and formatting.

## See Also

- {doc}`../tutorials/extend_analyses` — End-to-end walkthrough
- {doc}`../how_to/extend_analyses` — Task-specific recipes
- {doc}`../reference/analysis_plugin_api` — Full API reference
- {doc}`architecture` — Overall system architecture
