from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator

MAX_NOTES_CHARS = 60_000

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE_RE = re.compile(r"\s+")

_NOTE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

OPEN_STATUS = "Open"
IN_PROGRESS_STATUS = "In progress"
DONE_STATUS = "Done"
ACTION_STATUSES = (OPEN_STATUS, IN_PROGRESS_STATUS, DONE_STATUS)

_DONE_VARIANTS = {
    "done",
    "complete",
    "completed",
    "closed",
    "resolved",
    "finished",
    "выполнено",
    "готово",
    "сделано",
    "завершено",
    "закрыто",
}
_IN_PROGRESS_VARIANTS = {
    "in progress",
    "inprogress",
    "progress",
    "doing",
    "wip",
    "started",
    "in work",
    "в работе",
    "в процессе",
    "выполняется",
}


def normalize_language(value: Any) -> str:
    text = str(value or "").strip().lower()
    return "ru" if text.startswith("ru") else "en"


def normalize_status(value: Any) -> str:
    key = _WHITESPACE_RE.sub(" ", str(value or "").strip().lower().replace("_", " ").replace("-", " "))
    if key in _DONE_VARIANTS:
        return DONE_STATUS
    if key in _IN_PROGRESS_VARIANTS:
        return IN_PROGRESS_STATUS
    return OPEN_STATUS


def _clean_line(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", _CONTROL_RE.sub("", value)).strip()


def _clean_block(value: str) -> str:
    text = _CONTROL_RE.sub("", value).replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


def _clean_status(value: str) -> str:
    return normalize_status(_clean_line(value))


TitleStr = Annotated[str, StringConstraints(max_length=300), AfterValidator(_clean_line)]
DateStr = Annotated[str, StringConstraints(max_length=120), AfterValidator(_clean_line)]
DurationStr = Annotated[str, StringConstraints(max_length=120), AfterValidator(_clean_line)]
ParticipantStr = Annotated[str, StringConstraints(max_length=120), AfterValidator(_clean_line)]
BulletStr = Annotated[str, StringConstraints(max_length=2000), AfterValidator(_clean_line)]
NoteStr = Annotated[str, StringConstraints(max_length=6000), AfterValidator(_clean_block)]
TopicTitleStr = Annotated[str, StringConstraints(max_length=200), AfterValidator(_clean_line)]
OwnerStr = Annotated[str, StringConstraints(max_length=160), AfterValidator(_clean_line)]
TaskStr = Annotated[str, StringConstraints(max_length=1000), AfterValidator(_clean_line)]
DueStr = Annotated[str, StringConstraints(max_length=120), AfterValidator(_clean_line)]
StatusStr = Annotated[str, StringConstraints(max_length=40), AfterValidator(_clean_status)]
ToneStr = Annotated[str, StringConstraints(max_length=60), AfterValidator(_clean_line)]
LanguageCode = Literal["ru", "en"]


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    owner: OwnerStr = Field(default="", description="Person responsible")
    task: TaskStr = Field(default="", description="What needs to be done")
    due_date: DueStr = Field(default="", description="Due date if mentioned")
    status: StatusStr = Field(default=OPEN_STATUS, description="Open / In progress / Done")


class Topic(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: TopicTitleStr = Field(default="")
    notes: NoteStr = Field(default="")


class MeetingNotes(BaseModel):
    model_config = ConfigDict(extra="ignore")

    language: LanguageCode = Field(default="ru", description="Document language for PDF labels")
    title: TitleStr = Field(default="Meeting Notes")
    date: DateStr = Field(default="")
    duration: DurationStr = Field(default="")
    participants: list[ParticipantStr] = Field(default_factory=list, max_length=100)
    summary: list[BulletStr] = Field(default_factory=list, max_length=30)
    topics: list[Topic] = Field(default_factory=list, max_length=50)
    decisions: list[BulletStr] = Field(default_factory=list, max_length=50)
    action_items: list[ActionItem] = Field(default_factory=list, max_length=100)
    risks_open_questions: list[BulletStr] = Field(default_factory=list, max_length=50)


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    notes: str = Field(..., max_length=MAX_NOTES_CHARS, description="Raw meeting notes")
    language: LanguageCode = Field(default="ru", description="Output language: ru or en")
    tone: ToneStr = Field(default="professional", description="Tone hint for the summary")

    @field_validator("notes")
    @classmethod
    def _validate_notes(cls, value: str) -> str:
        cleaned = _NOTE_RE.sub("", value).replace("\r\n", "\n").replace("\r", "\n").strip()
        if not cleaned:
            raise ValueError("Notes must not be empty.")
        return cleaned

    @field_validator("language", mode="before")
    @classmethod
    def _validate_language(cls, value: Any) -> str:
        return normalize_language(value)

    @field_validator("tone")
    @classmethod
    def _validate_tone(cls, value: str) -> str:
        return value or "professional"


class AnalyzeResponse(BaseModel):
    data: MeetingNotes


class ExtractData(BaseModel):
    text: str = Field(max_length=MAX_NOTES_CHARS, description="Plain text extracted from the document")
    truncated: bool = Field(
        default=False, description="True when the document text was truncated to the notes limit"
    )


class ExtractResponse(BaseModel):
    data: ExtractData


class ExportRequest(BaseModel):
    data: MeetingNotes
