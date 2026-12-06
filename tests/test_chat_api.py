import asyncio
from pathlib import Path
from uuid import UUID, uuid4

import fakeredis.aioredis
import httpx
from fastapi import FastAPI

from app.api.dependencies import (
    get_booking_flow,
    get_conversation_memory,
    get_embedding_client,
    get_llm_client,
    get_vector_store,
)
from app.config import Settings
from app.main import create_app
from app.providers.embeddings import EmbeddingProviderError
from app.providers.subq import SubQProviderError
from app.providers.vector_store import VectorStoreError
from app.services.memory import ConversationMemoryError, RedisConversationMemory
from tests.fakes import FakeEmbeddingClient, FakeLLMClient, InMemoryVectorStore, make_vector_record


class FailingLLMClient:
    async def complete(self, messages: list) -> str:
        raise SubQProviderError("secret provider detail")


class BrokenMemory:
    async def load(self, conversation_id: str) -> list:
        raise ConversationMemoryError("secret memory detail")

    async def append(self, conversation_id: str, messages: list) -> None:
        raise ConversationMemoryError("secret memory detail")


class FailingEmbeddingClient:
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise EmbeddingProviderError("secret embedding detail")


class FailingVectorStore:
    async def ensure_ready(self) -> None:
        raise VectorStoreError("secret storage detail")

    async def upsert(self, records: list) -> None:
        raise VectorStoreError("secret storage detail")

    async def search(
            self, vector: list[float], limit: int, document_id: UUID | None = None
        ) -> list:
        raise VectorStoreError("secret storage detail")


class NoBookingFlow:
    async def handle_turn(self, conversation_id: str, message: str, history: list) -> None:
        return None


def make_app(
    database_url: str,
    memory: object,
    llm: object,
    store: InMemoryVectorStore,
    embedding: object | None = None,
) -> FastAPI:
    application = create_app(
        Settings(_env_file=None, environment="test", database_url=database_url)
    )
    application.dependency_overrides[get_conversation_memory] = lambda: memory
    application.dependency_overrides[get_llm_client] = lambda: llm
    application.dependency_overrides[get_vector_store] = lambda: store
    application.dependency_overrides[get_embedding_client] = lambda: (
        embedding if embedding is not None else FakeEmbeddingClient()
    )
    application.dependency_overrides[get_booking_flow] = lambda: NoBookingFlow()
    return application


async def post_chat(
    application: FastAPI,
    conversation_id: str,
    message: str,
) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application),
        base_url="http://testserver",
    ) as client:
        return await client.post(
            "/api/v1/chat",
            json={"conversation_id": conversation_id, "message": message},
        )


def test_multi_turn_chat_uses_history_and_returns_sources(tmp_path: Path) -> None:
    async def run() -> tuple[httpx.Response, httpx.Response, FakeLLMClient, list]:
        redis = fakeredis.aioredis.FakeRedis()
        try:
            store = InMemoryVectorStore()
            await store.ensure_ready()
            document_id = uuid4()
            chunk_id = uuid4()
            await store.upsert(
                [make_vector_record(chunk_id, document_id, chunk_index=0, text="policy text")]
            )
            memory = RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
            llm = FakeLLMClient(answer="first answer")
            application = make_app(
                f"sqlite+pysqlite:///{tmp_path / 'chat.db'}", memory, llm, store
            )
            async with application.router.lifespan_context(application):
                first = await post_chat(application, "conv-1", "What is the policy?")
                llm.answer = "second answer"
                second = await post_chat(application, "conv-1", "And the details?")
                history = await memory.load("conv-1")
            return first, second, llm, history
        finally:
            await redis.aclose()

    first, second, llm, history = asyncio.run(run())

    assert first.status_code == 200
    assert first.json()["answer"] == "first answer"
    assert first.json()["conversation_id"] == "conv-1"
    assert len(first.json()["sources"]) == 1
    assert second.json()["answer"] == "second answer"
    second_prompt = [message.content for message in llm.calls[1]]
    assert "What is the policy?" in second_prompt
    assert "first answer" in second_prompt
    first_prompt = " ".join(message.content for message in llm.calls[0])
    assert "ONLY from the document context" in first_prompt
    assert "pradipbhatt.com.np" in first_prompt
    assert [item.role for item in history] == ["user", "assistant", "user", "assistant"]


def test_no_matching_documents_yields_no_sources(tmp_path: Path) -> None:
    async def run() -> tuple[httpx.Response, FakeLLMClient]:
        redis = fakeredis.aioredis.FakeRedis()
        try:
            store = InMemoryVectorStore()
            await store.ensure_ready()
            memory = RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
            llm = FakeLLMClient()
            application = make_app(
                f"sqlite+pysqlite:///{tmp_path / 'chat.db'}", memory, llm, store
            )
            async with application.router.lifespan_context(application):
                response = await post_chat(application, "conv-1", "Anything?")
            return response, llm
        finally:
            await redis.aclose()

    response, llm = asyncio.run(run())

    assert response.status_code == 200
    assert response.json()["sources"] == []
    assert any("no matching documents" in message.content for message in llm.calls[0])


def test_llm_provider_error_returns_502_without_details(tmp_path: Path) -> None:
    async def run() -> httpx.Response:
        redis = fakeredis.aioredis.FakeRedis()
        try:
            store = InMemoryVectorStore()
            await store.ensure_ready()
            memory = RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
            application = make_app(
                f"sqlite+pysqlite:///{tmp_path / 'chat.db'}", memory, FailingLLMClient(), store
            )
            async with application.router.lifespan_context(application):
                return await post_chat(application, "conv-1", "Hello")
        finally:
            await redis.aclose()

    response = asyncio.run(run())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_error"
    assert "secret provider detail" not in response.text


def test_embedding_error_during_retrieval_returns_502(tmp_path: Path) -> None:
    async def run() -> httpx.Response:
        redis = fakeredis.aioredis.FakeRedis()
        try:
            store = InMemoryVectorStore()
            memory = RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
            application = make_app(
                f"sqlite+pysqlite:///{tmp_path / 'chat.db'}",
                memory,
                FakeLLMClient(),
                store,
                embedding=FailingEmbeddingClient(),
            )
            async with application.router.lifespan_context(application):
                return await post_chat(application, "conv-1", "Hello")
        finally:
            await redis.aclose()

    response = asyncio.run(run())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_error"


def test_vector_store_error_during_retrieval_returns_502(tmp_path: Path) -> None:
    async def run() -> httpx.Response:
        redis = fakeredis.aioredis.FakeRedis()
        try:
            memory = RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
            application = make_app(
                f"sqlite+pysqlite:///{tmp_path / 'chat.db'}",
                memory,
                FakeLLMClient(),
                FailingVectorStore(),
            )
            async with application.router.lifespan_context(application):
                return await post_chat(application, "conv-1", "Hello")
        finally:
            await redis.aclose()

    response = asyncio.run(run())

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "provider_error"
    assert "secret storage detail" not in response.text


def test_memory_error_returns_503_without_details(tmp_path: Path) -> None:
    async def run() -> httpx.Response:
        store = InMemoryVectorStore()
        application = make_app(
            f"sqlite+pysqlite:///{tmp_path / 'chat.db'}", BrokenMemory(), FakeLLMClient(), store
        )
        async with application.router.lifespan_context(application):
            return await post_chat(application, "conv-1", "Hello")

    response = asyncio.run(run())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "memory_unavailable"
    assert "secret memory detail" not in response.text


def test_blank_message_is_rejected(tmp_path: Path) -> None:
    async def run() -> httpx.Response:
        redis = fakeredis.aioredis.FakeRedis()
        try:
            store = InMemoryVectorStore()
            memory = RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
            application = make_app(
                f"sqlite+pysqlite:///{tmp_path / 'chat.db'}", memory, FakeLLMClient(), store
            )
            async with application.router.lifespan_context(application):
                return await post_chat(application, "conv-1", "   ")
        finally:
            await redis.aclose()

    response = asyncio.run(run())

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
