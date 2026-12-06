import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.ingestion.errors import UploadValidationError
from app.providers.embeddings import EmbeddingProviderError
from app.providers.subq import SubQProviderError
from app.providers.vector_store import VectorStoreError
from app.schemas.errors import ErrorDetail, ErrorResponse, ValidationIssue
from app.services.booking import BookingPersistenceError
from app.services.document_tools import DocumentToolsError
from app.services.ingestion import IngestionError
from app.services.memory import ConversationMemoryError

logger = logging.getLogger("palmmind.errors")


def log_failure(exc: BaseException) -> None:
    chain: list[str] = []
    current: BaseException | None = exc
    while current is not None:
        chain.append(f"{type(current).__name__}: {current}")
        current = current.__cause__
    logger.error("request failed: %s", " <- ".join(chain))


async def http_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, StarletteHTTPException):
        raise TypeError("HTTP exception handler received an unsupported exception")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed"
    response = ErrorResponse(error=ErrorDetail(code="http_error", message=message))
    return JSONResponse(
        status_code=exc.status_code,
        content=response.model_dump(mode="json", exclude_none=True),
        headers=exc.headers,
    )


async def request_validation_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, RequestValidationError):
        raise TypeError("Validation exception handler received an unsupported exception")
    issues = [
        ValidationIssue(
            location=[
                value if isinstance(value, (str, int)) else str(value)
                for value in error.get("loc", ())
            ],
            message=str(error.get("msg", "Invalid input")),
            error_type=str(error.get("type", "validation_error")),
        )
        for error in exc.errors()
    ]
    response = ErrorResponse(
        error=ErrorDetail(
            code="validation_error",
            message="Request validation failed",
            issues=issues,
        )
    )
    return JSONResponse(
        status_code=422,
        content=response.model_dump(mode="json", exclude_none=True),
    )


async def upload_validation_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, UploadValidationError):
        raise TypeError("Upload validation handler received an unsupported exception")
    response = ErrorResponse(error=ErrorDetail(code=exc.code, message=str(exc)))
    return JSONResponse(
        status_code=exc.status_code,
        content=response.model_dump(mode="json", exclude_none=True),
    )


async def ingestion_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, IngestionError):
        raise TypeError("Ingestion handler received an unsupported exception")
    log_failure(exc)
    response = ErrorResponse(
        error=ErrorDetail(
            code="ingestion_failed",
            message=str(exc),
        )
    )
    return JSONResponse(
        status_code=502,
        content=response.model_dump(mode="json", exclude_none=True),
    )


async def provider_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, (EmbeddingProviderError, VectorStoreError, SubQProviderError)):
        raise TypeError("Provider handler received an unsupported exception")
    log_failure(exc)
    response = ErrorResponse(
        error=ErrorDetail(
            code="provider_error",
            message="An upstream provider request failed",
        )
    )
    return JSONResponse(
        status_code=502,
        content=response.model_dump(mode="json", exclude_none=True),
    )


async def memory_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, ConversationMemoryError):
        raise TypeError("Memory handler received an unsupported exception")
    log_failure(exc)
    response = ErrorResponse(
        error=ErrorDetail(
            code="memory_unavailable",
            message="Conversation memory is unavailable",
        )
    )
    return JSONResponse(
        status_code=503,
        content=response.model_dump(mode="json", exclude_none=True),
    )


async def booking_persistence_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, BookingPersistenceError):
        raise TypeError("Booking handler received an unsupported exception")
    log_failure(exc)
    response = ErrorResponse(
        error=ErrorDetail(
            code="booking_failed",
            message="The booking could not be saved",
        )
    )
    return JSONResponse(
        status_code=500,
        content=response.model_dump(mode="json", exclude_none=True),
    )


async def document_tools_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    del request
    if not isinstance(exc, DocumentToolsError):
        raise TypeError("Document tools handler received an unsupported exception")
    response = ErrorResponse(error=ErrorDetail(code=exc.code, message=str(exc)))
    return JSONResponse(
        status_code=exc.status_code,
        content=response.model_dump(mode="json", exclude_none=True),
    )
