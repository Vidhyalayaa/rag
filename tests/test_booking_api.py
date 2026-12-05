import asyncio
from datetime import datetime, timezone
from pathlib import Path

import fakeredis.aioredis
import httpx
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_booking_flow,
    get_conversation_memory,
    get_embedding_client,
    get_llm_client,
    get_vector_store,
)
from app.config import Settings
from app.db.base import Base
from app.db.models.booking import Booking
from app.db.session import build_engine
from app.main import create_app
from app.services.booking import BookingFlow, RedisBookingStateStore, SqlBookingStore
from app.services.memory import RedisConversationMemory
from tests.fakes import FakeEmbeddingClient, InMemoryVectorStore, ScriptedLLMClient
from tests.test_booking_flow import NOW, extraction


def make_app(
    database_url: str,
    redis: fakeredis.aioredis.FakeRedis,
    llm: ScriptedLLMClient,
    session: Session,
) -> FastAPI:
    application = create_app(
        Settings(_env_file=None, environment="test", database_url=database_url)
    )
    store = InMemoryVectorStore()
    application.dependency_overrides[get_conversation_memory] = lambda: (
        RedisConversationMemory(redis, ttl_seconds=60, max_messages=10)
    )
    application.dependency_overrides[get_llm_client] = lambda: llm
    application.dependency_overrides[get_vector_store] = lambda: store
    application.dependency_overrides[get_embedding_client] = lambda: FakeEmbeddingClient()
    application.dependency_overrides[get_booking_flow] = lambda: BookingFlow(
        state_store=RedisBookingStateStore(redis, ttl_seconds=60),
        booking_store=SqlBookingStore(session),
        llm=llm,
        now=lambda: NOW,
    )
    return application


def test_booking_flow_through_chat_api(tmp_path: Path) -> None:
    async def run() -> list[httpx.Response]:
        database_url = f"sqlite+pysqlite:///{tmp_path / 'booking-api.db'}"
        redis = fakeredis.aioredis.FakeRedis()
        engine = build_engine(database_url)
        Base.metadata.create_all(engine)
        session = Session(engine)
        try:
            llm = ScriptedLLMClient(
                [
                    extraction("booking", name="Alice"),
                    extraction("booking", email="alice@example.com"),
                    extraction("booking", date="2026-12-10", time="15:00"),
                    extraction("confirm"),
                ]
            )
            application = make_app(database_url, redis, llm, session)
            responses = []
            async with application.router.lifespan_context(application):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=application),
                    base_url="http://testserver",
                ) as client:
                    for message in (
                        "I want to book an interview, I am Alice",
                        "my email is alice@example.com",
                        "December 10 at 15:00",
                        "yes",
                    ):
                        responses.append(
                            await client.post(
                                "/api/v1/chat",
                                json={"conversation_id": "conv-1", "message": message},
                            )
                        )
            return responses
        finally:
            await redis.aclose()
            session.close()
            engine.dispose()

    responses = asyncio.run(run())

    assert all(response.status_code == 200 for response in responses)
    bodies = [response.json() for response in responses]
    assert bodies[0]["booking"]["missing_fields"] == ["email", "date", "time"]
    assert bodies[2]["booking"]["status"] == "awaiting_confirmation"
    assert bodies[3]["booking"]["status"] == "confirmed"
    assert bodies[3]["booking"]["booking_id"] is not None
    assert bodies[3]["sources"] == []

    database_url = f"sqlite+pysqlite:///{tmp_path / 'booking-api.db'}"
    engine = build_engine(database_url)
    try:
        with Session(engine) as session:
            bookings = list(session.scalars(select(Booking)).all())
    finally:
        engine.dispose()
    assert len(bookings) == 1
    assert bookings[0].candidate_email == "alice@example.com"
    assert bookings[0].scheduled_at.replace(tzinfo=timezone.utc) == datetime(
        2026, 12, 10, 15, 0, tzinfo=timezone.utc
    )
