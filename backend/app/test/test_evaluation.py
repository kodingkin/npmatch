"""Dataset validation and end-to-end replay checks for issue #27."""

import json

import pytest

from app.evaluation.dataset import (
    DATASET_PATH,
    DatasetError,
    corpus_checksum,
    load_dataset,
)
from app.evaluation.metrics import relevant_names
from app.evaluation.replay import MODES, evaluate, render_markdown
from app.evaluation.retrieval import LexicalIndex, dense_ranking, fusion_ranking


def test_frozen_dataset_loads_and_covers_required_classes():
    dataset = load_dataset()
    assert len(dataset.corpus) == 51
    assert len(dataset.queries) == 12
    classes = {query.query_class for query in dataset.queries}
    assert {"exact", "scoped", "discovery", "constrained", "ambiguous", "no-fit"} <= classes
    dimensions = {len(package.embedding) for package in dataset.corpus}
    assert len(dimensions) == 1


def _write_modified(tmp_path, mutate):
    raw = json.loads(DATASET_PATH.read_text())
    mutate(raw)
    path = tmp_path / "modified.json"
    path.write_text(json.dumps(raw))
    return path


def test_detects_corpus_checksum_drift(tmp_path):
    def mutate(raw):
        raw["corpus"][0]["embedding"][0] = 123.0

    path = _write_modified(tmp_path, mutate)
    with pytest.raises(DatasetError, match="checksum"):
        load_dataset(path)


def test_rejects_unknown_query_class(tmp_path):
    def mutate(raw):
        raw["queries"][0]["class"] = "not-a-class"

    path = _write_modified(tmp_path, mutate)
    with pytest.raises(DatasetError, match="unknown class"):
        load_dataset(path)


def test_rejects_invalid_grade(tmp_path):
    def mutate(raw):
        raw["queries"][0]["judgments"] = [{"name": "axios", "grade": 5}]

    path = _write_modified(tmp_path, mutate)
    with pytest.raises(DatasetError, match="invalid grade"):
        load_dataset(path)


def test_rejects_dimension_mismatch(tmp_path):
    def mutate(raw):
        raw["queries"][0]["embedding"] = raw["queries"][0]["embedding"][:-1]

    path = _write_modified(tmp_path, mutate)
    with pytest.raises(DatasetError, match="dimensions"):
        load_dataset(path)


def test_recorded_checksum_matches_recomputation():
    dataset = load_dataset()
    assert dataset.source["corpusSha256"] == corpus_checksum(dataset.corpus)


def test_lexical_requires_all_terms():
    dataset = load_dataset()
    index = LexicalIndex(dataset.corpus)
    assert index.search("axios", 20) == ["axios"]
    # A term no package carries becomes an unsatisfiable all-terms query.
    assert index.search("axios zzzznotapackage", 20) == []
    assert index.search("", 20) == []


def test_dense_ranking_respects_k():
    dataset = load_dataset()
    query = dataset.queries[0]
    assert len(dense_ranking(query.embedding, dataset.corpus, 5)) == 5


def test_fusion_uses_production_rrf():
    from app.search import _rrf

    lexical = ["b", "a", "c"]
    dense = ["a", "d", "b"]
    assert fusion_ranking(lexical, dense, 6) == _rrf([dense, lexical])[:6]


def test_replay_is_deterministic():
    dataset = load_dataset()
    assert evaluate(dataset) == evaluate(dataset)


def test_replay_keeps_candidates_inside_the_corpus():
    dataset = load_dataset()
    corpus_names = dataset.package_names()
    result = evaluate(dataset)
    for rows in result["queries"].values():
        for row in rows:
            assert set(row["candidates"]) <= corpus_names
            assert row["final"] == row["candidates"][: dataset.final_limit]


def test_no_fit_queries_are_undefined_and_reported():
    dataset = load_dataset()
    result = evaluate(dataset)
    report = render_markdown(result)
    no_fit_ids = {query.id for query in dataset.queries if not relevant_names(query.judgments)}
    assert no_fit_ids == {item["id"] for item in result["noFit"]}
    for mode in MODES:
        for row in result["queries"][mode]:
            if row["id"] in no_fit_ids:
                assert row["recall@20"] is None
                assert row["ndcg@6"] is None
                assert row["success@3"] is None
    # Denominators count the undefined queries explicitly rather than dropping them.
    overall = result["modes"]["fusion"]["overall"]["recall@20"]
    assert overall["total"] == len(dataset.queries)
    assert overall["defined"] == len(dataset.queries) - len(no_fit_ids)
    assert "n/a (" in report


def test_exact_queries_favour_lexical_and_corpus_miss_is_attributed():
    dataset = load_dataset()
    result = evaluate(dataset)
    exact_rows = [row for row in result["queries"]["lexical"] if row["class"] == "exact"]
    assert all(row["success@3"] == 1.0 for row in exact_rows)
    # q08 labels swr, which the frozen corpus deliberately omits.
    assert result["misses"]["corpus"] >= 1
    assert any(
        example["package"] == "swr" and example["kind"] == "corpus"
        for example in result["misses"]["examples"]
    )


def test_report_renders_decision_and_denominators():
    result = evaluate(load_dataset())
    report = render_markdown(result)
    assert "## Overall metrics" in report
    assert "Decision supported by these numbers" in report
    assert "n/a (" in report
