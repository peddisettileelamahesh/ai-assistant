"""Task Manager, Reminders, Daily Study Planner, and Command Execution panel for COSSITO AI."""

from __future__ import annotations

import threading
from datetime import date, datetime

from PySide6.QtCore import QDate, QDateTime, QObject, Qt, QThread, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from app.startup import AppContext
from core.orchestrator import OrchestratedReply
from core.study_planner import build_ai_plan_prompt, build_daily_study_plan
from core.task_planner import PlanStep


class _TaskCommandWorker(QObject):
    """Runs an orchestrated command on a background thread with interactive approval bridge."""

    approval_needed = Signal(object)  # PlanStep
    step_updated = Signal()
    finished = Signal(object)  # OrchestratedReply

    def __init__(self, ctx: AppContext, command_text: str) -> None:
        super().__init__()
        self.ctx = ctx
        self.command_text = command_text
        self._cancel_event = threading.Event()
        self._approval_event = threading.Event()
        self._approval_decision = False

    def cancel(self) -> None:
        self._cancel_event.set()
        self._approval_decision = False
        self._approval_event.set()

    def provide_approval(self, approved: bool) -> None:
        self._approval_decision = approved
        self._approval_event.set()

    def _request_approval_sync(self, step: PlanStep) -> bool:
        self._approval_event.clear()
        self._approval_decision = False
        self.approval_needed.emit(step)
        self._approval_event.wait()
        return self._approval_decision

    def run(self) -> None:
        reply = self.ctx.orchestrator.handle_user_message(
            self.command_text,
            should_cancel=lambda: self._cancel_event.is_set(),
            approval_callback=self._request_approval_sync,
            on_step_update=lambda _tid, _step: self.step_updated.emit(),
        )
        self.finished.emit(reply)


class TaskPanelView(QWidget):
    """Unified Personal Task Manager, Reminders, Daily Study Planner, and Automation Engine."""

    activity_updated = Signal()
    open_chat_with_prompt = Signal(str)

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._active_thread: QThread | None = None
        self._active_worker: _TaskCommandWorker | None = None
        self._task_filter = "all"
        self._filter_buttons: dict[str, QPushButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        top_hdr = QHBoxLayout()
        title = QLabel("Tasks, Reminders & Study Planner")
        title.setObjectName("PageTitle")
        top_hdr.addWidget(title)
        top_hdr.addStretch()

        self.summary_badge = QLabel("0 pending")
        self.summary_badge.setObjectName("BadgeReady")
        top_hdr.addWidget(self.summary_badge)
        root.addLayout(top_hdr)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_personal_tab(), "My Tasks & Reminders")
        self.tabs.addTab(self._build_planner_tab(), "Daily Study Planner")
        self.tabs.addTab(self._build_automation_tab(), "Command Automation")
        root.addWidget(self.tabs, 1)

        self.refresh()
        self.generate_study_plan()

    # ------------------------------------------------------------------
    # Tab 1: Personal Tasks & Reminders
    # ------------------------------------------------------------------

    def _build_personal_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(14)

        # Stats bar
        stats_card = QFrame()
        stats_card.setObjectName("SurfacePanel")
        sl = QHBoxLayout(stats_card)
        sl.setContentsMargins(16, 10, 16, 10)
        sl.setSpacing(18)

        self.stat_pending_lbl = QLabel("Pending: 0")
        self.stat_done_lbl = QLabel("Completed: 0")
        self.stat_due_lbl = QLabel("Due Today / Overdue: 0")
        self.stat_minutes_lbl = QLabel("Study Time Left: 0 min")
        for lbl in (
            self.stat_pending_lbl,
            self.stat_done_lbl,
            self.stat_due_lbl,
            self.stat_minutes_lbl,
        ):
            lbl.setStyleSheet("font-weight: 600;")
            sl.addWidget(lbl)
        sl.addStretch()
        layout.addWidget(stats_card)

        # Add Task Card
        add_card = QFrame()
        add_card.setObjectName("Card")
        al = QVBoxLayout(add_card)
        al.setContentsMargins(16, 14, 16, 14)
        al.setSpacing(10)

        add_hdr = QLabel("Add a Study or Personal Task")
        add_hdr.setObjectName("SectionTitle")
        al.addWidget(add_hdr)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        self.task_title_input = QLineEdit()
        self.task_title_input.setPlaceholderText(
            "e.g., Finish Java polymorphism assignment, Revise Python lists, Practice AI quiz..."
        )
        self.task_title_input.returnPressed.connect(self._add_personal_task)
        row1.addWidget(self.task_title_input, 1)

        self.add_task_btn = QPushButton("Add Task")
        self.add_task_btn.setObjectName("PrimaryButton")
        self.add_task_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_task_btn.clicked.connect(self._add_personal_task)
        row1.addWidget(self.add_task_btn)
        al.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)

        cat_lbl = QLabel("Category:")
        cat_lbl.setObjectName("MutedText")
        row2.addWidget(cat_lbl)
        self.task_category_combo = QComboBox()
        self.task_category_combo.addItems(["Study", "Assignment", "Project", "Personal"])
        row2.addWidget(self.task_category_combo)

        pri_lbl = QLabel("Priority:")
        pri_lbl.setObjectName("MutedText")
        row2.addWidget(pri_lbl)
        self.task_priority_combo = QComboBox()
        self.task_priority_combo.addItems(["High", "Medium", "Low"])
        self.task_priority_combo.setCurrentText("Medium")
        row2.addWidget(self.task_priority_combo)

        self.task_has_due_chk = QCheckBox("Due:")
        self.task_due_edit = QDateEdit()
        self.task_due_edit.setCalendarPopup(True)
        self.task_due_edit.setDate(QDate.currentDate())
        self.task_due_edit.setEnabled(False)
        self.task_has_due_chk.toggled.connect(self.task_due_edit.setEnabled)
        row2.addWidget(self.task_has_due_chk)
        row2.addWidget(self.task_due_edit)

        est_lbl = QLabel("Est. time:")
        est_lbl.setObjectName("MutedText")
        row2.addWidget(est_lbl)
        self.task_minutes_spin = QSpinBox()
        self.task_minutes_spin.setRange(5, 240)
        self.task_minutes_spin.setSingleStep(15)
        self.task_minutes_spin.setValue(30)
        self.task_minutes_spin.setSuffix(" min")
        row2.addWidget(self.task_minutes_spin)

        row2.addStretch()
        al.addLayout(row2)
        layout.addWidget(add_card)

        # Task Filter Row
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        flbl = QLabel("Your Tasks:")
        flbl.setObjectName("SectionTitle")
        filter_row.addWidget(flbl)
        filter_row.addStretch()

        for key, label in (("all", "All"), ("pending", "Pending"), ("completed", "Completed")):
            btn = QPushButton(label)
            btn.setObjectName("PillButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self._set_task_filter(k))
            filter_row.addWidget(btn)
            self._filter_buttons[key] = btn
        layout.addLayout(filter_row)

        self.personal_tasks_layout = QVBoxLayout()
        self.personal_tasks_layout.setSpacing(8)
        layout.addLayout(self.personal_tasks_layout)

        # Reminders Card
        rem_card = QFrame()
        rem_card.setObjectName("Card")
        rl = QVBoxLayout(rem_card)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.setSpacing(10)

        rem_hdr = QLabel("Reminders (alerts appear inside COSSITO AI)")
        rem_hdr.setObjectName("SectionTitle")
        rl.addWidget(rem_hdr)

        rrow = QHBoxLayout()
        rrow.setSpacing(10)
        self.reminder_title_input = QLineEdit()
        self.reminder_title_input.setPlaceholderText(
            "e.g., Submit Python lab record, Revise AI notes..."
        )
        self.reminder_title_input.returnPressed.connect(self._add_reminder)
        rrow.addWidget(self.reminder_title_input, 1)

        self.reminder_dt_edit = QDateTimeEdit()
        self.reminder_dt_edit.setCalendarPopup(True)
        self.reminder_dt_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.reminder_dt_edit.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        rrow.addWidget(self.reminder_dt_edit)

        self.add_reminder_btn = QPushButton("Set Reminder")
        self.add_reminder_btn.setObjectName("PrimaryButton")
        self.add_reminder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_reminder_btn.clicked.connect(self._add_reminder)
        rrow.addWidget(self.add_reminder_btn)
        rl.addLayout(rrow)

        self.reminders_list_layout = QVBoxLayout()
        self.reminders_list_layout.setSpacing(6)
        rl.addLayout(self.reminders_list_layout)
        layout.addWidget(rem_card)

        layout.addStretch()
        scroll.setWidget(container)
        self._sync_filter_pills()
        return scroll

    # ------------------------------------------------------------------
    # Tab 2: Daily Study Planner
    # ------------------------------------------------------------------

    def _build_planner_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(14)

        ctrl_card = QFrame()
        ctrl_card.setObjectName("Card")
        cl = QVBoxLayout(ctrl_card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(10)

        chdr = QLabel("Build a Realistic Daily Study Plan")
        chdr.setObjectName("SectionTitle")
        cl.addWidget(chdr)

        sub = QLabel(
            "Automatically orders your pending tasks by deadline and priority, with 50-minute focus blocks and 10-minute breaks. Works completely offline."
        )
        sub.setObjectName("MutedText")
        sub.setWordWrap(True)
        cl.addWidget(sub)

        crow = QHBoxLayout()
        crow.setSpacing(12)

        hrs_lbl = QLabel("Available time:")
        hrs_lbl.setObjectName("MutedText")
        crow.addWidget(hrs_lbl)
        self.plan_hours_spin = QDoubleSpinBox()
        self.plan_hours_spin.setRange(0.5, 12.0)
        self.plan_hours_spin.setSingleStep(0.5)
        self.plan_hours_spin.setValue(3.0)
        self.plan_hours_spin.setSuffix(" hrs")
        crow.addWidget(self.plan_hours_spin)

        start_lbl = QLabel("Start time:")
        start_lbl.setObjectName("MutedText")
        crow.addWidget(start_lbl)
        self.plan_start_time = QTimeEdit()
        now = datetime.now()
        self.plan_start_time.setTime(QTime(now.hour, (now.minute // 5) * 5))
        self.plan_start_time.setDisplayFormat("hh:mm AP")
        crow.addWidget(self.plan_start_time)

        self.build_plan_btn = QPushButton("Build Today's Plan")
        self.build_plan_btn.setObjectName("PrimaryButton")
        self.build_plan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.build_plan_btn.clicked.connect(self.generate_study_plan)
        crow.addWidget(self.build_plan_btn)

        self.refine_ai_btn = QPushButton("Ask Cossito to Refine")
        self.refine_ai_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refine_ai_btn.clicked.connect(self._send_plan_to_ai_chat)
        crow.addWidget(self.refine_ai_btn)

        crow.addStretch()
        cl.addLayout(crow)
        layout.addWidget(ctrl_card)

        self.plan_summary_lbl = QLabel("")
        self.plan_summary_lbl.setObjectName("MutedText")
        self.plan_summary_lbl.setWordWrap(True)
        layout.addWidget(self.plan_summary_lbl)

        self.plan_blocks_layout = QVBoxLayout()
        self.plan_blocks_layout.setSpacing(8)
        layout.addLayout(self.plan_blocks_layout)
        layout.addStretch()

        scroll.setWidget(container)
        return scroll

    # ------------------------------------------------------------------
    # Tab 3: Command Automation (Phase 3 engine preserved intact)
    # ------------------------------------------------------------------

    def _build_automation_tab(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 12, 6, 12)
        layout.setSpacing(12)

        hdr = QHBoxLayout()
        title = QLabel("Task Execution & Verification Engine")
        title.setObjectName("SectionTitle")
        hdr.addWidget(title)
        hdr.addStretch()

        self.cancel_btn = QPushButton("Stop / Cancel Active Task")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.cancel_active_task)
        hdr.addWidget(self.cancel_btn)
        layout.addLayout(hdr)

        # Direct Command Runner Card
        run_card = QFrame()
        run_card.setObjectName("Card")
        rl = QHBoxLayout(run_card)
        rl.setContentsMargins(16, 12, 16, 12)
        rl.setSpacing(10)

        self.cmd_input = QLineEdit()
        self.cmd_input.setPlaceholderText(
            "Enter a command to plan, verify, and execute (e.g., 'Open Notepad', 'Create folder Java Projects', 'Go to github.com')..."
        )
        self.cmd_input.returnPressed.connect(self._execute_command)
        rl.addWidget(self.cmd_input, 1)

        self.run_btn = QPushButton("Plan & Execute")
        self.run_btn.setObjectName("PrimaryButton")
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.clicked.connect(self._execute_command)
        rl.addWidget(self.run_btn)
        layout.addWidget(run_card)

        # User Approval Banner (shown when a Level 2/3 step is Awaiting Approval)
        self.approval_banner = QFrame()
        self.approval_banner.setObjectName("ErrorBubble")
        self.approval_banner.setVisible(False)
        al = QHBoxLayout(self.approval_banner)
        al.setContentsMargins(16, 12, 16, 12)
        self.approval_lbl = QLabel()
        self.approval_lbl.setWordWrap(True)
        al.addWidget(self.approval_lbl, 1)

        approve_btn = QPushButton("Approve Action")
        approve_btn.setObjectName("PrimaryButton")
        approve_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        approve_btn.clicked.connect(lambda: self._respond_approval(True))
        al.addWidget(approve_btn)

        deny_btn = QPushButton("Deny / Cancel")
        deny_btn.setObjectName("DangerButton")
        deny_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        deny_btn.clicked.connect(lambda: self._respond_approval(False))
        al.addWidget(deny_btn)
        layout.addWidget(self.approval_banner)

        # Scrollable Task History & Step Verification Cards
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.tasks_container = QWidget()
        self.tasks_layout = QVBoxLayout(self.tasks_container)
        self.tasks_layout.setContentsMargins(0, 0, 4, 0)
        self.tasks_layout.setSpacing(10)
        scroll.setWidget(self.tasks_container)
        layout.addWidget(scroll, 1)
        return panel

    # ------------------------------------------------------------------
    # Personal Tasks & Reminders Handlers
    # ------------------------------------------------------------------

    def _set_task_filter(self, key: str) -> None:
        self._task_filter = key
        self._sync_filter_pills()
        self._refresh_personal_tasks()

    def _sync_filter_pills(self) -> None:
        for key, btn in self._filter_buttons.items():
            btn.setProperty("active", key == self._task_filter)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _add_personal_task(self) -> None:
        title = self.task_title_input.text().strip()
        if not title:
            return
        due_date = (
            self.task_due_edit.date().toString("yyyy-MM-dd")
            if self.task_has_due_chk.isChecked()
            else ""
        )
        self.ctx.db.create_personal_task(
            title,
            category=self.task_category_combo.currentText(),
            priority=self.task_priority_combo.currentText(),
            due_date=due_date,
            est_minutes=self.task_minutes_spin.value(),
        )
        self.ctx.db.log_activity("Task Manager", "Added personal task", "completed", title)
        self.task_title_input.clear()
        self.refresh()
        self.generate_study_plan()
        self.activity_updated.emit()

    def _toggle_personal_task(self, task_id: int, completed: bool) -> None:
        self.ctx.db.set_personal_task_completed(task_id, completed)
        self.refresh()
        self.generate_study_plan()
        self.activity_updated.emit()

    def _delete_personal_task(self, task_id: int) -> None:
        self.ctx.db.delete_personal_task(task_id)
        self.refresh()
        self.generate_study_plan()
        self.activity_updated.emit()

    def _add_reminder(self) -> None:
        title = self.reminder_title_input.text().strip()
        if not title:
            return
        remind_at = self.reminder_dt_edit.dateTime().toString("yyyy-MM-dd HH:mm")
        self.ctx.db.create_reminder(title, remind_at)
        self.ctx.db.log_activity("Reminder", "Set reminder", "completed", f"{title} at {remind_at}")
        self.reminder_title_input.clear()
        self.reminder_dt_edit.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self._refresh_reminders()
        self.activity_updated.emit()

    def _dismiss_reminder(self, reminder_id: int) -> None:
        self.ctx.db.update_reminder_status(reminder_id, "Dismissed")
        self._refresh_reminders()
        self.activity_updated.emit()

    def _delete_reminder(self, reminder_id: int) -> None:
        self.ctx.db.delete_reminder(reminder_id)
        self._refresh_reminders()
        self.activity_updated.emit()

    def generate_study_plan(self) -> None:
        while self.plan_blocks_layout.count():
            item = self.plan_blocks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        tasks = self.ctx.db.list_personal_tasks("pending")
        avail_mins = int(round(self.plan_hours_spin.value() * 60))
        t = self.plan_start_time.time()
        now = datetime.now()
        start_dt = now.replace(hour=t.hour(), minute=t.minute(), second=0, microsecond=0)
        plan = build_daily_study_plan(
            tasks,
            available_minutes=avail_mins,
            start_time=start_dt,
        )
        self.plan_summary_lbl.setText(plan.summary_text)

        if not plan.blocks:
            empty = QLabel(
                "Add a few pending tasks in the 'My Tasks & Reminders' tab, then click 'Build Today's Plan'."
            )
            empty.setObjectName("MutedText")
            empty.setWordWrap(True)
            self.plan_blocks_layout.addWidget(empty)
            return

        for block in plan.blocks:
            card = QFrame()
            card.setObjectName("SurfacePanel" if block.is_break else "Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(12)

            time_lbl = QLabel(f"{block.start_label} – {block.end_label}")
            time_lbl.setMinimumWidth(145)
            time_lbl.setStyleSheet("font-weight: 600;")
            row.addWidget(time_lbl)

            title_txt = block.title
            if block.partial:
                title_txt += " (part 1 — continue next session)"
            title_lbl = QLabel(title_txt)
            title_lbl.setWordWrap(True)
            row.addWidget(title_lbl, 1)

            meta_parts = [block.category, f"{block.minutes} min"]
            if block.priority:
                meta_parts.insert(1, block.priority)
            if block.due_date:
                meta_parts.append(f"Due {block.due_date}")
            meta_lbl = QLabel(" · ".join(meta_parts))
            meta_lbl.setObjectName("BadgeWarning" if block.priority == "High" else "MutedText")
            row.addWidget(meta_lbl)

            self.plan_blocks_layout.addWidget(card)

    def _send_plan_to_ai_chat(self) -> None:
        tasks = self.ctx.db.list_personal_tasks("pending")
        prompt = build_ai_plan_prompt(tasks, self.plan_hours_spin.value())
        self.open_chat_with_prompt.emit(prompt)

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _refresh_personal_tasks(self) -> None:
        self._clear_layout(self.personal_tasks_layout)
        all_tasks = self.ctx.db.list_personal_tasks("all")
        today_str = date.today().isoformat()

        pending = [t for t in all_tasks if not t.completed]
        done = [t for t in all_tasks if t.completed]
        due_soon = [t for t in pending if t.due_date and t.due_date <= today_str]
        total_mins = sum(t.est_minutes for t in pending)

        self.stat_pending_lbl.setText(f"Pending: {len(pending)}")
        self.stat_done_lbl.setText(f"Completed: {len(done)}")
        self.stat_due_lbl.setText(f"Due Today / Overdue: {len(due_soon)}")
        self.stat_minutes_lbl.setText(f"Study Time Left: {total_mins} min")
        self.summary_badge.setText(f"{len(pending)} pending")

        visible = self.ctx.db.list_personal_tasks(self._task_filter)
        if not visible:
            msg = (
                "No tasks here yet! Add your first study task, college assignment, or project milestone above."
                if not all_tasks
                else f"No {self._task_filter} tasks right now."
            )
            empty = QLabel(msg)
            empty.setObjectName("MutedText")
            empty.setWordWrap(True)
            self.personal_tasks_layout.addWidget(empty)
            return

        for task in visible:
            card = QFrame()
            card.setObjectName("SurfacePanel" if task.completed else "Card")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(10)

            toggle_btn = QPushButton("Undo" if task.completed else "Done")
            toggle_btn.setObjectName("PillButton" if task.completed else "PrimaryButton")
            toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle_btn.setMinimumWidth(68)
            toggle_btn.clicked.connect(
                lambda _c=False, tid=task.id, target=not task.completed: self._toggle_personal_task(
                    tid, target
                )
            )
            row.addWidget(toggle_btn)

            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            t_lbl = QLabel(f"✓ {task.title}" if task.completed else task.title)
            t_lbl.setWordWrap(True)
            if task.completed:
                t_lbl.setObjectName("MutedText")
            else:
                t_lbl.setStyleSheet("font-weight: 600;")
            text_col.addWidget(t_lbl)

            tags = [task.category, f"{task.priority} priority", f"~{task.est_minutes} min"]
            if task.due_date:
                if not task.completed and task.due_date < today_str:
                    tags.append(f"Overdue ({task.due_date})")
                elif not task.completed and task.due_date == today_str:
                    tags.append("Due TODAY")
                else:
                    tags.append(f"Due {task.due_date}")
            meta = QLabel(" · ".join(tags))
            meta.setObjectName(
                "BadgeWarning"
                if (not task.completed and task.due_date and task.due_date <= today_str)
                else "MutedText"
            )
            text_col.addWidget(meta)
            row.addLayout(text_col, 1)

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("DangerButton")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda _c=False, tid=task.id: self._delete_personal_task(tid))
            row.addWidget(del_btn)

            self.personal_tasks_layout.addWidget(card)

    def _refresh_reminders(self) -> None:
        self._clear_layout(self.reminders_list_layout)
        reminders = self.ctx.db.list_reminders(include_dismissed=False)
        if not reminders:
            empty = QLabel("No active reminders. Set one above to get a gentle alert while COSSITO AI is open.")
            empty.setObjectName("MutedText")
            empty.setWordWrap(True)
            self.reminders_list_layout.addWidget(empty)
            return

        for rem in reminders:
            row_card = QFrame()
            row_card.setObjectName("SurfacePanel")
            row = QHBoxLayout(row_card)
            row.setContentsMargins(12, 8, 12, 8)
            row.setSpacing(10)

            badge = QLabel("DUE!" if rem.status == "Triggered" else "Active")
            badge.setObjectName("BadgeWarning" if rem.status == "Triggered" else "BadgeReady")
            row.addWidget(badge)

            info = QLabel(f"{rem.title}  —  {rem.remind_at}")
            info.setWordWrap(True)
            row.addWidget(info, 1)

            dismiss_btn = QPushButton("Dismiss")
            dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            dismiss_btn.clicked.connect(lambda _c=False, rid=rem.id: self._dismiss_reminder(rid))
            row.addWidget(dismiss_btn)

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("DangerButton")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda _c=False, rid=rem.id: self._delete_reminder(rid))
            row.addWidget(del_btn)

            self.reminders_list_layout.addWidget(row_card)

    # ------------------------------------------------------------------
    # Command Automation Handlers (Phase 3 preserved)
    # ------------------------------------------------------------------

    def _execute_command(self) -> None:
        text = self.cmd_input.text().strip()
        if not text or self._active_thread is not None:
            return
        self.cmd_input.clear()
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)

        thread = QThread()
        worker = _TaskCommandWorker(self.ctx, text)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.approval_needed.connect(self._on_approval_needed)
        worker.step_updated.connect(self.refresh)
        worker.finished.connect(self._on_task_finished)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._active_thread = thread
        self._active_worker = worker
        thread.start()

    def _on_approval_needed(self, step: PlanStep) -> None:
        self.approval_lbl.setText(
            f"Approval Requested (Risk Level {int(step.risk_level)}): {step.description} "
            f"[{step.tool}.{step.action} {step.args}]"
        )
        self.approval_banner.setVisible(True)
        self.refresh()

    def _respond_approval(self, approved: bool) -> None:
        self.approval_banner.setVisible(False)
        if self._active_worker is not None:
            self._active_worker.provide_approval(approved)

    def cancel_active_task(self) -> None:
        self.approval_banner.setVisible(False)
        if self._active_worker is not None:
            self._active_worker.cancel()

    def _on_task_finished(self, reply: OrchestratedReply) -> None:
        self._active_thread = None
        self._active_worker = None
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.approval_banner.setVisible(False)
        self.refresh()
        self.activity_updated.emit()
        if reply.executed_plan is None and reply.ai_result.text:
            QMessageBox.information(self, "COSSITO AI", reply.ai_result.text)

    def _refresh_automation_history(self) -> None:
        while self.tasks_layout.count():
            item = self.tasks_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        tasks = self.ctx.db.list_tasks(limit=20)
        if not tasks:
            empty = QLabel(
                "No executed automation commands yet. Run a command above or in AI Chat / Voice Assistant to see verified step execution."
            )
            empty.setObjectName("MutedText")
            empty.setWordWrap(True)
            self.tasks_layout.addWidget(empty)
            self.tasks_layout.addStretch()
            return

        for t in tasks:
            card = QFrame()
            card.setObjectName("Card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 12, 16, 12)
            cl.setSpacing(6)

            hdr = QHBoxLayout()
            t_lbl = QLabel(t.title)
            t_lbl.setObjectName("SectionTitle")
            hdr.addWidget(t_lbl)
            hdr.addStretch()
            badge = QLabel(t.status)
            badge.setObjectName("BadgeReady" if t.status == "Completed" else "BadgeWarning")
            hdr.addWidget(badge)
            cl.addLayout(hdr)

            meta = QLabel(f"Command: {t.command_text}  ·  {t.updated_at}")
            meta.setObjectName("MutedText")
            meta.setWordWrap(True)
            cl.addWidget(meta)

            for s in self.ctx.db.get_task_steps(t.id):
                line = f"  {s.step_order}. [{s.status}] {s.description}"
                if s.verification_evidence:
                    line += f"  — Verified: {s.verification_evidence}"
                if s.error_message:
                    line += f"  — Note: {s.error_message}"
                s_lbl = QLabel(line)
                s_lbl.setWordWrap(True)
                s_lbl.setObjectName("MutedText")
                cl.addWidget(s_lbl)

            self.tasks_layout.addWidget(card)

        self.tasks_layout.addStretch()

    def refresh(self) -> None:
        self._refresh_personal_tasks()
        self._refresh_reminders()
        self._refresh_automation_history()

    def shutdown(self) -> None:
        self.cancel_active_task()
        if self._active_thread is not None and self._active_thread.isRunning():
            self._active_thread.quit()
            self._active_thread.wait(2000)
