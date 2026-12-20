"""SQLite persistence layer for conversations, messages, and activity logs."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class ConversationRecord:
    """Metadata for a stored conversation thread."""

    id: int
    title: str
    mode: str
    language: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class MessageRecord:
    """A single user or assistant message in a conversation."""

    id: int
    conversation_id: int
    role: str
    content: str
    model: str
    status: str
    created_at: str


@dataclass(frozen=True)
class ActivityRecord:
    """An audited system or assistant activity log entry."""

    id: int
    category: str
    action: str
    status: str
    details: str
    created_at: str


@dataclass(frozen=True)
class TaskRecord:
    """A planned multi-step automation or assistant task."""

    id: int
    title: str
    command_text: str
    status: str
    summary: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class TaskStepRecord:
    """A single step inside a tracked task with verification evidence."""

    id: int
    task_id: int
    step_order: int
    tool: str
    action: str
    description: str
    risk_level: int
    status: str
    verification_evidence: str
    error_message: str
    updated_at: str


@dataclass(frozen=True)
class PersonalTaskRecord:
    """A user-managed personal, study, assignment, or project task."""

    id: int
    title: str
    category: str
    priority: str
    due_date: str
    est_minutes: int
    completed: bool
    notes: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ReminderRecord:
    """A scheduled reminder checked against local time while COSSITO AI is running."""

    id: int
    title: str
    remind_at: str  # Local timestamp formatted as 'YYYY-MM-DD HH:MM'
    status: str  # 'Active' | 'Triggered' | 'Dismissed'
    notes: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ProjectRecord:
    """A college, coding, or AI learning project tracked in COSSITO AI."""

    id: int
    name: str
    category: str  # 'AI / ML' | 'Java' | 'Python' | 'College' | 'Other'
    status: str  # 'Active' | 'Paused' | 'Completed'
    folder_path: str
    notes: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CareerSkillRecord:
    """A tracked skill inside a Career Intelligence roadmap."""

    id: int
    track: str
    skill_name: str
    stage: str  # 'Foundations' | 'Core' | 'Intermediate' | 'Projects'
    est_weeks: int
    resource_hint: str
    mini_project: str
    status: str  # 'Not Started' | 'Learning' | 'Confident'
    updated_at: str


class DatabaseManager:
    """Thread-safe SQLite manager for COSSITO AI."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'friend',
                    language TEXT NOT NULL DEFAULT 'auto',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    model TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'completed',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    details TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    command_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Pending',
                    summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS task_steps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER NOT NULL,
                    step_order INTEGER NOT NULL,
                    tool TEXT NOT NULL,
                    action TEXT NOT NULL,
                    description TEXT NOT NULL,
                    risk_level INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'Pending',
                    verification_evidence TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS personal_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Study',
                    priority TEXT NOT NULL DEFAULT 'Medium',
                    due_date TEXT NOT NULL DEFAULT '',
                    est_minutes INTEGER NOT NULL DEFAULT 30,
                    completed INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    remind_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Active',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'AI / ML',
                    status TEXT NOT NULL DEFAULT 'Active',
                    folder_path TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS career_skills (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    track TEXT NOT NULL,
                    skill_name TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT 'Foundations',
                    est_weeks INTEGER NOT NULL DEFAULT 2,
                    resource_hint TEXT NOT NULL DEFAULT '',
                    mini_project TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Not Started',
                    updated_at TEXT NOT NULL,
                    UNIQUE(track, skill_name)
                );
                """
            )

    def create_conversation(
        self, title: str = "New Conversation", mode: str = "friend", language: str = "auto"
    ) -> ConversationRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO conversations (title, mode, language, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (title.strip() or "New Conversation", mode, language, now, now),
            )
            conv_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        return ConversationRecord(**dict(row))

    def list_conversations(self, limit: int = 50) -> list[ConversationRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [ConversationRecord(**dict(r)) for r in rows]

    def get_conversation(self, conversation_id: int) -> ConversationRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
        return ConversationRecord(**dict(row)) if row else None

    def update_conversation_title(self, conversation_id: int, title: str) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (title.strip()[:80] or "Conversation", now, conversation_id),
            )

    def delete_conversation(self, conversation_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def clear_all_conversations(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM conversations")
            return int(cur.rowcount)

    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        model: str = "",
        status: str = "completed",
    ) -> MessageRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (conversation_id, role, content, model, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (conversation_id, role, content, model, status, now),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            msg_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (msg_id,)).fetchone()
        return MessageRecord(**dict(row))

    def get_messages(self, conversation_id: int, limit: int = 100) -> list[MessageRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (conversation_id, limit),
            ).fetchall()
        return [MessageRecord(**dict(r)) for r in rows]

    def log_activity(
        self, category: str, action: str, status: str, details: str = ""
    ) -> ActivityRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO activity_logs (category, action, status, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (category, action, status, details, now),
            )
            log_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM activity_logs WHERE id = ?", (log_id,)).fetchone()
        return ActivityRecord(**dict(row))

    def list_activity_logs(self, limit: int = 30) -> list[ActivityRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [ActivityRecord(**dict(r)) for r in rows]

    def clear_activity_logs(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM activity_logs")
            return int(cur.rowcount)

    # --- Task & Step Execution History ---

    def create_task(self, title: str, command_text: str, status: str = "Pending") -> TaskRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tasks (title, command_text, status, summary, created_at, updated_at)
                VALUES (?, ?, ?, '', ?, ?)
                """,
                (title, command_text, status, now, now),
            )
            tid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone()
        return TaskRecord(**dict(row))

    def update_task(self, task_id: int, status: str, summary: str | None = None) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            if summary is None:
                conn.execute(
                    "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                    (status, now, task_id),
                )
            else:
                conn.execute(
                    "UPDATE tasks SET status = ?, summary = ?, updated_at = ? WHERE id = ?",
                    (status, summary, now, task_id),
                )

    def add_task_step(
        self,
        task_id: int,
        step_order: int,
        tool: str,
        action: str,
        description: str,
        risk_level: int,
        status: str = "Pending",
    ) -> TaskStepRecord:
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO task_steps (
                    task_id, step_order, tool, action, description, risk_level,
                    status, verification_evidence, error_message, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, '', '', ?)
                """,
                (task_id, step_order, tool, action, description, risk_level, status, now),
            )
            sid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM task_steps WHERE id = ?", (sid,)).fetchone()
        return TaskStepRecord(**dict(row))

    def update_task_step(
        self,
        step_id: int,
        status: str,
        verification_evidence: str = "",
        error_message: str = "",
    ) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE task_steps
                SET status = ?, verification_evidence = ?, error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, verification_evidence, error_message, now, step_id),
            )

    def list_tasks(self, limit: int = 25) -> list[TaskRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [TaskRecord(**dict(r)) for r in rows]

    def get_task_steps(self, task_id: int) -> list[TaskStepRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_steps WHERE task_id = ? ORDER BY step_order ASC, id ASC",
                (task_id,),
            ).fetchall()
        return [TaskStepRecord(**dict(r)) for r in rows]

    # --- Personal Tasks & Study Manager (Phase 5) ---

    @staticmethod
    def _row_to_personal_task(row: sqlite3.Row) -> PersonalTaskRecord:
        data = dict(row)
        data["completed"] = bool(data["completed"])
        return PersonalTaskRecord(**data)

    def create_personal_task(
        self,
        title: str,
        *,
        category: str = "Study",
        priority: str = "Medium",
        due_date: str = "",
        est_minutes: int = 30,
        notes: str = "",
    ) -> PersonalTaskRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Task title cannot be empty.")
        clean_priority = priority if priority in ("High", "Medium", "Low") else "Medium"
        clean_category = category.strip() or "Study"
        clean_minutes = max(5, min(480, int(est_minutes)))
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO personal_tasks (
                    title, category, priority, due_date, est_minutes,
                    completed, notes, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    clean_title,
                    clean_category,
                    clean_priority,
                    due_date.strip(),
                    clean_minutes,
                    notes.strip(),
                    now,
                    now,
                ),
            )
            tid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM personal_tasks WHERE id = ?", (tid,)).fetchone()
        return self._row_to_personal_task(row)

    def list_personal_tasks(self, status_filter: str = "all") -> list[PersonalTaskRecord]:
        where = ""
        if status_filter == "pending":
            where = "WHERE completed = 0"
        elif status_filter == "completed":
            where = "WHERE completed = 1"
        query = f"""
            SELECT * FROM personal_tasks
            {where}
            ORDER BY
                completed ASC,
                CASE WHEN due_date = '' THEN 1 ELSE 0 END ASC,
                due_date ASC,
                CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END ASC,
                id DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [self._row_to_personal_task(r) for r in rows]

    def set_personal_task_completed(self, task_id: int, completed: bool) -> None:
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE personal_tasks SET completed = ?, updated_at = ? WHERE id = ?",
                (1 if completed else 0, now, task_id),
            )

    def delete_personal_task(self, task_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM personal_tasks WHERE id = ?", (task_id,))

    # --- Reminders (Phase 5) ---

    def create_reminder(self, title: str, remind_at: str, notes: str = "") -> ReminderRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Reminder title cannot be empty.")
        clean_time = remind_at.strip()
        if not clean_time:
            raise ValueError("Reminder date and time are required.")
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO reminders (title, remind_at, status, notes, created_at, updated_at)
                VALUES (?, ?, 'Active', ?, ?, ?)
                """,
                (clean_title, clean_time, notes.strip(), now, now),
            )
            rid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (rid,)).fetchone()
        return ReminderRecord(**dict(row))

    def list_reminders(self, include_dismissed: bool = False) -> list[ReminderRecord]:
        where = "" if include_dismissed else "WHERE status != 'Dismissed'"
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM reminders {where} ORDER BY remind_at ASC, id ASC"
            ).fetchall()
        return [ReminderRecord(**dict(r)) for r in rows]

    def get_due_reminders(self, now_local: str | None = None) -> list[ReminderRecord]:
        cutoff = now_local or datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM reminders
                WHERE status = 'Active' AND remind_at <= ?
                ORDER BY remind_at ASC, id ASC
                """,
                (cutoff,),
            ).fetchall()
        return [ReminderRecord(**dict(r)) for r in rows]

    def update_reminder_status(self, reminder_id: int, status: str) -> None:
        if status not in ("Active", "Triggered", "Dismissed"):
            raise ValueError(f"Invalid reminder status: {status}")
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE reminders SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, reminder_id),
            )

    def delete_reminder(self, reminder_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))

    # --- Projects Workspace (Phase 5) ---

    def create_project(
        self,
        name: str,
        *,
        category: str = "AI / ML",
        status: str = "Active",
        folder_path: str = "",
        notes: str = "",
    ) -> ProjectRecord:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Project name cannot be empty.")
        clean_status = status if status in ("Active", "Paused", "Completed") else "Active"
        now = _utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO projects (name, category, status, folder_path, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    category.strip() or "AI / ML",
                    clean_status,
                    folder_path.strip(),
                    notes.strip(),
                    now,
                    now,
                ),
            )
            pid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
        return ProjectRecord(**dict(row))

    def list_projects(self) -> list[ProjectRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM projects
                ORDER BY
                    CASE status WHEN 'Active' THEN 0 WHEN 'Paused' THEN 1 ELSE 2 END ASC,
                    updated_at DESC,
                    id DESC
                """
            ).fetchall()
        return [ProjectRecord(**dict(r)) for r in rows]

    def update_project_status(self, project_id: int, status: str) -> None:
        if status not in ("Active", "Paused", "Completed"):
            raise ValueError(f"Invalid project status: {status}")
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, project_id),
            )

    def delete_project(self, project_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))

    # --- Career Intelligence Skill Tracker (Phase 6) ---

    def seed_career_skills(self, items: list[dict[str, object]]) -> None:
        """Insert default roadmap skills idempotently without duplicating existing entries."""
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR IGNORE INTO career_skills (
                    track, skill_name, stage, est_weeks, resource_hint, mini_project, status, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(it["track"]),
                        str(it["skill_name"]),
                        str(it.get("stage", "Foundations")),
                        int(it.get("est_weeks", 2)),
                        str(it.get("resource_hint", "")),
                        str(it.get("mini_project", "")),
                        str(it.get("status", "Not Started")),
                        now,
                    )
                    for it in items
                ],
            )

    def list_career_skills(self, track: str | None = None) -> list[CareerSkillRecord]:
        with self._connect() as conn:
            if track:
                rows = conn.execute(
                    "SELECT * FROM career_skills WHERE track = ? ORDER BY id ASC",
                    (track,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM career_skills ORDER BY id ASC").fetchall()
        return [CareerSkillRecord(**dict(r)) for r in rows]

    def update_career_skill_status(self, skill_id: int, status: str) -> None:
        if status not in ("Not Started", "Learning", "Confident"):
            raise ValueError(f"Invalid career skill status: {status}")
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE career_skills SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, skill_id),
            )
