# Write Your First Analysis Plugin

This tutorial walks you end-to-end through writing a new PolyzyMD analysis
plugin. By the end you will have a working `solvent_contacts` plugin that
computes per-replicate metrics, aggregates across replicates, compares
conditions, generates figures, and displays results on the CLI.

```{note}
This is a **guided walkthrough**. If you already know the plugin system and
need to look something up, go to
{doc}`../reference/analysis_plugin_api` instead. For task-specific recipes,
see {doc}`../how_to/extend_analyses`.
```

## Prerequisites

- A working pixi environment: `pixi install -e build`
- Basic familiarity with Pydantic v2 `BaseModel`
- Understanding of the PolyzyMD chain convention (A=protein, B=substrate,
  C=polymer)

## How the Plugin System Works

Every analysis in PolyzyMD is a single class that subclasses `Analysis` and
lives in a package under `src/polyzymd/analyses/<name>/`. The framework
discovers plugins automatically — no registry edits, no imports, no
boilerplate. You drop a package, and the CLI can run it.

The lifecycle for each analysis is:

```text
For each condition:
  For each replicate:
    result = compute_replicate(ctx, replicate)       # your code
  aggregated = aggregate(ctx, [replicate_results])   # your code

filter_conditions(conditions)  →  filtered list
compare(ctx)                   →  ComparisonResult
plot(ctx)                      →  [figure paths]
format(result, "text")         →  CLI output string
```

You implement the science (compute, aggregate). The framework provides
discovery, replicate iteration, result saving, comparison statistics, and CLI
wiring.

For the full method-by-method contract (signatures, when each is called, what
to return), see {doc}`../reference/analysis_plugin_api`.

## Scaffold the Plugin

The fastest way to start is the scaffold command. It creates the plugin
package and a matching test file in one step:

```bash
# Default: dict-based results (simplest starting point)
polyzymd new-analysis solvent_contacts

# Typed Pydantic result models (better for complex analyses)
polyzymd new-analysis solvent_contacts --style pydantic
```

The `--style` flag controls how results are structured:

- **`dict`** (default) — Uses plain dicts for replicate/aggregated results.
  No result model classes needed. Best for getting started quickly.
- **`pydantic`** — Generates typed `ReplicateResult` and `AggregatedResult`
  Pydantic models with `AggregatedResultClass`. Better when you need
  validation, IDE autocomplete, or NPZ sidecar storage.

See {ref}`return-types` in the reference for a side-by-side comparison.

```{important}
The `SolventContactsAnalysis` implementation below is a walkthrough example
for a hypothetical `solvent_contacts` plugin name that does not collide with
built-in plugins.
```

## The Complete Example

Here is a single, complete plugin file that uses real framework utilities.
This is the pattern you should follow for new analyses.

Create `src/polyzymd/analyses/solvent_contacts/__init__.py` either by running
the scaffold or by writing it manually:

```python
"""Solvent contacts analysis plugin."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, ClassVar, Sequence

import numpy as np
from pydantic import BaseModel, Field

from polyzymd.analyses.base import (
    AggregateContext,
    Analysis,
    MetricValue,
    PlotContext,
    ReplicateContext,
)
from polyzymd.analyses.shared import TrajectoryLoader, convert_time, parse_time_string
from polyzymd.analyses.stats import format_scalar_comparison

logger = logging.getLogger(__name__)


class SolventContactsAnalysis(Analysis):
    """Solvent contacts around a selected protein region."""

    name: ClassVar[str] = "solvent_contacts"

    class Settings(BaseModel):
        """Settings for solvent contact-fraction analysis.

        Attributes
        ----------
        selection : str
            MDAnalysis selection string for target atoms
        solvent_selection : str
            MDAnalysis selection for solvent atoms used in contacts
        cutoff : float
            Contact cutoff distance in Angstrom
        """

        selection: str = Field(
            default="protein and name CA",
            description="MDAnalysis atom selection for target atoms",
        )
        solvent_selection: str = Field(
            default="resname HOH and name O",
            description="MDAnalysis atom selection for solvent contact atoms",
        )
        cutoff: float = Field(
            default=4.5,
            gt=0,
            description="Distance cutoff in Angstrom for a contact",
        )

    def compute_replicate(self, ctx: ReplicateContext, replicate: int) -> dict[str, Any]:
        """Compute solvent contact fraction for one replicate.

        Uses TrajectoryLoader for topology discovery, trajectory segment
        daisy-chaining, and equilibration frame skipping
        """
        # Lazy-import heavy third-party dependency
        import MDAnalysis as mda  # noqa: F401
        from MDAnalysis.analysis.distances import distance_array

        loader = TrajectoryLoader(ctx.sim_config)
        u = loader.load_universe(replicate)

        eq_value, eq_unit = parse_time_string(ctx.equilibration)
        timestep_ps = loader.get_timestep(replicate, unit="ps")
        eq_time_ps = convert_time(eq_value, eq_unit, "ps")
        start_frame = int(eq_time_ps / timestep_ps)

        target_atoms = u.select_atoms(ctx.settings.selection)
        solvent_atoms = u.select_atoms(ctx.settings.solvent_selection)
        contact_fractions = []
        for _ts in u.trajectory[start_frame:]:
            if len(target_atoms) == 0 or len(solvent_atoms) == 0:
                contact_fractions.append(0.0)
                continue
            dists = distance_array(target_atoms.positions, solvent_atoms.positions)
            contact_pairs = np.sum(dists <= ctx.settings.cutoff)
            normalizer = len(target_atoms) * len(solvent_atoms)
            contact_fractions.append(float(contact_pairs / normalizer))

        return {
            "mean_contact_fraction": float(np.mean(contact_fractions)),
            "std_contact_fraction": float(np.std(contact_fractions)),
            "n_frames": len(contact_fractions),
            "replicate": replicate,
        }

    def aggregate(self, ctx: AggregateContext, results: Sequence[Any]) -> dict[str, Any]:
        """Average contact fraction across replicates with SEM."""
        values = [r["mean_contact_fraction"] for r in results]
        return {
            "mean_contact_fraction": float(np.mean(values)),
            "sem_contact_fraction": float(np.std(values, ddof=1) / np.sqrt(len(values))),
            "replicate_values": values,
        }

    def extract_metrics(self, summary: Any) -> dict[str, MetricValue]:
        """Expose contact fraction as scalar metric for default comparison."""
        return {
            "mean_contact_fraction": MetricValue(
                name="mean_contact_fraction",
                mean=summary["mean_contact_fraction"],
                sem=summary["sem_contact_fraction"],
                replicate_values=summary["replicate_values"],
                higher_is_better=False,
                direction_labels=("more exposed", "unchanged", "more shielded"),
            )
        }

    def plot(self, ctx: PlotContext) -> list[Path]:
        """Generate a contact-fraction bar chart comparing conditions."""
        import matplotlib.pyplot as plt

        from polyzymd.analyses.shared import apply_axis_style, get_colors, get_theme, save_figure

        # Use the base class helper to gather per-condition paths
        data, labels = self._build_plot_data(ctx)
        if not labels:
            return []

        # Load aggregated results for each condition
        plot_labels = []
        means = []
        sems = []
        for label in labels:
            if label not in data or label == "__meta__":
                continue
            agg_dir = data[label]["aggregated_dir"]
            summary = self._load_aggregated_result(agg_dir)
            if summary is None:
                continue
            plot_labels.append(label)
            means.append(summary["mean_contact_fraction"])
            sems.append(summary["sem_contact_fraction"])

        if not plot_labels:
            return []

        # Use shared plotting utilities for consistent theming
        plot_settings = ctx.plot_settings
        theme = get_theme(plot_settings)
        colors = get_colors(len(plot_labels), plot_settings)

        fig, ax = plt.subplots(figsize=(8, 5))
        ax.bar(plot_labels, means, yerr=sems, capsize=5, color=colors[: len(plot_labels)])
        apply_axis_style(
            ax,
            plot_settings,
            title="Solvent Contact Fraction Across Conditions",
            ylabel="Contact fraction",
        )

        output_path = ctx.output_dir / "solvent_contacts_comparison.png"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        save_figure(fig, output_path, plot_settings)
        plt.close(fig)
        return [output_path]

    def format(self, result: Any, output_format: str = "text") -> str:
        """Format comparison result for CLI display."""
        from polyzymd.analyses.base import ComparisonResult

        if isinstance(result, ComparisonResult):
            return format_scalar_comparison(
                result,
                title="Solvent Contacts Comparison",
                metric_label="Mean contact fraction",
                metric_unit="",
                metric_key="mean_contact_fraction",
                output_format=output_format,
                higher_is_better=False,
            )
        return super().format(result, output_format)
```

That file is now discoverable, runnable through compare workflows, and
compatible with default framework formatting and statistics.

## Verify the Plugin Works

Check that the framework sees your plugin:

```bash
pixi run -e build python -c \
  "from polyzymd.analyses import list_analyses; print('solvent_contacts' in list_analyses())"
```

You should see `True`. If not, make sure your file is at
`src/polyzymd/analyses/solvent_contacts/__init__.py` and the class subclasses
`Analysis`.

## Next Steps

- **Write tests** — see
  {ref}`testing-your-plugin` in the how-to guide for a reliable layered
  strategy with mocked trajectories.
- **Filter inapplicable conditions** — if your analysis requires optional
  molecular components (e.g., polymer), add a `filter_conditions()` override:
  see {ref}`filter-conditions` in the how-to guide.
- **Customize plot styling** — see
  {ref}`plotcontext-plot-settings` in the reference.
- **Choose dict vs Pydantic result models** — see {ref}`return-types` in
  the reference.
- **Avoid common mistakes** — see
  {doc}`../explanation/analysis_plugin_design` for anti-patterns and the
  shared-infrastructure philosophy.

## See Also

- {doc}`../reference/analysis_plugin_api` — Full API reference
- {doc}`../how_to/extend_analyses` — Task-specific recipes
- {doc}`../explanation/analysis_plugin_design` — Design philosophy
- {doc}`../explanation/architecture` — Overall system architecture
- {doc}`../explanation/analysis_statistics_best_practices` — Autocorrelation
  and uncertainty
