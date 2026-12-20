"""Qt Application entry wrapper for COSSITO AI."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.startup import build_app_context
from ui.main_window import MainWindow


def run(project_root: Path | None = None) -> int:
    """Create the Qt application, initialize services, and show MainWindow."""
    qt_app = QApplication.instance() or QApplication(sys.argv)
    qt_app.setApplicationName("COSSITO AI")
    qt_app.setOrganizationName("Cossito")

    ctx = build_app_context(project_root=project_root)
    window = MainWindow(ctx)
    window.show()
    return qt_app.exec()
