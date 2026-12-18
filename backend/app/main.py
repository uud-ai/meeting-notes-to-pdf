from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match
from starlette.types import Scope

from app.config import Settings, get_settings
from app.errors import AppError, error_payload
from app.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from app.ratelimit import SlidingWindowLimiter, rate_limit_dependency
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    ExportRequest,
    ExtractData,
    ExtractResponse,
)
from app.services.documents import extract_document as extract_document_text
from app.services.llm import LLMService
from app.services.pdf import make_filename, render_meeting_pdf

logger = logging.getLogger(__name__)

_HTTP_ERROR_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "rate_limited",
}
_HTTP_ERROR_MESSAGES = {
    404: "Resource not found.",
    405: "Method not allowed.",
}


def _configure_logging(level: str) -> None:
    root = logging.getLogger()
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    if not getattr(root, "_meeting_notes_configured", False):
        logging.basicConfig(
            level=numeric_level,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        root._meeting_notes_configured = True
    root.setLevel(numeric_level)


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


class _SpaRoute(APIRoute):
    """Catch-all route for the SPA shell that never intercepts /api/* paths."""

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        path = scope.get("path", "")
        if path == "/api" or path.startswith("/api/"):
            return Match.NONE, {}
        return super().matches(scope)


def _safe_static_path(root: Path, relative_path: str) -> Path | None:
    if not relative_path or "\x00" in relative_path:
        return None
    try:
        candidate = (root / relative_path).resolve()
        candidate.relative_to(root)
    except (OSError, ValueError):
        return None
    return candidate


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    _configure_logging(settings.log_level)
    llm_service = LLMService(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            app.state.llm.close()

    docs_enabled = settings.docs_enabled
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.llm = llm_service
    app.state.limiter = SlidingWindowLimiter()

    # ------------------------------------------------------------------ #
    # Error handlers: every error has the same JSON shape
    # ------------------------------------------------------------------ #
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            error_payload(exc.code, exc.message, _request_id(request)),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields: list[dict[str, str]] = []
        for error in exc.errors()[:20]:
            location = [
                str(part) for part in error.get("loc", ()) if part not in ("body", "path", "query")
            ]
            if not location or all(part.isdigit() for part in location):
                field_name = "body"
            else:
                field_name = ".".join(location)
            fields.append(
                {
                    "field": field_name,
                    "message": str(error.get("msg", "Invalid value")),
                }
            )
        payload = error_payload("validation_error", "Request validation failed.", _request_id(request))
        payload["error"]["fields"] = fields
        return JSONResponse(payload, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_ERROR_CODES.get(exc.status_code, "http_error")
        default_message = _HTTP_ERROR_MESSAGES.get(exc.status_code, "Request failed.")
        message = (
            exc.detail
            if isinstance(exc.detail, str) and exc.detail and exc.status_code not in _HTTP_ERROR_MESSAGES
            else default_message
        )
        return JSONResponse(
            error_payload(code, message, _request_id(request)),
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application error")
        return JSONResponse(
            error_payload("internal_error", "Internal server error.", _request_id(request)),
            status_code=500,
        )

    # ------------------------------------------------------------------ #
    # API routes
    # ------------------------------------------------------------------ #
    analyze_limit = rate_limit_dependency("analyze")
    export_limit = rate_limit_dependency("export")
    extract_limit = rate_limit_dependency("extract")

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok", "version": settings.app_version}

    @app.get("/api/ready", tags=["system"])
    def ready() -> JSONResponse:
        checks = {
            "ai_configured": settings.ai_configured,
            "frontend_built": settings.resolved_frontend_dist is not None,
        }
        is_ready = bool(checks["ai_configured"])
        return JSONResponse(
            {
                "status": "ready" if is_ready else "not_ready",
                "checks": checks,
                "version": settings.app_version,
            },
            status_code=200 if is_ready else 503,
        )

    @app.post(
        "/api/analyze",
        response_model=AnalyzeResponse,
        dependencies=[Depends(analyze_limit)],
        tags=["meeting"],
    )
    def analyze(req: AnalyzeRequest, request: Request) -> AnalyzeResponse:
        data = request.app.state.llm.analyze_notes(
            notes=req.notes, language=req.language, tone=req.tone
        )
        return AnalyzeResponse(data=data)

    @app.post("/api/export/pdf", dependencies=[Depends(export_limit)], tags=["meeting"])
    def export_pdf(req: ExportRequest) -> Response:
        try:
            pdf_bytes = render_meeting_pdf(req.data)
        except Exception as exc:
            logger.exception("PDF generation failed")
            raise AppError(500, "pdf_error", "Could not generate the PDF. Please try again.") from exc

        filename = make_filename(req.data)
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
            "Cache-Control": "no-store",
        }
        return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)

    @app.post(
        "/api/extract",
        response_model=ExtractResponse,
        dependencies=[Depends(extract_limit)],
        tags=["meeting"],
    )
    def extract_document(
        request: Request, response: Response, file: Annotated[UploadFile, File()]
    ) -> ExtractResponse:
        filename = file.filename or ""
        suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
        if suffix not in (".docx", ".pdf"):
            raise AppError(415, "unsupported_file_type", "Only .docx and .pdf files are supported.")

        limit = request.app.state.settings.max_document_bytes
        try:
            data = file.file.read(limit + 1)
            if len(data) > limit:
                raise AppError(
                    413,
                    "file_too_large",
                    f"File is too large (maximum {limit // (1024 * 1024)} MB).",
                )
            extracted = extract_document_text(filename, data)
        except AppError:
            raise
        except Exception as exc:
            logger.exception("Document extraction failed")
            raise AppError(
                500, "extract_error", "Could not extract text from the document. Please try again."
            ) from exc

        response.headers["Cache-Control"] = "no-store"
        return ExtractResponse(
            data=ExtractData(text=extracted.text, truncated=extracted.truncated)
        )

    # ------------------------------------------------------------------ #
    # Built frontend (SPA) served from the same origin in production
    # ------------------------------------------------------------------ #
    dist_dir = settings.resolved_frontend_dist
    if dist_dir is not None:
        resolved_dist = dist_dir.resolve()
        index_file = resolved_dist / "index.html"
        spa_router = APIRouter(route_class=_SpaRoute)

        @spa_router.get("/{full_path:path}", include_in_schema=False)
        async def serve_frontend(full_path: str) -> Response:
            target = _safe_static_path(resolved_dist, full_path)
            if target is not None and target.is_file():
                if target == index_file:
                    headers = {"Cache-Control": "no-cache"}
                elif full_path.startswith("assets/"):
                    headers = {"Cache-Control": "public, max-age=31536000, immutable"}
                else:
                    headers = {"Cache-Control": "public, max-age=3600"}
                return FileResponse(target, headers=headers)
            # Missing static assets should 404 instead of silently returning HTML.
            if full_path.startswith("assets/") or "." in Path(full_path).name:
                raise AppError(404, "not_found", "File not found.")
            # Unknown non-API paths fall back to the SPA shell
            return FileResponse(index_file, media_type="text/html", headers={"Cache-Control": "no-cache"})

        app.include_router(spa_router)
    else:

        @app.get("/", include_in_schema=False)
        async def root_info() -> dict[str, Any]:
            return {
                "name": settings.app_name,
                "version": settings.app_version,
                "message": (
                    "Frontend build not found. Run `npm run build` in ./frontend "
                    "or use the Vite dev server."
                ),
                "health": "/api/health",
            }

    # ------------------------------------------------------------------ #
    # Middleware (added last = runs first)
    # ------------------------------------------------------------------ #
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)
    cors_origins = settings.cors_origin_list
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type", "X-Request-ID"],
            expose_headers=["X-Request-ID", "Content-Disposition", "Retry-After"],
            max_age=600,
        )
    app.add_middleware(
        RequestContextMiddleware, trust_proxy_headers=settings.trust_proxy_headers
    )

    return app


app = create_app()
