from __future__ import annotations

import io
import re
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from helpers import sample_meeting
from pypdf import PdfReader

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.middleware import _parse_forwarded_ip
from app.schemas import MeetingNotes


class StubLLM:
    def __init__(self, result: MeetingNotes | None = None, error: BaseException | None = None) -> None:
        self.result = result or MeetingNotes.model_validate(
            {
                "language": "en",
                "title": "Structured meeting",
                "summary": ["Point one"],
                "action_items": [{"task": "Do it", "owner": "Anna", "status": "Open"}],
            }
        )
        self.error = error
        self.calls: list[dict[str, str]] = []
        self.closed = False

    def analyze_notes(self, notes: str, language: str = "ru", tone: str = "professional") -> MeetingNotes:
        self.calls.append({"notes": notes, "language": language, "tone": tone})
        if self.error is not None:
            raise self.error
        return self.result

    def close(self) -> None:
        self.closed = True


def error_body(response: Any) -> dict[str, Any]:
    body = response.json()
    assert set(body.keys()) == {"error"}
    error = body["error"]
    assert isinstance(error["code"], str) and error["code"]
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["request_id"], str) and error["request_id"]
    return error


class TestHealthAndReadiness:
    def test_health(self, client: TestClient) -> None:
        response = client.get("/api/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["version"] == "2.0.0"

    def test_ready_with_ai_configured(self, client: TestClient) -> None:
        response = client.get("/api/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ready"
        assert body["checks"] == {"ai_configured": True, "frontend_built": False}

    def test_ready_without_api_key(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(openai_api_key=""))
        with TestClient(app) as client:
            response = client.get("/api/ready")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["ai_configured"] is False

    def test_root_info_when_frontend_not_built(self, client: TestClient) -> None:
        response = client.get("/")
        assert response.status_code == 200
        body = response.json()
        assert "Frontend build not found" in body["message"]
        assert body["health"] == "/api/health"


class TestRequestContext:
    def test_request_id_generated_and_returned(self, client: TestClient) -> None:
        response = client.get("/api/health")
        request_id = response.headers["x-request-id"]
        assert re.fullmatch(r"[0-9a-f]{16}", request_id)

    def test_request_id_is_echoed_and_sanitized(self, client: TestClient) -> None:
        response = client.get("/api/health", headers={"X-Request-ID": "req-123.abc"})
        assert response.headers["x-request-id"] == "req-123.abc"

        dirty = client.get("/api/health", headers={"X-Request-ID": "a b<c>d;e"})
        assert dirty.headers["x-request-id"] == "abcde"

        long_id = client.get("/api/health", headers={"X-Request-ID": "x" * 200})
        assert len(long_id.headers["x-request-id"]) == 64

    def test_security_headers_on_api_responses(self, client: TestClient) -> None:
        response = client.get("/api/health")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "camera=()" in response.headers["permissions-policy"]
        assert response.headers["cross-origin-opener-policy"] == "same-origin"
        assert "strict-transport-security" not in response.headers

    def test_security_headers_on_error_responses(self, client: TestClient) -> None:
        response = client.get("/api/unknown")
        assert response.status_code == 404
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["x-request-id"]

    def test_hsts_added_for_https(self, app: Any) -> None:
        with TestClient(app, base_url="https://testserver") as client:
            response = client.get("/api/health")
        assert response.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"

    def test_hsts_added_from_forwarded_proto(self, client: TestClient) -> None:
        response = client.get("/api/health", headers={"X-Forwarded-Proto": "http, https"})
        assert response.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"

    def test_forwarded_proto_ignored_when_proxy_headers_untrusted(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(trust_proxy_headers=False))
        with TestClient(app) as client:
            response = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
        assert response.status_code == 200
        assert "strict-transport-security" not in response.headers

    def test_unhandled_exception_returns_safe_json(self, app: Any) -> None:
        def boom() -> None:
            raise RuntimeError("secret internal details")

        app.add_api_route("/boom", boom, methods=["GET"])
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get("/boom", headers={"X-Request-ID": "boom-1"})

        assert response.status_code == 500
        error = error_body(response)
        assert error["code"] == "internal_error"
        assert error["message"] == "Internal server error."
        assert error["request_id"] == "boom-1"
        assert "secret" not in response.text
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-request-id"] == "boom-1"

    def test_unknown_api_route_returns_json_404(self, client: TestClient) -> None:
        response = client.get("/api/does-not-exist")
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/json")
        error = error_body(response)
        assert error["code"] == "not_found"

    def test_method_not_allowed_returns_json_405(self, client: TestClient) -> None:
        response = client.get("/api/analyze")
        assert response.status_code == 405
        error = error_body(response)
        assert error["code"] == "method_not_allowed"


class TestAnalyzeEndpoint:
    def test_success(self, app: Any) -> None:
        stub = StubLLM()
        app.state.llm = stub
        with TestClient(app) as client:
            response = client.post(
                "/api/analyze",
                json={"notes": "  Raw notes  ", "language": "en", "tone": "friendly"},
            )

        assert response.status_code == 200
        body = response.json()
        assert body["data"]["title"] == "Structured meeting"
        assert body["data"]["language"] == "en"
        assert stub.calls == [{"notes": "Raw notes", "language": "en", "tone": "friendly"}]

    def test_default_language_and_tone(self, app: Any) -> None:
        stub = StubLLM()
        app.state.llm = stub
        with TestClient(app) as client:
            response = client.post("/api/analyze", json={"notes": "Заметки"})
        assert response.status_code == 200
        assert stub.calls[0]["language"] == "ru"
        assert stub.calls[0]["tone"] == "professional"

    def test_stub_is_closed_on_shutdown(self, settings: Settings) -> None:
        app = create_app(settings)
        stub = StubLLM()
        app.state.llm = stub
        with TestClient(app) as client:
            assert client.get("/api/health").status_code == 200
        assert stub.closed is True

    def test_blank_notes_validation_error(self, client: TestClient) -> None:
        response = client.post("/api/analyze", json={"notes": "   "})
        assert response.status_code == 422
        error = error_body(response)
        assert error["code"] == "validation_error"
        assert error["fields"][0]["field"] == "notes"
        assert "empty" in error["fields"][0]["message"].lower()

    def test_missing_notes_validation_error(self, client: TestClient) -> None:
        response = client.post("/api/analyze", json={})
        assert response.status_code == 422
        error = error_body(response)
        assert error["fields"][0]["field"] == "notes"

    def test_too_long_notes_validation_error(self, client: TestClient) -> None:
        response = client.post("/api/analyze", json={"notes": "a" * 60_001})
        assert response.status_code == 422
        error = error_body(response)
        assert error["code"] == "validation_error"
        assert error["fields"][0]["field"] == "notes"

    def test_malformed_json_returns_structured_422(self, client: TestClient) -> None:
        response = client.post(
            "/api/analyze", content="{not json", headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 422
        error = error_body(response)
        assert error["code"] == "validation_error"

    def test_ai_not_configured_returns_503(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(openai_api_key=""))
        with TestClient(app) as client:
            response = client.post("/api/analyze", json={"notes": "Some notes"})
        assert response.status_code == 503
        error = error_body(response)
        assert error["code"] == "ai_not_configured"

    def test_app_error_from_llm_is_preserved(self, app: Any) -> None:
        stub = StubLLM(
            error=AppError(
                429,
                "ai_rate_limited",
                "The AI provider is rate limiting requests. Please try again shortly.",
                headers={"Retry-After": "5"},
            )
        )
        app.state.llm = stub
        with TestClient(app) as client:
            response = client.post("/api/analyze", json={"notes": "notes"})
        assert response.status_code == 429
        assert response.headers["retry-after"] == "5"
        error = error_body(response)
        assert error["code"] == "ai_rate_limited"


class TestExportEndpoint:
    def test_export_returns_pdf(self, client: TestClient) -> None:
        response = client.post("/api/export/pdf", json={"data": sample_meeting()})
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["content-disposition"] == (
            'attachment; filename="meeting-notes_2026-05-14.pdf"'
        )
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert int(response.headers["content-length"]) == len(response.content)
        assert response.content.startswith(b"%PDF-")

        reader = PdfReader(io.BytesIO(response.content))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert "Запуск пилота мобильного приложения" in text
        assert "Подключить оплату" in text

    def test_export_with_cyrillic_date_keeps_header_ascii(self, client: TestClient) -> None:
        data = sample_meeting(date="14 мая 2026")
        response = client.post("/api/export/pdf", json={"data": data})
        assert response.status_code == 200
        disposition = response.headers["content-disposition"]
        disposition.encode("latin-1")  # would raise before the fix
        assert re.fullmatch(
            r'attachment; filename="meeting-notes_\d{4}-\d{2}-\d{2}\.pdf"', disposition
        )

    def test_export_english(self, client: TestClient) -> None:
        data = sample_meeting(language="en", title="Pilot launch")
        response = client.post("/api/export/pdf", json={"data": data})
        assert response.status_code == 200
        text = "\n".join(
            page.extract_text() or "" for page in PdfReader(io.BytesIO(response.content)).pages
        )
        assert "Action items & next steps" in text
        assert "Page 1 of 1" in text

    def test_export_validation_error(self, client: TestClient) -> None:
        data = sample_meeting()
        data["action_items"][0]["task"] = "x" * 1001
        response = client.post("/api/export/pdf", json={"data": data})
        assert response.status_code == 422
        error = error_body(response)
        assert error["code"] == "validation_error"
        assert error["fields"][0]["field"] == "data.action_items.0.task"

    def test_export_missing_data(self, client: TestClient) -> None:
        response = client.post("/api/export/pdf", json={})
        assert response.status_code == 422
        error = error_body(response)
        assert error["code"] == "validation_error"

    def test_export_pdf_failure_is_safe(self, app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        def failing_renderer(data: MeetingNotes) -> bytes:
            raise RuntimeError("kaboom secret details")

        monkeypatch.setattr("app.main.render_meeting_pdf", failing_renderer)
        with TestClient(app) as client:
            response = client.post("/api/export/pdf", json={"data": sample_meeting()})
        assert response.status_code == 500
        error = error_body(response)
        assert error["code"] == "pdf_error"
        assert "kaboom" not in response.text
        assert "secret" not in response.text


class TestRateLimiting:
    def test_analyze_rate_limit(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(rate_limit_analyze_per_minute=2))
        app.state.llm = StubLLM()
        with TestClient(app) as client:
            assert client.post("/api/analyze", json={"notes": "one"}).status_code == 200
            assert client.post("/api/analyze", json={"notes": "two"}).status_code == 200
            blocked = client.post("/api/analyze", json={"notes": "three"})

        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) >= 1
        error = error_body(blocked)
        assert error["code"] == "rate_limited"

    def test_buckets_are_independent(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(
            make_settings(rate_limit_analyze_per_minute=1, rate_limit_export_per_minute=1)
        )
        app.state.llm = StubLLM()
        with TestClient(app) as client:
            assert client.post("/api/analyze", json={"notes": "one"}).status_code == 200
            assert client.post("/api/export/pdf", json={"data": sample_meeting()}).status_code == 200
            assert client.post("/api/analyze", json={"notes": "two"}).status_code == 429
            assert client.post("/api/export/pdf", json={"data": sample_meeting()}).status_code == 429

    def test_export_rate_limit(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(rate_limit_export_per_minute=1))
        with TestClient(app) as client:
            assert client.post("/api/export/pdf", json={"data": sample_meeting()}).status_code == 200
            second = client.post("/api/export/pdf", json={"data": sample_meeting()})
        assert second.status_code == 429
        assert error_body(second)["code"] == "rate_limited"

    def test_uses_last_forwarded_for_entry_as_client_ip(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(rate_limit_export_per_minute=1))
        with TestClient(app) as client:
            first = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"X-Forwarded-For": "198.51.100.1, 203.0.113.7"},
            )
            # Spoofing the client-controlled prefix must not create a new bucket.
            spoofed_prefix = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"X-Forwarded-For": "192.0.2.99, 203.0.113.7"},
            )
            other_client = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"X-Forwarded-For": "203.0.113.8"},
            )
        assert first.status_code == 200
        assert spoofed_prefix.status_code == 429
        assert other_client.status_code == 200

    def test_cf_connecting_ip_takes_precedence_over_forwarded_for(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(rate_limit_export_per_minute=1))
        with TestClient(app) as client:
            first = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "192.0.2.10", "X-Forwarded-For": "203.0.113.1"},
            )
            # The edge-set CF-Connecting-IP wins; varying XFF does not reset the bucket.
            spoofed = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "192.0.2.10", "X-Forwarded-For": "203.0.113.2"},
            )
            other_client = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "192.0.2.11", "X-Forwarded-For": "203.0.113.1"},
            )
        assert first.status_code == 200
        assert spoofed.status_code == 429
        assert other_client.status_code == 200

    def test_invalid_cf_connecting_ip_falls_back_to_forwarded_for(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(rate_limit_export_per_minute=1))
        with TestClient(app) as client:
            first = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "not-an-ip", "X-Forwarded-For": "203.0.113.7"},
            )
            second = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "also-bad", "X-Forwarded-For": "192.0.2.1, 203.0.113.7"},
            )
            other_client = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "still-bad", "X-Forwarded-For": "203.0.113.8"},
            )
        assert first.status_code == 200
        assert second.status_code == 429
        assert other_client.status_code == 200

    def test_cf_connecting_ip_ignored_when_proxy_headers_untrusted(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(
            make_settings(rate_limit_export_per_minute=1, trust_proxy_headers=False)
        )
        with TestClient(app) as client:
            first = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "192.0.2.10"},
            )
            second = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"CF-Connecting-IP": "192.0.2.11"},
            )
        assert first.status_code == 200
        assert second.status_code == 429

    def test_invalid_forwarded_for_falls_back_to_direct_client(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(rate_limit_export_per_minute=1))
        with TestClient(app) as client:
            first = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"X-Forwarded-For": "not-an-ip"},
            )
            second = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"X-Forwarded-For": "also-not-an-ip"},
            )
        assert first.status_code == 200
        assert second.status_code == 429

    def test_forwarded_for_ignored_when_proxy_headers_untrusted(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(
            make_settings(rate_limit_export_per_minute=1, trust_proxy_headers=False)
        )
        with TestClient(app) as client:
            first = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"X-Forwarded-For": "203.0.113.1"},
            )
            second = client.post(
                "/api/export/pdf",
                json={"data": sample_meeting()},
                headers={"X-Forwarded-For": "203.0.113.2"},
            )
        assert first.status_code == 200
        assert second.status_code == 429

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("203.0.113.9", "203.0.113.9"),
            (" 203.0.113.9 ", "203.0.113.9"),
            ("203.0.113.9:443", "203.0.113.9"),
            ("[2001:db8::1]:443", "2001:db8::1"),
            ("2001:db8::1", "2001:db8::1"),
            ('"203.0.113.5"', "203.0.113.5"),
            ("unknown", None),
            ("", None),
            ("[2001:db8::1", None),
        ],
    )
    def test_parse_forwarded_ip(self, raw: str, expected: str | None) -> None:
        assert _parse_forwarded_ip(raw) == expected


class TestBodySizeLimit:
    def test_oversized_body_rejected(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(max_request_bytes=2048))
        with TestClient(app) as client:
            response = client.post("/api/analyze", json={"notes": "x" * 5000})
        assert response.status_code == 413
        error = error_body(response)
        assert error["code"] == "payload_too_large"
        assert response.headers["x-request-id"]
        assert response.headers["x-content-type-options"] == "nosniff"

    def test_small_body_passes(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(max_request_bytes=2048))
        app.state.llm = StubLLM()
        with TestClient(app) as client:
            response = client.post("/api/analyze", json={"notes": "hello"})
        assert response.status_code == 200

    def test_oversized_chunked_body_without_content_length_is_rejected(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(max_request_bytes=2048))
        chunks = (b"x" * 1024 for _ in range(4))
        with TestClient(app) as client:
            response = client.post(
                "/api/analyze",
                content=chunks,
                headers={"Content-Type": "application/json"},
            )
        assert response.status_code == 413
        error = error_body(response)
        assert error["code"] == "payload_too_large"
        assert response.headers["x-request-id"]
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["connection"] == "close"

    def test_chunked_body_under_limit_is_processed(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(max_request_bytes=2048))
        app.state.llm = StubLLM()
        with TestClient(app) as client:
            response = client.post(
                "/api/analyze",
                content=(b'{"notes": "hello"}',),
                headers={"Content-Type": "application/json"},
            )
        assert response.status_code == 200


class TestCors:
    def test_preflight_and_simple_request(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(cors_origins="https://app.example.com"))
        with TestClient(app) as client:
            preflight = client.options(
                "/api/analyze",
                headers={
                    "Origin": "https://app.example.com",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
            assert preflight.status_code == 200
            assert preflight.headers["access-control-allow-origin"] == "https://app.example.com"
            assert preflight.headers["x-request-id"]

            simple = client.get("/api/health", headers={"Origin": "https://app.example.com"})
            assert simple.headers["access-control-allow-origin"] == "https://app.example.com"
            assert "access-control-allow-credentials" not in simple.headers
            # Split hosting (GitHub Pages -> Render): the frontend must be able to
            # read the request id, PDF filename and rate-limit delay cross-origin.
            exposed = {
                item.strip().lower()
                for item in simple.headers["access-control-expose-headers"].split(",")
            }
            assert {"x-request-id", "content-disposition", "retry-after"} <= exposed

    def test_disallowed_origin_gets_no_cors_headers(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(cors_origins="https://app.example.com"))
        with TestClient(app) as client:
            response = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
        assert "access-control-allow-origin" not in response.headers

    def test_no_cors_middleware_when_disabled(self, client: TestClient) -> None:
        response = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
        assert "access-control-allow-origin" not in response.headers

    def test_legacy_frontend_origin_is_supported(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(
            make_settings(cors_origins="", frontend_origin="https://legacy.example.com")
        )
        with TestClient(app) as client:
            response = client.get("/api/health", headers={"Origin": "https://legacy.example.com"})
        assert response.headers["access-control-allow-origin"] == "https://legacy.example.com"


class TestFrontendServing:
    @pytest.fixture
    def built_frontend(self, tmp_path: Any) -> Any:
        dist = tmp_path / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text(
            "<!doctype html><html><body><div id='root'></div>"
            "<script src='/assets/app.js'></script></body></html>",
            encoding="utf-8",
        )
        (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
        (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
        (tmp_path / "secret.txt").write_text("top-secret", encoding="utf-8")
        return dist

    def test_serves_index_and_assets(
        self, make_settings: Callable[..., Settings], built_frontend: Any
    ) -> None:
        app = create_app(make_settings(frontend_dist=str(built_frontend)))
        with TestClient(app) as client:
            index = client.get("/")
            assert index.status_code == 200
            assert index.headers["content-type"].startswith("text/html")
            assert index.headers["cache-control"] == "no-cache"
            assert "default-src 'self'" in index.headers["content-security-policy"]
            assert "frame-ancestors 'none'" in index.headers["content-security-policy"]
            assert "cdn.jsdelivr.net" not in index.headers["content-security-policy"]
            assert "<div id='root'>" in index.text

            asset = client.get("/assets/app.js")
            assert asset.status_code == 200
            assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
            assert "content-security-policy" not in asset.headers

            favicon = client.get("/favicon.svg")
            assert favicon.status_code == 200
            assert favicon.headers["cache-control"] == "public, max-age=3600"

    def test_spa_fallback_and_missing_assets(
        self, make_settings: Callable[..., Settings], built_frontend: Any
    ) -> None:
        app = create_app(make_settings(frontend_dist=str(built_frontend)))
        with TestClient(app) as client:
            spa = client.get("/meetings/42")
            assert spa.status_code == 200
            assert "<div id='root'>" in spa.text

            missing_asset = client.get("/assets/missing.js")
            assert missing_asset.status_code == 404
            assert error_body(missing_asset)["code"] == "not_found"

            missing_file = client.get("/missing.txt")
            assert missing_file.status_code == 404

            api_missing = client.get("/api/nope")
            assert api_missing.status_code == 404
            assert error_body(api_missing)["code"] == "not_found"

    def test_path_traversal_is_blocked(
        self, make_settings: Callable[..., Settings], built_frontend: Any
    ) -> None:
        app = create_app(make_settings(frontend_dist=str(built_frontend)))
        with TestClient(app) as client:
            for path in ["/..%2Fsecret.txt", "/assets/..%2F..%2Fsecret.txt", "/%2e%2e/secret.txt"]:
                response = client.get(path)
                assert "top-secret" not in response.text

    def test_ready_reports_frontend_built(
        self, make_settings: Callable[..., Settings], built_frontend: Any
    ) -> None:
        app = create_app(make_settings(frontend_dist=str(built_frontend)))
        with TestClient(app) as client:
            body = client.get("/api/ready").json()
        assert body["checks"]["frontend_built"] is True


class TestDocs:
    def test_docs_disabled_by_default_in_tests(self, client: TestClient) -> None:
        response = client.get("/api/docs")
        assert response.status_code == 404
        assert error_body(response)["code"] == "not_found"

    def test_docs_enabled(self, make_settings: Callable[..., Settings]) -> None:
        app = create_app(make_settings(enable_docs=True))
        with TestClient(app) as client:
            docs = client.get("/api/docs")
            assert docs.status_code == 200
            assert "text/html" in docs.headers["content-type"]
            docs_csp = docs.headers["content-security-policy"]
            # Swagger UI needs its CDN assets and inline bootstrap script.
            assert "default-src 'self'" in docs_csp
            assert "frame-ancestors 'none'" in docs_csp
            assert "https://cdn.jsdelivr.net" in docs_csp
            assert docs.headers["x-frame-options"] == "DENY"
            schema = client.get("/api/openapi.json")
            assert schema.status_code == 200
            assert "/api/analyze" in schema.json()["paths"]

    def test_docs_default_follows_environment(self, make_settings: Callable[..., Settings]) -> None:
        prod = create_app(make_settings(environment="production", enable_docs=None))
        with TestClient(prod) as client:
            assert client.get("/api/docs").status_code == 404
            assert client.get("/api/openapi.json").status_code == 404

        dev = create_app(make_settings(environment="development", enable_docs=None))
        with TestClient(dev) as client:
            assert client.get("/api/docs").status_code == 200
