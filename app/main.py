from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import router as v1_router
from app.config import Settings, get_settings
from app.errors import http_exception_handler, request_validation_exception_handler
from app.schemas.health import HealthResponse


def create_app(settings: Settings | None = None) -> FastAPI:
    application_settings = settings if settings is not None else get_settings()
    application = FastAPI(title=application_settings.app_name)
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
