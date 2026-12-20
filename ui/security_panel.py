"""Interactive Security & Privacy Center with Emergency Stop, permission policies, encrypted vault, and audit log."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext


class SecurityCenterView(QWidget):
    """Full Phase 4 Security & Privacy control center."""

    navigate_settings = Signal()
    emergency_stop_triggered = Signal()
    security_updated = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 22, 24, 24)
        layout.setSpacing(14)

        # Header + Emergency Stop
        hdr = QHBoxLayout()
        title = QLabel("Security & Privacy Center")
        title.setObjectName("PageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.emergency_btn = QPushButton("Engage Emergency Stop")
        self.emergency_btn.setObjectName("DangerButton")
        self.emergency_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.emergency_btn.clicked.connect(self._toggle_emergency_stop)
        hdr.addWidget(self.emergency_btn)
        layout.addLayout(hdr)

        # 1. Credential & Privacy Mode Card
        cred_card = QFrame()
        cred_card.setObjectName("Card")
        cl = QHBoxLayout(cred_card)
        cl.setContentsMargins(18, 14, 18, 14)
        self.cred_info = QLabel()
        self.cred_info.setWordWrap(True)
        cl.addWidget(self.cred_info, 1)

        self.privacy_toggle_btn = QPushButton("Enable Privacy Mode")
        self.privacy_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.privacy_toggle_btn.clicked.connect(self._toggle_privacy_mode)
        cl.addWidget(self.privacy_toggle_btn)

        cfg_btn = QPushButton("API Key Settings")
        cfg_btn.setObjectName("PrimaryButton")
        cfg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cfg_btn.clicked.connect(self.navigate_settings.emit)
        cl.addWidget(cfg_btn)
        layout.addWidget(cred_card)

        # 2. Live Module Permissions & Access Controls
        perm_card = QFrame()
        perm_card.setObjectName("Card")
        pl = QVBoxLayout(perm_card)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.setSpacing(10)

        p_title = QLabel("Live Permission Controls & Risk Policy")
        p_title.setObjectName("SectionTitle")
        pl.addWidget(p_title)

        self.browser_perm_chk = QCheckBox("Allow Browser Automation (Playwright)")
        self.desktop_perm_chk = QCheckBox("Allow Desktop App & Window Control")
        self.files_perm_chk = QCheckBox("Allow File & Folder Operations (protected Windows folders remain blocked)")
        self.low_risk_auto_chk = QCheckBox("Auto-approve Level 1 (Low-Risk) actions; always ask for Levels 2 & 3")
        self.doc_upload_guard_chk = QCheckBox("Require explicit authorization before sending confidential documents to external AI")

        for chk in (
            self.browser_perm_chk,
            self.desktop_perm_chk,
            self.files_perm_chk,
            self.low_risk_auto_chk,
            self.doc_upload_guard_chk,
        ):
            chk.toggled.connect(self._save_permissions)
            pl.addWidget(chk)

        dom_row = QHBoxLayout()
        self.blocked_domains_input = QLineEdit()
        self.blocked_domains_input.setPlaceholderText(
            "Blocked domains (comma-separated, e.g., example.com, ads.site.org)"
        )
        dom_row.addWidget(self.blocked_domains_input, 1)

        self.allowed_roots_input = QLineEdit()
        self.allowed_roots_input.setPlaceholderText(
            "Optional Allowed File Roots (semicolon-separated; blank = user folders)"
        )
        dom_row.addWidget(self.allowed_roots_input, 1)

        save_rules_btn = QPushButton("Save Rules")
        save_rules_btn.setObjectName("PrimaryButton")
        save_rules_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_rules_btn.clicked.connect(self._save_domain_and_root_rules)
        dom_row.addWidget(save_rules_btn)
        pl.addLayout(dom_row)
        layout.addWidget(perm_card)

        # 3. Encrypted Local Vault (Fernet + Credential Manager / Windows DPAPI)
        vault_card = QFrame()
        vault_card.setObjectName("Card")
        vl = QVBoxLayout(vault_card)
        vl.setContentsMargins(18, 16, 18, 16)
        vl.setSpacing(10)

        v_hdr = QHBoxLayout()
        v_title = QLabel("Encrypted Local Vault (Confidential Notes)")
        v_title.setObjectName("SectionTitle")
        v_hdr.addWidget(v_title)
        v_hdr.addStretch()
        v_note = QLabel("Encrypted at rest · Never enters chat memory")
        v_note.setObjectName("MutedText")
        v_hdr.addWidget(v_note)
        vl.addLayout(v_hdr)

        v_form = QHBoxLayout()
        self.vault_key_input = QLineEdit()
        self.vault_key_input.setPlaceholderText("Label (e.g., GitHub Token Note)")
        v_form.addWidget(self.vault_key_input, 1)

        self.vault_val_input = QLineEdit()
        self.vault_val_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.vault_val_input.setPlaceholderText("Confidential value (encrypted locally)")
        v_form.addWidget(self.vault_val_input, 2)

        add_v_btn = QPushButton("Encrypt & Save")
        add_v_btn.setObjectName("PrimaryButton")
        add_v_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_v_btn.clicked.connect(self._add_vault_entry)
        v_form.addWidget(add_v_btn)
        vl.addLayout(v_form)

        self.vault_list = QListWidget()
        self.vault_list.setMaximumHeight(110)
        vl.addWidget(self.vault_list)

        v_actions = QHBoxLayout()
        reveal_btn = QPushButton("Reveal Selected")
        reveal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reveal_btn.clicked.connect(self._reveal_vault_entry)
        v_actions.addWidget(reveal_btn)

        del_v_btn = QPushButton("Delete Selected")
        del_v_btn.setObjectName("DangerButton")
        del_v_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_v_btn.clicked.connect(self._delete_vault_entry)
        v_actions.addWidget(del_v_btn)
        v_actions.addStretch()

        wipe_btn = QPushButton("Secure Wipe All Local Data")
        wipe_btn.setObjectName("DangerButton")
        wipe_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        wipe_btn.clicked.connect(self._secure_wipe_all)
        v_actions.addWidget(wipe_btn)
        vl.addLayout(v_actions)
        layout.addWidget(vault_card)

        # 4. Audited Activity History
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

        self.log_container = QWidget()
        self.log_layout = QVBoxLayout(self.log_container)
        self.log_layout.setContentsMargins(0, 0, 0, 0)
        self.log_layout.setSpacing(6)
        layout.addWidget(self.log_container)

        layout.addStretch()
        scroll.setWidget(content)
        outer.addWidget(scroll)

        self.refresh()

    def refresh(self) -> None:
        status = self.ctx.secret_manager.get_openai_key_status()
        cfg = self.ctx.config_manager.config
        locked = self.ctx.permission_manager.emergency_locked

        self.cred_info.setText(
            f"OpenAI API Key: {status.masked_preview}  (Source: {status.source})\n"
            f"Privacy Mode: {'ON (Chat persistence paused)' if cfg.privacy_mode else 'OFF'}  |  "
            f"Execution Lock: {'LOCKED (Emergency Stop)' if locked else 'Active under Policy'}"
        )
        self.privacy_toggle_btn.setText("Disable Privacy Mode" if cfg.privacy_mode else "Enable Privacy Mode")
        self.emergency_btn.setText("Resume Operations (Clear Stop)" if locked else "Engage Emergency Stop")

        for chk, val in (
            (self.browser_perm_chk, cfg.browser_automation_enabled),
            (self.desktop_perm_chk, cfg.desktop_control_enabled),
            (self.files_perm_chk, cfg.file_management_enabled),
            (self.low_risk_auto_chk, cfg.auto_approve_low_risk),
            (self.doc_upload_guard_chk, cfg.block_external_doc_uploads),
        ):
            chk.blockSignals(True)
            chk.setChecked(val)
            chk.blockSignals(False)

        self.blocked_domains_input.setText(", ".join(cfg.blocked_domains))
        self.allowed_roots_input.setText("; ".join(cfg.allowed_file_roots))

        self._refresh_vault_list()
        self._refresh_logs()

    def _refresh_vault_list(self) -> None:
        self.vault_list.clear()
        entries = self.ctx.privacy_manager.vault.read_entries()
        for name in sorted(entries.keys()):
            item = QListWidgetItem(f"🔒 {name}  —  [encrypted]")
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.vault_list.addItem(item)

    def _refresh_logs(self) -> None:
        while self.log_layout.count():
            item = self.log_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        logs = self.ctx.db.list_activity_logs(limit=35)
        if not logs:
            empty = QLabel("No security or activity events recorded.")
            empty.setObjectName("MutedText")
            self.log_layout.addWidget(empty)
            return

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

    def _toggle_emergency_stop(self) -> None:
        if self.ctx.permission_manager.emergency_locked:
            self.ctx.permission_manager.clear_emergency_stop()
        else:
            self.ctx.permission_manager.engage_emergency_stop()
            self.emergency_stop_triggered.emit()
        self.refresh()
        self.security_updated.emit()

    def _toggle_privacy_mode(self) -> None:
        new_state = not self.ctx.privacy_manager.is_privacy_mode()
        self.ctx.privacy_manager.set_privacy_mode(new_state)
        self.refresh()
        self.security_updated.emit()

    def _save_permissions(self) -> None:
        self.ctx.config_manager.update(
            browser_automation_enabled=self.browser_perm_chk.isChecked(),
            desktop_control_enabled=self.desktop_perm_chk.isChecked(),
            file_management_enabled=self.files_perm_chk.isChecked(),
            auto_approve_low_risk=self.low_risk_auto_chk.isChecked(),
            block_external_doc_uploads=self.doc_upload_guard_chk.isChecked(),
        )
        self.ctx.db.log_activity("Security", "Updated module permissions", "completed", "")
        self.security_updated.emit()

    def _save_domain_and_root_rules(self) -> None:
        domains = [d.strip().lower() for d in self.blocked_domains_input.text().split(",") if d.strip()]
        roots = [r.strip() for r in self.allowed_roots_input.text().split(";") if r.strip()]
        self.ctx.config_manager.update(blocked_domains=domains, allowed_file_roots=roots)
        self.ctx.db.log_activity(
            "Security",
            "Updated domain & file-root rules",
            "completed",
            f"Blocked domains={len(domains)}, Allowed roots={len(roots)}",
        )
        self.refresh()
        self.security_updated.emit()

    def _add_vault_entry(self) -> None:
        name = self.vault_key_input.text().strip()
        val = self.vault_val_input.text()
        if not name or not val:
            QMessageBox.warning(self, "Encrypted Vault", "Enter both a label and a confidential value.")
            return
        self.ctx.privacy_manager.vault.set_item(name, val)
        self.vault_key_input.clear()
        self.vault_val_input.clear()
        self.ctx.db.log_activity("Security", "Stored encrypted vault entry", "completed", f"Label: {name}")
        self.refresh()

    def _reveal_vault_entry(self) -> None:
        item = self.vault_list.currentItem()
        if item is None:
            return
        name = str(item.data(Qt.ItemDataRole.UserRole))
        val = self.ctx.privacy_manager.vault.read_entries().get(name, "")
        QMessageBox.information(self, f"Vault Entry: {name}", val or "(empty)")

    def _delete_vault_entry(self) -> None:
        item = self.vault_list.currentItem()
        if item is None:
            return
        name = str(item.data(Qt.ItemDataRole.UserRole))
        if self.ctx.privacy_manager.vault.delete_item(name):
            self.ctx.db.log_activity("Security", "Deleted vault entry", "completed", f"Label: {name}")
            self.refresh()

    def _secure_wipe_all(self) -> None:
        ans = QMessageBox.question(
            self,
            "Confirm Secure Wipe",
            "Securely wipe all saved chats, activity logs, screenshots, and encrypted vault entries?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            stats = self.ctx.privacy_manager.wipe_all_sensitive_local_data()
            QMessageBox.information(
                self,
                "Secure Wipe Completed",
                f"Removed {stats['conversations']} conversations, {stats['logs']} logs, and {stats['screenshots']} screenshots.",
            )
            self.refresh()
            self.security_updated.emit()

    def _clear_logs(self) -> None:
        self.ctx.db.clear_activity_logs()
        self.refresh()
