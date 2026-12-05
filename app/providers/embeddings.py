import asyncio
import logging
import math
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import Settings

MAX_BATCH_SIZE = 40
MAX_RETRY_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 60.0

logger = logging.getLogger("palmmind.embeddings")


class EmbeddingConfigurationError(ValueError):
    pass


class EmbeddingProviderError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class EmbeddingClient(Protocol):
    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class _Embedding(BaseModel):
    model_config = ConfigDict(extra="ignore")

    values: list[float] = Field(default_factory=list)


class _BatchEmbeddingResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    embeddings: list[_Embedding] = Field(min_length=1)


def validate_embeddings(
    vectors: list[list[float]], expected_count: int, dimensions: int
) -> list[list[float]]:
    if len(vectors) != expected_count:
        raise EmbeddingProviderError(
            f"Embedding provider returned {len(vectors)} vectors for {expected_count} inputs"
        )
    for vector in vectors:
        if len(vector) != dimensions:
            raise EmbeddingProviderError(
                f"Embedding vector has {len(vector)} dimensions; expected {dimensions}"
            )
        if not all(math.isfinite(value) for value in vector):
            raise EmbeddingProviderError("Embedding vectors must contain finite numbers")
    return vectors


class GoogleEmbeddingClient:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient) -> None:
        api_key = settings.google_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise EmbeddingConfigurationError("GOOGLE_API_KEY must be configured")
        if settings.google_embedding_model is None or not settings.google_embedding_model.strip():
            raise EmbeddingConfigurationError("GOOGLE_EMBEDDING_MODEL must be configured")
        if not settings.google_embedding_base_url.startswith("https://"):
            raise EmbeddingConfigurationError("GOOGLE_EMBEDDING_BASE_URL must use HTTPS")

        self._api_key = api_key
        self._base_url = settings.google_embedding_base_url.rstrip("/")
        self._models = [settings.google_embedding_model]
        for model in settings.google_embedding_fallback_models.split(","):
            candidate = model.strip()
            if candidate and candidate not in self._models:
                self._models.append(candidate)
        self._dimensions = settings.google_embedding_dimensions
        self._http_client = http_client

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise ValueError("Embedding input text cannot be empty")

        last_error: EmbeddingProviderError | None = None
        for attempt in range(MAX_RETRY_ATTEMPTS):
            retryable_failure = False
            for model in self._models:
                try:
                    vectors: list[list[float]] = []
                    for start in range(0, len(texts), MAX_BATCH_SIZE):
                        vectors.extend(
                            await self._embed_batch(
                                model, texts[start : start + MAX_BATCH_SIZE]
                            )
                        )
                    validated = validate_embeddings(vectors, len(texts), self._dimensions)
                except EmbeddingProviderError as exc:
                    last_error = exc
                    retryable_failure = retryable_failure or exc.retryable
                    logger.warning(
                        "embedding model failed model=%s attempt=%s reason=%s",
                        model,
                        attempt + 1,
                        exc,
                    )
                    continue
                if model != self._models[0]:
                    logger.info("embedding used fallback model=%s", model)
                return validated
            if not retryable_failure or attempt == MAX_RETRY_ATTEMPTS - 1:
                break
            await asyncio.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))

        if last_error is not None:
            raise last_error
        raise EmbeddingProviderError("Embedding generation failed")

    async def _embed_batch(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._http_client.post(
                f"{self._base_url}/models/{model}:batchEmbedContents",
                headers={"x-goog-api-key": self._api_key.get_secret_value()},
                json={
                    "requests": [
                        {
                            "model": f"models/{model}",
                            "content": {"parts": [{"text": text}]},
                            "outputDimensionality": self._dimensions,
                        }
                        for text in texts
                    ]
                },
            )
        except httpx.RequestError as exc:
            raise EmbeddingProviderError(
                "Could not reach the Google embedding API"
            ) from exc

        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            raise EmbeddingProviderError(
                "Google embedding API quota exceeded", retryable=True
            )
        if response.is_error:
            raise EmbeddingProviderError(
                f"Google embedding API returned HTTP {response.status_code}",
                retryable=response.status_code >= 500,
            )

        try:
            payload = _BatchEmbeddingResponse.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise EmbeddingProviderError("Google returned an invalid embedding response") from exc

        vectors = [embedding.values for embedding in payload.embeddings]
        return validate_embeddings(vectors, len(texts), self._dimensions)
