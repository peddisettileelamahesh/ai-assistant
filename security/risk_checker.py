"""Risk classification and input validation for COSSITO AI actions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from urllib.parse import urlparse


class RiskLevel(IntEnum):
    """Three-tier permission model defined by COSSITO AI security policy."""

    LEVEL_1_LOW = 1       # Opening apps, browsing public sites, reading authorized files
    LEVEL_2_MODERATE = 2  # Modifying/moving/renaming files, downloading/uploading, typing
    LEVEL_3_HIGH = 3      # Deleting data, sensitive forms, payments, system commands


TOOL_RISK_MAP: dict[tuple[str, str], RiskLevel] = {
    # Browser tools
    ("browser", "launch"): RiskLevel.LEVEL_1_LOW,
    ("browser", "close"): RiskLevel.LEVEL_1_LOW,
    ("browser", "open_url"): RiskLevel.LEVEL_1_LOW,
    ("browser", "search"): RiskLevel.LEVEL_1_LOW,
    ("browser", "open_results_in_tabs"): RiskLevel.LEVEL_1_LOW,
    ("browser", "list_tabs"): RiskLevel.LEVEL_1_LOW,
    ("browser", "switch_tab"): RiskLevel.LEVEL_1_LOW,
    ("browser", "close_tab"): RiskLevel.LEVEL_1_LOW,
    ("browser", "close_duplicates"): RiskLevel.LEVEL_1_LOW,
    ("browser", "scroll"): RiskLevel.LEVEL_1_LOW,
    ("browser", "extract_text"): RiskLevel.LEVEL_1_LOW,
    ("browser", "screenshot"): RiskLevel.LEVEL_1_LOW,
    ("browser", "click"): RiskLevel.LEVEL_2_MODERATE,
    ("browser", "fill"): RiskLevel.LEVEL_2_MODERATE,
    ("browser", "download"): RiskLevel.LEVEL_2_MODERATE,
    ("browser", "upload"): RiskLevel.LEVEL_2_MODERATE,
    ("browser", "submit_form"): RiskLevel.LEVEL_3_HIGH,
    # Desktop & App tools
    ("computer", "open_app"): RiskLevel.LEVEL_1_LOW,
    ("computer", "list_windows"): RiskLevel.LEVEL_1_LOW,
    ("computer", "focus_window"): RiskLevel.LEVEL_1_LOW,
    ("computer", "screenshot"): RiskLevel.LEVEL_1_LOW,
    ("computer", "close_app"): RiskLevel.LEVEL_2_MODERATE,
    ("computer", "type_text"): RiskLevel.LEVEL_2_MODERATE,
    # File tools
    ("files", "open_folder"): RiskLevel.LEVEL_1_LOW,
    ("files", "list_files"): RiskLevel.LEVEL_1_LOW,
    ("files", "search_files"): RiskLevel.LEVEL_1_LOW,
    ("files", "read_file"): RiskLevel.LEVEL_1_LOW,
    ("files", "create_folder"): RiskLevel.LEVEL_2_MODERATE,
    ("files", "rename"): RiskLevel.LEVEL_2_MODERATE,
    ("files", "move"): RiskLevel.LEVEL_2_MODERATE,
    ("files", "copy"): RiskLevel.LEVEL_2_MODERATE,
    ("files", "delete"): RiskLevel.LEVEL_3_HIGH,
}

PROTECTED_SYSTEM_ROOTS = (
    Path("C:/Windows"),
    Path("C:/Program Files"),
    Path("C:/Program Files (x86)"),
    Path("C:/ProgramData"),
)


@dataclass(frozen=True)
class RiskAssessment:
    """Result of evaluating a planned action's risk and safety constraints."""

    level: RiskLevel
    allowed: bool
    requires_approval: bool
    reason: str


class RiskChecker:
    """Evaluates tool calls and arguments before any execution happens."""

    @staticmethod
    def classify(tool: str, action: str) -> RiskLevel:
        # Unknown actions default safely to HIGH risk
        return TOOL_RISK_MAP.get((tool, action), RiskLevel.LEVEL_3_HIGH)

    @staticmethod
    def is_safe_url(url: str, blocked_domains: list[str] | None = None) -> tuple[bool, str]:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https"):
            return False, f"Only http/https URLs are permitted (got '{parsed.scheme or 'none'}')."
        if not parsed.netloc:
            return False, "URL is missing a valid hostname."
        host = parsed.hostname.lower() if parsed.hostname else parsed.netloc.lower()
        for blocked in blocked_domains or []:
            b = blocked.strip().lower()
            if b and (host == b or host.endswith(f".{b}")):
                return False, f"Domain '{host}' is blocked by user security policy."
        return True, ""

    @staticmethod
    def is_protected_system_path(target: Path) -> bool:
        try:
            resolved = target.expanduser().resolve()
        except OSError:
            return True
        for root in PROTECTED_SYSTEM_ROOTS:
            try:
                if resolved == root or root in resolved.parents:
                    return True
            except Exception:
                continue
        return False

    @staticmethod
    def is_within_allowed_roots(target: Path, allowed_roots: list[str] | None) -> bool:
        """If `allowed_roots` is configured (non-empty), restrict file access to those folders."""
        roots = [r.strip() for r in (allowed_roots or []) if r.strip()]
        if not roots:
            return True
        try:
            resolved = target.expanduser().resolve()
        except OSError:
            return False
        for root_str in roots:
            try:
                root = Path(root_str).expanduser().resolve()
                if resolved == root or root in resolved.parents:
                    return True
            except OSError:
                continue
        return False

    @classmethod
    def assess(
        cls,
        tool: str,
        action: str,
        args: dict[str, object],
        *,
        blocked_domains: list[str] | None = None,
        allowed_file_roots: list[str] | None = None,
    ) -> RiskAssessment:
        level = cls.classify(tool, action)

        if tool == "browser" and action == "open_url":
            url = str(args.get("url", ""))
            ok, msg = cls.is_safe_url(url, blocked_domains=blocked_domains)
            if not ok:
                return RiskAssessment(level=RiskLevel.LEVEL_3_HIGH, allowed=False, requires_approval=True, reason=msg)

        if tool == "files" and action in (
            "open_folder",
            "list_files",
            "search_files",
            "read_file",
            "create_folder",
            "rename",
            "move",
            "copy",
            "delete",
        ):
            for key in ("path", "src", "dst", "parent"):
                raw = args.get(key)
                if not raw:
                    continue
                target = Path(str(raw))
                if action in ("create_folder", "rename", "move", "copy", "delete") and cls.is_protected_system_path(target):
                    return RiskAssessment(
                        level=RiskLevel.LEVEL_3_HIGH,
                        allowed=False,
                        requires_approval=True,
                        reason=f"Protected Windows system path cannot be modified: {raw}",
                    )
                if target.is_absolute() and not cls.is_within_allowed_roots(target, allowed_file_roots):
                    return RiskAssessment(
                        level=RiskLevel.LEVEL_3_HIGH,
                        allowed=False,
                        requires_approval=True,
                        reason=f"Path '{raw}' is outside configured Allowed File Roots.",
                    )

        requires_approval = level >= RiskLevel.LEVEL_2_MODERATE
        reason = (
            "Low-risk action within granted permissions."
            if level == RiskLevel.LEVEL_1_LOW
            else (
                "Moderate-risk action: requires user confirmation."
                if level == RiskLevel.LEVEL_2_MODERATE
                else "High-risk action: requires explicit immediate confirmation."
            )
        )
        return RiskAssessment(
            level=level,
            allowed=True,
            requires_approval=requires_approval,
            reason=reason,
        )
