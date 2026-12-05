import asyncio
from uuid import uuid4

from tests.fakes import (
    FakeEmbeddingClient,
    InMemoryVectorStore,
    implements_embedding_protocol,
    implements_vector_store_protocol,
    make_vector_record,
)


def test_fake_embedding_client_satisfies_the_protocol() -> None:
    client = implements_embedding_protocol(FakeEmbeddingClient(dimensions=3))

    vectors = asyncio.run(client.embed_texts(["one", "two"]))

    assert len(vectors) == 2
    assert all(len(vector) == 3 for vector in vectors)


def test_in_memory_vector_store_satisfies_the_protocol() -> None:
    store = implements_vector_store_protocol(InMemoryVectorStore())
    document_id = uuid4()
    first = make_vector_record(uuid4(), document_id, chunk_index=0, text="first")
    second = make_vector_record(uuid4(), document_id, chunk_index=1, text="second")

    async def run() -> list:
        await store.ensure_ready()
        await store.upsert([first, second])
        return await store.search([1.0, 0.0, 0.0, 0.0], 1)

    matches = asyncio.run(run())

    assert len(matches) == 1
    assert matches[0].chunk_id in {first.chunk_id, second.chunk_id}
