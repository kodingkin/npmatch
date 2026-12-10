"""Hand-computed examples for the benchmark metrics.

Every expected value is written as an explicit arithmetic expression so the
tests stay readable against the metric definitions. Cases include empty labels
(no-fit tasks), marginal-only labels, and denominator reporting.
"""

import math
import unittest

from metrics import (
    CANDIDATE_DEPTH,
    FINAL_DEPTH,
    SUCCESS_DEPTH,
    classify_misses,
    dcg,
    false_positives_at_k,
    ndcg_at_k,
    recall_at_k,
    relevant_names,
    success_at_k,
    summarize,
)


class RecallTests(unittest.TestCase):
    def test_fraction_of_acceptable_results_found(self):
        labels = {"a": 3, "b": 2, "c": 2}
        ranked = ["a", "x", "b"] + ["filler"] * 17
        self.assertEqual(recall_at_k(ranked, labels, CANDIDATE_DEPTH), 2 / 3)

    def test_candidate_depth_truncation_counts_as_miss(self):
        ranked = ["filler"] * 20 + ["a"]
        self.assertEqual(recall_at_k(ranked, {"a": 3}, CANDIDATE_DEPTH), 0 / 1)
        self.assertEqual(recall_at_k(ranked, {"a": 3}, 21), 1 / 1)

    def test_empty_labels_are_undefined(self):
        self.assertIsNone(recall_at_k(["x"], {}, CANDIDATE_DEPTH))


class SuccessTests(unittest.TestCase):
    def test_hit_inside_top_three(self):
        self.assertEqual(success_at_k(["x", "y", "a"], {"a": 3}, SUCCESS_DEPTH), 1)

    def test_hit_outside_top_three(self):
        self.assertEqual(success_at_k(["w", "x", "y", "a"], {"a": 3}, SUCCESS_DEPTH), 0)

    def test_success_is_binary_not_a_count(self):
        labels = {"a": 3, "b": 2}
        self.assertEqual(success_at_k(["a", "b", "x"], labels, SUCCESS_DEPTH), 1)

    def test_empty_labels_are_undefined(self):
        self.assertIsNone(success_at_k(["x"], {}, SUCCESS_DEPTH))


class NdcgTests(unittest.TestCase):
    def test_perfect_ordering_scores_one(self):
        labels = {"a": 3, "b": 2}
        self.assertAlmostEqual(ndcg_at_k(["a", "b"], labels, FINAL_DEPTH), 1.0)

    def test_swapped_order_hand_computed(self):
        labels = {"a": 3, "b": 2}
        dcg_swapped = 3 / math.log2(2) + 7 / math.log2(3)
        ideal = 7 / math.log2(2) + 3 / math.log2(3)
        self.assertAlmostEqual(ndcg_at_k(["b", "a"], labels, FINAL_DEPTH), dcg_swapped / ideal)

    def test_unlabeled_result_at_rank_one_hand_computed(self):
        labels = {"a": 3, "b": 2}
        gained = 7 / math.log2(3) + 3 / math.log2(4)
        ideal = 7 / math.log2(2) + 3 / math.log2(3)
        self.assertAlmostEqual(ndcg_at_k(["c", "a", "b"], labels, FINAL_DEPTH), gained / ideal)

    def test_depth_truncation_only_counts_first_k(self):
        labels = {"a": 3, "b": 2}
        self.assertAlmostEqual(ndcg_at_k(["a", "b"], labels, 1), 7 / 7)

    def test_marginal_only_labels_still_gain_weighted_credit(self):
        labels = {"m": 1}
        gained = 1 / math.log2(3)
        ideal = 1 / math.log2(2)
        self.assertAlmostEqual(ndcg_at_k(["x", "m"], labels, FINAL_DEPTH), gained / ideal)

    def test_empty_labels_are_undefined(self):
        self.assertIsNone(ndcg_at_k(["x"], {}, FINAL_DEPTH))


class NoFitTests(unittest.TestCase):
    def test_empty_top_three_has_zero_false_positives(self):
        self.assertEqual(false_positives_at_k([], {}, SUCCESS_DEPTH), 0)

    def test_full_top_three_counts_three_with_explicit_denominator(self):
        ranked = ["x", "y", "z"]
        self.assertEqual(false_positives_at_k(ranked, {}, SUCCESS_DEPTH), 3)
        self.assertEqual(SUCCESS_DEPTH, 3)

    def test_marginal_results_count_as_false_positives(self):
        self.assertEqual(false_positives_at_k(["m", "x"], {"m": 1}, SUCCESS_DEPTH), 2)


class MissTests(unittest.TestCase):
    def test_corpus_retrieval_and_ranking_misses_are_disjoint(self):
        labels = {"a": 3, "b": 2, "c": 2, "d": 2}
        indexed = {"a", "b", "c", "x"}
        candidates = ["b", "x"]
        final = ["x"]
        self.assertEqual(
            classify_misses(labels, indexed, candidates, final),
            {"corpus": ["d"], "retrieval": ["a", "c"], "ranking": ["b"]},
        )

    def test_no_misses_when_everything_is_found_and_ranked(self):
        labels = {"a": 3}
        self.assertEqual(
            classify_misses(labels, {"a"}, ["a"], ["a"]),
            {"corpus": [], "retrieval": [], "ranking": []},
        )


class SummarizeTests(unittest.TestCase):
    def record(self, query_id, query_class, mode, candidates, final, labels):
        return {
            "queryId": query_id,
            "queryClass": query_class,
            "mode": mode,
            "candidates": candidates,
            "final": final,
            "labels": labels,
            "indexed": {"a", "b", "x"},
        }

    def test_denominators_report_pooled_and_total(self):
        records = [
            self.record("Q1", "exact", "fusion", ["a", "x"], ["a", "x"], {"a": 3}),
            self.record("Q2", "exact", "fusion", ["x"], ["x"], {}),
            self.record("Q3", "no-fit", "fusion", [], [], {}),
        ]
        summary = summarize(records)
        cell = summary["classes"]["exact"]["fusion"]["recall@20"]
        self.assertEqual(cell, {"value": 1.0, "pooled": 1, "total": 2})
        cell = summary["classes"]["exact"]["fusion"]["nDCG@6"]
        self.assertEqual(cell, {"value": 1.0, "pooled": 1, "total": 2})
        self.assertEqual(summary["classes"]["exact"]["fusion"]["success@3"]["pooled"], 1)

    def test_no_fit_false_positives_use_k_times_queries_as_denominator(self):
        records = [
            self.record("Q2", "exact", "fusion", ["x"], ["x"], {}),
            self.record("Q3", "no-fit", "fusion", [], [], {}),
            self.record("Q3", "no-fit", "lexical", ["y", "z"], ["y", "z"], {}),
        ]
        summary = summarize(records)
        self.assertEqual(
            summary["noFit"]["fusion"], {"queries": 2, "top3FalsePositives": 1, "denominator": 6}
        )
        self.assertEqual(
            summary["noFit"]["lexical"], {"queries": 1, "top3FalsePositives": 2, "denominator": 3}
        )
        self.assertEqual(summary["queriesPerMode"], {"lexical": 1, "dense": 0, "fusion": 2})

    def test_macro_average_over_defined_values(self):
        records = [
            self.record("Q1", "exact", "lexical", ["a"], ["a"], {"a": 2, "b": 2}),
            self.record("Q2", "exact", "lexical", ["a", "b"], ["a", "b"], {"a": 2, "b": 2}),
        ]
        summary = summarize(records)
        cell = summary["classes"]["exact"]["lexical"]["recall@20"]
        self.assertEqual(cell, {"value": 0.75, "pooled": 2, "total": 2})

    def test_miss_counts_accumulate_per_mode(self):
        records = [
            self.record("Q1", "exact", "dense", ["x"], ["x"], {"a": 3, "z": 2}),
            self.record("Q2", "exact", "fusion", ["x", "b"], ["x"], {"b": 2}),
        ]
        summary = summarize(records)
        self.assertEqual(summary["misses"]["dense"], {"corpus": 1, "retrieval": 1, "ranking": 0})
        self.assertEqual(summary["misses"]["fusion"], {"corpus": 0, "retrieval": 0, "ranking": 1})

    def test_class_totals_count_queries_not_mode_records(self):
        records = [
            self.record("Q1", "exact", mode, ["a"], ["a"], {"a": 3})
            for mode in ("lexical", "dense", "fusion")
        ]
        summary = summarize(records)
        for mode in ("lexical", "dense", "fusion"):
            self.assertEqual(summary["classes"]["exact"][mode]["recall@20"]["total"], 1)
            self.assertEqual(summary["classes"]["exact"][mode]["success@3"], {"value": 1.0, "pooled": 1, "total": 1})

    def test_overall_pools_across_classes(self):
        records = [
            self.record("Q1", "exact", "fusion", ["a"], ["a"], {"a": 3}),
            self.record("Q2", "discovery", "fusion", [], [], {"b": 2}),
        ]
        summary = summarize(records)
        cell = summary["classes"]["overall"]["fusion"]["success@3"]
        self.assertEqual(cell, {"value": 0.5, "pooled": 2, "total": 2})


class DcgTests(unittest.TestCase):
    def test_dcg_hand_computed(self):
        self.assertAlmostEqual(dcg([3, 2]), 7 + 3 / math.log2(3))
        self.assertAlmostEqual(dcg([0]), 0.0)


class RelevanceTests(unittest.TestCase):
    def test_only_acceptable_or_better_counts(self):
        self.assertEqual(relevant_names({"a": 3, "b": 2, "c": 1}), ["a", "b"])
        self.assertEqual(relevant_names({}), [])


if __name__ == "__main__":
    unittest.main()
