"""Command understanding and ambiguity detection for COSSITO AI."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from core.ai_engine import AIEngine, ChatTurn

WORD_TO_NUM = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}

# Common website names mapped to their canonical HTTPS URLs so users never have to type full URLs
WEBSITE_ALIASES: dict[str, str] = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "google mail": "https://mail.google.com",
    "github": "https://github.com",
    "gitlab": "https://gitlab.com",
    "linkedin": "https://www.linkedin.com",
    "instagram": "https://www.instagram.com",
    "insta": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "fb": "https://www.facebook.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://www.wikipedia.org",
    "wiki": "https://www.wikipedia.org",
    "stackoverflow": "https://stackoverflow.com",
    "stack overflow": "https://stackoverflow.com",
    "leetcode": "https://leetcode.com",
    "hackerrank": "https://www.hackerrank.com",
    "codeforces": "https://codeforces.com",
    "codechef": "https://www.codechef.com",
    "geeksforgeeks": "https://www.geeksforgeeks.org",
    "gfg": "https://www.geeksforgeeks.org",
    "w3schools": "https://www.w3schools.com",
    "chatgpt": "https://chatgpt.com",
    "openai": "https://platform.openai.com",
    "gemini": "https://gemini.google.com",
    "google gemini": "https://gemini.google.com",
    "google ai studio": "https://aistudio.google.com",
    "ai studio": "https://aistudio.google.com",
    "claude": "https://claude.ai",
    "perplexity": "https://www.perplexity.ai",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
    "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    "telegram": "https://web.telegram.org",
    "discord": "https://discord.com/app",
    "notion": "https://www.notion.so",
    "figma": "https://www.figma.com",
    "canva": "https://www.canva.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "docs": "https://docs.google.com",
    "google docs": "https://docs.google.com",
    "sheets": "https://sheets.google.com",
    "google sheets": "https://sheets.google.com",
    "slides": "https://slides.google.com",
    "google slides": "https://slides.google.com",
    "calendar": "https://calendar.google.com",
    "google calendar": "https://calendar.google.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "meet": "https://meet.google.com",
    "google meet": "https://meet.google.com",
    "zoom": "https://zoom.us",
    "udemy": "https://www.udemy.com",
    "coursera": "https://www.coursera.org",
    "medium": "https://medium.com",
    "pinterest": "https://www.pinterest.com",
    "twitch": "https://www.twitch.tv",
    "kaggle": "https://www.kaggle.com",
    "huggingface": "https://huggingface.co",
    "hugging face": "https://huggingface.co",
}


def resolve_website_name(raw: str) -> str | None:
    """Resolve a plain website name (e.g. 'youtube', 'LinkedIn') into an HTTPS URL."""
    key = re.sub(r"\s+", " ", raw.strip().lower()).rstrip(".,!?")
    key = re.sub(r"^(?:the\s+)?(?:website\s+|site\s+)?", "", key).strip()
    key = re.sub(r"\s+(?:website|site|page)$", "", key).strip()
    if not key:
        return None
    if key in WEBSITE_ALIASES:
        return WEBSITE_ALIASES[key]
    return None


@dataclass(frozen=True)
class CommandAction:
    """Single extracted intent action before risk assessment."""

    tool: str
    action: str
    args: dict[str, Any] = field(default_factory=dict)
    description: str = ""


@dataclass(frozen=True)
class ParsedCommand:
    """Structured interpretation of a user message."""

    kind: str  # "conversation" | "clarification" | "actions"
    clarification_question: str = ""
    actions: list[CommandAction] = field(default_factory=list)
    title: str = ""


class CommandParser:
    """Extracts exact, bounded executable intents without inventing unrequested actions."""

    def __init__(self, ai_engine: AIEngine | None = None) -> None:
        self.ai_engine = ai_engine

    @staticmethod
    def _parse_top_n(text: str) -> int:
        m = re.search(r"first\s+(\d+|one|two|three|four|five)\s+(?:useful\s+)?results?", text, re.I)
        if not m:
            return 0
        tok = m.group(1).lower()
        return int(tok) if tok.isdigit() else WORD_TO_NUM.get(tok, 3)

    @staticmethod
    def _looks_like_action_request(text: str) -> bool:
        low = text.strip().lower()
        prefixes = (
            "open ",
            "launch ",
            "start ",
            "go to ",
            "navigate to ",
            "visit ",
            "search ",
            "search for ",
            "google ",
            "create folder ",
            "make folder ",
            "create a folder ",
            "rename ",
            "move ",
            "copy ",
            "delete ",
            "list files",
            "list open windows",
            "list windows",
            "switch to ",
            "focus ",
            "close tab",
            "close duplicate tabs",
            "list tabs",
            "take screenshot",
            "take a screenshot",
            "capture screen",
        )
        return any(low.startswith(p) for p in prefixes) or bool(
            re.search(r"\b(open\s+chrome|open\s+edge|go\s+to\s+youtube|go\s+to\s+google)\b", low)
        )

    def parse(self, user_text: str, model: str = "gpt-4.1-mini") -> ParsedCommand:
        """Parse deterministic patterns first; fall back to AI intent extraction for complex commands."""
        text = user_text.strip()
        if not text:
            return ParsedCommand(kind="conversation")

        # 1. Deterministic fast-path & ambiguity checks
        deterministic = self._parse_deterministic(text)
        if deterministic is not None:
            return deterministic

        # 2. If it doesn't look like a computer/browser/file command, treat as normal conversation
        if not self._looks_like_action_request(text):
            return ParsedCommand(kind="conversation")

        # 3. Optional AI-assisted command parsing for complex natural-language or Telugu commands
        if self.ai_engine is not None:
            ai_parsed = self._parse_with_ai(text, model=model)
            if ai_parsed is not None:
                return ai_parsed

        return ParsedCommand(
            kind="clarification",
            clarification_question=(
                "Could you clarify the exact application, website URL, or file path you want me to act on?"
            ),
        )

    def _parse_deterministic(self, text: str) -> ParsedCommand | None:
        low = text.strip().lower()

        # Ambiguity checks — ask instead of guessing
        if re.fullmatch(r"(rename|move|copy|delete)\s*(the\s+)?(file|folder|it|this)?\.?", low):
            return ParsedCommand(
                kind="clarification",
                clarification_question="Which exact file or folder path should I act on, and what is the target name/destination?",
            )
        if re.fullmatch(r"(create|make)\s+(a\s+)?folder\.?", low):
            return ParsedCommand(
                kind="clarification",
                clarification_question="What name (and optional location) should I use for the new folder?",
            )

        # Compound example: "Open Chrome, go to Google, search for ... and open the first 3 results in separate tabs"
        actions: list[CommandAction] = []
        top_n = self._parse_top_n(text)

        # Extract YouTube search: "go to youtube and search for X" or "open chrome, go to youtube and search for X"
        yt_match = re.search(
            r"(?:go\s+to\s+youtube|on\s+youtube).*?search\s+(?:for\s+)?(.+?)(?:\s+and\s+open\s+the\s+first.*)?$",
            text,
            re.I,
        )
        if yt_match:
            q = yt_match.group(1).strip().strip("'\"")
            if "chrome" in low:
                actions.append(
                    CommandAction("browser", "launch", {"channel": "chrome"}, "Open Chrome/browser via Playwright")
                )
            actions.append(
                CommandAction(
                    "browser",
                    "search",
                    {"engine": "youtube", "query": q, "open_top_n": top_n},
                    f"Search YouTube for '{q}'" + (f" and open top {top_n} tabs" if top_n else ""),
                )
            )
            return ParsedCommand(kind="actions", title=f"YouTube search: {q}", actions=actions)

        # Extract Google / web search: "go to google, search for X [and open first N results]"
        g_match = re.search(
            r"(?:google|search\s+(?:google\s+)?for)\s+(.+?)(?:\s+and\s+open\s+the\s+first.*)?$",
            text,
            re.I,
        )
        if g_match and ("google" in low or "search" in low):
            q = g_match.group(1).strip().strip("'\"")
            q = re.sub(r"\s+in\s+separate\s+tabs\.?$", "", q, flags=re.I).strip()
            if "chrome" in low:
                actions.append(
                    CommandAction("browser", "launch", {"channel": "chrome"}, "Open Chrome/browser via Playwright")
                )
            actions.append(
                CommandAction(
                    "browser",
                    "search",
                    {"engine": "google", "query": q, "open_top_n": top_n},
                    f"Search Google for '{q}'" + (f" and open top {top_n} tabs" if top_n else ""),
                )
            )
            return ParsedCommand(kind="actions", title=f"Google search: {q}", actions=actions)

        # Go to / open URL (e.g., "go to linkedin.com", "open github.com")
        url_match = re.search(
            r"(?:open|go\s+to|visit|navigate\s+to)\s+((?:https?://)?[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s]*)?)",
            text,
            re.I,
        )
        if url_match:
            url = url_match.group(1).strip().rstrip(".,")
            return ParsedCommand(
                kind="actions",
                title=f"Open {url}",
                actions=[CommandAction("browser", "open_url", {"url": url}, f"Navigate to {url}")],
            )

        # Open website by plain name (e.g., "open youtube", "go to linkedin", "visit github")
        site_match = re.match(
            r"^(?:open|go\s+to|visit|navigate\s+to|launch)\s+(?:the\s+)?([a-zA-Z0-9 ]{1,30}?)\s*(?:website|site|page)?\.?$",
            text,
            re.I,
        )
        if site_match:
            raw_name = site_match.group(1).strip()
            resolved_url = resolve_website_name(raw_name)
            if resolved_url:
                return ParsedCommand(
                    kind="actions",
                    title=f"Open {raw_name.title()}",
                    actions=[
                        CommandAction(
                            "browser",
                            "open_url",
                            {"url": resolved_url},
                            f"Open {raw_name.title()} ({resolved_url})",
                        )
                    ],
                )

        # Create folder named "X"
        folder_match = re.search(
            r"(?:create|make)\s+(?:a\s+)?folder\s+(?:named\s+|called\s+)?[\"']?([^\"'\n]+?)[\"']?\.?$",
            text,
            re.I,
        )
        if folder_match:
            folder_name = folder_match.group(1).strip()
            return ParsedCommand(
                kind="actions",
                title=f"Create folder '{folder_name}'",
                actions=[
                    CommandAction(
                        "files",
                        "create_folder",
                        {"path": folder_name},
                        f"Create folder '{folder_name}' and verify it exists",
                    )
                ],
            )

        # Rename file/folder: "rename X to Y"
        ren_match = re.match(
            r"^rename\s+[\"']?(.+?)[\"']?\s+to\s+[\"']?(.+?)[\"']?\.?$", text, re.I
        )
        if ren_match:
            src, new_name = ren_match.group(1).strip(), ren_match.group(2).strip()
            return ParsedCommand(
                kind="actions",
                title=f"Rename '{src}' to '{new_name}'",
                actions=[
                    CommandAction(
                        "files",
                        "rename",
                        {"src": src, "new_name": new_name},
                        f"Rename '{src}' to '{new_name}'",
                    )
                ],
            )

        # Delete file/folder: "delete X"
        del_match = re.match(r"^delete\s+(?:file\s+|folder\s+)?[\"']?(.+?)[\"']?\.?$", text, re.I)
        if del_match:
            target = del_match.group(1).strip()
            return ParsedCommand(
                kind="actions",
                title=f"Delete '{target}'",
                actions=[
                    CommandAction("files", "delete", {"path": target}, f"Delete '{target}'")
                ],
            )

        # List files
        list_files_match = re.match(r"^list\s+files(?:\s+in\s+(.+))?\.?$", text, re.I)
        if list_files_match:
            folder = (list_files_match.group(1) or "").strip()
            return ParsedCommand(
                kind="actions",
                title="List files",
                actions=[CommandAction("files", "list_files", {"path": folder}, f"List files in {folder or 'Documents'}")],
            )

        # Tab commands
        if re.fullmatch(r"list\s+(?:open\s+)?tabs\.?", low):
            return ParsedCommand(
                kind="actions",
                title="List browser tabs",
                actions=[CommandAction("browser", "list_tabs", {}, "List open browser tabs")],
            )
        if re.fullmatch(r"close\s+duplicate\s+tabs\.?", low):
            return ParsedCommand(
                kind="actions",
                title="Close duplicate tabs",
                actions=[CommandAction("browser", "close_duplicates", {}, "Close duplicate browser tabs")],
            )

        # Window commands
        if re.fullmatch(r"list\s+(?:open\s+)?windows\.?", low):
            return ParsedCommand(
                kind="actions",
                title="List open windows",
                actions=[CommandAction("computer", "list_windows", {}, "List visible desktop windows")],
            )
        focus_match = re.match(r"^(?:switch\s+to|focus)\s+(?:window\s+)?(.+?)\.?$", text, re.I)
        if focus_match:
            target = focus_match.group(1).strip()
            return ParsedCommand(
                kind="actions",
                title=f"Focus window '{target}'",
                actions=[CommandAction("computer", "focus_window", {"title": target}, f"Focus window '{target}'")],
            )

        # Screenshot
        if re.fullmatch(r"(?:take\s+(?:a\s+)?screenshot|capture\s+screen)\.?", low):
            return ParsedCommand(
                kind="actions",
                title="Capture desktop screenshot",
                actions=[CommandAction("computer", "screenshot", {}, "Capture desktop screenshot")],
            )

        # Open application: "open Chrome", "open Notepad", "open Calculator"
        app_match = re.match(
            r"^(?:open|launch|start)\s+(google\s+chrome|chrome|microsoft\s+edge|msedge|edge|notepad|calculator|calc|file\s+explorer|explorer|paint|mspaint|vs\s*code|vscode)\.?$",
            low,
        )
        if app_match:
            app_name = app_match.group(1).strip()
            if app_name in ("chrome", "google chrome"):
                return ParsedCommand(
                    kind="actions",
                    title="Open Chrome browser",
                    actions=[CommandAction("browser", "launch", {"channel": "chrome"}, "Launch Chrome browser for automation")],
                )
            if app_name in ("edge", "microsoft edge", "msedge"):
                return ParsedCommand(
                    kind="actions",
                    title="Open Edge browser",
                    actions=[CommandAction("browser", "launch", {"channel": "msedge"}, "Launch Microsoft Edge browser")],
                )
            return ParsedCommand(
                kind="actions",
                title=f"Open {app_name.title()}",
                actions=[CommandAction("computer", "open_app", {"app_name": app_name}, f"Open {app_name.title()}")],
            )

        return None

    def _parse_with_ai(self, text: str, model: str) -> ParsedCommand | None:
        instructions = """You are a strict command parser for COSSITO AI.
Given a user request (English or Telugu), output ONLY valid JSON matching one of:
1) {"kind": "conversation"}
2) {"kind": "clarification", "question": "short question"}
3) {"kind": "actions", "title": "short title", "actions": [{"tool": "...", "action": "...", "args": {...}, "description": "..."}]}

Allowed (tool, action, args):
- ("browser", "launch", {"channel": "chrome"|"msedge"})
- ("browser", "open_url", {"url": "https://..."})
- ("browser", "search", {"engine": "google"|"youtube"|"duckduckgo", "query": "...", "open_top_n": 0..5})
- ("browser", "list_tabs", {})
- ("computer", "open_app", {"app_name": "notepad"|"calculator"|"explorer"|"paint"|"vscode"})
- ("computer", "list_windows", {})
- ("computer", "focus_window", {"title": "..."})
- ("computer", "screenshot", {})
- ("files", "create_folder", {"path": "..."})
- ("files", "list_files", {"path": "..."})
- ("files", "rename", {"src": "...", "new_name": "..."})
- ("files", "move", {"src": "...", "dst": "..."})
- ("files", "delete", {"path": "..."})

Never invent extra steps the user did not request."""
        res = self.ai_engine.generate_response(
            model=model,
            instructions=instructions,
            history=[ChatTurn(role="user", content=text)],
        )
        if not res.ok or not res.text:
            return None
        try:
            raw = res.text.strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.I | re.M).strip()
            data = json.loads(raw)
            kind = data.get("kind", "conversation")
            if kind == "clarification":
                return ParsedCommand(kind="clarification", clarification_question=str(data.get("question", "")))
            if kind == "actions" and isinstance(data.get("actions"), list):
                parsed_actions = [
                    CommandAction(
                        tool=str(a.get("tool", "")),
                        action=str(a.get("action", "")),
                        args=dict(a.get("args") or {}),
                        description=str(a.get("description", "")),
                    )
                    for a in data["actions"]
                ]
                if parsed_actions:
                    return ParsedCommand(
                        kind="actions",
                        title=str(data.get("title") or text[:48]),
                        actions=parsed_actions,
                    )
            return ParsedCommand(kind="conversation")
        except Exception:
            return None
