"""Main application window coordinating sidebar, top status bar, and stacked pages."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from ui.browser_panel import BrowserPanelView
from ui.career_panel import CareerPanelView
from ui.chat_window import ChatView
from ui.components.module_status_view import (
    MemoryCenterView,
    UpcomingModuleView,
)
from ui.components.sidebar import Sidebar
from ui.dashboard import DashboardView
from ui.projects_panel import ProjectsPanelView
from ui.security_panel import SecurityCenterView
from ui.settings import SettingsView
from ui.styles.theme import get_stylesheet
from ui.task_panel import TaskPanelView
from ui.voice_panel import VoicePanelView


class MainWindow(QMainWindow):
    """Primary desktop shell for COSSITO AI."""

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle("COSSITO AI — Personal AI Assistant & Digital Companion")
        self.resize(1240, 780)
        self.setMinimumSize(960, 620)

        root_widget = QWidget()
        root_widget.setObjectName("RootContainer")
        self.setCentralWidget(root_widget)

        root_layout = QHBoxLayout(root_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Sidebar
        self.sidebar = Sidebar()
        self.sidebar.page_selected.connect(self.navigate_to)
        root_layout.addWidget(self.sidebar)

        # Right area: top status bar + stacked page area
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        top_bar = QFrame()
        top_bar.setObjectName("TopBarFrame")
        top_bar.setFixedHeight(50)
        tb_layout = QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(20, 0, 20, 0)

        self.page_status_lbl = QLabel("Home Dashboard")
        self.page_status_lbl.setStyleSheet("font-weight: 600; font-size: 14px;")
        tb_layout.addWidget(self.page_status_lbl)
        tb_layout.addStretch()

        self.top_badges_lbl = QLabel()
        self.top_badges_lbl.setObjectName("MutedText")
        tb_layout.addWidget(self.top_badges_lbl)

        self.emergency_top_btn = QPushButton("Emergency Stop")
        self.emergency_top_btn.setObjectName("DangerButton")
        self.emergency_top_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.emergency_top_btn.clicked.connect(self._on_top_emergency_clicked)
        tb_layout.addWidget(self.emergency_top_btn)
        right_col.addWidget(top_bar)

        # Non-blocking live reminder banner (hidden until a reminder is due)
        self._active_reminder_id: int | None = None
        self.reminder_banner = QFrame()
        self.reminder_banner.setObjectName("SurfacePanel")
        self.reminder_banner.setVisible(False)
        rb_layout = QHBoxLayout(self.reminder_banner)
        rb_layout.setContentsMargins(20, 8, 20, 8)
        rb_layout.setSpacing(10)
        self.reminder_banner_lbl = QLabel("")
        self.reminder_banner_lbl.setWordWrap(True)
        rb_layout.addWidget(self.reminder_banner_lbl, 1)

        rem_open_btn = QPushButton("Open Tasks")
        rem_open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rem_open_btn.clicked.connect(lambda: self.navigate_to("tasks"))
        rb_layout.addWidget(rem_open_btn)

        rem_dismiss_btn = QPushButton("Dismiss")
        rem_dismiss_btn.setObjectName("PrimaryButton")
        rem_dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rem_dismiss_btn.clicked.connect(self._dismiss_active_reminder)
        rb_layout.addWidget(rem_dismiss_btn)
        right_col.addWidget(self.reminder_banner)

        self.stack = QStackedWidget()
        right_col.addWidget(self.stack, 1)
        root_layout.addLayout(right_col, 1)

        # Instantiate core active views
        self.dashboard_view = DashboardView(ctx)
        self.chat_view = ChatView(ctx)
        self.voice_view = VoicePanelView(ctx)
        self.task_view = TaskPanelView(ctx)
        self.browser_view = BrowserPanelView(ctx)
        self.career_view = CareerPanelView(ctx)
        self.projects_view = ProjectsPanelView(ctx)
        self.memory_view = MemoryCenterView(ctx)
        self.security_view = SecurityCenterView(ctx)
        self.settings_view = SettingsView(ctx)

        self._pages: dict[str, tuple[str, QWidget]] = {
            "home": ("Home Dashboard", self.dashboard_view),
            "chat": ("AI Chat", self.chat_view),
            "voice": ("Voice Assistant", self.voice_view),
            "tasks": ("Tasks, Reminders & Study Planner", self.task_view),
            "browser": ("Browser Automation", self.browser_view),
            "social": (
                "Social Media Intelligence",
                UpcomingModuleView(
                    "Social Media Assistant",
                    "Scheduled · Phase 6",
                    "Authorized assistance for LinkedIn, GitHub, YouTube, X, and Instagram with strict approval gates.",
                    [
                        "Draft posts, captions, hashtags, and content calendars",
                        "Profile improvement analysis and tech post summaries",
                        "Explicit approval required before publishing or messaging",
                    ],
                ),
            ),
            "career": ("Career Intelligence & Skill Tracker", self.career_view),
            "news": (
                "Daily Technology News",
                UpcomingModuleView(
                    "Daily Technology Intelligence",
                    "Scheduled · Phase 6",
                    "Verified technology briefings across AI, Python, Java, SQL, Cloud, and Cybersecurity with source links.",
                    [
                        "Confirmed facts vs opinions clearly distinguished",
                        "Publication dates, source URLs, and practical activities",
                    ],
                ),
            ),
            "projects": ("My Projects & Document Reader", self.projects_view),
            "memory": ("Personal Memory", self.memory_view),
            "automation": (
                "Automation Studio",
                UpcomingModuleView(
                    "Automation Studio & Workflows",
                    "Scheduled · Phase 7",
                    "Combine verified desktop, browser, and document actions into repeatable user-approved routines.",
                    [
                        "Visual workflow builder with step-level risk checks",
                        "Strict outcome verification and error recovery",
                    ],
                ),
            ),
            "security": ("Security Center", self.security_view),
            "settings": ("Settings", self.settings_view),
        }

        for _key, (_title, widget) in self._pages.items():
            self.stack.addWidget(widget)
            if isinstance(widget, UpcomingModuleView):
                widget.open_chat_requested.connect(lambda: self.navigate_to("chat"))

        # Wire cross-view signals
        self.dashboard_view.navigate_requested.connect(self.navigate_to)
        self.dashboard_view.quick_command_submitted.connect(self._run_quick_command)
        self.chat_view.open_settings_requested.connect(lambda: self.navigate_to("settings"))
        self.chat_view.open_voice_requested.connect(lambda: self.navigate_to("voice"))
        self.chat_view.activity_updated.connect(self._on_data_updated)
        self.voice_view.activity_updated.connect(self._on_data_updated)
        self.task_view.activity_updated.connect(self._on_data_updated)
        self.task_view.open_chat_with_prompt.connect(self._run_quick_command)
        self.browser_view.activity_updated.connect(self._on_data_updated)
        self.career_view.activity_updated.connect(self._on_data_updated)
        self.career_view.open_chat_with_prompt.connect(self._run_quick_command)
        self.projects_view.activity_updated.connect(self._on_data_updated)
        self.projects_view.open_chat_with_prompt.connect(self._run_quick_command)
        self.memory_view.open_chat_requested.connect(self._open_saved_conversation)
        self.security_view.navigate_settings.connect(lambda: self.navigate_to("settings"))
        self.security_view.emergency_stop_triggered.connect(self._halt_all_workers)
        self.security_view.security_updated.connect(self._on_data_updated)
        self.settings_view.settings_changed.connect(self._on_data_updated)
        self.settings_view.theme_changed.connect(self.apply_theme)

        self.apply_theme(self.ctx.config_manager.config.theme)
        self.navigate_to("home")
        self._refresh_top_bar()

        # Check due reminders every 30 seconds while the app is open
        self._reminder_timer = QTimer(self)
        self._reminder_timer.setInterval(30_000)
        self._reminder_timer.timeout.connect(self._check_due_reminders)
        self._reminder_timer.start()
        self._check_due_reminders()

    def apply_theme(self, theme_name: str) -> None:
        self.setStyleSheet(get_stylesheet(theme_name))

    def navigate_to(self, key: str) -> None:
        if key not in self._pages:
            key = "home"
        title, widget = self._pages[key]
        self.stack.setCurrentWidget(widget)
        self.sidebar.set_active(key)
        self.page_status_lbl.setText(title)

        if key == "home":
            self.dashboard_view.refresh()
        elif key == "chat":
            self.chat_view.sync_config_controls()
            self.chat_view.refresh_conversation_list()
        elif key == "voice":
            self.voice_view.sync_from_config()
        elif key == "tasks":
            self.task_view.refresh()
        elif key == "browser":
            self.browser_view.refresh_tabs()
        elif key == "career":
            self.career_view.refresh()
        elif key == "projects":
            self.projects_view.refresh()
        elif key == "memory":
            self.memory_view.refresh()
        elif key == "security":
            self.security_view.refresh()
        elif key == "settings":
            self.settings_view.refresh()

    def _run_quick_command(self, text: str) -> None:
        self.navigate_to("chat")
        self.chat_view.start_new_chat()
        self.chat_view.send_message(text)

    def _open_saved_conversation(self, conversation_id: int) -> None:
        self.navigate_to("chat")
        self.chat_view.load_conversation(conversation_id)

    def _on_top_emergency_clicked(self) -> None:
        if self.ctx.permission_manager.emergency_locked:
            self.ctx.permission_manager.clear_emergency_stop()
        else:
            self.ctx.permission_manager.engage_emergency_stop()
            self._halt_all_workers()
        self.security_view.refresh()
        self._on_data_updated()

    def _halt_all_workers(self) -> None:
        self.chat_view.stop_generation()
        self.voice_view.interrupt_all()
        self.task_view.cancel_active_task()

    def _on_data_updated(self) -> None:
        self._refresh_top_bar()
        self.dashboard_view.refresh()
        self.chat_view.sync_config_controls()
        self.chat_view.refresh_conversation_list()
        self.voice_view.sync_from_config()
        self.task_view.refresh()
        self.security_view.refresh()
        self.settings_view.refresh()

    def _refresh_top_bar(self) -> None:
        cfg = self.ctx.config_manager.config
        active_model = cfg.gemini_model if cfg.ai_provider == "gemini" else cfg.ai_model
        prov_label = "Gemini" if cfg.ai_provider == "gemini" else "OpenAI"
        key_ok = self.ctx.secret_manager.get_active_key_status(cfg.ai_provider).configured
        key_txt = f"{prov_label} Connected" if key_ok else f"{prov_label} Key Missing"
        priv_txt = "  ·  Privacy Mode ON" if cfg.privacy_mode else ""
        lock_txt = "  ·  LOCKED" if self.ctx.permission_manager.emergency_locked else ""
        self.top_badges_lbl.setText(
            f"{active_model}  ·  {cfg.personality_mode.title()} Mode  ·  {cfg.language.upper()}  ·  {key_txt}{priv_txt}{lock_txt}"
        )
        self.emergency_top_btn.setText(
            "Resume Execution" if self.ctx.permission_manager.emergency_locked else "Emergency Stop"
        )

    def _check_due_reminders(self) -> None:
        if not self.ctx.config_manager.config.notifications_enabled:
            return
        due = self.ctx.db.get_due_reminders()
        if not due:
            return
        first = due[0]
        for rem in due:
            self.ctx.db.update_reminder_status(rem.id, "Triggered")
            self.ctx.db.log_activity(
                category="Reminder",
                action="Reminder triggered",
                status="completed",
                details=f"{rem.title} ({rem.remind_at})",
            )
        self._active_reminder_id = first.id
        extra = f" (+{len(due) - 1} more)" if len(due) > 1 else ""
        self.reminder_banner_lbl.setText(
            f"Reminder: {first.title} (scheduled {first.remind_at}){extra}"
        )
        self.reminder_banner.setVisible(True)
        self.task_view.refresh()

    def _dismiss_active_reminder(self) -> None:
        if self._active_reminder_id is not None:
            self.ctx.db.update_reminder_status(self._active_reminder_id, "Dismissed")
            self._active_reminder_id = None
        self.reminder_banner.setVisible(False)
        self.task_view.refresh()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._reminder_timer.stop()
        self.chat_view.shutdown_worker()
        self.voice_view.shutdown()
        self.task_view.shutdown()
        self.browser_view.shutdown()
        super().closeEvent(event)
