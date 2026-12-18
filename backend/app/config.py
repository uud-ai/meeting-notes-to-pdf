from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


class Settings(BaseSettings):
    """Application settings loaded from environment variables and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Meeting Notes to PDF"
    app_version: str = "2.0.0"
    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    # None = enabled outside production, disabled in production
    enable_docs: bool | None = None

    # AI provider (any OpenAI-compatible endpoint)
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    openai_max_retries: int = Field(default=1, ge=0, le=5)
    openai_max_output_tokens: int = Field(default=8000, ge=256, le=100_000)
    openai_temperature: float = Field(default=0.2, ge=0, le=2)
    openai_json_mode: bool = True
    openai_token_param: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"

    # CORS: comma-separated list of allowed origins (only needed for split deployments)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Legacy single-origin setting kept for backwards compatibility
    frontend_origin: str = ""

    # Trust edge proxy headers: CF-Connecting-IP (Cloudflare/Render) or the
    # rightmost X-Forwarded-For entry (nginx/Caddy/Traefik) for the client IP,
    # and X-Forwarded-Proto for the scheme. Keep enabled behind a proxy; disable
    # it when the app is exposed directly to the internet.
    trust_proxy_headers: bool = True

    # Abuse protection
    rate_limit_analyze_per_minute: int = Field(default=10, ge=0)
    rate_limit_export_per_minute: int = Field(default=30, ge=0)
    rate_limit_extract_per_minute: int = Field(default=20, ge=0)
    max_request_bytes: int = Field(default=6 * 1024 * 1024, ge=1024)
    max_document_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)

    # Static frontend build (optional; when present it is served by the backend)
    frontend_dist: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        origins: list[str] = []
        for raw in f"{self.cors_origins},{self.frontend_origin}".split(","):
            origin = raw.strip().rstrip("/")
            if origin and origin != "*" and origin not in origins:
                origins.append(origin)
        return origins

    @property
    def resolved_frontend_dist(self) -> Path | None:
        raw = self.frontend_dist.strip()
        if raw:
            candidate = Path(raw).expanduser()
            if not candidate.is_absolute():
                candidate = (REPO_ROOT / candidate).resolve()
        else:
            candidate = DEFAULT_FRONTEND_DIST
        if (candidate / "index.html").is_file():
            return candidate
        return None

    @property
    def docs_enabled(self) -> bool:
        if self.enable_docs is not None:
            return self.enable_docs
        return self.environment != "production"

    @property
    def ai_configured(self) -> bool:
        key = self.openai_api_key.strip()
        if not key or key == "your_api_key_here" or key.lower().startswith("your_"):
            return False
        return True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
