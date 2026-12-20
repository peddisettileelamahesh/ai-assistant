"""Windows window enumeration, focusing, and state verification."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WindowInfo:
    """Snapshot of a visible top-level Windows window."""

    handle: int
    title: str
    pid: int


@dataclass(frozen=True)
class DesktopActionResult:
    """Verified outcome from a desktop, window, or file action."""

    ok: bool
    summary: str
    evidence: str = ""
    data: dict[str, object] | None = None
    error_message: str = ""


class WindowManager:
    """Enumerates, focuses, and verifies Windows desktop windows using win32gui."""

    @staticmethod
    def list_windows() -> list[WindowInfo]:
        try:
            import win32gui
            import win32process
        except Exception:
            return []

        results: list[WindowInfo] = []

        def _enum_cb(hwnd: int, _extra: object) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return
            try:
                _tid, pid = win32process.GetWindowThreadProcessId(hwnd)
            except Exception:
                pid = 0
            results.append(WindowInfo(handle=hwnd, title=title, pid=int(pid)))

        win32gui.EnumWindows(_enum_cb, None)
        return results

    @classmethod
    def find_windows(cls, title_query: str) -> list[WindowInfo]:
        q = title_query.strip().lower()
        if not q:
            return []
        return [w for w in cls.list_windows() if q in w.title.lower()]

    @classmethod
    def focus_window(cls, title_query: str) -> DesktopActionResult:
        matches = cls.find_windows(title_query)
        if not matches:
            return DesktopActionResult(
                ok=False,
                summary=f"No open window matching '{title_query}' found.",
                error_message="Window not found among visible top-level windows.",
            )

        target = matches[0]
        try:
            import win32con
            import win32gui

            if win32gui.IsIconic(target.handle):
                win32gui.ShowWindow(target.handle, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(target.handle)
            fg = win32gui.GetForegroundWindow()
            fg_title = win32gui.GetWindowText(fg) or ""
            verified = fg == target.handle or title_query.lower() in fg_title.lower()
            return DesktopActionResult(
                ok=verified,
                summary=f"Focused window '{target.title}'." if verified else f"Attempted to focus '{target.title}'.",
                evidence=f"Foreground window='{fg_title}' (hwnd={fg})",
                error_message="" if verified else "Windows prevented foreground focus switch.",
            )
        except Exception as exc:
            return DesktopActionResult(
                ok=False,
                summary=f"Could not focus '{target.title}'",
                error_message=str(exc),
            )

    @classmethod
    def close_window(cls, title_query: str) -> DesktopActionResult:
        matches = cls.find_windows(title_query)
        if not matches:
            return DesktopActionResult(
                ok=False,
                summary=f"No open window matching '{title_query}'.",
                error_message="Window not found.",
            )
        target = matches[0]
        try:
            import time
            import win32con
            import win32gui

            win32gui.PostMessage(target.handle, win32con.WM_CLOSE, 0, 0)
            time.sleep(0.5)
            still_there = any(w.handle == target.handle for w in cls.list_windows())
            return DesktopActionResult(
                ok=not still_there,
                summary=f"Closed '{target.title}'." if not still_there else f"'{target.title}' did not close yet (may have unsaved changes prompt).",
                evidence=f"Window still open={still_there}",
                error_message="" if not still_there else "Window remained open after WM_CLOSE.",
            )
        except Exception as exc:
            return DesktopActionResult(ok=False, summary=f"Failed closing '{target.title}'", error_message=str(exc))
