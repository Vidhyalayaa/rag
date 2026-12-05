import asyncio
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models.booking import Booking
from app.db.session import build_engine
from app.services.booking import (
    BookingFlow,
    BookingPersistenceError,
    RedisBookingStateStore,
    SqlBookingStore,
)
from tests.fakes import ScriptedLLMClient

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def extraction(
    intent: str,
    name: str | None = None,
    email: str | None = None,
    date: str | None = None,
    time: str | None = None,
) -> str:
    import json

    return json.dumps(
        {"intent": intent, "name": name, "email": email, "date": date, "time": time}
    )


class FailingBookingStore:
    def save(
        self,
        name: str,
        email: str,
        scheduled_at: datetime,
        confirmed_at: datetime,
    ) -> UUID:
        raise BookingPersistenceError("database write failed")


def make_flow(
    tmp_path: Path,
    responses: list[str],
    booking_store: object | None = None,
) -> tuple[BookingFlow, ScriptedLLMClient, Session, fakeredis.aioredis.FakeRedis, object]:
    redis = fakeredis.aioredis.FakeRedis()
    engine = build_engine(f"sqlite+pysqlite:///{tmp_path / 'bookings.db'}")
    Base.metadata.create_all(engine)
    session = Session(engine)
    llm = ScriptedLLMClient(responses)
    flow = BookingFlow(
        state_store=RedisBookingStateStore(redis, ttl_seconds=60),
        booking_store=(
            booking_store if booking_store is not None else SqlBookingStore(session)
        ),
        llm=llm,
        now=lambda: NOW,
    )
    return flow, llm, session, redis, engine


def booking_rows(session: Session) -> list[Booking]:
    return list(session.scalars(select(Booking)).all())


def test_ordinary_question_is_not_treated_as_a_booking(tmp_path: Path) -> None:
    async def run() -> None:
        flow, _, _, redis, engine = make_flow(tmp_path, [extraction("none")])
        try:
            assert await flow.handle_turn("conv-1", "What is the vacation policy?", []) is None
        finally:
            await redis.aclose()
            engine.dispose()

    asyncio.run(run())


def test_fields_are_collected_one_follow_up_at_a_time(tmp_path: Path) -> None:
    async def run() -> list:
        flow, _, _, redis, engine = make_flow(
            tmp_path,
            [
                extraction("booking", name="Alice"),
                extraction("booking", email="alice@example.com"),
                extraction("booking", date="2026-12-10"),
                extraction("booking", time="15:00"),
            ],
        )
        try:
            outcomes = []
            for message in (
                "I want to book an interview, I am Alice",
                "my email is alice@example.com",
                "December 10",
                "at 15:00",
            ):
                outcomes.append(await flow.handle_turn("conv-1", message, []))
            return outcomes
        finally:
            await redis.aclose()
            engine.dispose()

    outcomes = asyncio.run(run())

    assert outcomes[0] is not None and "email" in outcomes[0].reply
    assert outcomes[0].info.missing_fields == ["email", "date", "time"]
    assert outcomes[1] is not None and outcomes[1].info.missing_fields == ["date", "time"]
    assert outcomes[2] is not None and outcomes[2].info.missing_fields == ["time"]
    assert outcomes[3] is not None
    assert outcomes[3].info.status == "awaiting_confirmation"
    assert "Reply yes to confirm" in outcomes[3].reply


def test_confirmation_persists_once_and_clears_state(tmp_path: Path) -> None:
    async def run() -> tuple:
        flow, _, session, redis, engine = make_flow(
            tmp_path,
            [
                extraction(
                    "booking",
                    name="Alice",
                    email="alice@example.com",
                    date="2026-12-10",
                    time="15:00",
                ),
                extraction("confirm"),
                extraction("confirm"),
            ],
        )
        try:
            await flow.handle_turn("conv-1", "book me", [])
            confirmed = await flow.handle_turn("conv-1", "yes", [])
            duplicate = await flow.handle_turn("conv-1", "yes", [])
            return confirmed, duplicate, booking_rows(session)
        finally:
            await redis.aclose()
            engine.dispose()

    confirmed, duplicate, rows = asyncio.run(run())

    assert confirmed.info.status == "confirmed"
    assert confirmed.info.booking_id is not None
    assert duplicate.info.status == "idle"
    assert "no pending booking" in duplicate.reply
    assert len(rows) == 1
    assert rows[0].candidate_name == "Alice"
    stored_at = rows[0].scheduled_at.replace(tzinfo=timezone.utc)
    assert stored_at == datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)


def test_invalid_email_is_rejected_and_can_be_corrected(tmp_path: Path) -> None:
    async def run() -> tuple:
        flow, _, _, redis, engine = make_flow(
            tmp_path,
            [
                extraction("booking", name="Alice", email="not-an-email"),
                extraction("booking", email="alice@example.com"),
            ],
        )
        try:
            invalid = await flow.handle_turn("conv-1", "book me", [])
            corrected = await flow.handle_turn("conv-1", "fixed email", [])
            return invalid, corrected
        finally:
            await redis.aclose()
            engine.dispose()

    invalid, corrected = asyncio.run(run())

    assert invalid.info.missing_fields[0] == "email"
    assert "invalid" in invalid.reply
    assert corrected.info.missing_fields == ["date", "time"]


def test_past_date_is_rejected(tmp_path: Path) -> None:
    async def run() -> object:
        flow, _, _, redis, engine = make_flow(
            tmp_path,
            [
                extraction(
                    "booking",
                    name="Alice",
                    email="alice@example.com",
                    date="2026-01-01",
                    time="10:00",
                )
            ],
        )
        try:
            return await flow.handle_turn("conv-1", "book in the past", [])
        finally:
            await redis.aclose()
            engine.dispose()

    outcome = asyncio.run(run())

    assert outcome.info.status == "collecting"
    assert "future" in outcome.reply
    assert outcome.info.missing_fields == ["date", "time"]


def test_cancel_clears_the_pending_booking(tmp_path: Path) -> None:
    async def run() -> object:
        flow, _, _, redis, engine = make_flow(
            tmp_path,
            [extraction("booking", name="Alice"), extraction("cancel")],
        )
        try:
            await flow.handle_turn("conv-1", "book me", [])
            return await flow.handle_turn("conv-1", "never mind", [])
        finally:
            await redis.aclose()
            engine.dispose()

    outcome = asyncio.run(run())

    assert outcome.info.status == "cancelled"


def test_partial_state_does_not_leak_between_conversations(tmp_path: Path) -> None:
    async def run() -> tuple:
        flow, _, _, redis, engine = make_flow(
            tmp_path,
            [extraction("booking", name="Alice"), extraction("booking")],
        )
        try:
            first = await flow.handle_turn("conv-a", "book me, I am Alice", [])
            second = await flow.handle_turn("conv-b", "book me", [])
            return first, second
        finally:
            await redis.aclose()
            engine.dispose()

    first, second = asyncio.run(run())

    assert first.info.missing_fields == ["email", "date", "time"]
    assert second.info.missing_fields == ["name", "email", "date", "time"]


def test_ambiguous_intent_asks_for_clarification(tmp_path: Path) -> None:
    async def run() -> object:
        flow, _, _, redis, engine = make_flow(tmp_path, [extraction("ambiguous")])
        try:
            return await flow.handle_turn("conv-1", "maybe something with an interview?", [])
        finally:
            await redis.aclose()
            engine.dispose()

    outcome = asyncio.run(run())

    assert outcome.info.status == "collecting"
    assert "book an interview" in outcome.reply


def test_persistence_failure_is_not_reported_as_success(tmp_path: Path) -> None:
    async def run() -> None:
        flow, _, _, redis, engine = make_flow(
            tmp_path,
            [
                extraction(
                    "booking",
                    name="Alice",
                    email="alice@example.com",
                    date="2026-12-10",
                    time="15:00",
                ),
                extraction("confirm"),
            ],
            booking_store=FailingBookingStore(),
        )
        try:
            await flow.handle_turn("conv-1", "book me", [])
            with pytest.raises(BookingPersistenceError):
                await flow.handle_turn("conv-1", "yes", [])
        finally:
            await redis.aclose()
            engine.dispose()

    asyncio.run(run())
