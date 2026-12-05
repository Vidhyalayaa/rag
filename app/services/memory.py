import json
from datetime import datetime, timezone
from typing import Literal, Protocol

from pydantic import BaseModel, Field, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

MESSAGE_SCHEMA_VERSION = 1
MAX_CONVERSATION_ID_LENGTH = 128


class ConversationMemoryError(RuntimeError):
    pass


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ConversationMemory(Protocol):
    async def load(self, conversation_id: str) -> list[ConversationMessage]: ...

    async def append(
        self, conversation_id: str, messages: list[ConversationMessage]
    ) -> None: ...


class RedisConversationMemory:
    def __init__(self, client: Redis, ttl_seconds: int, max_messages: int) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Conversation TTL must be positive")
        if max_messages <= 0:
            raise ValueError("The conversation history limit must be positive")

        self._client = client
        self._ttl_seconds = ttl_seconds
        self._max_messages = max_messages

    async def load(self, conversation_id: str) -> list[ConversationMessage]:
        key = self._key(conversation_id)
        try:
            raw_messages = await self._client.lrange(key, 0, -1)
        except RedisError as exc:
            raise ConversationMemoryError("Conversation memory is unavailable") from exc
        return [self._deserialize(raw) for raw in raw_messages]

    async def append(
        self, conversation_id: str, messages: list[ConversationMessage]
    ) -> None:
        if not messages:
            return
        key = self._key(conversation_id)
        payloads = [self._serialize(message) for message in messages]
        try:
            async with self._client.pipeline(transaction=True) as pipeline:
                pipeline.rpush(key, *payloads)
                pipeline.ltrim(key, -self._max_messages, -1)
                pipeline.expire(key, self._ttl_seconds)
                await pipeline.execute()
        except RedisError as exc:
            raise ConversationMemoryError("Conversation memory is unavailable") from exc

    def _key(self, conversation_id: str) -> str:
        normalized = conversation_id.strip()
        if not normalized:
            raise ValueError("conversation_id cannot be empty")
        if len(normalized) > MAX_CONVERSATION_ID_LENGTH:
            raise ValueError("conversation_id is too long")
        return f"conversation:{normalized}:messages"

    def _serialize(self, message: ConversationMessage) -> str:
        return json.dumps(
            {
                "version": MESSAGE_SCHEMA_VERSION,
                "role": message.role,
                "content": message.content,
                "created_at": message.created_at.isoformat(),
            }
        )

    def _deserialize(self, raw: str | bytes) -> ConversationMessage:
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError) as exc:
            raise ConversationMemoryError("Stored conversation history is invalid") from exc
        if not isinstance(data, dict) or data.get("version") != MESSAGE_SCHEMA_VERSION:
            raise ConversationMemoryError(
                "Stored conversation history has an unsupported version"
            )
        try:
            return ConversationMessage(
                role=data["role"],
                content=data["content"],
                created_at=data["created_at"],
            )
        except (KeyError, ValidationError) as exc:
            raise ConversationMemoryError("Stored conversation history is invalid") from exc
