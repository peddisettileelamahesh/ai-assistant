"""Home dashboard view for COSSITO AI."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from language.language_manager import LanguageManager
from ui.components.avatar import CossitoAvatar


class DashboardView(QWidget):
    """Main home view with greeting, quick command bar, live system telemetry, and activity."""

    navigate_requested = Signal(str)
    quick_command_submitted = Signal(str)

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
        layout.setSpacing(18)

        # Hero Card
        hero = QFrame()
        hero.setObjectName("Card")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(22, 20, 22, 20)
        hero_layout.setSpacing(18)

        self.hero_avatar = CossitoAvatar(size=84)
        hero_layout.addWidget(self.hero_avatar)

        hero_text_col = QVBoxLayout()
        hero_text_col.setSpacing(6)

        greet_row = QHBoxLayout()
        self.greeting_lbl = QLabel()
        self.greeting_lbl.setObjectName("PageTitle")
        greet_row.addWidget(self.greeting_lbl)
        greet_row.addStretch()
        self.api_badge = QLabel()
        greet_row.addWidget(self.api_badge)
        hero_text_col.addLayout(greet_row)

        self.subtitle_lbl = QLabel()
        self.subtitle_lbl.setObjectName("MutedText")
        self.subtitle_lbl.setWordWrap(True)
        hero_text_col.addWidget(self.subtitle_lbl)

        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(10)
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText(
            "Ask Cossito in English or తెలుగు (e.g., '/explain recursion', '/assignment ...', or 'నమస్కారం కోసిటో')..."
        )
        self.command_input.returnPressed.connect(self._submit_quick_command)
        cmd_row.addWidget(self.command_input, 1)

        self.send_btn = QPushButton("Ask Cossito")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self._submit_quick_command)
        cmd_row.addWidget(self.send_btn)

        self.voice_btn = QPushButton("Voice Assistant")
        self.voice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.voice_btn.clicked.connect(lambda: self.navigate_requested.emit("voice"))
        cmd_row.addWidget(self.voice_btn)

        hero_text_col.addLayout(cmd_row)

        # Quick prompt chips
        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        for label, prompt in (
            ("AI Roadmap", "/plan build a practical roadmap to master AI from Python & Java"),
            ("Telugu Greeting", "నమస్కారం కోసిటో! ఈ రోజు నేను AI లో కొత్తగా ఏమి నేర్చుకోవచ్చు?"),
            ("Explain Recursion", "/explain recursion with a simple Java & Python example"),
        ):
            chip = QPushButton(label)
            chip.setObjectName("PillButton")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, p=prompt: self.quick_command_submitted.emit(p))
            chips_row.addWidget(chip)
        chips_row.addStretch()
        hero_text_col.addLayout(chips_row)

        hero_layout.addLayout(hero_text_col, 1)
        layout.addWidget(hero)

        # Configuration notice banner when API key is missing
        self.setup_banner = QFrame()
        self.setup_banner.setObjectName("SurfacePanel")
        banner_layout = QHBoxLayout(self.setup_banner)
        banner_layout.setContentsMargins(16, 12, 16, 12)
        banner_msg = QLabel(
            "OpenAI API key is not configured yet. Connect your key in Settings (stored securely in Windows Credential Manager) to start live AI conversations."
        )
        banner_msg.setWordWrap(True)
        banner_layout.addWidget(banner_msg, 1)
        setup_btn = QPushButton("Configure API Key")
        setup_btn.setObjectName("PrimaryButton")
        setup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        setup_btn.clicked.connect(lambda: self.navigate_requested.emit("settings"))
        banner_layout.addWidget(setup_btn)
        layout.addWidget(self.setup_banner)

        # Grid of real dashboard cards
        grid = QGridLayout()
        grid.setSpacing(16)

        # Card 1: Real System Telemetry
        sys_card = QFrame()
        sys_card.setObjectName("Card")
        sys_layout = QVBoxLayout(sys_card)
        sys_layout.setContentsMargins(18, 16, 18, 16)
        sys_layout.setSpacing(10)

        sys_hdr = QHBoxLayout()
        sys_title = QLabel("Windows System Health")
        sys_title.setObjectName("SectionTitle")
        sys_hdr.addWidget(sys_title)
        sys_hdr.addStretch()
        self.sys_health_lbl = QLabel("Checking...")
        self.sys_health_lbl.setObjectName("BadgeReady")
        sys_hdr.addWidget(self.sys_health_lbl)
        sys_layout.addLayout(sys_hdr)

        self.cpu_lbl, self.cpu_bar = self._create_metric_row("CPU Usage", sys_layout)
        self.ram_lbl, self.ram_bar = self._create_metric_row("Memory (RAM)", sys_layout)
        self.disk_lbl, self.disk_bar = self._create_metric_row("Storage", sys_layout)

        self.sys_meta_lbl = QLabel("")
        self.sys_meta_lbl.setObjectName("MutedText")
        self.sys_meta_lbl.setWordWrap(True)
        sys_layout.addWidget(self.sys_meta_lbl)
        sys_layout.addStretch()
        grid.addWidget(sys_card, 0, 0)

        # Card 2: Recent Audited Activities (from SQLite)
        act_card = QFrame()
        act_card.setObjectName("Card")
        act_layout = QVBoxLayout(act_card)
        act_layout.setContentsMargins(18, 16, 18, 16)
        act_layout.setSpacing(10)

        act_hdr = QHBoxLayout()
        act_title = QLabel("Recent Activity Log")
        act_title.setObjectName("SectionTitle")
        act_hdr.addWidget(act_title)
        act_hdr.addStretch()
        open_sec_btn = QPushButton("Security Center")
        open_sec_btn.setObjectName("PillButton")
        open_sec_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_sec_btn.clicked.connect(lambda: self.navigate_requested.emit("security"))
        act_hdr.addWidget(open_sec_btn)
        act_layout.addLayout(act_hdr)

        self.activity_list_layout = QVBoxLayout()
        self.activity_list_layout.setSpacing(6)
        act_layout.addLayout(self.activity_list_layout)
        act_layout.addStretch()
        grid.addWidget(act_card, 0, 1)

        # Card 3: Active Capabilities & Honest Phase Status
        status_card = QFrame()
        status_card.setObjectName("Card")
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(18, 16, 18, 16)
        status_layout.setSpacing(8)
        st_title = QLabel("Assistant Configuration & Roadmap")
        st_title.setObjectName("SectionTitle")
        status_layout.addWidget(st_title)

        self.active_config_lbl = QLabel()
        self.active_config_lbl.setWordWrap(True)
        self.active_config_lbl.setObjectName("MutedText")
        status_layout.addWidget(self.active_config_lbl)

        roadmap = QLabel(
            "• Phase 1–3 (Active): Modern UI, OpenAI Responses API chat, English & తెలుగు voice + text, "
            "Playwright browser & tab automation, Windows app/file control, and verified step execution.\n"
            "• Phase 4 (Active): Security & Privacy Center with Emergency Stop, live module & domain permissions, "
            "secret leak prevention, encrypted local vault (Fernet + DPAPI/Credential Manager), and secure data wipe.\n"
            "• Phase 5–7 (Upcoming): Personal task reminders, document intelligence, career & tech news, Automation Studio."
        )
        roadmap.setWordWrap(True)
        roadmap.setStyleSheet("line-height: 1.45;")
        status_layout.addWidget(roadmap)
        status_layout.addStretch()
        grid.addWidget(status_card, 1, 0, 1, 2)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

        self._sys_timer = QTimer(self)
        self._sys_timer.setInterval(3000)
        self._sys_timer.timeout.connect(self.refresh_system_metrics)
        self._sys_timer.start()

        self.refresh()

    @staticmethod
    def _create_metric_row(title: str, parent_layout: QVBoxLayout) -> tuple[QLabel, QProgressBar]:
        row = QHBoxLayout()
        name_lbl = QLabel(title)
        val_lbl = QLabel("0%")
        val_lbl.setObjectName("MutedText")
        row.addWidget(name_lbl)
        row.addStretch()
        row.addWidget(val_lbl)
        parent_layout.addLayout(row)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        parent_layout.addWidget(bar)
        return val_lbl, bar

    def _submit_quick_command(self) -> None:
        text = self.command_input.text().strip()
        if not text:
            return
        self.command_input.clear()
        self.quick_command_submitted.emit(text)

    def refresh(self) -> None:
        """Refresh greeting, API status, system telemetry, and recent activities."""
        cfg = self.ctx.config_manager.config
        hour = datetime.now().hour
        greet, sub = LanguageManager.get_greeting(cfg.language, hour, cfg.user_name)
        self.greeting_lbl.setText(greet)
        self.subtitle_lbl.setText(sub)

        key_status = self.ctx.secret_manager.get_active_key_status(cfg.ai_provider)
        prov_label = "Gemini" if cfg.ai_provider == "gemini" else "OpenAI"
        active_model = cfg.gemini_model if cfg.ai_provider == "gemini" else cfg.ai_model
        if key_status.configured:
            self.api_badge.setText(f"{prov_label} Ready · {active_model}")
            self.api_badge.setObjectName("BadgeReady")
            self.setup_banner.setVisible(False)
        else:
            self.api_badge.setText(f"{prov_label} Key Required")
            self.api_badge.setObjectName("BadgeWarning")
            self.setup_banner.setVisible(True)
        self.api_badge.style().unpolish(self.api_badge)
        self.api_badge.style().polish(self.api_badge)

        self.active_config_lbl.setText(
            f"Model: {cfg.ai_model}  |  Mode: {cfg.personality_mode.title()}  |  "
            f"Language: {cfg.language.upper()}  |  "
            f"History: {'Paused (Privacy Mode)' if cfg.privacy_mode or not cfg.memory_enabled else 'Enabled (SQLite)'}"
        )

        self.refresh_system_metrics()
        self.refresh_activities()

    def refresh_system_metrics(self) -> None:
        snap = self.ctx.system_monitor.get_snapshot()
        self.cpu_lbl.setText(f"{snap.cpu_percent:.1f}%")
        self.cpu_bar.setValue(int(min(100, snap.cpu_percent)))

        self.ram_lbl.setText(f"{snap.ram_used_gb:.1f} / {snap.ram_total_gb:.1f} GB ({snap.ram_percent:.0f}%)")
        self.ram_bar.setValue(int(min(100, snap.ram_percent)))

        self.disk_lbl.setText(f"{snap.disk_used_gb:.0f} / {snap.disk_total_gb:.0f} GB ({snap.disk_percent:.0f}%)")
        self.disk_bar.setValue(int(min(100, snap.disk_percent)))

        bat_part = (
            f"Battery: {snap.battery_percent:.0f}% ({'Charging' if snap.battery_plugged else 'On Battery'})"
            if snap.battery_percent is not None
            else "Power: AC / Desktop"
        )
        self.sys_meta_lbl.setText(f"{snap.os_summary}  ·  {bat_part}  ·  Uptime: {snap.uptime_hours:.1f}h")
        self.sys_health_lbl.setText(snap.health_label)

    def refresh_activities(self) -> None:
        while self.activity_list_layout.count():
            item = self.activity_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        logs = self.ctx.db.list_activity_logs(limit=6)
        if not logs:
            empty = QLabel("No activity recorded yet.")
            empty.setObjectName("MutedText")
            self.activity_list_layout.addWidget(empty)
            return

        for entry in logs:
            row = QFrame()
            row.setObjectName("SurfacePanel")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 7, 10, 7)
            lbl = QLabel(f"[{entry.category}] {entry.action} — {entry.details}" if entry.details else f"[{entry.category}] {entry.action}")
            lbl.setWordWrap(True)
            rl.addWidget(lbl, 1)
            status_lbl = QLabel(entry.status)
            status_lbl.setObjectName("BadgeReady" if entry.status == "completed" else "BadgeWarning")
            rl.addWidget(status_lbl)
            self.activity_list_layout.addWidget(row)
