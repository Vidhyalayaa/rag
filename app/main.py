from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from sqlalchemy import Engine
from starlette.exceptions import HTTPException as StarletteHTTPException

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
    configure_logging()
    application_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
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
    application.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler,
    )
    application.add_exception_handler(
        RequestValidationError,
        request_validation_exception_handler,
    )
    application.add_exception_handler(
        UploadValidationError,
        upload_validation_exception_handler,
    )
    application.add_exception_handler(
        IngestionError,
        ingestion_exception_handler,
    )
    application.add_exception_handler(
        EmbeddingProviderError,
        provider_exception_handler,
    )
    application.add_exception_handler(
        VectorStoreError,
        provider_exception_handler,
    )
    application.add_exception_handler(
        SubQProviderError,
        provider_exception_handler,
    )
    application.add_exception_handler(
        ConversationMemoryError,
        memory_exception_handler,
    )
    application.add_exception_handler(
        BookingPersistenceError,
        booking_persistence_exception_handler,
    )
    application.include_router(
        v1_router,
        prefix=application_settings.api_v1_prefix,
    )

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    async def health(request: Request) -> HealthResponse:
        del request
        return HealthResponse()

    return application


app = create_app()
