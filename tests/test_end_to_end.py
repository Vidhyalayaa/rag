import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fakeredis.aioredis
import httpx
from fastapi import FastAPI
from sqlalchemy import select

from app.api.dependencies import (
    get_booking_flow,
    get_conversation_memory,
    get_embedding_client,
    get_llm_client,
    get_redis_client,
    get_vector_store,
)
from app.config import Settings
from app.db.base import Base
from app.db.models.booking import Booking
from app.main import create_app
from app.services.memory import RedisConversationMemory
from tests.fakes import (
    FakeEmbeddingClient,
    FakeLLMClient,
    InMemoryVectorStore,
    ScriptedLLMClient,
)


class NoBookingFlow:
    async def handle_turn(self, conversation_id: str, message: str, history: list) -> None:
        return None


def test_upload_then_chat_retrieves_the_uploaded_document(tmp_path: Path) -> None:
    async def run() -> tuple[httpx.Response, httpx.Response, httpx.Response]:
        database_url = f"sqlite+pysqlite:///{tmp_path / 'e2e.db'}"
        redis = fakeredis.aioredis.FakeRedis()
        store = InMemoryVectorStore()
        application: FastAPI = create_app(
            Settings(_env_file=None, environment="test", database_url=database_url)
        )
        application.dependency_overrides[get_embedding_client] = lambda: FakeEmbeddingClient()
        application.dependency_overrides[get_vector_store] = lambda: store
        application.dependency_overrides[get_llm_client] = lambda: FakeLLMClient()
        application.dependency_overrides[get_conversation_memory] = lambda: (
            RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
        )
        application.dependency_overrides[get_booking_flow] = lambda: NoBookingFlow()
        try:
            async with application.router.lifespan_context(application):
                Base.metadata.create_all(application.state.db_engine)
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=application),
                    base_url="http://testserver",
                ) as client:
                    uploaded = await client.post(
                        "/api/v1/documents",
                        files={"file": ("notes.txt", b"The office opens at nine.", "text/plain")},
                        data={"chunking_strategy": "recursive_structure"},
                    )
                    document_id = uploaded.json()["document_id"]
                    detail = await client.get(f"/api/v1/documents/{document_id}")
                    chat = await client.post(
                        "/api/v1/chat",
                        json={
                            "conversation_id": "e2e-conversation",
                            "message": "When does the office open?",
                        },
                    )
            return uploaded, detail, chat
        finally:
            await redis.aclose()

    uploaded, detail, chat = asyncio.run(run())

    assert uploaded.status_code == 201
    assert uploaded.json()["status"] == "completed"
    assert detail.status_code == 200
    assert detail.json()["chunk_count"] == uploaded.json()["chunk_count"]
    assert chat.status_code == 200
    assert chat.json()["answer"] == "fake answer"
    assert [source["document_id"] for source in chat.json()["sources"]] == [
        uploaded.json()["document_id"]
    ]


def test_chat_booking_confirmation_persists_booking_through_api(
    tmp_path: Path,
) -> None:
    scheduled_at = datetime.now(timezone.utc) + timedelta(days=30)

    async def run() -> tuple[
        httpx.Response,
        httpx.Response,
        tuple[str, str, str, datetime],
    ]:
        database_url = f"sqlite+pysqlite:///{tmp_path / 'booking-e2e.db'}"
        redis = fakeredis.aioredis.FakeRedis()
        llm = ScriptedLLMClient(
            [
                json.dumps(
                    {
                        "intent": "booking",
                        "name": "Alice Example",
                        "email": "alice@example.com",
                        "date": scheduled_at.date().isoformat(),
                        "time": scheduled_at.strftime("%H:%M"),
                    }
                ),
                json.dumps({"intent": "confirm"}),
            ]
        )
        application: FastAPI = create_app(
            Settings(_env_file=None, environment="test", database_url=database_url)
        )
        application.dependency_overrides[get_embedding_client] = (
            lambda: FakeEmbeddingClient()
        )
        application.dependency_overrides[get_vector_store] = lambda: InMemoryVectorStore()
        application.dependency_overrides[get_llm_client] = lambda: llm
        application.dependency_overrides[get_redis_client] = lambda: redis
        application.dependency_overrides[get_conversation_memory] = lambda: (
            RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
        )
        try:
            async with application.router.lifespan_context(application):
                Base.metadata.create_all(application.state.db_engine)
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=application),
                    base_url="http://testserver",
                ) as client:
                    awaiting_confirmation = await client.post(
                        "/api/v1/chat",
                        json={
                            "conversation_id": "booking-e2e",
                            "message": "Book an interview for me.",
                        },
                    )
                    confirmed = await client.post(
                        "/api/v1/chat",
                        json={
                            "conversation_id": "booking-e2e",
                            "message": "Yes, confirm it.",
                        },
                    )
                with application.state.session_factory() as session:
                    booking = session.scalar(select(Booking))
                    assert booking is not None
                    saved_booking = (
                        str(booking.id),
                        booking.candidate_name,
                        booking.candidate_email,
                        booking.scheduled_at,
                    )
            return awaiting_confirmation, confirmed, saved_booking
        finally:
            await redis.aclose()

    awaiting_confirmation, confirmed, saved_booking = asyncio.run(run())

    assert awaiting_confirmation.status_code == 200
    assert awaiting_confirmation.json()["booking"]["status"] == "awaiting_confirmation"
    assert "Reply yes to confirm" in awaiting_confirmation.json()["answer"]
    assert confirmed.status_code == 200
    assert confirmed.json()["booking"]["status"] == "confirmed"
    assert confirmed.json()["booking"]["booking_id"] == saved_booking[0]
    assert saved_booking[:3] == (
        confirmed.json()["booking"]["booking_id"],
        "Alice Example",
        "alice@example.com",
    )
    assert saved_booking[3].replace(tzinfo=timezone.utc) == scheduled_at.replace(
        second=0, microsecond=0
    )
