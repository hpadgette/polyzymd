# Extending the Analysis Framework

This landing page points to the Diataxis-organized pages that together cover
how to add a new analysis plugin to PolyzyMD.

Each plugin is a self-contained package under
`src/polyzymd/analyses/<name>/`. You implement the science (compute,
aggregate) and the framework handles discovery, iteration, result saving,
comparison statistics, and CLI wiring.

## Where to start

:::{list-table}
:header-rows: 1
:widths: 20 30 50

* - Mode
  - Page
  - Use when...
* - Tutorial
  - {doc}`../tutorials/extend_analyses`
  - You are writing your first plugin and want a guided, end-to-end walkthrough.
* - How-To
  - {doc}`../how_to/extend_analyses`
  - You know the framework and need a specific recipe (filter conditions,
    testing strategy, extracting `_plotters.py`, CLI formatting).
* - Reference
  - {doc}`../reference/analysis_plugin_api`
  - You need exact API contracts — method signatures, context object fields,
    shared utility lookups, `comparison.yaml` schema.
* - Explanation
  - {doc}`../explanation/analysis_plugin_design`
  - You want to understand the design, the locality-over-DRY philosophy, and
    common anti-patterns to avoid.
:::

```{note}
All four pages are kept in sync with the plugin system as it evolves. If you
were linked here from a plugin's how-to guide, the tutorial and reference are
probably what you want.
```

## Scaffold a Plugin

The fastest path to a working plugin is the scaffold command:

```bash
# Default: dict-based results (simplest starting point)
polyzymd new-analysis my_analysis

# Typed Pydantic result models (better for complex analyses)
polyzymd new-analysis my_analysis --style pydantic
```

Then jump into {doc}`../tutorials/extend_analyses` to walk through what the
scaffold produced.
