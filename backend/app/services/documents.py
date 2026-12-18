from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree as ET

from pypdf import PdfReader

from app.errors import AppError
from app.schemas import MAX_NOTES_CHARS

# Extraction limits protect the server from decompression/zip bombs and
# pathological PDFs. The upload size itself is enforced in the route from
# settings.max_document_bytes before this module is called.
MAX_DOCX_ENTRIES = 2_000
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_DOCX_DOCUMENT_XML_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 300

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_DTD_RE = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class ExtractedDocument:
    text: str
    truncated: bool


def _invalid_document() -> AppError:
    return AppError(
        422,
        "document_invalid",
        "The document could not be read. It may be damaged or use an unsupported format.",
    )


def _document_encrypted(message: str) -> AppError:
    return AppError(422, "document_encrypted", message)


def _document_no_text() -> AppError:
    return AppError(
        422,
        "document_no_text",
        "No readable text was found in the document. Scanned PDFs need to be converted to text first.",
    )


def _clean_extracted_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = _CONTROL_RE.sub("", text)
    lines: list[str] = []
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if line:
            lines.append(line)
        elif lines and lines[-1] != "":
            lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def _local_name(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _docx_paragraph_text(paragraph: ET.Element) -> str:
    parts: list[str] = []
    for element in paragraph.iter():
        name = _local_name(element.tag)
        if name == "t":
            if element.text:
                parts.append(element.text)
        elif name == "tab":
            parts.append("\t")
        elif name in ("br", "cr"):
            parts.append("\n")
        elif name == "noBreakHyphen":
            parts.append("-")
    return "".join(parts)


def _collect_docx_paragraphs(element: ET.Element, out: list[str]) -> None:
    for child in element:
        name = _local_name(child.tag)
        if name == "p":
            out.append(_docx_paragraph_text(child))
        elif name:
            _collect_docx_paragraphs(child, out)


def _extract_docx_text(data: bytes) -> str:
    if data.startswith(_OLE_MAGIC):
        raise _document_encrypted(
            "The Word document is password-protected or is a legacy .doc file. "
            "Save it as .docx without a password and try again."
        )
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_DOCX_ENTRIES:
                raise _invalid_document()
            if any(info.flag_bits & 0x1 for info in entries):
                raise _document_encrypted(
                    "The Word document is password-protected. Remove the password and try again."
                )
            if sum(info.file_size for info in entries) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise _invalid_document()
            try:
                document_info = archive.getinfo("word/document.xml")
            except KeyError as exc:
                raise _invalid_document() from exc
            if document_info.file_size > MAX_DOCX_DOCUMENT_XML_BYTES:
                raise _invalid_document()
            with archive.open(document_info) as document_part:
                raw_xml = document_part.read(MAX_DOCX_DOCUMENT_XML_BYTES + 1)
            if len(raw_xml) > MAX_DOCX_DOCUMENT_XML_BYTES:
                raise _invalid_document()
    except AppError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, OSError, EOFError) as exc:
        raise _invalid_document() from exc

    if _DTD_RE.search(raw_xml):
        raise _invalid_document()
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        raise _invalid_document() from exc
    if _local_name(root.tag) != "document":
        raise _invalid_document()

    paragraphs: list[str] = []
    _collect_docx_paragraphs(root, paragraphs)
    return "\n".join(paragraphs)


def _extract_pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise _invalid_document() from exc

    if reader.is_encrypted:
        try:
            decrypted = reader.decrypt("")
        except Exception as exc:
            raise _document_encrypted(
                "The PDF is password-protected. Remove the password and try again."
            ) from exc
        if not decrypted:
            raise _document_encrypted(
                "The PDF is password-protected. Remove the password and try again."
            )

    try:
        page_count = len(reader.pages)
    except Exception as exc:
        raise _invalid_document() from exc
    if page_count == 0:
        raise _document_no_text()

    parts: list[str] = []
    page_errors = 0
    processed_pages = min(page_count, MAX_PDF_PAGES)
    for index in range(processed_pages):
        try:
            page_text = reader.pages[index].extract_text() or ""
        except Exception:
            page_errors += 1
            continue
        if page_text.strip():
            parts.append(page_text)

    if not parts:
        if page_errors == processed_pages:
            raise _invalid_document()
        raise _document_no_text()
    return "\n\n".join(parts)


def extract_document(filename: str, data: bytes) -> ExtractedDocument:
    """Extracts plain text from an uploaded ``.docx`` or ``.pdf`` document."""
    suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if suffix == ".docx":
        raw_text = _extract_docx_text(data)
    elif suffix == ".pdf":
        raw_text = _extract_pdf_text(data)
    else:
        raise AppError(415, "unsupported_file_type", "Only .docx and .pdf files are supported.")

    text = _clean_extracted_text(raw_text)
    if not text:
        raise _document_no_text()
    truncated = len(text) > MAX_NOTES_CHARS
    if truncated:
        text = text[:MAX_NOTES_CHARS].rstrip()
    return ExtractedDocument(text=text, truncated=truncated)
