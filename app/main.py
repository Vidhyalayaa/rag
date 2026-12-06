import hmac
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated, TypeVar
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from redis.asyncio import Redis
from sqlalchemy import Engine
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from app.api.dependencies import (
    get_chat_service,
    get_document_tools_service,
    get_ingestion_service,
)
from app.api.v1.router import router as v1_router
from app.config import Settings, get_settings
from app.db.models.document import ChunkingStrategy
from app.db.session import build_engine, build_session_factory
from app.errors import (
    booking_persistence_exception_handler,
    document_tools_exception_handler,
    http_exception_handler,
    ingestion_exception_handler,
    memory_exception_handler,
    provider_exception_handler,
    request_validation_exception_handler,
    upload_validation_exception_handler,
)
from app.ingestion.errors import UploadValidationError
from app.logging import configure_logging
from app.middleware import RequestContextMiddleware
from app.providers.embeddings import EmbeddingProviderError
from app.providers.subq import SubQProviderError
from app.providers.vector_store import VectorStoreError
from app.schemas.health import HealthResponse
from app.schemas.public import (
    PublicAskRequest,
    PublicMCQRequest,
    PublicSummarizeRequest,
)
from app.services.booking import BookingPersistenceError
from app.services.chat import ChatService
from app.services.document_tools import DocumentToolsError, DocumentToolsService
from app.services.ingestion import IngestionError, IngestionService
from app.services.memory import ConversationMemoryError
from app.startup import validate_runtime_settings

PUBLIC_PATHS = {
    "/health",
    "/",
    "/upload_pdf",
    "/ask",
    "/summarize_pdf",
    "/generate_mcq",
}

RequestModel = TypeVar("RequestModel", bound=BaseModel)


def invalid_public_payload(message: str) -> RequestValidationError:
    return RequestValidationError(
        [{"type": "value_error", "loc": ("body",), "msg": message, "input": None}]
    )


async def parse_public_request(
    request: Request,
    model: type[RequestModel],
) -> RequestModel:
    """Read a public endpoint payload from a JSON body or form fields."""
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            body = await request.json()
        except ValueError as exc:
            raise invalid_public_payload("Invalid JSON body") from exc
        if not isinstance(body, dict):
            raise invalid_public_payload("JSON body must be an object")
        data = body
    else:
        form = await request.form()
        data = {key: value for key, value in form.items()}
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc


def create_app(settings: Settings | None = None) -> FastAPI:
    application_settings = settings if settings is not None else get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
        validate_runtime_settings(application_settings)
        engine: Engine = build_engine(application_settings.database_url)
        http_client = httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0))
        redis_client = Redis.from_url(application_settings.redis_url)
        try:
            application.state.db_engine = engine
            application.state.session_factory = build_session_factory(engine)
            application.state.http_client = http_client
            application.state.redis_client = redis_client
            yield
        finally:
            await redis_client.aclose()
            await http_client.aclose()
            engine.dispose()

    application = FastAPI(
        title=application_settings.app_name,
        lifespan=lifespan,
    )
    application.state.settings = application_settings
    application.add_middleware(RequestContextMiddleware)

    @application.middleware("http")
    async def require_api_key(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Require a matching X-API-Key header on every route except the public ones."""
        if request.url.path in PUBLIC_PATHS:
            return await call_next(request)
        expected = application_settings.palmmind_api_key
        provided = request.headers.get("X-API-Key")
        if expected is not None and (
            provided is None
            or not hmac.compare_digest(provided, expected.get_secret_value())
        ):
            return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
        return await call_next(request)

    application.add_exception_handler(
        StarletteHTTPException, http_exception_handler
    )
    application.add_exception_handler(
        RequestValidationError, request_validation_exception_handler
    )
    application.add_exception_handler(
        UploadValidationError, upload_validation_exception_handler
    )
    application.add_exception_handler(IngestionError, ingestion_exception_handler)
    application.add_exception_handler(
        EmbeddingProviderError, provider_exception_handler
    )
    application.add_exception_handler(
        VectorStoreError, provider_exception_handler
    )
    application.add_exception_handler(
        SubQProviderError, provider_exception_handler
    )
    application.add_exception_handler(
        ConversationMemoryError, memory_exception_handler
    )
    application.add_exception_handler(
        BookingPersistenceError, booking_persistence_exception_handler
    )
    application.add_exception_handler(
        DocumentToolsError, document_tools_exception_handler
    )
    application.include_router(
        v1_router, prefix=application_settings.api_v1_prefix
    )

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    async def health(request: Request) -> HealthResponse:
        del request
        return HealthResponse()

    @application.get("/", tags=["health"])
    async def root() -> dict[str, object]:
        return {
            "status": "ok",
            "service": application_settings.app_name,
            "endpoints": [
                "/upload_pdf",
                "/ask",
                "/summarize_pdf",
                "/generate_mcq",
                "/health",
            ],
        }

    @application.post("/upload_pdf", tags=["public"])
    async def upload_pdf(
        file: Annotated[UploadFile, File()],
        service: Annotated[IngestionService, Depends(get_ingestion_service)],
    ) -> dict[str, object]:
        content = await file.read()
        document = await service.ingest(
            filename=file.filename,
            content_type=file.content_type,
            content=content,
            strategy=ChunkingStrategy.RECURSIVE_STRUCTURE,
        )
        return {
            "message": "PDF uploaded and processed",
            "document_id": str(document.id),
            "chunk_count": document.chunk_count,
            "status": document.status,
        }

    @application.post("/ask", tags=["public"])
    async def ask(
        request: Request,
        service: Annotated[ChatService, Depends(get_chat_service)],
    ) -> dict[str, object]:
        payload = await parse_public_request(request, PublicAskRequest)
        conversation = payload.conversation_id.strip() or f"public-{uuid4()}"
        turn = await service.chat(
            conversation,
            payload.question,
            document_id=payload.document_id,
        )
        return {
            "answer": turn.answer,
            "conversation_id": conversation,
            "sources": [str(source.chunk_id) for source in turn.sources],
        }

    @application.post("/summarize_pdf", tags=["public"])
    async def summarize_pdf(
        request: Request,
        service: Annotated[DocumentToolsService, Depends(get_document_tools_service)],
    ) -> dict[str, object]:
        payload = await parse_public_request(request, PublicSummarizeRequest)
        result = await service.summarize(payload.document_id)
        return {
            "summary": result.summary,
            "document_id": str(result.document_id),
        }

    @application.get("/summarize_pdf", tags=["public"])
    async def summarize_latest_pdf(
        service: Annotated[DocumentToolsService, Depends(get_document_tools_service)],
        document_id: UUID | None = None,
    ) -> dict[str, object]:
        result = await service.summarize(document_id)
        return {
            "summary": result.summary,
            "document_id": str(result.document_id),
        }

    @application.post("/generate_mcq", tags=["public"])
    async def generate_mcq(
        request: Request,
        service: Annotated[DocumentToolsService, Depends(get_document_tools_service)],
    ) -> dict[str, object]:
        payload = await parse_public_request(request, PublicMCQRequest)
        result = await service.generate_mcqs(payload.count, payload.document_id)
        return {
            "mcqs": [item.model_dump() for item in result.mcqs],
            "document_id": str(result.document_id),
        }

    # CORS must wrap everything (including error responses) for browser calls.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    return application


app = create_app()
