"""Tab listing, creation, switching, closing, and deduplication for Playwright."""

from __future__ import annotations

from dataclasses import dataclass

from browser.browser_manager import BrowserActionResult, BrowserManager


@dataclass(frozen=True)
class TabInfo:
    """Metadata for a single open browser tab."""

    index: int
    title: str
    url: str
    active: bool


class TabManager:
    """Manages open tabs inside BrowserManager's active context."""

    def __init__(self, browser_manager: BrowserManager) -> None:
        self.bm = browser_manager

    def list_tabs(self) -> list[TabInfo]:
        def _op() -> list[TabInfo]:
            if self.bm._context is None:
                return []
            active = self.bm._get_active_page_on_actor()
            tabs: list[TabInfo] = []
            for idx, page in enumerate(p for p in self.bm._context.pages if not p.is_closed()):
                try:
                    title = str(page.title() or "(untitled)")
                except Exception:
                    title = "(loading)"
                tabs.append(
                    TabInfo(
                        index=idx,
                        title=title,
                        url=str(page.url or ""),
                        active=(page == active),
                    )
                )
            return tabs

        return self.bm.run_on_browser(_op)

    def new_tab(self, url: str = "") -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            ok, msg = self.bm._ensure_browser_on_actor()
            if not ok:
                return BrowserActionResult(ok=False, summary="New tab failed", error_message=msg)
            page = self.bm._context.new_page()
            self.bm._active_page = page
            if url:
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
            return BrowserActionResult(
                ok=True,
                summary=f"Opened new tab{f' at {url}' if url else ''}.",
                evidence=f"Tab count={len(self.bm._context.pages)}, URL={page.url}",
            )

        return self.bm.run_on_browser(_op)

    def switch_tab(self, index: int) -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            if self.bm._context is None:
                return BrowserActionResult(ok=False, summary="No browser open", error_message="Browser is not running.")
            pages = [p for p in self.bm._context.pages if not p.is_closed()]
            if index < 0 or index >= len(pages):
                return BrowserActionResult(
                    ok=False,
                    summary="Invalid tab index",
                    error_message=f"Tab index {index} out of range (0..{max(0, len(pages) - 1)}).",
                )
            target = pages[index]
            target.bring_to_front()
            self.bm._active_page = target
            return BrowserActionResult(
                ok=True,
                summary=f"Switched to tab {index}: {target.title() or target.url}",
                evidence=f"Active URL={target.url}",
            )

        return self.bm.run_on_browser(_op)

    def close_tab(self, index: int) -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            if self.bm._context is None:
                return BrowserActionResult(ok=False, summary="No browser open", error_message="Browser is not running.")
            pages = [p for p in self.bm._context.pages if not p.is_closed()]
            if index < 0 or index >= len(pages):
                return BrowserActionResult(
                    ok=False,
                    summary="Invalid tab index",
                    error_message=f"Tab index {index} out of range.",
                )
            target = pages[index]
            closed_url = str(target.url or "")
            target.close()
            remaining = [p for p in self.bm._context.pages if not p.is_closed()]
            self.bm._active_page = remaining[-1] if remaining else None
            return BrowserActionResult(
                ok=True,
                summary=f"Closed tab {index} ({closed_url}).",
                evidence=f"Remaining tabs={len(remaining)}",
            )

        return self.bm.run_on_browser(_op)

    def close_duplicate_tabs(self) -> BrowserActionResult:
        def _op() -> BrowserActionResult:
            if self.bm._context is None:
                return BrowserActionResult(ok=False, summary="No browser open", error_message="Browser is not running.")
            seen: set[str] = set()
            closed = 0
            for p in list(self.bm._context.pages):
                if p.is_closed():
                    continue
                u = str(p.url or "")
                if u and u in seen:
                    p.close()
                    closed += 1
                else:
                    seen.add(u)
            remaining = [p for p in self.bm._context.pages if not p.is_closed()]
            if remaining and (self.bm._active_page is None or self.bm._active_page.is_closed()):
                self.bm._active_page = remaining[-1]
            return BrowserActionResult(
                ok=True,
                summary=f"Organized tabs: closed {closed} duplicate tab(s).",
                evidence=f"Remaining unique tabs={len(remaining)}",
            )

        return self.bm.run_on_browser(_op)
