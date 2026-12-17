from __future__ import annotations

import io
import re
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas import ACTION_STATUSES, DONE_STATUS, IN_PROGRESS_STATUS, OPEN_STATUS, MeetingNotes

# --------------------------------------------------------------------------- #
# Fonts (bundled DejaVu Sans, full Cyrillic + Latin coverage, no system deps)
# --------------------------------------------------------------------------- #
FONTS_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts"
FONT_REGULAR = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"
FONT_OBLIQUE = "DejaVuSans-Oblique"


def _register_fonts() -> None:
    registered = set(pdfmetrics.getRegisteredFontNames())
    for name, filename in (
        (FONT_REGULAR, "DejaVuSans.ttf"),
        (FONT_BOLD, "DejaVuSans-Bold.ttf"),
        (FONT_OBLIQUE, "DejaVuSans-Oblique.ttf"),
    ):
        if name not in registered:
            font_path = FONTS_DIR / filename
            if not font_path.is_file():
                raise RuntimeError(f"PDF font file is missing: {font_path}")
            pdfmetrics.registerFont(TTFont(name, str(font_path)))
    if FONT_REGULAR not in pdfmetrics.getRegisteredFontNames():
        raise RuntimeError("Failed to register PDF fonts.")
    pdfmetrics.registerFontFamily(
        FONT_REGULAR,
        normal=FONT_REGULAR,
        bold=FONT_BOLD,
        italic=FONT_OBLIQUE,
        boldItalic=FONT_BOLD,
    )


_register_fonts()

# --------------------------------------------------------------------------- #
# Layout constants
# --------------------------------------------------------------------------- #
PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN_X = 16 * mm
MARGIN_TOP = 16 * mm
MARGIN_BOTTOM = 21 * mm
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN_X

INK = colors.HexColor("#1f2937")
INK_STRONG = colors.HexColor("#172033")
MUTED = colors.HexColor("#6b7280")
LINE = colors.HexColor("#e5e7eb")
SOFT = colors.HexColor("#f6f7fb")
ACCENT = colors.HexColor("#2f5ea6")
ACCENT_SOFT = colors.HexColor("#eaf1fb")
TABLE_HEADER = colors.HexColor("#eef2f8")
TABLE_ALT = colors.HexColor("#fafbfd")
TABLE_BORDER = colors.HexColor("#d7dde6")
STATUS_COLORS = {
    OPEN_STATUS: (colors.HexColor("#fff4e5"), colors.HexColor("#9a5b13")),
    IN_PROGRESS_STATUS: (colors.HexColor("#eaf1fb"), colors.HexColor("#2f5ea6")),
    DONE_STATUS: (colors.HexColor("#eef6f1"), colors.HexColor("#276749")),
}

_DASH = "—"
_INVALID_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

LABELS: dict[str, dict[str, Any]] = {
    "ru": {
        "badge": "Протокол встречи",
        "subject": "Протокол встречи",
        "meta_date": "Дата",
        "meta_duration": "Длительность",
        "meta_participants": "Участники",
        "summary": "Краткое резюме",
        "topics": "Обсуждённые темы",
        "decisions": "Принятые решения",
        "actions": "Задачи и следующие шаги",
        "risks": "Риски и открытые вопросы",
        "col_num": "№",
        "col_task": "Задача",
        "col_owner": "Ответственный",
        "col_due": "Срок",
        "col_status": "Статус",
        "no_data": "Нет данных.",
        "no_decisions": "Решения не зафиксированы.",
        "no_actions": "Задачи не зафиксированы.",
        "topic_fallback": "Тема {n}",
        "title_fallback": "Заметки встречи",
        "footer_generated": "Сгенерировано {datetime}",
        "page": "Стр. {page} из {total}",
        "status": {OPEN_STATUS: "Открыта", IN_PROGRESS_STATUS: "В работе", DONE_STATUS: "Готово"},
    },
    "en": {
        "badge": "Meeting notes",
        "subject": "Meeting notes",
        "meta_date": "Date",
        "meta_duration": "Duration",
        "meta_participants": "Participants",
        "summary": "Summary",
        "topics": "Topics discussed",
        "decisions": "Decisions",
        "actions": "Action items & next steps",
        "risks": "Risks & open questions",
        "col_num": "#",
        "col_task": "Task",
        "col_owner": "Owner",
        "col_due": "Due",
        "col_status": "Status",
        "no_data": "No data.",
        "no_decisions": "No decisions recorded.",
        "no_actions": "No action items recorded.",
        "topic_fallback": "Topic {n}",
        "title_fallback": "Meeting Notes",
        "footer_generated": "Generated {datetime}",
        "page": "Page {page} of {total}",
        "status": {OPEN_STATUS: "Open", IN_PROGRESS_STATUS: "In progress", DONE_STATUS: "Done"},
    },
}

# --------------------------------------------------------------------------- #
# Paragraph styles
# --------------------------------------------------------------------------- #
_BASE_STYLES: dict[str, ParagraphStyle] = {
    "badge": ParagraphStyle(
        "badge", fontName=FONT_BOLD, fontSize=7.4, leading=9.2, textColor=ACCENT, alignment=TA_LEFT
    ),
    "title": ParagraphStyle(
        "title", fontName=FONT_BOLD, fontSize=21, leading=25.5, textColor=INK_STRONG, alignment=TA_LEFT
    ),
    "meta_label": ParagraphStyle(
        "meta_label", fontName=FONT_BOLD, fontSize=8.3, leading=11.5, textColor=MUTED
    ),
    "meta_value": ParagraphStyle(
        "meta_value", fontName=FONT_REGULAR, fontSize=9.6, leading=13.2, textColor=INK
    ),
    "section_title": ParagraphStyle(
        "section_title", fontName=FONT_BOLD, fontSize=12.2, leading=15.2, textColor=INK_STRONG
    ),
    "section_num": ParagraphStyle(
        "section_num",
        fontName=FONT_BOLD,
        fontSize=8.8,
        leading=11,
        textColor=colors.white,
        alignment=TA_CENTER,
    ),
    "bullet": ParagraphStyle(
        "bullet",
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14.6,
        textColor=INK,
        leftIndent=14,
        bulletIndent=2,
        spaceAfter=4,
    ),
    "muted": ParagraphStyle(
        "muted", fontName=FONT_OBLIQUE, fontSize=9.6, leading=13.6, textColor=MUTED
    ),
    "topic_title": ParagraphStyle(
        "topic_title", fontName=FONT_BOLD, fontSize=10.2, leading=13.6, textColor=colors.HexColor("#1a2b42")
    ),
    "topic_notes": ParagraphStyle(
        "topic_notes", fontName=FONT_REGULAR, fontSize=9.6, leading=13.8, textColor=colors.HexColor("#374151")
    ),
    "th": ParagraphStyle(
        "th", fontName=FONT_BOLD, fontSize=8.2, leading=10.6, textColor=colors.HexColor("#24324a")
    ),
    "th_center": ParagraphStyle(
        "th_center",
        fontName=FONT_BOLD,
        fontSize=8.2,
        leading=10.6,
        textColor=colors.HexColor("#24324a"),
        alignment=TA_CENTER,
    ),
    "td": ParagraphStyle("td", fontName=FONT_REGULAR, fontSize=8.8, leading=11.9, textColor=INK),
    "td_center": ParagraphStyle(
        "td_center", fontName=FONT_REGULAR, fontSize=8.8, leading=11.9, textColor=INK, alignment=TA_CENTER
    ),
    "td_header_num": ParagraphStyle(
        "td_header_num",
        fontName=FONT_BOLD,
        fontSize=8.2,
        leading=10.6,
        textColor=colors.HexColor("#24324a"),
        alignment=TA_CENTER,
    ),
}
_STATUS_TEXT_STYLES = {
    status: ParagraphStyle(
        f"status_{status.replace(' ', '_').lower()}",
        fontName=FONT_BOLD,
        fontSize=8.1,
        leading=10.4,
        textColor=fg,
        alignment=TA_CENTER,
    )
    for status, (_, fg) in STATUS_COLORS.items()
}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _clean(value: str | None) -> str:
    text = _INVALID_XML_RE.sub("", value or "")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _markup(value: str | None) -> str:
    """Escapes arbitrary user text for use inside a ReportLab Paragraph."""
    return xml_escape(_clean(value)).replace("\n", "<br/>")


def _bullets(items: list[str], style_name: str = "bullet") -> list[Paragraph]:
    style = _BASE_STYLES[style_name]
    return [
        Paragraph(_markup(item.strip()), style, bulletText="•")
        for item in items
        if item and item.strip()
    ]


def _section_heading(number: int, title: str) -> Table:
    table = Table(
        [
            [
                Paragraph(str(number), _BASE_STYLES["section_num"]),
                Paragraph(_markup(title), _BASE_STYLES["section_title"]),
            ]
        ],
        colWidths=[22, CONTENT_WIDTH - 22],
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), ACCENT),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (0, 0), "CENTER"),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 0),
                ("TOPPADDING", (0, 0), (0, 0), 4.5),
                ("BOTTOMPADDING", (0, 0), (0, 0), 4.5),
                ("LEFTPADDING", (1, 0), (1, 0), 9),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("TOPPADDING", (1, 0), (1, 0), 0),
                ("BOTTOMPADDING", (1, 0), (1, 0), 4),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
            ]
        )
    )
    return table


def _append_section(
    story: list[Any], number: int, title: str, content: list[Any], *, keep_first: bool = True
) -> None:
    """Appends a section, keeping the heading together with its first block.

    ``keep_first=False`` is used for blocks that are known to be taller than a
    page: wrapping those in KeepTogether would push them to a new page and
    still split them, wasting the rest of the current page.
    """
    heading = _section_heading(number, title)
    if keep_first and content:
        story.append(KeepTogether([heading, Spacer(1, 7), content[0]]))
        story.extend(content[1:])
    else:
        story.append(heading)
        story.append(Spacer(1, 7))
        story.extend(content)
    story.append(Spacer(1, 15))


def _topic_card(title: str, notes: str) -> Table:
    cell: list[Any] = [Paragraph(_markup(title), _BASE_STYLES["topic_title"])]
    if notes.strip():
        cell.extend([Spacer(1, 3), Paragraph(_markup(notes.strip()), _BASE_STYLES["topic_notes"])])
    # splitInRow allows very long topic notes to continue on the next page.
    table = Table([[cell]], colWidths=[CONTENT_WIDTH], splitInRow=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SOFT),
                ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACCENT),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    return table


def _action_table(data: MeetingNotes, labels: dict[str, Any]) -> Table:
    col_widths = [
        9 * mm,
        CONTENT_WIDTH - (9 + 30 + 24 + 25) * mm,
        30 * mm,
        24 * mm,
        25 * mm,
    ]
    rows: list[list[Any]] = [
        [
            Paragraph(_markup(labels["col_num"]), _BASE_STYLES["th_center"]),
            Paragraph(_markup(labels["col_task"]), _BASE_STYLES["th"]),
            Paragraph(_markup(labels["col_owner"]), _BASE_STYLES["th"]),
            Paragraph(_markup(labels["col_due"]), _BASE_STYLES["th"]),
            Paragraph(_markup(labels["col_status"]), _BASE_STYLES["th_center"]),
        ]
    ]
    row_statuses: list[str] = []
    for index, item in enumerate(data.action_items, start=1):
        status = item.status if item.status in ACTION_STATUSES else OPEN_STATUS
        row_statuses.append(status)
        rows.append(
            [
                Paragraph(str(index), _BASE_STYLES["td_center"]),
                Paragraph(_markup(item.task or _DASH), _BASE_STYLES["td"]),
                Paragraph(_markup(item.owner or _DASH), _BASE_STYLES["td"]),
                Paragraph(_markup(item.due_date or _DASH), _BASE_STYLES["td"]),
                Paragraph(_markup(labels["status"].get(status, status)), _STATUS_TEXT_STYLES[status]),
            ]
        )

    style_commands: list[Any] = [
        ("GRID", (0, 0), (-1, -1), 0.5, TABLE_BORDER),
        ("BACKGROUND", (0, 0), (-1, 0), TABLE_HEADER),
        ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("VALIGN", (0, 1), (-1, -1), "TOP"),
        ("VALIGN", (4, 1), (4, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    for row_index, status in enumerate(row_statuses, start=1):
        if row_index % 2 == 0:
            style_commands.append(("BACKGROUND", (0, row_index), (-1, row_index), TABLE_ALT))
        style_commands.append(("BACKGROUND", (4, row_index), (4, row_index), STATUS_COLORS[status][0]))

    table = Table(rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle(style_commands))
    return table


# --------------------------------------------------------------------------- #
# Canvas with per-page footer and "Page X of Y"
# --------------------------------------------------------------------------- #
class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._footer_left = kwargs.pop("footer_left", "")
        self._footer_fmt = kwargs.pop("footer_fmt", "{page} / {total}")
        canvas.Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 (ReportLab API name)
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def _draw_footer(self, total_pages: int) -> None:
        self.saveState()
        self.setStrokeColor(LINE)
        self.setLineWidth(0.5)
        self.line(MARGIN_X, 14.5 * mm, PAGE_WIDTH - MARGIN_X, 14.5 * mm)
        self.setFont(FONT_REGULAR, 7.8)
        self.setFillColor(MUTED)
        self.drawString(MARGIN_X, 10.2 * mm, self._footer_left)
        self.drawRightString(
            PAGE_WIDTH - MARGIN_X,
            10.2 * mm,
            self._footer_fmt.format(page=self._pageNumber, total=total_pages),
        )
        self.restoreState()


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def render_meeting_pdf(data: MeetingNotes) -> bytes:
    labels = LABELS.get(data.language, LABELS["ru"])
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    title_text = data.title.strip() or labels["title_fallback"]
    styles = _BASE_STYLES

    story: list[Any] = []

    badge = Table(
        [[Paragraph(_markup(labels["badge"].upper()), styles["badge"])]],
        hAlign="LEFT",
    )
    badge.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ACCENT_SOFT),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ]
        )
    )
    story.append(badge)
    story.append(Spacer(1, 9))
    story.append(Paragraph(_markup(title_text), styles["title"]))
    story.append(Spacer(1, 9))

    participants = ", ".join(part.strip() for part in data.participants if part.strip()) or _DASH
    meta_rows = [
        [
            Paragraph(_markup(labels["meta_date"]), styles["meta_label"]),
            Paragraph(_markup(data.date.strip() or _DASH), styles["meta_value"]),
        ],
        [
            Paragraph(_markup(labels["meta_duration"]), styles["meta_label"]),
            Paragraph(_markup(data.duration.strip() or _DASH), styles["meta_value"]),
        ],
        [
            Paragraph(_markup(labels["meta_participants"]), styles["meta_label"]),
            Paragraph(_markup(participants), styles["meta_value"]),
        ],
    ]
    meta = Table(meta_rows, colWidths=[32 * mm, CONTENT_WIDTH - 32 * mm])
    meta.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ]
        )
    )
    story.append(meta)
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=1.4, color=ACCENT, spaceBefore=0, spaceAfter=14))

    # 1. Summary
    summary_content: list[Any] = _bullets(data.summary) or [
        Paragraph(_markup(labels["no_data"]), styles["muted"])
    ]
    _append_section(story, 1, labels["summary"], summary_content)

    # 2. Topics
    topics_content: list[Any] = []
    first_topic_is_long = False
    if data.topics:
        for index, topic in enumerate(data.topics, start=1):
            topic_title = topic.title.strip() or labels["topic_fallback"].format(n=index)
            card = _topic_card(topic_title, topic.notes)
            is_short = len(topic_title) + len(topic.notes) < 1800
            if index == 1:
                first_topic_is_long = not is_short
            # The first card is kept together with the section heading by
            # _append_section; never nest KeepTogether containers.
            if index > 1 and is_short:
                topics_content.append(KeepTogether([card]))
            else:
                topics_content.append(card)
            if index < len(data.topics):
                topics_content.append(Spacer(1, 6))
    else:
        topics_content.append(Paragraph(_markup(labels["no_data"]), styles["muted"]))
    _append_section(story, 2, labels["topics"], topics_content, keep_first=not first_topic_is_long)

    # 3. Decisions
    decisions_content: list[Any] = _bullets(data.decisions) or [
        Paragraph(_markup(labels["no_decisions"]), styles["muted"])
    ]
    _append_section(story, 3, labels["decisions"], decisions_content)

    # 4. Action items
    actions_content: list[Any] = (
        [_action_table(data, labels)]
        if data.action_items
        else [Paragraph(_markup(labels["no_actions"]), styles["muted"])]
    )
    _append_section(story, 4, labels["actions"], actions_content)

    # 5. Risks & open questions
    risks_content: list[Any] = _bullets(data.risks_open_questions) or [
        Paragraph(_markup(labels["no_data"]), styles["muted"])
    ]
    _append_section(story, 5, labels["risks"], risks_content)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=MARGIN_TOP,
        bottomMargin=MARGIN_BOTTOM,
        title=title_text,
        author="Meeting Notes to PDF",
        subject=labels["subject"],
        creator="Meeting Notes to PDF",
    )
    canvasmaker = partial(
        NumberedCanvas,
        footer_left=labels["footer_generated"].format(datetime=generated_at),
        footer_fmt=labels["page"],
    )
    doc.build(story, canvasmaker=canvasmaker)
    return buffer.getvalue()


_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_DMY_DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})")


def _filename_date(date_value: str) -> str:
    text = (date_value or "").strip()

    match = _ISO_DATE_RE.match(text)
    if match:
        try:
            return datetime.strptime(match.group(0), "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            pass

    match = _DMY_DATE_RE.match(text)
    if match:
        day, month, year = match.groups()
        try:
            return datetime.strptime(f"{year}-{month}-{day}", "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            pass

    return datetime.now().strftime("%Y-%m-%d")


def make_filename(data: MeetingNotes) -> str:
    """Returns an ASCII-only filename safe for the Content-Disposition header."""
    return f"meeting-notes_{_filename_date(data.date)}.pdf"
