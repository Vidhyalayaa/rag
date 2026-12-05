import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from enum import Enum
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.db.models.booking import Booking, BookingStatus
from app.db.repositories.booking import BookingRepository
from app.providers.llm import ChatMessage, LLMClient
from app.schemas.booking import BookingInfo
from app.services.memory import ConversationMemoryError, ConversationMessage

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_NAME_LENGTH = 200
MAX_EMAIL_LENGTH = 320
CANCEL_REPLY = "The booking request has been cancelled."
NO_PENDING_REPLY = "There is no pending booking to confirm."
CLARIFY_REPLY = (
    "I can help book an interview. Just tell me whether you want to book one, "
    "and share your name, email, date, and time."
)
EXTRACTION_PROMPT = (
    "Extract interview booking details from the conversation. Reply with ONLY a JSON "
    "object using this shape: "
    '{"intent": "none|booking|confirm|cancel|ambiguous", "name": string|null, '
    '"email": string|null, "date": "YYYY-MM-DD"|null, "time": "HH:MM"|null}. '
    'Use intent "booking" when the user wants to book or supplies booking details, '
    '"confirm" only for an explicit confirmation of a pending summary, "cancel" when '
    'the user cancels, "ambiguous" when it is unclear whether they want to book, '
    'and "none" for ordinary questions.'
)


class BookingPersistenceError(RuntimeError):
    pass


class BookingStage(str, Enum):
    COLLECTING = "collecting"
    AWAITING_CONFIRMATION = "awaiting_confirmation"


class BookingState(BaseModel):
    name: str | None = None
    email: str | None = None
    date_value: date | None = None
    time_value: time | None = None
    stage: BookingStage = BookingStage.COLLECTING

    def missing_fields(self) -> list[str]:
        missing: list[str] = []
        if not self.name:
            missing.append("name")
        if not self.email:
            missing.append("email")
        if self.date_value is None:
            missing.append("date")
        if self.time_value is None:
            missing.append("time")
        return missing

    def scheduled_at(self) -> datetime | None:
        if self.date_value is None or self.time_value is None:
            return None
        return datetime.combine(self.date_value, self.time_value, tzinfo=timezone.utc)

    def is_complete(self) -> bool:
        return not self.missing_fields()


@dataclass(frozen=True, slots=True)
class BookingOutcome:
    reply: str
    info: BookingInfo


class BookingStateStore(Protocol):
    async def load(self, conversation_id: str) -> BookingState | None: ...

    async def save(self, conversation_id: str, state: BookingState) -> None: ...

    async def clear(self, conversation_id: str) -> None: ...


class BookingStore(Protocol):
    def save(
        self,
        name: str,
        email: str,
        scheduled_at: datetime,
        confirmed_at: datetime,
    ) -> UUID: ...


class RedisBookingStateStore:
    def __init__(self, client: Redis, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Booking state TTL must be positive")
        self._client = client
        self._ttl_seconds = ttl_seconds

    async def load(self, conversation_id: str) -> BookingState | None:
        try:
            payload = await self._client.get(self._key(conversation_id))
        except RedisError as exc:
            raise ConversationMemoryError("Conversation memory is unavailable") from exc
        if payload is None:
            return None
        try:
            return BookingState.model_validate_json(payload)
        except ValidationError as exc:
            raise ConversationMemoryError("Stored booking state is invalid") from exc

    async def save(self, conversation_id: str, state: BookingState) -> None:
        try:
            await self._client.set(
                self._key(conversation_id),
                state.model_dump_json(),
                ex=self._ttl_seconds,
            )
        except RedisError as exc:
            raise ConversationMemoryError("Conversation memory is unavailable") from exc

    async def clear(self, conversation_id: str) -> None:
        try:
            await self._client.delete(self._key(conversation_id))
        except RedisError as exc:
            raise ConversationMemoryError("Conversation memory is unavailable") from exc

    def _key(self, conversation_id: str) -> str:
        normalized = conversation_id.strip()
        if not normalized:
            raise ValueError("conversation_id cannot be empty")
        return f"conversation:{normalized}:booking"


class SqlBookingStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        name: str,
        email: str,
        scheduled_at: datetime,
        confirmed_at: datetime,
    ) -> UUID:
        booking = Booking(
            candidate_name=name,
            candidate_email=email,
            scheduled_at=scheduled_at,
            status=BookingStatus.CONFIRMED,
            confirmed_at=confirmed_at,
        )
        try:
            BookingRepository(self._session).add_confirmed(booking)
            self._session.commit()
        except Exception as exc:
            self._session.rollback()
            raise BookingPersistenceError("The booking could not be saved") from exc
        return booking.id


class _ExtractedBooking(BaseModel):
    intent: Literal["none", "booking", "confirm", "cancel", "ambiguous"] = "none"
    name: str | None = None
    email: str | None = None
    date: str | None = None
    time: str | None = None


class BookingFlow:
    def __init__(
        self,
        state_store: BookingStateStore,
        booking_store: BookingStore,
        llm: LLMClient,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._state_store = state_store
        self._booking_store = booking_store
        self._llm = llm
        self._now = now if now is not None else (lambda: datetime.now(timezone.utc))

    async def handle_turn(
        self,
        conversation_id: str,
        message: str,
        history: list[ConversationMessage],
    ) -> BookingOutcome | None:
        state = await self._state_store.load(conversation_id) or BookingState()
        extraction = await self._extract(message, history, state)

        if extraction.intent == "cancel":
            await self._state_store.clear(conversation_id)
            return BookingOutcome(
                reply=CANCEL_REPLY,
                info=BookingInfo(status="cancelled", missing_fields=[]),
            )

        merged, invalid_fields = self._merge(state, extraction)

        if extraction.intent == "ambiguous":
            if merged != state:
                await self._state_store.save(conversation_id, merged)
            return BookingOutcome(
                reply=CLARIFY_REPLY,
                info=BookingInfo(status="collecting", missing_fields=merged.missing_fields()),
            )

        if extraction.intent == "confirm":
            if state.stage is BookingStage.AWAITING_CONFIRMATION and merged.is_complete():
                return await self._confirm(conversation_id, merged)
            if merged == BookingState():
                return BookingOutcome(
                    reply=NO_PENDING_REPLY,
                    info=BookingInfo(status="idle", missing_fields=[]),
                )
            return await self._ask_next(conversation_id, merged, invalid_fields)

        if invalid_fields:
            return await self._ask_next(conversation_id, merged, invalid_fields)

        if merged.is_complete():
            scheduled_at = merged.scheduled_at()
            if scheduled_at is None or scheduled_at <= self._now():
                merged.date_value = None
                merged.time_value = None
                merged.stage = BookingStage.COLLECTING
                await self._state_store.save(conversation_id, merged)
                return BookingOutcome(
                    reply=(
                        "That date and time must be in the future. "
                        "What date and time should I use?"
                    ),
                    info=BookingInfo(
                        status="collecting", missing_fields=merged.missing_fields()
                    ),
                )
            merged.stage = BookingStage.AWAITING_CONFIRMATION
            await self._state_store.save(conversation_id, merged)
            return BookingOutcome(
                reply=self._summary(merged),
                info=BookingInfo(status="awaiting_confirmation", missing_fields=[]),
            )

        if merged == state:
            if extraction.intent == "booking":
                return await self._ask_next(conversation_id, merged, [])
            return None

        return await self._ask_next(conversation_id, merged, [])

    async def _ask_next(
        self,
        conversation_id: str,
        state: BookingState,
        invalid_fields: list[str],
    ) -> BookingOutcome:
        await self._state_store.save(conversation_id, state)
        missing = state.missing_fields()
        prefix = ""
        if invalid_fields:
            prefix = f"Those details look invalid: {', '.join(invalid_fields)}. "
        if missing:
            reply = f"{prefix}Please share your {missing[0]}."
        else:
            reply = f"{prefix}Please review the details and reply yes to confirm."
        return BookingOutcome(
            reply=reply,
            info=BookingInfo(status="collecting", missing_fields=missing),
        )

    async def _confirm(self, conversation_id: str, state: BookingState) -> BookingOutcome:
        scheduled_at = state.scheduled_at()
        if scheduled_at is None:
            raise ValueError("A complete booking state must have a scheduled time")
        if scheduled_at <= self._now():
            state.date_value = None
            state.time_value = None
            state.stage = BookingStage.COLLECTING
            await self._state_store.save(conversation_id, state)
            return BookingOutcome(
                reply="That date and time must be in the future. What date and time should I use?",
                info=BookingInfo(status="collecting", missing_fields=state.missing_fields()),
            )
        booking_id = self._booking_store.save(
            name=state.name or "",
            email=state.email or "",
            scheduled_at=scheduled_at,
            confirmed_at=self._now(),
        )
        await self._state_store.clear(conversation_id)
        return BookingOutcome(
            reply=f"Your interview is booked for {scheduled_at:%Y-%m-%d %H:%M} UTC.",
            info=BookingInfo(
                status="confirmed", missing_fields=[], booking_id=booking_id
            ),
        )

    def _summary(self, state: BookingState) -> str:
        scheduled_at = state.scheduled_at()
        if scheduled_at is None:
            raise ValueError("A complete booking state must have a scheduled time")
        return (
            "Please confirm the interview booking: "
            f"Name: {state.name}; Email: {state.email}; "
            f"Date and time: {scheduled_at:%Y-%m-%d %H:%M} UTC. "
            "Reply yes to confirm."
        )

    def _merge(
        self, state: BookingState, extraction: _ExtractedBooking
    ) -> tuple[BookingState, list[str]]:
        merged = state.model_copy(deep=True)
        invalid_fields: list[str] = []
        if extraction.name is not None:
            name = extraction.name.strip()
            if name and len(name) <= MAX_NAME_LENGTH:
                merged.name = name
            else:
                invalid_fields.append("name")
        if extraction.email is not None:
            email = extraction.email.strip()
            if EMAIL_PATTERN.match(email) and len(email) <= MAX_EMAIL_LENGTH:
                merged.email = email
            else:
                invalid_fields.append("email")
        if extraction.date is not None:
            try:
                merged.date_value = date.fromisoformat(extraction.date)
            except ValueError:
                invalid_fields.append("date")
        if extraction.time is not None:
            try:
                merged.time_value = time.fromisoformat(extraction.time)
            except ValueError:
                invalid_fields.append("time")
        if merged != state:
            merged.stage = BookingStage.COLLECTING
        return merged, invalid_fields

    async def _extract(
        self,
        message: str,
        history: list[ConversationMessage],
        state: BookingState,
    ) -> _ExtractedBooking:
        history_text = "\n".join(
            f"{item.role}: {item.content}" for item in history[-6:]
        )
        state_text = state.model_dump_json()
        prompt = [
            ChatMessage(role="system", content=EXTRACTION_PROMPT),
            ChatMessage(
                role="system",
                content=(
                    f"Current booking state: {state_text}\n"
                    f"Recent conversation:\n{history_text}"
                ),
            ),
            ChatMessage(role="user", content=message),
        ]
        raw = await self._llm.complete(prompt)
        try:
            return _ExtractedBooking.model_validate_json(raw)
        except ValidationError:
            return _ExtractedBooking()
