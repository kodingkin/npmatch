# Offline retrieval benchmark (issue #27)

Measures how lexical, dense, and the current hybrid fusion serve different query
classes on a frozen corpus with frozen labels. Ranking correctness is covered
elsewhere; this fixture publishes retrieval quality only.

## One-command replay

With Docker Engine, Compose, and OpenSSL installed, prepare once while online:

```sh
make bench-search-prepare
```

Then run `make bench-search` without internet access or provider credentials.
The run starts disposable PostgreSQL and Qdrant containers on an internal
network with no egress or published ports, seeds the frozen corpus into the
versioned index schema, selects the revision, and replays all three retrieval
modes with the production implementations (`app.search`). Only recorded
embeddings from `fixtures/embeddings.json` are used — no provider is called.
Each run uses a unique Compose project and removes only its own containers and
volumes on exit; unrelated local data is untouched. Preparation downloads base
images and lockfile dependencies; re-run it after changing source.

Every query's candidate lists come from the real engines on identical inputs,
so published numbers compare modes, not implementations.

Validate the frozen fixture without any services:

```sh
python3 tests/bench-search/bench.py --check
```

The check verifies fixture integrity (unique names, labels inside the corpus,
recorded embeddings for every package and query, sparse vectors inside the
declared dimension) and replays the dense ranking offline in double precision
to confirm adjacent cosine scores stay more than `1e-5` apart inside the
candidate depth, so Qdrant's float32 scores cannot reorder runs.

## Frozen inputs

`fixtures/corpus.json` — 32 synthetic packages, frozen at
`2026-01-01T00:00:00.000Z`; `fixtures/queries.json` — 14 labeled queries across
five classes; `fixtures/embeddings.json` — the recorded embedding for every
package text (in ingestion's `{name}: {description}. keywords: {keywords}`
format) and every query, stored sparsely for review. Sample sizes per class:
exact 3, discovery 3, constrained 3, ambiguous 3, no-fit 2. These inputs are
frozen before any tuning; changing them requires a new `frozenAt` and a new
baseline, never an in-place edit.

Query classes:

- **exact** — names or phrases the corpus contains verbatim (scoped needs).
- **discovery** — a real need phrased with vocabulary the corpus does not use.
- **constrained** — a need plus an explicit constraint (accessibility, detailed
  errors, backpressure).
- **ambiguous** — deliberately admits several acceptable answers.
- **no-fit** — nothing in the corpus satisfies the need; the only correct
  outcome is an empty result set.

## Judgment policy

Labels are grades, recorded in `fixtures/queries.json`:

- **3 — fully addresses** the stated need.
- **2 — acceptable**: a reasonable person could ship this choice.
- **1 — marginal**: related but missing the need's core.
- absent — irrelevant.

Several acceptable results are allowed on purpose: ambiguous queries carry
multiple grade-2/3 labels instead of forcing one winner. Labeling was done by a
single author; where a single choice would have been contested, the query was
given several acceptable labels (or a marginal grade) rather than an arbitrary
pick — that is the documented disagreement policy. Grades are part of the
frozen data, so re-judging an item means a new fixture revision.

Binary relevance (recall, success) counts grades ≥ 2; marginal results count as
false positives. nDCG uses the graded gain `2^grade − 1`.

## Metrics and denominators

For each mode, on the same query inputs:

- **recall@20** — share of acceptable packages present in the mode's candidate
  list (candidate depth 20, `CANDIDATE_LIMIT` in `app/search.py`).
- **nDCG@6** — graded discounted gain of the final ranking (final depth 6, the
  production `top_k`), ideal ordering taken from the labels.
- **success@3** — 1 if any acceptable package appears in the top three of the
  final ranking, else 0.

The report prints every cell as `value (pooled/total)`. `total` is all queries
in the class; `pooled` is the number actually averaged. Queries without an
acceptable label (the no-fit tasks) have no defined recall/nDCG/success — they
are excluded from means and reported through the denominators, plus a separate
table counting their **top-3 false positives** with an explicit denominator of
3 × queries. Overall rows pool all queries per mode.

**Misses** are explained separately, per mode: *corpus* (labeled package absent
from the indexed corpus), *retrieval* (indexed but absent from the candidate
list), *ranking* (in the candidates but absent from the final ranking).

## Decision

The report ends with the decision the numbers support — derived mechanically
from the per-class and overall leaders (success@3, then nDCG@6), for example
whether the current RRF fusion should be kept without a reranking service, and
which classes any single mode still leads. Thresholds are never derived from
this fixture; it publishes measurements only. Paid inference in CI and a
reranking service remain out of scope.

## Metric tests

Hand-computed metric examples — including empty labels, no-fit tasks, marginal
grades, truncation, and denominator reporting — run without Docker:

```sh
make bench-search-metrics
```

## Notes

- Repeated runs are deterministic: frozen inputs, recorded embeddings, and
  fixture-validated distinct cosine scores (see `--check`).
- Dense ordering near topic boundaries is intentionally imperfect (queries Q03,
  Q04, Q08), so the fixture can show fusion correcting a single mode.
- The Postgres schema is created verbatim from ingestion's `ensureIndexSchema`
  to keep fixture parity with the ingestion pipeline.
- The corpus is small, so recall@20 saturates for dense; recall discrimination
  comes mainly from lexical vocabulary mismatch (see Q05, Q06).
