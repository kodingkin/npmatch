from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.search import package_search


@pytest.fixture(autouse=True)
def versioned_mode(monkeypatch):
    monkeypatch.setenv("INDEX_READER_MODE", "versioned")


@pytest.mark.asyncio
async def test_vector_search_skips_missing_metadata():
    hit = MagicMock()
    hit.payload = {"name": "missing"}

    qdrant = MagicMock()
    qdrant.query_points = AsyncMock(return_value=MagicMock(points=[hit]))

    mock_pool = MagicMock()
    mock_pool.fetch = AsyncMock(return_value=[])

    with (
        patch(
            "app.search._active_index", AsyncMock(return_value={"revision": "a", "collection": "a"})
        ),
        patch("app.search.get_qdrant_client", return_value=qdrant),
        patch("app.search.get_pool", AsyncMock(return_value=mock_pool)),
        patch("app.search._fts_search", AsyncMock(return_value=[])),
        patch("app.search._embed_query", AsyncMock(return_value=[0.1])),
    ):
        result = await package_search("missing")

    assert result == []


@pytest.mark.asyncio
async def test_hybrid_fusion_vector_and_fts():
    hit = MagicMock()
    hit.payload = {"name": "axios"}

    qdrant = MagicMock()
    qdrant.query_points = AsyncMock(return_value=MagicMock(points=[hit]))

    fts_results = ["react"]

    rows = [
        {
            "name": "axios",
            "description": "http client",
            "keywords": ["http"],
            "version": "1.0.0",
        },
        {
            "name": "react",
            "description": "ui lib",
            "keywords": ["ui"],
            "version": "18.0.0",
        },
    ]

    mock_pool = MagicMock()
    mock_pool.fetch = AsyncMock(return_value=rows)

    with (
        patch(
            "app.search._active_index", AsyncMock(return_value={"revision": "a", "collection": "a"})
        ),
        patch("app.search.get_qdrant_client", return_value=qdrant),
        patch("app.search.get_pool", AsyncMock(return_value=mock_pool)),
        patch("app.search._fts_search", AsyncMock(return_value=fts_results)),
        patch("app.search._embed_query", AsyncMock(return_value=[0.1, 0.2])),
    ):
        result = await package_search("frontend")

    assert len(result) == 2
    names = {r["name"] for r in result}
    assert names == {"axios", "react"}


@pytest.mark.asyncio
async def test_rrf_ordering_prefers_shared_results():
    hit = MagicMock()
    hit.payload = {"name": "axios"}

    qdrant = MagicMock()
    qdrant.query_points = AsyncMock(
        return_value=MagicMock(points=[hit, MagicMock(payload={"name": "lodash"})])
    )

    fts_results = ["axios", "react"]

    rows = [
        {"name": "axios", "description": "", "keywords": [], "version": "1"},
        {"name": "lodash", "description": "", "keywords": [], "version": "1"},
        {"name": "react", "description": "", "keywords": [], "version": "1"},
    ]

    mock_pool = MagicMock()
    mock_pool.fetch = AsyncMock(return_value=rows)

    with (
        patch(
            "app.search._active_index", AsyncMock(return_value={"revision": "a", "collection": "a"})
        ),
        patch("app.search.get_qdrant_client", return_value=qdrant),
        patch("app.search.get_pool", AsyncMock(return_value=mock_pool)),
        patch("app.search._fts_search", AsyncMock(return_value=fts_results)),
        patch("app.search._embed_query", AsyncMock(return_value=[0.1])),
    ):
        result = await package_search("test")

    assert result[0]["name"] == "axios"


@pytest.mark.asyncio
async def test_revision_stays_pinned_during_switch():
    import asyncio

    from app import search

    started = asyncio.Event()
    resume = asyncio.Event()
    observed = []
    active = {"revision": "a", "collection": "collection-a"}
    pool = MagicMock()

    async def active_row(*args):
        return {
            **active,
            "state": "ready",
            "manifest": {
                "schemaVersion": 1,
                "model": "text-embedding-3-small",
                "dimensions": 1536,
                "formatVersion": 1,
                **active,
            },
        }

    pool.fetchrow = active_row

    async def vector(embedding, collection):
        observed.append(("vector", collection))
        started.set()
        await resume.wait()
        return ["a"]

    async def lexical(query, revision):
        observed.append(("lexical", revision))
        return ["a"]

    async def metadata(names, revision):
        observed.append(("metadata", revision))
        return [{"name": "a", "description": "", "keywords": "", "version": "1"}]

    with (
        patch("app.search.get_pool", AsyncMock(return_value=pool)),
        patch("app.search._embed_query", AsyncMock(return_value=[0.1])),
        patch("app.search._vector_search", vector),
        patch("app.search._fts_search", lexical),
        patch("app.search._fetch_metadata", metadata),
    ):
        task = asyncio.create_task(search.package_search("query"))
        await started.wait()
        active.update(revision="b", collection="collection-b")
        resume.set()
        assert (await task)[0]["version"] == "1"
    assert observed == [("vector", "collection-a"), ("lexical", "a"), ("metadata", "a")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field,value", [("model", "other"), ("dimensions", 2), ("formatVersion", 2)]
)
async def test_reject_incompatible_manifest(field, value):
    from app.search import IndexCompatibilityError, _active_index

    manifest = {
        "schemaVersion": 1,
        "model": "text-embedding-3-small",
        "dimensions": 1536,
        "formatVersion": 1,
        "revision": "a",
        "collection": "a",
    }
    manifest[field] = value
    pool = MagicMock()
    pool.fetchrow = AsyncMock(
        return_value={"revision": "a", "collection": "a", "state": "ready", "manifest": manifest}
    )
    with (
        patch("app.search.get_pool", AsyncMock(return_value=pool)),
        pytest.raises(IndexCompatibilityError),
    ):
        await _active_index()


@pytest.mark.asyncio
async def test_legacy_index_without_pointer_is_actionable():
    from app.search import IndexCompatibilityError, _active_index

    pool = MagicMock()
    pool.fetchrow = AsyncMock(return_value=None)
    with (
        patch("app.search.get_pool", AsyncMock(return_value=pool)),
        pytest.raises(IndexCompatibilityError, match="build and select"),
    ):
        await _active_index()


@pytest.mark.asyncio
async def test_incomplete_manifest_is_rejected():
    from app.search import IndexCompatibilityError, _active_index

    pool = MagicMock()
    pool.fetchrow = AsyncMock(
        return_value={"revision": "a", "collection": "a", "state": "building", "manifest": {}}
    )
    with (
        patch("app.search.get_pool", AsyncMock(return_value=pool)),
        pytest.raises(IndexCompatibilityError, match="incomplete or incompatible"),
    ):
        await _active_index()


@pytest.mark.asyncio
async def test_default_legacy_reader_does_not_resolve_manifest(monkeypatch):
    monkeypatch.delenv("INDEX_READER_MODE", raising=False)
    with (
        patch(
            "app.search._active_index",
            AsyncMock(side_effect=AssertionError("unexpected manifest read")),
        ),
        patch("app.search._embed_query", AsyncMock(return_value=[0.1])),
        patch("app.search._vector_search", AsyncMock(return_value=[])) as vector,
        patch("app.search._fts_search", AsyncMock(return_value=[])) as lexical,
    ):
        assert await package_search("query") == []
    vector.assert_awaited_once_with([0.1], "npmatch")
    lexical.assert_awaited_once_with("query", None)


@pytest.mark.asyncio
async def test_invalid_reader_mode_fails_closed(monkeypatch):
    from app.search import IndexCompatibilityError

    monkeypatch.setenv("INDEX_READER_MODE", "typo")
    with pytest.raises(IndexCompatibilityError, match="INDEX_READER_MODE"):
        await package_search("query")
