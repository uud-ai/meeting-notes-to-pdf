from __future__ import annotations

import io
from collections.abc import Callable
from typing import Any
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient
from helpers import sample_meeting
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.schemas import MAX_NOTES_CHARS, MeetingNotes
from app.services.documents import extract_document
from app.services.pdf import render_meeting_pdf

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _wrap_docx_xml(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{WORD_NS}"><w:body>{body}</w:body></w:document>'
    )


def make_docx(paragraphs: list[str] | None = None, extra_body_xml: str = "") -> bytes:
    body = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{escape(paragraph)}</w:t></w:r></w:p>'
        for paragraph in (paragraphs or [])
    )
    return make_docx_from_xml(_wrap_docx_xml(body + extra_body_xml))


def make_docx_from_xml(document_xml: str, *, include_document: bool = True) -> bytes:
    buf = io.BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        if include_document:
            archive.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def blank_pdf() -> bytes:
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    pdf.showPage()
    pdf.save()
    return buf.getvalue()


def encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def error_body(response: Any) -> dict[str, Any]:
    body = response.json()
    assert set(body.keys()) == {"error"}
    error = body["error"]
    assert isinstance(error["code"], str) and error["code"]
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["request_id"], str) and error["request_id"]
    return error


class TestExtractDocumentService:
    def test_docx_paragraphs_cyrillic_and_table(self) -> None:
        table = (
            "<w:tbl><w:tr>"
            "<w:tc><w:p><w:r><w:t>Задача</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>Мария</w:t></w:r></w:p></w:tc>"
            "</w:tr></w:tbl>"
        )
        data = make_docx(
            ["Встреча команды продукта", "", "Решили выпустить бету 25 декабря."],
            extra_body_xml=table,
        )
        result = extract_document("notes.docx", data)
        assert result.truncated is False
        assert "Встреча команды продукта" in result.text
        assert "Решили выпустить бету 25 декабря." in result.text
        assert "Задача" in result.text and "Мария" in result.text
        assert "\n\n\n" not in result.text

    def test_docx_runs_tabs_and_line_breaks(self) -> None:
        body = (
            "<w:p><w:r><w:t>Первая</w:t><w:tab/><w:t>часть</w:t>"
            "<w:br/><w:t>Вторая</w:t></w:r></w:p>"
        )
        result = extract_document("runs.docx", make_docx_from_xml(_wrap_docx_xml(body)))
        assert result.text == "Первая\tчасть\nВторая"

    def test_docx_text_is_truncated_to_notes_limit(self) -> None:
        long_paragraph = "а" * (MAX_NOTES_CHARS + 500)
        result = extract_document("long.docx", make_docx([long_paragraph]))
        assert result.truncated is True
        assert len(result.text) == MAX_NOTES_CHARS

    def test_docx_rejects_doctype_and_entities(self) -> None:
        xml = (
            '<?xml version="1.0"?>'
            '<!DOCTYPE foo [<!ENTITY xxe "boom">]>'
            f'<w:document xmlns:w="{WORD_NS}"><w:body>'
            "<w:p><w:r><w:t>&xxe;</w:t></w:r></w:p>"
            "</w:body></w:document>"
        )
        with pytest.raises(AppError) as exc:
            extract_document("evil.docx", make_docx_from_xml(xml))
        assert exc.value.code == "document_invalid"
        assert exc.value.status_code == 422

    def test_docx_missing_document_xml_is_invalid(self) -> None:
        data = make_docx_from_xml("", include_document=False)
        with pytest.raises(AppError) as exc:
            extract_document("missing.docx", data)
        assert exc.value.code == "document_invalid"

    def test_docx_invalid_zip_is_invalid(self) -> None:
        with pytest.raises(AppError) as exc:
            extract_document("broken.docx", b"not a zip archive")
        assert exc.value.code == "document_invalid"

    def test_docx_legacy_ole_container_is_rejected(self) -> None:
        data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64
        with pytest.raises(AppError) as exc:
            extract_document("legacy.docx", data)
        assert exc.value.code == "document_encrypted"

    def test_pdf_extracts_cyrillic_text(self) -> None:
        pdf = render_meeting_pdf(MeetingNotes.model_validate(sample_meeting()))
        result = extract_document("notes.pdf", pdf)
        assert result.truncated is False
        assert "Запуск пилота мобильного приложения" in result.text
        assert "Бэкенд почти готов" in result.text
        assert "Подключить оплату" in result.text

    def test_pdf_encrypted_is_rejected(self) -> None:
        with pytest.raises(AppError) as exc:
            extract_document("secret.pdf", encrypted_pdf())
        assert exc.value.code == "document_encrypted"
        assert exc.value.status_code == 422

    def test_pdf_without_text_layer_is_rejected(self) -> None:
        with pytest.raises(AppError) as exc:
            extract_document("scan.pdf", blank_pdf())
        assert exc.value.code == "document_no_text"
        assert exc.value.status_code == 422

    def test_invalid_pdf_is_rejected(self) -> None:
        with pytest.raises(AppError) as exc:
            extract_document("broken.pdf", b"not a pdf at all")
        assert exc.value.code == "document_invalid"

    def test_unsupported_extension_is_rejected(self) -> None:
        with pytest.raises(AppError) as exc:
            extract_document("old.doc", b"data")
        assert exc.value.code == "unsupported_file_type"
        assert exc.value.status_code == 415

    def test_empty_document_is_rejected(self) -> None:
        with pytest.raises(AppError) as exc:
            extract_document("empty.docx", make_docx([]))
        assert exc.value.code == "document_no_text"


class TestExtractEndpoint:
    def test_extract_docx(self, client: TestClient) -> None:
        data = make_docx(["Встреча команды", "Решили запустить пилот 25 мая."])
        response = client.post(
            "/api/extract",
            files={"file": ("notes.docx", data, DOCX_MIME)},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["data"]["truncated"] is False
        assert "Встреча команды" in body["data"]["text"]
        assert "Решили запустить пилот 25 мая." in body["data"]["text"]
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-request-id"]

    def test_extract_pdf(self, client: TestClient) -> None:
        pdf = render_meeting_pdf(MeetingNotes.model_validate(sample_meeting()))
        response = client.post(
            "/api/extract",
            files={"file": ("notes.pdf", pdf, "application/pdf")},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["data"]["truncated"] is False
        assert "Запуск пилота мобильного приложения" in body["data"]["text"]
        assert "Подключить оплату" in body["data"]["text"]

    def test_missing_file_returns_validation_error(self, client: TestClient) -> None:
        response = client.post("/api/extract")
        assert response.status_code == 422
        assert error_body(response)["code"] == "validation_error"

    def test_unsupported_extension(self, client: TestClient) -> None:
        response = client.post(
            "/api/extract",
            files={"file": ("notes.doc", b"legacy binary", "application/msword")},
        )
        assert response.status_code == 415
        assert error_body(response)["code"] == "unsupported_file_type"

    def test_oversized_document_is_rejected(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(max_document_bytes=1024))
        with TestClient(app) as client:
            response = client.post(
                "/api/extract",
                files={"file": ("big.pdf", b"%PDF-" + b"x" * 2048, "application/pdf")},
            )
        assert response.status_code == 413
        assert error_body(response)["code"] == "file_too_large"

    def test_invalid_document_is_rejected(self, client: TestClient) -> None:
        response = client.post(
            "/api/extract",
            files={"file": ("broken.docx", b"not a zip", DOCX_MIME)},
        )
        assert response.status_code == 422
        assert error_body(response)["code"] == "document_invalid"

    def test_password_protected_pdf_is_rejected(self, client: TestClient) -> None:
        response = client.post(
            "/api/extract",
            files={"file": ("secret.pdf", encrypted_pdf(), "application/pdf")},
        )
        assert response.status_code == 422
        assert error_body(response)["code"] == "document_encrypted"

    def test_scanned_pdf_is_rejected(self, client: TestClient) -> None:
        response = client.post(
            "/api/extract",
            files={"file": ("scan.pdf", blank_pdf(), "application/pdf")},
        )
        assert response.status_code == 422
        assert error_body(response)["code"] == "document_no_text"

    def test_extract_rate_limit(
        self, make_settings: Callable[..., Settings]
    ) -> None:
        app = create_app(make_settings(rate_limit_extract_per_minute=1))
        data = make_docx(["Заметки"])
        with TestClient(app) as client:
            first = client.post(
                "/api/extract",
                files={"file": ("notes.docx", data, DOCX_MIME)},
            )
            second = client.post(
                "/api/extract",
                files={"file": ("notes.docx", data, DOCX_MIME)},
            )
        assert first.status_code == 200
        assert second.status_code == 429
        assert int(second.headers["retry-after"]) >= 1
        assert error_body(second)["code"] == "rate_limited"

    def test_extraction_failure_is_safe(
        self, app: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def failing_extract(filename: str, data: bytes) -> Any:
            raise RuntimeError("kaboom secret details")

        monkeypatch.setattr("app.main.extract_document_text", failing_extract)
        with TestClient(app) as client:
            response = client.post(
                "/api/extract",
                files={"file": ("notes.docx", make_docx(["Заметки"]), DOCX_MIME)},
            )
        assert response.status_code == 500
        error = error_body(response)
        assert error["code"] == "extract_error"
        assert "kaboom" not in response.text
        assert "secret" not in response.text
