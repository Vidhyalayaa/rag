from typing import Literal, Protocol

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class LLMClient(Protocol):
    async def complete(self, messages: list[ChatMessage]) -> str: ...
