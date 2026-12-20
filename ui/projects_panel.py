"""My Projects & Read-Only Document Reader view (PDF, DOCX, XLSX, PPTX, TXT, CSV, code)."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from core.document_reader import (
    SUPPORTED_EXTENSIONS,
    DocumentContent,
    build_document_ai_prompt,
    read_document,
    search_document_text,
)


class ProjectsPanelView(QWidget):
    """Workspace combining a safe read-only Document Reader with a personal project tracker."""

    activity_updated = Signal()
    open_chat_with_prompt = Signal(str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._current_doc: DocumentContent | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        title = QLabel("My Projects & Document Reader")
        title.setObjectName("PageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.projects_badge = QLabel("0 projects")
        self.projects_badge.setObjectName("BadgeReady")
        hdr.addWidget(self.projects_badge)
        root.addLayout(hdr)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_document_tab(), "Document Reader")
        self.tabs.addTab(self._build_projects_tab(), "My Projects")
        root.addWidget(self.tabs, 1)

        self.refresh()

    # ------------------------------------------------------------------
    # Tab 1: Read-Only Document Reader
    # ------------------------------------------------------------------

    def _build_document_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(12)

        # File picker & AI shortcuts card
        top_card = QFrame()
        top_card.setObjectName("Card")
        tl = QVBoxLayout(top_card)
        tl.setContentsMargins(16, 12, 16, 12)
        tl.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(10)

        self.open_doc_btn = QPushButton("Open Document")
        self.open_doc_btn.setObjectName("PrimaryButton")
        self.open_doc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_doc_btn.clicked.connect(self._browse_and_load_document)
        row1.addWidget(self.open_doc_btn)

        self.doc_meta_lbl = QLabel(
            "Supports PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), TXT, CSV, MD, Python, Java & JSON. Read-only — originals are never changed."
        )
        self.doc_meta_lbl.setObjectName("MutedText")
        self.doc_meta_lbl.setWordWrap(True)
        row1.addWidget(self.doc_meta_lbl, 1)
        tl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)

        self.doc_search_input = QLineEdit()
        self.doc_search_input.setPlaceholderText("Search inside the open document...")
        self.doc_search_input.returnPressed.connect(self._search_current_document)
        row2.addWidget(self.doc_search_input, 1)

        search_btn = QPushButton("Find")
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.clicked.connect(self._search_current_document)
        row2.addWidget(search_btn)

        self.doc_summarize_btn = QPushButton("Summarize Notes")
        self.doc_summarize_btn.setObjectName("PillButton")
        self.doc_summarize_btn.setEnabled(False)
        self.doc_summarize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.doc_summarize_btn.clicked.connect(lambda: self._ask_ai_about_doc("summary"))
        row2.addWidget(self.doc_summarize_btn)

        self.doc_explain_btn = QPushButton("Explain Simply")
        self.doc_explain_btn.setObjectName("PillButton")
        self.doc_explain_btn.setEnabled(False)
        self.doc_explain_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.doc_explain_btn.clicked.connect(lambda: self._ask_ai_about_doc("explain"))
        row2.addWidget(self.doc_explain_btn)

        self.doc_quiz_btn = QPushButton("Quiz Me (5 Qs)")
        self.doc_quiz_btn.setObjectName("PillButton")
        self.doc_quiz_btn.setEnabled(False)
        self.doc_quiz_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.doc_quiz_btn.clicked.connect(lambda: self._ask_ai_about_doc("quiz"))
        row2.addWidget(self.doc_quiz_btn)

        tl.addLayout(row2)
        layout.addWidget(top_card)

        self.doc_search_status_lbl = QLabel("")
        self.doc_search_status_lbl.setObjectName("MutedText")
        self.doc_search_status_lbl.setWordWrap(True)
        layout.addWidget(self.doc_search_status_lbl)

        self.doc_preview = QPlainTextEdit()
        self.doc_preview.setReadOnly(True)
        self.doc_preview.setPlaceholderText(
            "Click 'Open Document' above to read lecture PDFs, Word notes, PowerPoint slides, spreadsheets, or code files right here..."
        )
        layout.addWidget(self.doc_preview, 1)
        return panel

    # ------------------------------------------------------------------
    # Tab 2: My Projects Tracker
    # ------------------------------------------------------------------

    def _build_projects_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(14)

        add_card = QFrame()
        add_card.setObjectName("Card")
        al = QVBoxLayout(add_card)
        al.setContentsMargins(16, 14, 16, 14)
        al.setSpacing(10)

        hdr = QLabel("Add a College, Coding, or AI Project")
        hdr.setObjectName("SectionTitle")
        al.addWidget(hdr)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        self.proj_name_input = QLineEdit()
        self.proj_name_input.setPlaceholderText("Project name (e.g., AI Study Assistant, Java Mini Project)...")
        self.proj_name_input.returnPressed.connect(self._add_project)
        row1.addWidget(self.proj_name_input, 1)

        cat_lbl = QLabel("Category:")
        cat_lbl.setObjectName("MutedText")
        row1.addWidget(cat_lbl)
        self.proj_category_combo = QComboBox()
        self.proj_category_combo.addItems(["AI / ML", "Python", "Java", "College", "Other"])
        row1.addWidget(self.proj_category_combo)

        self.add_proj_btn = QPushButton("Save Project")
        self.add_proj_btn.setObjectName("PrimaryButton")
        self.add_proj_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_proj_btn.clicked.connect(self._add_project)
        row1.addWidget(self.add_proj_btn)
        al.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.proj_folder_input = QLineEdit()
        self.proj_folder_input.setPlaceholderText("Optional folder path on your PC...")
        row2.addWidget(self.proj_folder_input, 1)

        browse_btn = QPushButton("Browse Folder")
        browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        browse_btn.clicked.connect(self._browse_project_folder)
        row2.addWidget(browse_btn)
        al.addLayout(row2)

        self.proj_notes_input = QLineEdit()
        self.proj_notes_input.setPlaceholderText("Short note or next milestone (optional)...")
        al.addWidget(self.proj_notes_input)
        layout.addWidget(add_card)

        self.projects_list_layout = QVBoxLayout()
        self.projects_list_layout.setSpacing(8)
        layout.addLayout(self.projects_list_layout)
        layout.addStretch()

        scroll.setWidget(container)
        return scroll

    # ------------------------------------------------------------------
    # Document Reader Handlers
    # ------------------------------------------------------------------

    def _browse_and_load_document(self) -> None:
        exts = " ".join(f"*{e}" for e in SUPPORTED_EXTENSIONS)
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Document (Read-Only)",
            "",
            f"Supported Documents ({exts});;All Files (*.*)",
        )
        if file_path:
            self.load_document(file_path)

    def load_document(self, file_path: str | Path) -> DocumentContent:
        doc = read_document(file_path)
        self._current_doc = doc if doc.ok else None
        has_doc = self._current_doc is not None and bool(doc.text.strip())
        self.doc_summarize_btn.setEnabled(has_doc)
        self.doc_explain_btn.setEnabled(has_doc)
        self.doc_quiz_btn.setEnabled(has_doc)
        self.doc_search_status_lbl.setText("")

        if not doc.ok:
            self.doc_meta_lbl.setText(doc.error_message)
            self.doc_preview.setPlainText("")
            return doc

        trunc_note = " (preview shortened)" if doc.truncated else ""
        self.doc_meta_lbl.setText(
            f"{doc.file_name}  ·  {doc.unit_label}  ·  {doc.word_count:,} words{trunc_note}  ·  Read-only (original safe)"
        )
        self.doc_preview.setPlainText(doc.text)
        self.ctx.db.log_activity(
            "Document Reader",
            "Opened document",
            "completed",
            f"{doc.file_name} ({doc.unit_label})",
        )
        self.activity_updated.emit()
        return doc

    def _search_current_document(self) -> None:
        if self._current_doc is None:
            self.doc_search_status_lbl.setText("Open a document first to search inside it.")
            return
        query = self.doc_search_input.text().strip()
        if not query:
            self.doc_search_status_lbl.setText("")
            return
        hits = search_document_text(self._current_doc.text, query, max_hits=10)
        if not hits:
            self.doc_search_status_lbl.setText(f"No matches found for '{query}'.")
            return
        preview = "\n".join(f"Line {ln}: {snippet[:120]}" for ln, snippet in hits[:5])
        extra = f"\n(+{len(hits) - 5} more matches)" if len(hits) > 5 else ""
        self.doc_search_status_lbl.setText(f"Found {len(hits)} match(es) for '{query}':\n{preview}{extra}")

    def _ask_ai_about_doc(self, mode: str) -> None:
        if self._current_doc is None:
            return
        prompt = build_document_ai_prompt(self._current_doc, mode=mode)
        self.open_chat_with_prompt.emit(prompt)

    # ------------------------------------------------------------------
    # My Projects Handlers
    # ------------------------------------------------------------------

    def _browse_project_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Project Folder")
        if folder:
            self.proj_folder_input.setText(folder)

    def _add_project(self) -> None:
        name = self.proj_name_input.text().strip()
        if not name:
            return
        self.ctx.db.create_project(
            name,
            category=self.proj_category_combo.currentText(),
            folder_path=self.proj_folder_input.text().strip(),
            notes=self.proj_notes_input.text().strip(),
        )
        self.ctx.db.log_activity("Projects", "Added project", "completed", name)
        self.proj_name_input.clear()
        self.proj_folder_input.clear()
        self.proj_notes_input.clear()
        self.refresh()
        self.activity_updated.emit()

    def _update_project_status(self, project_id: int, status: str) -> None:
        self.ctx.db.update_project_status(project_id, status)
        self.refresh()
        self.activity_updated.emit()

    def _open_project_folder(self, folder_path: str) -> None:
        path = Path(folder_path)
        if path.exists() and path.is_dir() and hasattr(os, "startfile"):
            os.startfile(str(path))  # type: ignore[attr-defined]

    def _delete_project(self, project_id: int) -> None:
        self.ctx.db.delete_project(project_id)
        self.refresh()
        self.activity_updated.emit()

    def refresh(self) -> None:
        while self.projects_list_layout.count():
            item = self.projects_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        projects = self.ctx.db.list_projects()
        self.projects_badge.setText(f"{len(projects)} project(s)")

        if not projects:
            empty = QLabel(
                "No saved projects yet! Add your AI, Python, Java, or college projects above to keep notes and folders in one place."
            )
            empty.setObjectName("MutedText")
            empty.setWordWrap(True)
            self.projects_list_layout.addWidget(empty)
            return

        for proj in projects:
            card = QFrame()
            card.setObjectName("Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(10)

            col = QVBoxLayout()
            col.setSpacing(3)
            name_lbl = QLabel(proj.name)
            name_lbl.setStyleSheet("font-weight: 600;")
            col.addWidget(name_lbl)

            meta_parts = [proj.category]
            if proj.notes:
                meta_parts.append(proj.notes)
            if proj.folder_path:
                meta_parts.append(f"Folder: {proj.folder_path}")
            meta_lbl = QLabel(" · ".join(meta_parts))
            meta_lbl.setObjectName("MutedText")
            meta_lbl.setWordWrap(True)
            col.addWidget(meta_lbl)
            row.addLayout(col, 1)

            status_combo = QComboBox()
            status_combo.addItems(["Active", "Paused", "Completed"])
            status_combo.setCurrentText(proj.status)
            status_combo.currentTextChanged.connect(
                lambda s, pid=proj.id: self._update_project_status(pid, s)
            )
            row.addWidget(status_combo)

            if proj.folder_path:
                open_btn = QPushButton("Open Folder")
                open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                open_btn.clicked.connect(
                    lambda _c=False, p=proj.folder_path: self._open_project_folder(p)
                )
                row.addWidget(open_btn)

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("DangerButton")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda _c=False, pid=proj.id: self._delete_project(pid))
            row.addWidget(del_btn)

            self.projects_list_layout.addWidget(card)
