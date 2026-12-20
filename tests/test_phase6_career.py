"""Tests for Phase 6 Career Intelligence roadmaps, skill tracker, prompt builders, and UI."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from app.startup import build_app_context
from core.career_guide import (
    DEFAULT_CAREER_SKILLS,
    TRACK_NAMES,
    build_mock_interview_prompt,
    build_project_idea_prompt,
    build_resume_tip_prompt,
    build_roadmap_ai_prompt,
    build_skill_gap_prompt,
    calculate_track_progress,
)
from memory.database import DatabaseManager
from ui.main_window import MainWindow


def test_career_skills_seeding_is_idempotent_and_tracks_progress(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "career.db")
    db.seed_career_skills(DEFAULT_CAREER_SKILLS)
    count_first = len(db.list_career_skills())
    db.seed_career_skills(DEFAULT_CAREER_SKILLS)
    assert len(db.list_career_skills()) == count_first

    ai_skills = db.list_career_skills("AI / ML Engineer")
    assert len(ai_skills) >= 5
    before = calculate_track_progress(ai_skills)
    assert before.total == len(ai_skills)
    assert 0 <= before.percent <= 100

    first_id = ai_skills[0].id
    db.update_career_skill_status(first_id, "Confident")
    after_skills = db.list_career_skills("AI / ML Engineer")
    after = calculate_track_progress(after_skills)
    assert after.confident >= before.confident + 1
    assert after.percent > before.percent

    with pytest.raises(ValueError):
        db.update_career_skill_status(first_id, "Expert")


def test_career_prompt_builders_reflect_real_skills(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "career.db")
    db.seed_career_skills(DEFAULT_CAREER_SKILLS)
    skills = db.list_career_skills("AI / ML Engineer")

    gap = build_skill_gap_prompt("AI / ML Engineer", skills)
    assert "skill gaps" in gap.lower()
    assert "AI / ML Engineer" in gap

    roadmap = build_roadmap_ai_prompt("AI / ML Engineer", skills)
    assert roadmap.startswith("/plan ")

    interview = build_mock_interview_prompt("AI / ML Engineer", "2nd Year Internship", skills)
    assert "ONE question at a time" in interview

    resume = build_resume_tip_prompt("AI / ML Engineer", skills)
    assert "Do NOT invent experience" in resume

    ideas = build_project_idea_prompt("AI / ML Engineer", skills)
    assert "AI&DS 2nd-year" in ideas


def test_career_panel_ui_navigation_and_updates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("COSSITO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ctx = build_app_context(project_root=tmp_path)
    win = MainWindow(ctx)
    win.navigate_to("career")

    assert win.career_view.tabs.count() == 2
    assert win.career_view.track_combo.count() == len(TRACK_NAMES)
    initial_val = win.career_view.progress_bar.value()

    skills = ctx.db.list_career_skills("AI / ML Engineer")
    win.career_view._on_skill_status_changed(skills[0].id, "Confident")
    assert win.career_view.progress_bar.value() > initial_val

    win.career_view.track_combo.setCurrentText("Data Science & Analytics")
    assert "to go" in win.career_view.stats_lbl.text()
    win.close()
