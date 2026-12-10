"""Loader and schema validation for the frozen evaluation dataset.

The dataset is the artifact that must be frozen *before* tuning: a corpus, a
query split covering exact/scoped, discovery, constrained, ambiguous and no-fit
tasks, and judged relevance grades. ``load_dataset`` validates structure,
embedding shape, label grades and the recorded corpus checksum so a drifted or
hand-edited fixture fails loudly instead of producing silent numbers.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from app.evaluation.metrics import relevant_names

DATASET_PATH = Path(__file__).with_name("frozen_dataset.json")
SCHEMA_VERSION = 1
KNOWN_CLASSES = {"exact", "scoped", "discovery", "constrained", "ambiguous", "no-fit"}
KNOWN_GRADES = {0, 1, 2}


class DatasetError(ValueError):
    """Raised when the frozen dataset is malformed or has drifted."""


@dataclass(frozen=True)
class Package:
    name: str
    description: str
    keywords: tuple[str, ...]
    version: str
    embedding: tuple[float, ...]


@dataclass(frozen=True)
class Query:
    id: str
    text: str
    query_class: str
    judged: bool
    embedding: tuple[float, ...]
    judgments: dict[str, int]
    disagreements: str | None

    def relevant(self) -> set[str]:
        return relevant_names(self.judgments)


@dataclass(frozen=True)
class Dataset:
    name: str
    frozen_at: str
    judgment_policy: str
    embedding_note: str
    candidate_limit: int
    final_limit: int
    source: dict
    corpus: tuple[Package, ...]
    queries: tuple[Query, ...]

    def package_names(self) -> set[str]:
        return {package.name for package in self.corpus}


def corpus_checksum(corpus: tuple[Package, ...]) -> str:
    """SHA-256 over the canonical corpus representation recorded at freeze time."""
    canonical = [
        {
            "name": package.name,
            "description": package.description,
            "keywords": list(package.keywords),
            "version": package.version,
            "embedding": list(package.embedding),
        }
        for package in corpus
    ]
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _fail(message: str) -> None:
    raise DatasetError(message)


def load_dataset(path: Path = DATASET_PATH) -> Dataset:
    raw = json.loads(path.read_text())
    if raw.get("schemaVersion") != SCHEMA_VERSION:
        _fail(f"Unsupported dataset schemaVersion: {raw.get('schemaVersion')!r}")

    corpus_raw = raw.get("corpus")
    queries_raw = raw.get("queries")
    if not isinstance(corpus_raw, list) or not corpus_raw:
        _fail("corpus must be a non-empty list")
    if not isinstance(queries_raw, list) or not queries_raw:
        _fail("queries must be a non-empty list")

    corpus: list[Package] = []
    names: set[str] = set()
    dimensions: int | None = None
    for entry in corpus_raw:
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            _fail("corpus package is missing a name")
        if name in names:
            _fail(f"duplicate corpus package: {name}")
        names.add(name)
        embedding = entry.get("embedding")
        if not isinstance(embedding, list) or not embedding:
            _fail(f"corpus package {name} has no embedding")
        if dimensions is None:
            dimensions = len(embedding)
        elif len(embedding) != dimensions:
            _fail(
                f"corpus package {name} embedding has {len(embedding)} dims, expected {dimensions}"
            )
        corpus.append(
            Package(
                name=name,
                description=entry.get("description", ""),
                keywords=tuple(entry.get("keywords", [])),
                version=entry.get("version", "1.0.0"),
                embedding=tuple(float(value) for value in embedding),
            )
        )

    queries: list[Query] = []
    query_ids: set[str] = set()
    for entry in queries_raw:
        query_id = entry.get("id")
        if not isinstance(query_id, str) or not query_id:
            _fail("query is missing an id")
        if query_id in query_ids:
            _fail(f"duplicate query id: {query_id}")
        query_ids.add(query_id)
        query_class = entry.get("class")
        if query_class not in KNOWN_CLASSES:
            _fail(f"query {query_id} has unknown class: {query_class!r}")
        embedding = entry.get("embedding")
        if not isinstance(embedding, list) or len(embedding) != dimensions:
            _fail(f"query {query_id} embedding does not match corpus dimensions")
        judgments: dict[str, int] = {}
        for judgment in entry.get("judgments", []):
            grade = judgment.get("grade")
            if grade not in KNOWN_GRADES:
                _fail(f"query {query_id} has invalid grade: {grade!r}")
            judgments[judgment["name"]] = grade
        queries.append(
            Query(
                id=query_id,
                text=entry["text"],
                query_class=query_class,
                judged=bool(entry.get("judged", True)),
                embedding=tuple(float(value) for value in embedding),
                judgments=judgments,
                disagreements=entry.get("disagreements"),
            )
        )

    dataset = Dataset(
        name=raw.get("name", ""),
        frozen_at=raw.get("frozenAt", ""),
        judgment_policy=raw.get("judgmentPolicy", ""),
        embedding_note=raw.get("embeddingNote", ""),
        candidate_limit=int(raw.get("candidateLimit", 20)),
        final_limit=int(raw.get("finalLimit", 6)),
        source=raw.get("source", {}),
        corpus=tuple(corpus),
        queries=tuple(queries),
    )

    if dataset.source.get("corpusSha256") != corpus_checksum(dataset.corpus):
        _fail("corpus checksum mismatch; the frozen corpus was edited without updating provenance")
    if dataset.source.get("packageCount") not in (None, len(dataset.corpus)):
        _fail("source.packageCount does not match the corpus")
    if dataset.source.get("queryCount") not in (None, len(dataset.queries)):
        _fail("source.queryCount does not match the queries")

    return dataset
