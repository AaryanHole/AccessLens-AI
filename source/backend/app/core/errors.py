"""Stable error codes and the one error envelope the frontend parses."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger, redact, request_id_var

logger = get_logger(__name__)


class ErrorCode(str, Enum):
    """Machine-readable codes. Adding one is a contract change; never rename."""

    INVALID_URL = "INVALID_URL"
    UNSUPPORTED_SCHEME = "UNSUPPORTED_SCHEME"
    SSRF_BLOCKED = "SSRF_BLOCKED"
    DNS_FAILURE = "DNS_FAILURE"
    NAVIGATION_FAILED = "NAVIGATION_FAILED"
    HTTP_ERROR = "HTTP_ERROR"
    BLOCKED_BY_SITE = "BLOCKED_BY_SITE"
    TIMEOUT = "TIMEOUT"
    TOO_MANY_REQUESTS = "TOO_MANY_REQUESTS"
    SCAN_NOT_FOUND = "SCAN_NOT_FOUND"
    SCAN_BUSY = "SCAN_BUSY"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    AI_INVALID_OUTPUT = "AI_INVALID_OUTPUT"
    VERIFY_FAILED = "VERIFY_FAILED"
    APP_RESTARTED = "APP_RESTARTED"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHORIZED = "UNAUTHORIZED"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    INTERNAL = "INTERNAL"


def error_body(
    code: ErrorCode,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code.value,
            "message": message,
            "details": details or {},
            "request_id": request_id_var.get(),
        }
    }


@dataclass(slots=True)
class AppError(Exception):
    """A failure with a stable code, an HTTP status and user-facing copy."""

    code: ErrorCode
    message: str
    status_code: int = 400
    details: dict[str, Any] = field(default_factory=dict)

    def body(self) -> dict[str, Any]:
        return error_body(self.code, self.message, self.details)


_STATUS_TO_CODE = {
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    401: ErrorCode.UNAUTHORIZED,
}


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=exc.status_code)


async def http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = _STATUS_TO_CODE.get(exc.status_code, ErrorCode.HTTP_ERROR)
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail else "Request failed."
    return JSONResponse(
        error_body(code, detail),
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [
        {
            "location": ".".join(str(part) for part in error.get("loc", ())),
            "message": error.get("msg", "Invalid value"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        error_body(ErrorCode.VALIDATION_ERROR, "The request body or query is invalid.", {"fields": fields}),
        status_code=422,
    )


async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_exception", extra={"event": "error.unhandled"})
    return JSONResponse(
        error_body(ErrorCode.INTERNAL, "An unexpected error occurred. Check the server log."),
        status_code=500,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, http_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_error_handler)


__all__ = [
    "AppError",
    "ErrorCode",
    "error_body",
    "redact",
    "register_exception_handlers",
]
