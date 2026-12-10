# Retrieval evaluation (issue #27)

An offline, reproducible benchmark of the three npmatch retrieval modes on a
**frozen** corpus and query split. It needs no network, no database and no paid
inference; the query and corpus embeddings are recorded in the fixture. This is
the evidence artifact that later quality gates (#34) and the case study (#36)
build on.

## Run it

From `backend/` (or `make eval` from the repository root):

```bash
uv run python -m app.evaluation.replay            # print the markdown report
uv run python -m app.evaluation.replay --json out.json   # also write JSON
```

The committed [`REPORT.md`](REPORT.md) is the output of that command at the
frozen revision; regenerate it after changing the fixture. The metrics and the
end-to-end replay are covered by `app/test/test_evaluation_metrics.py` and
`app/test/test_evaluation.py` (`make test`).

## What is frozen

The dataset lives in [`frozen_dataset.json`](frozen_dataset.json) and is
validated on load: unknown query classes, invalid grades, embedding-dimension
mismatches or a corpus edit that does not update the provenance checksum all
fail loudly (`app/evaluation/dataset.py`).

| Item | Value |
|---|---|
| Corpus | 51 packages, name/description/keywords/version/embedding |
| Queries | 12, judged |
| Query classes | exact 2, scoped 1, discovery 4, constrained 2, ambiguous 1, no-fit 2 |
| Grades | `2` relevant, `1` acceptable, `0` judged not relevant |
| Provenance | `source.corpusSha256` over the canonical corpus |

**Judgment policy.** Two grades: `2` = the annotator would ship it, `1` = a
reasonable alternative, `0` = judged not relevant. Candidate recall and top-3
success treat grade `>= 1` as relevant; nDCG uses exponential gains
(`2^grade - 1`). Labels were chosen leniently - when in doubt a working
alternative is acceptable - and disagreements are recorded per query rather than
hidden. The one recorded disagreement (`q06`, ambiguous dates) is resolved
leniently to `1` and stored so a stricter variant can be recomputed later.

**Embeddings.** They are deterministic unit vectors over a fixed concept space
and stand in for recorded provider embeddings. They are **not** produced by the
deployed model, so the dense numbers are optimistic (see Limitations).

**Sample size.** 12 judged queries is deliberately small and meant to exercise
the harness and the failure modes, not to establish a production baseline.

## Modes

| Mode | Implementation | Fidelity |
|---|---|---|
| lexical | in-process SQLite FTS5 index (BM25, field weights) over name/description/keywords | **offline reference**, mirrors the "all terms must match" semantics of `websearch_to_tsquery`, but is not the production ranker (`ts_rank_cd`) |
| dense | cosine similarity over the recorded embeddings | matches the deployed Qdrant cosine retrieval |
| fusion | `app.search._rrf` applied to the two candidate lists | **the production RRF**, imported directly |

## Metrics

All metrics are defined in `app/evaluation/metrics.py` and unit-tested against
hand-computed examples, including the degenerate cases:

* **candidate recall@20** - share of judged-relevant packages in the first 20
  candidates of one branch.
* **nDCG@6** - graded ranking quality of the first 6 results.
* **top-3 success** - whether any relevant package is in the first 3 results.

Empty-label and no-fit queries have **no** relevant package, so recall, nDCG and
success are *undefined* (not zero). They are excluded from each mean, and the
report prints an explicit denominator (`defined/total`) so nothing is silently
dropped.

## Results

Run on the frozen fixture (`REPORT.md` has the full per-class tables):

| Mode | Candidate recall@20 | nDCG@6 | Top-3 success |
|---|---|---|---|
| lexical | 0.350 (10/12) | 0.336 (10/12) | 0.400 (10/12) |
| dense | 0.950 (10/12) | 0.920 (10/12) | 1.000 (10/12) |
| fusion | 0.950 (10/12) | 0.915 (10/12) | 1.000 (10/12) |

Miss decomposition on the fused path: 1 corpus miss (`q08` labels `swr`, which
the corpus deliberately omits), 0 retrieval misses, 0 final-ranking misses, 24
judged-relevant packages retrieved into the shown results.

## Decision supported by these numbers

Lexical search carries exact and scoped lookups but fails on natural-language
discovery, constrained and ambiguous queries because every query term must
match. Dense retrieval covers those classes. Fusion matches dense overall while
retaining lexical's exactness, so the results support **keeping the hybrid
pipeline** rather than either branch alone. At fixture scale fusion's gain over
dense alone is within noise (nDCG@6 0.915 vs 0.920); the value of fusion is
robustness and exact-match handling, which a larger real freeze should quantify.

## Limitations and known divergences

* **Lexical is a stand-in.** SQLite FTS5/BM25 is not PostgreSQL `ts_rank_cd`.
  The lexical numbers are an offline approximation, not the deployed ranker.
* **Synthetic embeddings.** Query and corpus vectors share one concept space, so
  dense retrieval is close to ideal and the dense/fusion gap is understated.
* **Small sample.** 12 queries; per-class numbers rest on 1-4 queries each.
* **Not a production baseline.** A defensible baseline requires freezing real
  embeddings from the deployed model and the pinned stores. The harness is built
  to be pointed at such a dataset; this fixture demonstrates it end to end.

## Out of scope

Paid inference in CI, thresholds tuned on the holdout, and a reranking service.
