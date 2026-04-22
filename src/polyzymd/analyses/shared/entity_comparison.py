"""Template-style helpers for multi-entity comparisons.

These helpers centralize run/pair comparison plumbing shared by plugins
that compare multiple named entities per condition (for example RMSD runs,
Rg runs, and distance pairs)
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from polyzymd.analyses.shared.inferential_statistics import one_way_anova
from polyzymd.analyses.shared.multi_run_comparison import (
    build_condition_pairs,
    filter_summaries_with_run,
)

SummaryT = TypeVar("SummaryT")
EntityT = TypeVar("EntityT")
PairwiseT = TypeVar("PairwiseT")
AnovaT = TypeVar("AnovaT")


@dataclass(slots=True)
class EntityComparisonBundle:
    """Container for shared multi-entity comparison outputs.

    Attributes
    ----------
    active_entities : list[str]
        Entity labels that were present in at least one condition.
    ranking_by_entity : dict[str, list[str]]
        Ranking per entity as ``entity -> ordered condition labels``.
    pairwise_results : list[Any]
        Pairwise comparison results across all entities.
    anova_results : list[Any] | None
        Per-entity ANOVA results when available.
    """

    active_entities: list[str]
    ranking_by_entity: dict[str, list[str]]
    pairwise_results: list[Any]
    anova_results: list[Any] | None


def build_entity_comparison_bundle(
    *,
    summaries_by_label: Mapping[str, SummaryT],
    configured_entities: Sequence[str],
    get_entity: Callable[[SummaryT, str], EntityT],
    rank_value: Callable[[EntityT], float],
    rank_reverse: bool,
    pairwise_factory: Callable[[str, str, str, EntityT, EntityT], PairwiseT],
    anova_group_values: Callable[[EntityT], Sequence[float]],
    anova_factory: Callable[[str, float, float, bool], AnovaT],
    anova_not_testable_factory: Callable[[str], AnovaT],
    control_label: str | None,
    control_missing_policy: str,
    entity_noun: str,
    logger: logging.Logger,
) -> EntityComparisonBundle:
    """Build rankings, pairwise tests, and ANOVA for named entities.

    Parameters
    ----------
    summaries_by_label : Mapping[str, SummaryT]
        Mapping of condition label to condition summary.
    configured_entities : Sequence[str]
        Ordered entity labels from plugin settings.
    get_entity : Callable[[SummaryT, str], EntityT]
        Accessor that returns one entity summary and raises ``KeyError`` when
        the entity is unavailable for a condition.
    rank_value : Callable[[EntityT], float]
        Scalar used to rank conditions for one entity.
    rank_reverse : bool
        Whether rankings should sort descending.
    pairwise_factory : Callable[[str, str, str, EntityT, EntityT], PairwiseT]
        Factory building one pairwise comparison record.
    anova_group_values : Callable[[EntityT], Sequence[float]]
        Accessor returning replicate values used for ANOVA.
    anova_factory : Callable[[str, float, float, bool], AnovaT]
        Factory building one ANOVA result record.
    anova_not_testable_factory : Callable[[str], AnovaT]
        Factory for ANOVA results when inferential tests are not testable.
    control_label : str | None
        Effective control label, if configured.
    control_missing_policy : str
        Passed to :func:`build_condition_pairs`.
    entity_noun : str
        Human-readable noun for logging messages.
    logger : logging.Logger
        Logger instance.

    Returns
    -------
    EntityComparisonBundle
        Consolidated bundle with active entities, rankings, pairwise, ANOVA.
    """
    active_entities: list[str] = []
    ranking_by_entity: dict[str, list[str]] = {}
    pairwise_results: list[Any] = []
    anova_results: list[Any] = []

    for entity_label in configured_entities:
        summaries_with_entity = filter_summaries_with_run(
            dict(summaries_by_label),
            entity_label,
            get_entity,
            logger=logger,
        )
        if not summaries_with_entity:
            logger.warning(
                "%s '%s' has no condition data; skipping entity-level comparison",
                entity_noun,
                entity_label,
            )
            continue

        active_entities.append(entity_label)
        ranked_labels = sorted(
            summaries_with_entity,
            key=lambda label: rank_value(get_entity(summaries_with_entity[label], entity_label)),
            reverse=rank_reverse,
        )
        ranking_by_entity[entity_label] = ranked_labels

        if len(summaries_with_entity) >= 2:
            condition_pairs = build_condition_pairs(
                list(summaries_with_entity.keys()),
                control_label,
                on_control_missing=control_missing_policy,
                logger=logger,
            )
            for condition_a, condition_b in condition_pairs:
                pairwise_results.append(
                    pairwise_factory(
                        entity_label,
                        condition_a,
                        condition_b,
                        get_entity(summaries_with_entity[condition_a], entity_label),
                        get_entity(summaries_with_entity[condition_b], entity_label),
                    )
                )
                if pairwise_results[-1] is None:
                    pairwise_results.pop()

        if len(summaries_with_entity) < 3:
            continue

        groups = [
            list(anova_group_values(get_entity(summary, entity_label)))
            for summary in summaries_with_entity.values()
        ]
        if any(len(group) < 2 for group in groups):
            anova_results.append(anova_not_testable_factory(entity_label))
            continue

        anova = one_way_anova(*groups)
        anova_results.append(
            anova_factory(
                entity_label,
                anova.f_statistic,
                anova.p_value,
                anova.significant,
            )
        )

    return EntityComparisonBundle(
        active_entities=active_entities,
        ranking_by_entity=ranking_by_entity,
        pairwise_results=pairwise_results,
        anova_results=anova_results or None,
    )
