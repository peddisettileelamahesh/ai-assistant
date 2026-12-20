"""Verified step-by-step execution engine with approval gates, bounded retry, and task history."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from browser.browser_manager import BrowserManager
from browser.navigation import BrowserNavigator
from browser.tab_manager import TabManager
from computer.app_controller import AppController
from computer.screen_reader import ScreenReader
from computer.window_manager import WindowManager
from core.task_planner import ExecutionPlan, PlanStep
from memory.database import DatabaseManager
from security.risk_checker import RiskLevel


@dataclass(frozen=True)
class StepOutcome:
    """Normalized execution + verification outcome from any tool module."""

    ok: bool
    summary: str
    evidence: str = ""
    error_message: str = ""
    requires_user_action: bool = False


class ExecutionEngine:
    """Executes ExecutionPlans safely with real outcome verification and SQLite tracking."""

    def __init__(
        self,
        db: DatabaseManager,
        browser_manager: BrowserManager,
        browser_nav: BrowserNavigator,
        tab_manager: TabManager,
        app_controller: AppController,
        screen_reader: ScreenReader,
    ) -> None:
        self.db = db
        self.browser_manager = browser_manager
        self.browser_nav = browser_nav
        self.tab_manager = tab_manager
        self.app_controller = app_controller
        self.screen_reader = screen_reader

    def execute_plan(
        self,
        plan: ExecutionPlan,
        *,
        approval_callback: Callable[[PlanStep], bool] | None = None,
        should_cancel: Callable[[], bool] | None = None,
        on_step_update: Callable[[int, PlanStep], None] | None = None,
    ) -> ExecutionPlan:
        """Run all steps in `plan`, updating SQLite task records and verifying every outcome."""
        task_rec = self.db.create_task(plan.title, plan.command_text, status="Running")
        step_ids: dict[int, int] = {}
        for step in plan.steps:
            rec = self.db.add_task_step(
                task_rec.id,
                step.order,
                step.tool,
                step.action,
                step.description,
                int(step.risk_level),
                status="Pending",
            )
            step_ids[step.order] = rec.id

        plan.status = "Running"
        completed_count = 0
        failed_count = 0
        cancelled = False

        for step in plan.steps:
            if should_cancel and should_cancel():
                step.status = "Cancelled"
                self.db.update_task_step(step_ids[step.order], "Cancelled")
                cancelled = True
                break

            if step.blocked_reason:
                step.status = "Failed"
                step.error_message = step.blocked_reason
                self.db.update_task_step(
                    step_ids[step.order], "Failed", error_message=step.blocked_reason
                )
                failed_count += 1
                if on_step_update:
                    on_step_update(task_rec.id, step)
                break

            # Approval gate for Level 2 / Level 3 actions
            if step.requires_approval:
                step.status = "Awaiting Approval"
                self.db.update_task(task_rec.id, "Awaiting Approval")
                self.db.update_task_step(step_ids[step.order], "Awaiting Approval")
                if on_step_update:
                    on_step_update(task_rec.id, step)

                approved = approval_callback(step) if approval_callback else False
                if not approved:
                    step.status = "Cancelled"
                    step.error_message = "User did not approve this action."
                    self.db.update_task_step(
                        step_ids[step.order],
                        "Cancelled",
                        error_message=step.error_message,
                    )
                    cancelled = True
                    if on_step_update:
                        on_step_update(task_rec.id, step)
                    break
                self.db.update_task(task_rec.id, "Running")

            step.status = "Running"
            self.db.update_task_step(step_ids[step.order], "Running")
            if on_step_update:
                on_step_update(task_rec.id, step)

            # Execute with bounded retry ONLY for low-risk non-mutating steps
            outcome = self._dispatch_step(step)
            if (
                not outcome.ok
                and not outcome.requires_user_action
                and step.risk_level == RiskLevel.LEVEL_1_LOW
            ):
                outcome = self._dispatch_step(step)

            if outcome.ok:
                step.status = "Completed"
                step.verification_evidence = outcome.evidence or outcome.summary
                self.db.update_task_step(
                    step_ids[step.order],
                    "Completed",
                    verification_evidence=step.verification_evidence,
                )
                completed_count += 1
            else:
                step.status = "Failed"
                step.error_message = outcome.error_message or outcome.summary
                step.verification_evidence = outcome.evidence
                self.db.update_task_step(
                    step_ids[step.order],
                    "Failed",
                    verification_evidence=step.verification_evidence,
                    error_message=step.error_message,
                )
                failed_count += 1
                if on_step_update:
                    on_step_update(task_rec.id, step)
                break

            if on_step_update:
                on_step_update(task_rec.id, step)

        # Compute final honest task status
        if cancelled:
            plan.status = "Cancelled" if completed_count == 0 else "Partially Completed"
        elif failed_count > 0:
            plan.status = "Partially Completed" if completed_count > 0 else "Failed"
        elif completed_count == len(plan.steps):
            plan.status = "Completed"
        else:
            plan.status = "Partially Completed"

        summary_text = (
            f"{completed_count}/{len(plan.steps)} step(s) completed & verified ({plan.status})."
        )
        self.db.update_task(task_rec.id, plan.status, summary=summary_text)
        self.db.log_activity(
            category="Task Execution",
            action=plan.title,
            status="completed" if plan.status == "Completed" else "failed",
            details=summary_text,
        )
        return plan

    def _dispatch_step(self, step: PlanStep) -> StepOutcome:
        t, a, args = step.tool, step.action, step.args

        if t == "browser":
            if a == "launch":
                res = self.browser_manager.launch(preferred_channel=str(args.get("channel", "chrome")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message, res.requires_user_action)
            if a == "close":
                res = self.browser_manager.close_browser()
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "open_url":
                res = self.browser_nav.open_url(str(args.get("url", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message, res.requires_user_action)
            if a == "search":
                res = self.browser_nav.search_web(
                    query=str(args.get("query", "")),
                    engine=str(args.get("engine", "google")),
                    open_top_n=int(args.get("open_top_n", 0)),
                )
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message, res.requires_user_action)
            if a == "list_tabs":
                tabs = self.tab_manager.list_tabs()
                ev = "; ".join(f"[{tb.index}] {tb.title} ({tb.url})" for tb in tabs) or "No open tabs."
                return StepOutcome(True, f"{len(tabs)} open tab(s).", ev)
            if a == "close_duplicates":
                res = self.tab_manager.close_duplicate_tabs()
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "switch_tab":
                res = self.tab_manager.switch_tab(int(args.get("index", 0)))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "close_tab":
                res = self.tab_manager.close_tab(int(args.get("index", 0)))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "screenshot":
                res = self.browser_nav.take_screenshot()
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)

        elif t == "computer":
            if a == "open_app":
                res = self.app_controller.open_app(str(args.get("app_name", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "list_windows":
                wins = WindowManager.list_windows()
                ev = "; ".join(w.title for w in wins[:10])
                return StepOutcome(True, f"Found {len(wins)} open window(s).", ev)
            if a == "focus_window":
                res = WindowManager.focus_window(str(args.get("title", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "close_app":
                res = WindowManager.close_window(str(args.get("title", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "screenshot":
                res = self.screen_reader.capture_desktop()
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)

        elif t == "files":
            if a == "create_folder":
                res = self.app_controller.create_folder(str(args.get("path", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "list_files":
                res = self.app_controller.list_files(str(args.get("path", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "search_files":
                res = self.app_controller.search_files(str(args.get("pattern", "")), str(args.get("path", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "rename":
                res = self.app_controller.rename_path(str(args.get("src", "")), str(args.get("new_name", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "move":
                res = self.app_controller.move_path(str(args.get("src", "")), str(args.get("dst", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "copy":
                res = self.app_controller.copy_path(str(args.get("src", "")), str(args.get("dst", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "read_file":
                res = self.app_controller.read_text_file(str(args.get("path", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)
            if a == "delete":
                res = self.app_controller.delete_path(str(args.get("path", "")))
                return StepOutcome(res.ok, res.summary, res.evidence, res.error_message)

        return StepOutcome(False, f"Unsupported action {t}.{a}", error_message="Unknown tool/action.")
