# Extend the Analysis Framework (How-To)

Task-oriented recipes for plugin authors. Each section solves one specific
problem. If you are writing your first plugin, start with
{doc}`../tutorials/extend_analyses` instead.

(filter-conditions)=
## Exclude inapplicable conditions with `filter_conditions()`

Use `filter_conditions()` when your analysis cannot run **at all** on some
conditions. The framework calls it **before** dispatching any
`compute_replicate()` or `aggregate()` jobs, so excluded conditions have zero
work done.

**Typical case:** polymer-specific analyses. If the comparison includes a
"No Polymer (Control)" condition, analyses like contacts, exposure,
`polymer_affinity`, and `polymer_bridging` must skip it because there are no
polymer atoms to analyse.

**Canonical pattern** (check `sim_config.polymers`, fail-open on errors):

```python
from polyzymd.analyses.base import Condition


def filter_conditions(
    self,
    conditions: list[Condition],
    settings: "BaseModel | None" = None,
) -> list[Condition]:
    """Exclude conditions without polymer."""
    valid: list[Condition] = []
    for cond in conditions:
        try:
            sim_config = cond.sim_config
            polymers = getattr(sim_config, "polymers", None)
            has_polymer = polymers is not None and getattr(polymers, "enabled", True)
            if not has_polymer:
                logger.info("Excluding '%s': no polymer configured", cond.label)
                continue
            valid.append(cond)
        except (AttributeError, ValueError, KeyError, OSError) as e:
            logger.warning("Error checking '%s': %s — including anyway", cond.label, e)
            valid.append(cond)  # fail-open
    return valid
```

**Key rules:**

- Always **fail-open** on unexpected errors — include the condition rather
  than crashing the entire comparison.
- Log excluded conditions at `INFO` level so users can see what was skipped.
- The `settings` parameter carries the resolved plugin `Settings` instance.
  Use it if your exclusion logic depends on user-configurable selections
  (e.g., a custom polymer selection string).

**Existing implementations:** `contacts`, `exposure`, `polymer_affinity`,
and `polymer_bridging` all implement `filter_conditions()`.
`binding_free_energy` has a no-op override (intentionally keeps all
conditions).

```{tip}
If only **some** sub-computations within your analysis are inapplicable — not
the entire analysis — use graceful empty-selection handling inside
`compute_replicate()` instead. See the next section.
```

## Handle partially-applicable conditions in `compute_replicate()`

Sometimes an analysis is valid for a condition overall, but specific
sub-computations within it are not. In that case, **don't exclude the entire
condition** — instead, handle empty `AtomGroup` selections gracefully inside
`compute_replicate()`.

**Example:** The `hydrogen_bonds` plugin computes H-bonds between multiple
group pairs (protein–protein, protein–polymer, protein–substrate). For a
"No Polymer" control, protein–protein H-bonds are still meaningful, but
protein–polymer H-bonds are not because there are no polymer atoms. Rather
than excluding the condition entirely (which would lose the protein–protein
data), the plugin:

1. Detects that the "polymer" group selection matched zero atoms.
2. Logs a warning: `"Group 'polymer' selection 'chainid C' matched no atoms
   — will skip summaries using it"`.
3. Produces **zero-filled placeholder results** for summaries involving that
   empty group (e.g., 0 H-bonds, 0.0 occupancy). This is scientifically
   correct — zero protein–polymer H-bonds is the ground truth when no
   polymer is present.
4. Computes normally for summaries that don't involve the empty group
   (protein–protein H-bonds still run).

```python
# Pattern: graceful empty-selection handling (from hydrogen_bonds)
for group_name, selection_str in settings.groups.items():
    atom_group = u.select_atoms(selection_str)
    if len(atom_group) == 0:
        if settings.allow_empty_groups:
            logger.warning(
                "Group '%s' selection '%s' matched no atoms — will skip summaries using it",
                group_name,
                selection_str,
            )
        else:
            raise ValueError(
                f"Group '{group_name}' selection '{selection_str}' matched no atoms."
            )
```

**When to use which pattern:**

| Situation | Pattern | Example |
|-----------|---------|---------|
| Entire analysis is meaningless for a condition | `filter_conditions()` | Polymer–protein contacts with no polymer |
| Some sub-computations are invalid, others are valid | Graceful empty-selection handling | H-bonds: protein–protein valid, protein–polymer not |
| Analysis works for all conditions | Neither (use defaults) | RMSF, RMSD, secondary structure |

## Load aggregated results in `plot()`

`PlotContext` provides paths and conditions but does **not** carry pre-loaded
aggregated results. The recommended approach is to use `_build_plot_data()` to
collect per-condition paths, then `_load_aggregated_result()` to load each
condition's data:

```python
from pathlib import Path

from polyzymd.analyses.base import PlotContext


def plot(self, ctx: PlotContext) -> list[Path]:
    import matplotlib.pyplot as plt

    data, labels = self._build_plot_data(ctx)
    for label in labels:
        if label not in data or label == "__meta__":
            continue
        agg_dir = data[label]["aggregated_dir"]
        summary = self._load_aggregated_result(agg_dir)
        if summary is not None:
            # summary is a dict or AggregatedResultClass instance
            # ... plot data from summary ...
            pass

    return []
```

You can also loop through `ctx.conditions` directly for fine-grained control:

```python
def plot(self, ctx: PlotContext) -> list[Path]:
    import matplotlib.pyplot as plt

    for cond in ctx.conditions:
        agg_dir = ctx.analysis_dirs[cond.label] / "aggregated"
        summary = self._load_aggregated_result(agg_dir)
        if summary is not None:
            # ... plot data from summary ...
            pass

    return []
```

`_load_aggregated_result()` looks for `result.json` in the aggregated
directory, falling back to the most recent `*.json` file. It deserializes
using `AggregatedResultClass` if set, otherwise `json.loads()`. Returns `None`
if no result file is found.

```{warning}
Do not bypass `_load_aggregated_result()` with custom file parsing unless your
plugin requires a non-standard storage format. The helper already handles both
dict and model-based deserialization behavior.
```

## Format CLI output with `format_scalar_comparison()`

For analyses using the default comparison path, `format_scalar_comparison()`
from `analyses.stats` produces formatted tables with rankings, effect sizes,
and significance stars:

```python
from typing import Any

from polyzymd.analyses.base import ComparisonResult
from polyzymd.analyses.stats import format_scalar_comparison


def format(self, result: Any, output_format: str = "text") -> str:
    if isinstance(result, ComparisonResult):
        return format_scalar_comparison(
            result,
            title="My Analysis Comparison",
            metric_label="My Metric",
            metric_unit="Å",
            metric_key="my_metric",
            output_format=output_format,
            higher_is_better=True,
        )
    return super().format(result, output_format)
```

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `result` | `ComparisonResult` | The result to format |
| `title` | `str` | Display title (for example, `"RMSF Comparison"`) |
| `metric_label` | `str` | Human-readable metric name for table headers |
| `metric_unit` | `str` | Unit string appended to values (for example, `"Å"`) |
| `metric_key` | `str \| None` | Key prefix in `ConditionSummary` extra fields; auto-detected if `None` |
| `output_format` | `str` | `"text"`, `"markdown"`, or `"json"` |
| `higher_is_better` | `bool` | Affects interpretation wording |

(plotters-extraction)=
## Extract plotting to `_plotters.py`

As a plugin grows, its `plot()` method may accumulate many helper functions.
Established plugins extract these into a `_plotters.py` module within the
plugin package:

```text
analyses/rmsf/
├── __init__.py      # Analysis lifecycle (compute, aggregate, compare, plot)
├── _plotters.py     # Plotting functions called by plot()
├── _results.py      # Result models
└── ...
```

The `plot()` method in `__init__.py` delegates to functions in `_plotters.py`:

```python
from ._plotters import plot_comparison_bars, plot_per_residue

def plot(self, ctx: PlotContext) -> list[Path]:
    data, labels = self._build_plot_data(ctx)
    paths = []
    paths.append(plot_comparison_bars(data, labels, ctx.output_dir, ctx.plot_settings))
    paths.append(plot_per_residue(data, labels, ctx.output_dir, ctx.plot_settings))
    return [p for p in paths if p is not None]
```

**When to extract:** Consider extracting when your plugin has 3+ plot
functions or `__init__.py` exceeds ~500 lines. For simple plugins (like
`catalytic_triad/`), keeping plotting inline is fine.

**All 6 established plugins have `_plotters.py`:** rmsf, secondary_structure,
distances, contacts, catalytic_triad, hydrogen_bonds.

(testing-your-plugin)=
## Test your plugin

### Test file naming

Name your test file `tests/analyses/plugins/test_<name>.py` (for example,
`tests/analyses/plugins/test_solvent_contacts.py`).

### Testing strategy

A reliable test suite for plugins usually combines:

- discovery and class-contract tests (`name`, `Settings`, discovery)
- pure logic tests (`extract_metrics`, `aggregate`)
- isolated compute tests (`compute_replicate` with mocked trajectory loader)
- filesystem-backed integration tests for `compare()` and `plot()`

This layering keeps tests fast while still validating framework integration.

### Basic tests (discovery, settings, metrics)

These tests use no trajectory data and verify the plugin integrates with the
framework:

```python
from polyzymd.analyses import get_analysis, list_analyses
from polyzymd.analyses.base import MetricValue


class TestSolventContactsDiscovery:
    """Test that the plugin is discoverable."""

    def test_discovered(self):
        assert "solvent_contacts" in list_analyses()

    def test_class_variables(self):
        cls = get_analysis("solvent_contacts")
        assert cls.name == "solvent_contacts"
        assert hasattr(cls, "Settings")

    def test_settings_defaults(self):
        cls = get_analysis("solvent_contacts")
        settings = cls.Settings()
        assert settings.selection == "protein and name CA"


class TestSolventContactsMetrics:
    """Test metric extraction for default comparison."""

    def test_extract_metrics(self):
        cls = get_analysis("solvent_contacts")
        analysis = cls()
        summary = {
            "mean_contact_fraction": 0.142,
            "sem_contact_fraction": 0.010,
            "replicate_values": [0.136, 0.148],
        }
        metrics = analysis.extract_metrics(summary)
        assert "mean_contact_fraction" in metrics
        assert isinstance(metrics["mean_contact_fraction"], MetricValue)
        assert metrics["mean_contact_fraction"].higher_is_better is False
```

### Testing `compute_replicate()` with mocked trajectories

`compute_replicate()` requires MDAnalysis and trajectory files. Mock
`TrajectoryLoader` at the module level to test compute logic without real
trajectory data:

```python
from pathlib import Path
from unittest.mock import MagicMock, patch

from polyzymd.analyses import get_analysis
from polyzymd.analyses.base import Condition, ReplicateContext


class TestSolventContactsCompute:
    """Test compute_replicate with mocked trajectories."""

    @patch("polyzymd.analyses.solvent_contacts.TrajectoryLoader")
    def test_computes_metric(self, mock_loader_cls, tmp_path):
        cls = get_analysis("solvent_contacts")
        analysis = cls()
        settings = cls.Settings()

        mock_loader = MagicMock()
        mock_loader_cls.return_value = mock_loader

        mock_universe = MagicMock()
        mock_target = MagicMock()
        mock_target.__len__.return_value = 10
        mock_target.positions = [[0.0, 0.0, 0.0]] * 10
        mock_solvent = MagicMock()
        mock_solvent.__len__.return_value = 20
        mock_solvent.positions = [[1.0, 1.0, 1.0]] * 20
        mock_universe.select_atoms.side_effect = [mock_target, mock_solvent]

        mock_trajectory = MagicMock()
        mock_trajectory.__getitem__.return_value = range(50)
        mock_universe.trajectory = mock_trajectory

        mock_loader.load_universe.return_value = mock_universe
        mock_loader.get_timestep.return_value = 10.0

        condition = Condition(
            label="Test",
            config_path=Path("/fake/config.yaml"),
            replicates=(1,),
            sim_config=MagicMock(),
        )
        ctx = ReplicateContext(
            condition=condition,
            replicate=1,
            sim_config=condition.sim_config,
            output_dir=tmp_path / "run_1",
            equilibration="0ns",
            recompute=True,
            settings=settings,
        )

        result = analysis.compute_replicate(ctx, replicate=1)
        assert "mean_contact_fraction" in result
        assert result["mean_contact_fraction"] >= 0
        assert result["replicate"] == 1
```

Note the patch target:
`@patch("polyzymd.analyses.solvent_contacts.TrajectoryLoader")`. This works
because `TrajectoryLoader` is imported at module level in
`solvent_contacts/__init__.py`.

### Testing `aggregate()`

Aggregation takes plain data and needs no trajectory mocks:

```python
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np

from polyzymd.analyses import get_analysis
from polyzymd.analyses.base import AggregateContext, Condition


class TestSolventContactsAggregate:
    """Test aggregation across replicates."""

    def test_aggregate(self, tmp_path):
        cls = get_analysis("solvent_contacts")
        analysis = cls()
        settings = cls.Settings()

        condition = Condition(
            label="Test",
            config_path=Path("/fake/config.yaml"),
            replicates=(1, 2, 3),
            sim_config=MagicMock(),
        )
        ctx = AggregateContext(
            condition=condition,
            replicates=(1, 2, 3),
            output_dir=tmp_path / "aggregated",
            equilibration="10ns",
            settings=settings,
        )

        results = [
            {"mean_contact_fraction": 0.12, "replicate": 1},
            {"mean_contact_fraction": 0.10, "replicate": 2},
            {"mean_contact_fraction": 0.11, "replicate": 3},
        ]

        agg = analysis.aggregate(ctx, results)
        expected_mean = np.mean([0.12, 0.10, 0.11])
        assert abs(agg["mean_contact_fraction"] - expected_mean) < 1e-10
        assert agg["replicate_values"] == [0.12, 0.10, 0.11]
```

### Testing `compare()` with filesystem-backed aggregated results

`compare()` reads condition-specific result files from analysis directories, so
tests should construct realistic filesystem layout with `result.json` files and
a `ComparisonContext`:

```python
import json
from pathlib import Path
from unittest.mock import MagicMock

from polyzymd.analyses import get_analysis
from polyzymd.analyses.base import ComparisonContext, Condition


class TestCompare:
    def test_compare_two_conditions(self, tmp_path):
        cls = get_analysis("solvent_contacts")
        analysis = cls()

        # Set up filesystem with aggregated results
        for label, value in [("WT", 0.12), ("Mutant", 0.18)]:
            agg_dir = tmp_path / label / "solvent_contacts" / "aggregated"
            agg_dir.mkdir(parents=True)
            (agg_dir / "result.json").write_text(
                json.dumps(
                    {
                        "mean_contact_fraction": value,
                        "sem_contact_fraction": 0.01,
                        "replicate_values": [value - 0.01, value + 0.01],
                    }
                ),
                encoding="utf-8",
            )

        conditions = [
            Condition(
                label="WT",
                config_path=Path("/fake"),
                replicates=(1, 2),
                sim_config=MagicMock(),
            ),
            Condition(
                label="Mutant",
                config_path=Path("/fake"),
                replicates=(1, 2),
                sim_config=MagicMock(),
            ),
        ]

        ctx = ComparisonContext(
            name="test",
            conditions=conditions,
            excluded_conditions=[],
            control_label="WT",
            analysis_dirs={
                "WT": tmp_path / "WT" / "solvent_contacts",
                "Mutant": tmp_path / "Mutant" / "solvent_contacts",
            },
            results_dir=tmp_path / "results",
            equilibration="10ns",
            settings=cls.Settings(),
            recompute=True,
        )

        result = analysis.compare(ctx)
        assert result is not None
```

```{tip}
This style of test is robust because it validates the same on-disk contract
used by real compare runs (`<condition>/<analysis>/aggregated/result.json`).
```

### Matplotlib backend in CI/headless tests

When testing plot code in CI or headless environments, force a non-interactive
backend before importing `matplotlib.pyplot`:

```python
import matplotlib

matplotlib.use("Agg")  # headless backend for CI / testing
import matplotlib.pyplot as plt
```

This avoids backend/display errors and keeps plotting tests deterministic.

Run tests with:

```bash
pixi run -e build pytest tests/analyses/plugins/test_solvent_contacts.py -v
```

## See Also

- {doc}`../tutorials/extend_analyses` — End-to-end walkthrough
- {doc}`../reference/analysis_plugin_api` — Full API reference
- {doc}`../explanation/analysis_plugin_design` — Design philosophy and
  anti-patterns
