"""One-command offline replay for the retrieval evaluation (issue #27).

Run from ``backend/``::

    uv run python -m app.evaluation.replay

The command loads the frozen dataset, replays lexical, dense and fused
retrieval with recorded embeddings (no network, no paid inference), prints a
markdown report and optionally writes a JSON artifact with ``--json PATH``.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from app.evaluation.dataset import DATASET_PATH, Dataset, load_dataset
from app.evaluation.metrics import (
    ndcg_at_k,
    recall_at_k,
    success_at_k,
    summarize,
)
from app.evaluation.retrieval import LexicalIndex, dense_ranking, fusion_ranking

MODES = ("lexical", "dense", "fusion")
TOP_SUCCESS_K = 3


def _summaries(rows: list[dict]) -> dict:
    return {
        "queries": len(rows),
        "recall@20": asdict(summarize("recall@20", [row["recall@20"] for row in rows])),
        "ndcg@6": asdict(summarize("ndcg@6", [row["ndcg@6"] for row in rows])),
        "success@3": asdict(summarize("success@3", [row["success@3"] for row in rows])),
    }


def evaluate(dataset: Dataset) -> dict:
    candidate_limit = dataset.candidate_limit
    final_limit = dataset.final_limit
    lexical_index = LexicalIndex(dataset.corpus)
    corpus_names = dataset.package_names()

    rows_by_mode: dict[str, list[dict]] = {mode: [] for mode in MODES}
    misses = {"corpus": 0, "retrieval": 0, "ranking": 0, "found": 0}
    retrieval_branch_misses = {"lexical": 0, "dense": 0}
    miss_examples: list[dict] = []
    no_fit: list[dict] = []

    for query in dataset.queries:
        relevant = query.relevant()
        lexical = lexical_index.search(query.text, candidate_limit)
        dense = dense_ranking(query.embedding, dataset.corpus, candidate_limit)
        fused = fusion_ranking(lexical, dense, candidate_limit)
        rankings = {"lexical": lexical, "dense": dense, "fusion": fused}

        for mode, ranking in rankings.items():
            final = ranking[:final_limit]
            rows_by_mode[mode].append(
                {
                    "id": query.id,
                    "text": query.text,
                    "class": query.query_class,
                    "candidates": ranking,
                    "final": final,
                    "recall@20": recall_at_k(ranking, relevant, candidate_limit),
                    "ndcg@6": ndcg_at_k(final, query.judgments, final_limit),
                    "success@3": success_at_k(final, relevant, TOP_SUCCESS_K),
                }
            )

        if not relevant:
            no_fit.append(
                {
                    "id": query.id,
                    "text": query.text,
                    "class": query.query_class,
                    "final": fused[:final_limit],
                }
            )

        for name, grade in query.judgments.items():
            if grade < 1:
                continue
            if name not in corpus_names:
                misses["corpus"] += 1
                miss_examples.append({"query": query.id, "package": name, "kind": "corpus"})
            elif name not in lexical and name not in dense:
                misses["retrieval"] += 1
                if name not in lexical:
                    retrieval_branch_misses["lexical"] += 1
                if name not in dense:
                    retrieval_branch_misses["dense"] += 1
                miss_examples.append({"query": query.id, "package": name, "kind": "retrieval"})
            elif name not in fused[:final_limit]:
                misses["ranking"] += 1
                miss_examples.append({"query": query.id, "package": name, "kind": "ranking"})
            else:
                misses["found"] += 1

    modes = {}
    for mode, rows in rows_by_mode.items():
        by_class = {}
        for query_class in sorted({row["class"] for row in rows}):
            class_rows = [row for row in rows if row["class"] == query_class]
            by_class[query_class] = _summaries(class_rows)
        modes[mode] = {"overall": _summaries(rows), "byClass": by_class}

    class_counts: dict[str, int] = defaultdict(int)
    for query in dataset.queries:
        class_counts[query.query_class] += 1

    return {
        "dataset": {
            "name": dataset.name,
            "frozenAt": dataset.frozen_at,
            "source": dataset.source,
            "judgmentPolicy": dataset.judgment_policy,
            "embeddingNote": dataset.embedding_note,
            "candidateLimit": candidate_limit,
            "finalLimit": final_limit,
            "corpusSize": len(dataset.corpus),
            "queryCount": len(dataset.queries),
            "classCounts": dict(sorted(class_counts.items())),
            "disagreements": [
                {"id": query.id, "note": query.disagreements}
                for query in dataset.queries
                if query.disagreements
            ],
        },
        "modes": modes,
        "noFit": no_fit,
        "misses": {
            "corpus": misses["corpus"],
            "retrieval": misses["retrieval"],
            "ranking": misses["ranking"],
            "found": misses["found"],
            "retrievalBranchMisses": retrieval_branch_misses,
            "examples": miss_examples,
        },
        "queries": rows_by_mode,
    }


def _format_metric(summary: dict) -> str:
    if summary["mean"] is None:
        return f"n/a (0/{summary['total']})"
    return f"{summary['mean']:.3f} ({summary['defined']}/{summary['total']})"


def _format_class_counts(class_counts: dict) -> str:
    return ", ".join(f"{query_class} {count}" for query_class, count in class_counts.items())


def _decision(result: dict) -> str:
    def mean(mode: str, metric: str) -> float:
        value = result["modes"][mode]["overall"][metric]["mean"]
        return value if value is not None else 0.0

    combined = {
        mode: sum(mean(mode, metric) for metric in ("recall@20", "ndcg@6", "success@3")) / 3
        for mode in MODES
    }
    best = max(MODES, key=lambda mode: combined[mode])
    per_class = []
    for query_class in result["dataset"]["classCounts"]:
        class_means = {}
        for mode in MODES:
            summary = result["modes"][mode]["byClass"].get(query_class, {}).get("ndcg@6", {})
            class_means[mode] = summary.get("mean") or 0.0
        top = max(class_means.values())
        winners = [mode for mode in MODES if class_means[mode] == top]
        per_class.append(f"{query_class} -> {'/'.join(winners)}")
    return (
        f"Highest mean across the three metrics: **{best}**. "
        "Best nDCG@6 per query class: " + ", ".join(per_class) + "."
    )


def render_markdown(result: dict) -> str:
    dataset = result["dataset"]
    lines: list[str] = []
    lines.append(f"# Retrieval evaluation report: {dataset['name']}")
    lines.append("")
    lines.append(f"- Frozen at: {dataset['frozenAt']}")
    source = dataset["source"]
    lines.append(
        f"- Corpus: {dataset['corpusSize']} packages, sha256 `{source.get('corpusSha256', '')}`"
    )
    class_summary = _format_class_counts(dataset["classCounts"])
    lines.append(f"- Queries: {dataset['queryCount']} ({class_summary})")
    lines.append(
        f"- Candidate limit: {dataset['candidateLimit']}; final limit: {dataset['finalLimit']}"
    )
    lines.append(f"- Judgment policy: {dataset['judgmentPolicy']}")
    lines.append(f"- Embeddings: {dataset['embeddingNote']}")
    lines.append("")
    lines.append(
        "Defined/total query counts are shown with every value; no-fit and empty-label "
        "queries have no relevant item, so their recall, nDCG and success are undefined "
        "and excluded from the mean."
    )
    lines.append("")

    lines.append("## Overall metrics")
    lines.append("")
    lines.append("| Mode | Candidate recall@20 | nDCG@6 | Top-3 success |")
    lines.append("|---|---|---|---|")
    for mode in MODES:
        overall = result["modes"][mode]["overall"]
        lines.append(
            f"| {mode} | {_format_metric(overall['recall@20'])} "
            f"| {_format_metric(overall['ndcg@6'])} | {_format_metric(overall['success@3'])} |"
        )
    lines.append("")

    for mode in MODES:
        lines.append(f"## {mode.capitalize()} by query class")
        lines.append("")
        lines.append("| Class | Queries | recall@20 | nDCG@6 | Top-3 success |")
        lines.append("|---|---|---|---|---|")
        for query_class, summary in result["modes"][mode]["byClass"].items():
            lines.append(
                f"| {query_class} | {summary['queries']} "
                f"| {_format_metric(summary['recall@20'])} "
                f"| {_format_metric(summary['ndcg@6'])} "
                f"| {_format_metric(summary['success@3'])} |"
            )
        lines.append("")

    lines.append("## Miss decomposition (fused path)")
    lines.append("")
    misses = result["misses"]
    lines.append(
        f"- Corpus misses (judged package absent from the frozen corpus): {misses['corpus']}"
    )
    lines.append(
        f"- Retrieval misses (in corpus but in neither candidate list): {misses['retrieval']}"
        f" (lexical missed {misses['retrievalBranchMisses']['lexical']}, "
        f"dense missed {misses['retrievalBranchMisses']['dense']})"
    )
    lines.append(
        f"- Final-ranking misses (candidate demoted out of the top 6): {misses['ranking']}"
    )
    lines.append(f"- Retrieved into the shown results: {misses['found']}")
    lines.append("")

    lines.append("## No-fit and empty-label queries")
    lines.append("")
    if result["noFit"]:
        lines.append("| Query | Class | Fused top 6 |")
        lines.append("|---|---|---|")
        for item in result["noFit"]:
            final = ", ".join(item["final"]) or "(none)"
            lines.append(f"| {item['id']}: {item['text']} | {item['class']} | {final} |")
    else:
        lines.append("- None")
    lines.append("")

    if dataset["disagreements"]:
        lines.append("## Recorded disagreements")
        lines.append("")
        for item in dataset["disagreements"]:
            lines.append(f"- {item['id']}: {item['note']}")
        lines.append("")

    lines.append("## Decision supported by these numbers")
    lines.append("")
    lines.append(_decision(result))
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline retrieval evaluation replay")
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--json", type=Path, default=None, help="Write the full result as JSON")
    args = parser.parse_args(argv)

    dataset = load_dataset(args.dataset)
    result = evaluate(dataset)
    print(render_markdown(result))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
