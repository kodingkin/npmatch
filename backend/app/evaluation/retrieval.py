"""Offline retrieval modes over the frozen corpus.

Three modes are replayed on identical inputs:

* **lexical** - an in-process SQLite FTS5 index (BM25 with field weights) over
  name/description/keywords. This is a documented stand-in for the deployed
  PostgreSQL full-text search; it keeps the same "all query terms must match"
  semantics as ``websearch_to_tsquery`` but is not the production ranker.
* **dense** - cosine similarity over the recorded embeddings, matching the
  Qdrant distance used in production.
* **fusion** - the *production* Reciprocal Rank Fusion, imported from
  ``app.search._rrf`` and applied to the same candidate lists.

The dense and fusion results are faithful to production; the lexical numbers
are an offline approximation and are flagged as such in the report.
"""

from __future__ import annotations

import math
import re
import sqlite3
from collections.abc import Iterable, Sequence

from app.evaluation.dataset import Package
from app.search import _rrf

_TOKEN_RE = re.compile(r"[0-9A-Za-z]+")

# Field weights mirroring the intent of the production setweight() ordering:
# a name hit outranks a description hit, which outranks a keyword hit.
_NAME_WEIGHT = 6.0
_DESCRIPTION_WEIGHT = 1.0
_KEYWORD_WEIGHT = 2.0


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def dense_ranking(query_embedding: Sequence[float], corpus: Iterable[Package], k: int) -> list[str]:
    """Rank the corpus by cosine similarity, breaking ties by name ascending."""
    scored = [(cosine(query_embedding, package.embedding), package.name) for package in corpus]
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [name for _, name in scored[:k]]


class LexicalIndex:
    """SQLite FTS5 lexical index with all-terms-must-match query semantics."""

    def __init__(self, corpus: Iterable[Package]) -> None:
        self._names: list[str] = []
        self._connection = sqlite3.connect(":memory:")
        self._connection.execute(
            "CREATE VIRTUAL TABLE docs USING fts5("
            "name, description, keywords, tokenize='porter unicode61')"
        )
        rows = []
        for rowid, package in enumerate(corpus):
            self._names.append(package.name)
            rows.append((rowid, package.name, package.description, " ".join(package.keywords)))
        self._connection.executemany(
            "INSERT INTO docs(rowid, name, description, keywords) VALUES (?, ?, ?, ?)", rows
        )

    def search(self, query: str, k: int) -> list[str]:
        tokens = _tokenize(query)
        if not tokens:
            return []
        match = " ".join(f'"{token}"' for token in tokens)
        # Weight identifiers are module constants, never user input.
        statement = (
            "SELECT rowid FROM docs WHERE docs MATCH ? "
            f"ORDER BY bm25(docs, {_NAME_WEIGHT}, {_DESCRIPTION_WEIGHT}, {_KEYWORD_WEIGHT}) "
            "LIMIT ?"
        )
        cursor = self._connection.execute(statement, (match, k))
        return [self._names[rowid] for (rowid,) in cursor.fetchall()]


def fusion_ranking(lexical: Sequence[str], dense: Sequence[str], k: int) -> list[str]:
    """Apply production RRF to the two candidate lists and keep the top ``k``."""
    return _rrf([list(dense), list(lexical)])[:k]
