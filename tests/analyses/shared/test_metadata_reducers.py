"""Tests for metadata reducer helpers."""

from __future__ import annotations

import math

import pytest

from polyzymd.analyses.shared.metadata_reducers import (
    reduce_all_non_none,
    reduce_any_non_none,
    reduce_first_non_none,
    reduce_list_keep_order,
    reduce_max_skip_none,
    reduce_mean_skip_none,
    reduce_median_skip_none,
    reduce_metadata_fields,
    reduce_min_skip_none,
    reduce_sum_skip_none,
)


def test_reduce_first_non_none() -> None:
    assert reduce_first_non_none([None, None, "x", "y"]) == "x"
    assert reduce_first_non_none([None, None]) is None


def test_reduce_all_non_none() -> None:
    assert reduce_all_non_none([None, True, 1]) is True
    assert reduce_all_non_none([None, True, 0]) is False
    assert reduce_all_non_none([None, None]) is None


def test_reduce_any_non_none() -> None:
    assert reduce_any_non_none([None, False, 1]) is True
    assert reduce_any_non_none([None, False, 0]) is False
    assert reduce_any_non_none([None, None]) is None


def test_reduce_mean_skip_none() -> None:
    assert reduce_mean_skip_none([None, 1.0, 3.0]) == pytest.approx(2.0)
    assert reduce_mean_skip_none([None, None]) is None


def test_reduce_mean_skip_none_ignores_non_finite() -> None:
    assert reduce_mean_skip_none([None, math.nan, math.inf, 2.0, 4.0]) == pytest.approx(3.0)
    assert reduce_mean_skip_none([None, math.nan, math.inf, -math.inf]) is None


def test_reduce_median_skip_none() -> None:
    assert reduce_median_skip_none([None, 1.0, 7.0, 3.0]) == 3.0
    assert reduce_median_skip_none([None, None]) is None


def test_reduce_median_skip_none_ignores_non_finite() -> None:
    assert reduce_median_skip_none([None, math.nan, 1.0, 7.0, math.inf, 3.0]) == 3.0
    assert reduce_median_skip_none([None, math.nan, math.inf]) is None


def test_reduce_max_skip_none() -> None:
    assert reduce_max_skip_none([None, -1.0, 4.0]) == 4.0
    assert reduce_max_skip_none([None, None]) is None


def test_reduce_max_skip_none_ignores_non_finite() -> None:
    assert reduce_max_skip_none([None, math.nan, -1.0, math.inf, 4.0]) == 4.0
    assert reduce_max_skip_none([None, math.nan, math.inf]) is None


def test_reduce_min_skip_none() -> None:
    assert reduce_min_skip_none([None, -1.0, 4.0]) == -1.0
    assert reduce_min_skip_none([None, None]) is None


def test_reduce_min_skip_none_ignores_non_finite() -> None:
    assert reduce_min_skip_none([None, math.nan, -1.0, -math.inf, 4.0]) == -1.0
    assert reduce_min_skip_none([None, math.nan, -math.inf]) is None


def test_reduce_sum_skip_none() -> None:
    assert reduce_sum_skip_none([None, 1.5, 2.5]) == pytest.approx(4.0)
    assert reduce_sum_skip_none([None, None]) is None


def test_reduce_sum_skip_none_ignores_non_finite() -> None:
    assert reduce_sum_skip_none([None, 1.5, math.nan, 2.5, math.inf]) == pytest.approx(4.0)
    assert reduce_sum_skip_none([None, math.nan, math.inf, -math.inf]) is None


def test_reduce_list_keep_order() -> None:
    assert reduce_list_keep_order([1, None, 2]) == [1, None, 2]


def test_reduce_metadata_fields_dispatch() -> None:
    items = [
        {"a": 1.0, "b": True, "c": None, "d": "x"},
        {"a": 3.0, "b": False, "c": 2.0, "d": "y"},
        {"a": None, "b": True, "c": 4.0},
    ]
    rules = {
        "a": "mean",
        "b": "all",
        "c": "max",
        "d": "first",
        "e": "list",
    }
    reduced = reduce_metadata_fields(items, rules)
    assert reduced["a"] == pytest.approx(2.0)
    assert reduced["b"] is False
    assert reduced["c"] == 4.0
    assert reduced["d"] == "x"
    # missing field should map to Nones in order
    assert reduced["e"] == [None, None, None]


def test_reduce_metadata_fields_unknown_rule_raises() -> None:
    with pytest.raises(ValueError, match="Unknown metadata reducer"):
        reduce_metadata_fields(items=[{"x": 1}], rules={"x": "not_a_rule"})
