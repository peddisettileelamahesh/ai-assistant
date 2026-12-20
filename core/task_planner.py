"""Task planner converting parsed actions into risk-assessed ExecutionPlans."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.command_parser import ParsedCommand
from security.permission_manager import PermissionManager
from security.risk_checker import RiskLevel


@dataclass
class PlanStep:
    """One discrete executable step inside a task plan."""

    order: int
    tool: str
    action: str
    args: dict[str, Any]
    description: str
    risk_level: RiskLevel
    requires_approval: bool
    blocked_reason: str = ""
    status: str = "Pending"
    verification_evidence: str = ""
    error_message: str = ""


@dataclass
class ExecutionPlan:
    """Ordered sequence of steps ready for ExecutionEngine."""

    title: str
    command_text: str
    steps: list[PlanStep] = field(default_factory=list)
    status: str = "Pending"


class TaskPlanner:
    """Builds permission-annotated execution plans from ParsedCommand."""

    def __init__(self, permission_manager: PermissionManager) -> None:
        self.permissions = permission_manager

    def build_plan(self, command_text: str, parsed: ParsedCommand) -> ExecutionPlan:
        steps: list[PlanStep] = []
        for idx, act in enumerate(parsed.actions, start=1):
            decision = self.permissions.check_step(act.tool, act.action, act.args)
            steps.append(
                PlanStep(
                    order=idx,
                    tool=act.tool,
                    action=act.action,
                    args=dict(act.args),
                    description=act.description or f"{act.tool}.{act.action}",
                    risk_level=decision.risk_level,
                    requires_approval=decision.needs_user_approval,
                    blocked_reason="" if decision.permitted else decision.reason,
                )
            )
        return ExecutionPlan(
            title=parsed.title or command_text[:50],
            command_text=command_text,
            steps=steps,
        )
