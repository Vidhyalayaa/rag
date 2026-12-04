from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import Booking, BookingStatus


@pytest.fixture
def engine():
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


def test_booking_round_trip_stores_confirmed_utc_details(engine) -> None:
    scheduled_at = datetime(2026, 12, 12, 9, 30, tzinfo=timezone.utc)
    confirmed_at = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)

    with Session(engine) as session:
        booking = Booking(
            candidate_name="Sample Candidate",
            candidate_email="candidate@example.test",
            scheduled_at=scheduled_at,
            status=BookingStatus.CONFIRMED,
            confirmed_at=confirmed_at,
        )
        session.add(booking)
        session.commit()
        booking_id = booking.id
        session.expire_all()

        stored = session.get(Booking, booking_id)

        assert stored is not None
        assert stored.candidate_name == "Sample Candidate"
        assert stored.candidate_email == "candidate@example.test"
        assert stored.status is BookingStatus.CONFIRMED
        assert stored.scheduled_at.replace(tzinfo=timezone.utc) == scheduled_at
        assert stored.confirmed_at.replace(tzinfo=timezone.utc) == confirmed_at
        assert stored.created_at is not None
        assert stored.updated_at is not None
        assert Booking.__table__.c.scheduled_at.type.timezone is True


def test_booking_rejects_blank_candidate_email(engine) -> None:
    with Session(engine) as session:
        session.add(
            Booking(
                candidate_name="Sample Candidate",
                candidate_email=" ",
                scheduled_at=datetime(2026, 12, 12, 9, 30, tzinfo=timezone.utc),
                status=BookingStatus.CONFIRMED,
                confirmed_at=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
            )
        )

        with pytest.raises(IntegrityError):
            session.commit()
