from __future__ import annotations

import json

import pytest
from helpers import ai_payload

from app.services.llm import _extract_json, normalize_meeting


class TestExtractJson:
    def test_plain_json(self) -> None:
        assert _extract_json('{"a": 1}') == {"a": 1}

    def test_json_in_code_fence(self) -> None:
        text = '```json\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_json_in_code_fence_without_language(self) -> None:
        assert _extract_json('```\n{"a": 1}\n```') == {"a": 1}

    def test_json_surrounded_by_commentary(self) -> None:
        text = 'Here is the result:\n{"a": 1, "b": {"c": 2}}\nHope this helps!'
        assert _extract_json(text) == {"a": 1, "b": {"c": 2}}

    @pytest.mark.parametrize("text", ["", "   ", "not json at all", "[1, 2, 3]", '"just a string"'])
    def test_invalid_or_non_object_json(self, text: str) -> None:
        with pytest.raises((ValueError, json.JSONDecodeError)):
            _extract_json(text)

    def test_unclosed_json_raises(self) -> None:
        with pytest.raises((ValueError, json.JSONDecodeError)):
            _extract_json('{"a": 1')

    def test_json_with_braces_in_surrounding_commentary(self) -> None:
        text = 'Use {braces} carefully: {"a": {"b": 1}} thanks'
        assert _extract_json(text) == {"a": {"b": 1}}

    def test_first_valid_json_object_is_returned(self) -> None:
        assert _extract_json('{"a": 1} {"b": 2}') == {"a": 1}
        assert _extract_json('note {not valid json} then {"ok": true}') == {"ok": True}


class TestNormalizeMeeting:
    def test_full_payload(self) -> None:
        meeting = normalize_meeting(ai_payload(), "en")
        assert meeting.language == "en"
        assert meeting.title == "Pilot launch"
        assert meeting.participants == ["Anna (Product)", "Ilya (Engineering)", "Maria (Design)"]
        assert len(meeting.topics) == 2
        assert meeting.action_items[0].status == "In progress"
        assert meeting.action_items[1].status == "Open"

    def test_language_controls_default_title(self) -> None:
        assert normalize_meeting({"title": ""}, "ru").title == "Заметки встречи"
        assert normalize_meeting({"title": ""}, "en").title == "Meeting Notes"
        assert normalize_meeting({}, "ru").language == "ru"

    def test_string_lists_are_split_by_lines_and_bullets(self) -> None:
        meeting = normalize_meeting(
            {
                "summary": "• First point\n- Second point\n\n3. Third point",
                "decisions": "Decision A; Decision B",
                "risks_open_questions": "Risk one\nRisk one",
            },
            "en",
        )
        assert meeting.summary == ["First point", "Second point", "Third point"]
        assert meeting.decisions == ["Decision A; Decision B"]
        assert meeting.risks_open_questions == ["Risk one"]

    def test_bullet_prefixes_are_stripped_from_list_items(self) -> None:
        meeting = normalize_meeting(
            {"summary": ["- First", "* Second", "1. Third", "Plain"], "decisions": ["• Yes"]},
            "en",
        )
        assert meeting.summary == ["First", "Second", "Third", "Plain"]
        assert meeting.decisions == ["Yes"]

    def test_deduplicates_case_insensitively(self) -> None:
        meeting = normalize_meeting(
            {
                "participants": ["Anna", "anna", " ANNA ", "Ilya"],
                "summary": ["Same", "same", "Other"],
            },
            "en",
        )
        assert meeting.participants == ["Anna", "Ilya"]
        assert meeting.summary == ["Same", "Other"]

    def test_aliases_and_loose_shapes(self) -> None:
        meeting = normalize_meeting(
            {
                "meeting_title": "Sync",
                "attendees": "Anna, Ilya; Maria",
                "agenda": [{"name": "Roadmap", "details": ["Q3 launch", "Hiring"]}, "Standalone topic"],
                "actions": [
                    {"action": "Ship it", "assignee": "Ilya", "deadline": "Friday", "status": "done"},
                    "Plain text action",
                    {"owner": "Nobody", "task": "  "},
                ],
                "risks": [{"question": "Capacity?"}, ("Risk", "Impact")],
                "decisions": [42, None, True, {"text": "Go live"}],
            },
            "en",
        )
        assert meeting.title == "Sync"
        assert meeting.participants == ["Anna", "Ilya", "Maria"]
        assert meeting.topics[0].title == "Roadmap"
        assert meeting.topics[0].notes == "Q3 launch\nHiring"
        assert meeting.topics[1].title == ""
        assert meeting.topics[1].notes == "Standalone topic"
        assert meeting.action_items[0].owner == "Ilya"
        assert meeting.action_items[0].due_date == "Friday"
        assert meeting.action_items[0].status == "Done"
        assert meeting.action_items[1].task == "Plain text action"
        assert len(meeting.action_items) == 2
        assert meeting.risks_open_questions[0] == "Capacity?"
        assert meeting.decisions == ["42", "Go live"]

    def test_topics_as_plain_string(self) -> None:
        meeting = normalize_meeting({"topics": "Topic notes in one blob"}, "en")
        assert len(meeting.topics) == 1
        assert meeting.topics[0].title == ""
        assert meeting.topics[0].notes == "Topic notes in one blob"

    def test_none_and_invalid_values_do_not_break(self) -> None:
        meeting = normalize_meeting(
            {
                "title": None,
                "date": None,
                "duration": ["bad"],
                "participants": None,
                "summary": None,
                "topics": [None, {}, {"title": 123, "notes": None}],
                "decisions": None,
                "action_items": [None, {}, ""],
                "risks_open_questions": None,
            },
            "ru",
        )
        assert meeting.title == "Заметки встречи"
        assert meeting.date == ""
        assert meeting.duration == ""
        assert meeting.participants == []
        assert meeting.summary == []
        assert len(meeting.topics) == 1
        assert meeting.topics[0].title == "123"
        assert meeting.topics[0].notes == ""
        assert meeting.decisions == []
        assert meeting.action_items == []
        assert meeting.risks_open_questions == []

    def test_respects_item_limits_and_lengths(self) -> None:
        payload = {
            "title": "T" * 1000,
            "participants": [f"Person {i}" for i in range(150)],
            "summary": [f"Point {i}" for i in range(60)],
            "topics": [{"title": f"Topic {i}", "notes": "note"} for i in range(80)],
            "decisions": [f"Decision {i}" for i in range(80)],
            "action_items": [{"task": f"Task {i}", "owner": "O" * 500} for i in range(150)],
            "risks_open_questions": [f"Risk {i}" for i in range(80)],
        }
        meeting = normalize_meeting(payload, "en")
        assert len(meeting.title) == 300
        assert len(meeting.participants) == 100
        assert len(meeting.summary) == 30
        assert len(meeting.topics) == 50
        assert len(meeting.decisions) == 50
        assert len(meeting.action_items) == 100
        assert len(meeting.action_items[0].owner) == 160
        assert len(meeting.risks_open_questions) == 50

    def test_long_texts_are_truncated_to_schema_limits(self) -> None:
        meeting = normalize_meeting(
            {
                "topics": [{"title": "x" * 500, "notes": "y" * 9000}],
                "summary": ["s" * 3000],
                "action_items": [{"task": "t" * 2000}],
            },
            "en",
        )
        assert len(meeting.topics[0].title) == 200
        assert len(meeting.topics[0].notes) == 6000
        assert len(meeting.summary[0]) == 2000
        assert len(meeting.action_items[0].task) == 1000

    def test_rejects_non_dict(self) -> None:
        with pytest.raises(ValueError):
            normalize_meeting(["not", "a", "dict"], "en")  # type: ignore[arg-type]
