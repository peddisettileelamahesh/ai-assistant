"""Read-only document reader & search utilities for PDF, DOCX, XLSX, PPTX, TXT, CSV, and code notes."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_EXTENSIONS = (
    ".pdf",
    ".docx",
    ".xlsx",
    ".pptx",
    ".txt",
    ".md",
    ".csv",
    ".py",
    ".java",
    ".json",
)

MAX_DISPLAY_CHARS = 120_000
MAX_AI_PROMPT_CHARS = 12_000


@dataclass(frozen=True)
class DocumentContent:
    """Extracted text and metadata from a local document (read-only; never modifies original)."""

    ok: bool
    path: str
    file_name: str
    file_type: str
    text: str
    unit_label: str  # e.g., "3 page(s)", "2 sheet(s)", "5 slide(s)", "42 line(s)"
    word_count: int
    char_count: int
    truncated: bool = False
    error_message: str = ""


def _read_plain_text(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_pdf(path: Path) -> tuple[str, str]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "").strip()
        if page_text:
            parts.append(f"--- Page {idx} ---\n{page_text}")
        else:
            parts.append(f"--- Page {idx} ---\n[No extractable text on this page — may be scanned image]")
    return "\n\n".join(parts), f"{len(reader.pages)} page(s)"


def _extract_docx(path: Path) -> tuple[str, str]:
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = []
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text.strip())
    for t_idx, table in enumerate(doc.tables, start=1):
        rows_txt: list[str] = []
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                rows_txt.append(" | ".join(cells))
        if rows_txt:
            parts.append(f"[Table {t_idx}]\n" + "\n".join(rows_txt))
    return "\n\n".join(parts), f"{len(doc.paragraphs)} paragraph(s), {len(doc.tables)} table(s)"


def _extract_xlsx(path: Path) -> tuple[str, str]:
    from openpyxl import load_workbook

    wb = load_workbook(filename=str(path), read_only=True, data_only=True)
    parts: list[str] = []
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            lines: list[str] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
                if r_idx > 250:
                    lines.append("... [sheet truncated after 250 rows]")
                    break
                vals = ["" if v is None else str(v).strip() for v in row]
                if any(vals):
                    lines.append(" | ".join(vals))
            parts.append(f"=== Sheet: {name} ===\n" + ("\n".join(lines) if lines else "[Empty sheet]"))
        sheet_count = len(wb.sheetnames)
    finally:
        wb.close()
    return "\n\n".join(parts), f"{sheet_count} sheet(s)"


def _extract_pptx(path: Path) -> tuple[str, str]:
    from pptx import Presentation

    prs = Presentation(str(path))
    parts: list[str] = []
    for idx, slide in enumerate(prs.slides, start=1):
        lines: list[str] = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                txt = (shape.text_frame.text or "").strip()
                if txt:
                    lines.append(txt)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    if any(cells):
                        lines.append(" | ".join(cells))
        if lines:
            parts.append(f"--- Slide {idx} ---\n" + "\n".join(lines))
        else:
            parts.append(f"--- Slide {idx} ---\n[No text on this slide]")
    return "\n\n".join(parts), f"{len(prs.slides)} slide(s)"


def _extract_csv(path: Path) -> tuple[str, str]:
    raw = _read_plain_text(path)
    reader = csv.reader(io.StringIO(raw))
    lines: list[str] = []
    row_count = 0
    for row in reader:
        row_count += 1
        if row_count <= 300:
            lines.append(" | ".join(cell.strip() for cell in row))
    if row_count > 300:
        lines.append(f"... [showing first 300 of {row_count} rows]")
    return "\n".join(lines), f"{row_count} row(s)"


def read_document(file_path: str | Path) -> DocumentContent:
    """Safely extract text from a supported document without modifying the original file."""
    path = Path(file_path)
    ext = path.suffix.lower()
    if not path.exists() or not path.is_file():
        return DocumentContent(
            ok=False,
            path=str(path),
            file_name=path.name,
            file_type=ext or "unknown",
            text="",
            unit_label="",
            word_count=0,
            char_count=0,
            error_message=f"File not found: {path}",
        )
    if ext not in SUPPORTED_EXTENSIONS:
        return DocumentContent(
            ok=False,
            path=str(path),
            file_name=path.name,
            file_type=ext or "unknown",
            text="",
            unit_label="",
            word_count=0,
            char_count=0,
            error_message=(
                f"Unsupported file type '{ext}'. Supported types: "
                + ", ".join(SUPPORTED_EXTENSIONS)
            ),
        )

    try:
        if ext == ".pdf":
            text, unit = _extract_pdf(path)
        elif ext == ".docx":
            text, unit = _extract_docx(path)
        elif ext == ".xlsx":
            text, unit = _extract_xlsx(path)
        elif ext == ".pptx":
            text, unit = _extract_pptx(path)
        elif ext == ".csv":
            text, unit = _extract_csv(path)
        else:
            text = _read_plain_text(path)
            line_count = len(text.splitlines())
            unit = f"{line_count} line(s)"
    except ImportError as exc:
        return DocumentContent(
            ok=False,
            path=str(path),
            file_name=path.name,
            file_type=ext,
            text="",
            unit_label="",
            word_count=0,
            char_count=0,
            error_message=f"Missing library for {ext} files: {exc}",
        )
    except Exception as exc:
        return DocumentContent(
            ok=False,
            path=str(path),
            file_name=path.name,
            file_type=ext,
            text="",
            unit_label="",
            word_count=0,
            char_count=0,
            error_message=f"Could not read '{path.name}': {exc}",
        )

    full_char_count = len(text)
    words = len(text.split())
    truncated = full_char_count > MAX_DISPLAY_CHARS
    display_text = (
        text[:MAX_DISPLAY_CHARS] + "\n\n[Preview truncated for performance; original file is untouched.]"
        if truncated
        else text
    )
    return DocumentContent(
        ok=True,
        path=str(path),
        file_name=path.name,
        file_type=ext,
        text=display_text,
        unit_label=unit,
        word_count=words,
        char_count=full_char_count,
        truncated=truncated,
    )


def search_document_text(text: str, query: str, max_hits: int = 25) -> list[tuple[int, str]]:
    """Find matching lines (1-based line number, line text) for a case-insensitive search term."""
    needle = (query or "").strip().lower()
    if not needle or not text:
        return []
    hits: list[tuple[int, str]] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        if needle in line.lower():
            hits.append((idx, line.strip()))
            if len(hits) >= max_hits:
                break
    return hits


def build_document_ai_prompt(doc: DocumentContent, mode: str = "summary") -> str:
    """Create a focused, clean prompt for summarizing, explaining, or quizzing from a document."""
    excerpt = doc.text[:MAX_AI_PROMPT_CHARS]
    note = " (first excerpt)" if len(doc.text) > MAX_AI_PROMPT_CHARS else ""
    if mode == "quiz":
        return (
            f"/quiz based ONLY on these notes from '{doc.file_name}'{note}:\n\n{excerpt}"
        )
    if mode == "explain":
        return (
            f"/explain the key ideas in '{doc.file_name}'{note} in simple terms with examples:\n\n{excerpt}"
        )
    return (
        f"Summarize '{doc.file_name}'{note} clearly in short bullet points "
        f"(key concepts, definitions, and anything important for exams):\n\n{excerpt}"
    )
