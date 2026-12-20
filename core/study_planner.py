"""Offline daily study & task schedule builder for COSSITO AI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from memory.database import PersonalTaskRecord

PRIORITY_RANK = {"High": 0, "Medium": 1, "Low": 2}


@dataclass(frozen=True)
class ScheduleBlock:
    """Single time-blocked study slot or short break."""

    start_label: str
    end_label: str
    title: str
    category: str
    priority: str
    minutes: int
    is_break: bool = False
    due_date: str = ""
    partial: bool = False


@dataclass(frozen=True)
class DailyStudyPlan:
    """Generated realistic daily schedule built from pending personal tasks."""

    blocks: list[ScheduleBlock]
    scheduled_minutes: int
    break_minutes: int
    overflow_tasks: list[PersonalTaskRecord]
    summary_text: str


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def sort_tasks_for_planning(tasks: list[PersonalTaskRecord]) -> list[PersonalTaskRecord]:
    """Order incomplete tasks by due date urgency, priority, and creation order."""
    pending = [t for t in tasks if not t.completed]
    return sorted(
        pending,
        key=lambda t: (
            1 if not t.due_date else 0,
            t.due_date or "9999-12-31",
            PRIORITY_RANK.get(t.priority, 1),
            t.id,
        ),
    )


def build_daily_study_plan(
    tasks: list[PersonalTaskRecord],
    *,
    available_minutes: int = 180,
    start_time: datetime | None = None,
    focus_block_minutes: int = 50,
    break_minutes: int = 10,
) -> DailyStudyPlan:
    """Create a realistic time-blocked plan with short breaks from pending tasks."""
    budget = max(15, int(available_minutes))
    cursor = start_time or datetime.now().replace(second=0, microsecond=0)
    ordered = sort_tasks_for_planning(tasks)

    if not ordered:
        return DailyStudyPlan(
            blocks=[],
            scheduled_minutes=0,
            break_minutes=0,
            overflow_tasks=[],
            summary_text="No pending tasks yet — add a study task or assignment to build your daily plan.",
        )

    blocks: list[ScheduleBlock] = []
    overflow: list[PersonalTaskRecord] = []
    used_focus = 0
    used_breaks = 0
    since_break = 0

    for task in ordered:
        remaining_budget = budget - (used_focus + used_breaks)
        if remaining_budget < 10:
            overflow.append(task)
            continue

        # Insert a short break after ~50 minutes of focused work when more work follows
        if since_break >= focus_block_minutes and remaining_budget >= break_minutes + 15:
            end_dt = cursor + timedelta(minutes=break_minutes)
            blocks.append(
                ScheduleBlock(
                    start_label=_fmt_time(cursor),
                    end_label=_fmt_time(end_dt),
                    title="Short Break (stretch, water, rest eyes)",
                    category="Break",
                    priority="",
                    minutes=break_minutes,
                    is_break=True,
                )
            )
            cursor = end_dt
            used_breaks += break_minutes
            since_break = 0
            remaining_budget = budget - (used_focus + used_breaks)

        task_mins = max(5, int(task.est_minutes))
        slot = min(task_mins, remaining_budget)
        partial = slot < task_mins
        end_dt = cursor + timedelta(minutes=slot)
        blocks.append(
            ScheduleBlock(
                start_label=_fmt_time(cursor),
                end_label=_fmt_time(end_dt),
                title=task.title,
                category=task.category,
                priority=task.priority,
                minutes=slot,
                is_break=False,
                due_date=task.due_date,
                partial=partial,
            )
        )
        cursor = end_dt
        used_focus += slot
        since_break += slot
        if partial:
            overflow.append(task)

    summary = (
        f"Planned {len([b for b in blocks if not b.is_break])} task block(s) "
        f"({used_focus} min study + {used_breaks} min break)."
    )
    if overflow:
        summary += f" {len(overflow)} task(s) saved for later."
    return DailyStudyPlan(
        blocks=blocks,
        scheduled_minutes=used_focus,
        break_minutes=used_breaks,
        overflow_tasks=overflow,
        summary_text=summary,
    )


def build_ai_plan_prompt(tasks: list[PersonalTaskRecord], available_hours: float) -> str:
    """Build a friendly /plan prompt incorporating Leela's real pending tasks."""
    ordered = sort_tasks_for_planning(tasks)
    if not ordered:
        return f"/plan make a realistic {available_hours:g}-hour daily study plan for AI&DS (Python, Java & AI)"
    lines = [
        f"/plan build a realistic {available_hours:g}-hour daily study plan for these pending tasks:"
    ]
    for task in ordered[:12]:
        due = f", due {task.due_date}" if task.due_date else ""
        lines.append(
            f"- {task.title} ({task.category}, {task.priority} priority, ~{task.est_minutes} min{due})"
        )
    return "\n".join(lines)
