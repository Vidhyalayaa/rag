from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class BookingInfo(BaseModel):
    status: Literal["idle", "collecting", "awaiting_confirmation", "confirmed", "cancelled"]
    missing_fields: list[str]
    booking_id: UUID | None = None
