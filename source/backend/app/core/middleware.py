"""Request-id, timing, security-headers and optional bearer-token middleware."""

from __future__ import annotations

import re
import secrets
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.errors import ErrorCode, error_body
from app.core.logging import get_logger, request_id_var

logger = get_logger(__name__)

_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

#: Liveness must stay reachable for setup scripts and monitoring even with a token set.
AUTH_EXEMPT_PATHS = frozenset({"/api/v1/health"})


#: Applied to every response when the route did not set its own value.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}

#: Only the framing directive is added globally. The FastAPI docs pages load
#: Swagger UI / ReDoc assets from a CDN and use inline scripts, so a global
#: resource policy would break them. Routes that render untrusted HTML already
#: set a strict CSP; this directive is appended to it instead of replacing it.
FRAME_ANCESTORS = "frame-ancestors 'none'"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add baseline browser-hardening headers and forbid framing."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)

        for name, value in SECURITY_HEADERS.items():
            if name not in response.headers:
                response.headers[name] = value

        existing = response.headers.get("Content-Security-Policy")
        if not existing:
            response.headers["Content-Security-Policy"] = FRAME_ANCESTORS
        elif "frame-ancestors" not in existing:
            response.headers["Content-Security-Policy"] = f"{existing}; {FRAME_ANCESTORS}"
        return response


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a request id, measure the request, log one structured line."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.exception(
                "request_failed",
                extra={
                    "event": "http.request",
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": 500,
                    "duration_ms": duration_ms,
                },
            )
            request_id_var.reset(token)
            raise
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-Ms"] = str(duration_ms)
        logger.info(
            "request",
            extra={
                "event": "http.request",
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        request_id_var.reset(token)
        return response


class BearerAuthMiddleware(BaseHTTPMiddleware):
    """When a token is configured, every /api/* route except liveness needs it."""

    def __init__(self, app, token: str, exempt: frozenset[str] = AUTH_EXEMPT_PATHS) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self.token = token
        self.exempt = exempt

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if not self.token or not path.startswith("/api/") or path in self.exempt:
            return await call_next(request)

        scheme, _, presented = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not secrets.compare_digest(
            presented.strip(), self.token
        ):
            return JSONResponse(
                error_body(
                    ErrorCode.UNAUTHORIZED,
                    "A valid bearer token is required for this API.",
                ),
                status_code=401,
                headers={"WWW-Authenticate": 'Bearer realm="accesslens"'},
            )
        return await call_next(request)
