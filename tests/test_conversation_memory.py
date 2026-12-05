import asyncio
from datetime import datetime, timezone

import fakeredis.aioredis
import pytest
from redis.exceptions import RedisError

from app.services.memory import (
    MESSAGE_SCHEMA_VERSION,
    ConversationMemoryError,
    ConversationMessage,
    RedisConversationMemory,
)


def message(role: str, content: str, minute: int = 0) -> ConversationMessage:
    return ConversationMessage(
        role=role,
        content=content,
        created_at=datetime(2026, 12, 4, 12, minute, tzinfo=timezone.utc),
    )


def test_messages_round_trip_in_order() -> None:
    async def run() -> list[ConversationMessage]:
        client = fakeredis.aioredis.FakeRedis()
        try:
            memory = RedisConversationMemory(client, ttl_seconds=60, max_messages=10)
            await memory.append("conv-1", [message("user", "first", 0)])
            await memory.append("conv-1", [message("assistant", "second", 1)])
            return await memory.load("conv-1")
        finally:
            await client.aclose()

    loaded = asyncio.run(run())

    assert [item.content for item in loaded] == ["first", "second"]
    assert [item.role for item in loaded] == ["user", "assistant"]
    assert loaded[0].created_at == datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def test_conversations_are_isolated() -> None:
    async def run() -> tuple[list[ConversationMessage], list[ConversationMessage]]:
        client = fakeredis.aioredis.FakeRedis()
        try:
            memory = RedisConversationMemory(client, ttl_seconds=60, max_messages=10)
            await memory.append("conv-a", [message("user", "for a")])
            await memory.append("conv-b", [message("user", "for b")])
            return await memory.load("conv-a"), await memory.load("conv-b")
        finally:
            await client.aclose()

    first, second = asyncio.run(run())

    assert [item.content for item in first] == ["for a"]
    assert [item.content for item in second] == ["for b"]


def test_history_is_bounded_to_the_most_recent_messages() -> None:
    async def run() -> list[ConversationMessage]:
        client = fakeredis.aioredis.FakeRedis()
        try:
            memory = RedisConversationMemory(client, ttl_seconds=60, max_messages=4)
            for index in range(6):
                await memory.append("conv-1", [message("user", f"message {index}", index)])
            return await memory.load("conv-1")
        finally:
            await client.aclose()

    loaded = asyncio.run(run())

    assert [item.content for item in loaded] == [
        "message 2",
        "message 3",
        "message 4",
        "message 5",
    ]


def test_ttl_is_applied_on_append() -> None:
    async def run() -> int:
        client = fakeredis.aioredis.FakeRedis()
        try:
            memory = RedisConversationMemory(client, ttl_seconds=90, max_messages=10)
            await memory.append("conv-1", [message("user", "hello")])
            return await client.ttl("conversation:conv-1:messages")
        finally:
            await client.aclose()

    assert 0 < asyncio.run(run()) <= 90


def test_empty_append_is_a_noop() -> None:
    async def run() -> bool:
        client = fakeredis.aioredis.FakeRedis()
        try:
            memory = RedisConversationMemory(client, ttl_seconds=60, max_messages=10)
            await memory.append("conv-1", [])
            return await client.exists("conversation:conv-1:messages")
        finally:
            await client.aclose()

    assert asyncio.run(run()) == 0


def test_invalid_conversation_ids_are_rejected() -> None:
    client = fakeredis.aioredis.FakeRedis()
    memory = RedisConversationMemory(client, ttl_seconds=60, max_messages=10)

    with pytest.raises(ValueError, match="cannot be empty"):
        asyncio.run(memory.load("   "))
    with pytest.raises(ValueError, match="too long"):
        asyncio.run(memory.load("x" * 129))
    asyncio.run(client.aclose())


def test_invalid_stored_payload_is_reported() -> None:
    async def run() -> None:
        client = fakeredis.aioredis.FakeRedis()
        try:
            await client.rpush("conversation:conv-1:messages", "not-json")
            memory = RedisConversationMemory(client, ttl_seconds=60, max_messages=10)
            await memory.load("conv-1")
        finally:
            await client.aclose()

    with pytest.raises(ConversationMemoryError, match="invalid"):
        asyncio.run(run())


def test_unsupported_stored_version_is_reported() -> None:
    async def run() -> None:
        client = fakeredis.aioredis.FakeRedis()
        try:
            await client.rpush(
                "conversation:conv-1:messages",
                f'{{"version": {MESSAGE_SCHEMA_VERSION + 1}, "role": "user", "content": "x"}}',
            )
            memory = RedisConversationMemory(client, ttl_seconds=60, max_messages=10)
            await memory.load("conv-1")
        finally:
            await client.aclose()

    with pytest.raises(ConversationMemoryError, match="unsupported version"):
        asyncio.run(run())


def test_redis_failures_are_reported_explicitly() -> None:
    class BrokenRedis:
        async def lrange(self, key: str, start: int, end: int) -> list[str]:
            raise RedisError("connection refused")

        def pipeline(self, transaction: bool = True) -> None:
            raise RedisError("connection refused")

    memory = RedisConversationMemory(BrokenRedis(), ttl_seconds=60, max_messages=10)

    with pytest.raises(ConversationMemoryError, match="unavailable"):
        asyncio.run(memory.load("conv-1"))
    with pytest.raises(ConversationMemoryError, match="unavailable"):
        asyncio.run(memory.append("conv-1", [message("user", "hello")]))
