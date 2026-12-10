"""Frozen fixture loading, validation, and offline consistency checks.

The fixture is data only: corpus packages, labeled queries, and recorded
sparse embeddings. Validation is pure Python so it runs without any services.
"""

import hashlib
import json
import math
import os

FIXTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
CORPUS_FILE = "corpus.json"
QUERIES_FILE = "queries.json"
EMBEDDINGS_FILE = "embeddings.json"

QUERY_CLASSES = ("exact", "discovery", "constrained", "ambiguous", "no-fit")
LABEL_GRADES = (1, 2, 3)
TIE_MARGIN = 1e-5
CANDIDATE_DEPTH = 20


def load_json(filename: str) -> dict:
    with open(os.path.join(FIXTURE_DIR, filename), encoding="utf-8") as handle:
        return json.load(handle)


def load_fixture() -> dict:
    return {
        "corpus": load_json(CORPUS_FILE),
        "queries": load_json(QUERIES_FILE),
        "embeddings": load_json(EMBEDDINGS_FILE),
    }


def package_text(pkg: dict, package_text_format: str) -> str:
    keywords = ", ".join(pkg["keywords"])
    return package_text_format.format(
        name=pkg["name"], description=pkg["description"], keywords=keywords
    )


def decode_sparse(sparse: dict, dimension: int) -> list[float]:
    vector = [0.0] * dimension
    for index, value in sparse.items():
        vector[int(index)] = float(value)
    return vector


def source_checksum(packages: list[dict]) -> str:
    canonical = json.dumps(packages, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def check_fixture(fixture: dict) -> list[str]:
    """Return a list of problems; an empty list means the fixture is consistent.

    Beyond structural integrity this also replays the dense ranking offline
    (recorded vectors, pure cosine) and verifies that adjacent cosine scores
    stay apart by more than TIE_MARGIN inside the candidate depth, so Qdrant's
    float32 scores cannot reorder the frozen ranking between runs.
    """
    problems: list[str] = []
    corpus = fixture["corpus"]
    queries = fixture["queries"]
    embeddings = fixture["embeddings"]

    if corpus.get("schema") != 1 or queries.get("schema") != 1:
        problems.append("fixture schema must be 1")
        return problems

    packages = corpus["packages"]
    names = [pkg["name"] for pkg in packages]
    if len(names) != len(set(names)):
        problems.append("duplicate package names in corpus")
    if corpus["source"]["observedAt"] != corpus["frozenAt"]:
        problems.append("corpus observedAt must equal frozenAt")

    dimension = embeddings["dimension"]
    fmt = embeddings["packageTextFormat"]

    package_vectors: dict[str, list[float]] = {}
    for pkg in packages:
        text = package_text(pkg, fmt)
        sparse = embeddings["packages"].get(text)
        if sparse is None:
            problems.append(f"missing recorded embedding for package {pkg['name']}")
            continue
        vector = decode_sparse(sparse, dimension)
        package_vectors[pkg["name"]] = vector
        if _vector_problems(text, sparse, dimension):
            problems.append(f"invalid recorded embedding for package {pkg['name']}")

    query_ids = [query["id"] for query in queries["queries"]]
    if len(query_ids) != len(set(query_ids)):
        problems.append("duplicate query ids")

    for query in queries["queries"]:
        if query["class"] not in QUERY_CLASSES:
            problems.append(f"{query['id']}: unknown class {query['class']}")
        bad = [n for n, g in query["labels"].items() if g not in LABEL_GRADES]
        if bad:
            problems.append(f"{query['id']}: labels outside {LABEL_GRADES}: {bad}")
        unknown = [n for n in query["labels"] if n not in package_vectors]
        if unknown:
            problems.append(
                f"{query['id']}: labels reference packages outside the corpus: {unknown}"
            )
        if query["class"] == "no-fit" and query["labels"]:
            problems.append(f"{query['id']}: no-fit queries must have empty labels")
        sparse = embeddings["queries"].get(query["id"])
        if sparse is None:
            problems.append(f"{query['id']}: missing recorded query embedding")
            continue
        if _vector_problems(query["id"], sparse, dimension):
            problems.append(f"{query['id']}: invalid recorded query embedding")
            continue
        if query["text"] and query["text"] != query["text"].strip():
            problems.append(f"{query['id']}: query text has leading or trailing whitespace")

        query_vector = decode_sparse(sparse, dimension)
        scores = sorted(
            ((cosine(query_vector, package_vectors[name]), name) for name in package_vectors),
            reverse=True,
        )
        candidates = scores[:CANDIDATE_DEPTH]
        gaps = [candidates[i][0] - candidates[i + 1][0] for i in range(len(candidates) - 1)]
        if gaps and min(gaps) <= TIE_MARGIN:
            problems.append(
                f"{query['id']}: adjacent cosine scores differ by <= {TIE_MARGIN} in the top 20;"
                " float32 rounding could reorder runs"
            )

    return problems


def _vector_problems(key: str, sparse: dict, dimension: int) -> list[str]:
    issues = []
    for index, value in sparse.items():
        try:
            position = int(index)
        except (TypeError, ValueError):
            issues.append(f"{key}: non-integer index {index!r}")
            continue
        if not 0 <= position < dimension:
            issues.append(f"{key}: index {position} outside dimension {dimension}")
        if not math.isfinite(value) or abs(value) > 1.0:
            issues.append(f"{key}: value {value} outside (0, 1]")
    return issues


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    return dot / (norm_a * norm_b)
