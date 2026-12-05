import asyncio

import pytest

from app.config import Settings
from app.main import create_app
from app.startup import validate_runtime_settings


def test_test_environment_allows_missing_provider_credentials() -> None:
    validate_runtime_settings(Settings(_env_file=None, environment="test"))


def test_missing_provider_credentials_are_reported() -> None:
    settings = Settings(
        _env_file=None,
        subq_api_key=None,
        google_api_key=None,
        google_embedding_model=None,
    )

    with pytest.raises(RuntimeError, match="SUBQ_API_KEY") as error:
        validate_runtime_settings(settings)

    assert "GOOGLE_API_KEY" in str(error.value)
    assert "GOOGLE_EMBEDDING_MODEL" in str(error.value)


def test_invalid_retrieval_limits_are_reported() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        retrieval_default_limit=10,
        retrieval_max_limit=5,
    )

    with pytest.raises(RuntimeError, match="RETRIEVAL_DEFAULT_LIMIT"):
        validate_runtime_settings(settings)


def test_startup_validation_failure_stops_the_app_lifespan() -> None:
    application = create_app(
        Settings(
            _env_file=None,
            environment="production",
            database_url="sqlite+pysqlite:///:memory:",
            subq_api_key=None,
            google_api_key=None,
            google_embedding_model=None,
        )
    )

    async def enter_lifespan() -> None:
        async with application.router.lifespan_context(application):
            pass

    with pytest.raises(RuntimeError, match="SUBQ_API_KEY"):
        asyncio.run(enter_lifespan())
