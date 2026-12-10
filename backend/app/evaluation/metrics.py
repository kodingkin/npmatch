"""Ranking metrics for the offline retrieval evaluation (issue #27).

The three published metrics are:

* **candidate recall@k** - the share of judged-relevant packages that appear in
  the first ``k`` candidates of one retrieval branch.
* **nDCG@k** - graded ranking quality of the first ``k`` results, using
  exponential gains (grade 2 -> gain 3, grade 1 -> gain 1).
* **top-k success** - whether at least one judged-relevant package appears in
  the first ``k`` results.

Empty-label and no-fit queries have no relevant packages, so recall, nDCG and
success are *undefined* rather than zero. Every metric function returns ``None``
for those queries, and :func:`summarize` reports an explicit denominator
(``defined``/``total``) so undefined queries are never silently folded into a
mean. ``tests/test_evaluation_metrics.py`` checks the arithmetic against
hand-computed examples, including these degenerate cases.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

MIN_RELEVANT_GRADE = 1


def relevant_names(judgments: Mapping[str, int]) -> set[str]:
    """Names graded as relevant or acceptable (grade >= 1)."""
    return {name for name, grade in judgments.items() if grade >= MIN_RELEVANT_GRADE}


def _gain(grade: int) -> float:
    return float(2**grade - 1)


def _require_positive_k(k: int) -> None:
    if k <= 0:
        raise ValueError("k must be positive")


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float | None:
    """Share of ``relevant`` items found in the first ``k`` ranked items.

    Returns ``None`` when there is no relevant item (empty labels or a no-fit
    task), because recall has a zero denominator and is undefined.
    """
    _require_positive_k(k)
    if not relevant:
        return None
    hits = sum(1 for name in ranked[:k] if name in relevant)
    return hits / len(relevant)


def ndcg_at_k(ranked: Sequence[str], judgments: Mapping[str, int], k: int) -> float | None:
    """Graded nDCG@k over ``ranked`` using ``judgments`` as relevance grades.

    Returns ``None`` when no judged item has a positive grade, so the ideal
    DCG is zero and the ratio is undefined.
    """
    _require_positive_k(k)
    positive_grades = [grade for grade in judgments.values() if grade > 0]
    if not positive_grades:
        return None
    dcg = sum(
        _gain(judgments.get(name, 0)) / math.log2(index + 2)
        for index, name in enumerate(ranked[:k])
    )
    best = sorted(positive_grades, reverse=True)[:k]
    idcg = sum(_gain(grade) / math.log2(index + 2) for index, grade in enumerate(best))
    if idcg == 0:
        return None
    return dcg / idcg


def success_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float | None:
    """1.0 if any relevant item is in the first ``k`` results, else 0.0.

    Returns ``None`` when there is no relevant item (undefined, as above).
    """
    _require_positive_k(k)
    if not relevant:
        return None
    return 1.0 if any(name in relevant for name in ranked[:k]) else 0.0


@dataclass(frozen=True)
class Summary:
    """Aggregate of one metric across queries, with explicit denominators."""

    metric: str
    mean: float | None
    defined: int
    total: int


def summarize(metric: str, values: Sequence[float | None]) -> Summary:
    """Mean over defined queries, reporting how many queries were defined."""
    defined_values = [value for value in values if value is not None]
    mean = sum(defined_values) / len(defined_values) if defined_values else None
    return Summary(metric=metric, mean=mean, defined=len(defined_values), total=len(values))
