# Retrieval evaluation report: npmatch retrieval evaluation fixture

- Frozen at: 2026-12-10T00:00:00.000Z
- Corpus: 51 packages, sha256 `08c98fe73de29827b185c5d276dd7c31d39737c9ba36c40a72839c27fde2c412`
- Queries: 12 (ambiguous 1, constrained 2, discovery 4, exact 2, no-fit 2, scoped 1)
- Candidate limit: 20; final limit: 6
- Judgment policy: Two grades: 2 = relevant (the annotator would ship this), 1 = acceptable (a reasonable alternative), 0 = judged not relevant. Candidate recall and top-3 success treat grade >= 1 as relevant; nDCG uses exponential gains (2, 1). Labels were chosen leniently: when in doubt a working alternative is acceptable. Disagreements are recorded per query and resolved leniently.
- Embeddings: Embeddings are deterministic unit vectors over a fixed concept space (see README build notes). They stand in for recorded provider embeddings so the replay needs no paid inference; they are not produced by the deployed model.

Defined/total query counts are shown with every value; no-fit and empty-label queries have no relevant item, so their recall, nDCG and success are undefined and excluded from the mean.

## Overall metrics

| Mode | Candidate recall@20 | nDCG@6 | Top-3 success |
|---|---|---|---|
| lexical | 0.350 (10/12) | 0.336 (10/12) | 0.400 (10/12) |
| dense | 0.950 (10/12) | 0.920 (10/12) | 1.000 (10/12) |
| fusion | 0.950 (10/12) | 0.915 (10/12) | 1.000 (10/12) |

## Lexical by query class

| Class | Queries | recall@20 | nDCG@6 | Top-3 success |
|---|---|---|---|---|
| ambiguous | 1 | 0.000 (1/1) | 0.000 (1/1) | 0.000 (1/1) |
| constrained | 2 | 0.000 (2/2) | 0.000 (2/2) | 0.000 (2/2) |
| discovery | 4 | 0.125 (4/4) | 0.089 (4/4) | 0.250 (4/4) |
| exact | 2 | 1.000 (2/2) | 1.000 (2/2) | 1.000 (2/2) |
| no-fit | 2 | n/a (0/2) | n/a (0/2) | n/a (0/2) |
| scoped | 1 | 1.000 (1/1) | 1.000 (1/1) | 1.000 (1/1) |

## Dense by query class

| Class | Queries | recall@20 | nDCG@6 | Top-3 success |
|---|---|---|---|---|
| ambiguous | 1 | 1.000 (1/1) | 1.000 (1/1) | 1.000 (1/1) |
| constrained | 2 | 1.000 (2/2) | 0.911 (2/2) | 1.000 (2/2) |
| discovery | 4 | 0.875 (4/4) | 0.846 (4/4) | 1.000 (4/4) |
| exact | 2 | 1.000 (2/2) | 1.000 (2/2) | 1.000 (2/2) |
| no-fit | 2 | n/a (0/2) | n/a (0/2) | n/a (0/2) |
| scoped | 1 | 1.000 (1/1) | 1.000 (1/1) | 1.000 (1/1) |

## Fusion by query class

| Class | Queries | recall@20 | nDCG@6 | Top-3 success |
|---|---|---|---|---|
| ambiguous | 1 | 1.000 (1/1) | 1.000 (1/1) | 1.000 (1/1) |
| constrained | 2 | 1.000 (2/2) | 0.911 (2/2) | 1.000 (2/2) |
| discovery | 4 | 0.875 (4/4) | 0.831 (4/4) | 1.000 (4/4) |
| exact | 2 | 1.000 (2/2) | 1.000 (2/2) | 1.000 (2/2) |
| no-fit | 2 | n/a (0/2) | n/a (0/2) | n/a (0/2) |
| scoped | 1 | 1.000 (1/1) | 1.000 (1/1) | 1.000 (1/1) |

## Miss decomposition (fused path)

- Corpus misses (judged package absent from the frozen corpus): 1
- Retrieval misses (in corpus but in neither candidate list): 0 (lexical missed 0, dense missed 0)
- Final-ranking misses (candidate demoted out of the top 6): 0
- Retrieved into the shown results: 24

## No-fit and empty-label queries

| Query | Class | Fused top 6 |
|---|---|---|
| q07: sourdough bread baking schedule | no-fit | @mui/x-date-pickers, @tanstack/react-query, ajv, axios, better-sqlite3, commander |
| q12: generate PDF invoices | no-fit | @mui/x-date-pickers, @tanstack/react-query, ajv, axios, better-sqlite3, commander |

## Recorded disagreements

- q06: Annotator B graded moment 0 (legacy, discouraged) while annotator A graded it 1 (works, acceptable). Resolved leniently to 1; the split is recorded so a strict variant can be recomputed.

## Decision supported by these numbers

Highest mean across the three metrics: **dense**. Best nDCG@6 per query class: ambiguous -> dense/fusion, constrained -> dense/fusion, discovery -> dense, exact -> lexical/dense/fusion, no-fit -> lexical/dense/fusion, scoped -> lexical/dense/fusion.

