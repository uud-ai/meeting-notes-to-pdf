from __future__ import annotations

from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

from app.schemas import MeetingNotes

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def render_meeting_pdf(data: MeetingNotes) -> bytes:
    template = _env.get_template("meeting.html")
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    html_str = template.render(
        meeting=data,
        generated_at=generated_at,
    )
    # base_url lets WeasyPrint resolve relative CSS/fonts from our static dir
    pdf_bytes = HTML(string=html_str, base_url=str(STATIC_DIR)).write_pdf()
    return pdf_bytes


def make_filename(data: MeetingNotes) -> str:
    date_part = (data.date or "").strip()
    # keep filename safe
    safe_date = "".join(ch for ch in date_part if ch.isalnum() or ch in "-_.")[:20]
    if not safe_date:
        safe_date = datetime.now().strftime("%Y-%m-%d")
    return f"meeting-notes_{safe_date}.pdf"
