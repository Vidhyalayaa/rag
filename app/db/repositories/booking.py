from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.booking import Booking, BookingStatus


class BookingRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_confirmed(self, booking: Booking) -> Booking:
        if booking.status is not BookingStatus.CONFIRMED:
            raise ValueError("Only confirmed bookings can be saved")
        if not booking.candidate_name.strip():
            raise ValueError("Candidate name is required")
        if not booking.candidate_email.strip():
            raise ValueError("Candidate email is required")
        if not self._is_timezone_aware(booking.scheduled_at):
            raise ValueError("Scheduled time must include a timezone")
        if not self._is_timezone_aware(booking.confirmed_at):
            raise ValueError("Confirmation time must include a timezone")

        self._session.add(booking)
        self._session.flush()
        return booking

    def get_by_id(self, booking_id: UUID) -> Booking | None:
        return self._session.get(Booking, booking_id)

    @staticmethod
    def _is_timezone_aware(value: datetime | None) -> bool:
        return value is not None and value.tzinfo is not None and value.utcoffset() is not None
