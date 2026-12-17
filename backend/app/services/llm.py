from __future__ import annotations

import json
import os
from typing import Any

from openai import OpenAI

from app.schemas import MeetingNotes

SYSTEM_PROMPT = """You are an assistant that transforms raw meeting notes into a well-structured meeting record.
Return ONLY valid JSON (no markdown, no commentary) that matches this schema exactly:
{
  "title": "string",
  "date": "string (ISO or human-readable if present, else empty)",
  "duration": "string",
  "participants": ["string"],
  "summary": ["string", "... (3-6 concise bullet points)"],
  "topics": [{"title": "string", "notes": "string"}],
  "decisions": ["string"],
  "action_items": [{"owner": "string", "task": "string", "due_date": "string", "status": "Open"}],
  "risks_open_questions": ["string"]
}

Rules:
- Extract facts from the notes; do not invent people, dates, or tasks.
- If a field is unknown, use an empty string or empty array.
- Prefer short, clear phrasing. Keep action items actionable.
- "owner" should be a person/team name if mentioned, otherwise empty string.
- "due_date" should be the date/deadline if mentioned, otherwise empty string.
- The "summary" must contain 3-6 items.
- Write the content in the requested output language.
"""


def _get_client() -> OpenAI:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Create backend/.env from .env.example and set your key."
        )
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    return OpenAI(api_key=api_key, base_url=base_url)


def _build_user_prompt(notes: str, language: str, tone: str) -> str:
    lang_label = "Russian" if language.lower().startswith("ru") else "English"
    return (
        f"Output language: {lang_label}.\n"
        f"Tone: {tone}.\n\n"
        f"Raw meeting notes:\n"
        f"-----\n{notes}\n-----\n\n"
        f"Return only the JSON object."
    )


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    # Strip common markdown fences if the model adds them despite instructions
    if text.startswith("```"):
        lines = text.splitlines()
        # drop first line (``` or ```json) and last line if ```
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()
        else:
            text = "\n".join(lines[1:]).strip()
    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Fallback: find the outermost JSON object
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start : end + 1])
    raise ValueError("Model response did not contain valid JSON.")


def _call_model(client: OpenAI, model: str, notes: str, language: str, tone: str, retry_hint: str = "") -> str:
    user_prompt = _build_user_prompt(notes, language, tone)
    if retry_hint:
        user_prompt = user_prompt + "\n\n" + retry_hint
    response = client.chat.completions.create(
        model=model,
        temperature=0.2,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )
    content = response.choices[0].message.content or ""
    return content


def analyze_notes(notes: str, language: str = "ru", tone: str = "professional") -> MeetingNotes:
    client = _get_client()
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

    raw = _call_model(client, model, notes, language, tone)
    try:
        data = _extract_json(raw)
    except Exception:
        # One retry with explicit correction hint
        raw = _call_model(
            client,
            model,
            notes,
            language,
            tone,
            retry_hint="IMPORTANT: Your previous response was not valid JSON. Return ONLY a valid JSON object matching the schema. No markdown fences, no comments.",
        )
        data = _extract_json(raw)

    # Normalize missing keys defensively before validation
    if isinstance(data, dict):
        data.setdefault("title", "Meeting Notes")
        data.setdefault("participants", [])
        data.setdefault("summary", [])
        data.setdefault("topics", [])
        data.setdefault("decisions", [])
        data.setdefault("action_items", [])
        data.setdefault("risks_open_questions", [])
    return MeetingNotes.model_validate(data)
