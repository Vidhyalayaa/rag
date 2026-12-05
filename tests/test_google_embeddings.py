import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.providers.embeddings import (
    EmbeddingConfigurationError,
    EmbeddingProviderError,
    GoogleEmbeddingClient,
)


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "google_api_key": "test-key-not-a-real-credential",
        "google_embedding_model": "gemini-embedding-001",
        "google_embedding_base_url": "https://google.test/v1beta",
        "google_embedding_dimensions": 4,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def embed(
    settings: Settings, texts: list[str], transport: httpx.MockTransport
) -> list[list[float]]:
    async def run() -> list[list[float]]:
        async with httpx.AsyncClient(transport=transport) as client:
            adapter = GoogleEmbeddingClient(settings, client)
            return await adapter.embed_texts(texts)

    return asyncio.run(run())


def test_batch_embedding_request_and_response() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert (
            str(request.url)
            == "https://google.test/v1beta/models/gemini-embedding-001:batchEmbedContents"
        )
        assert request.headers["x-goog-api-key"] == "test-key-not-a-real-credential"
        assert json.loads(request.content) == {
            "requests": [
                {
                    "model": "models/gemini-embedding-001",
                    "content": {"parts": [{"text": "first"}]},
                    "outputDimensionality": 4,
                },
                {
                    "model": "models/gemini-embedding-001",
                    "content": {"parts": [{"text": "second"}]},
                    "outputDimensionality": 4,
                },
            ]
        }
        return httpx.Response(
            200,
            json={
                "embeddings": [
                    {"values": [0.1, 0.2, 0.3, 0.4]},
                    {"values": [0.5, 0.6, 0.7, 0.8]},
                ]
            },
        )

    vectors = embed(make_settings(), ["first", "second"], httpx.MockTransport(respond))

    assert vectors == [[0.1, 0.2, 0.3, 0.4], [0.5, 0.6, 0.7, 0.8]]


def test_empty_input_returns_without_a_request() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected request: {request.url}")

    assert embed(make_settings(), [], httpx.MockTransport(respond)) == []


def test_large_input_is_split_into_provider_sized_batches() -> None:
    batch_sizes: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        request_count = len(json.loads(request.content)["requests"])
        batch_sizes.append(request_count)
        return httpx.Response(
            200,
            json={"embeddings": [{"values": [0.1, 0.2, 0.3, 0.4]} for _ in range(request_count)]},
        )

    vectors = embed(
        make_settings(),
        [f"text {index}" for index in range(150)],
        httpx.MockTransport(respond),
    )

    assert len(vectors) == 150
    assert batch_sizes == [40, 40, 40, 30]


def test_rate_limited_batch_is_retried_after_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("app.providers.embeddings.asyncio.sleep", fake_sleep)
    responses = [
        httpx.Response(429, json={"error": "quota"}),
        httpx.Response(200, json={"embeddings": [{"values": [0.1, 0.2, 0.3, 0.4]}]}),
    ]

    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return responses.pop(0)

    vectors = embed(make_settings(), ["text"], httpx.MockTransport(respond))

    assert vectors == [[0.1, 0.2, 0.3, 0.4]]
    assert waits == [60.0]


def test_fallback_model_is_used_when_primary_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail_if_slept(seconds: float) -> None:
        raise AssertionError(f"Unexpected backoff before trying the fallback: {seconds}")

    monkeypatch.setattr("app.providers.embeddings.asyncio.sleep", fail_if_slept)
    models: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        model = str(request.url).split("/models/")[1].split(":")[0]
        models.append(model)
        if model == "gemini-embedding-001":
            return httpx.Response(429, json={"error": "quota"})
        return httpx.Response(200, json={"embeddings": [{"values": [0.1, 0.2, 0.3, 0.4]}]})

    settings = make_settings(google_embedding_fallback_models="text-embedding-004")

    vectors = embed(settings, ["text"], httpx.MockTransport(respond))

    assert vectors == [[0.1, 0.2, 0.3, 0.4]]
    assert models == ["gemini-embedding-001", "text-embedding-004"]


def test_exhausted_rate_limit_retries_report_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_sleep(seconds: float) -> None:
        return None

    monkeypatch.setattr("app.providers.embeddings.asyncio.sleep", fake_sleep)
    attempts = []

    def respond(request: httpx.Request) -> httpx.Response:
        del request
        attempts.append(1)
        return httpx.Response(429, json={"error": "quota"})

    with pytest.raises(EmbeddingProviderError, match="quota exceeded"):
        embed(make_settings(), ["text"], httpx.MockTransport(respond))

    assert len(attempts) == 3


def test_blank_text_is_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected request: {request.url}")

    with pytest.raises(ValueError, match="empty"):
        embed(make_settings(), ["  "], httpx.MockTransport(respond))


def test_embedding_count_mismatch_is_reported() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"embeddings": [{"values": [0.1, 0.2, 0.3, 0.4]}]})

    with pytest.raises(EmbeddingProviderError, match="1 vectors for 2 inputs"):
        embed(make_settings(), ["first", "second"], httpx.MockTransport(respond))


def test_dimension_mismatch_is_reported() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"embeddings": [{"values": [0.1, 0.2]}]})

    with pytest.raises(EmbeddingProviderError, match="2 dimensions; expected 4"):
        embed(make_settings(), ["text"], httpx.MockTransport(respond))


def test_non_finite_values_are_rejected() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200, content=b'{"embeddings": [{"values": [0.1, 0.2, 0.3, NaN]}]}'
        )

    with pytest.raises(EmbeddingProviderError, match="finite"):
        embed(make_settings(), ["text"], httpx.MockTransport(respond))


def test_http_error_reports_status_without_body() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(403, json={"error": "private provider detail"})

    with pytest.raises(EmbeddingProviderError, match="HTTP 403") as error:
        embed(make_settings(), ["text"], httpx.MockTransport(respond))

    assert "private provider detail" not in str(error.value)


def test_connection_error_is_wrapped() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(EmbeddingProviderError, match="reach the Google embedding API"):
        embed(make_settings(), ["text"], httpx.MockTransport(respond))


def test_invalid_response_is_reported() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(EmbeddingProviderError, match="invalid embedding response"):
        embed(make_settings(), ["text"], httpx.MockTransport(respond))


def test_requires_a_configured_key() -> None:
    settings = Settings(_env_file=None, google_embedding_model="gemini-embedding-001")

    with pytest.raises(EmbeddingConfigurationError, match="GOOGLE_API_KEY"):
        GoogleEmbeddingClient(settings, httpx.AsyncClient())


def test_requires_a_configured_model() -> None:
    settings = Settings(_env_file=None, google_api_key="test-key-not-a-real-credential")

    with pytest.raises(EmbeddingConfigurationError, match="GOOGLE_EMBEDDING_MODEL"):
        GoogleEmbeddingClient(settings, httpx.AsyncClient())


def test_requires_https_base_url() -> None:
    settings = make_settings(google_embedding_base_url="http://google.test/v1beta")

    with pytest.raises(EmbeddingConfigurationError, match="HTTPS"):
        GoogleEmbeddingClient(settings, httpx.AsyncClient())
