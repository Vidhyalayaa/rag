from collections.abc import Iterator
from datetime import datetime, timezone
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import Booking, BookingStatus
from app.db.repositories import BookingRepository


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def create_confirmed_booking() -> Booking:
    return Booking(
        candidate_name="Sample Candidate",
        candidate_email="candidate@example.test",
        scheduled_at=datetime(2026, 12, 12, 9, 30, tzinfo=timezone.utc),
        status=BookingStatus.CONFIRMED,
        confirmed_at=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
    )


def test_booking_repository_adds_and_retrieves_confirmed_booking(
    db_session: Session,
) -> None:
    repository = BookingRepository(db_session)
    booking = repository.add_confirmed(create_confirmed_booking())
    booking_id: UUID = booking.id
    db_session.commit()
    db_session.expire_all()

    stored = repository.get_by_id(booking_id)

    assert stored is not None
    assert stored.candidate_name == "Sample Candidate"
    assert stored.candidate_email == "candidate@example.test"
    assert stored.status is BookingStatus.CONFIRMED


def test_booking_repository_rejects_unconfirmed_booking(db_session: Session) -> None:
    repository = BookingRepository(db_session)
    booking = create_confirmed_booking()
    booking.status = BookingStatus.CANCELLED

    with pytest.raises(ValueError, match="Only confirmed bookings"):
        repository.add_confirmed(booking)

    assert not db_session.new


def test_booking_repository_rejects_blank_required_details(db_session: Session) -> None:
    repository = BookingRepository(db_session)
    booking = create_confirmed_booking()
    booking.candidate_name = " "

    with pytest.raises(ValueError, match="Candidate name is required"):
        repository.add_confirmed(booking)

    assert not db_session.new


def test_booking_repository_rejects_naive_schedule_time(db_session: Session) -> None:
    repository = BookingRepository(db_session)
    booking = create_confirmed_booking()
    booking.scheduled_at = datetime(2026, 12, 12, 9, 30)

    with pytest.raises(ValueError, match="Scheduled time must include a timezone"):
        repository.add_confirmed(booking)

    assert not db_session.new


def test_booking_repository_rejects_naive_confirmation_time(db_session: Session) -> None:
    repository = BookingRepository(db_session)
    booking = create_confirmed_booking()
    booking.confirmed_at = datetime(2026, 12, 4, 12, 0)

    with pytest.raises(ValueError, match="Confirmation time must include a timezone"):
        repository.add_confirmed(booking)

    assert not db_session.new
