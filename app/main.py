from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy import Engine
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import router as v1_router
from app.config import Settings, get_settings
from app.db.session import build_engine, build_session_factory
from app.errors import http_exception_handler, request_validation_exception_handler
from app.schemas.health import HealthResponse


def create_app(settings: Settings | None = None) -> FastAPI:
    application_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine: Engine = build_engine(application_settings.database_url)
        try:
            application.state.db_engine = engine
            application.state.session_factory = build_session_factory(engine)
            yield
        finally:
            engine.dispose()

    application = FastAPI(
        title=application_settings.app_name,
        lifespan=lifespan,
    )
    application.state.settings = application_settings
    application.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler,
    )
    application.add_exception_handler(
        RequestValidationError,
        request_validation_exception_handler,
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
