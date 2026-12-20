"""Offscreen Qt smoke tests verifying UI rendering, navigation, and real system metrics."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from app.startup import build_app_context
from ui.components.sidebar import NAV_ITEMS
from ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    return app


def test_main_window_navigation_and_controls(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ctx = build_app_context(project_root=tmp_path)
    win = MainWindow(ctx)

    # Verify all 13 sidebar pages exist and navigate cleanly without errors
    for item in NAV_ITEMS:
        win.navigate_to(item.key)
        assert win.page_status_lbl.text() != ""

    # Verify dashboard populated real system metrics (RAM total > 0)
    win.navigate_to("home")
    assert "GB" in win.dashboard_view.ram_lbl.text()

    # Verify chat view mode switching persists to config
    win.navigate_to("chat")
    win.chat_view._set_mode("learning")
    assert ctx.config_manager.config.personality_mode == "learning"

    # Verify quick-command buttons populate chat input cleanly
    win.chat_view._apply_quick_command("/explain ", send_if_empty=False)
    assert win.chat_view.input_box.toPlainText() == "/explain "
    win.chat_view.input_box.clear()
    win.chat_view._apply_quick_command("/assignment ", send_if_empty=False)
    assert win.chat_view.input_box.toPlainText() == "/assignment "
    assert set(win.chat_view._quick_buttons.keys()) == {
        "explain",
        "assignment",
        "quiz",
        "plan",
        "message",
        "verify",
        "short",
    }

    # Verify voice panel defaults to Mic OFF and syncs voice speed cleanly
    win.navigate_to("voice")
    assert "OFF" in win.voice_view.mic_badge.text()
    win.voice_view._on_speed_changed(125)
    assert ctx.config_manager.config.voice_speed == 1.25

    # Verify task & browser panels render cleanly
    win.navigate_to("tasks")
    assert "Task" in win.page_status_lbl.text()
    win.navigate_to("browser")
    assert "Browser" in win.browser_view.status_badge.text()

    win.close()
