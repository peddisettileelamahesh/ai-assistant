"""Browser Automation and Tab Management panel powered by Playwright."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from browser.browser_manager import BrowserActionResult
from browser.tab_manager import TabInfo


class _BrowserOpWorker(QObject):
    finished = Signal(object, object)  # BrowserActionResult | None, list[TabInfo] | None

    def __init__(self, fn) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        res, tabs = self._fn()
        self.finished.emit(res, tabs)


class BrowserPanelView(QWidget):
    """Live Playwright browser controller, web search, tab organizer, and screenshot tool."""

    activity_updated = Signal()

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._worker_thread: QThread | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        hdr = QHBoxLayout()
        title = QLabel("Browser Automation & Tab Manager (Playwright)")
        title.setObjectName("PageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.status_badge = QLabel("Browser Stopped")
        self.status_badge.setObjectName("BadgePhase")
        hdr.addWidget(self.status_badge)
        layout.addLayout(hdr)

        # Navigation & Search Bar
        nav_card = QFrame()
        nav_card.setObjectName("Card")
        nl = QVBoxLayout(nav_card)
        nl.setContentsMargins(16, 14, 16, 14)
        nl.setSpacing(10)

        top_row = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Enter website URL (e.g., https://github.com) or search query...")
        self.url_input.returnPressed.connect(self._open_url)
        top_row.addWidget(self.url_input, 1)

        go_btn = QPushButton("Open URL")
        go_btn.setObjectName("PrimaryButton")
        go_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        go_btn.clicked.connect(self._open_url)
        top_row.addWidget(go_btn)

        search_btn = QPushButton("Google Search")
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.clicked.connect(self._search_google)
        top_row.addWidget(search_btn)

        yt_btn = QPushButton("YouTube Search")
        yt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        yt_btn.clicked.connect(self._search_youtube)
        top_row.addWidget(yt_btn)
        nl.addLayout(top_row)

        ctrl_row = QHBoxLayout()
        launch_btn = QPushButton("Launch Browser")
        launch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        launch_btn.clicked.connect(self._launch_browser)
        ctrl_row.addWidget(launch_btn)

        new_tab_btn = QPushButton("+ New Tab")
        new_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_tab_btn.clicked.connect(self._new_tab)
        ctrl_row.addWidget(new_tab_btn)

        dedup_btn = QPushButton("Close Duplicate Tabs")
        dedup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        dedup_btn.clicked.connect(self._close_duplicates)
        ctrl_row.addWidget(dedup_btn)

        shot_btn = QPushButton("Screenshot")
        shot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        shot_btn.clicked.connect(self._take_screenshot)
        ctrl_row.addWidget(shot_btn)

        refresh_btn = QPushButton("Refresh Tabs")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self.refresh_tabs)
        ctrl_row.addWidget(refresh_btn)

        close_btn = QPushButton("Close Browser")
        close_btn.setObjectName("DangerButton")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self._close_browser)
        ctrl_row.addWidget(close_btn)
        ctrl_row.addStretch()
        nl.addLayout(ctrl_row)

        self.feedback_lbl = QLabel("Ready. Cossito never bypasses logins or CAPTCHAs.")
        self.feedback_lbl.setObjectName("MutedText")
        self.feedback_lbl.setWordWrap(True)
        nl.addWidget(self.feedback_lbl)
        layout.addWidget(nav_card)

        # Open Tabs List
        tabs_card = QFrame()
        tabs_card.setObjectName("Card")
        tl = QVBoxLayout(tabs_card)
        tl.setContentsMargins(16, 14, 16, 14)
        tl.setSpacing(10)

        t_hdr = QHBoxLayout()
        t_title = QLabel("Open Browser Tabs")
        t_title.setObjectName("SectionTitle")
        t_hdr.addWidget(t_title)
        t_hdr.addStretch()

        sw_btn = QPushButton("Switch to Selected")
        sw_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sw_btn.clicked.connect(self._switch_selected_tab)
        t_hdr.addWidget(sw_btn)

        cl_tab_btn = QPushButton("Close Selected Tab")
        cl_tab_btn.setObjectName("DangerButton")
        cl_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cl_tab_btn.clicked.connect(self._close_selected_tab)
        t_hdr.addWidget(cl_tab_btn)
        tl.addLayout(t_hdr)

        self.tabs_list = QListWidget()
        tl.addWidget(self.tabs_list, 1)
        layout.addWidget(tabs_card, 1)

    def _run_op(self, fn) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            self.feedback_lbl.setText("Another browser action is currently running...")
            return

        self.feedback_lbl.setText("Running verified browser operation...")
        thread = QThread()
        worker = _BrowserOpWorker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_op_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._worker_thread = thread
        thread.start()

    def _on_op_finished(self, res: BrowserActionResult | None, tabs: list[TabInfo] | None) -> None:
        self._worker_thread = None
        if res is not None:
            msg = res.summary
            if res.evidence:
                msg += f"  |  Evidence: {res.evidence}"
            if res.error_message:
                msg += f"  |  Note: {res.error_message}"
            self.feedback_lbl.setText(msg)
            self.ctx.db.log_activity(
                "Browser",
                res.summary[:60],
                "completed" if res.ok else "failed",
                res.evidence[:120],
            )
            self.activity_updated.emit()

        if tabs is not None:
            self._render_tabs(tabs)

    def _render_tabs(self, tabs: list[TabInfo]) -> None:
        self.tabs_list.clear()
        if tabs:
            self.status_badge.setText(f"Browser Active ({len(tabs)} tab{'s' if len(tabs) != 1 else ''})")
            self.status_badge.setObjectName("BadgeReady")
        else:
            self.status_badge.setText("Browser Stopped")
            self.status_badge.setObjectName("BadgePhase")
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)

        for t in tabs:
            prefix = "● " if t.active else "○ "
            item = QListWidgetItem(f"{prefix}[{t.index}] {t.title} — {t.url}")
            item.setData(Qt.ItemDataRole.UserRole, t.index)
            self.tabs_list.addItem(item)

    def _launch_browser(self) -> None:
        self._run_op(lambda: (self.ctx.browser_manager.launch(), self.ctx.tab_manager.list_tabs()))

    def _close_browser(self) -> None:
        self._run_op(lambda: (self.ctx.browser_manager.close_browser(), []))

    def _open_url(self) -> None:
        raw = self.url_input.text().strip()
        if not raw:
            return
        self._run_op(lambda: (self.ctx.browser_nav.open_url(raw), self.ctx.tab_manager.list_tabs()))

    def _search_google(self) -> None:
        q = self.url_input.text().strip()
        if not q:
            return
        self._run_op(
            lambda: (self.ctx.browser_nav.search_web(q, engine="google"), self.ctx.tab_manager.list_tabs())
        )

    def _search_youtube(self) -> None:
        q = self.url_input.text().strip()
        if not q:
            return
        self._run_op(
            lambda: (self.ctx.browser_nav.search_web(q, engine="youtube"), self.ctx.tab_manager.list_tabs())
        )

    def _new_tab(self) -> None:
        self._run_op(lambda: (self.ctx.tab_manager.new_tab(), self.ctx.tab_manager.list_tabs()))

    def _close_duplicates(self) -> None:
        self._run_op(lambda: (self.ctx.tab_manager.close_duplicate_tabs(), self.ctx.tab_manager.list_tabs()))

    def _take_screenshot(self) -> None:
        self._run_op(lambda: (self.ctx.browser_nav.take_screenshot(), self.ctx.tab_manager.list_tabs()))

    def refresh_tabs(self) -> None:
        self._run_op(lambda: (None, self.ctx.tab_manager.list_tabs()))

    def _switch_selected_tab(self) -> None:
        item = self.tabs_list.currentItem()
        if item is None:
            return
        idx = int(item.data(Qt.ItemDataRole.UserRole))
        self._run_op(lambda: (self.ctx.tab_manager.switch_tab(idx), self.ctx.tab_manager.list_tabs()))

    def _close_selected_tab(self) -> None:
        item = self.tabs_list.currentItem()
        if item is None:
            return
        idx = int(item.data(Qt.ItemDataRole.UserRole))
        self._run_op(lambda: (self.ctx.tab_manager.close_tab(idx), self.ctx.tab_manager.list_tabs()))

    def shutdown(self) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            self._worker_thread.quit()
            self._worker_thread.wait(1500)
        self.ctx.browser_manager.shutdown()
