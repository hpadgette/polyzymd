"""Pure metadata reducer helpers for scalar analysis payloads."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Any


def _present(values: Sequence[Any]) -> list[Any]:
    """Return non-None values in input order."""
    return [value for value in values if value is not None]


def reduce_first_non_none(values: Sequence[Any]) -> Any:
    """Return first non-None value or None.

    Parameters
    ----------
    values : Sequence[Any]
        Candidate values.

    Returns
    -------
    Any
        First non-None value, otherwise None.
    """
    for value in values:
        if value is not None:
            return value
    return None


def reduce_all_non_none(values: Sequence[Any]) -> bool | None:
    """Return True if all present values are truthy.

    Parameters
    ----------
    values : Sequence[Any]
        Candidate values where None is treated as missing.

    Returns
    -------
    bool | None
        None when all values are None, else ``all(bool(v) for v in present)``.
    """
    present = _present(values)
    if len(present) == 0:
        return None
    return all(bool(value) for value in present)


def reduce_any_non_none(values: Sequence[Any]) -> bool | None:
    """Return True if any present value is truthy.

    Parameters
    ----------
    values : Sequence[Any]
        Candidate values where None is treated as missing.

    Returns
    -------
    bool | None
        None when all values are None, else ``any(bool(v) for v in present)``.
    """
    present = _present(values)
    if len(present) == 0:
        return None
    return any(bool(value) for value in present)


def reduce_mean_skip_none(values: Sequence[Any]) -> float | None:
    """Return mean of finite numeric values.

    Non-finite values (NaN, ±Inf) and ``None`` are ignored. Returns ``None``
    when all entries are missing or non-finite.
    """
    present = [
        float(value)
        for value in _present(values)
        if isinstance(value, int | float) and math.isfinite(float(value))
    ]
    if len(present) == 0:
        return None
    return float(statistics.fmean(present))


def reduce_median_skip_none(values: Sequence[Any]) -> float | None:
    """Return median of finite numeric values.

    Non-finite values (NaN, ±Inf) and ``None`` are ignored. Returns ``None``
    when all entries are missing or non-finite.
    """
    present = [
        float(value)
        for value in _present(values)
        if isinstance(value, int | float) and math.isfinite(float(value))
    ]
    if len(present) == 0:
        return None
    return float(statistics.median(present))


def reduce_max_skip_none(values: Sequence[Any]) -> float | None:
    """Return maximum of finite numeric values.

    Non-finite values (NaN, ±Inf) and ``None`` are ignored. Returns ``None``
    when all entries are missing or non-finite.
    """
    present = [
        float(value)
        for value in _present(values)
        if isinstance(value, int | float) and math.isfinite(float(value))
    ]
    if len(present) == 0:
        return None
    return float(max(present))


def reduce_min_skip_none(values: Sequence[Any]) -> float | None:
    """Return minimum of finite numeric values.

    Non-finite values (NaN, ±Inf) and ``None`` are ignored. Returns ``None``
    when all entries are missing or non-finite.
    """
    present = [
        float(value)
        for value in _present(values)
        if isinstance(value, int | float) and math.isfinite(float(value))
    ]
    if len(present) == 0:
        return None
    return float(min(present))


def reduce_sum_skip_none(values: Sequence[Any]) -> float | None:
    """Return sum of finite numeric values.

    Non-finite values (NaN, ±Inf) and ``None`` are ignored. Returns ``None``
    when all entries are missing or non-finite.
    """
    present = [
        float(value)
        for value in _present(values)
        if isinstance(value, int | float) and math.isfinite(float(value))
    ]
    if len(present) == 0:
        return None
    return float(sum(present))


def reduce_list_keep_order(values: Sequence[Any]) -> list[Any]:
    """Return all values in original order, including None."""
    return list(values)


_REDUCERS = {
    "first": reduce_first_non_none,
    "all": reduce_all_non_none,
    "any": reduce_any_non_none,
    "mean": reduce_mean_skip_none,
    "median": reduce_median_skip_none,
    "max": reduce_max_skip_none,
    "min": reduce_min_skip_none,
    "sum": reduce_sum_skip_none,
    "list": reduce_list_keep_order,
}


def reduce_metadata_fields(
    items: Sequence[Mapping[str, Any]], rules: Mapping[str, str]
) -> dict[str, Any]:
    """Reduce metadata fields across item mappings.

    Parameters
    ----------
    items : Sequence[Mapping[str, Any]]
        Per-replicate metadata mappings.
    rules : Mapping[str, str]
        Field reducer map using supported names:
        ``first``, ``all``, ``any``, ``mean``, ``median``, ``max``,
        ``min``, ``sum``, ``list``.

    Returns
    -------
    dict[str, Any]
        Reduced metadata dictionary.

    Raises
    ------
    ValueError
        If a reducer name is unknown.
    """
    reduced: dict[str, Any] = {}
    for field, rule_name in rules.items():
        reducer = _REDUCERS.get(rule_name)
        if reducer is None:
            raise ValueError(
                f"Unknown metadata reducer {rule_name!r} for field {field!r}. "
                f"Known reducers: {sorted(_REDUCERS)}"
            )
        values = [item.get(field) for item in items]
        reduced[field] = reducer(values)
    return reduced
