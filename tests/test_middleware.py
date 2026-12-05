import asyncio
import logging
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.main import create_app


def get(
    application: object,
    path: str,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    async def run() -> httpx.Response:
        async with application.router.lifespan_context(application):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application),
                base_url="http://testserver",
            ) as client:
                return await client.get(path, headers=headers)

    return asyncio.run(run())


def test_response_carries_a_request_id(tmp_path: Path) -> None:
    application = create_app(
        Settings(
            _env_file=None,
            environment="test",
            database_url=f"sqlite+pysqlite:///{tmp_path / 'middleware.db'}",
        )
    )

    response = get(application, "/health")

    assert response.status_code == 200
    assert response.headers["X-Request-ID"]


def test_provided_request_id_is_echoed(tmp_path: Path) -> None:
    application = create_app(
        Settings(
            _env_file=None,
            environment="test",
            database_url=f"sqlite+pysqlite:///{tmp_path / 'middleware.db'}",
        )
    )

    response = get(application, "/health", headers={"X-Request-ID": "caller-supplied-id"})

    assert response.headers["X-Request-ID"] == "caller-supplied-id"


def test_request_log_contains_no_query_or_body(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    application = create_app(
        Settings(
            _env_file=None,
            environment="test",
            database_url=f"sqlite+pysqlite:///{tmp_path / 'middleware.db'}",
        )
    )

    with caplog.at_level(logging.INFO):
        get(application, "/health?token=private-value")

    request_logs = [record for record in caplog.records if record.name == "palmmind.requests"]
    assert len(request_logs) == 1
    message = request_logs[0].getMessage()
    assert "path=/health" in message
    assert "private-value" not in message
