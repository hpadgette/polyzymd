"""Shared utilities for compare subcommands in ``polyzymd.cli``.

Provides decorators and helper functions that reduce boilerplate across
the ``polyzymd compare`` subcommands (run, run-all, plot-all).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import click
import yaml
from pydantic import ValidationError

if TYPE_CHECKING:
    from polyzymd.config.comparison import ComparisonConfig


def common_compare_options(func):
    """Decorator adding shared Click options for compare subcommands.

    Adds: -f/--file, --eq-time, --format, -o/--output, -q/--quiet, --debug

    Note: --recompute is NOT included because exposure uses two separate
    recompute flags (--recompute-sasa, --recompute-exposure).
    """
    # Build up the decorated function directly — Click's ``@option`` decorators
    # mutate the function's ``__click_params__`` in place, so no ``wrapper``
    # shim is needed.  Apply in reverse order so ``-f/--file`` appears first
    # in ``--help`` output.
    func = click.option(
        "--debug",
        is_flag=True,
        help="Enable DEBUG logging for troubleshooting.",
    )(func)
    func = click.option(
        "-q",
        "--quiet",
        is_flag=True,
        help="Suppress INFO messages, show warnings/errors only.",
    )(func)
    func = click.option(
        "-o",
        "--output",
        "output_path",
        type=click.Path(path_type=Path),
        default=None,
        help="Save output to file. JSON comparison results are cached under comparison/.",
    )(func)
    func = click.option(
        "--format",
        "output_format",
        type=click.Choice(["table", "markdown", "json"]),
        default="table",
        help="Output format: table (default), markdown, or json.",
    )(func)
    func = click.option(
        "--eq-time",
        default=None,
        help="Override equilibration time (e.g., '10ns', '5000ps').",
    )(func)
    func = click.option(
        "-f",
        "--file",
        "config_file",
        type=click.Path(path_type=Path),
        default="comparison.yaml",
        help="Path to comparison.yaml config file.",
    )(func)
    return func


def load_comparison_config(config_file: Path) -> ComparisonConfig:
    """Load and return a ComparisonConfig, raising ClickException on error.

    Checks file existence with a friendly error message, then loads
    via ComparisonConfig.from_yaml(). Raises click.ClickException on errors.

    Parameters
    ----------
    config_file : Path
        Path to the comparison.yaml config file.

    Returns
    -------
    ComparisonConfig
        The loaded configuration object.
    """
    from polyzymd.config.comparison import ComparisonConfig

    config_file = Path(config_file).resolve()
    if not config_file.exists():
        raise click.ClickException(
            f"Config file not found: {config_file}\n"
            "Run 'polyzymd compare init -n <name>' to create a comparison project."
        )

    click.echo(f"Loading config: {config_file}")
    try:
        config = ComparisonConfig.from_yaml(config_file)
    except FileNotFoundError as e:
        raise click.ClickException(
            f"{e}\nRun 'polyzymd compare init -n <name>' to create a comparison project."
        )
    except (yaml.YAMLError, ValidationError, ValueError) as e:
        raise click.ClickException(f"Error loading config: {e}") from e

    return config


def validate_and_report(config) -> bool:
    """Validate config and print errors if any.

    Calls config.validate_config() and raises a ClickException
    if there are errors.

    Parameters
    ----------
    config : ComparisonConfig
        The configuration to validate.

    Returns
    -------
    bool
        True if validation passed (no errors).
    """
    errors = config.validate_config()
    if errors:
        msg = "Configuration errors:\n" + "\n".join(f"  - {e}" for e in errors)
        raise click.ClickException(msg)
    return True
