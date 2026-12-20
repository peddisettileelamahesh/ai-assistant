"""Tests for Phase 5 Read-Only Document Reader (PDF, DOCX, XLSX, PPTX, CSV, TXT) and My Projects."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pypdf import PdfWriter
from PySide6.QtWidgets import QApplication

from app.startup import build_app_context
from core.document_reader import (
    build_document_ai_prompt,
    read_document,
    search_document_text,
)
from memory.database import DatabaseManager
from ui.main_window import MainWindow


def test_read_txt_csv_and_search(tmp_path: Path) -> None:
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text(
        "Neural networks learn weights.\nBackpropagation updates gradients.\nPython is great for AI.",
        encoding="utf-8",
    )
    doc = read_document(txt_file)
    assert doc.ok is True
    assert "3 line(s)" == doc.unit_label
    assert "Backpropagation" in doc.text

    hits = search_document_text(doc.text, "backprop")
    assert len(hits) == 1
    assert hits[0][0] == 2

    prompt = build_document_ai_prompt(doc, mode="quiz")
    assert prompt.startswith("/quiz ")
    assert "notes.txt" in prompt

    csv_file = tmp_path / "marks.csv"
    csv_file.write_text("Subject,Score\nAI,95\nJava,90\n", encoding="utf-8")
    csv_doc = read_document(csv_file)
    assert csv_doc.ok is True
    assert "3 row(s)" == csv_doc.unit_label
    assert "AI | 95" in csv_doc.text


def test_read_docx_xlsx_pptx_and_pdf(tmp_path: Path) -> None:
    # DOCX
    docx_file = tmp_path / "lecture.docx"
    wdoc = Document()
    wdoc.add_paragraph("Supervised learning uses labeled data.")
    tbl = wdoc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Algorithm"
    tbl.cell(0, 1).text = "Type"
    tbl.cell(1, 0).text = "KNN"
    tbl.cell(1, 1).text = "Classification"
    wdoc.save(str(docx_file))
    d_res = read_document(docx_file)
    assert d_res.ok is True
    assert "Supervised learning" in d_res.text
    assert "KNN | Classification" in d_res.text

    # XLSX
    xlsx_file = tmp_path / "timetable.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Mon"
    ws.append(["Time", "Subject"])
    ws.append(["9:00 AM", "Data Structures"])
    wb.save(str(xlsx_file))
    x_res = read_document(xlsx_file)
    assert x_res.ok is True
    assert "1 sheet(s)" == x_res.unit_label
    assert "Data Structures" in x_res.text

    # PPTX
    pptx_file = tmp_path / "slides.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    tb = slide.shapes.add_textbox(100, 100, 5000000, 1000000)
    tb.text_frame.text = "Transformers use self-attention."
    prs.save(str(pptx_file))
    p_res = read_document(pptx_file)
    assert p_res.ok is True
    assert "1 slide(s)" == p_res.unit_label
    assert "self-attention" in p_res.text

    # PDF (valid blank page check ensures pypdf reader works end-to-end)
    pdf_file = tmp_path / "sample.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with pdf_file.open("wb") as fh:
        writer.write(fh)
    pdf_res = read_document(pdf_file)
    assert pdf_res.ok is True
    assert "1 page(s)" == pdf_res.unit_label


def test_read_document_rejects_missing_or_unsupported(tmp_path: Path) -> None:
    missing = read_document(tmp_path / "nope.pdf")
    assert missing.ok is False
    assert "not found" in missing.error_message.lower()

    bad = tmp_path / "app.exe"
    bad.write_bytes(b"MZ")
    res = read_document(bad)
    assert res.ok is False
    assert "unsupported" in res.error_message.lower()


def test_projects_crud_and_ui_integration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = DatabaseManager(tmp_path / "proj.db")
    p = db.create_project("AI Study Bot", category="AI / ML", notes="Phase 5 done")
    assert p.status == "Active"
    db.update_project_status(p.id, "Completed")
    assert db.list_projects()[0].status == "Completed"
    with pytest.raises(ValueError):
        db.update_project_status(p.id, "Invalid")
    db.delete_project(p.id)
    assert db.list_projects() == []

    # UI smoke check
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    note_file = tmp_path / "demo.txt"
    note_file.write_text("Java classes encapsulate data and methods.", encoding="utf-8")

    ctx = build_app_context(project_root=tmp_path)
    win = MainWindow(ctx)
    win.navigate_to("projects")

    assert win.projects_view.tabs.count() == 2
    loaded = win.projects_view.load_document(note_file)
    assert loaded.ok is True
    assert win.projects_view.doc_summarize_btn.isEnabled() is True
    win.projects_view.doc_search_input.setText("encapsulate")
    win.projects_view._search_current_document()
    assert "1 match" in win.projects_view.doc_search_status_lbl.text()

    win.projects_view.proj_name_input.setText("Java OOP Mini Project")
    win.projects_view._add_project()
    assert "1 project(s)" in win.projects_view.projects_badge.text()
    win.close()
