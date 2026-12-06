from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class PublicAskRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: str = Field(default="", max_length=128)
    document_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def reject_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class PublicSummarizeRequest(BaseModel):
    document_id: UUID | None = None


class PublicMCQRequest(BaseModel):
    document_id: UUID | None = None
    count: int = Field(default=5, ge=1, le=20)


class MCQItem(BaseModel):
    question: str = Field(min_length=1)
    options: list[str] = Field(min_length=2)
    answer: str = Field(min_length=1)
