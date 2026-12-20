"""Tests for Phase 5 Personal Tasks, Reminders, Daily Study Planner, and UI integration."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from app.startup import build_app_context
from core.study_planner import build_ai_plan_prompt, build_daily_study_plan
from memory.database import DatabaseManager
from ui.main_window import MainWindow


def test_personal_tasks_crud_and_ordering(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")

    t_low = db.create_personal_task(
        "Organize notes", category="Personal", priority="Low", est_minutes=20
    )
    t_high_due = db.create_personal_task(
        "Java assignment",
        category="Assignment",
        priority="High",
        due_date="2026-12-20",
        est_minutes=60,
    )
    t_med_soon = db.create_personal_task(
        "Python lab quiz prep",
        category="Study",
        priority="Medium",
        due_date="2026-12-19",
        est_minutes=45,
    )

    all_tasks = db.list_personal_tasks("all")
    assert [t.id for t in all_tasks] == [t_med_soon.id, t_high_due.id, t_low.id]

    db.set_personal_task_completed(t_med_soon.id, True)
    assert len(db.list_personal_tasks("pending")) == 2
    assert len(db.list_personal_tasks("completed")) == 1

    db.delete_personal_task(t_low.id)
    assert len(db.list_personal_tasks("all")) == 2


def test_reminders_crud_and_due_detection(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")

    r_due = db.create_reminder("Submit Python record", "2026-12-18 10:00")
    r_future = db.create_reminder("Revise AI notes", "2026-12-20 18:00")

    due_now = db.get_due_reminders("2026-12-18 12:00")
    assert [r.id for r in due_now] == [r_due.id]

    db.update_reminder_status(r_due.id, "Triggered")
    assert db.get_due_reminders("2026-12-18 12:00") == []

    db.update_reminder_status(r_due.id, "Dismissed")
    active = db.list_reminders(include_dismissed=False)
    assert [r.id for r in active] == [r_future.id]
    assert len(db.list_reminders(include_dismissed=True)) == 2

    with pytest.raises(ValueError):
        db.update_reminder_status(r_future.id, "Unknown")


def test_daily_study_planner_breaks_and_overflow(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")

    empty_plan = build_daily_study_plan([], available_minutes=120)
    assert empty_plan.blocks == []
    assert "No pending tasks" in empty_plan.summary_text

    db.create_personal_task(
        "Neural networks basics",
        category="Study",
        priority="High",
        due_date="2026-12-19",
        est_minutes=50,
    )
    db.create_personal_task(
        "Java OOP practice",
        category="Assignment",
        priority="Medium",
        due_date="2026-12-20",
        est_minutes=45,
    )
    db.create_personal_task(
        "Extra reading",
        category="Personal",
        priority="Low",
        est_minutes=60,
    )

    pending = db.list_personal_tasks("pending")
    start = datetime(2026, 12, 18, 18, 0)
    plan = build_daily_study_plan(pending, available_minutes=120, start_time=start)

    assert plan.scheduled_minutes > 0
    assert plan.break_minutes == 10
    assert any(b.is_break for b in plan.blocks)
    assert len(plan.overflow_tasks) == 1

    ai_prompt = build_ai_plan_prompt(pending, available_hours=2.0)
    assert ai_prompt.startswith("/plan ")
    assert "Neural networks basics" in ai_prompt


def test_task_panel_and_reminder_banner_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ctx = build_app_context(project_root=tmp_path)
    win = MainWindow(ctx)
    win.navigate_to("tasks")

    assert win.task_view.tabs.count() == 3
    win.task_view.task_title_input.setText("Revise Python dictionaries")
    win.task_view._add_personal_task()
    assert "Pending: 1" in win.task_view.stat_pending_lbl.text()

    win.task_view.generate_study_plan()
    assert "Planned 1 task block" in win.task_view.plan_summary_lbl.text()

    ctx.db.create_reminder("Check assignment submission", "2020-01-01 09:00")
    win._check_due_reminders()
    assert win.reminder_banner.isHidden() is False
    assert "Check assignment submission" in win.reminder_banner_lbl.text()

    win._dismiss_active_reminder()
    assert win.reminder_banner.isHidden() is True
    win.close()
