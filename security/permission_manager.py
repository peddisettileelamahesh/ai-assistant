"""Permission manager enforcing risk tiers, ConfigManager policies, emergency lock, and audit logging."""

from __future__ import annotations

from dataclasses import dataclass

from config.settings import ConfigManager
from memory.database import DatabaseManager
from security.risk_checker import RiskAssessment, RiskChecker, RiskLevel


@dataclass(frozen=True)
class PermissionDecision:
    """Decision returned before a step executes."""

    permitted: bool
    needs_user_approval: bool
    risk_level: RiskLevel
    reason: str


class PermissionManager:
    """Gatekeeper that every browser, desktop, and file action must pass through."""

    def __init__(self, db: DatabaseManager, config_manager: ConfigManager | None = None) -> None:
        self.db = db
        self.config_manager = config_manager
        self._emergency_locked = False
        # Fallback flags when constructed without a ConfigManager (e.g., isolated unit tests)
        self._browser_enabled = True
        self._computer_enabled = True
        self._files_enabled = True
        self._auto_approve_low_risk = True

    @property
    def emergency_locked(self) -> bool:
        return self._emergency_locked

    def engage_emergency_stop(self) -> None:
        """Immediately halt & lock all autonomous execution until explicitly resumed."""
        self._emergency_locked = True
        self.db.log_activity(
            category="Security",
            action="Emergency Stop engaged",
            status="completed",
            details="Autonomous browser, desktop, and file execution locked.",
        )

    def clear_emergency_stop(self) -> None:
        """Re-enable autonomous execution according to configured permissions."""
        self._emergency_locked = False
        self.db.log_activity(
            category="Security",
            action="Emergency Stop cleared",
            status="completed",
            details="Execution resumed under configured permission policy.",
        )

    @property
    def browser_enabled(self) -> bool:
        return self.config_manager.config.browser_automation_enabled if self.config_manager else self._browser_enabled

    @browser_enabled.setter
    def browser_enabled(self, val: bool) -> None:
        if self.config_manager:
            self.config_manager.update(browser_automation_enabled=bool(val))
        else:
            self._browser_enabled = bool(val)

    @property
    def computer_enabled(self) -> bool:
        return self.config_manager.config.desktop_control_enabled if self.config_manager else self._computer_enabled

    @computer_enabled.setter
    def computer_enabled(self, val: bool) -> None:
        if self.config_manager:
            self.config_manager.update(desktop_control_enabled=bool(val))
        else:
            self._computer_enabled = bool(val)

    @property
    def files_enabled(self) -> bool:
        return self.config_manager.config.file_management_enabled if self.config_manager else self._files_enabled

    @files_enabled.setter
    def files_enabled(self, val: bool) -> None:
        if self.config_manager:
            self.config_manager.update(file_management_enabled=bool(val))
        else:
            self._files_enabled = bool(val)

    @property
    def auto_approve_low_risk(self) -> bool:
        return self.config_manager.config.auto_approve_low_risk if self.config_manager else self._auto_approve_low_risk

    @auto_approve_low_risk.setter
    def auto_approve_low_risk(self, val: bool) -> None:
        if self.config_manager:
            self.config_manager.update(auto_approve_low_risk=bool(val))
        else:
            self._auto_approve_low_risk = bool(val)

    def check_step(self, tool: str, action: str, args: dict[str, object]) -> PermissionDecision:
        if self._emergency_locked:
            return PermissionDecision(
                permitted=False,
                needs_user_approval=False,
                risk_level=RiskLevel.LEVEL_3_HIGH,
                reason="Emergency Stop is active. Resume operations in Security Center or Top Bar before running tasks.",
            )

        if tool == "browser" and not self.browser_enabled:
            return PermissionDecision(
                permitted=False,
                needs_user_approval=False,
                risk_level=RiskLevel.LEVEL_3_HIGH,
                reason="Browser automation is disabled in Security / Settings.",
            )
        if tool == "computer" and not self.computer_enabled:
            return PermissionDecision(
                permitted=False,
                needs_user_approval=False,
                risk_level=RiskLevel.LEVEL_3_HIGH,
                reason="Desktop control is disabled in Security / Settings.",
            )
        if tool == "files" and not self.files_enabled:
            return PermissionDecision(
                permitted=False,
                needs_user_approval=False,
                risk_level=RiskLevel.LEVEL_3_HIGH,
                reason="File management is disabled in Security / Settings.",
            )

        blocked_domains = self.config_manager.config.blocked_domains if self.config_manager else []
        allowed_roots = self.config_manager.config.allowed_file_roots if self.config_manager else []

        assessment: RiskAssessment = RiskChecker.assess(
            tool,
            action,
            args,
            blocked_domains=blocked_domains,
            allowed_file_roots=allowed_roots,
        )
        if not assessment.allowed:
            self.db.log_activity(
                category="Security",
                action=f"Blocked {tool}.{action}",
                status="failed",
                details=assessment.reason,
            )
            return PermissionDecision(
                permitted=False,
                needs_user_approval=False,
                risk_level=assessment.level,
                reason=assessment.reason,
            )

        needs_approval = assessment.requires_approval or (
            assessment.level == RiskLevel.LEVEL_1_LOW and not self.auto_approve_low_risk
        )
        return PermissionDecision(
            permitted=True,
            needs_user_approval=needs_approval,
            risk_level=assessment.level,
            reason=assessment.reason,
        )
