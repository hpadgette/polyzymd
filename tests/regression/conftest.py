"""Shared fixtures and helpers for regression tests.

Provides ``assert_matches_golden`` which compares a payload against a
committed JSON snapshot, with optional refresh via the
``POLYZYMD_UPDATE_GOLDEN=1`` environment variable.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import pytest

GOLDEN_DIR = Path(__file__).parent / "golden"


def _is_update_mode() -> bool:
    return os.environ.get("POLYZYMD_UPDATE_GOLDEN", "").strip() == "1"


def _coerce_for_json(value: Any) -> Any:
    """Recursively coerce numpy types and NaN/Inf into JSON-safe forms."""
    import numpy as np

    if isinstance(value, dict):
        return {k: _coerce_for_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_coerce_for_json(v) for v in value]
    if isinstance(value, np.ndarray):
        return _coerce_for_json(value.tolist())
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        f = float(value)
        if math.isnan(f):
            return "NaN"
        if math.isinf(f):
            return "Infinity" if f > 0 else "-Infinity"
        return f
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
    return value


def _values_equal(actual: Any, expected: Any, rtol: float, atol: float) -> bool:
    """Compare two coerced-JSON values with optional numeric tolerance."""
    if isinstance(actual, dict) and isinstance(expected, dict):
        if actual.keys() != expected.keys():
            return False
        return all(_values_equal(actual[k], expected[k], rtol, atol) for k in actual)
    if isinstance(actual, list) and isinstance(expected, list):
        if len(actual) != len(expected):
            return False
        return all(_values_equal(a, e, rtol, atol) for a, e in zip(actual, expected))
    if isinstance(actual, float) and isinstance(expected, float):
        if math.isnan(actual) and math.isnan(expected):
            return True
        if rtol == 0.0 and atol == 0.0:
            return actual == expected
        return math.isclose(actual, expected, rel_tol=rtol, abs_tol=atol)
    return actual == expected


def assert_matches_golden(
    name: str,
    payload: dict[str, Any],
    *,
    rtol: float = 0.0,
    atol: float = 0.0,
) -> None:
    """Compare ``payload`` to a stored golden JSON file.

    Parameters
    ----------
    name : str
        Golden file basename (without ``.json`` extension).
    payload : dict
        The data to compare. Will be JSON-coerced (numpy types handled,
        NaN encoded as the string ``"NaN"``).
    rtol, atol : float, optional
        Relative and absolute tolerance for float comparisons. Defaults to
        ``0.0`` (exact match) so that algorithmic drift is surfaced rather
        than silently absorbed. Set non-zero values only when a reviewed
        scientific tolerance has been documented.

    Behavior
    --------
    - If the golden file does not exist, the payload is written and the
      test passes with a warning. This is the only path in which goldens
      are created.
    - If ``POLYZYMD_UPDATE_GOLDEN=1`` is set, the golden is overwritten
      with the current payload and the test passes.
    - Otherwise the test fails on any mismatch, showing the first
      differing key path.
    """
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    path = GOLDEN_DIR / f"{name}.json"
    coerced = _coerce_for_json(payload)

    if _is_update_mode() or not path.exists():
        path.write_text(json.dumps(coerced, indent=2, sort_keys=True) + "\n")
        if not _is_update_mode():
            pytest.skip(
                f"Created new golden file {path.name}; re-run test to verify. "
                "Commit the golden file with a message describing the baseline."
            )
        return

    expected = json.loads(path.read_text())

    if not _values_equal(coerced, expected, rtol=rtol, atol=atol):
        # Build a readable diff by walking keys in lockstep.
        diffs = _find_diffs(coerced, expected, rtol=rtol, atol=atol)
        diff_str = "\n".join(
            f"  {path_}: actual={a!r} expected={e!r}" for path_, a, e in diffs[:10]
        )
        more = "" if len(diffs) <= 10 else f"\n  ... and {len(diffs) - 10} more differences"
        pytest.fail(
            f"Golden mismatch for {name}:\n{diff_str}{more}\n\n"
            f"Golden file: {path}\n"
            "If this drift is intentional and scientifically justified, refresh with:\n"
            "  POLYZYMD_UPDATE_GOLDEN=1 pixi run -e build pytest tests/regression/ -v\n"
            "and commit the updated golden with an explanatory message."
        )


def _find_diffs(
    actual: Any,
    expected: Any,
    *,
    rtol: float,
    atol: float,
    prefix: str = "",
) -> list[tuple[str, Any, Any]]:
    if isinstance(actual, dict) and isinstance(expected, dict):
        diffs: list[tuple[str, Any, Any]] = []
        for key in sorted(set(actual) | set(expected)):
            sub_prefix = f"{prefix}.{key}" if prefix else key
            if key not in actual:
                diffs.append((sub_prefix, "<missing>", expected[key]))
            elif key not in expected:
                diffs.append((sub_prefix, actual[key], "<missing>"))
            else:
                diffs.extend(
                    _find_diffs(actual[key], expected[key], rtol=rtol, atol=atol, prefix=sub_prefix)
                )
        return diffs
    if isinstance(actual, list) and isinstance(expected, list):
        diffs = []
        for i in range(max(len(actual), len(expected))):
            sub_prefix = f"{prefix}[{i}]"
            if i >= len(actual):
                diffs.append((sub_prefix, "<missing>", expected[i]))
            elif i >= len(expected):
                diffs.append((sub_prefix, actual[i], "<missing>"))
            else:
                diffs.extend(
                    _find_diffs(actual[i], expected[i], rtol=rtol, atol=atol, prefix=sub_prefix)
                )
        return diffs
    if _values_equal(actual, expected, rtol, atol):
        return []
    return [(prefix or "<root>", actual, expected)]
