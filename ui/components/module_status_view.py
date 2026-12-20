"""Views for Memory, Security Center, and upcoming Phase 2-7 modules."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext


class MemoryCenterView(QWidget):
    """View and manage real persisted SQLite conversation memory."""

    open_chat_requested = Signal(int)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        hdr = QHBoxLayout()
        title = QLabel("Personal Memory & Conversation Archive")
        title.setObjectName("PageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        clear_btn = QPushButton("Clear All History")
        clear_btn.setObjectName("DangerButton")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_all)
        hdr.addWidget(clear_btn)
        layout.addLayout(hdr)

        self.summary_lbl = QLabel()
        self.summary_lbl.setObjectName("MutedText")
        self.summary_lbl.setWordWrap(True)
        layout.addWidget(self.summary_lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        scroll.setWidget(self.list_container)
        layout.addWidget(scroll, 1)

        self.refresh()

    def refresh(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        cfg = self.ctx.config_manager.config
        convs = self.ctx.db.list_conversations(limit=50)
        self.summary_lbl.setText(
            f"Stored conversations: {len(convs)}  |  "
            f"Persistence: {'Disabled (Privacy Mode)' if cfg.privacy_mode or not cfg.memory_enabled else 'Active (Local SQLite)'}. "
            "Secrets and API keys are never stored in conversation memory. Semantic vector memory arrives in Phase 5."
        )

        if not convs:
            empty = QLabel("No saved conversations yet. Start chatting in AI Chat to create your history.")
            empty.setObjectName("MutedText")
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            return

        for conv in convs:
            card = QFrame()
            card.setObjectName("Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            info = QVBoxLayout()
            t_lbl = QLabel(conv.title)
            t_lbl.setObjectName("SectionTitle")
            m_lbl = QLabel(f"Mode: {conv.mode.title()}  ·  Language: {conv.language.upper()}  ·  Updated: {conv.updated_at}")
            m_lbl.setObjectName("MutedText")
            info.addWidget(t_lbl)
            info.addWidget(m_lbl)
            row.addLayout(info, 1)

            open_btn = QPushButton("Open")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.clicked.connect(lambda _c=False, cid=conv.id: self.open_chat_requested.emit(cid))
            row.addWidget(open_btn)

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("DangerButton")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda _c=False, cid=conv.id: self._delete_one(cid))
            row.addWidget(del_btn)
            self.list_layout.addWidget(card)

        self.list_layout.addStretch()

    def _delete_one(self, conversation_id: int) -> None:
        self.ctx.db.delete_conversation(conversation_id)
        self.ctx.db.log_activity("Memory", "Deleted conversation", "completed", f"ID {conversation_id}")
        self.refresh()

    def _clear_all(self) -> None:
        reply = QMessageBox.question(
            self,
            "Confirm Clear History",
            "Delete all saved conversations from local SQLite storage?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            count = self.ctx.db.clear_all_conversations()
            self.ctx.db.log_activity("Memory", "Cleared conversation history", "completed", f"{count} deleted")
            self.refresh()


class SecurityCenterView(QWidget):
    """Real security status, Credential Manager check, and audited activity log viewer."""

    navigate_settings = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        title = QLabel("Security & Privacy Center")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # Credential status card
        cred_card = QFrame()
        cred_card.setObjectName("Card")
        cl = QHBoxLayout(cred_card)
        cl.setContentsMargins(18, 14, 18, 14)
        self.cred_info = QLabel()
        self.cred_info.setWordWrap(True)
        cl.addWidget(self.cred_info, 1)
        cfg_btn = QPushButton("Manage Keys in Settings")
        cfg_btn.setObjectName("PrimaryButton")
        cfg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cfg_btn.clicked.connect(self.navigate_settings.emit)
        cl.addWidget(cfg_btn)
        layout.addWidget(cred_card)

        # Permission levels overview (Phase 4 architecture)
        perm_card = QFrame()
        perm_card.setObjectName("Card")
        pl = QVBoxLayout(perm_card)
        pl.setContentsMargins(18, 14, 18, 14)
        p_title = QLabel("Security Policy & Risk Tiers")
        p_title.setObjectName("SectionTitle")
        pl.addWidget(p_title)
        p_body = QLabel(
            "• Level 1 (Low Risk): Conversation, reading authorized files, public browsing.\n"
            "• Level 2 (Moderate Risk): Modifying documents, moving files, changing settings (requires confirmation).\n"
            "• Level 3 (High Risk): Deleting data, external communications, sensitive forms, system commands (explicit confirmation required).\n"
            "Note: Full interactive permission prompts activate alongside desktop/browser automation in Phases 3–4."
        )
        p_body.setWordWrap(True)
        p_body.setObjectName("MutedText")
        pl.addWidget(p_body)
        layout.addWidget(perm_card)

        # Audit log section
        log_hdr = QHBoxLayout()
        l_title = QLabel("Audited Activity History")
        l_title.setObjectName("SectionTitle")
        log_hdr.addWidget(l_title)
        log_hdr.addStretch()
        clear_logs_btn = QPushButton("Clear Logs")
        clear_logs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_logs_btn.clicked.connect(self._clear_logs)
        log_hdr.addWidget(clear_logs_btn)
        layout.addLayout(log_hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.log_container = QWidget()
        self.log_layout = QVBoxLayout(self.log_container)
        self.log_layout.setContentsMargins(0, 0, 0, 0)
        self.log_layout.setSpacing(6)
        scroll.setWidget(self.log_container)
        layout.addWidget(scroll, 1)

        self.refresh()

    def refresh(self) -> None:
        status = self.ctx.secret_manager.get_openai_key_status()
        cfg = self.ctx.config_manager.config
        self.cred_info.setText(
            f"OpenAI API Key: {status.masked_preview}  (Source: {status.source})\n"
            f"Privacy Mode: {'ON (Chat persistence paused)' if cfg.privacy_mode else 'OFF'}"
        )

        while self.log_layout.count():
            item = self.log_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        logs = self.ctx.db.list_activity_logs(limit=40)
        if not logs:
            empty = QLabel("No security or activity events recorded.")
            empty.setObjectName("MutedText")
            self.log_layout.addWidget(empty)
        else:
            for entry in logs:
                row = QFrame()
                row.setObjectName("SurfacePanel")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(12, 8, 12, 8)
                text = f"{entry.created_at}  |  [{entry.category}] {entry.action}"
                if entry.details:
                    text += f" — {entry.details}"
                lbl = QLabel(text)
                lbl.setWordWrap(True)
                rl.addWidget(lbl, 1)
                badge = QLabel(entry.status)
                badge.setObjectName("BadgeReady" if entry.status == "completed" else "BadgeWarning")
                rl.addWidget(badge)
                self.log_layout.addWidget(row)
        self.log_layout.addStretch()

    def _clear_logs(self) -> None:
        self.ctx.db.clear_activity_logs()
        self.refresh()


class UpcomingModuleView(QWidget):
    """Honest status view for modules scheduled in upcoming development phases."""

    open_chat_requested = Signal()

    def __init__(
        self,
        title: str,
        phase_label: str,
        description: str,
        planned_capabilities: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)

        hdr = QHBoxLayout()
        title_lbl = QLabel(title)
        title_lbl.setObjectName("PageTitle")
        hdr.addWidget(title_lbl)
        hdr.addStretch()
        badge = QLabel(phase_label)
        badge.setObjectName("BadgeWarning")
        hdr.addWidget(badge)
        layout.addLayout(hdr)

        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 18, 20, 18)
        cl.setSpacing(10)

        desc_lbl = QLabel(description)
        desc_lbl.setWordWrap(True)
        cl.addWidget(desc_lbl)

        cap_hdr = QLabel("Planned Capabilities (not yet active in Phase 1):")
        cap_hdr.setObjectName("SectionTitle")
        cl.addWidget(cap_hdr)

        for cap in planned_capabilities:
            item = QLabel(f"  • {cap}")
            item.setObjectName("MutedText")
            item.setWordWrap(True)
            cl.addWidget(item)

        btn_row = QHBoxLayout()
        btn = QPushButton("Discuss or Plan in AI Chat")
        btn.setObjectName("PrimaryButton")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self.open_chat_requested.emit)
        btn_row.addWidget(btn)
        btn_row.addStretch()
        cl.addLayout(btn_row)

        layout.addWidget(card)
        layout.addStretch()
