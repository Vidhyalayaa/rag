import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.providers.subq import (
    ChatMessage,
    SubQChatClient,
    SubQConfigurationError,
    SubQProviderError,
)


def make_settings(**overrides: object) -> Settings:
    return Settings(
        _env_file=None,
        subq_api_key="test-key-not-a-real-credential",
        subq_base_url="https://subq.test/v1",
        **overrides,
    )


def test_subq_chat_client_sends_messages_and_returns_visible_content() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == "https://subq.test/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key-not-a-real-credential"
        assert json.loads(request.content) == {
            "model": "subq-savant-1.4",
            "messages": [{"role": "user", "content": "Hello"}],
        }
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "reasoning": "not returned to the caller",
                            "content": "Hi there",
                        }
                    }
                ]
            },
        )

    async def complete() -> str:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = SubQChatClient(make_settings(), client)
            return await adapter.complete([ChatMessage(role="user", content="Hello")])

    assert asyncio.run(complete()) == "Hi there"


def test_subq_chat_client_reports_provider_status_without_response_body() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(401, json={"error": "private provider detail"})

    async def complete() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = SubQChatClient(make_settings(), client)
            await adapter.complete([ChatMessage(role="user", content="Hello")])

    with pytest.raises(SubQProviderError, match="HTTP 401") as error:
        asyncio.run(complete())

    assert "private provider detail" not in str(error.value)


def test_subq_chat_client_requires_a_configured_key() -> None:
    settings = Settings(_env_file=None, subq_api_key=None)

    with pytest.raises(SubQConfigurationError, match="SUBQ_API_KEY"):
        SubQChatClient(settings, httpx.AsyncClient())
