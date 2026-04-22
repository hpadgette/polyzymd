"""Tests for shared entity-comparison template helpers."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from polyzymd.analyses.shared.entity_comparison import build_entity_comparison_bundle


@dataclass
class _Entity:
    mean: float
    values: list[float]


@dataclass
class _Summary:
    entities: dict[str, _Entity]

    def get_entity(self, label: str) -> _Entity:
        if label not in self.entities:
            raise KeyError(label)
        return self.entities[label]


def test_build_entity_bundle_generates_ranking_pairs_and_anova() -> None:
    """Template helper should assemble rankings, pairwise, and ANOVA outputs."""
    summaries = {
        "Control": _Summary({"run_a": _Entity(mean=2.0, values=[2.0, 2.1])}),
        "TreatA": _Summary({"run_a": _Entity(mean=1.8, values=[1.8, 1.9])}),
        "TreatB": _Summary({"run_a": _Entity(mean=2.4, values=[2.3, 2.5])}),
    }

    bundle = build_entity_comparison_bundle(
        summaries_by_label=summaries,
        configured_entities=["run_a"],
        get_entity=lambda summary, label: summary.get_entity(label),
        rank_value=lambda entity: entity.mean,
        rank_reverse=False,
        pairwise_factory=lambda entity_label, a, b, *_: (entity_label, a, b),
        anova_group_values=lambda entity: entity.values,
        anova_factory=lambda entity_label, f, p, sig: (entity_label, round(f, 3), round(p, 3), sig),
        anova_not_testable_factory=lambda entity_label: (entity_label, 0.0, 1.0, False),
        control_label="Control",
        control_missing_policy="skip",
        entity_noun="Run",
        logger=logging.getLogger("test"),
    )

    assert bundle.active_entities == ["run_a"]
    assert bundle.ranking_by_entity["run_a"] == ["TreatA", "Control", "TreatB"]
    assert bundle.pairwise_results == [
        ("run_a", "Control", "TreatA"),
        ("run_a", "Control", "TreatB"),
    ]
    assert bundle.anova_results is not None
    assert bundle.anova_results[0][0] == "run_a"


def test_build_entity_bundle_skips_missing_entity() -> None:
    """Template helper should skip entities absent across all conditions."""
    summaries = {
        "Control": _Summary({"run_a": _Entity(mean=2.0, values=[2.0, 2.1])}),
        "TreatA": _Summary({"run_a": _Entity(mean=1.8, values=[1.8, 1.9])}),
    }

    bundle = build_entity_comparison_bundle(
        summaries_by_label=summaries,
        configured_entities=["run_missing"],
        get_entity=lambda summary, label: summary.get_entity(label),
        rank_value=lambda entity: entity.mean,
        rank_reverse=False,
        pairwise_factory=lambda entity_label, a, b, *_: (entity_label, a, b),
        anova_group_values=lambda entity: entity.values,
        anova_factory=lambda entity_label, f, p, sig: (entity_label, f, p, sig),
        anova_not_testable_factory=lambda entity_label: (entity_label, 0.0, 1.0, False),
        control_label="Control",
        control_missing_policy="skip",
        entity_noun="Run",
        logger=logging.getLogger("test"),
    )

    assert bundle.active_entities == []
    assert bundle.ranking_by_entity == {}
    assert bundle.pairwise_results == []
    assert bundle.anova_results is None


def test_build_entity_bundle_skips_none_pairwise_results() -> None:
    """Template helper should drop optional pairwise outputs."""
    summaries = {
        "Control": _Summary({"run_a": _Entity(mean=2.0, values=[2.0, 2.1])}),
        "TreatA": _Summary({"run_a": _Entity(mean=1.8, values=[1.8, 1.9])}),
    }

    bundle = build_entity_comparison_bundle(
        summaries_by_label=summaries,
        configured_entities=["run_a"],
        get_entity=lambda summary, label: summary.get_entity(label),
        rank_value=lambda entity: entity.mean,
        rank_reverse=False,
        pairwise_factory=lambda *_: None,
        anova_group_values=lambda entity: entity.values,
        anova_factory=lambda entity_label, f, p, sig: (entity_label, f, p, sig),
        anova_not_testable_factory=lambda entity_label: (entity_label, 0.0, 1.0, False),
        control_label="Control",
        control_missing_policy="skip",
        entity_noun="Run",
        logger=logging.getLogger("test"),
    )

    assert bundle.active_entities == ["run_a"]
    assert bundle.pairwise_results == []
