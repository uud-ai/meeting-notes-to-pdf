from __future__ import annotations

import io
import re
from datetime import datetime

import pytest
from helpers import sample_meeting
from pypdf import PdfReader

from app.schemas import MeetingNotes
from app.services.pdf import make_filename, render_meeting_pdf


def pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def pdf_pages(pdf_bytes: bytes) -> list[str]:
    return [page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_bytes)).pages]


class TestRenderMeetingPdf:
    def test_basic_russian_document(self) -> None:
        meeting = MeetingNotes.model_validate(sample_meeting())
        result = render_meeting_pdf(meeting)
        assert result.startswith(b"%PDF-")
        assert len(result) > 5_000

        reader = PdfReader(io.BytesIO(result))
        assert len(reader.pages) == 1
        assert reader.metadata.title == "Запуск пилота мобильного приложения"
        assert reader.metadata.author == "Meeting Notes to PDF"

        text = pdf_text(result)
        assert "Запуск пилота мобильного приложения" in text
        assert "ПРОТОКОЛ ВСТРЕЧИ" in text
        assert "Дата" in text and "2026-05-14" in text
        assert "45 минут" in text
        assert "Анна (продукт), Илья (разработка), Мария (дизайн)" in text
        assert "Краткое резюме" in text
        assert "Бэкенд почти готов" in text
        assert "Обсуждённые темы" in text
        assert "Готовность MVP" in text
        assert "Осталось подключить оплату" in text
        assert "Принятые решения" in text
        assert "Запустить пилот 25 мая" in text
        assert "Задачи и следующие шаги" in text
        assert "Подключить оплату" in text
        assert "В работе" in text
        assert "Готово" in text
        assert "Риски и открытые вопросы" in text
        assert "Задержка интеграции оплаты" in text
        assert "Стр. 1 из 1" in text
        assert "Сгенерировано" in text

    def test_english_localization(self) -> None:
        meeting = MeetingNotes.model_validate(sample_meeting(language="en", title="Pilot launch"))
        result = render_meeting_pdf(meeting)
        text = pdf_text(result)
        assert "MEETING NOTES" in text
        assert "Summary" in text
        assert "Topics discussed" in text
        assert "Decisions" in text
        assert "Action items & next steps" in text
        assert "Risks & open questions" in text
        assert "Page 1 of 1" in text
        assert "Generated" in text
        assert "Краткое резюме" not in text
        assert "Стр. 1 из 1" not in text

    def test_english_default_status_labels(self) -> None:
        meeting = MeetingNotes.model_validate(
            {
                "language": "en",
                "title": "Sync",
                "action_items": [
                    {"task": "A", "status": "Open"},
                    {"task": "B", "status": "In progress"},
                    {"task": "C", "status": "Done"},
                ],
            }
        )
        text = pdf_text(render_meeting_pdf(meeting))
        assert "Open" in text and "In progress" in text and "Done" in text
        assert "Открыта" not in text

    def test_empty_meeting_renders_placeholders(self) -> None:
        meeting = MeetingNotes(title="")
        result = render_meeting_pdf(meeting)
        text = pdf_text(result)
        assert "Заметки встречи" in text
        assert "Нет данных." in text
        assert "Решения не зафиксированы." in text
        assert "Задачи не зафиксированы." in text
        assert "—" in text

    def test_user_markup_is_escaped_and_rendered_literally(self) -> None:
        meeting = MeetingNotes.model_validate(
            sample_meeting(
                title="Sync <b>bold</b> & \"quoted\"",
                summary=["Use <img src=x onerror=alert(1)> & </para> safely"],
                topics=[{"title": "<i>Topic</i>", "notes": "Line <br/> with &amp; entities"}],
                action_items=[{"task": "<b>Ship</b> it", "owner": "A & B", "status": "Open"}],
            )
        )
        result = render_meeting_pdf(meeting)
        text = pdf_text(result)
        assert 'Sync <b>bold</b> & "quoted"' in text
        assert "<img src=x onerror=alert(1)> & </para> safely" in text
        assert "<i>Topic</i>" in text
        assert "A & B" in text

    def test_unknown_status_falls_back_to_open(self) -> None:
        meeting = MeetingNotes.model_validate(
            {"title": "T", "action_items": [{"task": "Task", "status": "weird"}]}
        )
        text = pdf_text(render_meeting_pdf(meeting))
        assert "Открыта" in text

    def test_long_topic_splits_across_pages(self) -> None:
        meeting = MeetingNotes.model_validate(
            {
                "language": "en",
                "title": "Long topic",
                "topics": [{"title": "Big topic", "notes": ("Detailed discussion sentence. " * 220)[:6000]}],
            }
        )
        result = render_meeting_pdf(meeting)
        pages = pdf_pages(result)
        assert len(pages) >= 2
        assert "Big topic" in pages[0]
        assert "Page 2 of" in pages[1]

    def test_large_document_is_bounded_and_paginated(self) -> None:
        meeting = MeetingNotes.model_validate(
            {
                "language": "ru",
                "title": "Большая встреча",
                "participants": [f"Участник {i}" for i in range(100)],
                "summary": [f"Пункт резюме {i}" for i in range(30)],
                "topics": [{"title": f"Тема {i}", "notes": "Заметка по теме. " * 20} for i in range(50)],
                "decisions": [f"Решение {i}" for i in range(50)],
                "action_items": [
                    {"owner": "Иван", "task": f"Задача {i}", "due_date": "2026-06-01", "status": "Open"}
                    for i in range(100)
                ],
                "risks_open_questions": [f"Риск {i}" for i in range(50)],
            }
        )
        result = render_meeting_pdf(meeting)
        pages = pdf_pages(result)
        assert len(pages) > 5
        assert len(result) < 1_500_000
        last = pages[-1]
        assert f"из {len(pages)}" in last
        assert "Задача 99" in pdf_text(result)

    def test_pdf_metadata_subject_matches_language(self) -> None:
        ru = PdfReader(io.BytesIO(render_meeting_pdf(MeetingNotes())))
        en = PdfReader(io.BytesIO(render_meeting_pdf(MeetingNotes(language="en"))))
        assert ru.metadata.subject == "Протокол встречи"
        assert en.metadata.subject == "Meeting notes"


class TestMakeFilename:
    @pytest.mark.parametrize(
        ("date_value", "expected"),
        [
            ("2026-05-14", "meeting-notes_2026-05-14.pdf"),
            ("2026-05-14T10:00:00", "meeting-notes_2026-05-14.pdf"),
            ("14.05.2026", "meeting-notes_2026-05-14.pdf"),
            ("14.05.2026 10:00", "meeting-notes_2026-05-14.pdf"),
        ],
    )
    def test_parses_common_date_formats(self, date_value: str, expected: str) -> None:
        assert make_filename(MeetingNotes(date=date_value)) == expected

    @pytest.mark.parametrize("date_value", ["14 мая 2026", "next Friday", "2026-13-40", "x'; DROP TABLE", ""])
    def test_falls_back_to_today_for_unparseable_dates(self, date_value: str) -> None:
        filename = make_filename(MeetingNotes(date=date_value))
        today = datetime.now().strftime("%Y-%m-%d")
        assert filename == f"meeting-notes_{today}.pdf"

    def test_filename_is_always_ascii_and_header_safe(self) -> None:
        for date_value in ["14 мая 2026", "2026-05-14", "14.05.2026", "日本語", "a\r\nX-Injected: 1"]:
            filename = make_filename(MeetingNotes(date=date_value))
            assert re.fullmatch(r"meeting-notes_[0-9]{4}-[0-9]{2}-[0-9]{2}\.pdf", filename)
            filename.encode("ascii")
