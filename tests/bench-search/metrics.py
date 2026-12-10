"""Pure metric helpers for the retrieval benchmark.

Graded labels: 3 = fully addresses the need, 2 = acceptable, 1 = marginal,
absent = irrelevant. Binary relevance (recall, success) counts grades >=
RELEVANT_MIN_GRADE; nDCG uses the graded gain 2**grade - 1. Metric functions
return None when a query has no defined value (no acceptable labels), and the
aggregation reports those exclusions with explicit denominators.
"""

import math

RELEVANT_MIN_GRADE = 2
CANDIDATE_DEPTH = 20
FINAL_DEPTH = 6
SUCCESS_DEPTH = 3

MODES = ("lexical", "dense", "fusion")
METRICS = ("recall@20", "nDCG@6", "success@3")
OVERALL = "overall"


def relevant_names(labels: dict[str, int]) -> list[str]:
    """Names with grade >= RELEVANT_MIN_GRADE, sorted for determinism."""
    return sorted(name for name, grade in labels.items() if grade >= RELEVANT_MIN_GRADE)


def dcg(grades: list[int]) -> float:
    return sum((2**grade - 1) / math.log2(position + 2) for position, grade in enumerate(grades))


def recall_at_k(ranked: list[str], labels: dict[str, int], k: int) -> float | None:
    relevant = relevant_names(labels)
    if not relevant:
        return None
    found = set(ranked[:k]) & set(relevant)
    return len(found) / len(relevant)


def success_at_k(ranked: list[str], labels: dict[str, int], k: int) -> int | None:
    relevant = relevant_names(labels)
    if not relevant:
        return None
    return 1 if set(ranked[:k]) & set(relevant) else 0


def ndcg_at_k(ranked: list[str], labels: dict[str, int], k: int) -> float | None:
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    if ideal <= 0:
        return None
    gained = dcg([labels.get(name, 0) for name in ranked[:k]])
    return gained / ideal


def false_positives_at_k(ranked: list[str], labels: dict[str, int], k: int) -> int:
    """Items in the top k whose label grade is below RELEVANT_MIN_GRADE."""
    return sum(1 for name in ranked[:k] if labels.get(name, 0) < RELEVANT_MIN_GRADE)


def classify_misses(
    labels: dict[str, int],
    indexed: set[str],
    candidates: list[str],
    final: list[str],
) -> dict[str, list[str]]:
    """Why acceptable packages are absent from the final ranking.

    - corpus:    labeled relevant but not present in the indexed corpus
    - retrieval: indexed but absent from the mode's candidate list
    - ranking:   in the candidate list but absent from the final ranking
    """
    relevant = relevant_names(labels)
    candidate_set = set(candidates)
    final_set = set(final)
    return {
        "corpus": [name for name in relevant if name not in indexed],
        "retrieval": [name for name in relevant if name in indexed and name not in candidate_set],
        "ranking": [name for name in relevant if name in candidate_set and name not in final_set],
    }


def summarize(records: list[dict]) -> dict:
    """Macro-average metrics per query class and mode, with denominators.

    Each record: {queryId, queryClass, mode, candidates, final, labels, indexed}.
    Queries without acceptable labels (e.g. no-fit tasks) contribute no metric
    values: they are counted through the "pooled"/"total" denominator pair and
    through the separate no-fit false-positive table. "pooled" is the number of
    queries a metric averaged over; "total" is all queries in that class.
    """
    queries_per_mode: dict[str, int] = {mode: 0 for mode in MODES}
    classes: dict[str, dict] = {}
    misses: dict[str, dict[str, int]] = {
        mode: {"corpus": 0, "retrieval": 0, "ranking": 0} for mode in MODES
    }
    no_fit: dict[str, dict] = {
        mode: {"queries": 0, "top3FalsePositives": 0, "denominator": 0} for mode in MODES
    }

    for record in records:
        query_class = record["queryClass"]
        mode = record["mode"]
        labels = record["labels"]
        queries_per_mode[mode] += 1
        per_class = classes.setdefault(
            query_class, {m: {metric: [] for metric in METRICS} for m in MODES}
        )
        overall = classes.setdefault(
            OVERALL, {m: {metric: [] for metric in METRICS} for m in MODES}
        )

        misses[mode] = {
            kind: misses[mode][kind] + len(found)
            for kind, found in classify_misses(
                labels, record["indexed"], record["candidates"], record["final"]
            ).items()
        }

        if not relevant_names(labels):
            no_fit[mode]["queries"] += 1
            false = false_positives_at_k(record["final"], labels, SUCCESS_DEPTH)
            no_fit[mode]["top3FalsePositives"] += false
            no_fit[mode]["denominator"] += SUCCESS_DEPTH
            continue

        values = {
            "recall@20": recall_at_k(record["candidates"], labels, CANDIDATE_DEPTH),
            "nDCG@6": ndcg_at_k(record["final"], labels, FINAL_DEPTH),
            "success@3": success_at_k(record["final"], labels, SUCCESS_DEPTH),
        }
        for metric, value in values.items():
            if value is not None:
                per_class[mode][metric].append(value)
                overall[mode][metric].append(value)

    def rounded(cell: list[float]) -> dict:
        return {
            "value": round(sum(cell) / len(cell), 4) if cell else None,
            "pooled": len(cell),
        }

    result_classes: dict[str, dict] = {}
    class_queries: dict[str, set] = {}
    for record in records:
        class_queries.setdefault(record["queryClass"], set()).add(record["queryId"])
    class_sizes = {query_class: len(ids) for query_class, ids in class_queries.items()}
    for query_class, per_mode in classes.items():
        result_classes[query_class] = {
            mode: {
                metric: {
                    **rounded(cell),
                    "total": queries_per_mode[mode]
                    if query_class == OVERALL
                    else class_sizes[query_class],
                }
                for metric, cell in metrics.items()
            }
            for mode, metrics in per_mode.items()
        }

    return {
        "queriesPerMode": queries_per_mode,
        "classes": result_classes,
        "misses": misses,
        "noFit": no_fit,
    }
