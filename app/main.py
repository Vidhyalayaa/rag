from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import hmac


import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import Engine
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from app.api.v1.router import router as v1_router
from app.config import Settings, get_settings
from app.db.session import build_engine, build_session_factory
from app.errors import (
    booking_persistence_exception_handler,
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
from app.services.booking import BookingPersistenceError
from app.services.ingestion import IngestionError
from app.services.memory import ConversationMemoryError
from app.startup import validate_runtime_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    application_settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
        session_factory = build_session_factory(
            build_engine(application_settings.database_url)
        )
        application.state.session_factory = session_factory
        redis_client = Redis.from_url(application_settings.redis_url)
        application.state.redis_client = redis_client
        application.state.qdrant_client = None
        application.state.embedding_provider = None
        application.state.subq_client = httpx.AsyncClient(
            base_url=application_settings.subq_base_url
        )
        yield
        await application.state.subq_client.aclose()
        await redis_client.aclose()
        session_factory.close_all()

    application = FastAPI(
        title=application_settings.app_name, lifespan=lifespan
    )
    application.add_middleware(RequestContextMiddleware)

    @application.middleware("http")
    async def require_api_key(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Require a matching X-API-Key header on every route except /health."""
        if request.url.path == "/health":
            return await call_next(request)
        expected = application_settings.palmmind_api_key
        provided = request.headers.get("X-API-Key")
        if (
            expected is None
            or not provided
            or not hmac.compare_digest(provided, expected.get_secret_value())
        ):
            return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
        return await call_next(request)

    application.add_exception_handler(
        HTTPException, http_exception_handler  # noqa: F821
    )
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
        ConversationMemoryError, memory_exception_handler
    )
    application.add_exception_handler(
        BookingPersistenceError, booking_persistence_exception_handler
    )
    application.add_exception_handler(
        VectorStoreError, provider_exception_handler
    )
    application.add_exception_handler(
        EmbeddingProviderError, provider_exception_handler
    )
    application.add_exception_handler(
        SubQProviderError, provider_exception_handler
    )
    application.include_router(
        v1_router, prefix=application_settings.api_v1_prefix
    )

    @application.get("/health", response_model=HealthResponse)
    async def read_health() -> HealthResponse:
        """Public liveness probe (no API key required)."""
        return HealthResponse(status="ok")

    return application


app = create_app()
