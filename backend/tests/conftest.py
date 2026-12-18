from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def make_settings(tmp_path: Any) -> Callable[..., Settings]:
    def _make(**overrides: Any) -> Settings:
        defaults: dict[str, Any] = {
            "_env_file": None,
            "environment": "test",
            "openai_api_key": "test-key",
            "openai_base_url": "https://ai.example.invalid/v1",
            "openai_model": "test-model",
            "cors_origins": "",
            "frontend_origin": "",
            "rate_limit_analyze_per_minute": 0,
            "rate_limit_export_per_minute": 0,
            "rate_limit_extract_per_minute": 0,
            "enable_docs": False,
            "frontend_dist": str(tmp_path / "no-frontend"),
        }
        defaults.update(overrides)
        return Settings(**defaults)

    return _make


@pytest.fixture
def settings(make_settings: Callable[..., Settings]) -> Settings:
    return make_settings()


@pytest.fixture
def app(settings: Settings) -> Any:
    return create_app(settings)


@pytest.fixture
def client(app: Any) -> Any:
    with TestClient(app) as test_client:
        yield test_client
