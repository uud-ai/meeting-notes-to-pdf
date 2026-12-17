from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import error_payload

access_logger = logging.getLogger("app.access")

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_RE = re.compile(r"[^A-Za-z0-9._-]")

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

# Applies to HTML served by the backend (the built SPA). API responses ignore it.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; "
    "img-src 'self' data:; font-src 'self'; style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; connect-src 'self'"
)

# Swagger UI (development docs, disabled in production by default) loads its
# assets from jsDelivr and uses an inline bootstrap script, so it needs a
# slightly relaxed policy that still blocks everything else.
DOCS_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
    "font-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; connect-src 'self'"
)
_DOCS_PATHS = frozenset({"/api/docs", "/api/redoc"})

HSTS_HEADER = "max-age=31536000; includeSubDomains"


class RequestContextMiddleware:
    """Adds request IDs, security headers, consistent error handling and access logs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        raw_request_id = headers.get("x-request-id", "")
        request_id = _REQUEST_ID_RE.sub("", raw_request_id)[:64] or uuid.uuid4().hex[:16]
        state = scope.get("state")
        if not isinstance(state, dict):
            state = {}
            scope["state"] = state
        state["request_id"] = request_id

        method = scope.get("method", "GET")
        path = scope.get("path", "/")
        is_https = scope.get("scheme") == "https"
        start = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                response_started = True
                response_headers = MutableHeaders(scope=message)
                response_headers[REQUEST_ID_HEADER] = request_id
                for name, value in _SECURITY_HEADERS.items():
                    if name not in response_headers:
                        response_headers[name] = value
                content_type = response_headers.get("content-type", "")
                if content_type.startswith("text/html") and "Content-Security-Policy" not in response_headers:
                    is_docs = path.rstrip("/") in _DOCS_PATHS
                    response_headers["Content-Security-Policy"] = (
                        DOCS_CONTENT_SECURITY_POLICY if is_docs else CONTENT_SECURITY_POLICY
                    )
                if is_https and "Strict-Transport-Security" not in response_headers:
                    response_headers["Strict-Transport-Security"] = HSTS_HEADER
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            access_logger.exception("Unhandled error while processing %s %s [%s]", method, path, request_id)
            if not response_started:
                response = JSONResponse(
                    error_payload("internal_error", "Internal server error.", request_id),
                    status_code=500,
                )
                await response(scope, receive, send_wrapper)
        finally:
            duration_ms = (time.perf_counter() - start) * 1000.0
            access_logger.info(
                "%s %s -> %s (%.1f ms) [%s]", method, path, status_code, duration_ms, request_id
            )


class BodySizeLimitMiddleware:
    """Rejects requests whose declared body exceeds the configured limit."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                size = int(content_length)
            except ValueError:
                size = -1
            if size < 0 or size > self.max_bytes:
                state = scope.get("state")
                request_id = state.get("request_id") if isinstance(state, dict) else None
                response = JSONResponse(
                    error_payload("payload_too_large", "Request body is too large.", request_id),
                    status_code=413,
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)
