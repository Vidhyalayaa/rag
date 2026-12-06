import asyncio
from types import SimpleNamespace
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.api.dependencies import get_chat_service
from app.config import Settings
from app.errors import request_validation_exception_handler
from app.main import create_app


class FakeChatService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def chat(self, conversation_id: str, message: str) -> SimpleNamespace:
        self.calls.append((conversation_id, message))
        return SimpleNamespace(
            answer="fake answer",
            sources=[SimpleNamespace(chunk_id=uuid4())],
        )


def make_public_app() -> tuple[FastAPI, FakeChatService]:
    application = create_app(Settings(_env_file=None, environment="test"))
    service = FakeChatService()
    application.dependency_overrides[get_chat_service] = lambda: service
    return application, service


def post_ask(
    application: FastAPI,
    *,
    json_body: dict[str, object] | None = None,
    form_data: dict[str, str] | None = None,
) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            if json_body is not None:
                return await client.post("/ask", json=json_body)
            return await client.post("/ask", data=form_data or {})

    return asyncio.run(send_request())


def get_response(application: FastAPI, path: str) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.get(path)

    return asyncio.run(send_request())


def test_ask_accepts_json_body() -> None:
    application, service = make_public_app()

    response = post_ask(
        application,
        json_body={"question": "What is a prompt injection attack?", "conversation_id": "conv-1"},
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "fake answer"
    assert response.json()["conversation_id"] == "conv-1"
    assert len(response.json()["sources"]) == 1
    assert service.calls == [("conv-1", "What is a prompt injection attack?")]


def test_ask_accepts_form_data() -> None:
    application, service = make_public_app()

    response = post_ask(
        application,
        form_data={"question": "What is a prompt injection attack?"},
    )

    assert response.status_code == 200
    assert response.json()["conversation_id"].startswith("public-")
    assert service.calls[0][1] == "What is a prompt injection attack?"


def test_ask_rejects_json_without_question() -> None:
    application, _service = make_public_app()

    response = post_ask(application, json_body={"conversation_id": "conv-1"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_ask_rejects_invalid_json() -> None:
    application, _service = make_public_app()

    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.post(
                "/ask",
                content=b"{not json",
                headers={"Content-Type": "application/json"},
            )

    response = asyncio.run(send_request())

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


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
