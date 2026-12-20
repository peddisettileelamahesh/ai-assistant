"""Modern dark navy and charcoal QSS stylesheets for COSSITO AI."""

from __future__ import annotations

PALETTES = {
    "dark_navy": {
        "bg_root": "#080C17",
        "bg_sidebar": "#0C1222",
        "bg_surface": "#11192E",
        "bg_card": "#151F38",
        "bg_card_alt": "#1A2744",
        "bg_input": "#0D1426",
        "border": "#243252",
        "border_hover": "#3B5284",
        "text_primary": "#EDF2F7",
        "text_secondary": "#94A3B8",
        "text_muted": "#64748B",
        "accent": "#4F7CFF",
        "accent_hover": "#638BFF",
        "accent_purple": "#7C5CFF",
        "accent_soft": "#1B2A52",
        "success": "#10B981",
        "warning": "#F59E0B",
        "danger": "#EF4444",
    },
    "charcoal_slate": {
        "bg_root": "#0D0F14",
        "bg_sidebar": "#13161E",
        "bg_surface": "#181C26",
        "bg_card": "#1E2330",
        "bg_card_alt": "#252B3B",
        "bg_input": "#12151C",
        "border": "#2E3547",
        "border_hover": "#46516B",
        "text_primary": "#F1F5F9",
        "text_secondary": "#9CA3AF",
        "text_muted": "#6B7280",
        "accent": "#5B7CFA",
        "accent_hover": "#748FFC",
        "accent_purple": "#8B5CF6",
        "accent_soft": "#222942",
        "success": "#10B981",
        "warning": "#F59E0B",
        "danger": "#EF4444",
    },
}


def get_stylesheet(theme_name: str = "dark_navy") -> str:
    """Return the full QSS stylesheet for the selected theme."""
    p = PALETTES.get(theme_name, PALETTES["dark_navy"])
    return f"""
    QMainWindow, QWidget#RootContainer {{
        background-color: {p['bg_root']};
        color: {p['text_primary']};
        font-family: "Segoe UI", "Nirmala UI", sans-serif;
        font-size: 13px;
    }}

    QWidget {{
        color: {p['text_primary']};
        font-family: "Segoe UI", "Nirmala UI", sans-serif;
    }}

    QFrame#SidebarFrame {{
        background-color: {p['bg_sidebar']};
        border-right: 1px solid {p['border']};
    }}

    QFrame#TopBarFrame {{
        background-color: {p['bg_sidebar']};
        border-bottom: 1px solid {p['border']};
    }}

    QFrame#Card, QFrame#GlassCard {{
        background-color: {p['bg_card']};
        border: 1px solid {p['border']};
        border-radius: 14px;
    }}

    QFrame#SurfacePanel {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border']};
        border-radius: 12px;
    }}

    QFrame#UserBubble {{
        background-color: {p['accent_soft']};
        border: 1px solid {p['accent']};
        border-radius: 14px;
    }}

    QFrame#AssistantBubble {{
        background-color: {p['bg_card']};
        border: 1px solid {p['border']};
        border-radius: 14px;
    }}

    QFrame#ErrorBubble {{
        background-color: #2A141B;
        border: 1px solid {p['danger']};
        border-radius: 14px;
    }}

    QLabel#PageTitle {{
        font-size: 22px;
        font-weight: 700;
        color: {p['text_primary']};
    }}

    QLabel#SectionTitle {{
        font-size: 15px;
        font-weight: 600;
        color: {p['text_primary']};
    }}

    QLabel#MutedText {{
        color: {p['text_secondary']};
        font-size: 12px;
    }}

    QLabel#BadgeReady {{
        background-color: #0F2E27;
        color: {p['success']};
        border: 1px solid #165B4A;
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel#BadgeWarning {{
        background-color: #2E220F;
        color: {p['warning']};
        border: 1px solid #664917;
        border-radius: 10px;
        padding: 3px 10px;
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel#BadgePhase {{
        background-color: {p['bg_card_alt']};
        color: {p['text_secondary']};
        border: 1px solid {p['border']};
        border-radius: 9px;
        padding: 2px 8px;
        font-size: 10px;
        font-weight: 600;
    }}

    QPushButton {{
        background-color: {p['bg_card_alt']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 9px;
        padding: 8px 14px;
        font-weight: 500;
    }}

    QPushButton:hover {{
        background-color: {p['accent_soft']};
        border-color: {p['border_hover']};
    }}

    QPushButton:disabled {{
        color: {p['text_muted']};
        background-color: {p['bg_surface']};
        border-color: {p['border']};
    }}

    QPushButton#PrimaryButton {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: 1px solid {p['accent']};
        font-weight: 600;
    }}

    QPushButton#PrimaryButton:hover {{
        background-color: {p['accent_hover']};
        border-color: {p['accent_hover']};
    }}

    QPushButton#DangerButton {{
        background-color: #3B1820;
        color: #FCA5A5;
        border: 1px solid #7F1D1D;
        font-weight: 600;
    }}

    QPushButton#DangerButton:hover {{
        background-color: #511E29;
        border-color: {p['danger']};
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 10px;
        text-align: left;
        padding: 9px 12px;
        color: {p['text_secondary']};
        font-size: 13px;
        font-weight: 500;
    }}

    QPushButton#NavButton:hover {{
        background-color: {p['bg_card']};
        color: {p['text_primary']};
    }}

    QPushButton#NavButton[active="true"] {{
        background-color: {p['accent_soft']};
        border: 1px solid {p['accent']};
        color: #FFFFFF;
        font-weight: 600;
    }}

    QPushButton#PillButton {{
        background-color: {p['bg_surface']};
        border: 1px solid {p['border']};
        border-radius: 15px;
        padding: 5px 12px;
        color: {p['text_secondary']};
        font-size: 12px;
    }}

    QPushButton#PillButton:hover {{
        border-color: {p['border_hover']};
        color: {p['text_primary']};
    }}

    QPushButton#PillButton[active="true"] {{
        background-color: {p['accent_soft']};
        border: 1px solid {p['accent']};
        color: #FFFFFF;
        font-weight: 600;
    }}

    QLineEdit, QPlainTextEdit, QTextEdit, QComboBox {{
        background-color: {p['bg_input']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        padding: 8px 12px;
        selection-background-color: {p['accent']};
    }}

    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{
        border-color: {p['accent']};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {p['bg_card']};
        color: {p['text_primary']};
        border: 1px solid {p['border']};
        selection-background-color: {p['accent_soft']};
    }}

    QListWidget {{
        background-color: transparent;
        border: none;
        outline: none;
    }}

    QListWidget::item {{
        background-color: transparent;
        border-radius: 8px;
        padding: 8px 10px;
        margin-bottom: 3px;
        color: {p['text_secondary']};
    }}

    QListWidget::item:hover {{
        background-color: {p['bg_card']};
        color: {p['text_primary']};
    }}

    QListWidget::item:selected {{
        background-color: {p['accent_soft']};
        color: #FFFFFF;
        border: 1px solid {p['accent']};
    }}

    QProgressBar {{
        background-color: {p['bg_input']};
        border: 1px solid {p['border']};
        border-radius: 5px;
        height: 8px;
        text-align: center;
    }}

    QProgressBar::chunk {{
        background-color: {p['accent']};
        border-radius: 4px;
    }}

    QCheckBox {{
        spacing: 8px;
        color: {p['text_primary']};
    }}

    QScrollArea {{
        background-color: transparent;
        border: none;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {p['border']};
        border-radius: 4px;
        min-height: 28px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {p['border_hover']};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
