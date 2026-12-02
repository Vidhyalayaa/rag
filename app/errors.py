from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.errors import ErrorDetail, ErrorResponse, ValidationIssue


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
