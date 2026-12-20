"""Career Intelligence view: AI/DS & dev roadmaps, skill tracker, mock interviews & resume tips."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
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


class CareerPanelView(QWidget):
    """Offline skill progress tracker combined with AI-guided career coaching and mock interviews."""

    activity_updated = Signal()
    open_chat_with_prompt = Signal(str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.ctx.db.seed_career_skills(DEFAULT_CAREER_SKILLS)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        title = QLabel("Career Intelligence & Skill Tracker")
        title.setObjectName("PageTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.progress_badge = QLabel("0% ready")
        self.progress_badge.setObjectName("BadgeReady")
        hdr.addWidget(self.progress_badge)
        root.addLayout(hdr)

        # Track selector + progress bar card
        top_card = QFrame()
        top_card.setObjectName("Card")
        tl = QVBoxLayout(top_card)
        tl.setContentsMargins(16, 12, 16, 12)
        tl.setSpacing(8)

        track_row = QHBoxLayout()
        track_row.setSpacing(10)
        t_lbl = QLabel("Target Path:")
        t_lbl.setStyleSheet("font-weight: 600;")
        track_row.addWidget(t_lbl)

        self.track_combo = QComboBox()
        self.track_combo.addItems(list(TRACK_NAMES))
        self.track_combo.currentTextChanged.connect(lambda _t: self.refresh())
        track_row.addWidget(self.track_combo, 1)

        self.stats_lbl = QLabel("")
        self.stats_lbl.setObjectName("MutedText")
        track_row.addWidget(self.stats_lbl)
        tl.addLayout(track_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(14)
        tl.addWidget(self.progress_bar)
        root.addWidget(top_card)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_roadmap_tab(), "Skill Roadmap & Tracker")
        self.tabs.addTab(self._build_interview_tab(), "Interview & Resume Prep")
        root.addWidget(self.tabs, 1)

        self.refresh()

    def _build_roadmap_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(12)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        hint = QLabel("Update each skill status as you learn — everything saves automatically offline.")
        hint.setObjectName("MutedText")
        hint.setWordWrap(True)
        action_row.addWidget(hint, 1)

        gap_btn = QPushButton("Analyze Skill Gaps")
        gap_btn.setObjectName("PillButton")
        gap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        gap_btn.clicked.connect(self._ask_skill_gaps)
        action_row.addWidget(gap_btn)

        roadmap_btn = QPushButton("Build Semester Roadmap")
        roadmap_btn.setObjectName("PrimaryButton")
        roadmap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        roadmap_btn.clicked.connect(self._ask_roadmap)
        action_row.addWidget(roadmap_btn)
        layout.addLayout(action_row)

        self.skills_list_layout = QVBoxLayout()
        self.skills_list_layout.setSpacing(8)
        layout.addLayout(self.skills_list_layout)
        layout.addStretch()

        scroll.setWidget(container)
        return scroll

    def _build_interview_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(12)

        lvl_card = QFrame()
        lvl_card.setObjectName("SurfacePanel")
        ll = QHBoxLayout(lvl_card)
        ll.setContentsMargins(16, 10, 16, 10)
        ll.setSpacing(10)

        lvl_lbl = QLabel("Practice Level:")
        lvl_lbl.setStyleSheet("font-weight: 600;")
        ll.addWidget(lvl_lbl)

        self.level_combo = QComboBox()
        self.level_combo.addItems(
            ["2nd Year Internship", "Beginner Placement", "College Mini-Project Viva"]
        )
        ll.addWidget(self.level_combo)

        note = QLabel(
            "These buttons open AI Chat with tailored prompts using your real skill progress (needs your OpenAI API key in Settings)."
        )
        note.setObjectName("MutedText")
        note.setWordWrap(True)
        ll.addWidget(note, 1)
        layout.addWidget(lvl_card)

        cards = (
            (
                "Mock Interview Practice",
                "Practice one question at a time with friendly feedback, hints, and score tracking based on skills you're learning.",
                "Start Mock Interview",
                self._ask_mock_interview,
            ),
            (
                "Honest Resume & Portfolio Tips",
                "Turn the skills you've actually marked Learning or Confident into clear, honest resume bullets without exaggerating.",
                "Draft Resume Points",
                self._ask_resume_tips,
            ),
            (
                "Next Portfolio Mini-Projects",
                "Get 3 realistic mini-project ideas tailored for a 2nd-year AI&DS student targeting your chosen path.",
                "Suggest 3 Projects",
                self._ask_project_ideas,
            ),
        )
        for title, desc, btn_text, handler in cards:
            card = QFrame()
            card.setObjectName("Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(16, 14, 16, 14)
            row.setSpacing(12)

            col = QVBoxLayout()
            col.setSpacing(4)
            t = QLabel(title)
            t.setObjectName("SectionTitle")
            col.addWidget(t)
            d = QLabel(desc)
            d.setObjectName("MutedText")
            d.setWordWrap(True)
            col.addWidget(d)
            row.addLayout(col, 1)

            btn = QPushButton(btn_text)
            btn.setObjectName("PrimaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(handler)
            row.addWidget(btn)
            layout.addWidget(card)

        layout.addStretch()
        scroll.setWidget(container)
        return scroll

    def _current_track_skills(self):
        track = self.track_combo.currentText()
        return track, self.ctx.db.list_career_skills(track)

    def _on_skill_status_changed(self, skill_id: int, status: str) -> None:
        self.ctx.db.update_career_skill_status(skill_id, status)
        self.refresh()
        self.activity_updated.emit()

    def _ask_skill_gaps(self) -> None:
        track, skills = self._current_track_skills()
        self.open_chat_with_prompt.emit(build_skill_gap_prompt(track, skills))

    def _ask_roadmap(self) -> None:
        track, skills = self._current_track_skills()
        self.open_chat_with_prompt.emit(build_roadmap_ai_prompt(track, skills))

    def _ask_mock_interview(self) -> None:
        track, skills = self._current_track_skills()
        self.open_chat_with_prompt.emit(
            build_mock_interview_prompt(track, self.level_combo.currentText(), skills)
        )

    def _ask_resume_tips(self) -> None:
        track, skills = self._current_track_skills()
        self.open_chat_with_prompt.emit(build_resume_tip_prompt(track, skills))

    def _ask_project_ideas(self) -> None:
        track, skills = self._current_track_skills()
        self.open_chat_with_prompt.emit(build_project_idea_prompt(track, skills))

    def refresh(self) -> None:
        track, skills = self._current_track_skills()
        prog = calculate_track_progress(skills)
        self.progress_bar.setValue(prog.percent)
        self.progress_badge.setText(f"{prog.percent}% ready")
        self.stats_lbl.setText(
            f"{prog.confident} confident · {prog.learning} learning · {prog.not_started} to go"
        )

        while self.skills_list_layout.count():
            item = self.skills_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for skill in skills:
            card = QFrame()
            card.setObjectName("SurfacePanel" if skill.status == "Confident" else "Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(12)

            col = QVBoxLayout()
            col.setSpacing(3)
            hdr_line = QLabel(f"{skill.skill_name}  ·  {skill.stage}  ·  ~{skill.est_weeks} wk")
            hdr_line.setStyleSheet("font-weight: 600;")
            hdr_line.setWordWrap(True)
            col.addWidget(hdr_line)

            meta = QLabel(
                f"Free resource: {skill.resource_hint}  |  Mini-project: {skill.mini_project}"
            )
            meta.setObjectName("MutedText")
            meta.setWordWrap(True)
            col.addWidget(meta)
            row.addLayout(col, 1)

            combo = QComboBox()
            combo.addItems(["Not Started", "Learning", "Confident"])
            combo.setCurrentText(skill.status)
            combo.setMinimumWidth(120)
            combo.currentTextChanged.connect(
                lambda s, sid=skill.id: self._on_skill_status_changed(sid, s)
            )
            row.addWidget(combo)

            self.skills_list_layout.addWidget(card)
