from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.booking import BookingInfo


class ChatRequest(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1)

    @field_validator("conversation_id", "message")
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class PublicAskRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: str = Field(default="", max_length=128)

    @field_validator("question")
    @classmethod
    def reject_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class ChatSource(BaseModel):
    document_id: UUID
    chunk_id: UUID
    chunk_index: int = Field(ge=0)
    score: float


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    sources: list[ChatSource]
    booking: BookingInfo | None = None
