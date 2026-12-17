from __future__ import annotations

import pytest
from helpers import sample_meeting
from pydantic import ValidationError

from app.schemas import (
    MAX_NOTES_CHARS,
    ActionItem,
    AnalyzeRequest,
    MeetingNotes,
    normalize_language,
    normalize_status,
)


class TestAnalyzeRequest:
    def test_strips_notes_and_normalizes_language(self) -> None:
        req = AnalyzeRequest(notes="  hello world  ", language="ru-RU", tone="  friendly  ")
        assert req.notes == "hello world"
        assert req.language == "ru"
        assert req.tone == "friendly"

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("ru", "ru"),
            ("RU", "ru"),
            ("ru-RU", "ru"),
            ("en", "en"),
            ("en-US", "en"),
            ("de", "en"),
            ("", "en"),
        ],
    )
    def test_language_normalization(self, raw: str, expected: str) -> None:
        assert normalize_language(raw) == expected
        assert AnalyzeRequest(notes="x", language=raw).language == expected

    def test_blank_tone_falls_back_to_default(self) -> None:
        assert AnalyzeRequest(notes="x", tone="   ").tone == "professional"

    def test_missing_tone_uses_default(self) -> None:
        assert AnalyzeRequest(notes="x").tone == "professional"

    @pytest.mark.parametrize("notes", ["", "   ", "\n\t  \n"])
    def test_blank_notes_rejected(self, notes: str) -> None:
        with pytest.raises(ValidationError):
            AnalyzeRequest(notes=notes)

    def test_too_long_notes_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AnalyzeRequest(notes="a" * (MAX_NOTES_CHARS + 1))

    def test_max_length_notes_accepted(self) -> None:
        req = AnalyzeRequest(notes="a" * MAX_NOTES_CHARS)
        assert len(req.notes) == MAX_NOTES_CHARS

    def test_control_characters_removed_from_notes(self) -> None:
        req = AnalyzeRequest(notes="line1\x00line2\r\nline3\x07")
        assert req.notes == "line1line2\nline3"

    def test_extra_fields_ignored(self) -> None:
        req = AnalyzeRequest(notes="x", unexpected="value")
        assert not hasattr(req, "unexpected")


class TestStatusNormalization:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Open", "Open"),
            ("open", "Open"),
            ("in_progress", "In progress"),
            ("In Progress", "In progress"),
            ("в работе", "In progress"),
            ("DONE", "Done"),
            ("completed", "Done"),
            ("выполнено", "Done"),
            ("что-то неизвестное", "Open"),
            (None, "Open"),
        ],
    )
    def test_status_variants(self, raw: object, expected: str) -> None:
        assert normalize_status(raw) == expected

    def test_action_item_status_is_normalized(self) -> None:
        assert ActionItem(task="Do", status="in-progress").status == "In progress"
        assert ActionItem(task="Do", status="closed").status == "Done"
        assert ActionItem(task="Do").status == "Open"


class TestMeetingNotes:
    def test_defaults(self) -> None:
        meeting = MeetingNotes()
        assert meeting.language == "ru"
        assert meeting.title == "Meeting Notes"
        assert meeting.participants == []
        assert meeting.topics == []
        assert meeting.action_items == []

    def test_accepts_full_payload(self) -> None:
        meeting = MeetingNotes.model_validate(sample_meeting(language="en"))
        assert meeting.language == "en"
        assert len(meeting.action_items) == 2
        assert meeting.action_items[1].status == "Done"

    def test_strings_are_cleaned(self) -> None:
        meeting = MeetingNotes.model_validate(
            {
                "title": "  My\x00   meeting\nnotes  ",
                "participants": ["  Anna \t Smith "],
                "topics": [{"title": " Topic\none ", "notes": " line 1 \r\n line 2\x01 "}],
                "summary": ["  bullet   one  "],
            }
        )
        assert meeting.title == "My meeting notes"
        assert meeting.participants == ["Anna Smith"]
        assert meeting.topics[0].title == "Topic one"
        assert meeting.topics[0].notes == "line 1\n line 2"
        assert meeting.summary == ["bullet one"]

    def test_language_must_be_ru_or_en(self) -> None:
        with pytest.raises(ValidationError):
            MeetingNotes.model_validate({"language": "de"})

    def test_action_item_limits(self) -> None:
        with pytest.raises(ValidationError):
            ActionItem(task="x" * 1001)
        with pytest.raises(ValidationError):
            ActionItem(owner="x" * 161)

    def test_list_limits(self) -> None:
        with pytest.raises(ValidationError):
            MeetingNotes(summary=["item"] * 31)
        with pytest.raises(ValidationError):
            MeetingNotes(action_items=[{"task": "task"}] * 101)
        with pytest.raises(ValidationError):
            MeetingNotes(participants=["p"] * 101)

    def test_extra_fields_are_ignored(self) -> None:
        meeting = MeetingNotes.model_validate({"title": "T", "unexpected": 123})
        assert meeting.title == "T"
        assert not hasattr(meeting, "unexpected")
