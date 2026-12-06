import asyncio
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.api.dependencies import get_chat_service, get_document_tools_service
from app.config import Settings
from app.errors import request_validation_exception_handler
from app.main import create_app
from app.schemas.public import MCQItem
from app.services.document_tools import MCQResult, SummaryResult


class FakeChatService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, UUID | None]] = []

    async def chat(
        self,
        conversation_id: str,
        message: str,
        document_id: UUID | None = None,
    ) -> SimpleNamespace:
        self.calls.append((conversation_id, message, document_id))
        return SimpleNamespace(
            answer="fake answer",
            sources=[SimpleNamespace(chunk_id=uuid4())],
        )


class FakeDocumentToolsService:
    def __init__(self) -> None:
        self.summarize_calls: list[UUID | None] = []
        self.mcq_calls: list[tuple[int, UUID | None]] = []

    async def summarize(self, document_id: UUID | None = None) -> SummaryResult:
        self.summarize_calls.append(document_id)
        return SummaryResult(summary="fake summary", document_id=document_id or uuid4())

    async def generate_mcqs(
        self,
        count: int = 5,
        document_id: UUID | None = None,
    ) -> MCQResult:
        self.mcq_calls.append((count, document_id))
        return MCQResult(
            mcqs=[MCQItem(question="Q1?", options=["alpha", "beta"], answer="alpha")],
            document_id=document_id or uuid4(),
        )


def make_public_app() -> tuple[FastAPI, FakeChatService]:
    application = create_app(Settings(_env_file=None, environment="test"))
    service = FakeChatService()
    application.dependency_overrides[get_chat_service] = lambda: service
    return application, service


def make_tools_app() -> tuple[FastAPI, FakeDocumentToolsService]:
    application = create_app(Settings(_env_file=None, environment="test"))
    service = FakeDocumentToolsService()
    application.dependency_overrides[get_document_tools_service] = lambda: service
    return application, service


def post_public(
    application: FastAPI,
    path: str,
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
                return await client.post(path, json=json_body)
            return await client.post(path, data=form_data or {})

    return asyncio.run(send_request())


def post_ask(
    application: FastAPI,
    *,
    json_body: dict[str, object] | None = None,
    form_data: dict[str, str] | None = None,
) -> httpx.Response:
    return post_public(application, "/ask", json_body=json_body, form_data=form_data)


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
    assert service.calls == [("conv-1", "What is a prompt injection attack?", None)]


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


def test_ask_passes_document_id_to_the_service() -> None:
    application, service = make_public_app()
    document_id = uuid4()

    response = post_ask(
        application,
        json_body={"question": "What is in this PDF?", "document_id": str(document_id)},
    )

    assert response.status_code == 200
    assert service.calls[0][2] == document_id


def test_summarize_pdf_accepts_json_body() -> None:
    application, service = make_tools_app()
    document_id = uuid4()

    response = post_public(
        application,
        "/summarize_pdf",
        json_body={"document_id": str(document_id)},
    )

    assert response.status_code == 200
    assert response.json()["summary"] == "fake summary"
    assert response.json()["document_id"] == str(document_id)
    assert service.summarize_calls == [document_id]


def test_summarize_pdf_get_uses_query_document_id() -> None:
    application, service = make_tools_app()
    document_id = uuid4()

    response = get_response(application, f"/summarize_pdf?document_id={document_id}")

    assert response.status_code == 200
    assert service.summarize_calls == [document_id]


def test_generate_mcq_accepts_form_data() -> None:
    application, service = make_tools_app()

    response = post_public(application, "/generate_mcq", form_data={"count": "3"})

    assert response.status_code == 200
    assert response.json()["mcqs"][0]["question"] == "Q1?"
    assert service.mcq_calls == [(3, None)]


def test_generate_mcq_rejects_invalid_count() -> None:
    application, _service = make_tools_app()

    response = post_public(application, "/generate_mcq", json_body={"count": 0})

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
