from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class ActionItem(BaseModel):
    owner: str = Field(default="", description="Person responsible")
    task: str = Field(default="", description="What needs to be done")
    due_date: str = Field(default="", description="Due date if mentioned")
    status: str = Field(default="Open", description="Open / In progress / Done")


class Topic(BaseModel):
    title: str = Field(default="")
    notes: str = Field(default="")


class MeetingNotes(BaseModel):
    title: str = Field(default="Meeting Notes")
    date: str = Field(default="")
    duration: str = Field(default="")
    participants: List[str] = Field(default_factory=list)
    summary: List[str] = Field(default_factory=list)
    topics: List[Topic] = Field(default_factory=list)
    decisions: List[str] = Field(default_factory=list)
    action_items: List[ActionItem] = Field(default_factory=list)
    risks_open_questions: List[str] = Field(default_factory=list)


class AnalyzeRequest(BaseModel):
    notes: str = Field(..., min_length=1, max_length=60000, description="Raw meeting notes")
    language: str = Field(default="ru", description="Output language: ru or en")
    tone: str = Field(default="professional", description="Tone hint for the summary")


class AnalyzeResponse(BaseModel):
    data: MeetingNotes


class ExportRequest(BaseModel):
    data: MeetingNotes
