import asyncio
import json
import logging
from uuid import uuid4

import httpx
import pytest

from app.config import Settings
from app.providers.vector_store import (
    QdrantVectorStore,
    VectorRecord,
    VectorStoreConfigurationError,
    VectorStoreError,
)
from tests.fakes import make_vector_record

DIMENSIONS = 4


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "qdrant_url": "http://qdrant.test:6333",
        "qdrant_collection": "documents",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_store(transport: httpx.MockTransport, dimensions: int = DIMENSIONS) -> QdrantVectorStore:
    return QdrantVectorStore(make_settings(), httpx.AsyncClient(transport=transport), dimensions)


def test_ensure_ready_keeps_an_existing_collection() -> None:
    collection = f"documents-{uuid4()}"

    def respond(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            assert str(request.url) == f"http://qdrant.test:6333/collections/{collection}"
            return httpx.Response(200, json={"result": {}})
        assert request.method == "PUT"
        assert str(request.url.copy_with(query=None)) == (
            f"http://qdrant.test:6333/collections/{collection}/index"
        )
        assert request.url.params["wait"] == "true"
        assert json.loads(request.content) == {
            "field_name": "document_id",
            "field_schema": "keyword",
        }
        return httpx.Response(200, json={"result": {}})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            store = QdrantVectorStore(
                make_settings(qdrant_collection=collection), client, DIMENSIONS
            )
            await store.ensure_ready()

    asyncio.run(run())


def test_ensure_ready_creates_a_missing_collection() -> None:
    collection = f"documents-{uuid4()}"

    def respond(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET":
            return httpx.Response(404)
        if path.endswith("/index"):
            return httpx.Response(200, json={"result": {}})
        assert request.method == "PUT"
        assert str(request.url) == f"http://qdrant.test:6333/collections/{collection}"
        assert json.loads(request.content) == {"vectors": {"size": 4, "distance": "Cosine"}}
        return httpx.Response(200, json={"result": True})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            store = QdrantVectorStore(
                make_settings(qdrant_collection=collection), client, DIMENSIONS
            )
            await store.ensure_ready()

    asyncio.run(run())


def test_ensure_ready_reports_connection_failure() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await QdrantVectorStore(make_settings(), client, DIMENSIONS).ensure_ready()

    with pytest.raises(VectorStoreError, match="reach the Qdrant service"):
        asyncio.run(run())


def test_upsert_maps_record_metadata_into_the_payload() -> None:
    document_id = uuid4()
    chunk_id = uuid4()
    record = make_vector_record(chunk_id, document_id, chunk_index=2, text="payload text")

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "PUT"
        assert str(request.url.copy_with(query=None)) == (
            "http://qdrant.test:6333/collections/documents/points"
        )
        assert request.url.params["wait"] == "true"
        body = json.loads(request.content)
        assert body["points"] == [
            {
                "id": str(chunk_id),
                "vector": [1.0, 0.0, 0.0, 0.0],
                "payload": {
                    "document_id": str(document_id),
                    "chunk_id": str(chunk_id),
                    "chunk_index": 2,
                    "source_start_char": 20,
                    "source_end_char": 20 + len("payload text"),
                    "text": "payload text",
                },
            }
        ]
        return httpx.Response(200, json={"result": {}})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            store = QdrantVectorStore(make_settings(), client, DIMENSIONS)
            await store.upsert([record])

    asyncio.run(run())


def test_upsert_rejects_wrong_dimensions_before_sending() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected request: {request.url}")

    record = VectorRecord(
        id=str(uuid4()),
        vector=[1.0, 2.0],
        document_id=uuid4(),
        chunk_id=uuid4(),
        chunk_index=0,
        source_start_char=0,
        source_end_char=5,
        text="chunk",
    )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await QdrantVectorStore(make_settings(), client, DIMENSIONS).upsert([record])

    with pytest.raises(VectorStoreError, match="2 dimensions; expected 4"):
        asyncio.run(run())


def test_search_maps_points_to_matches() -> None:
    document_id = uuid4()
    chunk_id = uuid4()

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == "http://qdrant.test:6333/collections/documents/points/query"
        assert json.loads(request.content) == {
            "query": [0.1, 0.2, 0.3, 0.4],
            "limit": 3,
            "with_payload": True,
        }
        return httpx.Response(
            200,
            json={
                "result": {
                    "points": [
                        {
                            "id": str(chunk_id),
                            "score": 0.87,
                            "payload": {
                                "document_id": str(document_id),
                                "chunk_id": str(chunk_id),
                                "chunk_index": 1,
                                "source_start_char": 10,
                                "source_end_char": 20,
                                "text": "matched text",
                            },
                        }
                    ]
                }
            },
        )

    async def run() -> list:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            store = QdrantVectorStore(make_settings(), client, DIMENSIONS)
            return await store.search([0.1, 0.2, 0.3, 0.4], 3)

    matches = asyncio.run(run())

    assert len(matches) == 1
    assert matches[0].chunk_id == chunk_id
    assert matches[0].document_id == document_id
    assert matches[0].score == 0.87
    assert matches[0].text == "matched text"


def test_search_rejects_invalid_point_metadata() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            json={
                "result": {
                    "points": [{"id": "abc", "score": 0.5, "payload": {"document_id": "nope"}}]
                }
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await QdrantVectorStore(make_settings(), client, DIMENSIONS).search([0.0] * 4, 1)

    with pytest.raises(VectorStoreError, match="invalid metadata"):
        asyncio.run(run())


def test_search_rejects_non_positive_limit() -> None:
    async def run() -> None:
        async with httpx.AsyncClient() as client:
            store = QdrantVectorStore(make_settings(), client, DIMENSIONS)
            await store.search([0.0] * 4, 0)

    with pytest.raises(ValueError, match="positive"):
        asyncio.run(run())


def test_http_error_is_reported_without_body() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(500, json={"error": "private detail"})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await QdrantVectorStore(make_settings(), client, DIMENSIONS).search([0.0] * 4, 1)

    with pytest.raises(VectorStoreError, match="HTTP 500") as error:
        asyncio.run(run())

    assert "private detail" not in str(error.value)


def test_list_by_document_scrolls_all_pages() -> None:
    document_id = uuid4()
    first_chunk = uuid4()
    second_chunk = uuid4()
    collection = f"documents-{uuid4()}"
    offsets: list[object] = []

    def point(chunk_id: object, chunk_index: int) -> dict[str, object]:
        return {
            "id": str(chunk_id),
            "payload": {
                "document_id": str(document_id),
                "chunk_id": str(chunk_id),
                "chunk_index": chunk_index,
                "source_start_char": chunk_index * 10,
                "source_end_char": chunk_index * 10 + 5,
                "text": f"text-{chunk_index}",
            },
        }

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == (
            f"http://qdrant.test:6333/collections/{collection}/points/scroll"
        )
        body = json.loads(request.content)
        assert body["filter"] == {
            "must": [{"key": "document_id", "match": {"value": str(document_id)}}]
        }
        assert body["with_payload"] is True
        assert body["with_vector"] is False
        offsets.append(body.get("offset"))
        if "offset" not in body:
            return httpx.Response(
                200,
                json={
                    "result": {
                        "points": [point(first_chunk, 0)],
                        "next_page_offset": 42,
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "result": {
                    "points": [point(second_chunk, 1)],
                    "next_page_offset": None,
                }
            },
        )

    async def run() -> list:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            store = QdrantVectorStore(
                make_settings(qdrant_collection=collection), client, DIMENSIONS
            )
            return await store.list_by_document(document_id)

    matches = asyncio.run(run())

    assert offsets == [None, 42]
    assert [match.chunk_id for match in matches] == [first_chunk, second_chunk]
    assert [match.chunk_index for match in matches] == [0, 1]


def test_list_by_document_creates_missing_index_and_retries() -> None:
    document_id = uuid4()
    chunk_id = uuid4()
    collection = f"documents-{uuid4()}"
    scroll_calls = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal scroll_calls
        if request.url.path.endswith("/index"):
            assert request.method == "PUT"
            assert json.loads(request.content) == {
                "field_name": "document_id",
                "field_schema": "keyword",
            }
            return httpx.Response(200, json={"result": {}})
        assert request.url.path.endswith("/points/scroll")
        scroll_calls += 1
        if scroll_calls == 1:
            return httpx.Response(
                400,
                json={
                    "status": {
                        "error": 'Bad request: Index required but not found for "document_id"'
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "result": {
                    "points": [
                        {
                            "id": str(chunk_id),
                            "payload": {
                                "document_id": str(document_id),
                                "chunk_id": str(chunk_id),
                                "chunk_index": 0,
                                "source_start_char": 0,
                                "source_end_char": 5,
                                "text": "chunk",
                            },
                        }
                    ],
                    "next_page_offset": None,
                }
            },
        )

    async def run() -> list:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            store = QdrantVectorStore(
                make_settings(qdrant_collection=collection), client, DIMENSIONS
            )
            return await store.list_by_document(document_id)

    matches = asyncio.run(run())

    assert scroll_calls == 2
    assert matches[0].chunk_id == chunk_id


def test_list_by_document_logs_the_qdrant_error_body(caplog: pytest.LogCaptureFixture) -> None:
    document_id = uuid4()
    collection = f"documents-{uuid4()}"

    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(400, text='{"status": {"error": "malformed filter"}}')

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            store = QdrantVectorStore(
                make_settings(qdrant_collection=collection), client, DIMENSIONS
            )
            await store.list_by_document(document_id)

    with caplog.at_level(logging.ERROR, logger="palmmind.vector_store"):
        with pytest.raises(VectorStoreError, match="scroll by document_id") as error:
            asyncio.run(run())

    assert "malformed filter" in caplog.text
    assert "malformed filter" not in str(error.value)


def test_requires_a_collection_name() -> None:
    settings = make_settings(qdrant_collection="")

    with pytest.raises(VectorStoreConfigurationError, match="QDRANT_COLLECTION"):
        QdrantVectorStore(settings, httpx.AsyncClient(), DIMENSIONS)


def test_api_key_is_sent_when_configured() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-key"] == "test-key-not-a-real-credential"
        return httpx.Response(200, json={"result": {}})

    async def run() -> None:
        settings = make_settings(qdrant_api_key="test-key-not-a-real-credential")
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await QdrantVectorStore(settings, client, DIMENSIONS).ensure_ready()

    asyncio.run(run())
