import asyncio
from uuid import UUID, uuid4

import pytest

from app.providers.vector_store import VectorStoreError
from app.services.retrieval import RetrievalService
from tests.fakes import FakeEmbeddingClient, InMemoryVectorStore, make_vector_record


def make_service(
    store: InMemoryVectorStore,
    embedding: FakeEmbeddingClient | None = None,
    default_limit: int = 5,
    max_limit: int = 10,
    context_max_chars: int = 1000,
) -> RetrievalService:
    return RetrievalService(
        embedding_client=embedding if embedding is not None else FakeEmbeddingClient(),
        vector_store=store,
        default_limit=default_limit,
        max_limit=max_limit,
        context_max_chars=context_max_chars,
    )


async def ready_store() -> InMemoryVectorStore:
    store = InMemoryVectorStore()
    await store.ensure_ready()
    return store


def test_retrieve_orders_by_score_and_respects_limit() -> None:
    async def run() -> list:
        store = await ready_store()
        document_id = uuid4()
        low = make_vector_record(uuid4(), document_id, chunk_index=0, vector=[0.1, 0.0, 0.0, 0.0])
        high = make_vector_record(uuid4(), document_id, chunk_index=1, vector=[0.9, 0.0, 0.0, 0.0])
        mid = make_vector_record(uuid4(), document_id, chunk_index=2, vector=[0.5, 0.0, 0.0, 0.0])
        await store.upsert([low, mid, high])
        service = make_service(store)
        return await service.retrieve("query text", limit=2)

    results = asyncio.run(run())

    assert [result.chunk_index for result in results] == [1, 2]
    assert results[0].score > results[1].score


def test_query_is_embedded_as_given() -> None:
    async def run() -> None:
        store = await ready_store()
        embedding = FakeEmbeddingClient()
        service = make_service(store, embedding)
        await service.retrieve("  exact query  ")

        assert embedding.calls == [["  exact query  "]]

    asyncio.run(run())


def test_default_and_maximum_limits_are_applied() -> None:
    async def run() -> list:
        store = await ready_store()
        document_id = uuid4()
        await store.upsert(
            [
                make_vector_record(
                    uuid4(), document_id, chunk_index=index, vector=[1.0, 0.0, 0.0, 0.0]
                )
                for index in range(6)
            ]
        )
        service = make_service(store, default_limit=2, max_limit=4)
        assert len(await service.retrieve("query")) == 2
        return await service.retrieve("query", limit=99)

    assert len(asyncio.run(run())) == 4


def test_empty_query_and_nonpositive_limit_are_rejected() -> None:
    async def run(query: str, limit: int | None) -> None:
        store = await ready_store()
        await make_service(store).retrieve(query, limit)

    with pytest.raises(ValueError, match="cannot be empty"):
        asyncio.run(run("   ", None))
    with pytest.raises(ValueError, match="must be positive"):
        asyncio.run(run("query", 0))


def test_no_matches_yields_empty_results_and_context() -> None:
    async def run() -> tuple[list, object]:
        store = await ready_store()
        service = make_service(store)
        results = await service.retrieve("query")
        return results, service.compose_context(results)

    results, context = asyncio.run(run())

    assert results == []
    assert context.text == ""
    assert context.sources == []
    assert context.truncated is False


def test_context_includes_source_boundaries_for_each_result() -> None:
    async def run() -> tuple[list, object]:
        store = await ready_store()
        document_id = uuid4()
        chunk_id = uuid4()
        await store.upsert([make_vector_record(chunk_id, document_id, chunk_index=3, text="alpha")])
        service = make_service(store)
        results = await service.retrieve("query")
        return results, service.compose_context(results)

    results, context = asyncio.run(run())
    header = (
        f"[Source 1: document {results[0].document_id}, chunk 3, chars 30-35]\nalpha"
    )

    assert context.text == header
    assert context.sources == results
    assert context.truncated is False


def test_context_is_bounded_and_reports_truncation() -> None:
    async def run() -> object:
        store = await ready_store()
        document_id = uuid4()
        await store.upsert(
            [
                make_vector_record(
                    uuid4(),
                    document_id,
                    chunk_index=index,
                    text="x" * 80,
                    vector=[1.0, 0.0, 0.0, 0.0],
                )
                for index in range(3)
            ]
        )
        service = make_service(store, context_max_chars=200)
        results = await service.retrieve("query")
        return service.compose_context(results)

    context = asyncio.run(run())

    assert context.truncated is True
    assert len(context.text) <= 200
    assert len(context.sources) < 3


def test_context_truncates_a_single_oversized_top_result() -> None:
    async def run() -> object:
        store = await ready_store()
        await store.upsert([make_vector_record(uuid4(), uuid4(), text="y" * 500)])
        service = make_service(store, context_max_chars=120)
        results = await service.retrieve("query")
        return service.compose_context(results)

    context = asyncio.run(run())

    assert context.truncated is True
    assert len(context.text) <= 120
    assert len(context.sources) == 1


def test_vector_store_errors_are_propagated() -> None:
    class BrokenStore:
        async def ensure_ready(self) -> None:
            return None

        async def upsert(self, records: list) -> None:
            return None

        async def search(
            self, vector: list[float], limit: int, document_id: UUID | None = None
        ) -> list:
            raise VectorStoreError("storage unavailable")

    async def run() -> None:
        service = RetrievalService(
            embedding_client=FakeEmbeddingClient(),
            vector_store=BrokenStore(),
            default_limit=5,
            max_limit=10,
            context_max_chars=1000,
        )
        await service.retrieve("query")

    with pytest.raises(VectorStoreError, match="storage unavailable"):
        asyncio.run(run())


def test_invalid_service_configuration_is_rejected() -> None:
    store = InMemoryVectorStore()

    with pytest.raises(ValueError, match="cannot exceed"):
        RetrievalService(FakeEmbeddingClient(), store, 10, 5, 1000)
    with pytest.raises(ValueError, match="context size"):
        RetrievalService(FakeEmbeddingClient(), store, 5, 10, 0)
