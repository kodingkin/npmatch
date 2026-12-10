"""Hand-computed checks for the ranking metrics (issue #27).

Each expected value below is derived by hand in the surrounding comment so the
test fails if the implementation drifts, not merely if it disagrees with
itself.
"""

import pytest

from app.evaluation.metrics import (
    ndcg_at_k,
    recall_at_k,
    relevant_names,
    success_at_k,
    summarize,
)


def test_relevant_names_uses_grade_floor():
    assert relevant_names({"a": 2, "b": 1, "c": 0}) == {"a", "b"}


def test_recall_hand_computed():
    # relevant = {a, c, e}; ranked [a, b, c, d]
    # top-2 -> only a -> 1/3 ; top-3 -> a and c -> 2/3
    ranked = ["a", "b", "c", "d"]
    relevant = {"a", "c", "e"}
    assert recall_at_k(ranked, relevant, 2) == pytest.approx(1 / 3)
    assert recall_at_k(ranked, relevant, 3) == pytest.approx(2 / 3)
    assert recall_at_k(ranked, relevant, 4) == pytest.approx(2 / 3)


def test_recall_empty_labels_is_undefined():
    # A no-fit or empty-label task has no relevant item: recall has a zero
    # denominator and must be reported as undefined, not zero.
    assert recall_at_k(["a", "b"], set(), 2) is None


def test_ndcg_hand_computed():
    # ranks: x (grade 1), then z (unjudged)
    #   DCG  = (2^1 - 1)/log2(2) = 1
    #   IDCG = (2^2 - 1)/log2(2) + (2^1 - 1)/log2(3) = 3 + 0.63093 = 3.63093
    #   nDCG = 1 / 3.63093 = 0.27541155...
    score = ndcg_at_k(["x", "z"], {"x": 1, "y": 2}, 2)
    assert score == pytest.approx(0.27541155237618664)


def test_ndcg_perfect_ranking_is_one():
    # Two relevant items already in ideal order.
    assert ndcg_at_k(["y", "x"], {"x": 1, "y": 2}, 2) == pytest.approx(1.0)


def test_ndcg_truncates_at_k():
    # One item of grade 2 at rank 4.
    #   k=3 excludes it -> DCG 0 -> nDCG 0
    #   k=4 includes it -> DCG = 3/log2(5) = 1.29203, IDCG = 3/log2(2) = 3
    #                     -> nDCG = 1/log2(5) = 0.43067655...
    ranked = ["p", "q", "r", "target"]
    judgments = {"target": 2}
    assert ndcg_at_k(ranked, judgments, 3) == pytest.approx(0.0)
    assert ndcg_at_k(ranked, judgments, 4) == pytest.approx(0.43067655807339306)


def test_ndcg_empty_labels_is_undefined():
    assert ndcg_at_k(["a", "b"], {}, 2) is None
    assert ndcg_at_k(["a", "b"], {"a": 0, "b": 0}, 2) is None


def test_success_hand_computed():
    ranked = ["a", "b", "c", "d"]
    relevant = {"c"}
    assert success_at_k(ranked, relevant, 2) == 0.0
    assert success_at_k(ranked, relevant, 3) == 1.0


def test_success_empty_labels_is_undefined():
    assert success_at_k(["a"], set(), 3) is None


def test_metrics_reject_non_positive_k():
    with pytest.raises(ValueError):
        recall_at_k(["a"], {"a"}, 0)
    with pytest.raises(ValueError):
        ndcg_at_k(["a"], {"a": 1}, 0)
    with pytest.raises(ValueError):
        success_at_k(["a"], {"a"}, 0)


def test_summarize_reports_explicit_denominator():
    # Three queries, one undefined: mean is over the two defined values and the
    # denominator is reported so the excluded query is visible.
    summary = summarize("recall@20", [1.0, None, 0.5])
    assert summary.mean == pytest.approx(0.75)
    assert summary.defined == 2
    assert summary.total == 3


def test_summarize_all_undefined_is_none():
    summary = summarize("recall@20", [None, None])
    assert summary.mean is None
    assert summary.defined == 0
    assert summary.total == 2
