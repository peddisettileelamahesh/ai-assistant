"""Sidebar navigation component listing all COSSITO AI workspace modules."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ui.components.avatar import CossitoAvatar


@dataclass(frozen=True)
class NavItem:
    """Descriptor for a sidebar navigation destination."""

    key: str
    label: str
    icon: str
    phase_tag: str = ""  # Empty means active in current build


NAV_ITEMS: list[NavItem] = [
    NavItem("home", "Home", "⌂"),
    NavItem("chat", "AI Chat", "◈"),
    NavItem("voice", "Voice Assistant", "◎"),
    NavItem("tasks", "Task Manager", "☑"),
    NavItem("browser", "Browser Automation", "⌘"),
    NavItem("social", "Social Media", "✦", "P6"),
    NavItem("career", "Career Intelligence", "▲"),
    NavItem("news", "Daily Technology News", "◉", "P6"),
    NavItem("projects", "My Projects", "▣"),
    NavItem("memory", "Memory", "◆"),
    NavItem("automation", "Automation Studio", "⚙", "P7"),
    NavItem("security", "Security Center", "⛨"),
    NavItem("settings", "Settings", "☰"),
]


class Sidebar(QFrame):
    """Left navigation rail with brand header and module selection."""

    page_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SidebarFrame")
        self.setFixedWidth(244)
        self._buttons: dict[str, QPushButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 16, 14, 14)
        root.setSpacing(12)

        # Brand header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        self.avatar = CossitoAvatar(size=40)
        brand_row.addWidget(self.avatar)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title_lbl = QLabel("COSSITO AI")
        title_lbl.setStyleSheet("font-size: 16px; font-weight: 700; letter-spacing: 0.6px;")
        subtitle_lbl = QLabel("Personal Companion")
        subtitle_lbl.setObjectName("MutedText")
        title_col.addWidget(title_lbl)
        title_col.addWidget(subtitle_lbl)
        brand_row.addLayout(title_col)
        brand_row.addStretch()
        root.addLayout(brand_row)

        # Scrollable nav list so smaller laptop viewports remain usable
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_container = QWidget()
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 4, 0, 4)
        nav_layout.setSpacing(4)

        for item in NAV_ITEMS:
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(4)

            btn = QPushButton(f"  {item.icon}   {item.label}")
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("active", False)
            btn.clicked.connect(lambda _checked=False, k=item.key: self.page_selected.emit(k))

            if item.phase_tag:
                btn_layout = QHBoxLayout(btn)
                btn_layout.setContentsMargins(10, 0, 10, 0)
                btn_layout.addStretch()
                tag = QLabel(item.phase_tag)
                tag.setObjectName("BadgePhase")
                tag.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                btn_layout.addWidget(tag)

            nav_layout.addWidget(btn)
            self._buttons[item.key] = btn

        nav_layout.addStretch()
        scroll.setWidget(nav_container)
        root.addWidget(scroll, 1)

        footer = QLabel("Phase 6 · Career Ready")
        footer.setObjectName("MutedText")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(footer)

    def set_active(self, key: str) -> None:
        """Highlight the active navigation button."""
        for k, btn in self._buttons.items():
            is_active = k == key
            btn.setProperty("active", is_active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
