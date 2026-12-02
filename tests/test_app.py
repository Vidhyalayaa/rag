import asyncio

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.config import Settings
from app.errors import request_validation_exception_handler
from app.main import create_app


def get_response(application: FastAPI, path: str) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.get(path)

    return asyncio.run(send_request())


def test_health_returns_ok() -> None:
    application = create_app(Settings(_env_file=None, environment="test"))

    response = get_response(application, "/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unknown_route_returns_stable_error_shape() -> None:
    application = create_app(Settings(_env_file=None, environment="test"))

    response = get_response(application, "/missing")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "http_error", "message": "Not Found"}}


def test_validation_error_does_not_echo_input() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/"})
    exception = RequestValidationError(
        [
            {
                "type": "missing",
                "loc": ("body", "email"),
                "msg": "Field required",
                "input": "private-value",
            }
        ]
    )

    response = asyncio.run(request_validation_exception_handler(request, exception))

    assert response.status_code == 422
    assert b"private-value" not in response.body
    assert b"validation_error" in response.body


def test_settings_reject_nonpositive_upload_limit() -> None:
    try:
        Settings(_env_file=None, upload_max_bytes=0)
    except ValidationError:
        return

    raise AssertionError("Expected settings validation to reject a nonpositive upload limit")
