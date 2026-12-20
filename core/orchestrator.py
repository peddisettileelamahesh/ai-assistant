"""Central command & conversation orchestrator for COSSITO AI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from config.settings import ConfigManager
from core.ai_engine import AIEngine, AIResult, ChatTurn
from core.command_parser import CommandParser
from core.execution_engine import ExecutionEngine
from core.personality import build_system_prompt
from core.task_planner import ExecutionPlan, PlanStep, TaskPlanner
from memory.database import ConversationRecord, DatabaseManager, MessageRecord
from security.privacy_manager import PrivacyManager


@dataclass(frozen=True)
class OrchestratedReply:
    """Result returned to UI callers after orchestrating a user message."""

    conversation_id: int | None
    ai_result: AIResult
    persisted: bool
    executed_plan: ExecutionPlan | None = None


class Orchestrator:
    """Single entry point routing all user commands through parsing, planning, permissions, AI, and storage."""

    def __init__(
        self,
        config_manager: ConfigManager,
        db: DatabaseManager,
        ai_engine: AIEngine,
        command_parser: CommandParser | None = None,
        task_planner: TaskPlanner | None = None,
        execution_engine: ExecutionEngine | None = None,
    ) -> None:
        self.config_manager = config_manager
        self.db = db
        self.ai_engine = ai_engine
        self.command_parser = command_parser
        self.task_planner = task_planner
        self.execution_engine = execution_engine

    def ensure_conversation(self, conversation_id: int | None) -> ConversationRecord:
        """Fetch an existing conversation or create a new one."""
        if conversation_id is not None:
            existing = self.db.get_conversation(conversation_id)
            if existing is not None:
                return existing
        cfg = self.config_manager.config
        return self.db.create_conversation(
            title="New Conversation",
            mode=cfg.personality_mode,
            language=cfg.language,
        )

    @staticmethod
    def format_plan_report(plan: ExecutionPlan) -> str:
        """Produce a transparent, evidence-backed summary of an executed plan."""
        lines = [f"Task: {plan.title}", f"Status: {plan.status}", ""]
        for s in plan.steps:
            icon = "[OK]" if s.status == "Completed" else ("[X]" if s.status == "Failed" else f"[{s.status}]")
            lines.append(f"{s.order}. {icon} {s.description}")
            if s.verification_evidence:
                lines.append(f"   Verified: {s.verification_evidence}")
            if s.error_message:
                lines.append(f"   Note: {s.error_message}")
        return "\n".join(lines)

    def handle_user_message(
        self,
        user_text: str,
        *,
        conversation_id: int | None = None,
        private_session: bool = False,
        session_history: list[ChatTurn] | None = None,
        on_delta: Callable[[str], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
        approval_callback: Callable[[PlanStep], bool] | None = None,
        on_step_update: Callable[[int, PlanStep], None] | None = None,
    ) -> OrchestratedReply:
        """Process a user turn: check if it is an actionable command, clarification, or conversation."""
        cleaned = user_text.strip()
        if not cleaned:
            return OrchestratedReply(
                conversation_id=conversation_id,
                ai_result=AIResult(
                    ok=False,
                    text="",
                    model=self.config_manager.config.ai_model,
                    error_code="empty_input",
                    error_message="Please enter a message or command.",
                ),
                persisted=False,
            )

        cfg = self.config_manager.config
        secret_scan = PrivacyManager.scan_and_redact(cleaned)
        # Never persist secrets/API keys/tokens into conversational memory
        should_persist = bool(
            cfg.memory_enabled
            and not cfg.privacy_mode
            and not private_session
            and not secret_scan.contains_secret
        )
        text_for_storage = secret_scan.redacted_text
        active_conv_id: int | None = conversation_id

        history_turns: list[ChatTurn] = []
        if should_persist:
            conv = self.ensure_conversation(conversation_id)
            active_conv_id = conv.id
            prior_msgs: list[MessageRecord] = self.db.get_messages(conv.id, limit=30)
            history_turns = [
                ChatTurn(role=m.role, content=m.content)
                for m in prior_msgs
                if m.role in ("user", "assistant")
            ]
            if not prior_msgs and conv.title == "New Conversation":
                short_title = text_for_storage[:48] + ("..." if len(text_for_storage) > 48 else "")
                self.db.update_conversation_title(conv.id, short_title)
            self.db.add_message(conv.id, "user", text_for_storage, model="", status="completed")
        else:
            if secret_scan.contains_secret:
                self.db.log_activity(
                    "Security",
                    "Prevented secret from entering chat memory",
                    "completed",
                    f"Detected: {', '.join(secret_scan.matched_kinds)}",
                )
            if session_history:
                history_turns = list(session_history[-30:])

        # 1. Command Understanding & Execution Path (Phase 3)
        if self.command_parser and self.task_planner and self.execution_engine:
            parsed = self.command_parser.parse(cleaned, model=cfg.ai_model)
            if parsed.kind == "clarification":
                q = parsed.clarification_question
                if on_delta:
                    on_delta(q)
                if should_persist and active_conv_id is not None:
                    self.db.add_message(active_conv_id, "assistant", q, model="cossito-planner", status="completed")
                return OrchestratedReply(
                    conversation_id=active_conv_id if should_persist else None,
                    ai_result=AIResult(ok=True, text=q, model="cossito-planner"),
                    persisted=should_persist,
                )

            if parsed.kind == "actions" and parsed.actions:
                plan = self.task_planner.build_plan(cleaned, parsed)
                executed = self.execution_engine.execute_plan(
                    plan,
                    approval_callback=approval_callback,
                    should_cancel=should_cancel,
                    on_step_update=on_step_update,
                )
                report = self.format_plan_report(executed)
                if on_delta:
                    on_delta(report)
                if should_persist and active_conv_id is not None:
                    self.db.add_message(
                        active_conv_id,
                        "assistant",
                        report,
                        model="cossito-executor",
                        status="completed" if executed.status == "Completed" else "failed",
                    )
                return OrchestratedReply(
                    conversation_id=active_conv_id if should_persist else None,
                    ai_result=AIResult(
                        ok=(executed.status in ("Completed", "Partially Completed")),
                        text=report,
                        model="cossito-executor",
                        cancelled=(executed.status == "Cancelled"),
                        error_code="" if executed.status == "Completed" else "task_incomplete",
                        error_message="" if executed.status in ("Completed", "Cancelled") else report,
                    ),
                    persisted=should_persist,
                    executed_plan=executed,
                )

        # 2. Conversational AI Path (OpenAI Responses API)
        history_turns.append(ChatTurn(role="user", content=cleaned))

        instructions = build_system_prompt(
            mode_key=cfg.personality_mode,
            language_pref=cfg.language,
            latest_user_message=cleaned,
            user_name=cfg.user_name,
        )

        active_provider = cfg.ai_provider
        active_model = cfg.gemini_model if active_provider == "gemini" else cfg.ai_model

        result = self.ai_engine.generate_response(
            model=active_model,
            instructions=instructions,
            history=history_turns,
            provider=active_provider,
            on_delta=on_delta,
            should_cancel=should_cancel,
        )

        if should_persist and active_conv_id is not None:
            if result.ok and result.text:
                status = "cancelled" if result.cancelled else "completed"
                self.db.add_message(
                    active_conv_id,
                    "assistant",
                    result.text,
                    model=result.model,
                    status=status,
                )
            elif not result.ok:
                self.db.add_message(
                    active_conv_id,
                    "assistant",
                    f"[Error] {result.error_message}",
                    model=result.model,
                    status="failed",
                )

        log_details = (
            "Private session message"
            if not should_persist
            else f"Provider: {active_provider}, Model: {active_model}, Mode: {cfg.personality_mode}"
        )
        log_status = "cancelled" if result.cancelled else ("completed" if result.ok else "failed")
        self.db.log_activity(
            category="AI Chat",
            action="Conversation turn",
            status=log_status,
            details=log_details if result.ok else f"{log_details} | {result.error_code}",
        )

        return OrchestratedReply(
            conversation_id=active_conv_id if should_persist else None,
            ai_result=result,
            persisted=should_persist,
        )
