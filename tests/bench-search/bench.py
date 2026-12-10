"""Offline retrieval benchmark replay for npmatch (issue #27).

Runs the production retrieval implementations (Postgres FTS, Qdrant vector
search, RRF fusion from app.search) against disposable local stores seeded
with the frozen corpus, using recorded embeddings only - no provider calls.

Modes replayed on identical inputs:
  lexical  Postgres ts_rank_cd candidate list (top 20)
  dense    Qdrant cosine candidate list with the recorded query vector
  fusion   production RRF over [dense, lexical], metadata-filtered top 6

Usage (inside the bench container, normally via tests/bench-search/run.sh):
  python bench.py            seed stores, replay, print the report
  python bench.py --json     print the machine-readable detail instead
  python bench.py --check    validate the frozen fixture without any services
"""

import asyncio
import json
import os
import sys
import uuid

import fixture
from metrics import (
    CANDIDATE_DEPTH,
    FINAL_DEPTH,
    MODES,
    SUCCESS_DEPTH,
    summarize,
)

FIXTURE_DSN = "postgresql://fixture:fixture@postgres:5432/fixture"
FIXTURE_QDRANT_URL = "http://qdrant:6333"

SCHEMA_STATEMENTS = (
    """CREATE TABLE IF NOT EXISTS index_revisions (
        revision UUID PRIMARY KEY, collection TEXT NOT NULL UNIQUE,
        state TEXT NOT NULL, manifest JSONB NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS active_index (
        singleton BOOLEAN PRIMARY KEY DEFAULT true CHECK (singleton),
        revision UUID REFERENCES index_revisions(revision)
    )""",
    "INSERT INTO active_index(singleton, revision) VALUES(true, NULL) ON CONFLICT DO NOTHING",
    """CREATE TABLE IF NOT EXISTS index_packages (
        revision UUID NOT NULL REFERENCES index_revisions(revision), name TEXT NOT NULL,
        description TEXT, keywords TEXT, version TEXT,
        search_vector tsvector GENERATED ALWAYS AS (
            setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
            setweight(to_tsvector('english', coalesce(description, '')), 'B') ||
            setweight(to_tsvector('english', coalesce(keywords, '')), 'C')
        ) STORED, PRIMARY KEY(revision, name)
    )""",
    """CREATE INDEX IF NOT EXISTS idx_index_packages_search
        ON index_packages USING GIN(search_vector)""",
)


def check_environment() -> None:
    if os.environ.get("DATABASE_CONNECTION_STRING") != FIXTURE_DSN:
        raise SystemExit(f"DATABASE_CONNECTION_STRING must be {FIXTURE_DSN} for the bench fixture")
    if os.environ.get("QDRANT_URL") != FIXTURE_QDRANT_URL:
        raise SystemExit(f"QDRANT_URL must be {FIXTURE_QDRANT_URL} for the bench fixture")
    proxies = [
        name
        for name in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "http_proxy",
            "https_proxy",
            "all_proxy",
        )
        if os.environ.get(name)
    ]
    if proxies:
        raise SystemExit(f"refusing proxy environment variables: {', '.join(proxies)}")


def record(query, mode, candidates, final, indexed) -> dict:
    return {
        "queryId": query["id"],
        "queryClass": query["class"],
        "mode": mode,
        "candidates": candidates,
        "final": final,
        "labels": query["labels"],
        "indexed": indexed,
    }


async def seed(stores, fixture_data) -> dict:
    from qdrant_client.models import Distance, PointStruct, VectorParams

    pool, qdrant = stores
    corpus = fixture_data["corpus"]
    embeddings = fixture_data["embeddings"]
    packages = corpus["packages"]

    revision = uuid.uuid4()
    collection = f"npmatch_bench_{revision.hex}"
    manifest = {
        "schemaVersion": 1,
        "revision": str(revision),
        "collection": collection,
        "source": {
            "identity": corpus["source"]["identity"],
            "sha256": fixture.source_checksum(packages),
            "observedAt": corpus["source"]["observedAt"],
            "rawCount": len(packages),
            "eligibleCount": len(packages),
            "selectedCount": len(packages),
        },
        "model": embeddings["model"],
        "dimensions": embeddings["dimension"],
        "formatVersion": embeddings["formatVersion"],
        "indexedCount": len(packages),
    }

    for statement in SCHEMA_STATEMENTS:
        await pool.execute(statement)
    await qdrant.create_collection(
        collection_name=collection,
        vectors_config=VectorParams(size=embeddings["dimension"], distance=Distance.COSINE),
    )
    await pool.execute(
        """INSERT INTO index_revisions(revision, collection, state, manifest)
           VALUES($1, $2, 'building', $3)""",
        revision,
        collection,
        json.dumps(manifest),
    )

    points = []
    rows = []
    for pkg in packages:
        text = fixture.package_text(pkg, embeddings["packageTextFormat"])
        vector = fixture.decode_sparse(embeddings["packages"][text], embeddings["dimension"])
        points.append(
            PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"npmatch-bench:{pkg['name']}")),
                vector=vector,
                payload={"name": pkg["name"]},
            )
        )
        rows.append((pkg["name"], pkg["description"], ", ".join(pkg["keywords"]), pkg["version"]))

    await qdrant.upsert(collection_name=collection, points=points, wait=True)
    await pool.executemany(
        """INSERT INTO index_packages (revision, name, description, keywords, version)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (revision, name) DO UPDATE SET
             description = EXCLUDED.description,
             keywords = EXCLUDED.keywords,
             version = EXCLUDED.version""",
        [(revision, *row) for row in rows],
    )

    pg_count = await pool.fetchval(
        "SELECT count(*) FROM index_packages WHERE revision = $1", revision
    )
    qdrant_count = await qdrant.count(collection_name=collection, exact=True)
    if pg_count != len(packages) or qdrant_count.count != len(packages):
        raise SystemExit(
            "index reconciliation failed: "
            f"postgres {pg_count}, qdrant {qdrant_count.count}, expected {len(packages)}"
        )

    await pool.execute(
        "UPDATE index_revisions SET state = 'ready' WHERE revision = $1 AND state = 'building'",
        revision,
    )
    await pool.execute(
        "INSERT INTO active_index(singleton, revision) VALUES(true, $1) "
        "ON CONFLICT (singleton) DO UPDATE SET revision = $1",
        revision,
    )
    return {"revision": str(revision), "collection": collection, "manifest": manifest}


async def replay(stores, fixture_data, index) -> list[dict]:
    from app.search import _fetch_metadata, _fts_search, _rrf, _vector_search

    pool, qdrant = stores
    embeddings = fixture_data["embeddings"]
    queries = fixture_data["queries"]["queries"]
    indexed = {pkg["name"] for pkg in fixture_data["corpus"]["packages"]}
    records = []

    for query in queries:
        query_vector = fixture.decode_sparse(
            embeddings["queries"][query["id"]], embeddings["dimension"]
        )
        lexical = await _fts_search(query["text"], uuid.UUID(index["revision"]))
        dense = await _vector_search(query_vector, index["collection"])
        fused = _rrf([dense, lexical])

        for mode, candidates in (
            ("lexical", lexical),
            ("dense", dense),
            ("fusion", fused[:CANDIDATE_DEPTH]),
        ):
            metadata = await _fetch_metadata(candidates[:FINAL_DEPTH], uuid.UUID(index["revision"]))
            known = {row["name"] for row in metadata}
            final = [name for name in candidates[:FINAL_DEPTH] if name in known]
            records.append(record(query, mode, candidates, final, indexed))
    return records


def class_leader(summary: dict, query_class: str) -> str | None:
    scored = {}
    for mode in MODES:
        cell = summary["classes"][query_class][mode]
        if cell["success@3"]["pooled"]:
            scored[mode] = (cell["success@3"]["value"], cell["nDCG@6"]["value"])
    if not scored:
        return None
    return max(scored, key=lambda mode: scored[mode])


def leader_line(summary: dict) -> str:
    best = class_leader(summary, "overall")
    if best is None:
        return "No acceptable-label queries produced defined metrics; no decision is supported."
    other_leads = sorted(
        query_class
        for query_class in summary["classes"]
        if query_class != "overall" and class_leader(summary, query_class) not in (None, best)
    )
    if best == "fusion":
        verdict = (
            "keeping the current fusion (RRF over dense and lexical) without a reranking service"
        )
    else:
        verdict = f"revisiting the current fusion, which trails {best} overall"
    qualifier = f" Single-mode leads remain in: {', '.join(other_leads)}." if other_leads else ""
    return f"The results support {verdict}.{qualifier}"


def format_cell(cell: dict) -> str:
    if cell["value"] is None:
        return f"— (0/{cell['total']})"
    return f"{cell['value']:.2f} ({cell['pooled']}/{cell['total']})"


def render_report(fixture_data, index, summary: dict) -> str:
    corpus = fixture_data["corpus"]
    queries = fixture_data["queries"]["queries"]
    class_counts: dict[str, int] = {}
    for query in queries:
        class_counts[query["class"]] = class_counts.get(query["class"], 0) + 1
    counts = ", ".join(f"{cls} {count}" for cls, count in sorted(class_counts.items()))

    lines = [
        "# Retrieval benchmark — frozen fixture replay",
        "",
        f"Corpus: {len(corpus['packages'])} packages · Queries: {len(queries)} ({counts})",
        f"Index revision: `{index['revision']}` · collection `{index['collection']}`",
        "Corpus source sha256: "
        f"`{index['manifest']['source']['sha256']}` · "
        f"observedAt `{index['manifest']['source']['observedAt']}`",
        "Candidate depth "
        f"{CANDIDATE_DEPTH}, final depth {FINAL_DEPTH}, success depth {SUCCESS_DEPTH}, "
        "RRF over [dense, lexical].",
        "Binary relevance = grade ≥ 2 (3 fully addresses, 2 acceptable, 1 marginal).",
        "Denominator format: value (pooled/total); — marks cells with no acceptable labels.",
        "",
        "## Metrics",
        "",
        "| class | mode | recall@20 | nDCG@6 | success@3 |",
        "|---|---|---|---|---|",
    ]
    for query_class in sorted(summary["classes"]):
        for mode in MODES:
            row = summary["classes"][query_class][mode]
            cells = " | ".join(
                format_cell(row[metric]) for metric in ("recall@20", "nDCG@6", "success@3")
            )
            lines.append(f"| {query_class} | {mode} | {cells} |")

    lines += [
        "",
        "## No-fit tasks (no acceptable result exists; recall/nDCG/success undefined by design)",
        "",
        "| mode | no-fit queries | top-3 false positives (denominator = 3 × queries) |",
        "|---|---|---|",
    ]
    for mode in MODES:
        bucket = summary["noFit"][mode]
        lines.append(
            f"| {mode} | {bucket['queries']} | "
            f"{bucket['top3FalsePositives']}/{bucket['denominator']} |"
        )

    lines += [
        "",
        "## Misses for acceptable packages",
        "",
        "| mode | corpus | retrieval | ranking |",
        "|---|---|---|---|",
    ]
    for mode in MODES:
        misses = summary["misses"][mode]
        lines.append(
            f"| {mode} | {misses['corpus']} | {misses['retrieval']} | {misses['ranking']} |"
        )
    lines += [
        "",
        "corpus = labeled package absent from the indexed corpus ·",
        "retrieval = indexed but absent from the candidate list ·",
        "ranking = in candidates but absent from the final ranking",
        "",
        "## Decision",
        "",
        leader_line(summary),
        "",
        "Thresholds are not derived from this fixture;",
        "it publishes measurements only (issue #27 out-of-scope notes).",
    ]
    return "\n".join(lines)


async def run() -> None:
    from app.db import get_pool
    from app.search import get_qdrant_client

    fixture_data = fixture.load_fixture()
    problems = fixture.check_fixture(fixture_data)
    if problems:
        for problem in problems:
            print(f"fixture problem: {problem}", file=sys.stderr)
        raise SystemExit("frozen fixture failed validation; refusing to replay")

    pool = await get_pool()
    qdrant = get_qdrant_client()
    stores = (pool, qdrant)
    index = await seed(stores, fixture_data)
    records = await replay(stores, fixture_data, index)
    summary = summarize(records)

    if "--json" in sys.argv[1:]:
        detail = [{key: value for key, value in r.items() if key != "indexed"} for r in records]
        print(
            json.dumps(
                {"index": index["manifest"], "summary": summary, "records": detail}, indent=2
            )
        )
    else:
        print(render_report(fixture_data, index, summary))
    await pool.close()


def main() -> None:
    if "--check" in sys.argv[1:]:
        fixture_data = fixture.load_fixture()
        problems = fixture.check_fixture(fixture_data)
        for problem in problems:
            print(f"fixture problem: {problem}", file=sys.stderr)
        raise SystemExit(1 if problems else 0)
    check_environment()
    asyncio.run(run())


if __name__ == "__main__":
    main()
