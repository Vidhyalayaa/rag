import json
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.config import Settings


class SubQConfigurationError(ValueError):
    """Raised when required SubQ settings are missing or invalid."""


class SubQProviderError(RuntimeError):
    """Raised when SubQ cannot return a usable chat completion."""


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class _AssistantMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    content: str | None = None


class _Choice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: _AssistantMessage


class _CompletionResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    choices: list[_Choice] = Field(min_length=1)


class SubQChatClient:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient) -> None:
        api_key = settings.subq_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise SubQConfigurationError("SUBQ_API_KEY must be configured")
        if not settings.subq_chat_model.strip():
            raise SubQConfigurationError("SUBQ_CHAT_MODEL must be configured")
        if not settings.subq_base_url.startswith("https://"):
            raise SubQConfigurationError("SUBQ_BASE_URL must use HTTPS")

        self._api_key: SecretStr = api_key
        self._base_url = settings.subq_base_url.rstrip("/")
        self._model = settings.subq_chat_model
        self._http_client = http_client

    async def complete(self, messages: list[ChatMessage]) -> str:
        if not messages:
            raise ValueError("At least one chat message is required")

        try:
            response = await self._http_client.post(
                f"{self._base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
                json={
                    "model": self._model,
                    "messages": [message.model_dump() for message in messages],
                },
            )
        except httpx.RequestError as exc:
            raise SubQProviderError("Could not reach the SubQ chat API") from exc

        if response.is_error:
            raise SubQProviderError(f"SubQ chat API returned HTTP {response.status_code}")

        try:
            completion = _CompletionResponse.model_validate(response.json())
        except (json.JSONDecodeError, ValidationError) as exc:
            raise SubQProviderError("SubQ returned an invalid chat response") from exc

        content = completion.choices[0].message.content
        if content is None or not content.strip():
            raise SubQProviderError("SubQ returned no assistant content")
        return content
